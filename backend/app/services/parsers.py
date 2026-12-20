"""File readers. Each returns location units (PDF pages, slides or document sections) with raw and normalised text.

Raw text keeps line breaks so the structural chunker can find headings; normalised text is what
offsets and citations refer to. A PDF page number is the one-based position in the file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
from importlib.metadata import version
import logging
from pathlib import Path
import re

from ..algorithms.text import normalize

# pypdf warns about optional font tooling on many ACL PDFs; extraction is unaffected for our purposes.
logging.getLogger("pypdf").setLevel(logging.ERROR)

SUPPORTED = {".pdf": "pdf", ".md": "markdown", ".markdown": "markdown", ".txt": "text",
             ".docx": "docx", ".pptx": "pptx", ".html": "html", ".htm": "html"}
LOCATION_UNIT = {"pdf": "pdf_page", "pptx": "slide", "markdown": "section", "text": "section",
                 "docx": "section", "html": "section"}


class ParseError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Unit:
    raw: str
    text: str
    label: str = ""


@dataclass
class Parsed:
    file_type: str
    parser: str
    units: list[Unit]
    title: str = ""
    year: int | None = None
    doi: str = ""
    authors: str = ""
    headings: list[list[str]] = field(default_factory=list)

    @property
    def location_unit(self) -> str:
        return LOCATION_UNIT[self.file_type]


def file_type_for(name: str) -> str | None:
    return SUPPORTED.get(Path(name).suffix.lower())


def check_signature(file_type: str, head: bytes) -> bool:
    if file_type == "pdf":
        return head.startswith(b"%PDF-")
    if file_type in {"docx", "pptx"}:
        return head.startswith(b"PK\x03\x04")
    return b"\x00" not in head[:4096]


def parse(path: Path, file_type: str) -> Parsed:
    try:
        parsed = {"pdf": _pdf, "docx": _docx, "pptx": _pptx, "html": _html}.get(file_type, _plain)(path, file_type)
    except ParseError:
        raise
    except Exception as error:  # third-party readers raise many exception types
        raise ParseError("parse_failed", f"The {file_type} reader could not read this file ({type(error).__name__}).") from error
    if not any(unit.text for unit in parsed.units):
        raise ParseError("no_text", "No extractable text was found. Scanned documents need OCR before indexing.")
    first = " ".join(unit.raw for unit in parsed.units[:2])
    parsed.year = parsed.year or guess_year(first)
    parsed.doi = parsed.doi or guess_doi(first)
    return parsed


def _pdf(path: Path, file_type: str) -> Parsed:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(path)
    except PdfReadError as error:
        raise ParseError("invalid_pdf", "The PDF structure is damaged or incomplete.") from error
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as error:
            raise ParseError("encrypted", "The PDF is password protected.") from error
    units = []
    for page in reader.pages:
        raw = page.extract_text() or ""
        units.append(Unit(raw=raw, text=normalize(raw)))
    title = ""
    meta = reader.metadata
    if meta and meta.title and len(meta.title.split()) >= 3 and not meta.title.lower().endswith((".pdf", ".dvi", ".tex")):
        title = meta.title.strip()
    return Parsed(file_type, f"pypdf {version('pypdf')}", units, title=title or guess_title(units[0].raw if units else ""))


def _plain(path: Path, file_type: str) -> Parsed:
    raw = path.read_bytes().decode("utf-8", errors="replace")
    if file_type == "markdown":
        sections = [part for part in re.split(r"(?m)^(?=#{1,3}\s)", raw) if part.strip()]
    else:
        sections = _blocks(raw)
    units = [Unit(raw=part, text=normalize(part), label=_first_line(part)) for part in sections]
    title = ""
    if file_type == "markdown":
        match = re.search(r"(?m)^#\s+(.+)$", raw)
        title = match.group(1).strip() if match else ""
    return Parsed(file_type, f"{file_type} reader", units, title=title or _first_line(raw))


def _blocks(raw: str, target: int = 400) -> list[str]:
    """Group plain-text paragraphs into sections of roughly `target` words."""
    paragraphs = [p for p in re.split(r"\n\s*\n", raw) if p.strip()]
    blocks, current, size = [], [], 0
    for paragraph in paragraphs:
        current.append(paragraph)
        size += len(paragraph.split())
        if size >= target:
            blocks.append("\n\n".join(current))
            current, size = [], 0
    if current:
        blocks.append("\n\n".join(current))
    return blocks


def _docx(path: Path, file_type: str) -> Parsed:
    import docx

    document = docx.Document(str(path))
    sections: list[list[str]] = [[]]
    for paragraph in document.paragraphs:
        style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
        if style.startswith(("heading", "title")) and sections[-1]:
            sections.append([])
        if paragraph.text.strip():
            sections[-1].append(paragraph.text)
    for table in document.tables:
        rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
        sections.append(["Table: " + rows[0]] + rows[1:] if rows else [])
    units = [Unit(raw="\n".join(lines), text=normalize("\n".join(lines)), label=lines[0][:80])
             for lines in sections if lines]
    title = document.core_properties.title or (units[0].label if units else "")
    return Parsed(file_type, f"python-docx {version('python-docx')}", units, title=title,
                  authors=document.core_properties.author or "")


def _pptx(path: Path, file_type: str) -> Parsed:
    from pptx import Presentation

    units = []
    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                lines.extend(p.text for p in shape.text_frame.paragraphs if p.text.strip())
            if getattr(shape, "has_table", False) and shape.has_table:
                lines.extend(" | ".join(cell.text for cell in row.cells) for row in shape.table.rows)
        raw = "\n".join(lines)
        units.append(Unit(raw=raw, text=normalize(raw), label=f"Slide {number}"))
    return Parsed(file_type, f"python-pptx {version('python-pptx')}", units,
                  title=units[0].raw.splitlines()[0] if units and units[0].raw else "")


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.sections: list[list[str]] = [[]]
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "nav", "footer"}:
            self.skip += 1
        if tag in {"h1", "h2", "h3"} and self.sections[-1]:
            self.sections.append([])
        self._in_title = tag == "title"

    def handle_endtag(self, tag):
        if tag in {"script", "style", "nav", "footer"} and self.skip:
            self.skip -= 1
        if tag in {"p", "div", "li", "h1", "h2", "h3", "tr"}:
            self.sections[-1].append("\n")
        self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip and data.strip():
            self.sections[-1].append(data)


def _html(path: Path, file_type: str) -> Parsed:
    reader = _HTMLText()
    reader.feed(path.read_bytes().decode("utf-8", errors="replace"))
    units = []
    for parts in reader.sections:
        raw = "".join(parts).strip()
        if raw:
            units.append(Unit(raw=raw, text=normalize(raw), label=_first_line(raw)))
    return Parsed(file_type, "html.parser", units, title=reader.title.strip() or (units[0].label if units else ""))


def _first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:120]
    return ""


NOISE = re.compile(r"proceedings|association for computational|©|copyright|pages \d|arxiv|conference|journal|"
                   r"transactions|volume|vol\.|issn|doi|http|abstract|^\d+$|university|@", re.I)


def guess_title(first_page: str) -> str:
    """Join the first plausible title lines on page one, skipping publisher headers."""
    lines = [line.strip() for line in first_page.splitlines()[:25] if line.strip()]
    title: list[str] = []
    for line in lines:
        if NOISE.search(line) or len(line) > 140:
            if title:
                break
            continue
        if len(line.split()) >= 3 or title:
            title.append(line)
            if len(title) == 2 or line.endswith(("?", ".")) or len(" ".join(title).split()) > 9:
                break
        if title and len(line.split()) < 3:
            break
    return " ".join(title)[:200]


def guess_year(text: str) -> int | None:
    from datetime import date

    found = re.search(r"(?:©|c©|\(c\)|copyright)\s*((?:19|20)\d{2})", text, re.I)
    if found:
        return int(found.group(1))
    years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", text) if 1950 <= int(y) <= date.today().year]
    return max(set(years), key=years.count) if years else None


def guess_doi(text: str) -> str:
    match = re.search(r"\b10\.\d{4,9}/[^\s\"<>]+", text)
    return match.group(0).rstrip(".,;)") if match else ""

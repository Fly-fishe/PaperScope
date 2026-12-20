"""Chunking strategies (M1).

* `fixed` is the prototype baseline: 105-word windows with a 25-word overlap on each page.
* `structural` is the adaptive strategy: it detects section headings, packs whole sentences up to a
  target length that depends on the document type, keeps figure/table captions at chunk starts,
  merges short tails, splits over-long runs, and labels each chunk with its section so that
  bibliography chunks can be excluded from retrieval.

Every chunk is a slice `text[char_start:char_end]` of the normalised location unit, so a citation can
be re-verified against the source file.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from .text import normalize, sentences

NUMBERED = re.compile(r"^(?:(?:\d{1,2}(?:\.\d{1,2}){0,2}|[A-H](?:\.\d{1,2}){0,2})\.?)\s+([A-Z][^\n]{2,70})$")
NAMED = re.compile(r"^(abstract|introduction|related work|background|method(?:s|ology)?|experiments?|results|"
                   r"discussion|analysis|conclusions?|limitations|references|bibliography|acknowledge?ments?|"
                   r"ethics statement|appendix|appendices)$", re.I)
CAPTION = re.compile(r"^(?:Table|Figure|Fig\.)\s+\d+[:.]")
SECTION_KINDS = [
    ("references", ("reference", "bibliograph")),
    ("abstract", ("abstract",)),
    ("introduction", ("introduction",)),
    ("related", ("related work", "background", "prior work")),
    ("conclusion", ("conclusion", "summary", "discussion")),
    ("limitations", ("limitation", "ethic")),
    ("results", ("experiment", "result", "evaluation", "analysis", "ablation")),
    ("method", ("method", "approach", "model", "framework", "architecture", "training", "retriev", "pre-train")),
    ("appendix", ("appendix", "appendices", "acknowledg")),
]
SURVEY = re.compile(r"\b(survey|review|overview|tutorial|position paper)\b", re.I)


@dataclass
class Chunk:
    page: int
    chunk_no: int
    char_start: int
    char_end: int
    text: str
    section: str = "body"
    heading: str = ""

    @property
    def n_words(self) -> int:
        return len(self.text.split())


def word_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]


def fixed_chunks(units: list[str], size: int = 105, overlap: int = 25) -> list[Chunk]:
    chunks = []
    for page, text in enumerate(units, 1):
        spans = word_spans(text)
        number = 0
        for offset in range(0, len(spans), size - overlap):
            window = spans[offset: offset + size]
            number += 1
            start, end = window[0][0], window[-1][1]
            chunks.append(Chunk(page, number, start, end, text[start:end]))
            if offset + size >= len(spans):
                break
    return chunks


def section_kind(heading: str) -> str:
    lower = heading.lower()
    for kind, needles in SECTION_KINDS:
        if any(needle in lower for needle in needles):
            return kind
    return "body"


def find_headings(raw: str, text: str) -> list[tuple[int, str]]:
    """Return (offset in normalised text, heading) pairs for heading-like lines of a raw page."""
    found, cursor = [], 0
    for line in raw.splitlines():
        line = line.strip()
        if (not line or len(line.split()) > 10 or line.endswith((".", ",", ";"))
                or re.search(r"https?:|doi\.org|\bet al\b|\w\. [A-Z]\. ", line)):
            continue
        match = NUMBERED.match(line)
        if not (NAMED.match(line) or (match and not re.search(r"\d{3,}|[=<>%]", line))):
            continue
        heading = normalize(line)
        position = text.find(heading, cursor)
        if position >= 0:
            found.append((position, heading))
            cursor = position + len(heading)
    return found


def document_type(title: str, first_text: str) -> str:
    return "survey" if SURVEY.search(title) or SURVEY.search(first_text[:1500]) else "research"


def structural_chunks(raw_units: list[str], units: list[str], doc_type: str = "research",
                      min_words: int = 45, max_words: int = 260) -> list[Chunk]:
    target = 220 if doc_type == "survey" else 140
    chunks: list[Chunk] = []
    section, heading = "body", ""
    for page, (raw, text) in enumerate(zip(raw_units, units), 1):
        if not text:
            continue
        boundaries = {offset: title for offset, title in find_headings(raw, text)}
        if page == 1 and not boundaries:
            section = "abstract" if "abstract" in text[:2000].lower() else "body"
        page_chunks: list[Chunk] = []
        current: list[tuple[int, int]] = []
        words = 0

        def flush(force_alone: bool = False) -> None:
            nonlocal current, words
            if not current:
                return
            start, end = current[0][0], current[-1][1]
            previous = page_chunks[-1] if page_chunks else None
            if (not force_alone and previous and words < min_words and previous.section == section
                    and previous.n_words + words <= max_words):
                previous.char_end = end
                previous.text = text[previous.char_start:end]
            else:
                page_chunks.append(Chunk(page, len(page_chunks) + 1, start, end, text[start:end], section, heading))
            current, words = [], 0

        spans = sentences(text)
        for start, end, sentence in spans:
            starts_heading = next((title for offset, title in boundaries.items() if start <= offset < end), None)
            if starts_heading and starts_heading != heading:
                flush()
                heading = starts_heading
                kind = section_kind(heading)
                # Anything after the bibliography is appendix material, whatever its heading says.
                section = "appendix" if section in ("references", "appendix") and kind != "references" else kind
            if CAPTION.match(sentence):
                flush()
            n = len(sentence.split())
            if n > max_words:
                flush()
                for piece_start, piece_end in _split_long(text, start, end, max_words):
                    current, words = [(piece_start, piece_end)], max_words
                    flush(force_alone=True)
                continue
            if words and words + n > max_words:
                flush()
            current.append((start, end))
            words += n
            if words >= target:
                flush()
        flush()
        chunks.extend(page_chunks)
    return chunks


def _split_long(text: str, start: int, end: int, size: int) -> list[tuple[int, int]]:
    spans = [(start + s, start + e) for s, e in word_spans(text[start:end])]
    return [(spans[i][0], spans[min(i + size, len(spans)) - 1][1]) for i in range(0, len(spans), size)]


def chunk_stats(chunks: list[Chunk]) -> dict:
    lengths = [chunk.n_words for chunk in chunks]
    return {"chunks": len(chunks), "avg_words": round(sum(lengths) / len(lengths), 1) if lengths else 0,
            "min_words": min(lengths, default=0), "max_words": max(lengths, default=0),
            "short_chunks": sum(n < 30 for n in lengths)}

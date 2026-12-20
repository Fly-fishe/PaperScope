from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import unicodedata

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent
STOP_WORDS = set(
    "a an and are as at be been by can did do does for from had has have how in into is it its may of on or "
    "paper papers study studies than that the their them then there these they this those to use used using was "
    "were what when where which who why will with would".split()
)
WORD = re.compile(r"[a-z0-9]+")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", text)
    return " ".join(text.split())


def terms(text: str) -> set[str]:
    return {word for word in WORD.findall(text.lower()) if word not in STOP_WORDS and len(word) >= 2}


def manifest() -> list[dict]:
    return json.loads((ROOT / "data/papers.json").read_text(encoding="utf-8"))


def pdf_page_text(reader: PdfReader, page: int) -> str:
    return normalize(reader.pages[page - 1].extract_text() or "")


def chunk_page(text: str, size: int = 105, overlap: int = 25) -> list[str]:
    words = text.split()
    chunks = []
    for offset in range(0, len(words), size - overlap):
        window = words[offset : offset + size]
        chunks.append(" ".join(window))
        if offset + size >= len(words):
            break
    return chunks


def build_index(papers_dir: Path, output: Path) -> dict:
    documents = {entry["file"]: entry for entry in manifest()}
    pdfs = sorted(papers_dir.glob("*.pdf"), key=lambda path: (path.name not in documents, path.name))
    if not pdfs:
        raise ValueError(f"No PDF files found in {papers_dir}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=".index-", delete=False) as handle:
        temporary_db = Path(handle.name)
    indexed = []
    seen = set()
    try:
        with closing(sqlite3.connect(temporary_db)) as conn, conn:
            conn.executescript("""
                CREATE TABLE documents (
                    id TEXT PRIMARY KEY, file TEXT NOT NULL, title TEXT NOT NULL, year INTEGER,
                    url TEXT, pdf_url TEXT, sha256 TEXT NOT NULL, pages INTEGER NOT NULL
                );
                CREATE TABLE pages (
                    doc_id TEXT NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL,
                    PRIMARY KEY (doc_id, page)
                );
                CREATE VIRTUAL TABLE passages USING fts5(
                    doc_id UNINDEXED, page UNINDEXED, chunk UNINDEXED, text,
                    tokenize = 'porter unicode61'
                );
            """)
            for path in pdfs:
                digest = sha256(path.read_bytes()).hexdigest()
                if digest in seen:
                    indexed.append({"file": path.name, "status": "duplicate", "sha256": digest})
                    continue
                entry = documents.get(path.name, {})
                doc_id = entry.get("id", f"pdf-{digest[:16]}")
                with path.open("rb") as handle:
                    reader = PdfReader(handle)
                    page_count = len(reader.pages)
                    texts = [pdf_page_text(reader, page) for page in range(1, page_count + 1)]
                conn.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                    doc_id, path.name, entry.get("title", path.stem), entry.get("year"),
                    entry.get("url"), entry.get("pdf_url"), digest, page_count,
                ))
                passage_count = 0
                for page, text in enumerate(texts, 1):
                    conn.execute("INSERT INTO pages VALUES (?, ?, ?)", (doc_id, page, text))
                    for chunk_no, passage in enumerate(chunk_page(text), 1):
                        conn.execute("INSERT INTO passages VALUES (?, ?, ?, ?)", (doc_id, page, chunk_no, passage))
                        passage_count += 1
                indexed.append({
                    "id": doc_id, "file": path.name, "pages": page_count,
                    "text_pages": sum(bool(text) for text in texts), "passages": passage_count,
                    "status": "indexed" if passage_count else "no_extractable_text", "sha256": digest,
                })
                seen.add(digest)
        temporary_db.replace(output)
    finally:
        temporary_db.unlink(missing_ok=True)
    return {"documents": indexed, "pages": sum(item.get("pages", 0) for item in indexed),
            "passages": sum(item.get("passages", 0) for item in indexed)}


def connect(index: Path) -> sqlite3.Connection:
    if not index.is_file():
        raise ValueError(f"Index not found at {index}. Run index first.")
    conn = sqlite3.connect(f"{index.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def search(conn: sqlite3.Connection, question: str, limit: int, doc_id: str | None = None) -> list[dict]:
    query = " OR ".join(f'"{word}"' for word in sorted(terms(question)))
    if not query:
        return []
    rows = conn.execute("""
        SELECT d.id AS doc_id, d.title, d.year, d.file, d.url, d.pdf_url, p.page, p.chunk, p.text,
               -bm25(passages) AS score
        FROM passages AS p JOIN documents AS d ON p.doc_id = d.id
        WHERE passages MATCH ? AND (? IS NULL OR d.id = ?)
        ORDER BY score DESC, d.id, p.page, p.chunk
    """, (query, doc_id, doc_id))
    results = []
    visited_pages = set()
    for row in rows:
        key = row["doc_id"], row["page"]
        if key not in visited_pages:
            results.append(dict(row))
            visited_pages.add(key)
            if len(results) == limit:
                break
    return results


def source_page(conn: sqlite3.Connection, doc_id: str, page: int) -> dict:
    row = conn.execute("""
        SELECT d.id AS doc_id, d.title, d.file, d.year, d.pdf_url, d.sha256, p.page, p.text
        FROM pages AS p JOIN documents AS d ON p.doc_id = d.id WHERE d.id = ? AND p.page = ?
    """, (doc_id, page)).fetchone()
    if row is None:
        raise ValueError(f"Unknown source {doc_id}, PDF page {page}")
    return dict(row)


def citation(source: dict, excerpt: str) -> dict:
    location = source["text"].find(excerpt)
    if not excerpt or location < 0:
        raise ValueError("Citation excerpt is missing from indexed page")
    return {
        "doc_id": source["doc_id"], "title": source["title"], "file": source["file"],
        "pdf_page": source["page"], "pdf_sha256": source["sha256"],
        "url": f'{source["pdf_url"]}#page={source["page"]}' if source["pdf_url"] else None,
        "offset_in_normalized_page": location, "excerpt": excerpt,
    }


def verify_citation(papers_dir: Path, reference: dict) -> bool:
    file_path = papers_dir / reference["file"]
    if not file_path.is_file() or sha256(file_path.read_bytes()).hexdigest() != reference["pdf_sha256"]:
        return False
    with file_path.open("rb") as handle:
        reader = PdfReader(handle)
        page = reference["pdf_page"]
        if not 1 <= page <= len(reader.pages):
            return False
        text = pdf_page_text(reader, page)
    return text.startswith(reference["excerpt"], reference["offset_in_normalized_page"])

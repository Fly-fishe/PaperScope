"""M1 document ingestion: validation, storage, parsing, chunking, full-text and vector indexing."""

from __future__ import annotations

from hashlib import sha256
import json
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid

from .. import db
from ..algorithms import vectors
from ..algorithms.chunking import Chunk, chunk_stats, document_type, fixed_chunks, structural_chunks
from ..config import settings
from .parsers import ParseError, check_signature, file_type_for, parse

log = logging.getLogger(__name__)
STRATEGIES = ("fixed", "structural")
_project_locks: dict[int, threading.Lock] = {}
_model_cache: dict[tuple[int, str], tuple[float, vectors.VectorModel | None]] = {}


class IngestError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def validate_upload(name: str, data: bytes) -> str:
    file_type = file_type_for(name)
    if not file_type:
        raise IngestError(415, "unsupported_type", "Supported types: PDF, Word (.docx), PowerPoint (.pptx), Markdown, TXT and HTML.")
    if not data:
        raise IngestError(400, "empty_file", "The file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise IngestError(413, "file_too_large", f"Files are limited to {settings.max_upload_bytes // (1024 * 1024)} MB.")
    if not check_signature(file_type, data[:4096]):
        raise IngestError(415, "signature_mismatch", f"The file content does not look like a {file_type} file.")
    return file_type


def create_document(conn: sqlite3.Connection, project_id: int, user_id: int | None, name: str, data: bytes,
                    metadata: dict | None = None) -> tuple[dict, int]:
    """Store an upload and queue its indexing task. Returns (document, task_id)."""
    file_type = validate_upload(name, data)
    digest = sha256(data).hexdigest()
    existing = db.row(conn, "SELECT id, title FROM documents WHERE project_id = ? AND sha256 = ? AND deleted_at IS NULL",
                      (project_id, digest))
    if existing:
        raise IngestError(409, "duplicate", f"This file is already in the project as “{existing['title']}”.",
                          document_id=existing["id"])
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    storage_name = f"{uuid.uuid4().hex}{Path(name).suffix.lower()}"
    (settings.upload_dir / storage_name).write_bytes(data)
    metadata = metadata or {}
    safe_name = re.sub(r"[\\/\x00-\x1f]", "_", Path(name).name)[:200]
    cursor = conn.execute(
        """INSERT INTO documents(project_id, source_key, title, authors, year, venue, doi, url, tags, file_name,
               storage_name, file_type, sha256, size_bytes, metadata_source)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (project_id, metadata.get("key"), metadata.get("title") or Path(safe_name).stem, metadata.get("authors", ""),
         metadata.get("year"), metadata.get("venue", ""), metadata.get("doi", ""), metadata.get("url", ""),
         db.dumps(metadata.get("tags", [])), safe_name, storage_name, file_type, digest, len(data),
         "manifest" if metadata.get("title") else "file"))
    document_id = cursor.lastrowid
    task_id = queue_task(conn, document_id, project_id, "index")
    db.audit(conn, user_id, project_id, "document.upload", f"document:{document_id}")
    return db.row(conn, "SELECT * FROM documents WHERE id = ?", (document_id,)), task_id


def queue_task(conn: sqlite3.Connection, document_id: int, project_id: int, kind: str) -> int:
    conn.execute("UPDATE documents SET status = 'queued', error_code = NULL, error_message = NULL, "
                 "updated_at = datetime('now') WHERE id = ?", (document_id,))
    return conn.execute("INSERT INTO document_tasks(document_id, project_id, kind) VALUES (?, ?, ?)",
                        (document_id, project_id, kind)).lastrowid


def _clear_index(conn: sqlite3.Connection, document_id: int) -> None:
    conn.execute("DELETE FROM chunks_fts WHERE chunk_id IN (SELECT id FROM chunks WHERE document_id = ?)", (document_id,))
    conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
    conn.execute("DELETE FROM pages WHERE document_id = ?", (document_id,))


def _insert_chunks(conn: sqlite3.Connection, document_id: int, project_id: int, strategy: str, chunks: list[Chunk]) -> None:
    for chunk in chunks:
        chunk_id = conn.execute(
            """INSERT INTO chunks(document_id, project_id, strategy, page, chunk_no, section, heading,
                   char_start, char_end, n_words, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (document_id, project_id, strategy, chunk.page, chunk.chunk_no, chunk.section, chunk.heading,
             chunk.char_start, chunk.char_end, chunk.n_words, chunk.text)).lastrowid
        conn.execute("INSERT INTO chunks_fts(text, chunk_id, project_id, strategy) VALUES (?, ?, ?, ?)",
                     (chunk.text, chunk_id, project_id, strategy))


def run_tasks(task_ids: list[int]) -> None:
    """Parse and chunk each queued document, refit each project's vector models once, then publish.

    A document becomes `indexed` (and therefore searchable) only after the vector model that covers
    it has been rebuilt, so retrieval never mixes a new full-text index with a stale vector model.
    """
    parsed = [result for result in (_parse_and_chunk(task_id) for task_id in task_ids) if result]
    for project_id in {r["project_id"] for r in parsed}:
        members = [r for r in parsed if r["project_id"] == project_id]
        begin = time.perf_counter()
        try:
            rebuild_vectors(project_id, include_running=True)
        except Exception as error:
            log.exception("Vector rebuild failed for project %s", project_id)
            for r in members:
                _fail(r["task_id"], r["document_id"], "vector_failed", f"Vector indexing failed ({type(error).__name__}).", r["stats"])
            continue
        vector_ms = round((time.perf_counter() - begin) * 1000)
        with db.session() as conn:
            for r in members:
                stats = {**r["stats"], "vector_ms": vector_ms,
                         "total_ms": round((time.perf_counter() - r["started"]) * 1000)}
                conn.execute("UPDATE documents SET status = 'indexed', updated_at = datetime('now') WHERE id = ? "
                             "AND status = 'running'", (r["document_id"],))
                conn.execute("UPDATE document_tasks SET status = 'completed', stage = 'done', stats = ?, "
                             "finished_at = datetime('now') WHERE id = ?", (db.dumps(stats), r["task_id"]))


    for project_id in {r['project_id'] for r in parsed}:
        from .knowledge import sync_project
        with db.session() as conn:
            sync_project(conn, project_id)


def run_task(task_id: int) -> None:
    run_tasks([task_id])


def _parse_and_chunk(task_id: int) -> dict | None:
    """Parse, chunk and full-text index one document; the document stays `running` until published."""
    with db.session() as conn:
        task = db.row(conn, "SELECT * FROM document_tasks WHERE id = ?", (task_id,))
        if not task or task["status"] != "queued":
            return None
        document = db.row(conn, "SELECT * FROM documents WHERE id = ?", (task["document_id"],))
        conn.execute("UPDATE document_tasks SET status = 'running', stage = 'parsing', started_at = datetime('now') "
                     "WHERE id = ?", (task_id,))
        conn.execute("UPDATE documents SET status = 'running' WHERE id = ?", (document["id"],))
    stats: dict = {}
    try:
        started = time.perf_counter()
        path = settings.upload_dir / document["storage_name"]
        if not path.is_file():
            raise ParseError("file_missing", "The stored file is missing. Upload it again.")
        if sha256(path.read_bytes()).hexdigest() != document["sha256"]:
            raise ParseError("checksum_mismatch", "The stored file no longer matches its checksum.")
        parsed = parse(path, document["file_type"])
        stats["parse_ms"] = round((time.perf_counter() - started) * 1000)
        units = [unit.text for unit in parsed.units]
        raw_units = [unit.raw for unit in parsed.units]
        doc_type = document_type(parsed.title or document["title"], units[0] if units else "")
        with db.session() as conn:
            conn.execute("UPDATE document_tasks SET stage = 'indexing' WHERE id = ?", (task_id,))
            _clear_index(conn, document["id"])
            for number, unit in enumerate(parsed.units, 1):
                conn.execute("INSERT INTO pages(document_id, page, label, text) VALUES (?, ?, ?, ?)",
                             (document["id"], number, unit.label, unit.text))
            for strategy in STRATEGIES:
                begin = time.perf_counter()
                chunks = fixed_chunks(units) if strategy == "fixed" else structural_chunks(raw_units, units, doc_type)
                _insert_chunks(conn, document["id"], document["project_id"], strategy, chunks)
                stats[strategy] = {**chunk_stats(chunks), "chunk_ms": round((time.perf_counter() - begin) * 1000)}
            updates = {"pages": len(units), "parser": parsed.parser, "doc_type": doc_type,
                       "location_unit": parsed.location_unit}
            if document["metadata_source"] == "file":
                updates.update({"title": parsed.title or document["title"], "year": parsed.year,
                                "doi": parsed.doi, "authors": parsed.authors})
            stats.update({"pages": len(units), "text_pages": sum(bool(u) for u in units)})
            assignments = ", ".join(f"{key} = ?" for key in updates)
            conn.execute(f"UPDATE documents SET {assignments}, updated_at = datetime('now') WHERE id = ?",
                         (*updates.values(), document["id"]))
            conn.execute("UPDATE document_tasks SET stage = 'vectors' WHERE id = ?", (task_id,))
        if settings.metadata_lookup and document["metadata_source"] == "file":
            enrich_metadata(document["id"])
        return {"task_id": task_id, "document_id": document["id"], "project_id": document["project_id"],
                "stats": stats, "started": started}
    except ParseError as error:
        _fail(task_id, document["id"], error.code, error.message, stats)
    except Exception as error:  # keep the task record truthful even on unexpected failures
        log.exception("Indexing task %s failed", task_id)
        _fail(task_id, document["id"], "internal_error", f"Indexing failed ({type(error).__name__}).", stats)
    return None


def _fail(task_id: int, document_id: int, code: str, message: str, stats: dict) -> None:
    with db.session() as conn:
        _clear_index(conn, document_id)
        conn.execute("UPDATE document_tasks SET status = 'failed', error_code = ?, error_message = ?, stats = ?, "
                     "finished_at = datetime('now') WHERE id = ?", (code, message, db.dumps(stats), task_id))
        conn.execute("UPDATE documents SET status = 'failed', error_code = ?, error_message = ?, "
                     "updated_at = datetime('now') WHERE id = ?", (code, message, document_id))


def delete_document(conn: sqlite3.Connection, document: dict, user_id: int) -> None:
    """Remove a document from retrieval. Answer evidence keeps its own excerpt snapshot."""
    _clear_index(conn, document["id"])
    conn.execute("UPDATE documents SET status = 'deleted', deleted_at = datetime('now'), updated_at = datetime('now') "
                 "WHERE id = ?", (document["id"],))
    db.audit(conn, user_id, document["project_id"], "document.delete", f"document:{document['id']}")


def _vector_path(project_id: int, strategy: str) -> Path:
    return settings.vector_dir / f"project-{project_id}-{strategy}.npz"


def rebuild_vectors(project_id: int, include_running: bool = False) -> dict:
    lock = _project_locks.setdefault(project_id, threading.Lock())
    result = {}
    with lock:
        with db.session() as conn:
            for strategy in STRATEGIES:
                found = conn.execute(
                    "SELECT c.id, c.text FROM chunks c JOIN documents d ON d.id = c.document_id "
                    "WHERE c.project_id = ? AND c.strategy = ? AND d.deleted_at IS NULL AND d.status IN (?, ?) ORDER BY c.id",
                    (project_id, strategy, "indexed", "running" if include_running else "indexed")).fetchall()
                path = _vector_path(project_id, strategy)
                model = vectors.fit([r[0] for r in found], [r[1] for r in found])
                if model is None:
                    path.unlink(missing_ok=True)
                else:
                    model.save(path)
                _model_cache.pop((project_id, strategy), None)
                result[strategy] = {"chunks": len(found), "dims": model.dims if model else 0}
    return result


def vector_model(project_id: int, strategy: str) -> vectors.VectorModel | None:
    path = _vector_path(project_id, strategy)
    if not path.is_file():
        return None
    mtime = path.stat().st_mtime
    cached = _model_cache.get((project_id, strategy))
    if cached and cached[0] == mtime:
        return cached[1]
    model = vectors.VectorModel.load(path)
    _model_cache[(project_id, strategy)] = (mtime, model)
    return model


def enrich_metadata(document_id: int) -> None:
    """Optional Crossref lookup by title. Accepts a match only when the titles agree closely."""
    import difflib
    import httpx

    with db.session() as conn:
        document = db.row(conn, "SELECT id, title, year, doi FROM documents WHERE id = ?", (document_id,))
    if not document or len(document["title"].split()) < 4:
        return
    try:
        response = httpx.get("https://api.crossref.org/works", params={"query.bibliographic": document["title"], "rows": 1},
                             timeout=8, headers={"User-Agent": "paper-research-assistant/1.0"})
        response.raise_for_status()
        items = response.json().get("message", {}).get("items", [])
    except (httpx.HTTPError, ValueError):
        return
    if not items or not items[0].get("title"):
        return
    item = items[0]
    if difflib.SequenceMatcher(None, item["title"][0].lower(), document["title"].lower()).ratio() < 0.9:
        return
    year = (item.get("issued", {}).get("date-parts") or [[None]])[0][0]
    authors = ", ".join(f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get("author", [])[:6])
    with db.session() as conn:
        conn.execute("UPDATE documents SET doi = COALESCE(NULLIF(doi, ''), ?), year = COALESCE(year, ?), "
                     "authors = CASE WHEN authors = '' THEN ? ELSE authors END, venue = CASE WHEN venue = '' THEN ? ELSE venue END, "
                     "metadata_source = 'crossref' WHERE id = ?",
                     (item.get("DOI", ""), year, authors, (item.get("container-title") or [""])[0], document_id))


def load_manifest() -> list[dict]:
    path = settings.demo_papers_dir / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []

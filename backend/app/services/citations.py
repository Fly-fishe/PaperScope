"""Citation verification: reopen the stored source file, check its SHA-256, re-extract the cited
location with the same reader and confirm the excerpt sits at the recorded offset."""

from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import sqlite3

from ..algorithms.text import normalize
from ..config import settings
from .parsers import ParseError, parse


@lru_cache(maxsize=64)
def _file_digest(path: str, mtime: float) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


@lru_cache(maxsize=512)
def _unit_text(path: str, file_type: str, unit: int, mtime: float) -> str | None:
    if file_type == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        if not 1 <= unit <= len(reader.pages):
            return None
        return normalize(reader.pages[unit - 1].extract_text() or "")
    try:
        units = parse(Path(path), file_type).units
    except ParseError:
        return None
    return units[unit - 1].text if 1 <= unit <= len(units) else None


def verify(document: dict | None, evidence: dict) -> dict:
    """Return {"verified": bool, "checks": {...}} for one evidence record."""
    checks = {"document_available": False, "checksum": False, "location": False, "excerpt_at_offset": False}
    if not document or document.get("deleted_at"):
        return {"verified": False, "checks": checks, "reason": "source document was deleted"}
    path = settings.upload_dir / document["storage_name"]
    if not path.is_file():
        return {"verified": False, "checks": checks, "reason": "stored file missing"}
    checks["document_available"] = True
    mtime = path.stat().st_mtime
    checks["checksum"] = _file_digest(str(path), mtime) == evidence["document_sha256"]
    text = _unit_text(str(path), document["file_type"], evidence["page"], mtime)
    checks["location"] = text is not None
    if text is not None:
        checks["excerpt_at_offset"] = text[evidence["char_start"]:evidence["char_end"]] == evidence["excerpt"]
    verified = all(checks.values())
    return {"verified": verified, "checks": checks,
            "reason": "excerpt re-extracted from the source file at the recorded offset" if verified else "check failed"}


def verify_id(conn: sqlite3.Connection, evidence_id: str) -> dict:
    evidence = dict(conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone())
    document = conn.execute("SELECT * FROM documents WHERE id = ?", (evidence["document_id"],)).fetchone()
    return verify(dict(document) if document else None, evidence)

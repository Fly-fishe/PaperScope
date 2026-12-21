from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import db
from ..config import settings
from ..security import api_error, current_user, get_conn, require_project
from ..services import citations, ingest, knowledge

router = APIRouter(prefix="/projects/{project_id}", tags=["documents"])
MAX_FILES_PER_REQUEST = 30


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    authors: str | None = Field(default=None, max_length=500)
    year: int | None = Field(default=None, ge=1900, le=2100)
    venue: str | None = Field(default=None, max_length=200)
    tags: list[str] | None = Field(default=None, max_length=20)


def _document(conn: sqlite3.Connection, project_id: int, document_id: int, include_deleted: bool = False) -> dict:
    found = db.row(conn, "SELECT * FROM documents WHERE id = ? AND project_id = ?", (document_id, project_id))
    if not found or (found["deleted_at"] and not include_deleted):
        raise api_error(404, "document_not_found", "Document not found in this project.")
    found["tags"] = json.loads(found["tags"])
    return found


@router.get("/documents")
def list_documents(project_id: int, tag: str | None = None, year: int | None = None, status: str | None = None,
                   q: str | None = None, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    found = db.rows(conn, """
        SELECT d.id, d.title, d.authors, d.year, d.venue, d.doi, d.url, d.tags, d.file_name, d.file_type, d.size_bytes,
               d.pages, d.location_unit, d.status, d.error_code, d.error_message, d.doc_type, d.metadata_source,
               d.created_at, d.updated_at,
               (SELECT COUNT(*) FROM chunks c WHERE c.document_id = d.id AND c.strategy = p.chunk_strategy) AS chunks,
               (SELECT id FROM document_tasks t WHERE t.document_id = d.id ORDER BY t.id DESC LIMIT 1) AS task_id
        FROM documents d JOIN projects p ON p.id = d.project_id
        WHERE d.project_id = ? AND d.deleted_at IS NULL ORDER BY d.year DESC, d.id""", (project_id,))
    reading={r["document_id"]:r for r in db.rows(conn,"SELECT document_id,page,favorite FROM reading_state WHERE user_id=?",(user["id"],))}
    for item in found:
        item["tags"] = json.loads(item["tags"])
        item["reading"]=reading.get(item["id"],{"page":1,"favorite":False})
    if tag:
        found = [d for d in found if tag in d["tags"]]
    if year:
        found = [d for d in found if d["year"] == year]
    if status:
        found = [d for d in found if d["status"] == status]
    if q:
        needle = q.lower()
        found = [d for d in found if needle in (d["title"] + " " + d["authors"]).lower()]
    return found


@router.post("/documents", status_code=202)
async def upload(project_id: int, background: BackgroundTasks, files: list[UploadFile] = File(...),
                 user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise api_error(413, "too_many_files", f"Upload at most {MAX_FILES_PER_REQUEST} files at a time.")
    accepted, rejected, tasks = [], [], []
    for upload_file in files:
        data = await upload_file.read(settings.max_upload_bytes + 1)
        try:
            document, task_id = ingest.create_document(conn, project_id, user["id"], upload_file.filename or "upload", data)
        except ingest.IngestError as error:
            rejected.append({"file": upload_file.filename, "code": error.code, "message": error.message, **error.extra})
            continue
        accepted.append({"document_id": document["id"], "file": document["file_name"], "task_id": task_id})
        tasks.append(task_id)
    conn.commit()
    if tasks:
        background.add_task(ingest.run_tasks, tasks)
    if not accepted and len(rejected) == 1:
        error = rejected[0]
        status = {"duplicate": 409, "file_too_large": 413, "unsupported_type": 415, "signature_mismatch": 415}.get(error["code"], 400)
        raise api_error(status, error["code"], error["message"], **{k: v for k, v in error.items() if k not in {"code", "message"}})
    return {"accepted": accepted, "rejected": rejected}


@router.get("/documents/{document_id}")
def get_document(project_id: int, document_id: int, user: dict = Depends(current_user),
                 conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    document = _document(conn, project_id, document_id)
    document.pop("storage_name")
    document["tasks"] = db.rows(conn, "SELECT * FROM document_tasks WHERE document_id = ? ORDER BY id DESC LIMIT 5", (document_id,))
    for task in document["tasks"]:
        task["stats"] = json.loads(task["stats"])
    document["sections"] = db.rows(conn, "SELECT strategy, section, COUNT(*) AS chunks, ROUND(AVG(n_words), 1) AS avg_words "
                                         "FROM chunks WHERE document_id = ? GROUP BY strategy, section ORDER BY strategy, chunks DESC",
                                   (document_id,))
    document["page_labels"] = db.rows(conn, "SELECT page, label, LENGTH(text) AS characters FROM pages WHERE document_id = ? ORDER BY page",
                                      (document_id,))
    return document


@router.patch("/documents/{document_id}")
def update_document(project_id: int, document_id: int, body: DocumentPatch, user: dict = Depends(current_user),
                    conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    _document(conn, project_id, document_id)
    changes = body.model_dump(exclude_none=True)
    if "tags" in changes:
        changes["tags"] = db.dumps(sorted({t.strip() for t in changes["tags"] if t.strip()}))
    if changes:
        conn.execute(f"UPDATE documents SET {', '.join(f'{k} = ?' for k in changes)}, metadata_source = "
                     f"CASE WHEN metadata_source = 'file' THEN 'user' ELSE metadata_source END, updated_at = datetime('now') "
                     f"WHERE id = ?", (*changes.values(), document_id))
    knowledge.sync_project(conn, project_id)
    return get_document(project_id, document_id, user, conn)


@router.delete("/documents/{document_id}")
def delete_document(project_id: int, document_id: int, background: BackgroundTasks, user: dict = Depends(current_user),
                    conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    document = _document(conn, project_id, document_id)
    ingest.delete_document(conn, document, user["id"])
    knowledge.sync_project(conn, project_id)
    conn.commit()
    background.add_task(ingest.rebuild_vectors, project_id)
    return {"ok": True}


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex(project_id: int, document_id: int, background: BackgroundTasks, user: dict = Depends(current_user),
            conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    document = _document(conn, project_id, document_id)
    if document["status"] in {"queued", "running"}:
        raise api_error(409, "task_running", "This document is already being indexed.")
    task_id = ingest.queue_task(conn, document_id, project_id, "reindex")
    db.audit(conn, user["id"], project_id, "document.reindex", f"document:{document_id}")
    conn.commit()
    background.add_task(ingest.run_tasks, [task_id])
    return {"task_id": task_id}


@router.get("/tasks/{task_id}")
def get_task(project_id: int, task_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    task = db.row(conn, "SELECT * FROM document_tasks WHERE id = ? AND project_id = ?", (task_id, project_id))
    if not task:
        raise api_error(404, "task_not_found", "Task not found.")
    task["stats"] = json.loads(task["stats"])
    return task


@router.get("/documents/{document_id}/pages/{page}")
def get_page(project_id: int, document_id: int, page: int, user: dict = Depends(current_user),
             conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    document = _document(conn, project_id, document_id)
    found = db.row(conn, "SELECT page, label, text FROM pages WHERE document_id = ? AND page = ?", (document_id, page))
    if not found:
        raise api_error(404, "page_not_found", f"{document['location_unit']} {page} does not exist (1–{document['pages']}).")
    return {**found, "document_id": document_id, "title": document["title"], "pages": document["pages"],
            "location_unit": document["location_unit"]}


@router.get("/documents/{document_id}/file")
def get_file(project_id: int, document_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    document = _document(conn, project_id, document_id, include_deleted=True)
    if document["deleted_at"]:
        raise api_error(404, "document_not_found", "Document not found in this project.")
    path = settings.upload_dir / document["storage_name"]
    if not path.is_file():
        raise api_error(404, "file_missing", "The stored file is missing.")
    media = {"pdf": "application/pdf", "html": "text/html", "markdown": "text/markdown", "text": "text/plain"}
    return FileResponse(path, media_type=media.get(document["file_type"], "application/octet-stream"),
                        filename=document["file_name"], content_disposition_type="inline",
                        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@router.get("/evidence/{evidence_id}")
def get_evidence(project_id: int, evidence_id: str, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    evidence = db.row(conn, "SELECT * FROM evidence WHERE id = ? AND project_id = ?", (evidence_id, project_id))
    if not evidence:
        raise api_error(404, "evidence_not_found", "Evidence not found.")
    evidence["scores"] = json.loads(evidence["scores"])
    document = db.row(conn, "SELECT * FROM documents WHERE id = ?", (evidence["document_id"],))
    evidence["verification"] = citations.verify(document, evidence)
    evidence["document_available"] = bool(document and not document["deleted_at"])
    return evidence

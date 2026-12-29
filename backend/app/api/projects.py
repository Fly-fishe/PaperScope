from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field

from .. import db
from ..config import settings
from ..security import api_error, current_user, get_conn, require_project
from ..services import ingest

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    chunk_strategy: Literal["fixed", "structural"] | None = None


class MemberIn(BaseModel):
    email: str
    role: Literal["editor", "viewer"] = "viewer"


PROJECT_STATS = """
SELECT p.*, m.role AS my_role,
  (SELECT COUNT(*) FROM documents d WHERE d.project_id = p.id AND d.deleted_at IS NULL) AS documents,
  (SELECT COUNT(*) FROM documents d WHERE d.project_id = p.id AND d.status = 'indexed' AND d.deleted_at IS NULL) AS indexed,
  (SELECT COUNT(*) FROM messages q WHERE q.project_id = p.id AND q.role = 'assistant') AS answers,
  (SELECT MAX(x) FROM (SELECT MAX(updated_at) AS x FROM documents WHERE project_id = p.id
                       UNION ALL SELECT MAX(updated_at) FROM conversations WHERE project_id = p.id
                       UNION ALL SELECT p.updated_at)) AS last_activity
FROM projects p JOIN project_members m ON m.project_id = p.id AND m.user_id = ?
"""


@router.get("")
def list_projects(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    return db.rows(conn, PROJECT_STATS + " ORDER BY last_activity DESC", (user["id"],))


def _create(
    conn: sqlite3.Connection,
    user: dict,
    name: str,
    description: str,
    name_en: str | None = None,
    description_en: str | None = None,
) -> int:
    project_id = conn.execute(
        "INSERT INTO projects(name, description, owner_id, name_en, description_en) VALUES (?, ?, ?, ?, ?)",
        (name, description, user["id"], name_en, description_en),
    ).lastrowid
    conn.execute("INSERT INTO project_members(project_id, user_id, role) VALUES (?, ?, 'owner')", (project_id, user["id"]))
    db.audit(conn, user["id"], project_id, "project.create")
    return project_id


@router.post("", status_code=201)
def create_project(body: ProjectIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    project_id = _create(conn, user, body.name.strip(), body.description.strip())
    return db.row(conn, PROJECT_STATS + " WHERE p.id = ?", (user["id"], project_id))


@router.post("/demo", status_code=201)
def import_demo(background: BackgroundTasks, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    """Create a project from the bundled demonstration papers (see data/demo_papers/manifest.json)."""
    manifest = ingest.load_manifest()
    available = [entry for entry in manifest if (settings.demo_papers_dir / entry["file"]).is_file()]
    if not available:
        raise api_error(404, "demo_papers_missing", "Demo papers are missing. Run scripts/fetch_demo_papers.py first.")
    project_id = _create(
        conn,
        user,
        "检索增强生成（RAG）文献库",
        f"{len(available)} 篇检索与检索增强生成论文（2020–2024），用于演示五个模块。",
        name_en="Retrieval-Augmented Generation (RAG) Literature Library",
        description_en=(
            f"{len(available)} retrieval and retrieval-augmented generation papers (2020–2024) "
            "for demonstrating the five modules."
        ),
    )
    tasks = []
    for entry in available:
        data = (settings.demo_papers_dir / entry["file"]).read_bytes()
        _, task_id = ingest.create_document(conn, project_id, user["id"], entry["file"], data, entry)
        tasks.append(task_id)
    conn.commit()
    background.add_task(ingest.run_tasks, tasks)
    return {**db.row(conn, PROJECT_STATS + " WHERE p.id = ?", (user["id"], project_id)), "tasks": tasks}


@router.get("/{project_id}")
def get_project(project_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    project = db.row(conn, PROJECT_STATS + " WHERE p.id = ?", (user["id"], project_id))
    if project is None:  # admin viewing a project they are not a member of
        project = require_project(conn, user, project_id)
    project["members"] = db.rows(conn, "SELECT u.id, u.username, u.email, m.role FROM project_members m "
                                       "JOIN users u ON u.id = m.user_id WHERE m.project_id = ?", (project_id,))
    return project


@router.patch("/{project_id}")
def update_project(project_id: int, body: ProjectPatch, user: dict = Depends(current_user),
                   conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "owner")
    changes = body.model_dump(exclude_none=True)
    if "name" in changes:
        changes["name_en"] = None
    if "description" in changes:
        changes["description_en"] = None
    if changes:
        conn.execute(f"UPDATE projects SET {', '.join(f'{k} = ?' for k in changes)}, updated_at = datetime('now') "
                     f"WHERE id = ?", (*changes.values(), project_id))
        db.audit(conn, user["id"], project_id, "project.update", ",".join(changes))
    return get_project(project_id, user, conn)


@router.delete("/{project_id}")
def delete_project(project_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "owner")
    files = [r[0] for r in conn.execute("SELECT storage_name FROM documents WHERE project_id = ?", (project_id,))]
    conn.execute("DELETE FROM chunks_fts WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM chunks WHERE project_id = ?", (project_id,))
    conn.execute(
        "DELETE FROM citations WHERE evidence_id IN (SELECT id FROM evidence WHERE project_id = ?) "
        "OR message_id IN (SELECT id FROM messages WHERE project_id = ?)",
        (project_id, project_id),
    )
    conn.execute("DELETE FROM evidence WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    db.audit(conn, user["id"], project_id, "project.delete")
    conn.commit()
    for name in files:
        (settings.upload_dir / name).unlink(missing_ok=True)
    for strategy in ingest.STRATEGIES:
        (settings.vector_dir / f"project-{project_id}-{strategy}.npz").unlink(missing_ok=True)
        (settings.vector_dir / f"semantic-{project_id}-{strategy}.npz").unlink(missing_ok=True)
    return {"ok": True}


@router.post("/{project_id}/members", status_code=201)
def add_member(project_id: int, body: MemberIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "owner")
    member = db.row(conn, "SELECT id FROM users WHERE email = ?", (body.email.strip().lower(),))
    if not member:
        raise api_error(404, "user_not_found", "No account uses that email.")
    conn.execute("INSERT INTO project_members(project_id, user_id, role) VALUES (?, ?, ?) "
                 "ON CONFLICT(project_id, user_id) DO UPDATE SET role = excluded.role WHERE role != 'owner'",
                 (project_id, member["id"], body.role))
    db.audit(conn, user["id"], project_id, "project.member", f"user:{member['id']}:{body.role}")
    return {"ok": True}

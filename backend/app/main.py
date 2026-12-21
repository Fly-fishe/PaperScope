"""FastAPI application: `/api/v1` routes plus the built Vue front end."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .api import analysis, auth, documents, projects, system, knowledge
from .config import settings
from .security import hash_password
from .services import knowledge as knowledge_service

log = logging.getLogger(__name__)


def init_database() -> None:
    """Apply migrations, seed the demo account and requeue tasks interrupted by a restart."""
    with db.session() as conn:
        applied = db.migrate(conn)
        if applied:
            log.info("Applied migrations: %s", ", ".join(applied))
        for project in db.rows(conn, "SELECT id FROM projects"):
            knowledge_service.sync_project(conn, project['id'])
        conn.execute("UPDATE knowledge_jobs SET state='failed',error='Server interrupted; submit again' WHERE state IN ('running','queued')")
        if not db.row(conn, "SELECT id FROM users WHERE email = ?", (settings.demo_email,)):
            conn.execute("INSERT INTO users(username, email, password_hash, role) VALUES ('demo', ?, ?, 'admin')",
                         (settings.demo_email, hash_password(settings.demo_password)))
        conn.execute("UPDATE document_tasks SET status = 'failed', error_code = 'interrupted', "
                     "error_message = 'The server restarted during indexing. Re-index the document.', "
                     "finished_at = datetime('now') WHERE status IN ('queued', 'running')")
        conn.execute("UPDATE documents SET status = 'failed', error_code = 'interrupted', "
                     "error_message = 'The server restarted during indexing. Re-index the document.' "
                     "WHERE status IN ('queued', 'running')")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    yield


app = FastAPI(title="科研文献多源证据问答与分析系统", version="1.0.0", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json")
if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(HTTPException)
async def http_error(_: Request, error: HTTPException):
    detail = error.detail if isinstance(error.detail, dict) else {"code": "http_error", "message": str(error.detail)}
    return JSONResponse({"error": detail}, status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, error: RequestValidationError):
    first = error.errors()[0] if error.errors() else {}
    field = ".".join(str(part) for part in first.get("loc", [])[1:])
    return JSONResponse({"error": {"code": "invalid_request", "message": f"{field}: {first.get('msg', 'invalid value')}",
                                   "fields": [".".join(map(str, e["loc"][1:])) for e in error.errors()]}}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(_: Request, error: Exception):
    log.exception("Unhandled error")
    return JSONResponse({"error": {"code": "internal_error", "message": "An unexpected error occurred."}}, status_code=500)


for router in (auth.router, projects.router, documents.router, analysis.router, system.router, knowledge.router):
    app.include_router(router, prefix="/api/v1")


if (settings.frontend_dist / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=settings.frontend_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, {"code": "not_found", "message": "Unknown API route."})
        candidate = (settings.frontend_dist / path).resolve()
        if path and candidate.is_file() and settings.frontend_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(settings.frontend_dist / "index.html")

"""Password hashing, session tokens and project permissions."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from hashlib import pbkdf2_hmac, sha256
import hmac
import secrets
import sqlite3

from fastapi import Depends, Header, HTTPException

from . import db
from .config import settings

ITERATIONS = 240_000
ROLE_RANK = {"viewer": 1, "editor": 2, "owner": 3}


def api_error(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()
    return f"pbkdf2_sha256${ITERATIONS}${salt}${digest}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, digest = stored.split("$")
    except ValueError:
        return False
    candidate = pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations)).hex()
    return hmac.compare_digest(candidate, digest)


def _token_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=settings.session_hours)
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (datetime.now(timezone.utc).isoformat(),))
    conn.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                 (_token_hash(token), user_id, expires.isoformat()))
    return token


def end_session(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def get_conn() -> Iterator[sqlite3.Connection]:
    with db.session() as conn:
        yield conn


def bearer(authorization: str = Header(default="")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise api_error(401, "unauthenticated", "Sign in to continue.")
    return token


def current_user(token: str = Depends(bearer), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    found = db.row(conn, "SELECT u.id, u.username, u.email, u.role, s.expires_at FROM sessions s "
                         "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?", (_token_hash(token),))
    if not found or found["expires_at"] < datetime.now(timezone.utc).isoformat():
        raise api_error(401, "session_expired", "Your session has expired. Sign in again.")
    found.pop("expires_at")
    return found


def project_role(conn: sqlite3.Connection, user: dict, project_id: int) -> str | None:
    if user["role"] == "admin" and db.row(conn, "SELECT 1 AS x FROM projects WHERE id = ?", (project_id,)):
        return "owner"
    found = conn.execute("SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
                         (project_id, user["id"])).fetchone()
    return found[0] if found else None


def require_project(conn: sqlite3.Connection, user: dict, project_id: int, need: str = "viewer") -> dict:
    """Return the project if the user holds at least `need`; unknown and foreign projects both look missing."""
    role = project_role(conn, user, project_id)
    if role is None:
        raise api_error(404, "project_not_found", "Project not found.")
    if ROLE_RANK[role] < ROLE_RANK[need]:
        raise api_error(403, "forbidden", f"This action needs the {need} role in the project.")
    project = db.row(conn, "SELECT * FROM projects WHERE id = ?", (project_id,))
    project["my_role"] = role
    return project

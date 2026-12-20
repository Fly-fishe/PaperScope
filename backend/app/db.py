"""SQLite access and versioned migrations."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any

from .config import settings

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate(conn: sqlite3.Connection) -> list[str]:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, "
                 "applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    done = []
    for script in sorted(MIGRATIONS.glob("*.sql")):
        if script.stem in applied:
            continue
        conn.executescript("BEGIN;" + script.read_text(encoding="utf-8")
                           + f";INSERT INTO schema_migrations(version) VALUES ('{script.stem}');COMMIT;")
        done.append(script.stem)
    return done


def row(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    found = conn.execute(sql, params).fetchone()
    return dict(found) if found else None


def rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    return [dict(item) for item in conn.execute(sql, params)]


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def audit(conn: sqlite3.Connection, user_id: int | None, project_id: int | None, action: str, target: str = "") -> None:
    conn.execute("INSERT INTO audit_log(user_id, project_id, action, target) VALUES (?, ?, ?, ?)",
                 (user_id, project_id, action, target))

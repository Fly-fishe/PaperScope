from __future__ import annotations

from importlib.metadata import version
import json
import re
import sqlite3
import subprocess
import sys

from fastapi import APIRouter, BackgroundTasks, Depends

from .. import db
from ..config import PROJECT_ROOT, settings
from ..paperqa_adapter import paperqa
from ..security import api_error, current_user, get_conn

router = APIRouter(tags=["system"])
RUN_ID = re.compile(r"^[\w\-]+$")


def _results_dir():
    return settings.evaluation_dir / "results"


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/system")
def system(user: dict = Depends(current_user)):
    return {
        "engines": {"extractive": True, "llm": settings.llm_configured, "paperqa": paperqa.available()},
        "llm_model": settings.llm_model if settings.llm_configured else None,
        "max_upload_mb": settings.max_upload_bytes // (1024 * 1024),
        "versions": {name: version(name) for name in ("fastapi", "pypdf", "numpy", "scipy")},
        "sqlite": sqlite3.sqlite_version, "python": sys.version.split()[0],
        "open_source": [{"name": "PaperQA2", "license": "Apache-2.0", "use": "optional answer engine via isolated adapter"},
                        {"name": "SQLite FTS5", "license": "Public domain", "use": "BM25 full-text index"},
                        {"name": "pypdf", "license": "BSD-3-Clause", "use": "PDF text extraction"},
                        {"name": "FastAPI", "license": "MIT", "use": "HTTP API"},
                        {"name": "NumPy / SciPy", "license": "BSD-3-Clause", "use": "latent vectors (TF-IDF + SVD)"}],
    }


@router.get("/evaluation/runs")
def list_runs(user: dict = Depends(current_user)):
    runs = []
    for path in sorted(_results_dir().glob("*.json"), reverse=True):
        if path.stem == "latest":
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        runs.append({"id": path.stem, "created_at": data.get("created_at"), "elapsed_ms": data.get("elapsed_ms"),
                     "corpus": data.get("corpus")})
    return runs


@router.get("/evaluation/runs/{run_id}")
def get_run(run_id: str, user: dict = Depends(current_user)):
    if not RUN_ID.match(run_id):
        raise api_error(400, "invalid_run_id", "Invalid run id.")
    path = _results_dir() / f"{run_id}.json"
    if not path.is_file():
        raise api_error(404, "run_not_found", "No experiment results yet. Run experiments/run_all.py." if run_id == "latest"
                        else "Experiment run not found.")
    return json.loads(path.read_text(encoding="utf-8"))


def _run_experiments():
    subprocess.run([sys.executable, str(PROJECT_ROOT / "experiments/run_all.py")], cwd=PROJECT_ROOT, timeout=3600,
                   capture_output=True)


@router.post("/evaluation/runs", status_code=202)
def start_run(background: BackgroundTasks, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    if user["role"] != "admin":
        raise api_error(403, "forbidden", "Only administrators can start an experiment run.")
    db.audit(conn, user["id"], None, "evaluation.start")
    background.add_task(_run_experiments)
    return {"started": True}

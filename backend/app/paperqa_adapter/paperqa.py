"""PaperQA2 adapter. Runs `paperqa_worker.py` with the interpreter from `PAPERQA_PYTHON` and maps the
contexts PaperQA2 retrieved back onto our own evidence candidates (same document and page). Statements
are only kept when they can be tied to such a candidate; otherwise the caller falls back or reports
`model_unavailable`."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from ..config import settings
from . import ModelUnavailable

WORKER = Path(__file__).with_name("paperqa_worker.py")


def available() -> bool:
    return bool(settings.paperqa_python) and Path(settings.paperqa_python).is_file()


def answer(question: str, files: list[dict], timeout: float = 180) -> dict:
    """`files`: [{"path", "document_id", "citation"}] -> {"answer", "contexts": [{"document_id", "pages", "text"}]}"""
    if not available():
        raise ModelUnavailable("PaperQA2 is not configured (set PAPERQA_PYTHON to its virtual environment's python).")
    payload = json.dumps({"question": question, "files": files, "model": settings.llm_model,
                          "api_base": settings.llm_base_url})
    try:
        completed = subprocess.run([settings.paperqa_python, "-I", str(WORKER)], input=payload, capture_output=True,
                                   text=True, timeout=timeout, encoding="utf-8")
    except subprocess.TimeoutExpired as error:
        raise ModelUnavailable(f"PaperQA2 did not finish within {timeout:.0f} s.") from error
    if completed.returncode != 0:
        raise ModelUnavailable("PaperQA2 failed: " + (completed.stderr.strip().splitlines() or ["unknown error"])[-1][:200])
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as error:
        raise ModelUnavailable("PaperQA2 returned unreadable output.") from error

"""Runtime settings read from environment variables and an optional `.env` file."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    path = Path(value) if value else default
    return path if path.is_absolute() else PROJECT_ROOT / path


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    db_path: Path
    upload_dir: Path
    vector_dir: Path
    demo_papers_dir: Path
    evaluation_dir: Path
    frontend_dist: Path
    max_upload_bytes: int
    session_hours: int
    allow_registration: bool
    demo_email: str
    demo_password: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_timeout: float
    paperqa_python: str
    metadata_lookup: bool
    cors_origins: list[str] = field(default_factory=list)

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)


def load_settings() -> Settings:
    _load_dotenv(PROJECT_ROOT / ".env")
    data_dir = _path("DATA_DIR", PROJECT_ROOT / "data")
    return Settings(
        data_dir=data_dir,
        db_path=_path("DB_PATH", data_dir / "app.sqlite3"),
        upload_dir=_path("UPLOAD_DIR", data_dir / "uploads"),
        vector_dir=_path("VECTOR_DIR", data_dir / "vectors"),
        demo_papers_dir=_path("DEMO_PAPERS_DIR", PROJECT_ROOT / "data/demo_papers"),
        evaluation_dir=_path("EVALUATION_DIR", PROJECT_ROOT / "data/evaluation"),
        frontend_dist=_path("FRONTEND_DIST", PROJECT_ROOT / "frontend/dist"),
        max_upload_bytes=int(os.environ.get("MAX_UPLOAD_MB", "25")) * 1024 * 1024,
        session_hours=int(os.environ.get("SESSION_HOURS", "72")),
        allow_registration=_flag("ALLOW_REGISTRATION", True),
        demo_email=os.environ.get("DEMO_EMAIL", "demo@example.com"),
        demo_password=os.environ.get("DEMO_PASSWORD", "demo12345"),
        llm_base_url=os.environ.get("LLM_BASE_URL", "").rstrip("/"),
        llm_api_key=os.environ.get("LLM_API_KEY", ""),
        llm_model=os.environ.get("LLM_MODEL", ""),
        llm_timeout=float(os.environ.get("LLM_TIMEOUT", "60")),
        paperqa_python=os.environ.get("PAPERQA_PYTHON", ""),
        metadata_lookup=_flag("METADATA_LOOKUP", False),
        cors_origins=[o for o in os.environ.get("CORS_ORIGINS", "").split(",") if o],
    )


settings = load_settings()

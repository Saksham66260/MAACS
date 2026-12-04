import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MAACS_", env_file=str(PROJECT_ROOT / ".env"), extra="ignore")

    app_name: str = "MAACS"
    environment: str = "development"
    secret_key: str | None = None
    access_token_minutes: int = 720
    storage_dir: Path = PROJECT_ROOT / "storage"
    database_url: str | None = None
    task_backend: str = "thread"
    worker_threads: int = 2
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    job_max_attempts: int = 3
    max_upload_mb: int = 60
    allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    admin_email: str = "admin@maacs.health"
    admin_password: str = "Admin@12345"
    admin_name: str = "System Administrator"
    allow_registration: bool = False
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist"
    preload_models: bool = True
    login_max_failures: int = 5
    login_lock_minutes: int = 10

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value):
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                import json

                return json.loads(text)
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @property
    def resolved_database_url(self):
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.storage_dir / 'maacs.db').as_posix()}"

    @property
    def scans_dir(self):
        return self.storage_dir / "scans"

    @property
    def reports_dir(self):
        return self.storage_dir / "reports"

    def resolved_secret_key(self):
        if self.secret_key:
            return self.secret_key
        key_file = self.storage_dir / ".secret_key"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        if key_file.exists():
            return key_file.read_text(encoding="utf-8").strip()
        key = secrets.token_urlsafe(48)
        key_file.write_text(key, encoding="utf-8")
        return key


@lru_cache(maxsize=1)
def get_settings():
    settings = Settings()
    settings.storage_dir = Path(settings.storage_dir).resolve()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.scans_dir.mkdir(parents=True, exist_ok=True)
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    if not settings.secret_key:
        settings.secret_key = settings.resolved_secret_key()
    return settings

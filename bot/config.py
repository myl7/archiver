"""Application configuration loaded from environment variables / .env file."""

from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Required ──────────────────────────────────────────────
    bot_token: str
    allowed_user_id: int

    # ── Database ──────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./data/app.db"

    # ── Downloads ─────────────────────────────────────────────
    download_root: Path = Path("./downloads")
    worker_count: int = 4
    max_retry: int = 3

    # ── External binaries ─────────────────────────────────────
    bb_down_bin: str = "BBDown"
    curl_bin: str = "curl"

    # ── Optional tweaks ───────────────────────────────────────
    log_level: str = "INFO"
    bbdown_cookie: str | None = None
    curl_user_agent: str | None = None
    task_timeout_seconds: int = 3600  # 1 hour default

    # ── Pagination ────────────────────────────────────────────
    page_size: int = 10

    @field_validator("download_root", mode="before")
    @classmethod
    def _resolve_download_root(cls, v: str | Path) -> Path:
        return Path(v).resolve()


# Singleton – import this everywhere.
settings = Settings()  # type: ignore[call-arg]

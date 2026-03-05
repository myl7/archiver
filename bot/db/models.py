"""Database models using SQLModel."""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlmodel import Column, DateTime, Enum, Field, Index, SQLModel, func


# ── Enums ─────────────────────────────────────────────────────────────────────


class TaskStatus(str, enum.Enum):
    waiting = "waiting"
    downloading = "downloading"
    finished = "finished"
    failed = "failed"
    cancelled = "cancelled"


class DownloaderType(str, enum.Enum):
    bbdown = "bbdown"
    curl = "curl"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ── Main task table ───────────────────────────────────────────────────────────


class DownloadTask(SQLModel, table=True):
    __tablename__ = "download_tasks"  # type: ignore[assignment]
    __table_args__ = (
        Index("ix_status_created", "status", "created_at"),
        Index("ix_chat_id_desc", "chat_id", "id"),
        Index("ix_unique_url", "unique_url"),
    )

    id: int | None = Field(default=None, primary_key=True)
    chat_id: int
    user_id: int
    source_message_id: int
    status_message_id: int | None = None
    source_text: str = ""
    url: str
    url_domain: str = ""
    unique_url: str = ""
    downloader: DownloaderType = Field(sa_column=Column(Enum(DownloaderType)))
    status: TaskStatus = Field(
        default=TaskStatus.waiting,
        sa_column=Column(Enum(TaskStatus), nullable=False, default=TaskStatus.waiting),
    )
    retry_count: int = 0
    max_retry: int = 3
    task_dir: str = ""
    command_line: str = ""
    last_error: str | None = None

    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), server_default=func.now()),
    )
    updated_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now()),
    )
    started_at: datetime | None = None
    finished_at: datetime | None = None


# ── Audit log (optional but recommended) ──────────────────────────────────────


class TaskEvent(SQLModel, table=True):
    __tablename__ = "task_events"  # type: ignore[assignment]

    id: int | None = Field(default=None, primary_key=True)
    task_id: int = Field(index=True)
    from_status: str = ""
    to_status: str = ""
    reason: str = ""
    created_at: datetime = Field(
        default_factory=_utcnow,
        sa_column=Column(DateTime(timezone=True), server_default=func.now()),
    )

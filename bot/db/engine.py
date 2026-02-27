"""Async SQLAlchemy engine and session factory for SQLite."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel

from bot.config import settings

# Ensure the directory for the SQLite file exists.
_db_url = settings.database_url
if _db_url.startswith("sqlite"):
    # Extract the file path from the DSN  (sqlite+aiosqlite:///./data/app.db)
    _parts = _db_url.split("///", 1)
    if len(_parts) == 2 and _parts[1]:
        Path(_parts[1]).parent.mkdir(parents=True, exist_ok=True)

engine = create_async_engine(_db_url, echo=False)

async_session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)  # type: ignore[call-overload]


async def init_db() -> None:
    """Create all tables (idempotent)."""
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)


async def get_session() -> AsyncSession:  # noqa: D401
    """Convenience helper that returns a new session."""
    return async_session_factory()

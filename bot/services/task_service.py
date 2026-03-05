"""Task service – CRUD and state transitions for download tasks."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import func as sa_func, select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import settings
from bot.db.engine import async_session_factory
from bot.db.models import DownloadTask, TaskEvent, TaskStatus
from bot.downloaders.router import choose_downloader

logger = logging.getLogger(__name__)


# ── Status display helpers ────────────────────────────────────────────────────

_STATUS_LABELS: dict[TaskStatus, str] = {
    TaskStatus.waiting: "⏳ 等待下载",
    TaskStatus.downloading: "⬇️ 下载中",
    TaskStatus.finished: "✅ 下载完成",
    TaskStatus.failed: "❌ 下载失败",
    TaskStatus.cancelled: "🚫 已取消",
}


def format_status(task: DownloadTask) -> str:
    """Human-readable status string with retry info."""
    label = _STATUS_LABELS.get(task.status, str(task.status))
    return f"{label} (retry {task.retry_count}/{task.max_retry})"


def task_detail_text(task: DownloadTask) -> str:
    """Full detail text for /get command."""
    lines = [
        f"📋 任务 #{task.id}",
        f"状态: {format_status(task)}",
        f"URL: {task.url}",
        f"下载器: {task.downloader.value}",
        f"目录: {task.task_dir}",
        f"创建: {task.created_at:%Y-%m-%d %H:%M:%S}",
    ]
    if task.started_at:
        lines.append(f"开始: {task.started_at:%Y-%m-%d %H:%M:%S}")
    if task.finished_at:
        lines.append(f"完成: {task.finished_at:%Y-%m-%d %H:%M:%S}")
    if task.last_error:
        lines.append(f"错误: {task.last_error[:300]}")
    if task.command_line:
        lines.append(f"命令: {task.command_line}")
    return "\n".join(lines)


# ── Task creation ─────────────────────────────────────────────────────────────


def _build_task_dir(task_id: int) -> str:
    """Return the absolute path for a task's download directory."""
    now = datetime.now(timezone.utc)
    dirname = f"{now:%Y%m%d}-{task_id}"
    return str(settings.download_root / dirname)


async def create_task(
    chat_id: int,
    user_id: int,
    source_message_id: int,
    url: str,
    source_text: str = "",
    unique_url: str = "",
) -> DownloadTask:
    """Insert a new task in ``waiting`` state and return it."""
    downloader = choose_downloader(url)
    domain = ""
    try:
        domain = urlparse(url).hostname or ""
    except Exception:
        pass

    task = DownloadTask(
        chat_id=chat_id,
        user_id=user_id,
        source_message_id=source_message_id,
        source_text=source_text,
        url=url,
        unique_url=unique_url,
        url_domain=domain,
        downloader=downloader,
        status=TaskStatus.waiting,
        max_retry=settings.max_retry,
    )

    async with async_session_factory() as session:
        session.add(task)
        await session.commit()
        await session.refresh(task)

        # Now that we have the id, create the task directory.
        task.task_dir = _build_task_dir(task.id)  # type: ignore[arg-type]
        Path(task.task_dir).mkdir(parents=True, exist_ok=True)
        session.add(task)
        await session.commit()
        await session.refresh(task)

    logger.info("Task #%s created for %s (downloader=%s)", task.id, url, downloader.value)
    return task


# ── Status transitions ────────────────────────────────────────────────────────


async def _record_event(
    session: AsyncSession,
    task_id: int,
    from_status: str,
    to_status: str,
    reason: str = "",
) -> None:
    event = TaskEvent(
        task_id=task_id,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
    )
    session.add(event)


async def set_status_message_id(task_id: int, message_id: int) -> None:
    """Save the bot's status message id so we can edit it later."""
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task:
            task.status_message_id = message_id
            session.add(task)
            await session.commit()


async def try_claim_task(task_id: int) -> DownloadTask | None:
    """Atomically move a task from ``waiting`` to ``downloading``.

    Returns the updated task, or ``None`` if the task was not in ``waiting``.
    """
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task is None or task.status != TaskStatus.waiting:
            return None
        old = task.status.value
        task.status = TaskStatus.downloading
        task.started_at = datetime.now(timezone.utc)
        session.add(task)
        await _record_event(session, task.id, old, task.status.value, "worker claimed")  # type: ignore[arg-type]
        await session.commit()
        await session.refresh(task)
        return task


async def mark_finished(task_id: int, command_line: str = "") -> DownloadTask | None:
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task is None:
            return None
        old = task.status.value
        task.status = TaskStatus.finished
        task.finished_at = datetime.now(timezone.utc)
        if command_line:
            task.command_line = command_line
        session.add(task)
        await _record_event(session, task.id, old, task.status.value, "download succeeded")  # type: ignore[arg-type]
        await session.commit()
        await session.refresh(task)
        return task


async def mark_failed_or_retry(
    task_id: int,
    error_message: str = "",
    command_line: str = "",
) -> DownloadTask | None:
    """Handle download failure: retry if under limit, else mark ``failed``."""
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task is None:
            return None
        old = task.status.value
        task.retry_count += 1
        task.last_error = error_message[:1000] if error_message else None
        if command_line:
            task.command_line = command_line
        if task.retry_count < task.max_retry:
            task.status = TaskStatus.waiting
            reason = f"retry {task.retry_count}/{task.max_retry}"
        else:
            task.status = TaskStatus.failed
            task.finished_at = datetime.now(timezone.utc)
            reason = f"max retries reached ({task.retry_count}/{task.max_retry})"
        session.add(task)
        await _record_event(session, task.id, old, task.status.value, reason)  # type: ignore[arg-type]
        await session.commit()
        await session.refresh(task)
        return task


async def cancel_task(task_id: int) -> DownloadTask | None:
    """Cancel a task if it is ``waiting`` or ``downloading``."""
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task is None:
            return None
        if task.status not in (TaskStatus.waiting, TaskStatus.downloading):
            return task  # caller checks status
        old = task.status.value
        task.status = TaskStatus.cancelled
        task.finished_at = datetime.now(timezone.utc)
        session.add(task)
        await _record_event(session, task.id, old, task.status.value, "user cancelled")  # type: ignore[arg-type]
        await session.commit()
        await session.refresh(task)
        return task


async def retry_failed_task(task_id: int, new_url: str) -> DownloadTask | None:
    """Reset a failed task to waiting with a new resolved URL."""
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task is None or task.status != TaskStatus.failed:
            return None
        old = task.status.value
        task.url = new_url
        task.url_domain = urlparse(new_url).hostname or ""
        task.downloader = choose_downloader(new_url)
        task.status = TaskStatus.waiting
        task.retry_count = 0
        task.last_error = None
        task.started_at = None
        task.finished_at = None
        session.add(task)
        await _record_event(session, task.id, old, task.status.value, "retried with new URL")
        await session.commit()
        await session.refresh(task)
        return task


async def retry_task(task_id: int) -> DownloadTask | None:
    """Reset a ``failed`` task back to ``waiting`` with retry_count=0."""
    async with async_session_factory() as session:
        task = await session.get(DownloadTask, task_id)
        if task is None:
            return None
        if task.status != TaskStatus.failed:
            return task  # caller checks status
        old = task.status.value
        task.status = TaskStatus.waiting
        task.retry_count = 0
        task.last_error = None
        task.started_at = None
        task.finished_at = None
        session.add(task)
        await _record_event(session, task.id, old, task.status.value, "user retried")  # type: ignore[arg-type]
        await session.commit()
        await session.refresh(task)
        return task


# ── Queries ───────────────────────────────────────────────────────────────────


async def find_by_unique_url(unique_url: str) -> DownloadTask | None:
    """Return the most relevant existing task for *unique_url*, or None.

    Priority: finished > waiting/downloading > failed.
    Cancelled tasks are ignored.
    """
    if not unique_url:
        return None
    async with async_session_factory() as session:
        stmt = (
            select(DownloadTask)
            .where(
                DownloadTask.unique_url == unique_url,
                DownloadTask.status != TaskStatus.cancelled,
            )
            .order_by(DownloadTask.created_at.desc())
        )
        tasks = list((await session.execute(stmt)).scalars().all())

    if not tasks:
        return None

    # Prefer finished, then active, then failed
    for t in tasks:
        if t.status == TaskStatus.finished:
            return t
    for t in tasks:
        if t.status in (TaskStatus.waiting, TaskStatus.downloading):
            return t
    for t in tasks:
        if t.status == TaskStatus.failed:
            return t
    return None


async def get_task(task_id: int) -> DownloadTask | None:
    async with async_session_factory() as session:
        return await session.get(DownloadTask, task_id)


async def list_tasks(chat_id: int, page: int = 1) -> tuple[list[DownloadTask], int]:
    """Return (tasks, total_count) for a chat, ordered by id DESC, paginated."""
    async with async_session_factory() as session:
        # Total count
        count_stmt = (
            select(sa_func.count()).select_from(DownloadTask).where(DownloadTask.chat_id == chat_id)
        )
        total = (await session.execute(count_stmt)).scalar() or 0

        # Page
        offset = (page - 1) * settings.page_size
        stmt = (
            select(DownloadTask)
            .where(DownloadTask.chat_id == chat_id)
            .order_by(DownloadTask.id.desc())  # type: ignore[union-attr]
            .offset(offset)
            .limit(settings.page_size)
        )
        tasks = list((await session.execute(stmt)).scalars().all())
        return tasks, total


async def get_waiting_tasks() -> list[DownloadTask]:
    """Return all tasks in ``waiting`` state (for queue rebuild on restart)."""
    async with async_session_factory() as session:
        stmt = (
            select(DownloadTask)
            .where(DownloadTask.status == TaskStatus.waiting)
            .order_by(DownloadTask.created_at)
        )
        return list((await session.execute(stmt)).scalars().all())

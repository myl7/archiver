"""Async download worker – consumes task ids from the queue."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from bot.db.models import TaskStatus
from bot.services import dispatcher
from bot.services.task_service import (
    format_status,
    mark_failed_or_retry,
    mark_finished,
    try_claim_task,
)

if TYPE_CHECKING:
    from telegram.ext import Application

logger = logging.getLogger(__name__)


async def _edit_status_message(app: Application, task) -> None:  # type: ignore[type-arg]
    """Best-effort edit of the status message in Telegram."""
    if not task.status_message_id:
        return
    text = f"📋 任务 #{task.id}\n{format_status(task)}\nURL: {task.url}"
    try:
        await app.bot.edit_message_text(
            chat_id=task.chat_id,
            message_id=task.status_message_id,
            text=text,
        )
    except Exception:
        logger.warning("Failed to edit status message for task #%s", task.id, exc_info=True)


async def worker_loop(
    worker_id: int,
    queue: asyncio.Queue[int],
    app: object,
) -> None:
    """Pull task ids from *queue* and process them."""
    logger.info("Worker-%d started", worker_id)
    try:
        while True:
            task_id = await queue.get()
            try:
                await _process(worker_id, task_id, app)  # type: ignore[arg-type]
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Worker-%d unhandled error on task #%s", worker_id, task_id)
            finally:
                queue.task_done()
    except asyncio.CancelledError:
        logger.info("Worker-%d cancelled", worker_id)


async def _process(worker_id: int, task_id: int, app: Application) -> None:  # type: ignore[type-arg]
    """Claim → download → update status."""
    # 1. Claim
    task = await try_claim_task(task_id)
    if task is None:
        logger.debug("Worker-%d: task #%s not claimable, skipping", worker_id, task_id)
        return

    logger.info("Worker-%d: processing task #%s (%s)", worker_id, task_id, task.url)

    # 2. Notify user: downloading
    await _edit_status_message(app, task)

    # 3. Execute download (with subprocess tracking for cancel support)
    result = await _run_with_tracking(task)

    # 4. Update DB + message
    if result.success:
        updated = await mark_finished(task_id, command_line=result.command_line)
    else:
        updated = await mark_failed_or_retry(
            task_id,
            error_message=result.error_message,
            command_line=result.command_line,
        )
        # If it went back to waiting, re-enqueue
        if updated and updated.status == TaskStatus.waiting:
            await dispatcher.enqueue(task_id)

    if updated:
        await _edit_status_message(app, updated)

    logger.info(
        "Worker-%d: task #%s → %s",
        worker_id,
        task_id,
        updated.status.value if updated else "unknown",
    )


async def _run_with_tracking(task):
    """Run the download and register the subprocess for cancellation."""
    from bot.db.models import DownloaderType

    # We need to call the subprocess ourselves so we can register the Process.
    # Re-implement the logic from the downloader modules but capture the Process.
    import asyncio as _asyncio

    from bot.config import settings

    if task.downloader == DownloaderType.bbdown:
        cmd: list[str] = [settings.bb_down_bin, task.url, "--work-dir", task.task_dir]
        if settings.bbdown_cookie:
            cmd.extend(["-c", settings.bbdown_cookie])
        sanitised = [settings.bb_down_bin, task.url, "--work-dir", task.task_dir]
        if settings.bbdown_cookie:
            sanitised.extend(["-c", "***"])
    else:
        from bot.downloaders.curl import _safe_filename

        filename = _safe_filename(task.url)
        output_path = f"{task.task_dir}/{filename}"
        cmd = [
            settings.curl_bin,
            "--fail",
            "--location",
            "--connect-timeout",
            "30",
            "--max-time",
            str(settings.task_timeout_seconds),
            "--output",
            output_path,
        ]
        if settings.curl_user_agent:
            cmd.extend(["--user-agent", settings.curl_user_agent])
        cmd.append(task.url)
        sanitised = list(cmd)

    cmd_str = " ".join(sanitised)

    proc = await _asyncio.create_subprocess_exec(
        *cmd,
        cwd=task.task_dir,
        stdout=_asyncio.subprocess.PIPE,
        stderr=_asyncio.subprocess.PIPE,
    )
    dispatcher.register_process(task.id, proc)
    try:
        stdout, stderr = await proc.communicate()
    finally:
        dispatcher.unregister_process(task.id)

    exit_code = proc.returncode or 0

    from bot.downloaders.base import DownloadResult

    if exit_code != 0:
        err_msg = stderr.decode(errors="replace").strip()[-500:]
        return DownloadResult(
            success=False, exit_code=exit_code, command_line=cmd_str, error_message=err_msg
        )
    return DownloadResult(success=True, exit_code=0, command_line=cmd_str)

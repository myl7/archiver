"""Async dispatcher – manages an asyncio.Queue and N worker tasks."""

from __future__ import annotations

import asyncio
import logging

from bot.config import settings

logger = logging.getLogger(__name__)

# Module-level queue; created once.
_queue: asyncio.Queue[int] = asyncio.Queue()
_workers: list[asyncio.Task[None]] = []

# Track running subprocesses so /cancel can kill them.
_running_processes: dict[int, asyncio.subprocess.Process] = {}


def register_process(task_id: int, proc: asyncio.subprocess.Process) -> None:
    _running_processes[task_id] = proc


def unregister_process(task_id: int) -> None:
    _running_processes.pop(task_id, None)


def kill_process(task_id: int) -> bool:
    """Attempt to terminate the subprocess for a task. Returns True if found."""
    proc = _running_processes.get(task_id)
    if proc is None:
        return False
    try:
        proc.terminate()
    except ProcessLookupError:
        pass
    return True


async def enqueue(task_id: int) -> None:
    """Put a task id on the work queue."""
    await _queue.put(task_id)
    logger.debug("Enqueued task #%s (queue size ~%s)", task_id, _queue.qsize())


async def start_workers(app: object) -> None:
    """Launch *WORKER_COUNT* worker coroutines.

    *app* is the ``telegram.ext.Application`` so workers can call ``bot.edit_message_text``.
    """
    from bot.workers.worker import worker_loop  # late import to avoid circular

    for i in range(settings.worker_count):
        t = asyncio.create_task(worker_loop(i, _queue, app), name=f"worker-{i}")
        _workers.append(t)
    logger.info("Started %d workers", settings.worker_count)


async def stop_workers() -> None:
    """Gracefully stop all workers."""
    for w in _workers:
        w.cancel()
    await asyncio.gather(*_workers, return_exceptions=True)
    _workers.clear()
    logger.info("All workers stopped")


async def rebuild_queue() -> None:
    """Re-enqueue all ``waiting`` tasks from DB (used on restart)."""
    from bot.services.task_service import get_waiting_tasks

    tasks = await get_waiting_tasks()
    for t in tasks:
        await _queue.put(t.id)
    if tasks:
        logger.info("Rebuilt queue with %d waiting tasks", len(tasks))

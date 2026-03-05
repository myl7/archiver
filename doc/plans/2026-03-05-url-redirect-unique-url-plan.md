# URL Redirect Resolution & Unique URL Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Resolve URL redirects before downloading and deduplicate tasks using a normalized unique_url key.

**Architecture:** A URL processing pipeline (resolve -> normalize -> dedup check) runs before task creation. `resolve_url()` uses curl HEAD requests via subprocess. `compute_unique_url()` strips query params for bilibili URLs. Dedup queries the DB by unique_url and either skips, retries a failed task, or creates new.

**Tech Stack:** Python 3.14, asyncio, SQLModel, curl subprocess, pytest

---

### Task 1: Set up test infrastructure

**Files:**
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`
- Modify: `pyproject.toml` (add pytest to dev deps)

**Step 1: Add pytest to dev dependencies**

In `pyproject.toml`, add to `[dependency-groups] dev`:

```toml
[dependency-groups]
dev = [
    "ruff>=0.15.4",
    "pytest>=8.0",
    "pytest-asyncio>=1.0",
]
```

**Step 2: Create test boilerplate**

`tests/__init__.py`: empty file.

`tests/conftest.py`:
```python
"""Shared test fixtures."""
```

**Step 3: Install and verify**

Run: `cd /home/myl/code/tg-url-archiver && uv sync`
Run: `uv run pytest --co -q`
Expected: "no tests ran" (but no import errors)

**Step 4: Commit**

```bash
git add tests/ pyproject.toml
git commit -m "chore: add pytest infrastructure"
```

---

### Task 2: Add BILIBILI_HOSTS and compute_unique_url to utils.py

**Files:**
- Modify: `bot/utils.py`
- Create: `tests/test_utils.py`
- Modify: `bot/downloaders/router.py` (import BILIBILI_HOSTS from utils)

**Step 1: Write the failing tests**

`tests/test_utils.py`:
```python
"""Tests for bot.utils."""

from bot.utils import compute_unique_url


def test_bilibili_strips_query_params():
    url = "https://www.bilibili.com/video/BV1xx411c7XW?spm_id_from=333.999&vd_source=abc123"
    assert compute_unique_url(url) == "https://www.bilibili.com/video/BV1xx411c7XW"


def test_bilibili_strips_fragment():
    url = "https://www.bilibili.com/video/BV1xx411c7XW#reply"
    assert compute_unique_url(url) == "https://www.bilibili.com/video/BV1xx411c7XW"


def test_bilibili_mobile_strips_query():
    url = "https://m.bilibili.com/video/BV1xx411c7XW?from=seo"
    assert compute_unique_url(url) == "https://m.bilibili.com/video/BV1xx411c7XW"


def test_bilibili_b23tv_strips_query():
    url = "https://b23.tv/abcdef?share_medium=web"
    assert compute_unique_url(url) == "https://b23.tv/abcdef"


def test_bilibili_no_query_unchanged():
    url = "https://www.bilibili.com/video/BV1xx411c7XW"
    assert compute_unique_url(url) == url


def test_non_bilibili_keeps_query():
    url = "https://example.com/file.mp4?token=abc123"
    assert compute_unique_url(url) == url


def test_non_bilibili_plain_url():
    url = "https://example.com/page"
    assert compute_unique_url(url) == url
```

**Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_utils.py -v`
Expected: FAIL with `ImportError: cannot import name 'compute_unique_url'`

**Step 3: Implement BILIBILI_HOSTS and compute_unique_url**

Add to `bot/utils.py`:

```python
from urllib.parse import urlparse, urlunparse

BILIBILI_HOSTS = frozenset({
    "bilibili.com",
    "www.bilibili.com",
    "m.bilibili.com",
    "b23.tv",
})


def compute_unique_url(url: str) -> str:
    """Derive a dedup key from *url*.

    For bilibili URLs, strip query parameters and fragment.
    For others, return the URL as-is.
    """
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
    except Exception:
        return url
    if host in BILIBILI_HOSTS:
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return url
```

**Step 4: Update router.py to import from utils**

In `bot/downloaders/router.py`, replace the local `_BILIBILI_HOSTS` with an import:

```python
from bot.utils import BILIBILI_HOSTS
```

And change `if host in _BILIBILI_HOSTS:` to `if host in BILIBILI_HOSTS:`.

Remove the old `_BILIBILI_HOSTS` definition.

**Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/test_utils.py -v`
Expected: all 7 tests PASS

**Step 6: Commit**

```bash
git add bot/utils.py bot/downloaders/router.py tests/test_utils.py
git commit -m "feat: add BILIBILI_HOSTS and compute_unique_url"
```

---

### Task 3: Add resolve_url to utils.py

**Files:**
- Modify: `bot/utils.py`
- Modify: `tests/test_utils.py`

**Step 1: Write the failing tests**

Append to `tests/test_utils.py`:

```python
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from bot.utils import resolve_url


@pytest.mark.asyncio
async def test_resolve_url_follows_redirect():
    """Mock curl to simulate a redirect from b23.tv to bilibili.com."""
    mock_proc = AsyncMock()
    mock_proc.communicate.return_value = (
        b"https://www.bilibili.com/video/BV1xx411c7XW?spm=123",
        b"",
    )
    mock_proc.returncode = 0

    with patch("asyncio.create_subprocess_exec", return_value=mock_proc) as mock_exec:
        result = await resolve_url("https://b23.tv/abcdef")

    assert result == "https://www.bilibili.com/video/BV1xx411c7XW?spm=123"
    mock_exec.assert_called_once()


@pytest.mark.asyncio
async def test_resolve_url_returns_original_on_failure():
    """If curl fails, fall back to the original URL."""
    with patch("asyncio.create_subprocess_exec", side_effect=OSError("curl not found")):
        result = await resolve_url("https://b23.tv/abcdef")

    assert result == "https://b23.tv/abcdef"


@pytest.mark.asyncio
async def test_resolve_url_returns_original_on_empty_output():
    """If curl returns empty stdout, fall back to the original URL."""
    mock_proc = AsyncMock()
    mock_proc.communicate.return_value = (b"", b"")
    mock_proc.returncode = 1

    with patch("asyncio.create_subprocess_exec", return_value=mock_proc):
        result = await resolve_url("https://b23.tv/abcdef")

    assert result == "https://b23.tv/abcdef"
```

**Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_utils.py -v -k resolve`
Expected: FAIL with `ImportError: cannot import name 'resolve_url'`

**Step 3: Implement resolve_url**

Add to `bot/utils.py`:

```python
import asyncio
import logging

from bot.config import settings

logger = logging.getLogger(__name__)


async def resolve_url(url: str) -> str:
    """Follow redirects via curl HEAD and return the final URL."""
    try:
        proc = await asyncio.create_subprocess_exec(
            settings.curl_bin,
            "-sIL",
            "-o",
            "/dev/null",
            "-w",
            "%{url_effective}",
            "--connect-timeout",
            "10",
            "--max-time",
            "15",
            url,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        resolved = stdout.decode().strip()
        if resolved and resolved != url:
            logger.info("Resolved %s -> %s", url, resolved)
        return resolved if resolved else url
    except Exception:
        logger.warning("Failed to resolve URL: %s", url, exc_info=True)
        return url
```

**Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_utils.py -v`
Expected: all 10 tests PASS

**Step 5: Commit**

```bash
git add bot/utils.py tests/test_utils.py
git commit -m "feat: add resolve_url using curl HEAD"
```

---

### Task 4: Add unique_url field to DownloadTask model

**Files:**
- Modify: `bot/db/models.py`

**Step 1: Add the field**

In `bot/db/models.py`, add after the `url_domain` field:

```python
    unique_url: str = ""
```

**Step 2: Verify the app module still imports cleanly**

Run: `uv run python -c "from bot.db.models import DownloadTask; print(DownloadTask.model_fields.keys())"`
Expected: output includes `unique_url`

**Step 3: Commit**

```bash
git add bot/db/models.py
git commit -m "feat: add unique_url field to DownloadTask"
```

Note: existing SQLite databases need the column added manually (`ALTER TABLE download_tasks ADD COLUMN unique_url TEXT DEFAULT ''`) or the DB file deleted to recreate.

---

### Task 5: Add dedup logic to task_service.py

**Files:**
- Modify: `bot/services/task_service.py`

**Step 1: Add find_by_unique_url query**

Add to `bot/services/task_service.py`:

```python
async def find_by_unique_url(unique_url: str) -> DownloadTask | None:
    """Return the most relevant existing task for *unique_url*, or None.

    Priority: finished > waiting/downloading > failed.
    Cancelled tasks are ignored.
    """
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
```

**Step 2: Add retry_failed_task function**

Add to `bot/services/task_service.py`:

```python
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
```

**Step 3: Update create_task to accept unique_url**

Modify `create_task` signature and body:

```python
async def create_task(
    chat_id: int,
    user_id: int,
    source_message_id: int,
    url: str,
    source_text: str = "",
    unique_url: str = "",
) -> DownloadTask:
```

In the `DownloadTask(...)` constructor, add `unique_url=unique_url`.

**Step 4: Verify import chain**

Run: `uv run python -c "from bot.services.task_service import find_by_unique_url, retry_failed_task, create_task; print('OK')"`
Expected: `OK`

**Step 5: Commit**

```bash
git add bot/services/task_service.py
git commit -m "feat: add dedup query and retry_failed_task to task_service"
```

---

### Task 6: Update message handler with resolve + dedup

**Files:**
- Modify: `bot/handlers/messages.py`

**Step 1: Update _create_and_reply**

Replace the current `_create_and_reply` with:

```python
from bot.utils import compute_unique_url, resolve_url
from bot.services.task_service import (
    create_task,
    find_by_unique_url,
    format_status,
    retry_failed_task,
    set_status_message_id,
)
from bot.db.models import TaskStatus


async def _create_and_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
) -> None:
    """Resolve URL, check for duplicates, then create or skip."""
    msg = update.message
    assert msg is not None

    # 1. Resolve redirects
    resolved = await resolve_url(url)

    # 2. Compute unique key
    unique = compute_unique_url(resolved)

    # 3. Dedup check
    existing = await find_by_unique_url(unique)
    if existing is not None:
        if existing.status == TaskStatus.finished:
            await msg.reply_text(f"已下载 (任务 #{existing.id})\nURL: {existing.url}")
            return
        if existing.status in (TaskStatus.waiting, TaskStatus.downloading):
            await msg.reply_text(f"任务 #{existing.id} 正在进行中\nURL: {existing.url}")
            return
        if existing.status == TaskStatus.failed:
            task = await retry_failed_task(existing.id, resolved)
            if task:
                status_text = f"📋 任务 #{task.id} (重试)\n{format_status(task)}\nURL: {task.url}"
                reply = await msg.reply_text(status_text)
                await set_status_message_id(task.id, reply.message_id)
                await dispatcher.enqueue(task.id)
            return

    # 4. Create new task
    task = await create_task(
        chat_id=msg.chat_id,
        user_id=msg.from_user.id,
        source_message_id=msg.message_id,
        url=resolved,
        source_text=msg.text or "",
        unique_url=unique,
    )
    status_text = f"📋 任务 #{task.id}\n{format_status(task)}\nURL: {task.url}"
    reply = await msg.reply_text(status_text)
    await set_status_message_id(task.id, reply.message_id)
    await dispatcher.enqueue(task.id)
```

**Step 2: Verify imports**

Run: `uv run python -c "from bot.handlers.messages import handle_text; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add bot/handlers/messages.py
git commit -m "feat: add redirect resolution and dedup to message handler"
```

---

### Task 7: Update callback handler with resolve + dedup

**Files:**
- Modify: `bot/handlers/callbacks.py`

**Step 1: Update _create_single**

Replace the current `_create_single` function. Apply the same resolve/dedup pattern as `_create_and_reply` in messages.py:

```python
from bot.utils import compute_unique_url, resolve_url
from bot.services.task_service import (
    create_task,
    find_by_unique_url,
    format_status,
    retry_failed_task,
    set_status_message_id,
)
from bot.db.models import TaskStatus


async def _create_single(
    chat_id: int,
    user_id: int,
    source_message_id: int,
    url: str,
    source_text: str,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """Resolve, dedup, then create one task."""
    # 1. Resolve redirects
    resolved = await resolve_url(url)

    # 2. Compute unique key
    unique = compute_unique_url(resolved)

    # 3. Dedup check
    existing = await find_by_unique_url(unique)
    if existing is not None:
        if existing.status == TaskStatus.finished:
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"已下载 (任务 #{existing.id})\nURL: {existing.url}",
            )
            return
        if existing.status in (TaskStatus.waiting, TaskStatus.downloading):
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"任务 #{existing.id} 正在进行中\nURL: {existing.url}",
            )
            return
        if existing.status == TaskStatus.failed:
            task = await retry_failed_task(existing.id, resolved)
            if task:
                status_text = f"📋 任务 #{task.id} (重试)\n{format_status(task)}\nURL: {task.url}"
                reply = await context.bot.send_message(chat_id=chat_id, text=status_text)
                await set_status_message_id(task.id, reply.message_id)
                await dispatcher.enqueue(task.id)
            return

    # 4. Create new task
    task = await create_task(
        chat_id=chat_id,
        user_id=user_id,
        source_message_id=source_message_id,
        url=resolved,
        source_text=source_text,
        unique_url=unique,
    )
    status_text = f"📋 任务 #{task.id}\n{format_status(task)}\nURL: {task.url}"
    reply = await context.bot.send_message(chat_id=chat_id, text=status_text)
    await set_status_message_id(task.id, reply.message_id)
    await dispatcher.enqueue(task.id)
```

**Step 2: Verify imports**

Run: `uv run python -c "from bot.handlers.callbacks import handle_callback; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add bot/handlers/callbacks.py
git commit -m "feat: add redirect resolution and dedup to callback handler"
```

---

### Task 8: Final verification

**Step 1: Run all tests**

Run: `uv run pytest tests/ -v`
Expected: all tests PASS

**Step 2: Run ruff**

Run: `uv run ruff check bot/ tests/`
Expected: no errors

**Step 3: Verify full import chain**

Run: `uv run python -c "from bot.app import main; print('OK')"`
Expected: `OK`

**Step 4: Commit any formatting fixes if needed**

```bash
git add -u
git commit -m "style: fix lint issues"
```

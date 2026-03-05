"""Handler for plain-text messages containing URLs."""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from bot.auth import authorized_only
from bot.db.models import TaskStatus
from bot.services import dispatcher
from bot.services.task_service import (
    create_task,
    find_by_unique_url,
    format_status,
    retry_failed_task,
    set_status_message_id,
)
from bot.utils import compute_unique_url, extract_urls, resolve_url

logger = logging.getLogger(__name__)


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


@authorized_only
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Process user text messages, extract URLs, and create tasks."""
    msg = update.message
    if msg is None or not msg.text:
        return

    urls = extract_urls(msg.text)

    if len(urls) == 0:
        await msg.reply_text("❌ 未检测到 URL，请重新发送。")
        return

    if len(urls) == 1:
        await _create_and_reply(update, context, urls[0])
        return

    # Multiple URLs – show selection buttons.
    context.user_data["pending_urls"] = urls  # type: ignore[index]
    context.user_data["source_message_id"] = msg.message_id  # type: ignore[index]
    context.user_data["source_text"] = msg.text  # type: ignore[index]

    buttons = [
        [InlineKeyboardButton("❌ 取消", callback_data="multi:cancel")],
        [InlineKeyboardButton(f"📎 选择第一个 ({urls[0][:40]}…)", callback_data="multi:first")],
        [InlineKeyboardButton(f"📦 下载全部 ({len(urls)} 个)", callback_data="multi:all")],
    ]
    text = f"检测到 {len(urls)} 个 URL：\n" + "\n".join(
        f"  {i + 1}. {u}" for i, u in enumerate(urls)
    )
    await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons))

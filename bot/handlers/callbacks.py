"""Inline keyboard callback handlers."""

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
from bot.utils import compute_unique_url, resolve_url

logger = logging.getLogger(__name__)


@authorized_only
async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Route inline-keyboard callbacks."""
    query = update.callback_query
    if query is None:
        return
    await query.answer()

    data = query.data or ""

    if data.startswith("multi:"):
        await _handle_multi(update, context, data)
    elif data.startswith("list:"):
        await _handle_list_page(update, context, data)


# ── Multi-URL flow ────────────────────────────────────────────────────────────


async def _handle_multi(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    data: str,
) -> None:
    query = update.callback_query
    assert query is not None
    urls: list[str] = context.user_data.get("pending_urls", [])  # type: ignore[assignment]
    source_message_id: int = context.user_data.get("source_message_id", 0)  # type: ignore[assignment]
    source_text: str = context.user_data.get("source_text", "")  # type: ignore[assignment]
    chat_id = query.message.chat_id  # type: ignore[union-attr]
    user_id = query.from_user.id  # type: ignore[union-attr]

    action = data.split(":", 1)[1]

    if action == "cancel":
        await query.edit_message_text("已取消。")
        context.user_data.pop("pending_urls", None)  # type: ignore[union-attr]
        return

    if action == "first":
        await query.edit_message_text(f"已选择第一个 URL: {urls[0]}")
        context.user_data.pop("pending_urls", None)  # type: ignore[union-attr]
        await _create_single(chat_id, user_id, source_message_id, urls[0], source_text, context)
        return

    if action == "all":
        # Second confirmation
        buttons = [
            [InlineKeyboardButton("✅ 确认下载全部", callback_data="multi:confirm_all")],
            [InlineKeyboardButton("↩️ 返回上一步", callback_data="multi:back")],
        ]
        await query.edit_message_text(
            f"确认下载全部 {len(urls)} 个 URL？",
            reply_markup=InlineKeyboardMarkup(buttons),
        )
        return

    if action == "confirm_all":
        await query.edit_message_text(f"正在创建 {len(urls)} 个下载任务…")
        context.user_data.pop("pending_urls", None)  # type: ignore[union-attr]
        for url in urls:
            await _create_single(chat_id, user_id, source_message_id, url, source_text, context)
        return

    if action == "back":
        # Re-show the original selection
        buttons = [
            [InlineKeyboardButton("❌ 取消", callback_data="multi:cancel")],
            [InlineKeyboardButton(f"📎 选择第一个 ({urls[0][:40]}…)", callback_data="multi:first")],
            [InlineKeyboardButton(f"📦 下载全部 ({len(urls)} 个)", callback_data="multi:all")],
        ]
        text = f"检测到 {len(urls)} 个 URL：\n" + "\n".join(
            f"  {i + 1}. {u}" for i, u in enumerate(urls)
        )
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(buttons))
        return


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


# ── List pagination ───────────────────────────────────────────────────────────


async def _handle_list_page(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    data: str,
) -> None:
    """Handle list:N pagination callbacks."""
    from bot.handlers.commands import _render_list_page

    query = update.callback_query
    assert query is not None

    try:
        page = int(data.split(":", 1)[1])
    except (ValueError, IndexError):
        page = 1

    chat_id = query.message.chat_id  # type: ignore[union-attr]
    text, markup = await _render_list_page(chat_id, page)
    await query.edit_message_text(text, reply_markup=markup)

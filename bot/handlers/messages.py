"""Handler for plain-text messages containing URLs."""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from bot.auth import authorized_only
from bot.services import dispatcher
from bot.services.task_service import create_task, format_status, set_status_message_id
from bot.utils import extract_urls

logger = logging.getLogger(__name__)


async def _create_and_reply(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    url: str,
) -> None:
    """Create a single download task and send the initial status message."""
    msg = update.message
    assert msg is not None
    task = await create_task(
        chat_id=msg.chat_id,
        user_id=msg.from_user.id,  # type: ignore[union-attr]
        source_message_id=msg.message_id,
        url=url,
        source_text=msg.text or "",
    )
    status_text = f"📋 任务 #{task.id}\n{format_status(task)}\nURL: {task.url}"
    reply = await msg.reply_text(status_text)
    await set_status_message_id(task.id, reply.message_id)  # type: ignore[arg-type]
    await dispatcher.enqueue(task.id)  # type: ignore[arg-type]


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

"""Bot command handlers: /help, /get, /list, /cancel, /retry."""

from __future__ import annotations

import logging
import math

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from bot.auth import authorized_only
from bot.config import settings
from bot.db.models import TaskStatus
from bot.services import dispatcher
from bot.services.task_service import (
    cancel_task,
    format_status,
    get_task,
    list_tasks,
    retry_task,
    task_detail_text,
)

logger = logging.getLogger(__name__)

_HELP_TEXT = """\
🤖 <b>Telegram URL Archiver</b>

发送包含 URL 的文本即可创建下载任务。

<b>命令列表：</b>
/help  — 显示此帮助
/list  — 分页查看任务列表
/get &lt;id&gt;  — 查看任务详情
/cancel &lt;id&gt;  — 取消等待中/下载中的任务
/retry &lt;id&gt;  — 重试失败的任务
"""


# ── /help & /start ────────────────────────────────────────────────────────────


@authorized_only
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.message
    await update.message.reply_text(_HELP_TEXT, parse_mode="HTML")


@authorized_only
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.message
    await update.message.reply_text(_HELP_TEXT, parse_mode="HTML")


# ── /get <id> ─────────────────────────────────────────────────────────────────


@authorized_only
async def cmd_get(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.message
    args = context.args or []
    if len(args) != 1:
        await update.message.reply_text("用法: /get <id>")
        return
    try:
        task_id = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ id 必须为整数。")
        return

    task = await get_task(task_id)
    if task is None:
        await update.message.reply_text(f"❌ 未找到任务 #{task_id}。")
        return

    await update.message.reply_text(task_detail_text(task))


# ── /list ─────────────────────────────────────────────────────────────────────


async def _render_list_page(
    chat_id: int, page: int
) -> tuple[str, InlineKeyboardMarkup | None]:
    tasks, total = await list_tasks(chat_id, page)
    if total == 0:
        return "📝 暂无任务。", None

    total_pages = math.ceil(total / settings.page_size)
    lines = [f"📝 任务列表 (第 {page}/{total_pages} 页，共 {total} 条)\n"]
    for t in tasks:
        lines.append(f"  #{t.id}  {format_status(t)}  {t.url[:50]}")

    buttons: list[list[InlineKeyboardButton]] = []
    nav: list[InlineKeyboardButton] = []
    if page > 1:
        nav.append(InlineKeyboardButton("⬅️ 上一页", callback_data=f"list:{page - 1}"))
    if page < total_pages:
        nav.append(InlineKeyboardButton("➡️ 下一页", callback_data=f"list:{page + 1}"))
    if nav:
        buttons.append(nav)

    markup = InlineKeyboardMarkup(buttons) if buttons else None
    return "\n".join(lines), markup


@authorized_only
async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.message
    text, markup = await _render_list_page(update.message.chat_id, page=1)
    await update.message.reply_text(text, reply_markup=markup)


# ── /cancel <id> ──────────────────────────────────────────────────────────────


@authorized_only
async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.message
    args = context.args or []
    if len(args) != 1:
        await update.message.reply_text("用法: /cancel <id>")
        return
    try:
        task_id = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ id 必须为整数。")
        return

    task = await get_task(task_id)
    if task is None:
        await update.message.reply_text(f"❌ 未找到任务 #{task_id}。")
        return

    if task.status not in (TaskStatus.waiting, TaskStatus.downloading):
        await update.message.reply_text(
            f"❌ 任务 #{task_id} 状态为 {task.status.value}，无法取消。"
        )
        return

    # If downloading, try to kill the subprocess.
    if task.status == TaskStatus.downloading:
        killed = dispatcher.kill_process(task_id)
        if not killed:
            logger.warning("Could not find subprocess for task #%s to kill", task_id)

    updated = await cancel_task(task_id)
    if updated and updated.status == TaskStatus.cancelled:
        await update.message.reply_text(f"✅ 任务 #{task_id} 已取消。")
        # Also update the status message.
        if updated.status_message_id:
            try:
                text = f"📋 任务 #{updated.id}\n{format_status(updated)}\nURL: {updated.url}"
                await context.bot.edit_message_text(
                    chat_id=updated.chat_id,
                    message_id=updated.status_message_id,
                    text=text,
                )
            except Exception:
                logger.warning("Failed to edit status msg for cancelled task #%s", task_id)
    else:
        await update.message.reply_text(f"❌ 取消任务 #{task_id} 失败（可能状态已变更）。")


# ── /retry <id> ───────────────────────────────────────────────────────────────


@authorized_only
async def cmd_retry(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    assert update.message
    args = context.args or []
    if len(args) != 1:
        await update.message.reply_text("用法: /retry <id>")
        return
    try:
        task_id = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ id 必须为整数。")
        return

    task = await get_task(task_id)
    if task is None:
        await update.message.reply_text(f"❌ 未找到任务 #{task_id}。")
        return

    if task.status != TaskStatus.failed:
        await update.message.reply_text(
            f"❌ 任务 #{task_id} 状态为 {task.status.value}，仅 failed 任务可重试。"
        )
        return

    updated = await retry_task(task_id)
    if updated and updated.status == TaskStatus.waiting:
        await dispatcher.enqueue(task_id)
        await update.message.reply_text(f"✅ 任务 #{task_id} 已重新加入队列。")
        # Update status message
        if updated.status_message_id:
            try:
                text = f"📋 任务 #{updated.id}\n{format_status(updated)}\nURL: {updated.url}"
                await context.bot.edit_message_text(
                    chat_id=updated.chat_id,
                    message_id=updated.status_message_id,
                    text=text,
                )
            except Exception:
                logger.warning("Failed to edit status msg for retried task #%s", task_id)
    else:
        await update.message.reply_text(f"❌ 重试任务 #{task_id} 失败。")

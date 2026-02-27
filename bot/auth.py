"""Access-control decorator for Telegram handlers."""

from __future__ import annotations

import functools
import logging
from typing import Any, Callable, Coroutine

from telegram import Update
from telegram.ext import ContextTypes

from bot.config import settings

logger = logging.getLogger(__name__)


def authorized_only(
    func: Callable[..., Coroutine[Any, Any, None]],
) -> Callable[..., Coroutine[Any, Any, None]]:
    """Decorator that rejects updates from non-allowed users."""

    @functools.wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args: Any) -> None:
        user = update.effective_user
        if user is None or user.id != settings.allowed_user_id:
            logger.warning("Unauthorized access attempt from user %s", user)
            if update.message:
                await update.message.reply_text("⛔ 无权限访问此 Bot。")
            return
        return await func(update, context, *args)

    return wrapper

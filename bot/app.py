"""Application entry point – wire up handlers and start the bot."""

from __future__ import annotations

import logging

from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    MessageHandler,
    filters,
)

from bot.config import settings
from bot.db.engine import init_db
from bot.handlers.callbacks import handle_callback
from bot.handlers.commands import cmd_cancel, cmd_get, cmd_help, cmd_list, cmd_retry, cmd_start
from bot.handlers.messages import handle_text
from bot.logging_config import setup_logging
from bot.services.dispatcher import rebuild_queue, start_workers, stop_workers

logger = logging.getLogger(__name__)


async def _post_init(app: Application) -> None:  # type: ignore[type-arg]
    """Run after the Application is initialised but before polling starts."""
    await init_db()
    await rebuild_queue()
    await start_workers(app)
    logger.info("Bot is ready (workers started, queue rebuilt).")


async def _post_shutdown(app: Application) -> None:  # type: ignore[type-arg]
    await stop_workers()
    logger.info("Bot shutdown complete.")


def main() -> None:
    setup_logging(settings.log_level)

    app = (
        Application.builder()
        .token(settings.bot_token)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )

    # Command handlers
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("get", cmd_get))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("cancel", cmd_cancel))
    app.add_handler(CommandHandler("retry", cmd_retry))

    # Callback query handler (inline keyboard buttons)
    app.add_handler(CallbackQueryHandler(handle_callback))

    # Plain text handler (URL extraction)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Starting bot polling …")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

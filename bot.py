"""Minimal Telegram SysAdmin Bot — auth and basic commands."""

from __future__ import annotations

import logging
import sys
from collections.abc import Awaitable, Callable

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from config import Config, load_config
from restart import NginxRestarter
from status import check_nginx_status

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

Handler = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[None]]

START_TEXT = (
    "SysAdmin Bot\n\n"
    "Бот для управления перезапуском Nginx на сервере.\n"
    "Доступны /status и /restart_nginx.\n\n"
    "Используйте /help для списка доступных команд."
)

HELP_TEXT = (
    "Доступные команды:\n"
    "/start — приветствие и краткое описание\n"
    "/help — список команд\n"
    "/status — проверка доступности Nginx по HTTPS\n"
    "/restart_nginx — перезапуск Nginx на сервере"
)

ACCESS_DENIED_TEXT = "Доступ запрещён."


def require_access(handler: Handler) -> Handler:
    """Reject users whose Telegram ID is not in the allowlist."""

    async def wrapper(
        update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        config: Config = context.bot_data["config"]
        user = update.effective_user
        if user is None or user.id not in config.allowed_telegram_ids:
            if update.effective_message is not None:
                await update.effective_message.reply_text(ACCESS_DENIED_TEXT)
            return
        await handler(update, context)

    return wrapper


@require_access
async def start_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if update.effective_message is None:
        return
    await update.effective_message.reply_text(START_TEXT)


@require_access
async def help_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if update.effective_message is None:
        return
    await update.effective_message.reply_text(HELP_TEXT)


@require_access
async def status_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if update.effective_message is None:
        return
    message = await check_nginx_status()
    await update.effective_message.reply_text(message)


@require_access
async def restart_nginx_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if update.effective_message is None:
        return
    restarter: NginxRestarter = context.bot_data["nginx_restarter"]
    message = await restarter.restart()
    await update.effective_message.reply_text(message)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    # context.error holds the exception; logger.exception() would miss its
    # traceback because there is no active except-block here.
    logger.error(
        "Unhandled error while processing update: %s",
        context.error,
        exc_info=context.error,
    )


def build_application(config: Config) -> Application:
    application = Application.builder().token(config.bot_token).build()
    application.bot_data["config"] = config
    application.bot_data["nginx_restarter"] = NginxRestarter(config)
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(
        CommandHandler("restart_nginx", restart_nginx_command)
    )
    application.add_error_handler(on_error)
    return application


def main() -> None:
    config = load_config()
    application = build_application(config)

    logger.info(
        "Starting bot (allowed users: %d)",
        len(config.allowed_telegram_ids),
    )
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception:
        logger.exception("Bot terminated due to an unexpected error")
        sys.exit(1)


if __name__ == "__main__":
    main()

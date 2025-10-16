import re
import sys

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import BotCommand
from src.infrastructure.db import init_db, Base
from src.infrastructure.telegram.aiogram_app import build_dispatcher

from src.logger import configure_logging
from src.services.mtproto import mtproto
from src.settings import settings

logger = configure_logging(settings.logger_level)


def _validate_token_format_or_die(token: str) -> None:
    if re.match(r"^\d+:[A-Za-z0-9_-]{30,}$", token.strip()) is None:
        logger.critical("Invalid bot token format. Check ALL_TG_BOT_TELEGRAM_TOKEN.")
        sys.exit(1)


async def _validate_token_online_or_die(bot: Bot) -> None:
    try:
        me = await bot.get_me()
        if not me.is_bot:
            logger.critical("Token refers to a user, not a bot.")
            sys.exit(1)
        logger.info("Credentials valid: bot @%s id=%s", me.username, me.id)
    except TelegramBadRequest as e:
        logger.critical("BadRequest during validation: %s", e)
        sys.exit(1)
    except TelegramAPIError as e:
        logger.critical("TelegramAPIError during validation: %s", e)
        sys.exit(1)


async def run() -> None:
    await init_db(Base)
    _validate_token_format_or_die(settings.telegram_token)

    bot = Bot(
        token=settings.telegram_token,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
    )
    await _validate_token_online_or_die(bot)

    await mtproto.start()

    dp = build_dispatcher()

    try:
        await bot.set_my_commands(
            commands=[
                BotCommand(command="start", description="Запуск бота"),
                BotCommand(command="all", description="Упомянуть всех"),
                BotCommand(command="where", description="Где все?"),
                BotCommand(command="config", description="Показать настройки"),
                BotCommand(command="config_anyone", description="Кто может тегать: on|off"),
                BotCommand(command="config_emojis", description="Эмодзи в упоминаниях: on|off"),
            ]
        )
    except TelegramAPIError as e:
        logger.warning("Failed to set bot commands: %s", e)

    logger.info("Starting Tag All Bot… level=%s, emoji_limit=%s, mtproto=%s",
                settings.logger_level, settings.emoji_limit, mtproto.enabled)

    await dp.start_polling(bot)

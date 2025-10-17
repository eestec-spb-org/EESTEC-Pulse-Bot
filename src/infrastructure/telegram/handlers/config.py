from aiogram import Router
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command
from aiogram.types import Message

from src.core.use_cases import GetConfigUseCase, SetAnyoneAllowedUseCase, SetUseEmojisUseCase
from src.infrastructure.persistance.db import SessionLocal
from src.infrastructure.persistance.repositories import ChatConfigRepo
from src.infrastructure.telegram.messaging import safe_send_text

config_router = Router()


async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


@config_router.message(Command("config"))
async def cmd_config(message: Message, bot):
    chat_id = message.chat.id
    thread_id = getattr(message, "message_thread_id", None)
    async with SessionLocal() as s:
        uc = GetConfigUseCase(ChatConfigRepo(s))
        cfg = await uc.execute(chat_id)
    text = (
        "<b>Текущие настройки:</b>\n"
        f"- <code>anyone_allowed</code>: <code>{'on' if cfg.anyone_allowed else 'off'}</code>\n"
        f"- <code>use_emojis</code>: <code>{'on' if cfg.use_emojis else 'off'}</code>"
    )
    await safe_send_text(bot, chat_id, text, parse_mode=ParseMode.HTML, thread_id=thread_id)


@config_router.message(Command("config_anyone"))
async def cmd_config_anyone(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id
    thread_id = getattr(message, "message_thread_id", None)

    if not await _is_admin(bot, chat_id, user_id):
        await safe_send_text(bot, chat_id, "Доступно только администраторам.", thread_id=thread_id)
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or parts[1].lower() not in {"on", "off"}:
        await safe_send_text(bot, chat_id, "Использование: /config_anyone on|off", thread_id=thread_id)
        return

    async with SessionLocal() as s:
        uc = SetAnyoneAllowedUseCase(ChatConfigRepo(s))
        cfg = await uc.execute(chat_id, parts[1].lower() == "on")

    await safe_send_text(
        bot,
        chat_id,
        f"<code>anyone_allowed</code>: <code>{'on' if cfg.anyone_allowed else 'off'}</code>",
        parse_mode=ParseMode.HTML,
        thread_id=thread_id,
    )


@config_router.message(Command("config_emojis"))
async def cmd_config_emojis(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id
    thread_id = getattr(message, "message_thread_id", None)

    if not await _is_admin(bot, chat_id, user_id):
        await safe_send_text(bot, chat_id, "Доступно только администраторам.", thread_id=thread_id)
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or parts[1].lower() not in {"on", "off"}:
        await safe_send_text(bot, chat_id, "Использование: /config_emojis on|off", thread_id=thread_id)
        return

    async with SessionLocal() as s:
        uc = SetUseEmojisUseCase(ChatConfigRepo(s))
        cfg = await uc.execute(chat_id, parts[1].lower() == "on")

    await safe_send_text(
        bot,
        chat_id,
        f"<code>use_emojis</code>: <code>{'on' if cfg.use_emojis else 'off'}</code>",
        parse_mode=ParseMode.HTML,
        thread_id=thread_id,
    )

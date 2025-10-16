import re

from aiogram import Router, F
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ChatMemberUpdated

from src.core.use_cases import (
    GetConfigUseCase,
    SetAnyoneAllowedUseCase,
    SetUseEmojisUseCase,
    UpdateMemberOnStatusUseCase,
    TagAllUseCase,
)
from src.infrastructure.db import SessionLocal
from src.infrastructure.repositories import ChatConfigRepo, MemberRepo
from src.infrastructure.telegram.messaging import safe_send_text, build_chunks
from src.services.mtproto import mtproto
from src.settings import settings

system_router = Router()
config_router = Router()
tag_router = Router()
TRIGGER_REGEX = re.compile(r"(?i)^(?:@all|где\s+все[!?]*)$")


@system_router.message(CommandStart())
async def on_start(message: Message, bot):
    thread_id = getattr(message, "message_thread_id", None)
    await safe_send_text(
        bot,
        message.chat.id,
        text=(
            "**Добро пожаловать!**\n"
            "Отправьте `@all` или `/all` — я упомяну всех участников.\n"
            "Настройки: `/config`, `/config_anyone on|off`, `/config_emojis on|off`."
        ),
        parse_mode=ParseMode.MARKDOWN,
        thread_id=thread_id,
    )


# ---- config ----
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


async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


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


# ---- tag all ----
@tag_router.message(Command("all"))
@tag_router.message(Command("where"))
@tag_router.message(F.text.regexp(TRIGGER_REGEX))
async def run_tag_all(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    thread_id = getattr(message, "message_thread_id", None)

    initiator_is_admin = await _is_admin(bot, chat_id, user_id)

    async with SessionLocal() as s:
        uc = TagAllUseCase(
            cfg_repo=ChatConfigRepo(s),
            mem_repo=MemberRepo(s),
            mtp=mtproto,
            emoji_limit=settings.emoji_limit,
        )
        result = await uc.execute(chat_id, initiator_is_admin)

    if not result.allowed:
        await safe_send_text(
            bot,
            chat_id,
            "Недостаточно прав. Упоминать всех могут только администраторы или владелец чата.",
            thread_id=thread_id,
        )
        return

    if not result.member_ids:
        await safe_send_text(bot, chat_id, "Нет пользователей для упоминания.", thread_id=thread_id)
        return

    # Получаем актуальную конфигурацию для use_emojis
    async with SessionLocal() as s:
        cfg = await ChatConfigRepo(s).get_or_create(chat_id)

    chunks = await build_chunks(
        bot,
        chat_id,
        result.member_ids,
        limit=settings.emoji_limit,
        exclude={user_id},
        use_emojis=cfg.use_emojis,
    )

    for chunk in chunks:
        await safe_send_text(bot, chat_id, text=chunk, parse_mode=ParseMode.MARKDOWN, thread_id=thread_id)


# ---- membership updates ----
@system_router.chat_member()
async def on_chat_member_update(event: ChatMemberUpdated):
    chat_id = event.chat.id
    user_id = event.new_chat_member.user.id
    status = event.new_chat_member.status

    async with SessionLocal() as s:
        uc = UpdateMemberOnStatusUseCase(MemberRepo(s))
        if status in {"member", "administrator", "creator"}:
            await uc.join(chat_id, user_id)
        elif status in {"left", "kicked"}:
            await uc.leave(chat_id, user_id)

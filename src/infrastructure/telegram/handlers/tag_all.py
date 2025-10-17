import re

from aiogram import Router, F
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command
from aiogram.types import Message

from src.core.use_cases import TagAllUseCase, GetConfigUseCase
from src.infrastructure.persistance.db import SessionLocal
from src.infrastructure.persistance.repositories import ChatConfigRepo, MemberRepo
from src.infrastructure.telegram.messaging import safe_send_text, build_chunks
from src.logger import configure_logging
from src.services.mtproto import mtproto
from src.settings import settings

logger = configure_logging(settings.logger_level)

tag_router = Router()
TRIGGER_REGEX = re.compile(r"(?i)^(?:@all|где\s+все[!?]*)$")


async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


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
    logger.info("tag_all: chat=%s user=%s admin=%s thread=%s", chat_id, user_id, initiator_is_admin, thread_id)

    async with SessionLocal() as s:
        uc = TagAllUseCase(
            cfg_repo=ChatConfigRepo(s),
            mem_repo=MemberRepo(s),
            mtp=mtproto,
            emoji_limit=settings.emoji_limit,
        )
        result = await uc.execute(chat_id, initiator_is_admin)
        cfg = await GetConfigUseCase(ChatConfigRepo(s)).execute(chat_id)

    if not result.allowed:
        logger.info("tag_all: forbidden chat=%s user=%s", chat_id, user_id)
        await safe_send_text(
            bot,
            chat_id,
            "Недостаточно прав. Упоминать всех могут только администраторы или владелец чата.",
            thread_id=thread_id,
        )
        return

    if not result.member_ids:
        logger.info("tag_all: empty_members chat=%s", chat_id)
        await safe_send_text(bot, chat_id, "Нет пользователей для упоминания.", thread_id=thread_id)
        return

    logger.info("tag_all: members=%d limit=%d use_emojis=%s", len(result.member_ids), settings.emoji_limit,
                cfg.use_emojis)
    chunks = await build_chunks(
        bot,
        chat_id,
        result.member_ids,
        limit=settings.emoji_limit,
        exclude={user_id},
        use_emojis=cfg.use_emojis,
    )
    for i, chunk in enumerate(chunks, 1):
        logger.debug("tag_all: send chunk %d/%d len_chars=%d", i, len(chunks), len(chunk))
        await safe_send_text(bot, chat_id, text=chunk, parse_mode=ParseMode.MARKDOWN, thread_id=thread_id)

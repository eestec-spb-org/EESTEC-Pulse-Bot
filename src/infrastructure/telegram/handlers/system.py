from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message, ChatMemberUpdated

from src.core.use_cases import UpdateMemberOnStatusUseCase
from src.infrastructure.persistance.db import SessionLocal
from src.infrastructure.persistance.repositories import MemberRepo
from src.infrastructure.telegram.messaging import safe_send_text
from src.logger import configure_logging
from src.settings import settings

logger = configure_logging(settings.logger_level)

system_router = Router()


@system_router.message(CommandStart())
async def on_start(message: Message, bot):
    logger.info(
        "on_start: chat=%s user=%s thread=%s",
        message.chat.id, getattr(message.from_user, "id", None),
        getattr(message, "message_thread_id", None),
    )
    thread_id = getattr(message, "message_thread_id", None)
    await safe_send_text(
        bot,
        message.chat.id,
        text=(
            "**Добро пожаловать!**\n"
            "• `@all` или `/all` — упомянуть всех.\n"
            "• `/tag_create <name>` — создать группу и затем отправить облако упоминаний одним сообщением.\n"
            "• `/tag <name>` или `@tag <name>` — упомянуть группу.\n"
            "• Настройки: `/config`, `/config_anyone on|off`, `/config_emojis on|off`."
        ),
        parse_mode=ParseMode.MARKDOWN,
        thread_id=thread_id,
    )


@system_router.chat_member()
async def on_chat_member_update(event: ChatMemberUpdated):
    chat_id = event.chat.id
    user = event.new_chat_member.user
    user_id = user.id
    username = getattr(user, "username", None)
    status = event.new_chat_member.status
    logger.info("chat_member_update: chat=%s user=%s status=%s", chat_id, user_id, status)

    async with SessionLocal() as s:
        uc = UpdateMemberOnStatusUseCase(MemberRepo(s))
        if status in {"member", "administrator", "creator"}:
            await uc.join(chat_id, user_id, username)
        elif status in {"left", "kicked"}:
            await uc.leave(chat_id, user_id)

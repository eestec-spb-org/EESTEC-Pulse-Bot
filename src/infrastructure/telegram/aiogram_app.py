from aiogram import Dispatcher
from aiogram.types import Update, ErrorEvent

from src.infrastructure.telegram.handlers.config import config_router
from src.infrastructure.telegram.handlers.system import system_router
from src.infrastructure.telegram.handlers.tag_all import tag_router as tag_all_router
from src.infrastructure.telegram.handlers.tag_groups import tag_groups_router
from src.infrastructure.telegram.middlewares import MemberTrackingMiddleware
from src.logger import configure_logging
from src.settings import settings

logger = configure_logging(settings.logger_level)


def _summarize_update(upd: Update) -> str:
    try:
        if upd.message:
            m = upd.message
            return (
                f"message chat={getattr(m.chat, 'id', None)} "
                f"from={getattr(getattr(m, 'from_user', None), 'id', None)} "
                f"text={repr(getattr(m, 'text', None))} "
                f"thread={getattr(m, 'message_thread_id', None)}"
            )
        if upd.callback_query:
            cq = upd.callback_query
            return (
                f"callback_query chat={getattr(getattr(cq, 'message', None), 'chat', None) and cq.message.chat.id} "
                f"from={getattr(getattr(cq, 'from_user', None), 'id', None)} "
                f"data={repr(getattr(cq, 'data', None))}"
            )
        if upd.chat_member:
            cm = upd.chat_member
            return f"chat_member chat={cm.chat.id if cm and cm.chat else None}"
        if upd.my_chat_member:
            mcm = upd.my_chat_member
            return f"my_chat_member chat={mcm.chat.id if mcm and mcm.chat else None}"
        return f"type={type(upd).__name__}"
    except Exception as e:
        return f"update summarize failed: {e!r}"


class UpdateLoggerMiddleware:
    async def __call__(self, handler, event, data):
        if isinstance(event, Update):
            logger.debug("Update: %s", _summarize_update(event))
        return await handler(event, data)


async def _on_error(event: ErrorEvent):
    logger.exception("Unhandled error: %r", getattr(event, "exception", None))


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()

    # Порядок: системные -> конфиг -> теги всех -> группы (последним, т.к. есть «поглощающий» хендлер)
    dp.include_router(system_router)
    dp.include_router(config_router)
    dp.include_router(tag_all_router)
    dp.include_router(tag_groups_router)

    dp.update.outer_middleware(UpdateLoggerMiddleware())
    dp.message.middleware(MemberTrackingMiddleware())
    dp.errors.register(_on_error)

    return dp

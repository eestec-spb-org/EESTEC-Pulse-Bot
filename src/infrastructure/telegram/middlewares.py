from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import Message

from src.core.use_cases import TrackMemberOnMessageUseCase
from src.infrastructure.persistance.db import SessionLocal
from src.infrastructure.persistance.repositories import MemberRepo
from src.logger import configure_logging
from src.settings import settings

logger = configure_logging(settings.logger_level)


class MemberTrackingMiddleware(BaseMiddleware):
    async def __call__(
            self,
            handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
            event: Message,
            data: Dict[str, Any],
    ) -> Any:
        try:
            if (
                    isinstance(event, Message)
                    and getattr(event, "chat", None)
                    and event.chat.type in {"group", "supergroup"}
                    and getattr(event, "from_user", None)
                    and not event.from_user.is_bot
            ):
                async with SessionLocal() as s:
                    uc = TrackMemberOnMessageUseCase(MemberRepo(s))
                    await uc.execute(event.chat.id, event.from_user.id, getattr(event.from_user, "username", None))
                logger.debug("member_track: chat=%s user=%s", event.chat.id, event.from_user.id)
        except Exception as e:
            logger.debug("member tracking failed: %s", e)
        return await handler(event, data)

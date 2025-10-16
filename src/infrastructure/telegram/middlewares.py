from typing import Callable, Awaitable, Dict, Any

from aiogram import BaseMiddleware
from aiogram.types import Message

from src.core.use_cases import TrackMemberOnMessageUseCase
from src.infrastructure.db import SessionLocal
from src.infrastructure.repositories import MemberRepo


class MemberTrackingMiddleware(BaseMiddleware):
    async def __call__(
            self,
            handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
            event: Message,
            data: Dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.chat and event.from_user:
            if event.chat.type in ("group", "supergroup"):
                async with SessionLocal() as s:
                    uc = TrackMemberOnMessageUseCase(MemberRepo(s))
                    await uc.execute(event.chat.id, event.from_user.id)
        return await handler(event, data)

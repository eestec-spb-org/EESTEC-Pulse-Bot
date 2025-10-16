from collections.abc import Iterable

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ports import ChatConfigRepoPort, MemberRepoPort
from src.infrastructure.models import ChatConfig, ChatMember


class ChatConfigRepo(ChatConfigRepoPort):
    def __init__(self, session: AsyncSession):
        self.s = session

    async def get_or_create(self, chat_id: int) -> ChatConfig:
        cfg = await self.s.scalar(select(ChatConfig).where(ChatConfig.chat_id == chat_id))
        if cfg:
            return cfg
        cfg = ChatConfig(chat_id=chat_id)
        self.s.add(cfg)
        await self.s.commit()
        await self.s.refresh(cfg)
        return cfg

    async def set_anyone_allowed(self, chat_id: int, value: bool) -> ChatConfig:
        cfg = await self.get_or_create(chat_id)
        cfg.anyone_allowed = value
        await self.s.commit()
        await self.s.refresh(cfg)
        return cfg

    async def set_use_emojis(self, chat_id: int, value: bool) -> ChatConfig:
        cfg = await self.get_or_create(chat_id)
        cfg.use_emojis = value
        await self.s.commit()
        await self.s.refresh(cfg)
        return cfg


class MemberRepo(MemberRepoPort):
    def __init__(self, session: AsyncSession):
        self.s = session

    async def add(self, chat_id: int, user_id: int) -> None:
        exists = await self.s.get(ChatMember, {"chat_id": chat_id, "user_id": user_id})
        if exists:
            return
        self.s.add(ChatMember(chat_id=chat_id, user_id=user_id))
        await self.s.commit()

    async def remove(self, chat_id: int, user_id: int) -> None:
        await self.s.execute(delete(ChatMember).where(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id))
        await self.s.commit()

    async def get_member_ids(self, chat_id: int) -> list[int]:
        rows = await self.s.execute(select(ChatMember.user_id).where(ChatMember.chat_id == chat_id))
        return [r[0] for r in rows.all()]

    async def replace_all(self, chat_id: int, ids: Iterable[int]) -> None:
        await self.s.execute(delete(ChatMember).where(ChatMember.chat_id == chat_id))
        for uid in set(ids):
            self.s.add(ChatMember(chat_id=chat_id, user_id=uid))
        await self.s.commit()

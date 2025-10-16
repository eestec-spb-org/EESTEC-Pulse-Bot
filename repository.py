from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models import ChatConfig


class ChatConfigRepo:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_or_create(self, chat_id: int) -> ChatConfig:
        cfg = await self.get(chat_id)
        if cfg:
            return cfg
        cfg = ChatConfig(chat_id=chat_id)
        self.session.add(cfg)
        await self.session.commit()
        await self.session.refresh(cfg)
        return cfg

    async def get(self, chat_id: int) -> ChatConfig | None:
        res = await self.session.execute(select(ChatConfig).where(ChatConfig.chat_id == chat_id))
        return res.scalar_one_or_none()

    async def set_anyone_allowed(self, chat_id: int, value: bool) -> ChatConfig:
        cfg = await self.get_or_create(chat_id)
        cfg.anyone_allowed = value
        cfg.updated_at = datetime.utcnow()
        await self.session.commit()
        await self.session.refresh(cfg)
        return cfg

    async def set_use_emojis(self, chat_id: int, value: bool) -> ChatConfig:
        cfg = await self.get_or_create(chat_id)
        cfg.use_emojis = value
        cfg.updated_at = datetime.utcnow()
        await self.session.commit()
        await self.session.refresh(cfg)
        return cfg

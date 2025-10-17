from collections.abc import Iterable
from typing import Optional, Dict

from sqlalchemy import select, delete, insert, update, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.ports import ChatConfigRepoPort, MemberRepoPort, TagGroupRepoPort
from src.infrastructure.persistance.models import ChatConfig, User, TagGroup, TagGroupMember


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

    async def _is_sqlite(self) -> bool:
        bind = self.s.get_bind()
        return bool(bind and bind.dialect.name == "sqlite")

    async def add(self, chat_id: int, user_id: int) -> None:
        await self.add_with_username(chat_id, user_id, None)

    async def add_with_username(self, chat_id: int, user_id: int, username: Optional[str]) -> None:
        uname = username or None
        uname_l = (username or None)
        if uname_l:
            uname_l = uname_l.lower()
        stmt = insert(User).values(
            chat_id=chat_id, user_id=user_id, username=uname, username_lower=uname_l
        )
        if await self._is_sqlite():
            stmt = stmt.prefix_with("OR IGNORE")
        try:
            await self.s.execute(stmt)
            if uname is not None:
                await self.s.execute(
                    update(User)
                    .where(User.chat_id == chat_id, User.user_id == user_id)
                    .values(username=uname, username_lower=uname_l)
                )
            await self.s.commit()
        except SQLAlchemyError:
            await self.s.rollback()

    async def upsert_many_usernames(self, chat_id: int, mapping: Dict[int, Optional[str]]) -> None:
        try:
            if mapping:
                ins_values = [
                    {"chat_id": chat_id, "user_id": int(uid),
                     "username": (u or None), "username_lower": (u or None) and u.lower()}
                    for uid, u in mapping.items()
                ]
                stmt = insert(User)
                if await self._is_sqlite():
                    stmt = stmt.prefix_with("OR IGNORE")
                await self.s.execute(stmt, ins_values)

                for uid, uname in mapping.items():
                    if uname:
                        await self.s.execute(
                            update(User)
                            .where(User.chat_id == chat_id, User.user_id == int(uid))
                            .values(username=uname, username_lower=uname.lower())
                        )
            await self.s.commit()
        except SQLAlchemyError:
            await self.s.rollback()

    async def remove(self, chat_id: int, user_id: int) -> None:
        try:
            await self.s.execute(delete(User).where(User.chat_id == chat_id, User.user_id == user_id))
            await self.s.commit()
        except SQLAlchemyError:
            await self.s.rollback()

    async def get_member_ids(self, chat_id: int) -> list[int]:
        rows = await self.s.execute(select(User.user_id).where(User.chat_id == chat_id))
        return [r[0] for r in rows.all()]

    async def resolve_ids_by_usernames(self, chat_id: int, usernames: Iterable[str]) -> Dict[str, int]:
        items = {u.strip().lstrip("@").lower() for u in usernames if u and u.strip()}
        if not items:
            return {}
        rows = await self.s.execute(
            select(User.username_lower, User.user_id)
            .where(User.chat_id == chat_id, User.username_lower.in_(items))
        )
        return {row[0]: int(row[1]) for row in rows.all() if row[0]}

    async def replace_all(self, chat_id: int, ids: Iterable[int]) -> None:
        ids_set = {int(i) for i in ids}
        try:
            await self.s.execute(delete(User).where(User.chat_id == chat_id))
            if ids_set:
                stmt = insert(User)
                if await self._is_sqlite():
                    stmt = stmt.prefix_with("OR IGNORE")
                values = [{"chat_id": chat_id, "user_id": uid} for uid in ids_set]
                await self.s.execute(stmt, values)
            await self.s.commit()
        except SQLAlchemyError:
            await self.s.rollback()


class TagGroupRepo(TagGroupRepoPort):
    def __init__(self, session: AsyncSession):
        self.s = session

    @staticmethod
    def _nl(name: str) -> str:
        return name.strip().lower()

    async def exists(self, chat_id: int, name: str) -> bool:
        nl = self._nl(name)
        q = select(TagGroup).where(TagGroup.chat_id == chat_id, TagGroup.name_lower == nl)
        return (await self.s.scalar(q)) is not None

    async def create(self, chat_id: int, name: str, created_by: int) -> None:
        nl = self._nl(name)
        try:
            self.s.add(TagGroup(chat_id=chat_id, name_lower=nl, display_name=name.strip(), created_by=created_by))
            await self.s.commit()
        except SQLAlchemyError:
            await self.s.rollback()

    async def set_members(self, chat_id: int, name: str, ids: Iterable[int]) -> None:
        nl = self._nl(name)
        try:
            await self.s.execute(
                delete(TagGroupMember).where(TagGroupMember.chat_id == chat_id, TagGroupMember.name_lower == nl)
            )
            values = [{"chat_id": chat_id, "name_lower": nl, "user_id": int(uid)} for uid in set(ids)]
            if values:
                await self.s.execute(insert(TagGroupMember), values)
            await self.s.commit()
        except SQLAlchemyError:
            await self.s.rollback()

    async def get_member_ids(self, chat_id: int, name: str) -> list[int]:
        nl = self._nl(name)
        rows = await self.s.execute(
            select(TagGroupMember.user_id).where(
                TagGroupMember.chat_id == chat_id, TagGroupMember.name_lower == nl
            )
        )
        return [r[0] for r in rows.all()]

    async def count_groups(self, chat_id: int) -> int:
        q = select(func.count()).select_from(TagGroup).where(TagGroup.chat_id == chat_id)
        return int((await self.s.scalar(q)) or 0)

    async def list_groups(self, chat_id: int, limit: int, offset: int) -> list[tuple[str, str]]:
        q = (
            select(TagGroup.name_lower, TagGroup.display_name)
            .where(TagGroup.chat_id == chat_id)
            .order_by(TagGroup.display_name.asc(), TagGroup.name_lower.asc())
            .limit(int(limit))
            .offset(int(offset))
        )
        rows = await self.s.execute(q)
        return [(r[0], r[1]) for r in rows.all()]

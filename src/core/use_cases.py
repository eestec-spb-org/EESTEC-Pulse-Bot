from dataclasses import dataclass
from typing import Optional

from src.core.ports import ChatConfigRepoPort, MemberRepoPort, MTProtoPort, TagGroupRepoPort


@dataclass
class TagAllResult:
    allowed: bool
    member_ids: list[int]
    reason: Optional[str] = None


class TagAllUseCase:
    def __init__(self, cfg_repo: ChatConfigRepoPort, mem_repo: MemberRepoPort, mtp: MTProtoPort, emoji_limit: int):
        self.cfg = cfg_repo
        self.mem = mem_repo
        self.mtp = mtp
        self.emoji_limit = emoji_limit

    async def execute(self, chat_id: int, initiator_is_admin: bool) -> TagAllResult:
        cfg = await self.cfg.get_or_create(chat_id)
        if not cfg.anyone_allowed and not initiator_is_admin:
            return TagAllResult(False, [], "forbidden")

        member_ids: Optional[list[int]] = None
        if self.mtp and getattr(self.mtp, "enabled", False):
            member_ids = await self.mtp.fetch_member_ids(chat_id)
            if member_ids is not None:
                await self.mem.replace_all(chat_id, member_ids)

        if member_ids is None:
            member_ids = await self.mem.get_member_ids(chat_id)

        return TagAllResult(True, member_ids or [])


class TagGroupUseCase:
    def __init__(self, cfg_repo: ChatConfigRepoPort, grp_repo: TagGroupRepoPort):
        self.cfg = cfg_repo
        self.grp = grp_repo

    async def execute(self, chat_id: int, group_name: str, initiator_is_admin: bool) -> TagAllResult:
        cfg = await self.cfg.get_or_create(chat_id)
        if not cfg.anyone_allowed and not initiator_is_admin:
            return TagAllResult(False, [], "forbidden")
        ids = await self.grp.get_member_ids(chat_id, group_name)
        return TagAllResult(True, ids or [])


class TrackMemberOnMessageUseCase:
    def __init__(self, mem_repo: MemberRepoPort):
        self.mem = mem_repo

    async def execute(self, chat_id: int, user_id: int, username: Optional[str]) -> None:
        await self.mem.add_with_username(chat_id, user_id, username)


class UpdateMemberOnStatusUseCase:
    def __init__(self, mem_repo: MemberRepoPort):
        self.mem = mem_repo

    async def join(self, chat_id: int, user_id: int, username: Optional[str]) -> None:
        await self.mem.add_with_username(chat_id, user_id, username)

    async def leave(self, chat_id: int, user_id: int) -> None:
        await self.mem.remove(chat_id, user_id)


class GetConfigUseCase:
    def __init__(self, cfg_repo: ChatConfigRepoPort):
        self.cfg = cfg_repo

    async def execute(self, chat_id: int):
        return await self.cfg.get_or_create(chat_id)


class SetAnyoneAllowedUseCase:
    def __init__(self, cfg_repo: ChatConfigRepoPort):
        self.cfg = cfg_repo

    async def execute(self, chat_id: int, value: bool):
        return await self.cfg.set_anyone_allowed(chat_id, value)


class SetUseEmojisUseCase:
    def __init__(self, cfg_repo: ChatConfigRepoPort):
        self.cfg = cfg_repo

    async def execute(self, chat_id: int, value: bool):
        return await self.cfg.set_use_emojis(chat_id, value)


# --- Tag groups creation ---

class EnsureGroupNameFreeUseCase:
    def __init__(self, grp_repo: TagGroupRepoPort):
        self.grp = grp_repo

    async def execute(self, chat_id: int, name: str) -> bool:
        return not await self.grp.exists(chat_id, name)


class CreateGroupWithMembersUseCase:
    def __init__(self, grp_repo: TagGroupRepoPort):
        self.grp = grp_repo

    async def execute(self, chat_id: int, name: str, created_by: int, member_ids: list[int]) -> None:
        if await self.grp.exists(chat_id, name):
            return
        await self.grp.create(chat_id, name, created_by)
        await self.grp.set_members(chat_id, name, member_ids)


# --- Tag groups listing (pagination) ---

@dataclass
class TagGroupItem:
    name_lower: str
    display_name: str


@dataclass
class TagGroupsPage:
    items: list[TagGroupItem]
    total: int
    page: int
    per_page: int


class ListTagGroupsUseCase:
    def __init__(self, grp_repo: TagGroupRepoPort):
        self.grp = grp_repo

    async def execute(self, chat_id: int, page: int, per_page: int = 10) -> TagGroupsPage:
        p = max(1, int(page))
        ps = max(1, min(50, int(per_page)))
        total = await self.grp.count_groups(chat_id)
        offset = (p - 1) * ps
        raw = await self.grp.list_groups(chat_id, limit=ps, offset=offset)
        items = [TagGroupItem(name_lower=n, display_name=d) for n, d in raw]
        return TagGroupsPage(items=items, total=total, page=p, per_page=ps)

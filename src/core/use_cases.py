from dataclasses import dataclass
from typing import Optional

from src.core.ports import ChatConfigRepoPort, MemberRepoPort, MTProtoPort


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
        self.emoji_limit = emoji_limit  # на будущее в домене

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


class TrackMemberOnMessageUseCase:
    def __init__(self, mem_repo: MemberRepoPort):
        self.mem = mem_repo

    async def execute(self, chat_id: int, user_id: int) -> None:
        await self.mem.add(chat_id, user_id)


class UpdateMemberOnStatusUseCase:
    def __init__(self, mem_repo: MemberRepoPort):
        self.mem = mem_repo

    async def join(self, chat_id: int, user_id: int) -> None:
        await self.mem.add(chat_id, user_id)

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

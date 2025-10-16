from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Optional


class ChatConfigRepoPort(ABC):
    @abstractmethod
    async def get_or_create(self, chat_id: int): ...

    @abstractmethod
    async def set_anyone_allowed(self, chat_id: int, value: bool): ...

    @abstractmethod
    async def set_use_emojis(self, chat_id: int, value: bool): ...


class MemberRepoPort(ABC):
    @abstractmethod
    async def add(self, chat_id: int, user_id: int) -> None: ...

    @abstractmethod
    async def remove(self, chat_id: int, user_id: int) -> None: ...

    @abstractmethod
    async def get_member_ids(self, chat_id: int) -> list[int]: ...

    @abstractmethod
    async def replace_all(self, chat_id: int, ids: Iterable[int]) -> None: ...


class MTProtoPort(ABC):
    @abstractmethod
    async def fetch_member_ids(self, bot_api_chat_id: int) -> Optional[list[int]]: ...

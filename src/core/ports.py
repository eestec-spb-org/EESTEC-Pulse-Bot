from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Optional, Dict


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
    async def add_with_username(self, chat_id: int, user_id: int, username: Optional[str]) -> None: ...

    @abstractmethod
    async def remove(self, chat_id: int, user_id: int) -> None: ...

    @abstractmethod
    async def get_member_ids(self, chat_id: int) -> list[int]: ...

    @abstractmethod
    async def replace_all(self, chat_id: int, ids: Iterable[int]) -> None: ...

    @abstractmethod
    async def resolve_ids_by_usernames(self, chat_id: int, usernames: Iterable[str]) -> Dict[str, int]: ...

    @abstractmethod
    async def upsert_many_usernames(self, chat_id: int, mapping: Dict[int, Optional[str]]) -> None: ...


class MTProtoPort(ABC):
    @abstractmethod
    async def fetch_member_ids(self, bot_api_chat_id: int) -> Optional[list[int]]: ...

    @abstractmethod
    async def lookup_user_ids(self, bot_api_chat_id: int, usernames: list[str]) -> Dict[str, int]: ...


class TagGroupRepoPort(ABC):
    @abstractmethod
    async def exists(self, chat_id: int, name: str) -> bool: ...

    @abstractmethod
    async def create(self, chat_id: int, name: str, created_by: int) -> None: ...

    @abstractmethod
    async def set_members(self, chat_id: int, name: str, ids: Iterable[int]) -> None: ...

    @abstractmethod
    async def get_member_ids(self, chat_id: int, name: str) -> list[int]: ...

    @abstractmethod
    async def count_groups(self, chat_id: int) -> int: ...

    @abstractmethod
    async def list_groups(self, chat_id: int, limit: int, offset: int) -> list[tuple[str, str]]: ...
    # возвращает список (name_lower, display_name)

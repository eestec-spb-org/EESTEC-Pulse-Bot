import asyncio
from typing import Optional, Dict, Any, List, Set

from telethon import TelegramClient
from telethon.errors import RPCError, FloodWaitError
from telethon.utils import get_peer_id

from src.logger import configure_logging
from src.settings import settings

logger = configure_logging(settings.logger_level)


class MTProtoManager:
    def __init__(self, api_id: Optional[int], api_hash: Optional[str], session_path: str):
        self._enabled = bool(api_id and api_hash)
        self._api_id = api_id
        self._api_hash = api_hash
        self._session_path = session_path  # полный путь без расширения .session
        self._client: Optional[TelegramClient] = None
        self._entity_map: Dict[str, Any] = {}
        self._user_maps: Dict[str, Dict[str, int]] = {}
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def start(self) -> None:
        if not self._enabled:
            logger.info("MTProto disabled: no api_id/api_hash provided")
            return
        # Telethon сам добавит .session к базе, если нужно
        self._client = TelegramClient(self._session_path, self._api_id, self._api_hash)
        try:
            await self._client.start()
            me = await self._client.get_me()
            logger.info("MTProto ready: user %s (%s) session=%s",
                        getattr(me, "username", None), me.id, self._session_path)
        except Exception as e:
            self._client = None
            self._enabled = False
            logger.error("MTProto start failed, fallback to DB/cache only: %s", e)

    async def stop(self) -> None:
        try:
            if self._client:
                await self._client.disconnect()
        except Exception:
            pass

    async def _resolve_entity(self, bot_api_chat_id: int):
        if not self._client:
            return None
        key = str(bot_api_chat_id)
        if key in self._entity_map:
            return self._entity_map[key]
        async with self._lock:
            if key in self._entity_map:
                return self._entity_map[key]
            try:
                async for d in self._client.iter_dialogs():
                    try:
                        entity = d.entity
                        if d.is_group or (d.is_channel and getattr(entity, "megagroup", False)):
                            if get_peer_id(entity) == bot_api_chat_id:
                                self._entity_map[key] = entity
                                logger.debug("MTProto entity resolved for chat %s", bot_api_chat_id)
                                break
                    except Exception:
                        continue
            except Exception as e:
                logger.error("MTProto dialogs scan failed: %s", e)
                return None
        return self._entity_map.get(key)

    async def _build_username_map(self, bot_api_chat_id: int) -> Optional[Dict[str, int]]:
        if not self._client:
            return None
        key = str(bot_api_chat_id)
        if key in self._user_maps:
            return self._user_maps[key]
        entity = await self._resolve_entity(bot_api_chat_id)
        if not entity:
            logger.warning("MTProto: chat %s not found or account not a member", bot_api_chat_id)
            return None

        mapping: Dict[str, int] = {}
        scanned = 0
        while True:
            try:
                async for p in self._client.iter_participants(entity):
                    scanned += 1
                    uname = getattr(p, "username", None)
                    if uname:
                        mapping[uname.lower()] = p.id
                break
            except FloodWaitError as e:
                logger.info("MTProto FloodWait %s sec", e.seconds)
                await asyncio.sleep(e.seconds + 1)
            except RPCError as e:
                logger.error("MTProto RPCError while building map for chat %s: %s", bot_api_chat_id, e)
                return None
            except Exception as e:
                logger.error("MTProto unexpected error while building map for chat %s: %s", bot_api_chat_id, e)
                return None

        self._user_maps[key] = mapping
        logger.debug("MTProto username map built: chat=%s scanned=%d usernames=%d",
                     bot_api_chat_id, scanned, len(mapping))
        return mapping

    async def fetch_member_ids(self, bot_api_chat_id: int) -> Optional[list[int]]:
        if not self._client:
            return None
        entity = await self._resolve_entity(bot_api_chat_id)
        if not entity:
            logger.warning("MTProto: chat %s not found or account not a member", bot_api_chat_id)
            return None

        ids: list[int] = []
        while True:
            try:
                async for p in self._client.iter_participants(entity):
                    if getattr(p, "bot", False):
                        continue
                    ids.append(p.id)
                break
            except FloodWaitError as e:
                logger.info("MTProto FloodWait %s sec", e.seconds)
                await asyncio.sleep(e.seconds + 1)
            except RPCError as e:
                logger.error("MTProto RPCError for chat %s: %s", bot_api_chat_id, e)
                return None
            except Exception as e:
                logger.error("MTProto unexpected error for chat %s: %s", bot_api_chat_id, e)
                return None

        ids = sorted(set(ids))
        logger.debug("MTProto fetched %d members for chat %s", len(ids), bot_api_chat_id)
        return ids

    async def lookup_user_ids(self, bot_api_chat_id: int, usernames: List[str]) -> Dict[str, int]:
        if not self._client or not usernames:
            return {}
        mapping = await self._build_username_map(bot_api_chat_id)
        if not mapping:
            return {}
        wanted: Set[str] = {u.lstrip("@").lower() for u in usernames if u}
        found = {u: mapping[u] for u in wanted if u in mapping}
        logger.debug("MTProto lookup: chat=%s requested=%d found=%d", bot_api_chat_id, len(wanted), len(found))
        return found


mtproto = MTProtoManager(
    settings.mtproto_api_id,
    settings.mtproto_api_hash,
    settings.mtproto_session_file,  # теперь в data по умолчанию
)

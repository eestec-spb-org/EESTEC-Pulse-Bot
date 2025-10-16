import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Iterable, List, Set, Optional, Dict, Any

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, ChatMemberUpdated, BotCommand
from random_unicode_emoji import random_emoji
from telethon import TelegramClient
from telethon.errors import RPCError, FloodWaitError
from telethon.utils import get_peer_id

from logger import configure_logging
from settings import settings

logger = configure_logging(settings.logger_level)

TRIGGER_REGEX = re.compile(r"(?i)^(?:@all|где\s+все[!?]*)$")
DATA_DIR = Path(__file__).parent.resolve() / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
MEMBERS_FILE = DATA_DIR / "members.json"


class MTProtoManager:
    def __init__(self, api_id: Optional[int], api_hash: Optional[str], session: str):
        self._enabled = bool(api_id and api_hash)
        self._api_id = api_id
        self._api_hash = api_hash
        self._session = session
        self._client: Optional[TelegramClient] = None
        self._map: Dict[str, Any] = {}
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def start(self) -> None:
        if not self._enabled:
            logger.info("MTProto disabled: no api_id/api_hash provided")
            return
        self._client = TelegramClient(self._session, self._api_id, self._api_hash)
        try:
            await self._client.start()
            me = await self._client.get_me()
            logger.info("MTProto ready: user %s (%s)", getattr(me, "username", None), me.id)
        except Exception as e:  # noqa: BLE001
            self._client = None
            self._enabled = False
            logger.error("MTProto start failed, fallback to cache only: %s", e)

    async def _resolve_entity(self, bot_api_chat_id: int):
        if not self._client:
            return None
        key = str(bot_api_chat_id)
        if key in self._map:
            return self._map[key]
        async with self._lock:
            if key in self._map:
                return self._map[key]
            try:
                async for d in self._client.iter_dialogs():
                    try:
                        entity = d.entity
                        if d.is_group or (d.is_channel and getattr(entity, "megagroup", False)):
                            if get_peer_id(entity) == bot_api_chat_id:
                                self._map[key] = entity
                                break
                    except Exception:
                        continue
            except Exception as e:
                logger.error("MTProto dialogs scan failed: %s", e)
                return None
        return self._map.get(key)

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
                await asyncio.sleep(e.seconds + 1)
            except RPCError as e:
                logger.error("MTProto RPCError for chat %s: %s", bot_api_chat_id, e)
                return None
            except Exception as e:  # noqa: BLE001
                logger.error("MTProto unexpected error for chat %s: %s", bot_api_chat_id, e)
                return None

        ids = sorted(set(ids))
        logger.debug("MTProto fetched %d members for chat %s", len(ids), bot_api_chat_id)
        return ids


mtproto = MTProtoManager(settings.mtproto_api_id, settings.mtproto_api_hash, settings.mtproto_session)


class MemberStore:
    def __init__(self, path: Path):
        self._path = path
        self._lock = asyncio.Lock()
        self._data: dict[str, list[int]] = {}

    async def load(self) -> None:
        if self._path.exists():
            try:
                self._data = json.loads(self._path.read_text(encoding="utf-8"))
            except Exception:
                logger.warning("Failed to load members cache. Recreating.")
                self._data = {}
        else:
            self._data = {}

    async def save(self) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._path)

    async def add(self, chat_id: int, user_id: int) -> None:
        async with self._lock:
            arr = self._data.setdefault(str(chat_id), [])
            if user_id not in arr:
                arr.append(user_id)
                await self.save()

    async def remove(self, chat_id: int, user_id: int) -> None:
        async with self._lock:
            arr = self._data.get(str(chat_id))
            if not arr:
                return
            try:
                arr.remove(user_id)
                await self.save()
            except ValueError:
                pass

    async def get_all(self, chat_id: int) -> list[int]:
        return list(self._data.get(str(chat_id), []))


store = MemberStore(MEMBERS_FILE)


def _validate_token_format_or_die(token: str) -> None:
    token_ok = re.match(r"^\d+:[A-Za-z0-9_-]{30,}$", token.strip()) is not None
    if not token_ok:
        logger.critical("Invalid bot token format. Check ALL_TG_BOT_TELEGRAM_TOKEN.")
        sys.exit(1)


async def _validate_token_online_or_die(bot: Bot) -> None:
    try:
        me = await bot.get_me()
        if not me.is_bot:
            logger.critical("Token refers to a user, not a bot.")
            sys.exit(1)
        logger.info("Credentials valid: bot @%s id=%s", me.username, me.id)
    except TelegramBadRequest as e:
        logger.critical("BadRequest during validation: %s", e)
        sys.exit(1)
    except TelegramAPIError as e:
        logger.critical("TelegramAPIError during validation: %s", e)
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        logger.critical("Unexpected error during validation: %s", e)
        sys.exit(1)


def build_mentions(
        users: Iterable[int],
        *,
        limit: int,
        exclude: Set[int] | None = None,
) -> List[str]:
    exclude = exclude or set()
    ids = [uid for uid in users if uid not in exclude]

    chunks: list[str] = []
    buf: list[str] = []
    counter = 0

    for emoji, uid in zip(random_emoji(count=len(ids)), ids):
        buf.append(f"[{emoji}](tg://user?id={uid})")
        counter += 1
        if counter >= limit:
            chunks.append("".join(buf))
            buf.clear()
            counter = 0

    if buf:
        chunks.append("".join(buf))
    return chunks


async def safe_send_text(
        bot: Bot,
        chat_id: int,
        text: str,
        *,
        parse_mode: ParseMode | None = None,
        thread_id: int | None = None,
        max_retries: int = 3,
) -> None:
    for attempt in range(1, max_retries + 1):
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=parse_mode,
                message_thread_id=thread_id,
            )
            return
        except TelegramBadRequest as e:
            # Не шлём в другой топик, если этот закрыт — это ожидаемо
            if "TOPIC_CLOSED" in str(e):
                logger.error("Cannot send to topic %s: TOPIC_CLOSED", thread_id)
                return
            logger.error("BadRequest on send_message: %s", e)
            return
        except TelegramRetryAfter as e:
            delay = int(getattr(e, "retry_after", 1)) + 1
            logger.warning("RetryAfter: sleeping %s seconds", delay)
            await asyncio.sleep(delay)
        except TelegramAPIError as e:
            logger.error("TelegramAPIError on send_message: %s", e)
            if attempt == max_retries:
                return
            await asyncio.sleep(attempt)
        except Exception as e:  # noqa: BLE001
            logger.exception("Unexpected error on send_message: %s", e)
            return


dp = Dispatcher()


@dp.message(CommandStart())
async def on_start(message: Message, bot: Bot):
    chat_id = message.chat.id
    user_id = message.from_user.id if message.from_user else 0
    thread_id = getattr(message, "message_thread_id", None)
    logger.info("User %d wrote '/start' in chat %d", user_id, chat_id)

    await safe_send_text(
        bot,
        chat_id,
        text=(
            "**Добро пожаловать!**\n"
            "Отправьте `@all` или `/all` — я упомяну всех участников.\n"
            "Если бот молчит на текстовый `@all`, используйте `/all` или выключите privacy в @BotFather."
        ),
        parse_mode=ParseMode.MARKDOWN,
        thread_id=thread_id,
    )


async def _run_tag_all(bot: Bot, message: Message) -> None:
    if message.chat.type not in ("group", "supergroup"):
        await safe_send_text(bot, message.chat.id, "Я работаю только в групповых чатах. Добавьте меня в группу.")
        return

    user = message.from_user
    if not user:
        return

    thread_id = getattr(message, "message_thread_id", None)

    try:
        cm = await bot.get_chat_member(message.chat.id, user.id)
        if cm.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
            await safe_send_text(
                bot,
                message.chat.id,
                "Недостаточно прав. Упоминать всех могут только администраторы или владелец чата.",
                thread_id=thread_id,
            )
            logger.info("User %d lacks permission in chat %d", user.id, message.chat.id)
            return
    except TelegramAPIError as e:
        logger.error("Failed to get_chat_member: %s", e)
        return

    member_ids: Optional[list[int]] = None
    if mtproto.enabled:
        member_ids = await mtproto.fetch_member_ids(message.chat.id)
    if member_ids is None:
        member_ids = await store.get_all(message.chat.id)

    chunks = build_mentions(member_ids, limit=settings.emoji_limit, exclude={user.id})

    if not chunks:
        hint = "Подключите MTProto (см. README) или наберите кеш активностью в чате."
        await safe_send_text(bot, message.chat.id, f"Нет пользователей для упоминания. {hint}", thread_id=thread_id)
        logger.info("No users to tag in chat %d", message.chat.id)
        return

    for chunk in chunks:
        await safe_send_text(
            bot,
            message.chat.id,
            text=chunk,
            parse_mode=ParseMode.MARKDOWN,
            thread_id=thread_id,
        )

    logger.info("Tagged members in chat %d by user %d", message.chat.id, user.id)


@dp.message(Command("all"))
async def on_cmd_all(message: Message, bot: Bot):
    await _run_tag_all(bot, message)


@dp.message(Command("where"))
async def on_cmd_where(message: Message, bot: Bot):
    await _run_tag_all(bot, message)


@dp.message(F.text.regexp(TRIGGER_REGEX))
async def on_tag_all_text(message: Message, bot: Bot):
    await _run_tag_all(bot, message)


@dp.message(F.chat.type.in_(["group", "supergroup"]))
async def on_any_group_message(message: Message):
    if message.from_user:
        await store.add(message.chat.id, message.from_user.id)


@dp.chat_member()
async def on_chat_member_update(event: ChatMemberUpdated):
    chat_id = event.chat.id
    new_status = event.new_chat_member.status
    user_id = event.new_chat_member.user.id

    if new_status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
        await store.add(chat_id, user_id)
    elif new_status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
        await store.remove(chat_id, user_id)


async def _app_main() -> None:
    if sys.platform.startswith("win"):
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        except Exception:
            pass

    await store.load()
    _validate_token_format_or_die(settings.telegram_token)

    bot = Bot(
        token=settings.telegram_token,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
    )
    await _validate_token_online_or_die(bot)

    await mtproto.start()

    try:
        await bot.set_my_commands(
            commands=[
                BotCommand(command="start", description="Запуск бота"),
                BotCommand(command="all", description="Упомянуть всех"),
                BotCommand(command="where", description="Где все?"),
            ]
        )
    except TelegramAPIError as e:
        logger.warning("Failed to set bot commands: %s", e)

    logger.info("Starting Tag All Bot… level=%s, emoji_limit=%s, mtproto=%s",
                settings.logger_level, settings.emoji_limit, mtproto.enabled)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(_app_main())

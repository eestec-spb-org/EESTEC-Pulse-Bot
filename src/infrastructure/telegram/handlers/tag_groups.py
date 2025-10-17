import re
from dataclasses import dataclass
from typing import Dict, Tuple, Set, List

from aiogram import Router, F
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
)

from src.core.use_cases import (
    TagGroupUseCase,
    EnsureGroupNameFreeUseCase,
    CreateGroupWithMembersUseCase,
    GetConfigUseCase,
)
from src.infrastructure.persistance.db import SessionLocal
from src.infrastructure.persistance.repositories import ChatConfigRepo, TagGroupRepo, MemberRepo
from src.infrastructure.telegram.messaging import safe_send_text, build_chunks
from src.logger import configure_logging
from src.services.mtproto import mtproto
from src.settings import settings

logger = configure_logging(settings.logger_level)

tag_groups_router = Router()
TAG_REGEX = re.compile(r"(?i)^(?:/tag|@tag)\s+([a-z0-9_\-]{1,64})\s*$")
NAME_RX = re.compile(r"^[a-z0-9_\-]{1,64}$", re.IGNORECASE)


async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


def _etype(ent) -> str:
    t = getattr(ent, "type", None)
    return t.value if hasattr(t, "value") else t


async def extract_user_ids_from_message(bot, message: Message) -> List[int]:
    """
    Порядок: text_mention / tg://user?id=... -> поиск @username в БД -> фолбэк MTProto -> запись в БД.
    """
    ids: Set[int] = set()
    usernames: Set[str] = set()
    text = message.text or ""

    for ent in (message.entities or []):
        t = _etype(ent)
        if t == "text_mention" and getattr(ent, "user", None):
            ids.add(ent.user.id)
        elif t == "text_link" and getattr(ent, "url", None):
            url = ent.url or ""
            if url.startswith("tg://user?id="):
                try:
                    ids.add(int(url.split("tg://user?id=")[1].split("&")[0]))
                except Exception:
                    pass
        elif t == "mention":
            try:
                uname = (text[ent.offset: ent.offset + ent.length]).lstrip("@")
                if uname:
                    usernames.add(uname)
            except Exception:
                continue

    for m in re.finditer(r"tg://user\?id=(\d+)", text):
        try:
            ids.add(int(m.group(1)))
        except Exception:
            pass

    unresolved: Set[str] = set()
    if usernames:
        async with SessionLocal() as s:
            repo = MemberRepo(s)
            found = await repo.resolve_ids_by_usernames(message.chat.id, usernames)
            ids.update(found.values())
            unresolved = {u.lower() for u in usernames if u.lower() not in found}

    # Фолбэк MTProto
    if unresolved and getattr(mtproto, "enabled", False):
        try:
            mapping = await mtproto.lookup_user_ids(message.chat.id, list(unresolved))
            if mapping:
                # сохраняем username в БД
                inv = {uid: uname for uname, uid in mapping.items()}
                async with SessionLocal() as s:
                    await MemberRepo(s).upsert_many_usernames(message.chat.id, inv)
                ids.update(mapping.values())
        except Exception as e:
            logger.debug("username lookup via MTProto failed: %s", e)

    # Подстраховка: если пользователь упомянул сам себя своим юзернеймом
    if message.from_user and message.from_user.username:
        if message.from_user.username.lower() in {u.lower() for u in usernames}:
            ids.add(message.from_user.id)

    logger.info("extract_user_ids: found=%d via_mentions=%d unresolved_after=%d",
                len(ids), len(usernames), len(unresolved))
    return list(ids)


@tag_groups_router.message(Command("tag"))
@tag_groups_router.message(F.text.regexp(TAG_REGEX))
async def run_tag_group(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id
    thread_id = getattr(message, "message_thread_id", None)

    m = TAG_REGEX.match(message.text or "")
    name = m.group(1) if m else None
    if not name:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) >= 2:
            name = parts[1]
    logger.info("tag_group: chat=%s user=%s name=%s thread=%s", chat_id, user_id, name, thread_id)
    if not name:
        await safe_send_text(bot, chat_id, "Использование: /tag <name>", thread_id=thread_id)
        return

    initiator_is_admin = await _is_admin(bot, chat_id, user_id)

    async with SessionLocal() as s:
        uc = TagGroupUseCase(ChatConfigRepo(s), TagGroupRepo(s))
        result = await uc.execute(chat_id, name, initiator_is_admin)
        cfg = await GetConfigUseCase(ChatConfigRepo(s)).execute(chat_id)

    if not result.allowed:
        logger.info("tag_group: forbidden chat=%s user=%s name=%s", chat_id, user_id, name)
        await safe_send_text(
            bot,
            chat_id,
            "Недостаточно прав. Упоминать группы могут только администраторы или владелец чата.",
            thread_id=thread_id,
        )
        return

    if not result.member_ids:
        logger.info("tag_group: empty_members chat=%s name=%s", chat_id, name)
        await safe_send_text(
            bot, chat_id,
            f"Группа <code>{name}</code> пуста или не существует.",
            parse_mode=ParseMode.HTML, thread_id=thread_id
        )
        return

    logger.info("tag_group: members=%d limit=%d use_emojis=%s", len(result.member_ids), settings.emoji_limit,
                cfg.use_emojis)
    chunks = await build_chunks(
        bot, chat_id, result.member_ids,
        limit=settings.emoji_limit, exclude={user_id}, use_emojis=cfg.use_emojis,
    )
    for i, chunk in enumerate(chunks, 1):
        logger.debug("tag_group: send chunk %d/%d len_chars=%d", i, len(chunks), len(chunk))
        await safe_send_text(bot, chat_id, text=chunk, parse_mode=ParseMode.MARKDOWN, thread_id=thread_id)


# ---- мастер /tag_create <name> ----
@dataclass
class _Wizard:
    chat_id: int
    user_id: int
    group_name: str
    prompt_msg_id: int


_WIZ: Dict[Tuple[int, int], _Wizard] = {}


@tag_groups_router.message(Command("tag_create"))
async def tag_create_start(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id
    thread_id = getattr(message, "message_thread_id", None)

    if not await _is_admin(bot, chat_id, user_id):
        await safe_send_text(bot, chat_id, "Создавать группы могут только администраторы.", thread_id=thread_id)
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not NAME_RX.match(parts[1]):
        await safe_send_text(
            bot, chat_id, "Использование: /tag_create <name>  (латиница, цифры, _ или -)", thread_id=thread_id
        )
        return
    name = parts[1].strip()

    async with SessionLocal() as s:
        ok = await EnsureGroupNameFreeUseCase(TagGroupRepo(s)).execute(chat_id, name)
    if not ok:
        await safe_send_text(
            bot, chat_id, f"Имя группы занято: <code>{name}</code>", parse_mode=ParseMode.HTML, thread_id=thread_id
        )
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Отмена", callback_data="cancel_tag_create")]])
    sent = await bot.send_message(
        chat_id,
        (
            f"Создание группы <code>{name}</code>.\n"
            "Отправьте одним сообщением облако упоминаний тех, кого включить.\n"
            "Кнопка «Отмена» завершит создание."
        ),
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
        message_thread_id=thread_id,
    )
    _WIZ[(chat_id, user_id)] = _Wizard(chat_id, user_id, name, sent.message_id)
    logger.info("Wizard started: chat=%d user=%d name=%s", chat_id, user_id, name)


@tag_groups_router.callback_query(F.data == "cancel_tag_create")
async def tag_create_cancel(cb: CallbackQuery):
    chat_id = cb.message.chat.id if cb.message else 0
    user_id = cb.from_user.id
    st = _WIZ.get((chat_id, user_id))
    if not st:
        await cb.answer("Нет активного создания.")
        return
    try:
        await cb.message.delete()
    except Exception:
        pass
    _WIZ.pop((chat_id, user_id), None)
    await cb.answer("Отменено.")
    logger.info("Wizard canceled: chat=%d user=%d", chat_id, user_id)


@tag_groups_router.message()
async def tag_create_collect(message: Message, bot):
    if not message.from_user or message.chat.type not in ("group", "supergroup"):
        return
    key = (message.chat.id, message.from_user.id)
    st = _WIZ.get(key)
    if not st:
        return
    if message.text and message.text.startswith("/"):
        return

    ids = await extract_user_ids_from_message(bot, message)
    if not ids:
        await safe_send_text(
            bot, message.chat.id, "Не нашёл ни одного упоминания. Отправьте ещё раз или нажмите Отмена."
        )
        return

    async with SessionLocal() as s:
        uc = CreateGroupWithMembersUseCase(TagGroupRepo(s))
        await uc.execute(message.chat.id, st.group_name, message.from_user.id, ids)

    try:
        await bot.delete_message(message.chat.id, st.prompt_msg_id)
    except Exception:
        pass

    _WIZ.pop(key, None)
    await safe_send_text(
        bot,
        message.chat.id,
        f"Группа <code>{st.group_name}</code> создана. Участников: <b>{len(set(ids))}</b>.",
        parse_mode=ParseMode.HTML,
        thread_id=getattr(message, "message_thread_id", None),
    )
    logger.info(
        "Group created: chat=%d name=%s members=%d by=%d",
        message.chat.id, st.group_name, len(set(ids)), message.from_user.id
    )

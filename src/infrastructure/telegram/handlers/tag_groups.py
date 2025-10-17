import math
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
    ListTagGroupsUseCase,
    TagGroupsPage,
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
MENU_TRIGGER_RX = re.compile(r"(?i)^\s*@tag\s*$")


# --- helpers ---

async def _is_admin(bot, chat_id: int, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


def _etype(ent) -> str:
    t = getattr(ent, "type", None)
    return t.value if hasattr(t, "value") else t


# ===== username/id extraction unchanged =====
async def extract_user_ids_from_message(bot, message: Message) -> List[int]:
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

    if unresolved and getattr(mtproto, "enabled", False):
        try:
            mapping = await mtproto.lookup_user_ids(message.chat.id, list(unresolved))
            if mapping:
                inv = {uid: uname for uname, uid in mapping.items()}
                async with SessionLocal() as s:
                    await MemberRepo(s).upsert_many_usernames(message.chat.id, inv)
                ids.update(mapping.values())
        except Exception as e:
            logger.debug("username lookup via MTProto failed: %s", e)

    if message.from_user and message.from_user.username:
        if message.from_user.username.lower() in {u.lower() for u in usernames}:
            ids.add(message.from_user.id)

    logger.info("extract_user_ids: found=%d via_mentions=%d unresolved_after=%d",
                len(ids), len(usernames), len(unresolved))
    return list(ids)


# ===== menu state =====
@dataclass
class _MenuState:
    chat_id: int
    message_id: int
    page: int
    per_page: int
    total_pages: int
    names: List[str]  # name_lower текущей страницы
    labels: List[str]  # display_name текущей страницы


_MENUS: Dict[Tuple[int, int], _MenuState] = {}  # key=(chat_id, message_id)


def _build_menu_markup(page: TagGroupsPage) -> InlineKeyboardMarkup:
    pages = max(1, math.ceil(page.total / page.per_page))
    kb_rows: List[List[InlineKeyboardButton]] = []

    for idx, it in enumerate(page.items):
        kb_rows.append([InlineKeyboardButton(text=it.display_name, callback_data=f"tgS:{idx}")])

    nav_row: List[InlineKeyboardButton] = []
    if pages > 1:
        if page.page > 1:
            nav_row.append(InlineKeyboardButton(text="◀", callback_data=f"tgP:{page.page - 1}"))
        nav_row.append(InlineKeyboardButton(text=f"{page.page}/{pages}", callback_data="tgN"))
        if page.page < pages:
            nav_row.append(InlineKeyboardButton(text="▶", callback_data=f"tgP:{page.page + 1}"))
    nav_row.append(InlineKeyboardButton(text="✖", callback_data="tgX"))
    kb_rows.append(nav_row)

    return InlineKeyboardMarkup(inline_keyboard=kb_rows)


async def _show_groups_menu(message: Message, bot):
    chat_id = message.chat.id
    thread_id = getattr(message, "message_thread_id", None)
    async with SessionLocal() as s:
        page = await ListTagGroupsUseCase(TagGroupRepo(s)).execute(chat_id, page=1, per_page=10)

    if page.total == 0:
        await safe_send_text(
            bot, chat_id,
            "Группы не найдены. Создайте: <code>/tag_create &lt;name&gt;</code>.",
            parse_mode=ParseMode.HTML, thread_id=thread_id
        )
        return

    kb = _build_menu_markup(page)
    txt = f"Выберите группу (всего: {page.total}). Стр. {page.page}/{max(1, math.ceil(page.total / page.per_page))}"
    sent = await bot.send_message(chat_id, txt, reply_markup=kb, message_thread_id=thread_id)
    _MENUS[(chat_id, sent.message_id)] = _MenuState(
        chat_id=chat_id,
        message_id=sent.message_id,
        page=page.page,
        per_page=page.per_page,
        total_pages=max(1, math.ceil(page.total / page.per_page)),
        names=[i.name_lower for i in page.items],
        labels=[i.display_name for i in page.items],
    )
    logger.info("groups_menu opened: chat=%s msg=%s total=%s", chat_id, sent.message_id, page.total)


async def _send_group_tags(bot, chat_id: int, user_id: int, thread_id: int | None, name: str):
    initiator_is_admin = await _is_admin(bot, chat_id, user_id)
    async with SessionLocal() as s:
        uc = TagGroupUseCase(ChatConfigRepo(s), TagGroupRepo(s))
        result = await uc.execute(chat_id, name, initiator_is_admin)
        cfg = await GetConfigUseCase(ChatConfigRepo(s)).execute(chat_id)

    if not result.allowed:
        await safe_send_text(
            bot, chat_id,
            "Недостаточно прав. Упоминать группы могут только администраторы или владелец чата.",
            thread_id=thread_id,
        )
        return

    if not result.member_ids:
        await safe_send_text(
            bot, chat_id,
            f"Группа <code>{name}</code> пуста или не существует.",
            parse_mode=ParseMode.HTML, thread_id=thread_id
        )
        return

    chunks = await build_chunks(
        bot, chat_id, result.member_ids,
        limit=settings.emoji_limit, exclude={user_id}, use_emojis=cfg.use_emojis,
    )
    for chunk in chunks:
        await safe_send_text(bot, chat_id, text=chunk, parse_mode=ParseMode.MARKDOWN, thread_id=thread_id)


# ===== handlers =====

@tag_groups_router.message(F.text.regexp(MENU_TRIGGER_RX))  # <— НОВОЕ
async def open_menu_on_at_tag(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return
    await _show_groups_menu(message, bot)


@tag_groups_router.message(Command("tag"))
@tag_groups_router.message(F.text.regexp(TAG_REGEX))
async def run_tag_group(message: Message, bot):
    if message.chat.type not in ("group", "supergroup") or not message.from_user:
        return
    chat_id = message.chat.id
    user_id = message.from_user.id
    thread_id = getattr(message, "message_thread_id", None)

    # try get explicit name
    m = TAG_REGEX.match(message.text or "")
    name = m.group(1) if m else None
    if not name:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) >= 2 and NAME_RX.match(parts[1] or ""):
            name = parts[1]

    if not name:
        await _show_groups_menu(message, bot)
        return

    await _send_group_tags(bot, chat_id, user_id, thread_id, name)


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


# ===== menu callbacks =====

@tag_groups_router.callback_query(F.data.startswith("tgP:"))
async def on_menu_page(cb: CallbackQuery, bot):
    if not cb.message:
        await cb.answer()
        return
    chat_id = cb.message.chat.id
    msg_id = cb.message.message_id
    try:
        new_page = int((cb.data or "0").split(":", 1)[1])
    except Exception:
        await cb.answer("Ошибка страницы")
        return

    async with SessionLocal() as s:
        page = await ListTagGroupsUseCase(TagGroupRepo(s)).execute(chat_id, page=new_page, per_page=10)

    if page.total == 0:
        try:
            await cb.message.edit_text("Группы не найдены.")
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        _MENUS.pop((chat_id, msg_id), None)
        await cb.answer()
        return

    kb = _build_menu_markup(page)
    txt = f"Выберите группу (всего: {page.total}). Стр. {page.page}/{max(1, math.ceil(page.total / page.per_page))}"
    try:
        await cb.message.edit_text(txt)
        await cb.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass

    _MENUS[(chat_id, msg_id)] = _MenuState(
        chat_id=chat_id,
        message_id=msg_id,
        page=page.page,
        per_page=page.per_page,
        total_pages=max(1, math.ceil(page.total / page.per_page)),
        names=[i.name_lower for i in page.items],
        labels=[i.display_name for i in page.items],
    )
    await cb.answer(f"Стр. {page.page}")


@tag_groups_router.callback_query(F.data.startswith("tgS:"))
async def on_menu_select(cb: CallbackQuery, bot):
    if not cb.message:
        await cb.answer()
        return
    chat_id = cb.message.chat.id
    msg_id = cb.message.message_id
    st = _MENUS.get((chat_id, msg_id))
    if not st:
        await cb.answer("Меню устарело")
        try:
            await cb.message.delete()
        except Exception:
            pass
        return
    try:
        idx = int((cb.data or "tgS:-1").split(":", 1)[1])
    except Exception:
        await cb.answer("Ошибка выбора")
        return
    if idx < 0 or idx >= len(st.names):
        await cb.answer("Неизвестная группа")
        return
    name = st.names[idx]
    thread_id = getattr(cb.message, "message_thread_id", None)

    try:
        await cb.message.delete()
    except Exception:
        pass
    _MENUS.pop((chat_id, msg_id), None)

    await _send_group_tags(bot, chat_id, cb.from_user.id, thread_id, name)
    await cb.answer("Готово")


@tag_groups_router.callback_query(F.data == "tgX")
async def on_menu_close(cb: CallbackQuery):
    if cb.message:
        _MENUS.pop((cb.message.chat.id, cb.message.message_id), None)
        try:
            await cb.message.delete()
        except Exception:
            pass
    await cb.answer("Закрыто")


@tag_groups_router.callback_query(F.data == "tgN")
async def on_menu_noop(cb: CallbackQuery):
    await cb.answer()

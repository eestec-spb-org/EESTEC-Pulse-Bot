import asyncio
from typing import Iterable, List, Set

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter
from aiogram.types import User
from random_unicode_emoji import random_emoji

from src.logger import configure_logging
from src.settings import settings

logger = configure_logging(settings.logger_level)


def _display_text_for_user(u: User) -> str:
    if u.username:
        return f"@{u.username}"
    if u.full_name:
        return u.full_name
    return "user"


async def build_chunks(
        bot: Bot,
        chat_id: int,
        ids: Iterable[int],
        *,
        limit: int,
        exclude: Set[int] | None,
        use_emojis: bool,
) -> List[str]:
    exclude = exclude or set()
    ids_seq = [i for i in ids if i not in exclude]

    chunks: list[str] = []
    buf: list[str] = []
    counter = 0
    emojis_iter = iter(random_emoji(count=len(ids_seq))) if use_emojis else None

    for uid in ids_seq:
        if use_emojis:
            emoji = next(emojis_iter)
            text = f"[{emoji}](tg://user?id={uid})"
        else:
            try:
                cm = await bot.get_chat_member(chat_id, uid)
                disp = _display_text_for_user(cm.user)
            except TelegramAPIError:
                disp = "user"
            text = f"[{disp}](tg://user?id={uid})"

        buf.append(text)
        counter += 1

        if counter >= limit:
            chunks.append(" ".join(buf))
            buf.clear()
            counter = 0

    if buf:
        chunks.append(" ".join(buf))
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
        except Exception as e:
            logger.exception("Unexpected error on send_message: %s", e)
            return

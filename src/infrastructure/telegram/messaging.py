import asyncio
from typing import Iterable, List, Set

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter, TelegramNetworkError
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
    logger.debug("build_chunks: chat=%s ids=%d limit=%d use_emojis=%s", chat_id, len(ids_seq), limit, use_emojis)

    chunks: list[str] = []
    buf: list[str] = []
    counter = 0
    emojis_iter = iter(random_emoji(count=len(ids_seq))) if use_emojis else None

    for uid in ids_seq:
        if use_emojis:
            try:
                emoji = next(emojis_iter)
            except StopIteration:
                emoji = "🙂"
            text = f"[{emoji}](tg://user?id={uid})"
        else:
            try:
                cm = await bot.get_chat_member(chat_id, uid)
                disp = _display_text_for_user(cm.user)
            except TelegramAPIError as e:
                logger.debug("get_chat_member failed for uid=%s: %s", uid, e)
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
    logger.debug("build_chunks: chunks=%d", len(chunks))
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
    delay = 1.0
    last_err: Exception | None = None

    for attempt in range(1, max_retries + 1):
        try:
            logger.debug("send_message attempt=%d chat=%s thread=%s parse_mode=%s", attempt, chat_id, thread_id,
                         parse_mode)
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=parse_mode,
                message_thread_id=thread_id,
            )
            logger.debug("send_message success")
            return
        except TelegramRetryAfter as e:
            ra = float(getattr(e, "retry_after", delay))
            logger.debug("send_message retry_after=%s", ra)
            await asyncio.sleep(ra + 0.5)
        except TelegramBadRequest as e:
            s = str(e)
            if "TOPIC_CLOSED" in s or "MESSAGE_THREAD_NOT_FOUND" in s:
                logger.info("send_message: topic issue, retry without thread_id")
                try:
                    await bot.send_message(chat_id=chat_id, text=text, parse_mode=parse_mode)
                    logger.debug("send_message success without thread_id")
                    return
                except Exception as e2:
                    last_err = e2
                    continue
            if "can't parse entities" in s.lower() or "parse entities" in s.lower():
                logger.info("send_message: parse error, retry without parse_mode")
                try:
                    await bot.send_message(chat_id=chat_id, text=text, message_thread_id=thread_id)
                    logger.debug("send_message success without parse_mode")
                    return
                except Exception as e2:
                    last_err = e2
            else:
                last_err = e
        except (TelegramNetworkError, TelegramAPIError) as e:
            last_err = e
            logger.debug("send_message network/api error: %s", e)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 10.0)
        except Exception as e:
            last_err = e
            logger.debug("send_message unexpected error: %s", e)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 10.0)

    logger.warning("send_message failed after retries: %s", last_err)

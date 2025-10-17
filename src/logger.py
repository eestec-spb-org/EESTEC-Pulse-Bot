import logging
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from src.settings import settings

LOGS_DIR = Path(settings.logs_dir)
LOGS_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)

LOG_FILE = LOGS_DIR / "app.log"
if not LOG_FILE.exists():
    LOG_FILE.touch(mode=0o644)


def configure_logging(level_name: str) -> logging.Logger:
    logger = logging.getLogger("tag_all_bot")
    logger.propagate = False
    if logger.handlers:
        logger.setLevel(level_name)
        logging.getLogger("aiogram").setLevel(level_name)
        logging.getLogger("telethon").setLevel(level_name)
        return logger

    logger.setLevel(level_name)

    fmt = logging.Formatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_h = TimedRotatingFileHandler(LOG_FILE, when="D", interval=1, backupCount=7, encoding="utf-8")
    file_h.setFormatter(fmt)

    stream_h = logging.StreamHandler(stream=sys.stdout)
    stream_h.setFormatter(fmt)

    logger.addHandler(file_h)
    logger.addHandler(stream_h)

    logging.getLogger("aiogram").setLevel(level_name)
    logging.getLogger("telethon").setLevel(level_name)
    return logger

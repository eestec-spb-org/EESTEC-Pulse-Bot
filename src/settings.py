from pathlib import Path
from typing import Literal, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT_DIR / ".env"


class Settings(BaseSettings):
    # Bot API
    telegram_token: str

    # MTProto
    mtproto_api_id: Optional[int] = None
    mtproto_api_hash: Optional[str] = None
    # старый вариант имени сессии поддержан (без расширения). Можно переопределить путём ниже.
    mtproto_session: str = "mtproto_session"
    # директории и пути
    data_dir: Path = ROOT_DIR / "data"
    logs_dir: Path = ROOT_DIR / "logs"
    # опционально: задать директорию или полный путь к сессии
    mtproto_session_dir: Optional[Path] = None
    mtproto_session_path: Optional[Path] = None

    # DB
    database_url: str = "sqlite+aiosqlite:///data/bot.db"

    # Misc
    emoji_limit: int = Field(default=20, ge=1)
    logger_level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"] = "INFO"

    model_config = SettingsConfigDict(
        extra="ignore",
        env_file=ENV_PATH,
        case_sensitive=False,
    )

    @property
    def mtproto_enabled(self) -> bool:
        return bool(self.mtproto_api_id and self.mtproto_api_hash)

    @property
    def mtproto_session_file(self) -> str:
        """
        Итоговый путь для Telethon. Если задан mtproto_session_path — используем его.
        Иначе <mtproto_session_dir or data_dir>/<mtproto_session>.
        """
        if self.mtproto_session_path:
            p = Path(self.mtproto_session_path)
        else:
            base_dir = self.mtproto_session_dir or self.data_dir
            p = Path(base_dir) / (self.mtproto_session or "mtproto_session")
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return str(p)


settings = Settings()

from typing import Literal, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Bot API
    telegram_token: str

    # Параметры MTProto для онлайн-подтягивания участников
    mtproto_api_id: Optional[int] = None
    mtproto_api_hash: Optional[str] = None
    mtproto_session: str = "mtproto_session"

    emoji_limit: int = Field(default=20, ge=1)
    logger_level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"] = "INFO"

    model_config = SettingsConfigDict(
        extra="ignore",
        env_file=".env",
        case_sensitive=False,
    )

    @property
    def mtproto_enabled(self) -> bool:
        return bool(self.mtproto_api_id and self.mtproto_api_hash)


settings = Settings()

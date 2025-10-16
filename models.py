from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ChatConfig(Base):
    __tablename__ = "chat_configs"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    anyone_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # по умолчанию только админы
    use_emojis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)  # по умолчанию эмодзи
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

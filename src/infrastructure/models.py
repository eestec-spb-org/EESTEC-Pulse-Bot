from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, func, Index
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.db import Base


class ChatConfig(Base):
    __tablename__ = "chat_configs"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    anyone_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    use_emojis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class ChatMember(Base):
    __tablename__ = "chat_members"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    __table_args__ = (Index("ix_chat_members_chat", "chat_id"),)

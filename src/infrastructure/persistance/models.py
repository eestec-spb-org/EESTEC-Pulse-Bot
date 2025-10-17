from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, func, Index, String, UniqueConstraint, ForeignKeyConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistance.db import Base


class ChatConfig(Base):
    __tablename__ = "chat_configs"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    anyone_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    use_emojis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class User(Base):
    """
    Уникальный пользователь в рамках чата.
    """
    __tablename__ = "users"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str | None] = mapped_column(String(32), nullable=True)
    username_lower: Mapped[str | None] = mapped_column(String(32), nullable=True)

    __table_args__ = (
        Index("ix_users_chat", "chat_id"),
        Index("ix_users_chat_username", "chat_id", "username_lower"),
    )


class TagGroup(Base):
    __tablename__ = "tag_groups"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name_lower: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("chat_id", "name_lower", name="uq_tag_groups_chat_name"),
        Index("ix_tag_groups_chat", "chat_id"),
    )


class TagGroupMember(Base):
    """
    Связь группа -> пользователь (из таблицы users).
    """
    __tablename__ = "tag_group_members"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name_lower: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    __table_args__ = (
        Index("ix_tgm_chat_name", "chat_id", "name_lower"),
        ForeignKeyConstraint(
            ["chat_id", "user_id"],
            ["users.chat_id", "users.user_id"],
            name="fk_tgm_user",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["chat_id", "name_lower"],
            ["tag_groups.chat_id", "tag_groups.name_lower"],
            name="fk_tgm_group",
            ondelete="CASCADE",
        ),
    )

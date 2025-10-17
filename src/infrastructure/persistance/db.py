from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase

from src.settings import settings

DATA_DIR = Path(settings.data_dir)
if settings.database_url.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)


class Base(DeclarativeBase):
    pass


engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=False,
    future=True,
    pool_pre_ping=True,
)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragma(dbapi_connection, connection_record):
        cur = dbapi_connection.cursor()
        try:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
        finally:
            cur.close()

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db(base_cls: type[DeclarativeBase]) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(base_cls.metadata.create_all)

        if settings.database_url.startswith("sqlite"):
            def _migrate(cn):
                rows = cn.exec_driver_sql("PRAGMA table_info(users)").fetchall()
                cols = {row[1] for row in rows}
                if "username" not in cols:
                    cn.exec_driver_sql("ALTER TABLE users ADD COLUMN username VARCHAR(32)")
                if "username_lower" not in cols:
                    cn.exec_driver_sql("ALTER TABLE users ADD COLUMN username_lower VARCHAR(32)")
                cn.exec_driver_sql(
                    "CREATE INDEX IF NOT EXISTS ix_users_chat_username ON users (chat_id, username_lower)"
                )

            await conn.run_sync(_migrate)

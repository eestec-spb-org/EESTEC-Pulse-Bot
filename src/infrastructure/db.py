from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase

from src.settings import settings

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
if settings.database_url.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)


class Base(DeclarativeBase):
    pass


engine: AsyncEngine = create_async_engine(settings.database_url, echo=False, future=True)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db(base_cls: type[DeclarativeBase]) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(base_cls.metadata.create_all)

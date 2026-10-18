from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings

settings = get_settings()

# У тестах кожен тест має свій event loop, тому пул зʼєднань там вимикаємо
engine = create_async_engine(
    settings.database_url,
    poolclass=NullPool if settings.app_env == "test" else None,
    pool_pre_ping=settings.app_env != "test",
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI-залежність: одна сесія на запит."""
    async with SessionLocal() as session:
        yield session

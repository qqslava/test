from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings

settings = get_settings()

# A pooled connection is bound to the event loop that opened it. Tests (one loop per test)
# and Celery tasks (one asyncio.run() per task) create many loops, so they don't pool.
_no_pool = settings.app_env == "test" or settings.db_null_pool

engine = create_async_engine(
    settings.database_url,
    poolclass=NullPool if _no_pool else None,
    pool_pre_ping=not _no_pool,
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with SessionLocal() as session:
        yield session

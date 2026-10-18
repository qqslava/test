from collections.abc import AsyncIterator

from redis.asyncio import Redis

from app.config import get_settings


async def get_redis() -> AsyncIterator[Redis]:
    """FastAPI dependency: a Redis client scoped to the request."""
    client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()

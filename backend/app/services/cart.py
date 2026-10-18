"""Shopping cart stored in Redis as a hash: cart:{user_id} -> {product_id: quantity}.

Carts are short-lived, written often and never queried across users — a natural fit
for Redis rather than Postgres. Prices are NOT stored here: they're always read fresh
from the database, so a cart can never lock in a stale price.
"""

from datetime import timedelta

from redis.asyncio import Redis

from app.config import get_settings


class Cart:
    def __init__(self, redis: Redis, user_id: int):
        self._redis = redis
        self.key = f"cart:{user_id}"

    async def items(self) -> dict[int, int]:
        raw = await self._redis.hgetall(self.key)
        return {int(pid): int(qty) for pid, qty in raw.items()}

    async def set(self, product_id: int, quantity: int) -> None:
        await self._redis.hset(self.key, str(product_id), quantity)
        await self._touch()

    async def remove(self, product_id: int) -> None:
        await self._redis.hdel(self.key, str(product_id))

    async def clear(self) -> None:
        await self._redis.delete(self.key)

    async def _touch(self) -> None:
        # Sliding expiry: an abandoned cart disappears after N days of inactivity
        await self._redis.expire(self.key, timedelta(days=get_settings().cart_ttl_days))

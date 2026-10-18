from fastapi import APIRouter, Response, status
from redis.asyncio import Redis
from sqlalchemy import text

from app.config import get_settings
from app.db import engine
from app.storage import StorageError, get_storage

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def liveness() -> dict:
    """Process is alive. Touches nothing external — for liveness probes."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness(response: Response) -> dict:
    """Ready to accept traffic: checks the database, Redis and object storage."""
    checks: dict[str, str] = {}

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001 — any failure matters for a health check
        checks["database"] = f"error: {exc.__class__.__name__}"

    try:
        async with Redis.from_url(get_settings().redis_url) as redis:
            await redis.ping()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"error: {exc.__class__.__name__}"

    try:
        await get_storage().ping()
        checks["storage"] = "ok"
    except StorageError as exc:
        checks["storage"] = f"error: {exc.__class__.__name__}"

    healthy = all(v == "ok" for v in checks.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if healthy else "degraded", "checks": checks}

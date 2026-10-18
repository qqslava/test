from sqlalchemy import text

from app.db import engine


async def test_liveness(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_readiness_all_services_up(client):
    resp = await client.get("/health/ready")
    assert resp.status_code == 200, resp.json()
    body = resp.json()
    assert body["status"] == "ok"
    assert body["checks"] == {"database": "ok", "redis": "ok"}


async def test_readiness_reports_redis_down(client, monkeypatch):
    from app.config import get_settings

    # A port where nothing is guaranteed to listen
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    resp = await client.get("/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["redis"].startswith("error")


async def test_migrations_applied():
    async with engine.connect() as conn:
        version = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        table = (await conn.execute(text("SELECT to_regclass('public.categories')"))).scalar()
    assert version == "0001"
    assert table == "categories"

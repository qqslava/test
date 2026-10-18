from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.config import get_settings
from app.db import engine


async def test_liveness(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_readiness_all_services_up(client):
    resp = await client.get("/health/ready")
    assert resp.status_code == 200, resp.json()
    assert resp.json() == {
        "status": "ok",
        "checks": {"database": "ok", "redis": "ok", "storage": "ok"},
    }


async def test_readiness_reports_redis_down(client, monkeypatch):
    # A port where nothing is guaranteed to listen
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    resp = await client.get("/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["redis"].startswith("error")


async def test_database_is_at_latest_migration():
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    async with engine.connect() as conn:
        version = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    assert version == head

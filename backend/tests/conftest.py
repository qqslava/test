"""Test setup: tests never touch dev data.

- Postgres: a separate `<db>_test` database, created and migrated once per session
- Redis:    logical DB 15, flushed before each test
- Storage:  a separate `<bucket>-test` bucket
- Email:    captured in memory (app.email.OUTBOX)
- Celery:   tasks run inline (eager mode), no broker needed
"""

import asyncio
import os
from urllib.parse import urlsplit, urlunsplit

# Must be set before importing the app: the engine is created on app.db import
os.environ["APP_ENV"] = "test"

_db_url = urlsplit(os.environ["DATABASE_URL"])
DEV_DB_NAME = _db_url.path.lstrip("/")
TEST_DB_NAME = f"{DEV_DB_NAME}_test"
os.environ["DATABASE_URL"] = urlunsplit(_db_url._replace(path=f"/{TEST_DB_NAME}"))

_redis_url = urlsplit(os.environ["REDIS_URL"])
os.environ["REDIS_URL"] = urlunsplit(_redis_url._replace(path="/15"))

os.environ["S3_BUCKET"] = f"{os.environ.get('S3_BUCKET', 'shop-media')}-test"
os.environ["EMAIL_BACKEND"] = "memory"

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from redis.asyncio import Redis  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.email import OUTBOX  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Role, User  # noqa: E402
from app.storage import get_storage  # noqa: E402

PASSWORD = "correct-horse-battery"


async def _create_test_database() -> None:
    # asyncpg wants a plain postgresql:// DSN pointing at an existing DB
    dsn = urlunsplit(_db_url._replace(scheme="postgresql", path="/postgres"))
    conn = await asyncpg.connect(dsn)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
def _prepare_environment():
    asyncio.run(_create_test_database())
    # Real migrations, not create_all(): tests also prove the migrations work
    command.upgrade(Config("alembic.ini"), "head")
    asyncio.run(get_storage().ensure_bucket())


@pytest.fixture(autouse=True)
async def _clean_state():
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    async with Redis.from_url(get_settings().redis_url) as redis:
        await redis.flushdb()
    OUTBOX.clear()
    yield


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _make_user(email: str, role: Role) -> User:
    async with SessionLocal() as session:
        user = User(email=email, hashed_password=hash_password(PASSWORD), role=role)
        session.add(user)
        await session.commit()
        return user


async def _login(client: AsyncClient, email: str) -> dict:
    resp = await client.post("/auth/login", data={"username": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
def login_as(client):
    """Factory: create a user and return auth headers for them."""

    async def _login_as(email: str, role: Role = Role.CUSTOMER) -> dict:
        await _make_user(email, role)
        tokens = await _login(client, email)
        return {"Authorization": f"Bearer {tokens['access_token']}"}

    return _login_as


@pytest.fixture
async def customer_headers(login_as) -> dict:
    return await login_as("customer@example.com")


@pytest.fixture
async def admin_headers(login_as) -> dict:
    return await login_as("admin@example.com", Role.ADMIN)


@pytest.fixture
async def category(client, admin_headers) -> dict:
    resp = await client.post(
        "/categories", json={"name": "Laptops", "slug": "laptops"}, headers=admin_headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
def make_product(client, admin_headers, category):
    async def _make(**overrides) -> dict:
        body = {
            "category_id": category["id"],
            "name": "ThinkPad X1",
            "slug": "thinkpad-x1",
            "description": "Business laptop",
            "price": "1499.99",
            "stock": 5,
        } | overrides
        resp = await client.post("/products", json=body, headers=admin_headers)
        assert resp.status_code == 201, resp.text
        return resp.json()

    return _make

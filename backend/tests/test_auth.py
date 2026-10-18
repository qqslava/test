from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from tests.conftest import PASSWORD

EMAIL = "Jane@Example.com"


async def register(client, email=EMAIL, password=PASSWORD, **extra):
    return await client.post("/auth/register", json={"email": email, "password": password, **extra})


async def login(client, email=EMAIL, password=PASSWORD):
    return await client.post("/auth/login", data={"username": email, "password": password})


# --- Registration ---


async def test_register_creates_customer_with_normalized_email(client):
    resp = await register(client, full_name="Jane Doe")
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "jane@example.com"
    assert body["role"] == "customer"
    assert body["full_name"] == "Jane Doe"
    assert "password" not in body and "hashed_password" not in body


async def test_register_duplicate_email_is_conflict_case_insensitive(client):
    await register(client)
    resp = await register(client, email="JANE@example.COM")
    assert resp.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": EMAIL, "password": "short"},
        {"email": EMAIL},
        {"password": PASSWORD},
    ],
    ids=["bad-email", "short-password", "no-password", "no-email"],
)
async def test_register_validation(client, payload):
    resp = await client.post("/auth/register", json=payload)
    assert resp.status_code == 422


async def test_register_cannot_self_assign_admin(client):
    resp = await register(client, role="admin")
    assert resp.status_code == 201
    assert resp.json()["role"] == "customer"


# --- Login ---


async def test_login_returns_token_pair(client):
    await register(client)
    resp = await login(client, email="jane@EXAMPLE.com")
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"] and body["refresh_token"]


@pytest.mark.parametrize(
    ("email", "password"),
    [(EMAIL, "wrong-password"), ("nobody@example.com", PASSWORD)],
    ids=["wrong-password", "unknown-email"],
)
async def test_login_failures_look_identical(client, email, password):
    await register(client)
    resp = await login(client, email, password)
    assert resp.status_code == 401
    # Same message for both cases: no hint whether the email exists
    assert resp.json()["detail"] == "Incorrect email or password"


# --- /users/me & access tokens ---


async def test_me_with_valid_token(client):
    await register(client)
    tokens = (await login(client)).json()
    resp = await client.get(
        "/users/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert resp.status_code == 200
    assert resp.json()["email"] == "jane@example.com"


def _forge(**claims) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    base = {"sub": "1", "type": "access", "jti": "x", "iat": now, "exp": now + timedelta(minutes=5)}
    return jwt.encode(base | claims, s.jwt_secret, algorithm=s.jwt_algorithm)


@pytest.mark.parametrize(
    "header",
    [
        None,
        "Bearer garbage",
        "Bearer "
        + jwt.encode(
            {"sub": "1", "type": "access"},
            "wrong-secret-that-is-long-enough-for-hs256",
            algorithm="HS256",
        ),
    ],
    ids=["no-token", "garbage", "wrong-signature"],
)
async def test_me_rejects_bad_tokens(client, header):
    headers = {"Authorization": header} if header else {}
    resp = await client.get("/users/me", headers=headers)
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


async def test_me_rejects_expired_token(client):
    await register(client)
    token = _forge(exp=datetime.now(UTC) - timedelta(seconds=1))
    resp = await client.get("/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


async def test_refresh_token_cannot_be_used_as_access_token(client):
    await register(client)
    tokens = (await login(client)).json()
    resp = await client.get(
        "/users/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert resp.status_code == 401


# --- Refresh rotation & logout ---


async def test_refresh_rotates_tokens(client):
    await register(client)
    old = (await login(client)).json()

    resp = await client.post("/auth/refresh", json={"refresh_token": old["refresh_token"]})
    assert resp.status_code == 200
    new = resp.json()
    assert new["refresh_token"] != old["refresh_token"]

    me = await client.get("/users/me", headers={"Authorization": f"Bearer {new['access_token']}"})
    assert me.status_code == 200


async def test_refresh_token_is_single_use(client):
    await register(client)
    tokens = (await login(client)).json()
    first = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    replay = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert first.status_code == 200
    assert replay.status_code == 401


async def test_access_token_cannot_be_used_to_refresh(client):
    await register(client)
    tokens = (await login(client)).json()
    resp = await client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert resp.status_code == 401


async def test_logout_revokes_refresh_token(client):
    await register(client)
    tokens = (await login(client)).json()
    assert (
        await client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    ).status_code == 204
    resp = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert resp.status_code == 401


async def test_logout_is_idempotent(client):
    resp = await client.post("/auth/logout", json={"refresh_token": "not-even-a-jwt"})
    assert resp.status_code == 204

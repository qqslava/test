import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pwdlib import PasswordHash

from app.config import get_settings

TokenType = Literal["access", "refresh"]

# Argon2id with library-recommended parameters
_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _password_hash.verify(password, hashed)


class InvalidTokenError(Exception):
    pass


@dataclass(frozen=True)
class TokenPayload:
    sub: int
    type: TokenType
    jti: str
    role: str | None
    exp: datetime


def _encode(sub: int, token_type: TokenType, ttl: timedelta, role: str | None) -> tuple[str, str]:
    settings = get_settings()
    now = datetime.now(UTC)
    jti = uuid.uuid4().hex
    claims = {
        "sub": str(sub),
        "type": token_type,
        "jti": jti,
        "iat": now,
        "exp": now + ttl,
    }
    if role is not None:
        claims["role"] = role
    token = jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, jti


def create_access_token(user_id: int, role: str) -> str:
    ttl = timedelta(minutes=get_settings().access_token_ttl_minutes)
    token, _ = _encode(user_id, "access", ttl, role)
    return token


def create_refresh_token(user_id: int) -> tuple[str, str]:
    """Returns (token, jti). The jti is tracked in Redis so tokens can be rotated/revoked."""
    ttl = timedelta(days=get_settings().refresh_token_ttl_days)
    return _encode(user_id, "refresh", ttl, None)


def decode_token(token: str, expected_type: TokenType) -> TokenPayload:
    settings = get_settings()
    try:
        data = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "type", "jti", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc

    if data.get("type") != expected_type:
        raise InvalidTokenError(f"expected {expected_type} token")
    try:
        sub = int(data["sub"])
    except (TypeError, ValueError) as exc:
        raise InvalidTokenError("invalid subject") from exc

    return TokenPayload(
        sub=sub,
        type=data["type"],
        jti=data["jti"],
        role=data.get("role"),
        exp=datetime.fromtimestamp(data["exp"], UTC),
    )

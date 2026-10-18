from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, RedisDep, SessionDep
from app.config import get_settings
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import User
from app.schemas.user import RefreshRequest, TokenPair, UserOut, UserRegister

router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])

# Refresh tokens are JWTs, but each one is also "allow-listed" in Redis by its jti.
# That gives us rotation (a token works exactly once) and server-side logout.
REFRESH_KEY = "refresh:{jti}"

# Computed once so a login for a non-existent email costs the same as a wrong password
# (no user enumeration through response timing)
_DUMMY_HASH = hash_password("timing-attack-dummy-password")


async def _issue_tokens(redis: RedisDep, user: User) -> TokenPair:
    refresh_token, jti = create_refresh_token(user.id)
    ttl = timedelta(days=get_settings().refresh_token_ttl_days)
    await redis.set(REFRESH_KEY.format(jti=jti), user.id, ex=ttl)
    return TokenPair(
        access_token=create_access_token(user.id, user.role),
        refresh_token=refresh_token,
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: UserRegister, session: SessionDep) -> User:
    user = User(
        email=body.email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    await session.refresh(user)
    return user


@router.post("/login", response_model=TokenPair)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], session: SessionDep, redis: RedisDep
) -> TokenPair:
    """OAuth2 password flow: send `username` (= email) and `password` as form data."""
    user = await session.scalar(select(User).where(User.email == form.username.lower()))
    password_ok = verify_password(form.password, user.hashed_password if user else _DUMMY_HASH)

    if user is None or not password_ok:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "User is inactive")
    return await _issue_tokens(redis, user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, session: SessionDep, redis: RedisDep) -> TokenPair:
    invalid = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    try:
        payload = decode_token(body.refresh_token, expected_type="refresh")
    except InvalidTokenError:
        raise invalid from None

    # GETDEL is atomic: two parallel requests with the same token can't both succeed
    stored = await redis.getdel(REFRESH_KEY.format(jti=payload.jti))
    if stored is None or int(stored) != payload.sub:
        raise invalid

    user = await session.get(User, payload.sub)
    if user is None or not user.is_active:
        raise invalid
    return await _issue_tokens(redis, user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, redis: RedisDep) -> Response:
    """Revokes the refresh token. Always 204 — logout must be idempotent."""
    try:
        payload = decode_token(body.refresh_token, expected_type="refresh")
    except InvalidTokenError:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    await redis.delete(REFRESH_KEY.format(jti=payload.jti))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@users_router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user

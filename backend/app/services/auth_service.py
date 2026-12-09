"""Authentication service for user registration, login, and JWT verification."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    revoke_token,
    verify_password,
)
from app.models.user import User


async def register_user(
    session: AsyncSession,
    *,
    email: str,
    username: str,
    password: str,
    full_name: str | None = None,
) -> User:
    """Create a new user with Argon2id password hashing."""
    existing = await session.execute(
        select(User).where((User.email == email.lower()) | (User.username == username))
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("A user with this email or username already exists.")

    user = User(
        email=email.lower(),
        username=username,
        full_name=full_name,
        hashed_password=hash_password(password),
        role="member",
        is_active=True,
        is_verified=False,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def authenticate_user(session: AsyncSession, *, email: str, password: str) -> tuple[User, str, str]:
    """Authenticate user credentials and issue access + refresh JWTs."""
    result = await session.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.hashed_password):
        raise AuthenticationError("Invalid email or password.")
    if not user.is_active:
        raise AuthenticationError("User account is disabled.")

    user.last_login_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(user)

    access_token = create_access_token(str(user.id), role=user.role)
    refresh_token = create_refresh_token(str(user.id))
    return user, access_token, refresh_token


async def get_user_from_token(session: AsyncSession, token: str) -> User:
    """Decode an access token and fetch the corresponding active user."""
    payload = decode_token(token, expected_type="access")
    user_id = UUID(str(payload["sub"]))
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthenticationError("User not found or inactive.")
    return user


async def refresh_user_tokens(session: AsyncSession, refresh_token: str) -> tuple[User, str, str]:
    """Validate a refresh token, rotate it (revoke old jti), and issue new tokens."""
    payload = decode_token(refresh_token, expected_type="refresh")
    user_id = UUID(str(payload["sub"]))
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthenticationError("User not found or inactive.")

    revoke_token(refresh_token)
    new_access = create_access_token(str(user.id), role=user.role)
    new_refresh = create_refresh_token(str(user.id))
    return user, new_access, new_refresh


def logout_tokens(access_token: str | None, refresh_token: str | None = None) -> int:
    """Revoke provided access and refresh tokens in the active session."""
    revoked = 0
    if access_token and revoke_token(access_token):
        revoked += 1
    if refresh_token and revoke_token(refresh_token):
        revoked += 1
    return revoked

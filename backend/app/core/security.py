"""Password hashing and JWT authentication utilities."""

from datetime import datetime, timedelta, timezone
from threading import Lock
from time import time
from typing import Any
from uuid import uuid4

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError

password_hasher = PasswordHash.recommended()
_revocation_lock = Lock()
_revoked_jtis: dict[str, float] = {}


def _prune_revoked_jtis(now_ts: float) -> None:
    """Remove expired entries from the in-memory token revocation store."""
    expired = [jti for jti, exp in _revoked_jtis.items() if exp <= now_ts]
    for jti in expired:
        _revoked_jtis.pop(jti, None)


def revoke_jti(jti: str, exp: int | float | None = None) -> None:
    """Mark a JWT ID as revoked until its expiration time."""
    if not jti:
        return
    now_ts = time()
    expires_at = float(exp) if exp is not None else now_ts + 86400.0
    with _revocation_lock:
        _prune_revoked_jtis(now_ts)
        _revoked_jtis[jti] = expires_at


def is_jti_revoked(jti: str | None) -> bool:
    """Return True if a JWT ID has been explicitly revoked."""
    if not jti:
        return False
    now_ts = time()
    with _revocation_lock:
        _prune_revoked_jtis(now_ts)
        exp = _revoked_jtis.get(jti)
        return exp is not None and exp > now_ts


def revoke_token(token: str) -> str | None:
    """Decode a JWT (even if expired) and revoke its jti claim."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.APP_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"verify_exp": False},
        )
    except jwt.PyJWTError:
        return None
    jti = payload.get("jti")
    if isinstance(jti, str) and jti:
        revoke_jti(jti, payload.get("exp"))
        return jti
    return None


def clear_revoked_tokens() -> None:
    """Reset in-memory revoked JTIs (intended for isolated test cleanup)."""
    with _revocation_lock:
        _revoked_jtis.clear()


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against its stored Argon2id hash."""
    return password_hasher.verify(plain_password, hashed_password)


def create_access_token(
    subject: str,
    *,
    role: str = "member",
    extra_claims: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.APP_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(subject: str) -> str:
    """Create a signed JWT refresh token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": "refresh",
        "jti": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.APP_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, *, expected_type: str = "access") -> dict[str, Any]:
    """Validate and decode a JWT token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.APP_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid authentication token.") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError(f"Expected {expected_type} token.")
    if not payload.get("sub"):
        raise AuthenticationError("Token missing subject claim.")
    if is_jti_revoked(payload.get("jti")):
        raise AuthenticationError("Token has been revoked.")
    return payload

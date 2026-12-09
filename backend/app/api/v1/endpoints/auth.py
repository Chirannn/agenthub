"""Authentication foundation endpoints and authorization dependencies."""

from fastapi import APIRouter, Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AgentHubError, AuthenticationError, AuthorizationError
from app.database.session import get_db_session, is_db_recently_unavailable, mark_db_unavailable
from app.intelligence.security_monitor import autonomous_security_monitor
from app.platform.rbac import is_admin_role, normalize_role
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UserPublic,
)
from app.services.audit_service import record_audit_event
from app.services.auth_service import (
    authenticate_user,
    get_user_from_token,
    logout_tokens,
    refresh_user_tokens,
    register_user,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
):
    """Validate Bearer JWT and return the active authenticated user."""
    if credentials is None:
        raise AuthenticationError("Authorization header missing.")
    return await get_user_from_token(session, credentials.credentials)


async def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
):
    """Require JWT in production; allow anonymous local evaluation in non-production."""
    settings = get_settings()
    if credentials is None:
        if settings.is_production:
            raise AuthenticationError("Authentication required in production.")
        return None
    return await get_user_from_token(session, credentials.credentials)


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing user role authorization (supports enterprise role aliases)."""
    normalized_allowed = {normalize_role(r) for r in allowed_roles}

    async def _check_role(current_user=Depends(get_current_user)):
        raw_role = getattr(current_user, "role", None)
        norm_role = normalize_role(raw_role)
        if raw_role not in allowed_roles and norm_role not in normalized_allowed:
            if not ("admin" in allowed_roles and is_admin_role(raw_role)):
                raise AuthorizationError("You do not have permission to perform this action.")
        return current_user

    return _check_role


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> UserPublic:
    """Register a new user account."""
    if isinstance(session, AsyncSession) and is_db_recently_unavailable():
        raise AgentHubError(
            "SQLite database is unavailable. Verify DATA_DIR permissions to register user accounts.",
            code="DATABASE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    try:
        user = await register_user(
            session,
            email=payload.email,
            username=payload.username,
            password=payload.password,
            full_name=payload.full_name,
        )
    except OperationalError as exc:
        mark_db_unavailable()
        raise AgentHubError(
            "SQLite database is unavailable. Verify DATA_DIR permissions to register user accounts.",
            code="DATABASE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    await record_audit_event(
        session,
        action="user.register",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    return UserPublic.model_validate(user)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Authenticate credentials and issue access/refresh JWT tokens."""
    if isinstance(session, AsyncSession) and is_db_recently_unavailable():
        raise AgentHubError(
            "SQLite database is unavailable. Verify DATA_DIR permissions to sign in.",
            code="DATABASE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    try:
        user, access_token, refresh_token = await authenticate_user(
            session,
            email=payload.email,
            password=payload.password,
        )
    except OperationalError as exc:
        mark_db_unavailable()
        raise AgentHubError(
            "SQLite database is unavailable. Verify DATA_DIR permissions to sign in.",
            code="DATABASE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc
    except AuthenticationError:
        await autonomous_security_monitor.record_auth_failure(
            identifier=payload.email,
            source_ip=request.client.host if request.client else None,
            session=session,
        )
        raise
    await record_audit_event(
        session,
        action="user.login",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserPublic.model_validate(user),
    )


@router.get("/me", response_model=UserPublic)
async def me(current_user=Depends(get_current_user)) -> UserPublic:
    """Return the authenticated user's profile."""
    return UserPublic.model_validate(current_user)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshTokenRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Rotate refresh token and issue a new access/refresh JWT pair."""
    user, access_token, refresh_token = await refresh_user_tokens(session, payload.refresh_token)
    await record_audit_event(
        session,
        action="user.token_refresh",
        resource_type="user",
        resource_id=str(user.id),
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserPublic.model_validate(user),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    payload: LogoutRequest | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> LogoutResponse:
    """Revoke the caller's access token and optional refresh token."""
    access_token = credentials.credentials if credentials else None
    refresh_token = payload.refresh_token if payload else None
    revoked_count = logout_tokens(access_token, refresh_token)
    await record_audit_event(
        session,
        action="user.logout",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        details={"revoked_tokens": revoked_count},
    )
    return LogoutResponse(status="logged_out", revoked_tokens=revoked_count)

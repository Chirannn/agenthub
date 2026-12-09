"""External Integration Connection management REST API endpoints."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user, get_optional_current_user
from app.database.session import get_db_session
from app.services.audit_service import record_audit_event
from app.tools.manager import tool_manager
from app.tools.schemas import ConnectIntegrationRequest, IntegrationConnectionInfo

router = APIRouter(prefix="/integrations", tags=["Integrations"])


@router.get("", response_model=list[IntegrationConnectionInfo], summary="List integration connections")
async def list_integrations(
    current_user=Depends(get_optional_current_user),
) -> list[IntegrationConnectionInfo]:
    """Return secret-redacted connection status for all supported tool integrations."""
    user_id = str(current_user.id) if current_user else None
    return tool_manager.connections.list_statuses(user_id=user_id)


@router.get(
    "/{integration_name}/status",
    response_model=IntegrationConnectionInfo,
    summary="Get integration status",
)
async def get_integration_status(
    integration_name: str,
    current_user=Depends(get_current_user),
) -> IntegrationConnectionInfo:
    """Return connection status for a specific integration scoped to the user."""
    return tool_manager.connections.get_status(integration_name, user_id=str(current_user.id))


@router.post(
    "/{integration_name}/connect",
    response_model=IntegrationConnectionInfo,
    summary="Connect integration via OAuth2 or API key",
)
async def connect_integration(
    integration_name: str,
    payload: ConnectIntegrationRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> IntegrationConnectionInfo:
    """Store user-authorized integration token without exposing raw secrets in responses/logs."""
    info = tool_manager.connections.connect(
        integration_name,
        user_id=str(current_user.id),
        request=payload,
    )
    await record_audit_event(
        session,
        action="integration.connected",
        resource_type="integration",
        resource_id=integration_name,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        details={"auth_type": payload.auth_type, "scopes": payload.scopes},
    )
    return info


@router.post(
    "/{integration_name}/disconnect",
    response_model=IntegrationConnectionInfo,
    summary="Disconnect integration and revoke token",
)
async def disconnect_integration(
    integration_name: str,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> IntegrationConnectionInfo:
    """Revoke user-supplied credentials for an integration."""
    info = tool_manager.connections.disconnect(integration_name, user_id=str(current_user.id))
    await record_audit_event(
        session,
        action="integration.disconnected",
        resource_type="integration",
        resource_id=integration_name,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
    )
    return info

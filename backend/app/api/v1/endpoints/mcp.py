"""MCP (Model Context Protocol) server management REST API endpoints."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.services.audit_service import record_audit_event
from app.tools.manager import tool_manager
from app.tools.schemas import MCPServerDescriptor, MCPServerRegistrationRequest

router = APIRouter(prefix="/mcp/servers", tags=["MCP Servers"])


@router.get("", response_model=list[MCPServerDescriptor], summary="List configured MCP servers")
async def list_mcp_servers() -> list[MCPServerDescriptor]:
    """List trusted registered MCP servers and discovered tools."""
    return tool_manager.mcp.list_servers()


@router.post(
    "",
    response_model=MCPServerDescriptor,
    status_code=status.HTTP_201_CREATED,
    summary="Register a trusted MCP server",
)
async def register_mcp_server(
    payload: MCPServerRegistrationRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MCPServerDescriptor:
    """Register a trusted HTTP/SSE MCP server after URL validation."""
    desc = tool_manager.mcp.register_server(payload)
    await record_audit_event(
        session,
        action="mcp.server.registered",
        resource_type="mcp_server",
        resource_id=desc.server_name,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        details={"transport": desc.transport, "endpoint_url": desc.endpoint_url},
    )
    return desc


@router.post(
    "/{server_name}/discover",
    response_model=MCPServerDescriptor,
    summary="Discover tools exposed by an MCP server",
)
async def discover_mcp_tools(
    server_name: str,
    current_user=Depends(get_current_user),
) -> MCPServerDescriptor:
    """Query `tools/list` on a registered MCP server and register validated tool adapters."""
    return await tool_manager.mcp.discover_tools(server_name)


@router.post(
    "/{server_name}/health",
    response_model=MCPServerDescriptor,
    summary="Check MCP server health",
)
async def check_mcp_server_health(
    server_name: str,
    current_user=Depends(get_current_user),
) -> MCPServerDescriptor:
    """Ping a registered MCP server and refresh its health state."""
    return await tool_manager.mcp.check_health(server_name)


@router.delete(
    "/{server_name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unregister an MCP server",
)
async def delete_mcp_server(
    server_name: str,
    current_user=Depends(get_current_user),
) -> None:
    """Remove a registered MCP server and its dynamically registered tools."""
    tool_manager.mcp.remove_server(server_name)

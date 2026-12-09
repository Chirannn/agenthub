"""Authenticated Tool Ecosystem, Execution, and Approval REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.api.v1.endpoints.auth import get_current_user, get_optional_current_user
from app.database.session import get_db_session
from app.platform.rbac import is_admin_role
from app.services.audit_service import record_audit_event
from app.tools.exceptions import ToolNotFoundError
from app.tools.manager import tool_manager
from app.tools.schemas import (
    ApprovalDecisionRequest,
    ToolApprovalItem,
    ToolCapabilityMatch,
    ToolDescriptor,
    ToolExecutionRequest,
    ToolExecutionResult,
    ToolToggleRequest,
)

router = APIRouter(prefix="/tools", tags=["Tools"])


@router.get("", response_model=list[ToolDescriptor], summary="List registered tools")
async def list_tools(
    category: str | None = Query(default=None),
    include_disabled: bool = Query(default=True),
) -> list[ToolDescriptor]:
    """Return descriptors and JSON schemas for all registered AgentHub & MCP tools."""
    return tool_manager.list_tools(category=category, include_disabled=include_disabled)


@router.get("/categories", summary="List tool categories summary")
async def list_tool_categories() -> list[dict[str, Any]]:
    """Return per-category counts for registered and enabled tools."""
    return tool_manager.registry.categories_summary()


@router.get("/match", response_model=list[ToolCapabilityMatch], summary="Match tools by capability")
async def match_tools_for_query(
    q: str = Query(min_length=1, max_length=400),
    category: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
    current_user=Depends(get_optional_current_user),
) -> list[ToolCapabilityMatch]:
    """Rank registered tools for a natural-language task description."""
    ctx = AgentExecutionContext(
        user_id=str(current_user.id) if current_user else None,
        permissions=AgentPermissions(
            allow_web_search=True,
            allow_sandbox_exec=False,
            allow_external_tools=False,
        ),
    )
    return tool_manager.match_tools_for_request(q, context=ctx, category=category, limit=limit)


@router.get("/executions", summary="List tool execution history")
async def list_tool_executions(
    tool_name: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return recent secret-redacted tool execution records for the authenticated user."""
    is_admin = is_admin_role(getattr(current_user, "role", None))
    user_filter = None if is_admin else str(current_user.id)
    return tool_manager.audit.get_history(user_id=user_filter, tool_name=tool_name, limit=limit)


@router.get("/approvals", response_model=list[ToolApprovalItem], summary="List tool approval requests")
async def list_tool_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[ToolApprovalItem]:
    """Return pending or resolved tool approval requests for the authenticated user."""
    is_admin = is_admin_role(getattr(current_user, "role", None))
    user_filter = None if is_admin else str(current_user.id)
    return tool_manager.permissions.list_approvals(user_id=user_filter, status=status_filter, limit=limit)


@router.post(
    "/approvals/{approval_id}/decision",
    response_model=ToolApprovalItem,
    summary="Approve or reject a pending tool action",
)
async def decide_tool_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ToolApprovalItem:
    """Resolve an explicit approval request for a consequential tool invocation."""
    is_admin = is_admin_role(getattr(current_user, "role", None))
    updated = tool_manager.permissions.decide_approval(
        approval_id,
        decision=payload.decision,
        decided_by=str(current_user.id),
        comment=payload.comment,
        is_admin=is_admin,
    )
    if updated is None:
        raise ToolNotFoundError(approval_id, f"Approval request '{approval_id}' not found.")

    await record_audit_event(
        session,
        action=f"tool.approval.{payload.decision}",
        resource_type="tool_approval",
        resource_id=approval_id,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        details={"tool_name": updated.tool_name, "comment": payload.comment},
    )
    return updated


@router.post("/execute", response_model=ToolExecutionResult, summary="Execute a registered tool")
async def execute_tool_endpoint(
    payload: ToolExecutionRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ToolExecutionResult:
    """Execute a registered tool with permission, approval, rate-limit, and audit enforcement."""
    ctx = AgentExecutionContext(
        task_id=payload.task_id,
        user_id=str(current_user.id),
        permissions=AgentPermissions(
            allow_web_search=True,
            allow_sandbox_exec=payload.approved,
            allow_external_tools=payload.approved,
            approved_tools=[payload.tool_name] if payload.approved else [],
        ),
    )
    return await tool_manager.execute_tool(
        payload.tool_name,
        payload.arguments,
        context=ctx,
        idempotency_key=payload.idempotency_key,
        explicitly_approved=payload.approved,
        approval_id=payload.approval_id,
        timeout_seconds=payload.timeout_seconds,
        session=session,
    )


@router.get("/{tool_name}", response_model=ToolDescriptor, summary="Get tool descriptor and schema")
async def get_tool_details(tool_name: str) -> ToolDescriptor:
    """Return full schema, capability tags, and safety metadata for a tool."""
    return tool_manager.registry.require(tool_name).descriptor


@router.post("/{tool_name}/toggle", response_model=ToolDescriptor, summary="Enable or disable a tool")
async def toggle_tool_endpoint(
    tool_name: str,
    payload: ToolToggleRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ToolDescriptor:
    """Toggle availability of a registered tool."""
    updated = tool_manager.registry.set_enabled(tool_name, payload.is_enabled)
    await record_audit_event(
        session,
        action="tool.toggled",
        resource_type="tool",
        resource_id=tool_name,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        details={"is_enabled": payload.is_enabled},
    )
    return updated

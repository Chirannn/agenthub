"""Agent Registry, configuration, execution, and log endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_registry import get_agent_registry
from app.agents.communication import agent_message_bus
from app.api.v1.endpoints.auth import get_optional_current_user, require_roles
from app.database.session import get_db_session
from app.schemas.agents import (
    AgentCapabilitiesSchema,
    AgentConfigUpdateRequest,
    AgentExecuteRequest,
    AgentExecutionResponse,
    AgentStatusSchema,
    AgentSummarySchema,
)
from app.services.ai_config_service import ai_config_service
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/agents", tags=["Agents"])


def _get_agent_or_404(agent_id: str):
    registry = get_agent_registry()
    agent = registry.get(agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found.",
        )
    return registry, agent


@router.get("", response_model=list[AgentSummarySchema], summary="List all registered agents")
async def list_agents() -> list[AgentSummarySchema]:
    """Return metadata, capabilities, model assignments, and status for all 9 agents."""
    registry = get_agent_registry()
    return [AgentSummarySchema(**item) for item in registry.list_summaries()]


@router.get("/logs/executions", summary="Recent agent execution history")
async def list_execution_logs(
    agent_slug: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_optional_current_user),
) -> list[dict[str, Any]]:
    """Return recorded agent execution history scoped to the caller."""
    registry = get_agent_registry()
    user_id = str(getattr(current_user, "id", "")) or None
    return registry.get_execution_history(agent_slug=agent_slug, user_id=user_id, limit=limit)


@router.get("/logs/communications", summary="Recent inter-agent communication logs")
async def list_communication_logs(
    agent_slug: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_optional_current_user),
) -> list[dict[str, Any]]:
    """Return structured agent-to-agent messages scoped to the caller."""
    user_id = str(getattr(current_user, "id", "")) or None
    return agent_message_bus.list_messages(user_id=user_id, agent_slug=agent_slug, limit=limit)


@router.get("/quality", summary="Real per-agent quality metrics and underperformance diagnostics")
async def get_agent_quality_report() -> dict[str, Any]:
    """Return real execution success rates, token usage, latency, and recommendations for all 9 agents."""
    from app.agents.quality_controller import agent_quality_controller

    return agent_quality_controller.evaluate_all(registry=get_agent_registry())


@router.get("/capabilities/registry", summary="Centralized Agent Capability Registry")
async def get_agent_capability_registry() -> list[dict[str, Any]]:
    """Return verified capabilities, permission boundaries, and active model bindings for all 9 agents."""
    registry = get_agent_registry()
    return [
        {
            "slug": s["slug"],
            "name": s["name"],
            "role": s["role"],
            "capabilities": s["capabilities"],
            "permission_boundaries": s["permission_boundaries"],
            "assigned_provider": s["assigned_provider"],
            "assigned_model": s["assigned_model"],
            "enabled": s["enabled"],
        }
        for s in registry.list_summaries()
    ]


@router.get("/{agent_id}", response_model=AgentSummarySchema, summary="Get agent details")
async def get_agent_detail(agent_id: str) -> AgentSummarySchema:
    """Return detailed metadata and configuration for a single agent."""
    registry, agent = _get_agent_or_404(agent_id)
    return AgentSummarySchema(**registry.describe_agent(agent))


@router.get("/{agent_id}/status", response_model=AgentStatusSchema, summary="Get agent execution status")
async def get_agent_status(agent_id: str) -> AgentStatusSchema:
    """Return live lifecycle state and last execution metadata for an agent."""
    registry, agent = _get_agent_or_404(agent_id)
    summary = registry.describe_agent(agent)
    return AgentStatusSchema(
        slug=summary["slug"],
        enabled=summary["enabled"],
        status=summary["status"],
        assigned_provider=summary["assigned_provider"],
        assigned_model=summary["assigned_model"],
        last_execution_at=summary["last_execution_at"],
        last_error=summary["last_error"],
    )


@router.get("/{agent_id}/capabilities", response_model=AgentCapabilitiesSchema, summary="Get agent capabilities")
async def get_agent_capabilities(agent_id: str) -> AgentCapabilitiesSchema:
    """Return capabilities, permission boundaries, and input/output JSON schemas."""
    _, agent = _get_agent_or_404(agent_id)
    return AgentCapabilitiesSchema(
        slug=agent.descriptor.slug,
        name=agent.descriptor.name,
        role=agent.descriptor.role,
        capabilities=agent.descriptor.capabilities,
        permission_boundaries=agent.descriptor.permission_boundaries,
        input_schema=agent.input_schema.model_json_schema(),
        output_schema=agent.output_schema.model_json_schema() if agent.output_schema else None,
    )


@router.put("/{agent_id}/config", response_model=AgentSummarySchema, summary="Update agent configuration")
async def update_agent_config(
    agent_id: str,
    payload: AgentConfigUpdateRequest,
    request: Request,
    current_user=Depends(require_roles("admin", "member", "developer", "project_manager")),
    session: AsyncSession = Depends(get_db_session),
) -> AgentSummarySchema:
    """Authorized configuration update for enablement, model assignment, and generation params."""
    registry, agent = _get_agent_or_404(agent_id)

    if payload.enabled is not None:
        registry.set_enabled(agent.descriptor.slug, payload.enabled)
    if payload.temperature is not None:
        agent.temperature_override = payload.temperature
    if payload.max_tokens is not None:
        agent.max_tokens_override = payload.max_tokens

    if payload.provider is not None or payload.model is not None:
        cfg = ai_config_service.get_runtime_config()
        existing = dict(cfg.agent_assignments.get(agent.descriptor.slug, {}))
        provider_slug = (payload.provider or existing.get("provider") or cfg.default_provider).lower()
        updated_assignments = dict(cfg.agent_assignments)
        updated_assignments[agent.descriptor.slug] = {
            "provider": provider_slug,
            "model": payload.model if payload.model is not None else existing.get("model"),
            "temperature": payload.temperature if payload.temperature is not None else existing.get("temperature"),
            "max_tokens": payload.max_tokens if payload.max_tokens is not None else existing.get("max_tokens"),
        }
        try:
            await ai_config_service.update_config(agent_assignments=updated_assignments, session=session)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await record_audit_event(
        session,
        action="agent.config.updated",
        resource_type="agent",
        resource_id=agent.descriptor.slug,
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
        details=payload.model_dump(exclude_none=True),
    )
    return AgentSummarySchema(**registry.describe_agent(agent))


@router.post("/{agent_id}/execute", response_model=AgentExecutionResponse, summary="Execute an agent")
async def execute_agent(
    agent_id: str,
    body: AgentExecuteRequest,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AgentExecutionResponse:
    """Run an individual specialized agent through its controlled execution lifecycle."""
    registry, agent = _get_agent_or_404(agent_id)
    perms = AgentPermissions(
        allow_web_search=body.permissions.allow_web_search,
        allow_sandbox_exec=body.permissions.allow_sandbox_exec,
        allow_memory_read=body.permissions.allow_memory_read,
        allow_memory_write=body.permissions.allow_memory_write,
        allow_external_tools=body.permissions.allow_external_tools,
        approved_tools=body.permissions.approved_tools,
    )
    context = AgentExecutionContext(
        task_id=body.task_id,
        conversation_id=body.conversation_id,
        user_id=getattr(current_user, "id", None),
        permissions=perms,
        delegation_chain=[agent.descriptor.slug],
        timeout_seconds=body.timeout_seconds,
    )
    result = await registry.execute_agent(
        agent.descriptor.slug,
        body.payload,
        context=context,
        session=session,
    )
    data = result.to_dict()
    return AgentExecutionResponse(**data)

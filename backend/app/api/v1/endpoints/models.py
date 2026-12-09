"""Cloud AI Model Center endpoints: providers, selection, streaming, usage, health."""

import asyncio
from dataclasses import asdict
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_optional_current_user, require_roles
from app.database.session import get_db_session
from app.integrations.ai.base import AIMessage, AIRequest
from app.integrations.ai.manager import get_model_manager
from app.schemas.models import (
    AIGenerateRequestSchema,
    AIGenerateResponseSchema,
    AvailableModelSchema,
    ModelProviderHealthSchema,
    ModelRoutingConfigSchema,
    TokenUsageSchema,
    UpdateModelConfigRequest,
    UpdateModelConfigResponse,
    UsageSummaryResponseSchema,
)
from app.services.ai_config_service import ai_config_service
from app.services.ai_health_service import ai_health_service
from app.services.ai_usage_service import ai_usage_service
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/models", tags=["AI Models"])


@router.get(
    "/providers",
    response_model=list[ModelProviderHealthSchema],
    summary="List registered Cloud AI providers and their statuses",
)
async def list_model_providers() -> list[ModelProviderHealthSchema]:
    """Return provider configuration and last verified health states (never API keys)."""
    return [ModelProviderHealthSchema(**item) for item in ai_health_service.get_snapshot()]


@router.get(
    "/available",
    response_model=list[AvailableModelSchema],
    summary="List available models across approved providers",
)
async def list_available_models(
    probe: bool = Query(
        default=False,
        description="Query configured provider APIs for live model catalogs.",
    ),
) -> list[AvailableModelSchema]:
    """Discover or list configured models across approved Cloud AI providers."""
    manager = get_model_manager()
    models = await manager.list_available_models(probe=probe)
    return [AvailableModelSchema(**asdict(m)) for m in models]


@router.get(
    "/capabilities",
    summary="List verified model capability profiles by provider and capability",
)
async def list_model_capabilities(
    provider: str | None = Query(default=None),
    capability: str | None = Query(default=None),
) -> list[dict]:
    """Return verified capability profiles from the ModelCapabilityRegistry."""
    from app.integrations.ai.model_registry import model_capability_registry

    profiles = model_capability_registry.list_profiles(provider=provider, capability=capability)
    return [p.to_dict() for p in profiles]


@router.get(
    "/health",
    response_model=list[ModelProviderHealthSchema],
    summary="Provider health snapshot",
)
async def get_providers_health() -> list[ModelProviderHealthSchema]:
    """Return connectivity, latency, auth failures, rate limits, and availability."""
    return [ModelProviderHealthSchema(**item) for item in ai_health_service.get_snapshot()]


@router.post(
    "/health/check",
    response_model=list[ModelProviderHealthSchema],
    summary="Actively probe Cloud AI provider connectivity",
)
async def check_providers_health(
    provider: str | None = Query(default=None, description="Optional provider slug to probe."),
) -> list[ModelProviderHealthSchema]:
    """Actively test connectivity against one or all registered providers."""
    if provider:
        result = await ai_health_service.check_provider(provider.lower().strip())
        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown AI provider '{provider}'.",
            )
    else:
        await ai_health_service.check_all()
    return [ModelProviderHealthSchema(**item) for item in ai_health_service.get_snapshot()]


@router.get(
    "/usage",
    response_model=UsageSummaryResponseSchema,
    summary="Token usage, request history, and fallback telemetry",
)
async def get_model_usage(
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_db_session),
) -> UsageSummaryResponseSchema:
    """Return real usage totals, per-provider breakdown, and fallback events."""
    summary = await ai_usage_service.get_summary(session=session, limit=limit)
    return UsageSummaryResponseSchema(**summary)


@router.get(
    "/config",
    response_model=ModelRoutingConfigSchema,
    summary="Get active AI model routing and generation configuration",
)
async def get_model_config(
    session: AsyncSession = Depends(get_db_session),
) -> ModelRoutingConfigSchema:
    """Return active default provider, fallback policy, parameters, and agent bindings."""
    cfg = await ai_config_service.load_from_db(session)
    return ModelRoutingConfigSchema(**cfg.to_dict())


@router.put(
    "/config",
    response_model=UpdateModelConfigResponse,
    summary="Update AI routing, default model, and agent model assignments",
)
async def update_model_config(
    payload: UpdateModelConfigRequest,
    request: Request,
    current_user=Depends(require_roles("admin", "member", "developer", "project_manager")),
    session: AsyncSession = Depends(get_db_session),
) -> UpdateModelConfigResponse:
    """Authorized configuration update persisted to PostgreSQL with audit logging."""
    try:
        assignments = (
            {k: v.model_dump() for k, v in payload.agent_assignments.items()}
            if payload.agent_assignments is not None
            else None
        )
        pricing = (
            {k: v.model_dump() for k, v in payload.pricing.items()}
            if payload.pricing is not None
            else None
        )
        cfg, persisted = await ai_config_service.update_config(
            default_provider=payload.default_provider,
            default_models=payload.default_models,
            fallback_enabled=payload.fallback_enabled,
            fallback_provider=payload.fallback_provider,
            approved_providers=payload.approved_providers,
            default_temperature=payload.default_temperature,
            default_max_tokens=payload.default_max_tokens,
            agent_assignments=assignments,
            pricing=pricing,
            session=session,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await record_audit_event(
        session,
        action="ai.config.updated",
        resource_type="model_config",
        resource_id=cfg.default_provider,
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
        details={
            "default_provider": cfg.default_provider,
            "fallback_enabled": cfg.fallback_enabled,
            "fallback_provider": cfg.fallback_provider,
            "persisted": persisted,
        },
    )
    return UpdateModelConfigResponse(
        persisted=persisted,
        config=ModelRoutingConfigSchema(**cfg.to_dict()),
    )


def _to_ai_request(payload: AIGenerateRequestSchema) -> AIRequest:
    return AIRequest(
        messages=[AIMessage(role=m.role, content=m.content) for m in payload.messages],
        provider=payload.provider,
        model=payload.model,
        system_instruction=payload.system_instruction,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
        agent_slug=payload.agent_slug,
        allow_fallback=payload.allow_fallback,
        has_side_effects=payload.has_side_effects,
    )


@router.post(
    "/generate",
    response_model=AIGenerateResponseSchema,
    summary="Generate a response via the unified AI Model Manager",
)
async def generate_completion(
    payload: AIGenerateRequestSchema,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AIGenerateResponseSchema:
    """Execute a standardized non-streaming Cloud AI request with controlled fallback."""
    manager = get_model_manager()
    result = await manager.generate(
        _to_ai_request(payload),
        session=session,
        user_id=getattr(current_user, "id", None),
    )
    return AIGenerateResponseSchema(
        provider=result.provider,
        model=result.model,
        content=result.content,
        usage=TokenUsageSchema(
            prompt_tokens=result.usage.prompt_tokens,
            completion_tokens=result.usage.completion_tokens,
            total_tokens=result.usage.total_tokens,
        ),
        latency_ms=result.latency_ms,
        fallback_used=result.fallback_used,
        original_provider=result.original_provider,
        fallback_reason=result.fallback_reason,
        estimated_cost_usd=result.estimated_cost_usd,
    )


@router.post(
    "/stream",
    summary="Stream progressive Cloud AI responses via Server-Sent Events (SSE)",
)
async def stream_completion(
    payload: AIGenerateRequestSchema,
    request: Request,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    """Stream incremental AI chunks over SSE with cancellation and fallback reporting."""
    manager = get_model_manager()
    ai_request = _to_ai_request(payload)
    user_id = getattr(current_user, "id", None)

    async def event_generator():
        try:
            async for evt in manager.stream(ai_request, session=session, user_id=user_id):
                if await request.is_disconnected():
                    break
                frame: dict = {
                    "event": evt.event,
                    "provider": evt.provider,
                    "model": evt.model,
                }
                if evt.delta:
                    frame["delta"] = evt.delta
                if evt.content:
                    frame["content"] = evt.content
                if evt.usage is not None:
                    frame["usage"] = {
                        "prompt_tokens": evt.usage.prompt_tokens,
                        "completion_tokens": evt.usage.completion_tokens,
                        "total_tokens": evt.usage.total_tokens,
                    }
                if evt.latency_ms is not None:
                    frame["latency_ms"] = evt.latency_ms
                if evt.fallback_used:
                    frame["fallback_used"] = True
                    frame["original_provider"] = evt.original_provider
                    frame["fallback_reason"] = evt.fallback_reason
                if evt.error:
                    frame["error"] = evt.error
                if evt.metadata:
                    frame["metadata"] = evt.metadata

                yield f"event: {evt.event}\ndata: {json.dumps(frame)}\n\n"
        except asyncio.CancelledError:
            return
        except Exception as exc:
            err_frame = {
                "event": "error",
                "provider": ai_request.provider or "unknown",
                "model": ai_request.model or "",
                "error": str(exc),
            }
            yield f"event: error\ndata: {json.dumps(err_frame)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

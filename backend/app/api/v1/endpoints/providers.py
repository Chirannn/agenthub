"""Cloud AI provider configuration and verification endpoints."""

from fastapi import APIRouter, HTTPException, status

from app.integrations.ai.registry import get_provider_registry
from app.schemas.system import AIProviderStatusSchema
from app.services.ai_health_service import ai_health_service

router = APIRouter(prefix="/providers", tags=["AI Providers"])


@router.get("/status", response_model=list[AIProviderStatusSchema], summary="List Cloud AI provider statuses")
async def list_provider_statuses() -> list[AIProviderStatusSchema]:
    """Return sanitized configuration status for all registered Cloud AI providers."""
    registry = get_provider_registry()
    return [
        AIProviderStatusSchema(
            slug=p.slug,
            name=p.name,
            configured=p.configured,
            model_configured=p.model_configured,
            active_model=p.active_model,
            health=p.health.value,
            detail=p.detail,
            checked_at=p.checked_at,
        )
        for p in registry.list_configuration_statuses()
    ]


@router.post(
    "/{provider_slug}/verify",
    response_model=AIProviderStatusSchema,
    summary="Actively verify a Cloud AI provider connection",
)
async def verify_provider(provider_slug: str) -> AIProviderStatusSchema:
    """Test connectivity and authentication for a specific Cloud AI provider."""
    result = await ai_health_service.check_provider(provider_slug.lower().strip())
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown AI provider '{provider_slug}'.",
        )
    return AIProviderStatusSchema(
        slug=result.slug,
        name=result.name,
        configured=result.configured,
        model_configured=result.model_configured,
        active_model=result.active_model,
        health=result.health.value,
        detail=result.detail,
        checked_at=result.checked_at,
    )

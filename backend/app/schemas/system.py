"""Health and system status API response schemas."""

from typing import Any

from pydantic import BaseModel

from app.schemas.common import CacheStatus, DatabaseStatus, EventBusStatus, QueueStatus


class HealthDependencies(BaseModel):
    """Dependency map returned by /api/v1/health."""

    database: DatabaseStatus
    cache: CacheStatus
    queue: QueueStatus
    event_bus: EventBusStatus


class HealthResponse(BaseModel):
    """Response schema for GET /api/v1/health."""

    status: str
    service: str
    version: str
    environment: str
    uptime_seconds: float
    timestamp: str
    dependencies: HealthDependencies


class AIProviderStatusSchema(BaseModel):
    """Sanitized Cloud AI provider status schema."""

    slug: str
    name: str
    configured: bool
    model_configured: bool
    active_model: str | None
    health: str
    latency_ms: float | None = None
    last_success_at: str | None = None
    detail: str
    checked_at: str


class SystemStatusResponse(BaseModel):
    """Response schema for GET /api/v1/system/status."""

    status: str
    application: dict[str, Any]
    infrastructure: dict[str, Any]
    ai_providers: list[AIProviderStatusSchema]
    security: dict[str, Any]
    architecture: dict[str, Any]

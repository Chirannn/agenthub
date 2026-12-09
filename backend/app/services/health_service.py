"""System health and component status verification service."""

from datetime import datetime, timezone
from time import monotonic
from typing import Any

from app.core.config import get_settings
from app.core.local_runtime import local_cache, local_event_bus, local_task_queue
from app.database.session import check_database_health
from app.integrations.ai.registry import get_provider_registry

APP_STARTED_AT = monotonic()


async def get_health_summary() -> dict[str, Any]:
    """Return quick liveness and local infrastructure health summary."""
    settings = get_settings()
    db_status = await check_database_health()
    cache_status = local_cache.health_status()
    queue_status = local_task_queue.health_status()
    bus_status = local_event_bus.health_status()

    overall = "healthy" if db_status["available"] else "degraded"

    return {
        "status": overall,
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "uptime_seconds": round(monotonic() - APP_STARTED_AT, 2),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dependencies": {
            "database": db_status,
            "cache": cache_status,
            "queue": queue_status,
            "event_bus": bus_status,
        },
    }


async def get_system_status(*, probe_providers: bool = False) -> dict[str, Any]:
    """Return full platform architecture, local runtime, and AI provider status."""
    settings = get_settings()
    registry = get_provider_registry()
    db_status = await check_database_health()
    cache_status = local_cache.health_status()
    queue_status = local_task_queue.health_status()
    bus_status = local_event_bus.health_status()

    if probe_providers:
        provider_statuses = await registry.validate_all()
    else:
        provider_statuses = registry.list_configuration_statuses()

    overall = "operational" if db_status["available"] else "degraded"

    return {
        "status": overall,
        "application": {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.APP_ENV,
            "debug": settings.APP_DEBUG,
            "uptime_seconds": round(monotonic() - APP_STARTED_AT, 2),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        "infrastructure": {
            "backend": {
                "status": "connected",
                "available": True,
                "detail": "FastAPI application runtime is active.",
            },
            "database": db_status,
            "cache": cache_status,
            "queue": queue_status,
            "event_bus": bus_status,
            "websocket": {
                "status": "ready",
                "available": True,
                "endpoint": "/api/v1/ws/monitor",
                "detail": "WebSocket monitor channel ready for real-time agent events.",
            },
        },
        "ai_providers": [
            {
                "slug": p.slug,
                "name": p.name,
                "configured": p.configured,
                "model_configured": p.model_configured,
                "active_model": p.active_model,
                "health": p.health.value,
                "latency_ms": p.latency_ms,
                "last_success_at": p.last_success_at,
                "detail": p.detail,
                "checked_at": p.checked_at,
            }
            for p in provider_statuses
        ],
        "security": {
            "jwt_algorithm": settings.JWT_ALGORITHM,
            "password_hashing": "argon2id",
            "rate_limit_requests": settings.RATE_LIMIT_REQUESTS,
            "rate_limit_window_seconds": settings.RATE_LIMIT_WINDOW_SECONDS,
            "cors_origins_count": len(settings.cors_origins_list),
        },
        "architecture": {
            "phase": "Phase 21 — Self-Contained Local Runtime",
            "ai_mode": "Cloud AI",
            "storage_mode": "SQLite + Local Semantic Retrieval",
            "runtime_mode": "In-Process Cache, Queue & Event Bus",
            "agent_modules": [
                "manager",
                "planner",
                "research",
                "analysis",
                "coding",
                "writing",
                "verification",
                "memory",
                "tools",
            ],
        },
    }

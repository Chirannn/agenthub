"""API endpoints for liveness, readiness, and local runtime health checks."""

from datetime import datetime, timezone
from time import monotonic

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.local_runtime import local_cache, local_event_bus, local_task_queue
from app.database.session import check_database_health
from app.schemas.common import DatabaseStatus
from app.schemas.system import HealthResponse
from app.services.health_service import APP_STARTED_AT, get_health_summary

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Service and local dependency health")
async def health_check() -> HealthResponse:
    """Return real-time backend, SQLite, local cache, task queue, and event bus health status."""
    summary = await get_health_summary()
    return HealthResponse(**summary)


@router.get("/health/database", response_model=DatabaseStatus, summary="Dedicated SQLite health check")
async def database_health_check() -> DatabaseStatus:
    """Perform a live SQLite probe (WAL mode, foreign keys) and return structured status."""
    return DatabaseStatus(**(await check_database_health(force=True)))


@router.get("/health/runtime", summary="Local cache, queue, and event bus health check")
async def local_runtime_health_check() -> dict:
    """Return structured status for the in-process cache, asyncio queue, and event bus."""
    return {
        "cache": local_cache.health_status(),
        "queue": local_task_queue.health_status(),
        "event_bus": local_event_bus.health_status(),
    }


@router.get("/health/live", summary="Process liveness probe")
async def liveness_probe() -> dict:
    """Return 200 OK whenever the FastAPI application event loop is alive."""
    settings = get_settings()
    return {
        "status": "alive",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "uptime_seconds": round(monotonic() - APP_STARTED_AT, 2),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/health/ready", summary="Dependency readiness probe")
async def readiness_probe() -> JSONResponse:
    """Return 200 OK when SQLite and local runtime are ready; 503 Service Unavailable otherwise."""
    summary = await get_health_summary()
    db_ok = bool(summary["dependencies"]["database"].get("available"))
    ready = db_ok
    code = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=code,
        content={
            "ready": ready,
            **summary,
        },
    )

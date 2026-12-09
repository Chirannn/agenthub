"""AgentHub FastAPI application entrypoint."""

import asyncio
import sys
from contextlib import asynccontextmanager

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints.health import health_check, liveness_probe, readiness_probe
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.local_runtime import local_task_queue
from app.core.logging import configure_logging, get_logger
from app.database.session import close_db_engine, get_session_factory, init_sqlite_db, mark_db_unavailable
from app.middleware.logging import RequestLoggingMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.security import SecurityHeadersMiddleware
from app.orchestration.engine import get_orchestration_engine

settings = get_settings()
configure_logging(
    level=settings.LOG_LEVEL,
    json_logs=settings.is_production,
)
logger = get_logger("agenthub.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown lifecycle for SQLite and local async runtime."""
    logger.info(
        "Starting %s v%s in %s mode (SQLite + local async runtime)",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
    )
    await local_task_queue.start()
    try:
        await init_sqlite_db()
        async def _recover() -> list:
            async with get_session_factory()() as session:
                return await get_orchestration_engine().recover_interrupted_tasks(session=session)

        recovered = await asyncio.wait_for(_recover(), timeout=2.5)
        if recovered:
            logger.info("Recovered %d interrupted orchestration task(s).", len(recovered))
    except Exception as exc:
        mark_db_unavailable()
        logger.debug("Skipping startup task recovery (DB unavailable): %s", exc)
    yield
    logger.info("Shutting down %s...", settings.APP_NAME)
    await local_task_queue.stop()
    await close_db_engine()


def create_application() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    app = FastAPI(
        title=f"{settings.APP_NAME} API",
        version=settings.APP_VERSION,
        description="AgentHub — Self-Contained Multi-Agent AI Collaboration Platform",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Accept"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestLoggingMiddleware)

    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    app.add_api_route("/health", health_check, methods=["GET"], tags=["Health"], summary="Root health endpoint")
    app.add_api_route("/live", liveness_probe, methods=["GET"], tags=["Health"], summary="Root liveness probe")
    app.add_api_route("/ready", readiness_probe, methods=["GET"], tags=["Health"], summary="Root readiness probe")

    @app.get("/", tags=["Root"], summary="Application root metadata")
    async def root() -> dict:
        return {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "environment": settings.APP_ENV,
            "phase": "Phase 21 — Self-Contained Local Runtime",
            "docs_url": "/docs",
            "health_url": "/api/v1/health",
            "live_url": "/live",
            "ready_url": "/ready",
            "system_status_url": "/api/v1/system/status",
        }

    return app


app = create_application()

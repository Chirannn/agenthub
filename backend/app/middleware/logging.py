"""HTTP request/response structured logging middleware with request correlation IDs."""

from time import perf_counter
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import get_logger
from app.platform.metrics import api_metrics

logger = get_logger("agenthub.http")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Assigns X-Request-ID and emits structured timing logs per request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id
        started = perf_counter()
        api_metrics.increment_active()

        try:
            response = await call_next(request)
        finally:
            api_metrics.decrement_active()

        duration_ms = round((perf_counter() - started) * 1000, 2)
        api_metrics.record(
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-Ms"] = str(duration_ms)

        client_ip = request.client.host if request.client else "unknown"
        logger.info(
            "%s %s -> %s (%.2fms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "client_ip": client_ip,
            },
        )
        return response

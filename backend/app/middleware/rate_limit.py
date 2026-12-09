"""In-process sliding-window rate limiting middleware."""

from collections import defaultdict, deque
from time import monotonic

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client sliding window rate limiter using bounded in-memory buckets."""

    def __init__(self, app) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._local_buckets: dict[str, deque[float]] = defaultdict(deque)

    def _check_local_limit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = monotonic()
        bucket = self._local_buckets[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        bucket.append(now)
        count = len(bucket)
        # Prevent unbounded bucket dictionary growth
        if len(self._local_buckets) > 10_000:
            stale = [k for k, b in self._local_buckets.items() if not b or b[-1] <= cutoff]
            for k in stale[:2000]:
                self._local_buckets.pop(k, None)
        return count <= limit, max(0, limit - count)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path in (
            "/",
            "/health",
            "/ready",
            "/live",
            "/api/v1/health",
            "/api/v1/health/live",
            "/api/v1/health/ready",
        ):
            return await call_next(request)

        settings = get_settings()
        limit = settings.RATE_LIMIT_REQUESTS
        window = settings.RATE_LIMIT_WINDOW_SECONDS
        client_ip = request.client.host if request.client else "unknown"
        identifier = f"{client_ip}:{request.url.path}"

        allowed, remaining = self._check_local_limit(identifier, limit, window)

        if not allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please retry later.",
                        "request_id": getattr(request.state, "request_id", None),
                    }
                },
                headers={
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "Retry-After": str(window),
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response

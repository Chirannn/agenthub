"""In-process API observability metrics collector for latency, errors, and throughput."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Any


@dataclass
class _RouteStats:
    count: int = 0
    errors_4xx: int = 0
    errors_5xx: int = 0
    total_latency_ms: float = 0.0
    max_latency_ms: float = 0.0
    recent_latencies: deque[float] = field(default_factory=lambda: deque(maxlen=250))


class APIMetricsCollector:
    """Thread-safe collector tracking request throughput, error rates, and latency percentiles."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._total_requests = 0
        self._errors_4xx = 0
        self._errors_5xx = 0
        self._active_requests = 0
        self._recent_latencies: deque[float] = deque(maxlen=1000)
        self._routes: dict[str, _RouteStats] = {}

    def increment_active(self) -> None:
        with self._lock:
            self._active_requests += 1

    def decrement_active(self) -> None:
        with self._lock:
            self._active_requests = max(0, self._active_requests - 1)

    def record(self, *, method: str, path: str, status_code: int, duration_ms: float) -> None:
        route_key = f"{method.upper()} {path}"
        with self._lock:
            self._total_requests += 1
            if 400 <= status_code < 500:
                self._errors_4xx += 1
            elif status_code >= 500:
                self._errors_5xx += 1
            self._recent_latencies.append(duration_ms)

            stats = self._routes.get(route_key)
            if stats is None:
                stats = _RouteStats()
                self._routes[route_key] = stats
            stats.count += 1
            if 400 <= status_code < 500:
                stats.errors_4xx += 1
            elif status_code >= 500:
                stats.errors_5xx += 1
            stats.total_latency_ms += duration_ms
            if duration_ms > stats.max_latency_ms:
                stats.max_latency_ms = duration_ms
            stats.recent_latencies.append(duration_ms)

    @staticmethod
    def _percentile(samples: list[float], pct: float) -> float:
        if not samples:
            return 0.0
        ordered = sorted(samples)
        idx = min(len(ordered) - 1, max(0, int((len(ordered) - 1) * pct)))
        return round(ordered[idx], 2)

    def snapshot(self, *, top_n: int = 12) -> dict[str, Any]:
        """Return aggregated API metrics snapshot."""
        with self._lock:
            samples = list(self._recent_latencies)
            total = self._total_requests
            avg_ms = round(sum(samples) / len(samples), 2) if samples else 0.0
            p95_ms = self._percentile(samples, 0.95)
            p99_ms = self._percentile(samples, 0.99)
            error_rate_pct = (
                round(((self._errors_4xx + self._errors_5xx) / total) * 100, 2)
                if total > 0
                else 0.0
            )
            server_error_rate_pct = (
                round((self._errors_5xx / total) * 100, 2) if total > 0 else 0.0
            )

            top_routes = []
            for route, stats in sorted(
                self._routes.items(), key=lambda item: item[1].count, reverse=True
            )[:top_n]:
                route_avg = round(stats.total_latency_ms / stats.count, 2) if stats.count else 0.0
                top_routes.append(
                    {
                        "route": route,
                        "requests": stats.count,
                        "errors_4xx": stats.errors_4xx,
                        "errors_5xx": stats.errors_5xx,
                        "avg_latency_ms": route_avg,
                        "max_latency_ms": round(stats.max_latency_ms, 2),
                    }
                )

            return {
                "collected_since": self._started_at,
                "active_requests": self._active_requests,
                "total_requests": total,
                "errors_4xx": self._errors_4xx,
                "errors_5xx": self._errors_5xx,
                "error_rate_pct": error_rate_pct,
                "server_error_rate_pct": server_error_rate_pct,
                "latency_ms": {
                    "avg": avg_ms,
                    "p95": p95_ms,
                    "p99": p99_ms,
                },
                "top_routes": top_routes,
            }

    def reset(self) -> None:
        """Reset counters (for deterministic testing)."""
        with self._lock:
            self._total_requests = 0
            self._errors_4xx = 0
            self._errors_5xx = 0
            self._active_requests = 0
            self._recent_latencies.clear()
            self._routes.clear()


api_metrics = APIMetricsCollector()

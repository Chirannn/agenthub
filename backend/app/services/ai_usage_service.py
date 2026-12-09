"""Token usage, request history, and fallback telemetry service."""

import asyncio
from collections import deque
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.database.session import is_db_recently_unavailable, mark_db_unavailable
from app.models.observability import UsageStatistic

logger = get_logger("agenthub.ai.usage")


@dataclass
class UsageEventRecord:
    """Single verified AI invocation record (never fabricated)."""

    id: str
    provider_slug: str
    model_identifier: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    duration_ms: float
    success: bool
    fallback_used: bool
    fallback_from_provider: str | None
    error_message: str | None
    estimated_cost_usd: float | None
    request_type: str
    agent_slug: str | None
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AIUsageService:
    """Persists real AI usage records to PostgreSQL with runtime telemetry cache."""

    def __init__(self, max_memory_records: int = 200) -> None:
        self._recent: deque[UsageEventRecord] = deque(maxlen=max_memory_records)

    def clear_memory(self) -> None:
        """Clear runtime buffer (used in tests)."""
        self._recent.clear()

    async def record(
        self,
        *,
        provider_slug: str,
        model_identifier: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        duration_ms: float,
        success: bool,
        fallback_used: bool = False,
        fallback_from_provider: str | None = None,
        error_message: str | None = None,
        estimated_cost_usd: float | None = None,
        request_type: str = "generate",
        agent_slug: str | None = None,
        user_id: UUID | None = None,
        metadata: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> UsageEventRecord:
        """Record a real invocation to PostgreSQL (if available) and runtime buffer."""
        event = UsageEventRecord(
            id=str(uuid4()),
            provider_slug=provider_slug,
            model_identifier=model_identifier,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            duration_ms=round(duration_ms, 2),
            success=success,
            fallback_used=fallback_used,
            fallback_from_provider=fallback_from_provider,
            error_message=error_message,
            estimated_cost_usd=estimated_cost_usd,
            request_type=request_type,
            agent_slug=agent_slug,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._recent.appendleft(event)

        if session is not None:
            try:
                row = UsageStatistic(
                    user_id=user_id,
                    provider_slug=provider_slug,
                    model_identifier=model_identifier,
                    request_count=1,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    duration_ms=round(duration_ms, 2),
                    success=success,
                    fallback_used=fallback_used,
                    fallback_from_provider=fallback_from_provider,
                    error_message=error_message,
                    estimated_cost_usd=estimated_cost_usd or 0.0,
                    metadata_json={
                        "request_type": request_type,
                        "agent_slug": agent_slug,
                        "cost_configured": estimated_cost_usd is not None,
                        **(metadata or {}),
                    },
                )
                session.add(row)
                await session.commit()
            except Exception as exc:
                logger.warning("Failed to persist usage record to PostgreSQL: %s", exc)
                await session.rollback()

        return event

    async def get_summary(
        self,
        *,
        session: AsyncSession | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Return real aggregated usage statistics, request history, and fallback history."""
        records: list[dict[str, Any]] = []
        source = "runtime_memory"

        if session is not None and not (isinstance(session, AsyncSession) and is_db_recently_unavailable()):
            try:
                stmt = (
                    select(UsageStatistic)
                    .order_by(desc(UsageStatistic.created_at))
                    .limit(limit)
                )
                if isinstance(session, AsyncSession):
                    res = await asyncio.wait_for(session.execute(stmt), timeout=1.5)
                else:
                    res = await session.execute(stmt)
                rows = res.scalars().all()
                records = [
                    {
                        "id": str(r.id),
                        "provider_slug": r.provider_slug,
                        "model_identifier": r.model_identifier,
                        "prompt_tokens": r.prompt_tokens,
                        "completion_tokens": r.completion_tokens,
                        "total_tokens": r.total_tokens,
                        "duration_ms": r.duration_ms,
                        "success": r.success,
                        "fallback_used": r.fallback_used,
                        "fallback_from_provider": r.fallback_from_provider,
                        "error_message": r.error_message,
                        "estimated_cost_usd": r.estimated_cost_usd if (r.metadata_json or {}).get("cost_configured") else None,
                        "request_type": (r.metadata_json or {}).get("request_type", "generate"),
                        "agent_slug": (r.metadata_json or {}).get("agent_slug"),
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                    }
                    for r in rows
                ]
                source = "postgresql"
            except Exception as exc:
                if isinstance(session, AsyncSession):
                    mark_db_unavailable()
                logger.debug("Falling back to runtime usage history (DB unavailable): %s", exc)
                records = [e.to_dict() for e in list(self._recent)[:limit]]
        else:
            records = [e.to_dict() for e in list(self._recent)[:limit]]

        by_provider: dict[str, dict[str, Any]] = {}
        total_requests = 0
        successful_requests = 0
        failed_requests = 0
        fallback_count = 0
        total_prompt = 0
        total_completion = 0
        total_tokens = 0
        total_cost = 0.0
        has_any_cost = False

        for rec in records:
            total_requests += 1
            if rec["success"]:
                successful_requests += 1
            else:
                failed_requests += 1
            if rec["fallback_used"]:
                fallback_count += 1
            total_prompt += int(rec["prompt_tokens"] or 0)
            total_completion += int(rec["completion_tokens"] or 0)
            total_tokens += int(rec["total_tokens"] or 0)
            if rec.get("estimated_cost_usd") is not None:
                total_cost += float(rec["estimated_cost_usd"])
                has_any_cost = True

            slug = rec["provider_slug"]
            bucket = by_provider.setdefault(
                slug,
                {
                    "provider": slug,
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                },
            )
            bucket["requests"] += 1
            bucket["successes"] += 1 if rec["success"] else 0
            bucket["failures"] += 0 if rec["success"] else 1
            bucket["prompt_tokens"] += int(rec["prompt_tokens"] or 0)
            bucket["completion_tokens"] += int(rec["completion_tokens"] or 0)
            bucket["total_tokens"] += int(rec["total_tokens"] or 0)

        fallback_history = [r for r in records if r["fallback_used"]]

        return {
            "source": source,
            "totals": {
                "requests": total_requests,
                "successful_requests": successful_requests,
                "failed_requests": failed_requests,
                "fallback_events": fallback_count,
                "prompt_tokens": total_prompt,
                "completion_tokens": total_completion,
                "total_tokens": total_tokens,
                "estimated_cost_usd": round(total_cost, 6) if has_any_cost else None,
            },
            "by_provider": list(by_provider.values()),
            "recent_requests": records,
            "fallback_history": fallback_history,
        }


ai_usage_service = AIUsageService()

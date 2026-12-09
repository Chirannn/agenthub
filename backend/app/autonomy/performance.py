"""Agent Performance Manager tracking reliability, latency, tokens, and fair routing scores."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase7 import AgentPerformance


@dataclass
class AgentMetricsRecord:
    """In-memory and DB-backed performance telemetry for a single specialized agent."""

    agent_slug: str
    total_executions: int = 0
    success_count: int = 0
    failure_count: int = 0
    external_failure_count: int = 0
    verification_pass_count: int = 0
    verification_total_count: int = 0
    retry_count: int = 0
    total_duration_ms: float = 0.0
    total_tokens: int = 0
    feedback_score_sum: float = 0.0
    feedback_count: int = 0
    tool_dependencies: dict[str, int] = field(default_factory=dict)
    last_executed_at: str | None = None

    @property
    def internal_executions(self) -> int:
        """Exclude upstream provider/external outages so agents are not unfairly penalized."""
        return max(0, self.total_executions - self.external_failure_count)

    @property
    def success_rate(self) -> float:
        denom = self.internal_executions
        if denom == 0:
            return 1.0
        return round(min(1.0, self.success_count / denom), 3)

    @property
    def failure_rate(self) -> float:
        return round(max(0.0, 1.0 - self.success_rate), 3)

    @property
    def avg_duration_ms(self) -> float:
        if self.total_executions == 0:
            return 0.0
        return round(self.total_duration_ms / self.total_executions, 2)

    @property
    def verification_pass_rate(self) -> float:
        if self.verification_total_count == 0:
            return 1.0
        return round(self.verification_pass_count / self.verification_total_count, 3)

    @property
    def avg_feedback(self) -> float | None:
        if self.feedback_count == 0:
            return None
        return round(self.feedback_score_sum / self.feedback_count, 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_slug": self.agent_slug,
            "total_executions": self.total_executions,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "external_failure_count": self.external_failure_count,
            "success_rate": self.success_rate,
            "failure_rate": self.failure_rate,
            "avg_duration_ms": self.avg_duration_ms,
            "verification_pass_rate": self.verification_pass_rate,
            "retry_count": self.retry_count,
            "total_tokens": self.total_tokens,
            "avg_feedback": self.avg_feedback,
            "tool_dependencies": dict(self.tool_dependencies),
            "last_executed_at": self.last_executed_at,
        }


class AgentPerformanceManager:
    """Tracks per-agent execution outcomes and computes multi-factor routing scores."""

    def __init__(self) -> None:
        self._metrics: dict[str, AgentMetricsRecord] = {}
        self._workflow_stats: dict[str, int] = {
            "total_workflows": 0,
            "completed_workflows": 0,
            "failed_workflows": 0,
            "replanned_workflows": 0,
        }

    def reset(self) -> None:
        self._metrics.clear()
        for k in self._workflow_stats:
            self._workflow_stats[k] = 0

    def _get_or_create(self, agent_slug: str) -> AgentMetricsRecord:
        if agent_slug not in self._metrics:
            self._metrics[agent_slug] = AgentMetricsRecord(agent_slug=agent_slug)
        return self._metrics[agent_slug]

    async def record_execution(
        self,
        agent_slug: str,
        *,
        success: bool,
        duration_ms: float = 0.0,
        tokens: int = 0,
        retries: int = 0,
        external_cause: bool = False,
        tool_name: str | None = None,
        session: AsyncSession | None = None,
    ) -> AgentMetricsRecord:
        rec = self._get_or_create(agent_slug)
        rec.total_executions += 1
        rec.total_duration_ms += max(0.0, float(duration_ms))
        rec.total_tokens += max(0, int(tokens))
        rec.retry_count += max(0, int(retries))
        rec.last_executed_at = datetime.now(timezone.utc).isoformat()
        if tool_name:
            rec.tool_dependencies[tool_name] = rec.tool_dependencies.get(tool_name, 0) + 1

        if success:
            rec.success_count += 1
        elif external_cause:
            # Track external outage separately without lowering internal agent reliability
            rec.external_failure_count += 1
        else:
            rec.failure_count += 1

        await self._persist(rec, session=session)
        return rec

    async def record_verification_outcome(
        self,
        agent_slugs: list[str],
        *,
        passed: bool,
        session: AsyncSession | None = None,
    ) -> None:
        for slug in set(agent_slugs):
            rec = self._get_or_create(slug)
            rec.verification_total_count += 1
            if passed:
                rec.verification_pass_count += 1
            await self._persist(rec, session=session)

    async def record_feedback(
        self,
        agent_slug: str,
        score: float,
        *,
        session: AsyncSession | None = None,
    ) -> AgentMetricsRecord:
        rec = self._get_or_create(agent_slug)
        bounded = min(1.0, max(0.0, float(score)))
        rec.feedback_score_sum += bounded
        rec.feedback_count += 1
        await self._persist(rec, session=session)
        return rec

    def record_workflow_outcome(self, *, status: str, replanned: bool = False) -> None:
        self._workflow_stats["total_workflows"] += 1
        if status == "completed":
            self._workflow_stats["completed_workflows"] += 1
        elif status == "failed":
            self._workflow_stats["failed_workflows"] += 1
        if replanned:
            self._workflow_stats["replanned_workflows"] += 1

    def score_agent_for_task(
        self,
        agent_slug: str,
        *,
        capability_match: float,
        available: bool,
        complexity: str = "medium",
    ) -> float:
        """Multi-factor routing score balancing capability, reliability, availability, cost, and quality."""
        if not available:
            return 0.0
        rec = self._metrics.get(agent_slug)
        reliability = rec.success_rate if rec else 0.9
        quality = rec.verification_pass_rate if rec else 0.9
        # Gentle latency/cost factor so fast/efficient agents break ties without overriding capability
        avg_ms = rec.avg_duration_ms if rec else 500.0
        efficiency = max(0.3, 1.0 - min(0.6, avg_ms / 20000.0))
        complexity_weight = 0.25 if complexity == "high" else 0.15

        score = (
            0.45 * min(1.0, max(0.0, capability_match))
            + complexity_weight * reliability
            + 0.20 * quality
            + (0.35 - complexity_weight) * efficiency
        )
        return round(min(1.0, max(0.0, score)), 4)

    def get_agent_metrics(self, agent_slug: str) -> dict[str, Any]:
        return self._get_or_create(agent_slug).to_dict()

    def list_agent_metrics(self) -> list[dict[str, Any]]:
        return [rec.to_dict() for rec in sorted(self._metrics.values(), key=lambda r: r.agent_slug)]

    def get_workflow_metrics(self) -> dict[str, Any]:
        total = self._workflow_stats["total_workflows"]
        completed = self._workflow_stats["completed_workflows"]
        success_rate = round(completed / total, 3) if total > 0 else 1.0
        return {
            **self._workflow_stats,
            "workflow_success_rate": success_rate,
        }

    def get_summary(self) -> dict[str, Any]:
        agents = self.list_agent_metrics()
        total_execs = sum(a["total_executions"] for a in agents)
        total_success = sum(a["success_count"] for a in agents)
        total_ext_fail = sum(a["external_failure_count"] for a in agents)
        denom = max(0, total_execs - total_ext_fail)
        overall_rate = round(total_success / denom, 3) if denom > 0 else 1.0
        return {
            "total_agent_executions": total_execs,
            "overall_agent_success_rate": overall_rate,
            "external_failures_isolated": total_ext_fail,
            "workflow_metrics": self.get_workflow_metrics(),
            "agents": agents,
        }

    async def _persist(self, rec: AgentMetricsRecord, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            stmt = select(AgentPerformance).where(AgentPerformance.agent_slug == rec.agent_slug)
            res = await session.execute(stmt)
            row = res.scalar_one_or_none()
            now_dt = datetime.now(timezone.utc)
            if row is None:
                row = AgentPerformance(agent_slug=rec.agent_slug)
                session.add(row)
            row.total_executions = rec.total_executions
            row.success_count = rec.success_count
            row.failure_count = rec.failure_count
            row.external_failure_count = rec.external_failure_count
            row.verification_pass_count = rec.verification_pass_count
            row.verification_total_count = rec.verification_total_count
            row.retry_count = rec.retry_count
            row.total_duration_ms = rec.total_duration_ms
            row.avg_duration_ms = rec.avg_duration_ms
            row.total_tokens = rec.total_tokens
            row.feedback_score_sum = rec.feedback_score_sum
            row.feedback_count = rec.feedback_count
            row.tool_dependencies = dict(rec.tool_dependencies)
            row.last_executed_at = now_dt
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


agent_performance_manager = AgentPerformanceManager()

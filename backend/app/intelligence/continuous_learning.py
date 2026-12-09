"""Continuous Learning Engine deriving measurable insights from authorized operational signals."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.autonomy.performance import agent_performance_manager
from app.models.phase11 import LearningSignal
from app.orchestration.checkpoint import checkpoint_store
from app.reasoning.evaluator import self_evaluation_engine
from app.services.ai_usage_service import ai_usage_service
from app.tools.manager import tool_manager

SignalType = Literal[
    "user_feedback",
    "task_outcome",
    "verification_result",
    "repeated_failure",
    "tool_reliability",
    "provider_reliability",
    "memory_retrieval",
    "optimization_experiment",
]


class LearningSignalRecord(BaseModel):
    """Authorized privacy-safe operational feedback signal (never trains external models)."""

    signal_id: str = Field(default_factory=lambda: f"sig-{uuid4().hex[:10]}")
    signal_type: SignalType
    component_name: str
    outcome: Literal["positive", "negative", "neutral", "observed"] = "observed"
    score: float = Field(default=0.5, ge=0.0, le=1.0)
    summary: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class LearningInsightsSummary(BaseModel):
    """Measurable operational learning insights aggregated across agents, tools, workflows, and providers."""

    total_signals: int
    top_performing_agents: list[dict[str, Any]]
    underperforming_agents: list[dict[str, Any]]
    unreliable_tools: list[dict[str, Any]]
    workflow_completion_rate: float
    provider_reliability: dict[str, Any]
    recent_signals: list[LearningSignalRecord]
    policy_note: str = "Operational feedback analytics only; external AI model weights are never auto-trained."


class ContinuousLearningEngine:
    """Aggregates authorized evaluation & feedback signals into actionable performance insights."""

    def __init__(self) -> None:
        self._signals: list[LearningSignalRecord] = []

    def reset(self) -> None:
        self._signals.clear()

    async def record_signal(
        self,
        *,
        signal_type: SignalType,
        component_name: str,
        outcome: Literal["positive", "negative", "neutral", "observed"],
        score: float,
        summary: str,
        user_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> LearningSignalRecord:
        item = LearningSignalRecord(
            signal_type=signal_type,
            component_name=component_name,
            outcome=outcome,
            score=round(max(0.0, min(1.0, score)), 3),
            summary=summary[:500],
            metadata=metadata or {},
        )
        self._signals.insert(0, item)
        if len(self._signals) > 300:
            self._signals = self._signals[:300]

        if session is not None:
            try:
                uid_val = None
                if user_id:
                    try:
                        uid_val = UUID(str(user_id))
                    except ValueError:
                        uid_val = None
                session.add(
                    LearningSignal(
                        signal_id=item.signal_id,
                        user_id=uid_val,
                        signal_type=item.signal_type,
                        component_name=item.component_name,
                        outcome=item.outcome,
                        score=item.score,
                        summary=item.summary,
                        metadata_json=item.metadata,
                    )
                )
                await session.commit()
            except Exception:
                try:
                    await session.rollback()
                except Exception:
                    pass
        return item

    def list_signals(self, *, signal_type: str | None = None, limit: int = 50) -> list[LearningSignalRecord]:
        rows = self._signals
        if signal_type:
            rows = [s for s in rows if s.signal_type == signal_type]
        return rows[:limit]

    async def get_insights(self) -> LearningInsightsSummary:
        agents = agent_performance_manager.list_agent_metrics()
        top_agents = [a for a in agents if a["total_executions"] >= 1 and a["success_rate"] >= 0.8]
        weak_agents = [a for a in agents if a["total_executions"] >= 2 and a["failure_rate"] >= 0.25]

        tool_stats: dict[str, dict[str, int]] = {}
        for rec in tool_manager.audit.get_history(limit=200):
            name = str(rec.get("tool") or rec.get("tool_name") or "unknown")
            bucket = tool_stats.setdefault(name, {"total": 0, "failed": 0})
            bucket["total"] += 1
            if rec.get("status") in ("failed", "timeout", "blocked"):
                bucket["failed"] += 1
        unreliable_tools = [
            {
                "tool_name": name,
                "total": counts["total"],
                "failed": counts["failed"],
                "failure_rate": round(counts["failed"] / counts["total"], 3),
            }
            for name, counts in tool_stats.items()
            if counts["failed"] > 0
        ]

        tasks = checkpoint_store.list_runtime_states()
        done_or_fail = [t for t in tasks if t.get("execution_status") in ("completed", "failed", "cancelled")]
        wf_rate = (
            round(sum(1 for t in done_or_fail if t.get("execution_status") == "completed") / len(done_or_fail), 3)
            if done_or_fail
            else 1.0
        )

        # Incorporate self-evaluation pass metrics if recorded
        evals = self_evaluation_engine.list_evaluations(limit=50)
        provider_summary = await ai_usage_service.get_summary()

        return LearningInsightsSummary(
            total_signals=len(self._signals) + len(evals),
            top_performing_agents=top_agents,
            underperforming_agents=weak_agents,
            unreliable_tools=unreliable_tools,
            workflow_completion_rate=wf_rate,
            provider_reliability=provider_summary,
            recent_signals=self._signals[:20],
        )


continuous_learning_engine = ContinuousLearningEngine()

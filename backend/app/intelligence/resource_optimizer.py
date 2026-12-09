"""Autonomous Cost and Resource Optimization Engine respecting spending caps and safety invariants."""

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.autonomy.performance import agent_performance_manager
from app.orchestration.checkpoint import checkpoint_store
from app.platform.metrics import api_metrics
from app.services.ai_usage_service import ai_usage_service
from app.tools.manager import tool_manager


class ResourceLimitsConfig(BaseModel):
    """Configurable safety bounds preventing runaway spending or task concurrency overload."""

    max_concurrent_workflows: int = Field(default=6, ge=1, le=50)
    max_tokens_per_task: int = Field(default=50000, ge=500, le=1000000)
    monthly_budget_usd: float = Field(default=100.0, ge=1.0, le=100000.0)


class ResourceRecommendationRecord(BaseModel):
    """Measurable resource efficiency recommendation that never compromises security or correctness."""

    recommendation_id: str = Field(default_factory=lambda: f"res-{uuid4().hex[:10]}")
    category: Literal[
        "duplicate_tool_calls",
        "token_budget_trim",
        "provider_cost_routing",
        "concurrency_cap",
        "redundant_agent_calls",
    ]
    target_component: str
    title: str
    estimated_token_savings: int = 0
    estimated_cost_savings_usd: float = 0.0
    status: Literal["pending", "acknowledged", "applied"] = "pending"
    evidence: dict[str, Any] = Field(default_factory=dict)
    recommended_action: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ResourceIntelligenceSnapshot(BaseModel):
    """Unified resource utilization and recommendation view."""

    limits: ResourceLimitsConfig
    concurrent_workflows: int
    concurrency_utilization_pct: float
    provider_usage: dict[str, Any]
    api_metrics: dict[str, Any]
    recommendations: list[ResourceRecommendationRecord]
    safety_note: str = "Optimizations never weaken correctness, privacy, or security controls."


class ResourceOptimizationEngine:
    """Tracks resource usage across providers, agents, tools, and tasks with configurable caps."""

    def __init__(self) -> None:
        self._limits = ResourceLimitsConfig()

    def reset(self) -> None:
        self._limits = ResourceLimitsConfig()

    def get_limits(self) -> ResourceLimitsConfig:
        return self._limits

    def update_limits(self, payload: ResourceLimitsConfig) -> ResourceLimitsConfig:
        self._limits = payload
        return self._limits

    def check_concurrency_allowance(self) -> tuple[bool, int, int]:
        """Return (allowed, current_running, max_concurrent_workflows)."""
        tasks = checkpoint_store.list_runtime_states()
        running = sum(1 for t in tasks if t.get("execution_status") == "running")
        return running < self._limits.max_concurrent_workflows, running, self._limits.max_concurrent_workflows

    async def analyze(self) -> ResourceIntelligenceSnapshot:
        recommendations: list[ResourceRecommendationRecord] = []
        usage = await ai_usage_service.get_summary()
        agent_metrics = agent_performance_manager.list_agent_metrics()

        # 1. High token consumption by single agent
        for m in agent_metrics:
            total_tokens = int(m.get("total_tokens", 0))
            execs = int(m.get("total_executions", 0))
            if execs >= 2 and total_tokens > 10000:
                savings = int(total_tokens * 0.15)
                recommendations.append(
                    ResourceRecommendationRecord(
                        category="token_budget_trim",
                        target_component=m["agent_slug"],
                        title=f"Tighten prompt context budget for '{m['agent_slug']}'",
                        estimated_token_savings=savings,
                        estimated_cost_savings_usd=round((savings / 1000.0) * 0.001, 4),
                        evidence=m,
                        recommended_action="Reduce ContextEngine token_budget or prefer concise response format.",
                    )
                )

        # 2. Duplicate tool calls across recent audit window
        tool_calls = tool_manager.audit.get_history(limit=100)
        signatures = [
            f"{e.get('tool') or e.get('tool_name')}:{e.get('arguments_preview')}"
            for e in tool_calls
        ]
        counts = Counter(signatures)
        repeated = {sig: cnt for sig, cnt in counts.items() if cnt >= 3}
        if repeated:
            recommendations.append(
                ResourceRecommendationRecord(
                    category="duplicate_tool_calls",
                    target_component="tool_executor",
                    title="Enable idempotent short-TTL caching for repeated identical tool calls",
                    estimated_token_savings=0,
                    evidence={"repeated_calls": repeated},
                    recommended_action="Deduplicate repeated read-only tool requests via Redis cache key.",
                )
            )

        # 3. Concurrency pressure check
        allowed, running, cap = self.check_concurrency_allowance()
        if not allowed:
            recommendations.append(
                ResourceRecommendationRecord(
                    category="concurrency_cap",
                    target_component="orchestration_queue",
                    title=f"Concurrent workflow limit reached ({running}/{cap})",
                    evidence={"running": running, "limit": cap},
                    recommended_action="Queue newly submitted tasks until active worker slots free up.",
                )
            )

        util_pct = round((running / cap) * 100.0, 1) if cap > 0 else 0.0
        return ResourceIntelligenceSnapshot(
            limits=self._limits,
            concurrent_workflows=running,
            concurrency_utilization_pct=util_pct,
            provider_usage=usage,
            api_metrics=api_metrics.snapshot(top_n=5),
            recommendations=recommendations,
        )


resource_optimizer = ResourceOptimizationEngine()

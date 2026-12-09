"""Autonomous System Intelligence Layer unifying telemetry, bottlenecks, collaboration, and health."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.agents.base.agent_registry import get_agent_registry
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.autonomy.self_diagnosis import self_diagnostic_engine
from app.improvement.manager import self_improvement_manager
from app.integrations.ai.registry import get_provider_registry
from app.orchestration.checkpoint import checkpoint_store
from app.platform.metrics import api_metrics
from app.tools.manager import tool_manager


class SystemIntelligenceSnapshot(BaseModel):
    """Privacy-safe structured internal view of AgentHub operational state."""

    observed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    overall_status: str
    component_health: dict[str, str]
    active_workflows: list[dict[str, Any]]
    queue_status: dict[str, int]
    agent_status: list[dict[str, Any]]
    provider_availability: list[dict[str, Any]]
    tool_status: dict[str, Any]
    recent_failures: list[dict[str, Any]]
    performance_metrics: dict[str, Any]
    pending_improvement_proposals: list[dict[str, Any]]
    bottlenecks_and_inefficiencies: list[str]
    recommendations: list[str]


class AutonomousIntelligenceLayer:
    """Continuously observes AgentHub subsystems without collecting private user payloads."""

    async def capture_snapshot(self) -> SystemIntelligenceSnapshot:
        diag = await self_diagnostic_engine.run_diagnosis()
        runtime_tasks = checkpoint_store.list_runtime_states()

        active_workflows = [
            {
                "task_id": str(t.get("task_id")),
                "status": t.get("execution_status"),
                "stage": t.get("current_stage"),
                "iteration_count": int(t.get("iteration_count", 0)),
                "replan_count": int(t.get("replan_count", 0)),
            }
            for t in runtime_tasks
            if t.get("execution_status") in ("running", "pending", "paused", "waiting_approval", "waiting_clarification")
        ]

        queue_status = {
            "running": sum(1 for t in runtime_tasks if t.get("execution_status") == "running"),
            "pending": sum(1 for t in runtime_tasks if t.get("execution_status") == "pending"),
            "waiting_approval": sum(1 for t in runtime_tasks if t.get("execution_status") == "waiting_approval"),
            "failed_or_interrupted": sum(
                1 for t in runtime_tasks if t.get("execution_status") in ("failed", "interrupted")
            ),
            "completed": sum(1 for t in runtime_tasks if t.get("execution_status") == "completed"),
        }

        agent_metrics_map = {m["agent_slug"]: m for m in agent_performance_manager.list_agent_metrics()}
        agent_status = [
            {
                "slug": a.descriptor.slug,
                "name": a.descriptor.name,
                "enabled": a.enabled,
                "state": a.state.value,
                "metrics": agent_metrics_map.get(a.descriptor.slug, {}),
            }
            for a in get_agent_registry().list_agents()
        ]

        provider_availability = [
            {
                "slug": p.slug,
                "name": p.name,
                "configured": p.configured,
                "health": p.health.value,
                "active_model": p.active_model,
            }
            for p in get_provider_registry().list_configuration_statuses()
        ]

        tool_hist = tool_manager.audit.get_history(limit=100)
        tool_failures = sum(1 for e in tool_hist if e.get("status") in ("failed", "timeout", "blocked"))
        tool_status = {
            "registered_tools": len(tool_manager.list_tools()),
            "recent_executions": len(tool_hist),
            "recent_failures": tool_failures,
            "reliability_rate": round(1.0 - (tool_failures / len(tool_hist)), 3) if tool_hist else 1.0,
        }

        recent_failures = [
            {
                "incident_id": inc.incident_id,
                "failure_type": inc.failure_type,
                "severity": inc.severity,
                "status": inc.status,
                "agent_slug": inc.agent_slug,
                "tool_name": inc.tool_name,
                "provider_slug": inc.provider_slug,
                "created_at": inc.created_at,
            }
            for inc in recovery_engine.list_incidents(limit=15)
        ]

        bottlenecks: list[str] = []
        recommendations: list[str] = list(diag.recommended_actions)

        for t in runtime_tasks:
            msgs = t.get("agent_messages", [])
            if len(msgs) >= 12:
                bottlenecks.append(
                    f"High collaboration chatter in task '{t.get('task_id')}' ({len(msgs)} agent messages)."
                )
            if int(t.get("replan_count", 0)) >= 2:
                bottlenecks.append(
                    f"Repeated replanning in task '{t.get('task_id')}' (replans={t.get('replan_count')})."
                )

        if tool_failures >= 2:
            recommendations.append("Review failing tool parameters and apply retry/fallback optimization.")

        pending_props = [
            {
                "change_id": p.change_id,
                "title": p.title,
                "category": p.category,
                "risk_level": p.risk_level,
                "test_status": p.test_status,
                "approval_status": p.approval_status,
            }
            for p in self_improvement_manager.list_proposals()
            if p.approval_status == "pending"
        ]

        return SystemIntelligenceSnapshot(
            overall_status=diag.overall_status,
            component_health=diag.subsystem_states,
            active_workflows=active_workflows,
            queue_status=queue_status,
            agent_status=agent_status,
            provider_availability=provider_availability,
            tool_status=tool_status,
            recent_failures=recent_failures,
            performance_metrics={
                "api": api_metrics.snapshot(top_n=6),
                "agents": agent_performance_manager.list_agent_metrics(),
                "recovery": recovery_engine.get_statistics(),
            },
            pending_improvement_proposals=pending_props,
            bottlenecks_and_inefficiencies=bottlenecks,
            recommendations=list(dict.fromkeys(recommendations)),
        )


system_intelligence = AutonomousIntelligenceLayer()

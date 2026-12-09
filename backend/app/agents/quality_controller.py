"""Centralized Agent Quality Controller computing real per-agent telemetry and recommendations."""

from typing import Any

from app.agents.base.agent_registry import AgentRegistry, get_agent_registry


class AgentQualityController:
    """Measures real execution outcomes for all nine agents without fabricating scores."""

    def evaluate_all(self, *, registry: AgentRegistry | None = None) -> dict[str, Any]:
        reg = registry or get_agent_registry()
        history = list(reg._execution_history)
        agents_report: list[dict[str, Any]] = []
        underperforming: list[str] = []
        recommendations: list[str] = []

        for agent in reg.list_agents():
            slug = agent.descriptor.slug
            records = [h for h in history if h.get("agent_slug") == slug]
            total = len(records)
            completed = sum(1 for r in records if r.get("status") == "completed")
            failed = sum(1 for r in records if r.get("status") in ("failed", "cancelled"))
            tokens = sum(int((r.get("usage") or {}).get("total_tokens", 0)) for r in records)
            avg_ms = (
                round(sum(float(r.get("duration_ms") or 0.0) for r in records) / total, 2)
                if total
                else 0.0
            )
            success_rate = round(completed / total, 4) if total else None
            failure_rate = round(failed / total, 4) if total else None

            if total >= 3 and failure_rate is not None and failure_rate > 0.4:
                health = "underperforming"
                underperforming.append(slug)
                recommendations.append(
                    f"Agent '{slug}' has {round(failure_rate * 100, 1)}% failure rate over {total} runs; inspect last_error and model binding."
                )
            elif agent.consecutive_failures >= 2:
                health = "degraded"
                recommendations.append(
                    f"Agent '{slug}' has {agent.consecutive_failures} consecutive failure(s): {agent.last_error or 'unknown'}."
                )
            else:
                health = "healthy" if agent.enabled else "disabled"

            agents_report.append(
                {
                    "slug": slug,
                    "name": agent.descriptor.name,
                    "enabled": agent.enabled,
                    "status": agent.state.value,
                    "prompt_version": getattr(agent, "prompt_version", "v15.0"),
                    "total_executions": total,
                    "completed_count": completed,
                    "failed_count": failed,
                    "success_rate": success_rate,
                    "failure_rate": failure_rate,
                    "avg_duration_ms": avg_ms,
                    "total_tokens": tokens,
                    "consecutive_failures": getattr(agent, "consecutive_failures", 0),
                    "last_error": agent.last_error,
                    "health_status": health,
                }
            )

        return {
            "total_agents": len(agents_report),
            "underperforming_agents": underperforming,
            "recommendations": recommendations,
            "agents": agents_report,
        }


agent_quality_controller = AgentQualityController()

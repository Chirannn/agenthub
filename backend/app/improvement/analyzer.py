"""Performance & Failure Data Analyzer identifying measurable systemic problems."""

from typing import Any

from app.autonomy.performance import AgentPerformanceManager, agent_performance_manager
from app.autonomy.recovery import FailureDetectionRecoveryEngine, recovery_engine
from app.reasoning.evaluator import SelfEvaluationEngine, self_evaluation_engine
from app.services.ai_usage_service import ai_usage_service
from app.tools.manager import ToolManager, tool_manager


class ExecutionDataAnalyzer:
    """Inspects real telemetry from agents, tools, providers, and evaluations."""

    def __init__(
        self,
        *,
        perf_manager: AgentPerformanceManager | None = None,
        rec_engine: FailureDetectionRecoveryEngine | None = None,
        eval_engine: SelfEvaluationEngine | None = None,
        tools: ToolManager | None = None,
    ) -> None:
        self.perf_manager = perf_manager or agent_performance_manager
        self.rec_engine = rec_engine or recovery_engine
        self.eval_engine = eval_engine or self_evaluation_engine
        self.tools = tools or tool_manager

    async def detect_problems(self) -> list[dict[str, Any]]:
        """Return evidence-backed problem findings derived strictly from observed runtime data."""
        findings: list[dict[str, Any]] = []

        # 1. Agent failure rates & latency
        for agent in self.perf_manager.list_agent_metrics():
            slug = agent["agent_slug"]
            total = int(agent["total_executions"])
            fails = int(agent["failure_count"])
            avg_ms = float(agent["avg_duration_ms"])
            tokens = int(agent["total_tokens"])
            if total >= 2 and agent["failure_rate"] >= 0.3:
                findings.append(
                    {
                        "kind": "failing_agent",
                        "category": "agent_routing",
                        "agent_slug": slug,
                        "title": f"Reduce failure rate for '{slug}' agent ({fails}/{total} failures)",
                        "problem_description": (
                            f"Agent '{slug}' recorded {fails} internal failure(s) across {total} executions "
                            f"(success_rate={agent['success_rate']})."
                        ),
                        "evidence": {"agent_metrics": agent},
                        "recommended_action": f"Adjust routing priority or prompt constraints for '{slug}' and add fallback routing.",
                        "affected_components": [f"backend/app/agents/{slug}/prompts.py", "backend/app/orchestration/planner.py"],
                        "risk_level": "low",
                    }
                )
            if total >= 2 and avg_ms >= 15000.0:
                findings.append(
                    {
                        "kind": "slow_stage",
                        "category": "timeout_tuning",
                        "agent_slug": slug,
                        "title": f"Optimize latency/timeout budget for '{slug}' stage (avg {avg_ms}ms)",
                        "problem_description": f"Agent '{slug}' averages {avg_ms}ms per execution across {total} runs.",
                        "evidence": {"agent_metrics": agent},
                        "recommended_action": "Tune per-agent timeout and prompt token budget.",
                        "affected_components": [f"backend/app/agents/{slug}/agent.py"],
                        "risk_level": "low",
                    }
                )
            if total >= 2 and tokens > 20000:
                findings.append(
                    {
                        "kind": "token_consumption",
                        "category": "prompt_template",
                        "agent_slug": slug,
                        "title": f"Trim excessive token consumption in '{slug}' agent ({tokens} tokens)",
                        "problem_description": f"Agent '{slug}' consumed {tokens} tokens over {total} runs.",
                        "evidence": {"agent_metrics": agent},
                        "recommended_action": "Tighten context packaging and max_tokens ceiling.",
                        "affected_components": [f"backend/app/agents/{slug}/prompts.py"],
                        "risk_level": "low",
                    }
                )

        # 2. Repeated tool failures
        tool_failures: dict[str, int] = {}
        for rec in self.tools.audit.get_history(limit=100):
            if rec.get("status") in ("failed", "timeout", "blocked"):
                tname = str(rec.get("tool") or rec.get("tool_name", "unknown"))
                tool_failures[tname] = tool_failures.get(tname, 0) + 1
        for tname, count in tool_failures.items():
            if count >= 2:
                findings.append(
                    {
                        "kind": "tool_failures",
                        "category": "code_patch",
                        "tool_name": tname,
                        "title": f"Harden validation & fallback for tool '{tname}' ({count} failures)",
                        "problem_description": f"Tool '{tname}' failed or timed out {count} times in recent history.",
                        "evidence": {"tool_name": tname, "failure_count": count},
                        "recommended_action": "Add pre-flight argument checks and fallback tool mapping.",
                        "affected_components": ["backend/app/tools/manager.py"],
                        "risk_level": "low",
                    }
                )

        # 3. Recurring verification failures
        evals = self.eval_engine.list_evaluations(limit=50)
        failed_evals = [e for e in evals if e.evaluation_status in ("FAIL", "NEEDS_REVISION")]
        if len(failed_evals) >= 2:
            findings.append(
                {
                    "kind": "verification_failures",
                    "category": "workflow_efficiency",
                    "title": f"Address recurring verification/evaluation failures ({len(failed_evals)} recent)",
                    "problem_description": (
                        f"{len(failed_evals)} of {len(evals)} recent task evaluations scored FAIL or NEEDS_REVISION."
                    ),
                    "evidence": {
                        "failed_evaluation_ids": [e.evaluation_id for e in failed_evals[:5]],
                        "avg_quality": round(sum(e.quality_score for e in failed_evals) / len(failed_evals), 3),
                    },
                    "recommended_action": "Strengthen planner completion criteria and intermediate critic checks.",
                    "affected_components": ["backend/app/reasoning/decomposition.py"],
                    "risk_level": "low",
                }
            )

        # 4. Provider reliability incidents
        rec_stats = self.rec_engine.get_statistics()
        prov_failures = rec_stats.get("failure_patterns", {}).get("provider_failure", 0)
        usage_summary = await ai_usage_service.get_summary()
        if prov_failures >= 2 or usage_summary.get("fallback_count", 0) >= 2:
            findings.append(
                {
                    "kind": "provider_reliability",
                    "category": "provider_reliability",
                    "title": "Optimize Cloud AI provider selection and fallback thresholds",
                    "problem_description": (
                        f"Observed {prov_failures} provider failure incidents and "
                        f"{usage_summary.get('fallback_count', 0)} fallback activations."
                    ),
                    "evidence": {"recovery_stats": rec_stats, "usage_summary": usage_summary},
                    "recommended_action": "Prefer healthier secondary provider for affected workloads.",
                    "affected_components": ["backend/app/integrations/ai/manager.py"],
                    "risk_level": "low",
                }
            )

        return findings

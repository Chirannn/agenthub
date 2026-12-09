"""Controlled Autonomous Self-Diagnosis Engine for subsystem health, failures, and safe remediation."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.core.local_runtime import local_cache, local_event_bus, local_task_queue
from app.database.session import check_database_health
from app.integrations.ai.registry import get_provider_registry
from app.orchestration.checkpoint import checkpoint_store
from app.platform.metrics import api_metrics
from app.tools.manager import tool_manager


class DiagnosticFinding(BaseModel):
    """Structured diagnostic issue detected in an AgentHub subsystem."""

    finding_id: str = Field(default_factory=lambda: str(uuid4()))
    subsystem: Literal[
        "database",
        "runtime",
        "api",
        "providers",
        "agents",
        "workflows",
        "tools",
    ]
    severity: Literal["info", "warning", "high", "critical"]
    summary: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    recommended_action: str
    safe_auto_remediation: str | None = None


class SelfDiagnosticReport(BaseModel):
    """Comprehensive system self-diagnosis snapshot across infrastructure, AI, and workflows."""

    report_id: str = Field(default_factory=lambda: str(uuid4()))
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    overall_status: Literal["healthy", "degraded", "critical"]
    subsystem_states: dict[str, str]
    findings: list[DiagnosticFinding]
    recommended_actions: list[str]
    safety_policy: str = (
        "Automated code edits, auth/RBAC changes, secret updates, and unapproved deployments are strictly forbidden."
    )


class SelfDiagnosticEngine:
    """Monitors subsystem health and failures without altering security policies or production code."""

    async def run_diagnosis(self) -> SelfDiagnosticReport:
        findings: list[DiagnosticFinding] = []
        subsystem_states: dict[str, str] = {}

        # 1. SQLite database health
        db_status = await check_database_health()
        if db_status.get("available"):
            subsystem_states["database"] = "healthy"
        else:
            subsystem_states["database"] = "critical"
            findings.append(
                DiagnosticFinding(
                    subsystem="database",
                    severity="critical",
                    summary="SQLite database is unavailable.",
                    evidence=db_status,
                    recommended_action=(
                        "Verify DATA_DIR permissions, disk space, and SQLite file integrity."
                    ),
                )
            )

        # 2. Local async runtime health (cache, queue, event bus)
        cache_status = local_cache.health_status()
        queue_status = local_task_queue.health_status()
        bus_status = local_event_bus.health_status()
        subsystem_states["runtime"] = (
            "healthy"
            if cache_status.get("available") and queue_status.get("available") and bus_status.get("available")
            else "degraded"
        )

        # 3. API telemetry
        metrics = api_metrics.snapshot()
        err_5xx = int(metrics.get("errors_5xx", 0))
        p95 = float(metrics.get("latency_ms", {}).get("p95", 0.0))
        if err_5xx > 0:
            subsystem_states["api"] = "degraded"
            findings.append(
                DiagnosticFinding(
                    subsystem="api",
                    severity="high",
                    summary=f"Detected {err_5xx} HTTP 5xx server error(s) in API telemetry.",
                    evidence={"errors_5xx": err_5xx, "error_rate_pct": metrics.get("error_rate_pct")},
                    recommended_action="Inspect recent structured logs using X-Request-ID and /api/v1/admin/metrics.",
                )
            )
        elif p95 > 2000.0:
            subsystem_states["api"] = "degraded"
            findings.append(
                DiagnosticFinding(
                    subsystem="api",
                    severity="warning",
                    summary=f"Elevated API p95 latency ({p95}ms > 2000ms threshold).",
                    evidence={"latency_ms": metrics.get("latency_ms")},
                    recommended_action="Inspect slow top_routes and DB connection pool utilization.",
                )
            )
        else:
            subsystem_states["api"] = "healthy"

        # 4. Cloud AI providers
        provider_statuses = get_provider_registry().list_configuration_statuses()
        configured_providers = [p for p in provider_statuses if p.configured]
        if not configured_providers:
            subsystem_states["providers"] = "degraded"
            findings.append(
                DiagnosticFinding(
                    subsystem="providers",
                    severity="warning",
                    summary="No live Cloud AI provider API keys configured (Gemini/Groq).",
                    evidence={"providers": [p.slug for p in provider_statuses]},
                    recommended_action="Configure GEMINI_API_KEY and/or GROQ_API_KEY in environment secrets.",
                )
            )
        else:
            subsystem_states["providers"] = "healthy"

        # 5. Agent execution performance
        failing_agents = [
            m
            for m in agent_performance_manager.list_agent_metrics()
            if int(m["total_executions"]) >= 2 and float(m["failure_rate"]) >= 0.3
        ]
        if failing_agents:
            subsystem_states["agents"] = "degraded"
            for agent_metric in failing_agents:
                findings.append(
                    DiagnosticFinding(
                        subsystem="agents",
                        severity="warning",
                        summary=f"Agent '{agent_metric['agent_slug']}' failure rate is {agent_metric['failure_rate']}.",
                        evidence=agent_metric,
                        recommended_action="Review agent prompt/model assignment and generate a sandboxed improvement proposal.",
                    )
                )
        else:
            subsystem_states["agents"] = "healthy"

        # 6. Workflows & recovery incidents
        interrupted_tasks = [
            t
            for t in checkpoint_store.list_runtime_states()
            if t.get("execution_status") in ("failed", "interrupted")
        ]
        open_incidents = [
            inc for inc in recovery_engine.list_incidents(limit=100) if inc.status in ("detected", "escalated", "failed")
        ]
        if interrupted_tasks or open_incidents:
            subsystem_states["workflows"] = "degraded"
            findings.append(
                DiagnosticFinding(
                    subsystem="workflows",
                    severity="warning",
                    summary=(
                        f"Detected {len(interrupted_tasks)} failed/interrupted workflow(s) and "
                        f"{len(open_incidents)} unresolved recovery incident(s)."
                    ),
                    evidence={
                        "interrupted_task_ids": [str(t.get("task_id")) for t in interrupted_tasks[:10]],
                        "open_incident_ids": [i.incident_id for i in open_incidents[:10]],
                    },
                    recommended_action="Review workflow traces in Task Monitor and trigger safe retry/resume for recoverable items.",
                )
            )
        else:
            subsystem_states["workflows"] = "healthy"

        # 7. Tool execution errors
        tool_errors = [
            rec
            for rec in tool_manager.audit.get_history(limit=100)
            if rec.get("status") in ("failed", "timeout")
        ]
        if tool_errors:
            subsystem_states["tools"] = "degraded"
            findings.append(
                DiagnosticFinding(
                    subsystem="tools",
                    severity="warning",
                    summary=f"Detected {len(tool_errors)} recent tool execution failure/timeout event(s).",
                    evidence={"recent_tool_errors": [e.get("tool") or e.get("tool_name") for e in tool_errors[:10]]},
                    recommended_action="Inspect tool inputs, timeout budgets, and external domain connectivity.",
                    safe_auto_remediation="reset_tool_circuit_breakers",
                )
            )
        else:
            subsystem_states["tools"] = "healthy"

        overall: Literal["healthy", "degraded", "critical"] = "healthy"
        if any(f.severity == "critical" for f in findings):
            overall = "critical"
        elif findings:
            overall = "degraded"

        recommended = list(dict.fromkeys(f.recommended_action for f in findings))
        return SelfDiagnosticReport(
            overall_status=overall,
            subsystem_states=subsystem_states,
            findings=findings,
            recommended_actions=recommended,
        )

    async def apply_safe_remediation(self, action: str) -> dict[str, Any]:
        """Execute strictly bounded, non-destructive recovery actions (never modifies code, auth, or permissions)."""
        if action == "clear_local_cache":
            await local_cache.clear()
            return {"action": action, "executed": True, "result": local_cache.health_status()}
        if action == "reset_tool_circuit_breakers":
            if hasattr(tool_manager, "circuit_breaker") and hasattr(tool_manager.circuit_breaker, "reset"):
                tool_manager.circuit_breaker.reset()
            return {"action": action, "executed": True, "result": "Tool circuit breakers reset."}
        return {
            "action": action,
            "executed": False,
            "reason": "Action is either unsupported or disallowed under automated safety policy.",
        }


self_diagnostic_engine = SelfDiagnosticEngine()

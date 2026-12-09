"""Phase 11 Autonomous Intelligence, Self-Healing, Learning, Optimization & Security API endpoints."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user, require_roles
from app.database.session import get_db_session
from app.intelligence.agent_optimizer import (
    OptimizationExperimentRecord,
    TargetArea,
    agent_optimizer,
)
from app.intelligence.continuous_learning import (
    LearningInsightsSummary,
    LearningSignalRecord,
    SignalType,
    continuous_learning_engine,
)
from app.intelligence.diagnostic_agent import DiagnosticIncidentReport, diagnostic_reporter
from app.intelligence.memory_evolution import MemoryEvolutionReport, memory_evolution_engine
from app.intelligence.resource_optimizer import (
    ResourceIntelligenceSnapshot,
    ResourceLimitsConfig,
    resource_optimizer,
)
from app.intelligence.security_monitor import SecurityIncidentRecord, autonomous_security_monitor
from app.intelligence.self_healing import HealingEventRecord, HealingTarget, self_healing_engine
from app.intelligence.system_intelligence import SystemIntelligenceSnapshot, system_intelligence

router = APIRouter(prefix="/intelligence", tags=["Autonomous Intelligence"])


class HealActionRequest(BaseModel):
    target: HealingTarget
    task_id: str | None = None
    failed_provider: str | None = None
    agent_slug: str | None = None
    tool_name: str | None = None
    error_message: str = "Transient subsystem degradation"
    permission_denied: bool = False
    is_idempotent: bool = True
    autonomy_level: int | None = Field(default=None, ge=1, le=4)


class LearningSignalRequest(BaseModel):
    signal_type: SignalType
    component_name: str = Field(min_length=1, max_length=128)
    outcome: Literal["positive", "negative", "neutral", "observed"] = "observed"
    score: float = Field(default=0.5, ge=0.0, le=1.0)
    summary: str = Field(min_length=3, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)


class OptimizationCreateRequest(BaseModel):
    target_area: TargetArea
    target_component: str = Field(min_length=1, max_length=128)
    current_behavior: dict[str, Any]
    proposed_behavior: dict[str, Any]
    expected_benefit: str = Field(min_length=4, max_length=2000)
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    potential_risks: str = "Low risk; reversible configuration delta."
    evaluation_method: str = "isolated_benchmark"


class OptimizationDecisionRequest(BaseModel):
    approve: bool = True
    benchmark_metrics: dict[str, Any] = Field(default_factory=dict)


class StageIsolatedPatchRequest(BaseModel):
    title: str = Field(min_length=4, max_length=200)
    affected_file: str = Field(min_length=3, max_length=255)
    problem_description: str = Field(min_length=4, max_length=4000)
    proposed_modification: str = Field(min_length=4, max_length=4000)
    unified_diff: str = ""
    regression_test_code: str = "assert True, 'Isolated validation check'\n"
    autonomy_level: int | None = Field(default=None, ge=1, le=4)


class SecurityIncidentReportRequest(BaseModel):
    category: Literal[
        "repeated_auth_failures",
        "suspicious_api_usage",
        "unauthorized_tool_attempt",
        "unexpected_permission_change",
        "prompt_injection_attempt",
        "abnormal_agent_behavior",
        "unusual_resource_consumption",
        "suspicious_integration_response",
    ]
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    summary: str = Field(min_length=4, max_length=500)
    evidence: dict[str, Any] = Field(default_factory=dict)
    recommended_containment: str = "Review audit log and apply temporary_rate_throttle if needed."


class ContainmentRequest(BaseModel):
    containment_action: str = Field(min_length=3, max_length=64)


@router.get("/overview", response_model=SystemIntelligenceSnapshot, summary="Get autonomous system intelligence overview")
async def get_intelligence_overview(
    current_user=Depends(get_current_user),
) -> SystemIntelligenceSnapshot:
    """Return privacy-safe operational health, workflows, queues, agents, providers, tools & recommendations."""
    _ = current_user
    return await system_intelligence.capture_snapshot()


@router.get("/diagnostics", response_model=list[DiagnosticIncidentReport], summary="Get diagnostic root-cause reports")
async def get_diagnostic_reports(
    current_user=Depends(get_current_user),
) -> list[DiagnosticIncidentReport]:
    _ = current_user
    return await diagnostic_reporter.generate_reports()


@router.get("/healing/events", response_model=list[HealingEventRecord], summary="List self-healing events")
async def list_healing_events(
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[HealingEventRecord]:
    _ = current_user
    return self_healing_engine.list_events(limit=limit)


@router.post("/heal", response_model=HealingEventRecord, summary="Execute bounded self-healing recovery")
async def trigger_self_healing(
    payload: HealActionRequest,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin", "developer")),
    session: AsyncSession = Depends(get_db_session),
) -> HealingEventRecord:
    uid = str(current_user.id)
    if payload.target == "provider":
        return await self_healing_engine.heal_provider_failure(
            failed_provider=payload.failed_provider or "gemini",
            task_id=payload.task_id,
            user_id=uid,
            autonomy_level=payload.autonomy_level,
            session=session,
        )
    if payload.target == "agent":
        return await self_healing_engine.heal_agent_timeout(
            agent_slug=payload.agent_slug or "research",
            task_id=payload.task_id or "manual-task",
            is_idempotent=payload.is_idempotent,
            user_id=uid,
            autonomy_level=payload.autonomy_level,
            session=session,
        )
    if payload.target == "workflow":
        return await self_healing_engine.heal_interrupted_workflow(
            task_id=payload.task_id or "missing-task",
            user_id=uid,
            autonomy_level=payload.autonomy_level,
            session=session,
        )
    if payload.target == "database":
        return await self_healing_engine.heal_database_failure(
            user_id=uid,
            autonomy_level=payload.autonomy_level,
            session=session,
        )
    if payload.target == "runtime":
        return await self_healing_engine.heal_runtime_failure(
            user_id=uid,
            autonomy_level=payload.autonomy_level,
            session=session,
        )
    return await self_healing_engine.heal_tool_failure(
        tool_name=payload.tool_name or "web_search",
        error_message=payload.error_message,
        permission_denied=payload.permission_denied,
        task_id=payload.task_id,
        user_id=uid,
        autonomy_level=payload.autonomy_level,
        session=session,
    )


@router.get("/learning/insights", response_model=LearningInsightsSummary, summary="Get continuous learning insights")
async def get_learning_insights(
    current_user=Depends(get_current_user),
) -> LearningInsightsSummary:
    _ = current_user
    return await continuous_learning_engine.get_insights()


@router.get("/learning/signals", response_model=list[LearningSignalRecord], summary="List learning signals")
async def list_learning_signals(
    signal_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[LearningSignalRecord]:
    _ = current_user
    return continuous_learning_engine.list_signals(signal_type=signal_type, limit=limit)


@router.post("/learning/signals", response_model=LearningSignalRecord, status_code=status.HTTP_201_CREATED)
async def create_learning_signal(
    payload: LearningSignalRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> LearningSignalRecord:
    return await continuous_learning_engine.record_signal(
        signal_type=payload.signal_type,
        component_name=payload.component_name,
        outcome=payload.outcome,
        score=payload.score,
        summary=payload.summary,
        user_id=str(current_user.id),
        metadata=payload.metadata,
        session=session,
    )


@router.get("/optimizations", response_model=list[OptimizationExperimentRecord], summary="List optimization experiments")
async def list_optimizations(
    target_area: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[OptimizationExperimentRecord]:
    _ = current_user
    return agent_optimizer.list_experiments(target_area=target_area, limit=limit)


@router.post("/optimizations", response_model=OptimizationExperimentRecord, status_code=status.HTTP_201_CREATED)
async def create_optimization(
    payload: OptimizationCreateRequest,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin", "developer")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationExperimentRecord:
    return await agent_optimizer.create_experiment(
        target_area=payload.target_area,
        target_component=payload.target_component,
        current_behavior=payload.current_behavior,
        proposed_behavior=payload.proposed_behavior,
        expected_benefit=payload.expected_benefit,
        supporting_evidence=payload.supporting_evidence,
        potential_risks=payload.potential_risks,
        evaluation_method=payload.evaluation_method,
        user_id=str(current_user.id),
        session=session,
    )


@router.post("/optimizations/{experiment_id}/decide", response_model=OptimizationExperimentRecord)
async def decide_optimization(
    experiment_id: str,
    payload: OptimizationDecisionRequest,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationExperimentRecord:
    return await agent_optimizer.evaluate_and_approve(
        experiment_id,
        approve=payload.approve,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "member"),
        benchmark_metrics=payload.benchmark_metrics,
        session=session,
    )


@router.post("/optimizations/{experiment_id}/rollback", response_model=OptimizationExperimentRecord)
async def rollback_optimization(
    experiment_id: str,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationExperimentRecord:
    return await agent_optimizer.rollback_experiment(
        experiment_id,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "member"),
        session=session,
    )


@router.post("/patches/stage-isolated", summary="Stage patch in isolated sandbox branch awaiting human approval")
async def stage_isolated_patch(
    payload: StageIsolatedPatchRequest,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    proposal, branch_info = await agent_optimizer.stage_isolated_branch_patch(
        title=payload.title,
        affected_file=payload.affected_file,
        problem_description=payload.problem_description,
        proposed_modification=payload.proposed_modification,
        unified_diff=payload.unified_diff,
        regression_test_code=payload.regression_test_code,
        user_id=str(current_user.id),
        autonomy_level=payload.autonomy_level,
        session=session,
    )
    return {
        "proposal": proposal.model_dump(),
        "branch": branch_info,
    }


@router.get("/memory/maintenance", response_model=MemoryEvolutionReport, summary="Inspect user memory health & maintenance advice")
async def get_memory_maintenance(
    stale_days: int = Query(default=30, ge=1, le=365),
    current_user=Depends(get_current_user),
) -> MemoryEvolutionReport:
    return memory_evolution_engine.analyze_user_memories(
        user_id=str(current_user.id),
        stale_days=stale_days,
    )


@router.get("/security/incidents", response_model=list[SecurityIncidentRecord], summary="List autonomous security incidents (admin only)")
async def list_security_incidents(
    severity: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
) -> list[SecurityIncidentRecord]:
    _ = current_user
    return autonomous_security_monitor.list_incidents(severity=severity, limit=limit)


@router.post("/security/incidents", response_model=SecurityIncidentRecord, status_code=status.HTTP_201_CREATED)
async def report_security_incident(
    payload: SecurityIncidentReportRequest,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> SecurityIncidentRecord:
    return await autonomous_security_monitor.report_incident(
        category=payload.category,
        severity=payload.severity,
        summary=payload.summary,
        actor_user_id=str(current_user.id),
        evidence=payload.evidence,
        recommended_containment=payload.recommended_containment,
        session=session,
    )


@router.post("/security/incidents/{incident_id}/contain", response_model=SecurityIncidentRecord)
async def contain_security_incident(
    incident_id: str,
    payload: ContainmentRequest,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> SecurityIncidentRecord:
    return await autonomous_security_monitor.apply_containment(
        incident_id,
        containment_action=payload.containment_action,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "member"),
        session=session,
    )


@router.get("/resources", response_model=ResourceIntelligenceSnapshot, summary="Get cost and resource optimization telemetry")
async def get_resource_intelligence(
    current_user=Depends(get_current_user),
) -> ResourceIntelligenceSnapshot:
    _ = current_user
    return await resource_optimizer.analyze()


@router.get("/resources/limits", response_model=ResourceLimitsConfig, summary="Get configured resource limits")
async def get_resource_limits(
    current_user=Depends(get_current_user),
) -> ResourceLimitsConfig:
    _ = current_user
    return resource_optimizer.get_limits()


@router.patch("/resources/limits", response_model=ResourceLimitsConfig, summary="Update resource limits (admin only)")
async def update_resource_limits(
    payload: ResourceLimitsConfig,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
) -> ResourceLimitsConfig:
    _ = current_user
    return resource_optimizer.update_limits(payload)

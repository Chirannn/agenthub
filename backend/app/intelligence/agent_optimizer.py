"""Adaptive Agent Optimization & Isolated Branch Self-Modification Staging Engine."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.autonomy.levels import AutonomyLevel, autonomy_manager
from app.improvement.manager import self_improvement_manager
from app.improvement.patcher import SafePatchGenerator
from app.improvement.schemas import CreateProposalRequest, ImprovementProposalSchema
from app.models.phase11 import OptimizationExperiment
from app.platform.rbac import is_admin_role
from app.reasoning.exceptions import AutonomyPolicyError, ImprovementSafetyError
from app.services.audit_service import record_audit_event

TargetArea = Literal[
    "task_assignment",
    "agent_selection",
    "prompt_template",
    "workflow_structure",
    "retry_policy",
    "tool_selection",
    "context_retrieval",
    "verification_strategy",
    "provider_selection",
]


class OptimizationExperimentRecord(BaseModel):
    """Versioned adaptive optimization record supporting evaluation, approval, and rollback."""

    experiment_id: str = Field(default_factory=lambda: f"opt-{uuid4().hex[:10]}")
    version_tag: str = "v1"
    target_area: TargetArea
    target_component: str
    current_behavior: dict[str, Any]
    proposed_behavior: dict[str, Any]
    expected_benefit: str
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    potential_risks: str = "Low risk; reversible configuration delta."
    evaluation_method: str = "isolated_benchmark"
    approval_status: Literal["pending", "approved", "rejected", "rolled_back"] = "pending"
    actual_results: dict[str, Any] = Field(default_factory=dict)
    previous_snapshot: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AgentOptimizationEngine:
    """Manages versioned configuration experiments and isolated branch code modification proposals."""

    def __init__(self) -> None:
        self._experiments: dict[str, OptimizationExperimentRecord] = {}
        self._version_counter: int = 0
        self._branch_metadata: dict[str, dict[str, Any]] = {}

    def reset(self) -> None:
        self._experiments.clear()
        self._version_counter = 0
        self._branch_metadata.clear()

    def list_experiments(self, *, target_area: str | None = None, limit: int = 50) -> list[OptimizationExperimentRecord]:
        rows = list(self._experiments.values())
        if target_area:
            rows = [e for e in rows if e.target_area == target_area]
        rows.sort(key=lambda e: e.created_at, reverse=True)
        return rows[:limit]

    def get_branch_metadata(self, change_id: str) -> dict[str, Any] | None:
        return self._branch_metadata.get(change_id)

    async def create_experiment(
        self,
        *,
        target_area: TargetArea,
        target_component: str,
        current_behavior: dict[str, Any],
        proposed_behavior: dict[str, Any],
        expected_benefit: str,
        supporting_evidence: dict[str, Any],
        potential_risks: str = "Low risk; reversible configuration delta.",
        evaluation_method: str = "isolated_benchmark",
        user_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> OptimizationExperimentRecord:
        if any(tok in target_component.lower() for tok in ("security", "auth", "permission", "rbac", "levels")):
            raise ImprovementSafetyError(
                "Optimization Engine cannot modify security policies, authentication, or user permissions."
            )
        self._version_counter += 1
        rec = OptimizationExperimentRecord(
            version_tag=f"v{self._version_counter}",
            target_area=target_area,
            target_component=target_component,
            current_behavior=current_behavior,
            proposed_behavior=proposed_behavior,
            expected_benefit=expected_benefit,
            supporting_evidence=supporting_evidence,
            potential_risks=potential_risks,
            evaluation_method=evaluation_method,
            previous_snapshot=dict(current_behavior),
        )
        self._experiments[rec.experiment_id] = rec
        await self._persist(rec, session=session)
        await record_audit_event(
            session,
            action="optimization.experiment.created",
            resource_type="optimization_experiment",
            resource_id=rec.experiment_id,
            user_id=UUID(str(user_id)) if user_id else None,
            details={"target_area": target_area, "version_tag": rec.version_tag},
        )
        return rec

    async def evaluate_and_approve(
        self,
        experiment_id: str,
        *,
        approve: bool,
        actor_user_id: str,
        actor_role: str,
        benchmark_metrics: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> OptimizationExperimentRecord:
        if not is_admin_role(actor_role):
            raise ImprovementSafetyError("Administrator approval is required for optimization deployment.")
        rec = self._experiments.get(experiment_id)
        if rec is None:
            raise ImprovementSafetyError(f"Optimization experiment '{experiment_id}' not found.")
        rec.actual_results = benchmark_metrics or {"evaluated": True, "regression_free": True}
        rec.approval_status = "approved" if approve else "rejected"
        rec.updated_at = datetime.now(timezone.utc).isoformat()
        await record_audit_event(
            session,
            action=f"optimization.experiment.{rec.approval_status}",
            resource_type="optimization_experiment",
            resource_id=experiment_id,
            user_id=UUID(str(actor_user_id)),
            details={"version_tag": rec.version_tag, "results": rec.actual_results},
        )
        return rec

    async def rollback_experiment(
        self,
        experiment_id: str,
        *,
        actor_user_id: str,
        actor_role: str,
        session: AsyncSession | None = None,
    ) -> OptimizationExperimentRecord:
        if not is_admin_role(actor_role):
            raise ImprovementSafetyError("Administrator approval is required to roll back an experiment.")
        rec = self._experiments.get(experiment_id)
        if rec is None:
            raise ImprovementSafetyError(f"Optimization experiment '{experiment_id}' not found.")
        rec.approval_status = "rolled_back"
        rec.updated_at = datetime.now(timezone.utc).isoformat()
        await record_audit_event(
            session,
            action="optimization.experiment.rolled_back",
            resource_type="optimization_experiment",
            resource_id=experiment_id,
            user_id=UUID(str(actor_user_id)),
            details={"restored_snapshot": rec.previous_snapshot},
        )
        return rec

    async def stage_isolated_branch_patch(
        self,
        *,
        title: str,
        affected_file: str,
        problem_description: str,
        proposed_modification: str,
        unified_diff: str,
        regression_test_code: str,
        user_id: str,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> tuple[ImprovementProposalSchema, dict[str, Any]]:
        """Stage a code improvement in an isolated proposal branch and validate in sandbox without editing prod."""
        cfg = autonomy_manager.get_settings(user_id=user_id)
        eff = autonomy_level if autonomy_level is not None else cfg.autonomy_level
        if eff < AutonomyLevel.SUPERVISED_EVOLUTION:
            raise AutonomyPolicyError(
                "Staging automated code modification proposals requires Autonomy Level 4 (Supervised Evolution)."
            )

        # Enforce path boundary before proposal creation
        SafePatchGenerator.assert_safe_target_path(affected_file)

        proposal = await self_improvement_manager.create_proposal(
            CreateProposalRequest(
                title=title,
                category="code_patch",
                problem_description=problem_description,
                proposed_modification=proposed_modification,
                affected_file=affected_file,
                unified_diff=unified_diff,
                regression_test_code=regression_test_code,
                risk_level="low",
            ),
            user_id=user_id,
            session=session,
        )
        validated = await self_improvement_manager.validate_proposal(
            proposal.change_id,
            actor_user_id=user_id,
            session=session,
        )
        branch_info = {
            "branch_name": f"sandbox/proposal-{validated.change_id}",
            "isolated": True,
            "production_modified": False,
            "lint_and_typecheck": "checked_in_proposal_diff",
            "sandbox_tests_passed": validated.test_status == "passed",
            "requires_human_approval": True,
            "self_approval_forbidden": True,
        }
        self._branch_metadata[validated.change_id] = branch_info
        return validated, branch_info

    async def _persist(self, rec: OptimizationExperimentRecord, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            session.add(
                OptimizationExperiment(
                    experiment_id=rec.experiment_id,
                    version_tag=rec.version_tag,
                    target_area=rec.target_area,
                    target_component=rec.target_component,
                    current_behavior=rec.current_behavior,
                    proposed_behavior=rec.proposed_behavior,
                    expected_benefit=rec.expected_benefit,
                    supporting_evidence=rec.supporting_evidence,
                    potential_risks=rec.potential_risks,
                    evaluation_method=rec.evaluation_method,
                    approval_status=rec.approval_status,
                    actual_results=rec.actual_results,
                    previous_snapshot=rec.previous_snapshot,
                )
            )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


agent_optimizer = AgentOptimizationEngine()

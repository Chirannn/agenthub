"""Self-Evaluation Engine scoring tasks and subtasks with configurable criteria."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase7 import TaskEvaluation
from app.reasoning.confidence import ConfidenceScorer
from app.reasoning.critic import ReasoningCritic
from app.reasoning.schemas import EvaluationCriteriaWeights, EvaluationResult


class SelfEvaluationEngine:
    """Evaluates task and subtask outputs and stores auditable evaluation records."""

    def __init__(self, weights: EvaluationCriteriaWeights | None = None) -> None:
        self.scorer = ConfidenceScorer(weights=weights)
        self.critic = ReasoningCritic()
        self._evaluations: dict[str, EvaluationResult] = {}

    def reset(self) -> None:
        self._evaluations.clear()

    async def evaluate(
        self,
        *,
        task_id: str,
        objective: str,
        output_text: str,
        requirements: list[str] | None = None,
        subtasks: list[dict[str, Any]] | None = None,
        verification_result: dict[str, Any] | None = None,
        reference_sources: list[dict[str, Any]] | None = None,
        tool_failures: int = 0,
        subtask_step_id: str | None = None,
        user_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> EvaluationResult:
        reqs = list(requirements or ([objective] if objective else []))
        subs = list(subtasks or [])
        completed_subtasks = sum(1 for s in subs if s.get("status") == "completed")
        failed_subtasks = sum(1 for s in subs if s.get("status") in ("failed", "blocked"))

        critique = self.critic.critique(
            objective=objective,
            requirements=reqs,
            output_text=output_text,
            subtasks=subs,
            verification_result=verification_result,
            reference_sources=reference_sources,
        )

        criteria_scores, quality_score, confidence_score = self.scorer.score(
            objective=objective,
            requirements=reqs,
            output_text=output_text,
            completed_subtasks=completed_subtasks,
            failed_subtasks=failed_subtasks,
            verification_result=verification_result,
            critique=critique,
            tool_failures=tool_failures,
            sources_count=len(reference_sources or []),
        )

        passed_criteria = [k for k, v in criteria_scores.items() if v >= 0.7]
        failed_criteria = [k for k, v in criteria_scores.items() if v < 0.5]

        ver_status = (verification_result or {}).get("verification_status", "PASS")
        if ver_status == "FAIL" or quality_score < 0.45 or not output_text.strip():
            eval_status = "FAIL"
        elif critique.contradictions or critique.incomplete_items or quality_score < 0.65:
            eval_status = "NEEDS_REVISION"
        elif critique.unverified_claims or critique.missing_requirements or ver_status == "PASS_WITH_WARNINGS":
            eval_status = "PASS_WITH_WARNINGS"
        else:
            eval_status = "PASS"

        recommendations: list[str] = []
        if critique.incomplete_items:
            recommendations.append("Complete or recover failed/pending subtasks.")
        if critique.contradictions:
            recommendations.append("Resolve contradictions flagged by verification.")
        if critique.missing_requirements:
            recommendations.append("Address missing requirement coverage in output.")
        if critique.unverified_claims:
            recommendations.append("Remove or verify uncited external URLs.")

        evidence_summary = [
            f"Completed subtasks: {completed_subtasks}/{len(subs) if subs else 1}",
            f"Verification status: {ver_status}",
            f"Weighted quality score: {quality_score}",
        ]
        if tool_failures:
            evidence_summary.append(f"Tool failures observed: {tool_failures}")

        result = EvaluationResult(
            task_id=task_id,
            subtask_step_id=subtask_step_id,
            user_id=user_id,
            evaluation_status=eval_status,
            quality_score=quality_score,
            confidence_score=confidence_score,
            criteria_scores=criteria_scores,
            passed_criteria=passed_criteria,
            failed_criteria=failed_criteria,
            missing_requirements=critique.missing_requirements,
            recommended_actions=recommendations,
            evidence_summary=evidence_summary,
        )
        self._evaluations[result.evaluation_id] = result
        await self._persist(result, session=session)
        return result

    def list_evaluations(
        self,
        *,
        user_id: str | None = None,
        task_id: str | None = None,
        limit: int = 50,
    ) -> list[EvaluationResult]:
        items = list(self._evaluations.values())
        if user_id is not None:
            items = [e for e in items if e.user_id is None or str(e.user_id) == str(user_id)]
        if task_id is not None:
            items = [e for e in items if e.task_id == task_id]
        items.sort(key=lambda e: e.created_at, reverse=True)
        return items[:limit]

    def get_evaluation(self, evaluation_id: str, *, user_id: str | None = None) -> EvaluationResult | None:
        item = self._evaluations.get(evaluation_id)
        if item is None:
            return None
        if user_id is not None and item.user_id is not None and str(item.user_id) != str(user_id):
            return None
        return item

    async def _persist(self, result: EvaluationResult, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            task_uuid = None
            try:
                task_uuid = UUID(result.task_id)
            except ValueError:
                task_uuid = None
            user_uuid = None
            if result.user_id:
                try:
                    user_uuid = UUID(str(result.user_id))
                except ValueError:
                    user_uuid = None

            stmt = select(TaskEvaluation).where(TaskEvaluation.evaluation_id == result.evaluation_id)
            existing = (await session.execute(stmt)).scalar_one_or_none()
            if existing is None:
                row = TaskEvaluation(
                    evaluation_id=result.evaluation_id,
                    task_id=task_uuid,
                    task_ref=result.task_id,
                    user_id=user_uuid,
                    subtask_step_id=result.subtask_step_id,
                    evaluation_status=result.evaluation_status,
                    quality_score=result.quality_score,
                    confidence_score=result.confidence_score,
                    criteria_scores=result.criteria_scores,
                    passed_criteria=result.passed_criteria,
                    failed_criteria=result.failed_criteria,
                    missing_requirements=result.missing_requirements,
                    recommended_actions=result.recommended_actions,
                    evidence_summary=result.evidence_summary,
                    revision_triggered=result.evaluation_status in ("FAIL", "NEEDS_REVISION"),
                )
                session.add(row)
                await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


self_evaluation_engine = SelfEvaluationEngine()

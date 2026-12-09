"""Bounded Reflection Cycle deciding whether targeted revision is warranted."""

from typing import Any

from app.reasoning.schemas import CritiqueReport, EvaluationResult, ReflectionOutput


class ReflectionEngine:
    """Reviews evaluation & critique to decide bounded revisions without endless loops."""

    def reflect(
        self,
        *,
        evaluation: EvaluationResult,
        critique: CritiqueReport,
        subtasks: list[dict[str, Any]] | None = None,
        retry_count: int = 0,
        max_retries: int = 2,
    ) -> ReflectionOutput:
        # Never revise an acceptable result without concrete defects
        if evaluation.evaluation_status in ("PASS", "PASS_WITH_WARNINGS") and not critique.has_issues:
            return ReflectionOutput(
                should_revise=False,
                revision_reason=None,
                recommended_fixes=[],
                target_agents=[],
                acceptable_as_is=True,
            )

        # Enforce bounded retries
        if retry_count >= max_retries:
            return ReflectionOutput(
                should_revise=False,
                revision_reason="Maximum bounded revision limit reached.",
                recommended_fixes=evaluation.recommended_actions,
                target_agents=[],
                acceptable_as_is=evaluation.evaluation_status == "PASS_WITH_WARNINGS",
            )

        fixes = list(
            dict.fromkeys(
                [
                    *critique.contradictions,
                    *critique.incomplete_items,
                    *critique.missing_requirements,
                    *evaluation.recommended_actions,
                ]
            )
        )
        target_agents = [
            str(s.get("assigned_agent"))
            for s in (subtasks or [])
            if s.get("status") in ("failed", "blocked") and s.get("assigned_agent")
        ]
        if not target_agents and subtasks:
            target_agents = [str(subtasks[-1].get("assigned_agent", "writing"))]

        should_revise = evaluation.evaluation_status in ("FAIL", "NEEDS_REVISION") or bool(
            critique.contradictions or critique.incomplete_items
        )
        return ReflectionOutput(
            should_revise=should_revise,
            revision_reason=fixes[0] if (should_revise and fixes) else None,
            recommended_fixes=fixes[:5],
            target_agents=list(dict.fromkeys(target_agents)),
            acceptable_as_is=not should_revise,
        )

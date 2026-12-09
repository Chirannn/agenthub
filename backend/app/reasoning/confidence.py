"""Configurable, evidence-based quality and confidence scoring."""

from typing import Any

from app.reasoning.schemas import CritiqueReport, EvaluationCriteriaWeights


class ConfidenceScorer:
    """Computes transparent criterion scores without treating confidence as proof."""

    def __init__(self, weights: EvaluationCriteriaWeights | None = None) -> None:
        self.weights = weights or EvaluationCriteriaWeights()

    def score(
        self,
        *,
        objective: str,
        requirements: list[str],
        output_text: str,
        completed_subtasks: int,
        failed_subtasks: int,
        verification_result: dict[str, Any] | None,
        critique: CritiqueReport,
        tool_failures: int = 0,
        sources_count: int = 0,
    ) -> tuple[dict[str, float], float, float]:
        """Return (criteria_scores, weighted_quality_score, calibrated_confidence_score)."""
        total_steps = max(1, completed_subtasks + failed_subtasks)
        non_empty = bool(output_text.strip())

        # Correctness: penalized by verification failures, failed checks, or contradictions
        ver_status = (verification_result or {}).get("verification_status", "PASS")
        failed_checks = list((verification_result or {}).get("failed_checks", []))
        correctness = 1.0 if non_empty else 0.0
        if ver_status == "FAIL":
            correctness *= 0.25
        elif ver_status in ("PASS_WITH_WARNINGS", "NEEDS_REVIEW"):
            correctness *= 0.78
        correctness = max(0.0, correctness - 0.15 * len(critique.contradictions) - 0.10 * len(failed_checks))

        # Completeness: ratio of completed subtasks and absence of incomplete items
        completeness = completed_subtasks / total_steps if (completed_subtasks + failed_subtasks) > 0 else (1.0 if non_empty else 0.0)
        completeness = max(0.0, completeness - 0.15 * len(critique.incomplete_items))

        # Relevance: keyword overlap between objective/requirements and output
        obj_tokens = {w for w in objective.lower().split() if len(w) > 3}
        out_lower = output_text.lower()
        if obj_tokens and non_empty:
            overlap = sum(1 for tok in obj_tokens if tok in out_lower) / len(obj_tokens)
            relevance = min(1.0, 0.45 + overlap * 0.55)
        else:
            relevance = 0.5 if non_empty else 0.0

        # Consistency: penalized by contradictions or unverified claims
        consistency = max(
            0.0,
            1.0 - 0.25 * len(critique.contradictions) - 0.15 * len(critique.unverified_claims),
        )

        # Requirement coverage
        if requirements:
            missing_count = len(critique.missing_requirements)
            requirement_coverage = max(0.0, 1.0 - (missing_count / max(1, len(requirements))))
        else:
            requirement_coverage = 1.0 if non_empty else 0.0

        # Source reliability
        if critique.unverified_claims:
            source_reliability = max(0.2, 0.7 - 0.2 * len(critique.unverified_claims))
        elif sources_count > 0:
            source_reliability = 0.95
        else:
            source_reliability = 0.75 if non_empty else 0.0

        # Tool execution success
        tool_execution_success = max(0.0, 1.0 - 0.25 * tool_failures) if non_empty else 0.0

        # Output quality (structure & substance)
        length = len(output_text.strip())
        if length == 0:
            output_quality = 0.0
        elif length < 30:
            output_quality = 0.55
        else:
            output_quality = 0.9

        criteria_scores = {
            "correctness": round(correctness, 3),
            "completeness": round(completeness, 3),
            "relevance": round(relevance, 3),
            "consistency": round(consistency, 3),
            "requirement_coverage": round(requirement_coverage, 3),
            "source_reliability": round(source_reliability, 3),
            "tool_execution_success": round(tool_execution_success, 3),
            "output_quality": round(output_quality, 3),
        }

        w = self.weights
        total_weight = (
            w.correctness
            + w.completeness
            + w.relevance
            + w.consistency
            + w.requirement_coverage
            + w.source_reliability
            + w.tool_execution_success
            + w.output_quality
        ) or 1.0

        quality = sum(criteria_scores[k] * getattr(w, k) for k in criteria_scores) / total_weight
        quality = round(min(1.0, max(0.0, quality)), 3)

        # Calibrated confidence is bounded by evidence (never 1.0 without strong verification & zero issues)
        evidence_factor = 0.95 if verification_result and ver_status == "PASS" and not critique.has_issues else 0.80
        if failed_subtasks > 0 or ver_status == "FAIL":
            evidence_factor = min(evidence_factor, 0.55)
        confidence = round(min(0.97, max(0.05, quality * evidence_factor)), 3)

        return criteria_scores, quality, confidence

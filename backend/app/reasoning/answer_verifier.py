"""Dedicated Answer Quality & Independent Verification Engine for Phase 13."""

import ast
from dataclasses import dataclass, field
import re
from typing import Any

from app.nlp.quality import ResponseQualityEvaluator
from app.reasoning.computation import ComputationResult


@dataclass(slots=True)
class AnswerVerificationReport:
    """Structured verification report for a generated answer."""

    passed: bool
    quality_score: float
    checks_passed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    math_verified: bool | None = None
    missing_sub_questions: list[str] = field(default_factory=list)
    provenance_summary: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "quality_score": round(self.quality_score, 3),
            "checks_passed": self.checks_passed,
            "warnings": self.warnings,
            "failures": self.failures,
            "math_verified": self.math_verified,
            "missing_sub_questions": self.missing_sub_questions,
            "provenance_summary": self.provenance_summary,
        }


class AnswerQualityVerifier:
    """Validates answer completeness, math accuracy, constraints, provenance, and CoT safety."""

    @staticmethod
    def split_sub_questions(prompt: str) -> list[str]:
        """Extract distinct questions or instructions from a multi-part user prompt."""
        # Split on '?' or numbered items / newlines when multiple parts exist
        parts = [p.strip() for p in re.split(r"(?<=[.?])\s+|\n+", prompt.strip()) if p.strip()]
        return [p for p in parts if len(p) >= 6]

    def verify(
        self,
        *,
        user_prompt: str,
        answer_text: str,
        strategy: str | None = None,
        constraints: list[str] | None = None,
        negations: list[str] | None = None,
        expected_format: str | None = None,
        computation: ComputationResult | None = None,
        provenance_items: list[dict[str, Any]] | None = None,
        search_results: list[dict[str, Any]] | None = None,
    ) -> AnswerVerificationReport:
        """Independently verify answer quality without merely echoing the generator."""
        base_eval = ResponseQualityEvaluator().evaluate(
            user_prompt=user_prompt,
            response_text=answer_text,
            constraints=constraints,
            negations=negations,
            expected_format=expected_format,
        )
        checks = list(base_eval.checks)
        warnings = list(base_eval.warnings)
        failures = list(base_eval.failures)

        # 1. Deterministic mathematical verification
        math_verified: bool | None = None
        if computation and computation.handled and computation.exact_values:
            lower_ans = answer_text.lower()
            matched_any = any(val.lower() in lower_ans for val in computation.exact_values)
            if matched_any:
                math_verified = True
                checks.append("math_result_matches_deterministic_computation")
            else:
                math_verified = False
                warnings.append(
                    f"Answer did not explicitly include deterministic computed value(s): {computation.exact_values}."
                )

        # 2. Multi-question completeness check
        missing_subs: list[str] = []
        sub_qs = self.split_sub_questions(user_prompt)
        if len(sub_qs) >= 2:
            ans_words = set(re.findall(r"[a-z0-9]{4,}", answer_text.lower()))
            for sq in sub_qs:
                q_words = {w for w in re.findall(r"[a-z0-9]{4,}", sq.lower()) if w not in ("what", "when", "where", "which", "explain", "compare", "tell", "give", "solve", "these", "this", "that", "with", "from")}
                if q_words and not (q_words & ans_words):
                    missing_subs.append(sq)
            if missing_subs:
                warnings.append(f"{len(missing_subs)} sub-question(s) may not be fully addressed.")
            else:
                checks.append("multi_part_questions_addressed")

        # 3. Code syntax verification for Python blocks
        if strategy == "programming":
            py_blocks = re.findall(r"```python\s*([\s\S]*?)```", answer_text, flags=re.IGNORECASE)
            if py_blocks:
                syntax_ok = True
                for blk in py_blocks:
                    try:
                        ast.parse(blk)
                    except SyntaxError as exc:
                        syntax_ok = False
                        warnings.append(f"Generated Python block has syntax error at line {exc.lineno}: {exc.msg}")
                if syntax_ok:
                    checks.append("python_code_ast_valid")

        # 4. Citation / URL grounding check when research sources were retrieved
        if search_results is not None:
            allowed_urls = {str(r.get("url") or "").rstrip("/") for r in search_results if r.get("url")}
            cited_urls = {u.rstrip(".,)") for u in re.findall(r"https?://[^\s)\]>]+", answer_text)}
            unverified_urls = [u for u in cited_urls if u.rstrip("/") not in allowed_urls]
            if unverified_urls and allowed_urls:
                warnings.append(f"{len(unverified_urls)} URL(s) in response were not present in retrieved sources.")
            elif cited_urls and allowed_urls:
                checks.append("citations_grounded_in_retrieved_sources")

        # 5. Provenance accounting
        prov_counts: dict[str, int] = {}
        for item in provenance_items or []:
            kind = str(item.get("source_type") or "model_knowledge")
            prov_counts[kind] = prov_counts.get(kind, 0) + 1
        if prov_counts:
            checks.append("source_provenance_tracked")

        # 4. Compute calibrated quality score
        score = base_eval.score
        if math_verified is False:
            score -= 0.2
        if missing_subs:
            score -= 0.1 * len(missing_subs)
        score = max(0.0, min(1.0, score))

        return AnswerVerificationReport(
            passed=len(failures) == 0,
            quality_score=score,
            checks_passed=checks,
            warnings=warnings,
            failures=failures,
            math_verified=math_verified,
            missing_sub_questions=missing_subs,
            provenance_summary=prov_counts,
        )


answer_verifier = AnswerQualityVerifier()

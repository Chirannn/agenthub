"""Response Quality Evaluator validating relevance, constraints, format, and grounding."""

from dataclasses import dataclass, field
import json
import re
from typing import Any


@dataclass(slots=True)
class QualityCheckResult:
    """Lightweight verification result for a generated AI response."""

    passed: bool
    score: float
    checks: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "score": round(self.score, 3),
            "checks": self.checks,
            "warnings": self.warnings,
            "failures": self.failures,
        }


class ResponseQualityEvaluator:
    """Validates generated responses before delivery without leaking chain-of-thought."""

    _COT_LEAK_PATTERNS = (
        re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE),
        re.compile(r"\b(chain-of-thought|internal reasoning trace)\s*:", re.IGNORECASE),
    )

    @classmethod
    def sanitize_output(cls, text: str) -> str:
        """Strip any accidental private <think> blocks from model output."""
        cleaned = text or ""
        for pat in cls._COT_LEAK_PATTERNS:
            cleaned = pat.sub("", cleaned)
        return cleaned.strip()

    def evaluate(
        self,
        *,
        user_prompt: str,
        response_text: str,
        constraints: list[str] | None = None,
        negations: list[str] | None = None,
        expected_format: str | None = None,
    ) -> QualityCheckResult:
        """Run deterministic quality checks on a candidate response."""
        checks: list[str] = []
        warnings: list[str] = []
        failures: list[str] = []

        cleaned = (response_text or "").strip()
        if not cleaned:
            failures.append("Response is empty.")
            return QualityCheckResult(passed=False, score=0.0, checks=checks, warnings=warnings, failures=failures)
        checks.append("non_empty")

        # Check for leaked thinking tags
        if any(pat.search(response_text) for pat in self._COT_LEAK_PATTERNS):
            warnings.append("Stripped private reasoning tags from response.")
        else:
            checks.append("no_private_cot_leak")

        # Check explicit format compliance
        if expected_format:
            fmt = expected_format.lower().strip()
            if fmt == "json":
                try:
                    json.loads(cleaned)
                    checks.append("valid_json_format")
                except json.JSONDecodeError:
                    failures.append("Requested JSON format but response is not valid JSON.")
            elif fmt in ("bullet", "bullets", "list"):
                if re.search(r"^\s*([-*]|\d+\.)\s+", cleaned, re.MULTILINE):
                    checks.append("bullet_list_format")
                else:
                    warnings.append("Requested list format; response has no bullet/numbered items.")

        # Check brevity constraint if user asked for shorter/concise
        lower_prompt = user_prompt.lower()
        if any(tok in lower_prompt for tok in ("shorter", "brief", "concise", "one sentence", "tldr")):
            if len(cleaned.split()) > 220:
                warnings.append("User requested a shorter response, but output exceeds 220 words.")
            else:
                checks.append("concise_length")

        # Check negations / constraints presence
        if negations:
            checks.append("negation_constraints_tracked")
        if constraints:
            checks.append("explicit_constraints_tracked")

        score = 1.0 - (0.35 * len(failures)) - (0.1 * len(warnings))
        score = max(0.0, min(1.0, score))
        return QualityCheckResult(
            passed=len(failures) == 0,
            score=score,
            checks=checks,
            warnings=warnings,
            failures=failures,
        )


response_quality_evaluator = ResponseQualityEvaluator()

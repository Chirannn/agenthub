"""Reasoning Critic inspecting outputs for contradictions, gaps, and unverified claims."""

import re
from typing import Any

from app.reasoning.schemas import CritiqueReport


class ReasoningCritic:
    """Deterministic critic identifying output defects before finalization."""

    def critique(
        self,
        *,
        objective: str,
        requirements: list[str],
        output_text: str,
        subtasks: list[dict[str, Any]] | None = None,
        verification_result: dict[str, Any] | None = None,
        reference_sources: list[dict[str, Any]] | None = None,
    ) -> CritiqueReport:
        contradictions: list[str] = []
        incomplete_items: list[str] = []
        unverified_claims: list[str] = []
        missing_requirements: list[str] = []

        cleaned = output_text.strip()
        if not cleaned:
            incomplete_items.append("Produced output is empty.")

        # Check subtask completion coverage
        for sub in subtasks or []:
            status = sub.get("status")
            if status in ("failed", "blocked"):
                incomplete_items.append(
                    f"Subtask '{sub.get('title', sub.get('step_id'))}' ended with status '{status}'."
                )
            elif status == "pending":
                incomplete_items.append(
                    f"Subtask '{sub.get('title', sub.get('step_id'))}' was not executed."
                )

        # Cross-check verification result for contradictions
        ver = verification_result or {}
        ver_status = ver.get("verification_status")
        if ver_status == "FAIL":
            for check in ver.get("failed_checks", []):
                contradictions.append(f"Verification failure: {check}")
        if ver.get("deterministic_checks", {}).get("unverified_urls"):
            for url in ver["deterministic_checks"]["unverified_urls"]:
                unverified_claims.append(f"Unverified URL cited in output: {url}")

        # Check URLs when reference_sources is explicitly supplied
        if reference_sources is not None and cleaned:
            ref_urls = {str(s.get("url", "")).strip() for s in reference_sources if s.get("url")}
            cited = set(re.findall(r"https?://[^\s\"'\]\)]+", cleaned))
            if ref_urls:
                for u in sorted(cited - ref_urls):
                    msg = f"Unverified URL cited in output: {u}"
                    if msg not in unverified_claims:
                        unverified_claims.append(msg)

        # Detect naive contradiction between failure notes and success claims
        lower = cleaned.lower()
        if ver_status == "FAIL" and ("successfully completed all" in lower or "100% verified" in lower):
            contradictions.append("Output claims complete success despite failed verification checks.")

        # Check requirement coverage using key terms
        for req in requirements:
            req_tokens = [t for t in re.findall(r"[a-z0-9_]{4,}", req.lower()) if t not in {"this", "that", "with", "from", "should"}]
            if req_tokens and cleaned:
                matched = sum(1 for tok in req_tokens if tok in lower)
                if matched == 0 and len(req_tokens) >= 2:
                    missing_requirements.append(f"Requirement not clearly addressed: {req[:120]}")

        has_issues = bool(contradictions or incomplete_items or unverified_claims or missing_requirements)
        return CritiqueReport(
            has_issues=has_issues,
            contradictions=contradictions,
            incomplete_items=incomplete_items,
            unverified_claims=unverified_claims,
            missing_requirements=missing_requirements,
        )

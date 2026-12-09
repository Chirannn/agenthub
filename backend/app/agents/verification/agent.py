"""Verification Agent combining deterministic checks with LLM audit review."""

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor
from app.agents.verification.prompts import VERIFICATION_SYSTEM_PROMPT
from app.agents.verification.schemas import VerificationInput, VerificationOutput


class VerificationAgent(BaseAgent):
    """Quality-assurance agent combining deterministic validation with AI review."""

    descriptor = AgentDescriptor(
        slug="verification",
        name="Verification Agent",
        role="Quality Assurance & Fact Verification",
        description="Verifies outputs against requirements, sources, schemas, and test results before approval.",
        capabilities=[
            "factual_consistency_check",
            "requirement_coverage_check",
            "contradiction_detection",
            "citation_url_verification",
            "test_result_verification",
        ],
        permission_boundaries=[
            "Cannot mark unexecuted or failed tests as PASS",
            "Deterministic checks override optimistic LLM assessments",
        ],
        default_temperature=0.1,
        default_max_tokens=2048,
    )
    system_prompt = VERIFICATION_SYSTEM_PROMPT
    input_schema = VerificationInput
    output_schema = VerificationOutput

    @staticmethod
    def _collect_text(value: Any) -> str:
        """Recursively collect unescaped string content from dicts/lists for AST and URL checks."""
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            return "\n".join(VerificationAgent._collect_text(v) for v in value.values())
        if isinstance(value, (list, tuple)):
            return "\n".join(VerificationAgent._collect_text(v) for v in value)
        return str(value) if value is not None else ""

    def _run_deterministic_checks(self, payload: VerificationInput) -> dict[str, object]:
        serialized = self._collect_text(payload.target_output)
        non_empty = bool(serialized.strip())
        ref_urls = {str(s.get("url", "")).strip() for s in payload.reference_sources if s.get("url")}
        cited_urls = set(re.findall(r"https?://[^\s\"'\]\)]+", serialized))
        unverified_urls = sorted(u for u in cited_urls if ref_urls and u not in ref_urls)

        test_passed = None
        if payload.test_results is not None:
            test_passed = bool(payload.test_results.get("passed")) and bool(
                payload.test_results.get("executed", True)
            )

        # Check any Python code blocks in target_output for syntax validity
        import ast

        py_blocks = re.findall(r"```python\s*([\s\S]*?)```", serialized, flags=re.IGNORECASE)
        code_syntax_ok: bool | None = None
        if py_blocks:
            code_syntax_ok = True
            for blk in py_blocks:
                try:
                    ast.parse(blk)
                except SyntaxError:
                    code_syntax_ok = False
                    break

        return {
            "non_empty_output": non_empty,
            "cited_urls_count": len(cited_urls),
            "unverified_urls": unverified_urls,
            "test_passed": test_passed,
            "code_syntax_ok": code_syntax_ok,
        }

    @staticmethod
    def _resolve_artifacts(validated_input: VerificationInput, context: AgentExecutionContext) -> list[dict[str, Any]]:
        """Load complete user-isolated artifacts referenced by artifact_ids without truncation."""
        if not validated_input.artifact_ids:
            return []
        from app.tools.runtime import tool_runtime_service

        resolved: list[dict[str, Any]] = []
        for aid in validated_input.artifact_ids:
            art = tool_runtime_service.get_artifact(aid, user_id=context.user_id) if hasattr(tool_runtime_service, "get_artifact") else None
            if art is not None:
                resolved.append(art)
        return resolved

    async def _execute_impl(
        self,
        validated_input: VerificationInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        resolved_artifacts = self._resolve_artifacts(validated_input, context)
        combined_target = (
            {"target_output": validated_input.target_output, "artifacts": resolved_artifacts}
            if resolved_artifacts
            else validated_input.target_output
        )
        effective_input = validated_input.model_copy(update={"target_output": combined_target})
        det = self._run_deterministic_checks(effective_input)

        serialized_target = (
            combined_target
            if isinstance(combined_target, str)
            else json.dumps(combined_target, default=str)
        )
        det["target_char_length"] = len(serialized_target)

        # If target exceeds single-prompt budget, chunk and verify all chunks without silent truncation
        chunk_size = 16000
        if len(serialized_target) > chunk_size:
            chunks = [serialized_target[i : i + chunk_size] for i in range(0, len(serialized_target), chunk_size)]
            chunk_summaries: list[str] = []
            for idx, chunk in enumerate(chunks, start=1):
                c_prompt = (
                    f"Verification Objective (Chunk {idx}/{len(chunks)}):\n{validated_input.prompt}\n\n"
                    f"Requirements:\n{validated_input.requirements}\n\n"
                    f"Target Output Chunk {idx}/{len(chunks)}:\n{chunk}"
                )
                c_out, llm_res = await self.invoke_structured_llm(
                    c_prompt,
                    schema=VerificationOutput,
                    context=context,
                    session=session,
                )
                chunk_summaries.append(f"Chunk {idx}: {c_out.verification_status} ({'; '.join(c_out.failed_checks or c_out.passed_checks)})")
                if c_out.verification_status == "FAIL":
                    c_out.deterministic_checks = {**det, "chunks_verified": len(chunks), "chunk_summaries": chunk_summaries}
                    return AgentResult(
                        execution_id=context.execution_id,
                        agent_slug=self.descriptor.slug,
                        status=AgentLifecycleState.COMPLETED,
                        output=c_out.model_dump(),
                        raw_text=llm_res.content,
                        provider=llm_res.provider,
                        model=llm_res.model,
                        usage=llm_res.usage,
                    )
            det["chunks_verified"] = len(chunks)
            det["chunk_summaries"] = chunk_summaries

        prompt = (
            f"Verification Objective:\n{validated_input.prompt}\n\n"
            f"Requirements:\n{validated_input.requirements}\n\n"
            f"Deterministic Pre-Checks:\n{det}\n\n"
            f"Reference Sources:\n{validated_input.reference_sources}\n\n"
            f"Test Results:\n{validated_input.test_results}\n\n"
            f"Complete Target Output to Verify:\n{serialized_target}"
        )
        ver_out, llm_res = await self.invoke_structured_llm(
            prompt,
            schema=VerificationOutput,
            context=context,
            session=session,
        )
        ver_out.deterministic_checks = det

        # Deterministic safety overrides: never rely solely on LLM optimism
        if not det["non_empty_output"]:
            ver_out.verification_status = "FAIL"
            if "Target output is empty." not in ver_out.failed_checks:
                ver_out.failed_checks.append("Target output is empty.")
        if det["test_passed"] is False:
            ver_out.verification_status = "FAIL"
            if "Provided test results indicate execution failure." not in ver_out.failed_checks:
                ver_out.failed_checks.append("Provided test results indicate execution failure.")
        if det.get("code_syntax_ok") is False:
            ver_out.verification_status = "FAIL"
            if "Python code block in output failed AST syntax check." not in ver_out.failed_checks:
                ver_out.failed_checks.append("Python code block in output failed AST syntax check.")
        if det["unverified_urls"]:
            if ver_out.verification_status == "PASS":
                ver_out.verification_status = "PASS_WITH_WARNINGS"
            ver_out.warnings.append(
                f"Detected cited URLs not present in reference_sources: {det['unverified_urls']}"
            )

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=ver_out.model_dump(),
            raw_text=llm_res.content,
            provider=llm_res.provider,
            model=llm_res.model,
            usage=llm_res.usage,
        )

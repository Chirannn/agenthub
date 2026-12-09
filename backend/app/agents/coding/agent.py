"""Coding Agent implementation with isolated Python sandbox verification."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentPermissionError
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor
from app.agents.coding.prompts import CODING_SYSTEM_PROMPT
from app.agents.coding.schemas import CodingInput, CodingOutput
from app.services.sandbox_service import execute_python_sandbox


class CodingAgent(BaseAgent):
    """Software engineering agent supporting multi-language code & sandboxed Python verification."""

    descriptor = AgentDescriptor(
        slug="coding",
        name="Coding Agent",
        role="Software Engineering & Code Verification",
        description="Generates, reviews, debugs, explains, and tests source code with restricted sandbox verification.",
        capabilities=[
            "code_generation",
            "code_review",
            "bug_detection",
            "test_generation",
            "error_analysis",
            "sandboxed_python_execution",
        ],
        permission_boundaries=[
            "Sandbox execution requires explicit allow_sandbox_exec permission",
            "No unrestricted shell, host filesystem, network, or secret access",
        ],
        default_temperature=0.15,
        default_max_tokens=3072,
    )
    system_prompt = CODING_SYSTEM_PROMPT
    input_schema = CodingInput
    output_schema = CodingOutput

    def _authorize(self, validated_input: CodingInput, context: AgentExecutionContext) -> None:
        if validated_input.run_in_sandbox and not context.permissions.allow_sandbox_exec:
            raise AgentPermissionError(
                "Sandboxed code execution requires explicit allow_sandbox_exec permission.",
                agent_slug=self.descriptor.slug,
            )

    async def _execute_impl(
        self,
        validated_input: CodingInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        prompt_sections = [
            f"Mode: {validated_input.task_mode}",
            f"Language: {validated_input.language}",
            f"Requirement:\n{validated_input.prompt}",
        ]
        if validated_input.existing_code:
            prompt_sections.append(f"Existing Code:\n{validated_input.existing_code}")
        if validated_input.error_trace:
            prompt_sections.append(f"Error Trace:\n{validated_input.error_trace}")

        coding_out, llm_res = await self.invoke_structured_llm(
            "\n\n".join(prompt_sections),
            schema=CodingOutput,
            context=context,
            session=session,
        )

        # Never trust LLM self-reported verified_execution
        coding_out.verified_execution = False
        coding_out.sandbox_report = None
        warnings: list[str] = []

        # Deterministic static Python AST syntax check
        if validated_input.language.lower() == "python" and coding_out.code.strip():
            import ast

            try:
                ast.parse(coding_out.code)
            except SyntaxError as exc:
                warnings.append(f"Static AST syntax error at line {exc.lineno}: {exc.msg}")

        if validated_input.run_in_sandbox:
            if validated_input.language.lower() != "python":
                warnings.append(
                    f"Sandbox currently executes Python only; '{validated_input.language}' was not executed."
                )
            else:
                combined = "\n\n".join(part for part in (coding_out.code, coding_out.tests_code) if part.strip())
                if combined:
                    sbx = await execute_python_sandbox(combined, timeout_seconds=5.0)
                    coding_out.verified_execution = sbx.executed and sbx.passed
                    coding_out.sandbox_report = {
                        "executed": sbx.executed,
                        "passed": sbx.passed,
                        "exit_code": sbx.exit_code,
                        "stdout": sbx.stdout,
                        "stderr": sbx.stderr,
                        "duration_ms": sbx.duration_ms,
                        "timed_out": sbx.timed_out,
                    }
                    if not sbx.passed:
                        warnings.append("Sandbox execution failed or timed out; code is NOT verified.")
                else:
                    warnings.append("No executable Python code produced for sandbox verification.")

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=coding_out.model_dump(),
            raw_text=llm_res.content,
            provider=llm_res.provider,
            model=llm_res.model,
            usage=llm_res.usage,
            warnings=warnings,
        )

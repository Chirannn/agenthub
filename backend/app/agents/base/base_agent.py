"""Reusable BaseAgent execution engine with lifecycle, validation, and telemetry."""

from abc import ABC, abstractmethod
import asyncio
from datetime import datetime, timezone
import json
import re
from time import perf_counter
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import (
    AgentCancelledError,
    AgentDisabledError,
    AgentExecutionError,
    AgentTimeoutError,
    AgentValidationError,
)
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.schemas import AgentDescriptor, AgentInputBase
from app.core.logging import get_logger
from app.integrations.ai.base import AIMessage, AIRequest, AIResponse, TokenUsage
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.services.ai_config_service import ai_config_service

TInput = TypeVar("TInput", bound=BaseModel)
TOutput = TypeVar("TOutput", bound=BaseModel)


class BaseAgent(ABC):
    """Abstract base class powering all nine specialized AgentHub agents."""

    descriptor: AgentDescriptor
    system_prompt: str
    input_schema: type[BaseModel] = AgentInputBase
    output_schema: type[BaseModel] | None = None

    def __init__(self, model_manager: AIModelManager | None = None) -> None:
        self.model_manager = model_manager or get_model_manager()
        self.logger = get_logger(f"agenthub.agent.{self.descriptor.slug}")
        self.enabled: bool = True
        self.state: AgentLifecycleState = AgentLifecycleState.IDLE
        self.last_execution_at: str | None = None
        self.last_error: str | None = None
        self.temperature_override: float | None = None
        self.max_tokens_override: int | None = None
        self.prompt_version: str = "v15.0"
        self.consecutive_failures: int = 0

    def _get_effective_model_binding(self) -> tuple[str | None, str | None, float, int]:
        cfg = ai_config_service.get_runtime_config()
        binding = cfg.agent_assignments.get(self.descriptor.slug, {})
        provider = binding.get("provider") or cfg.default_provider
        model = binding.get("model") or ai_config_service.get_model_for_provider(provider)
        temp = (
            self.temperature_override
            if self.temperature_override is not None
            else (
                binding.get("temperature")
                if binding.get("temperature") is not None
                else self.descriptor.default_temperature
            )
        )
        max_tok = (
            self.max_tokens_override
            if self.max_tokens_override is not None
            else (
                binding.get("max_tokens")
                if binding.get("max_tokens") is not None
                else self.descriptor.default_max_tokens
            )
        )
        return provider, model, float(temp), int(max_tok)

    def _check_cancelled(self, context: AgentExecutionContext) -> None:
        if context.is_cancelled:
            self.state = AgentLifecycleState.CANCELLED
            raise AgentCancelledError(self.descriptor.slug)

    def validate_input(self, payload: dict[str, Any] | BaseModel) -> BaseModel:
        """Validate raw input against the agent's Pydantic input_schema."""
        try:
            if isinstance(payload, self.input_schema):
                return payload
            if isinstance(payload, BaseModel):
                return self.input_schema.model_validate(payload.model_dump())
            return self.input_schema.model_validate(payload)
        except ValidationError as exc:
            raise AgentValidationError(
                f"Invalid input for agent '{self.descriptor.slug}': {exc.errors()}",
                agent_slug=self.descriptor.slug,
                details={"errors": exc.errors()},
            ) from exc

    def _authorize(self, validated_input: BaseModel, context: AgentExecutionContext) -> None:
        """Hook for subclasses to enforce permission boundaries before LLM calls."""
        return None

    async def invoke_llm(
        self,
        user_prompt: str,
        *,
        context: AgentExecutionContext,
        history: list[AIMessage] | None = None,
        extra_system_instruction: str | None = None,
        provider_override: str | None = None,
        model_override: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        has_side_effects: bool = False,
        session: AsyncSession | None = None,
    ) -> AIResponse:
        """Invoke the Phase 2 AIModelManager with agent-scoped system prompt and bindings."""
        self._check_cancelled(context)
        _, _, eff_temp, eff_max_tokens = self._get_effective_model_binding()
        system_text = self.system_prompt
        if extra_system_instruction:
            system_text = f"{self.system_prompt}\n\n{extra_system_instruction}"

        messages = list(history or [])
        if not messages and context.conversation_id and context.user_id:
            try:
                from app.nlp.context import conversation_context_service

                ctx_pkg = await conversation_context_service.build_context(
                    user_id=str(context.user_id),
                    current_prompt=user_prompt,
                    conversation_id=str(context.conversation_id),
                    allow_memory_read=False,
                    max_history_messages=8,
                    token_budget=1500,
                )
                messages.extend(ctx_pkg.history_messages)
            except Exception:
                pass
        messages.append(AIMessage(role="user", content=user_prompt))

        agent_task_cat = {
            "coding": "coding",
            "analysis": "reasoning",
            "planner": "reasoning",
            "verification": "reasoning",
            "writing": "text",
            "research": "text",
            "manager": "reasoning",
            "memory": "fast",
            "tools": "text",
        }.get(self.descriptor.slug, "text")

        request = AIRequest(
            messages=messages,
            provider=provider_override,
            model=model_override,
            system_instruction=system_text,
            temperature=temperature if temperature is not None else eff_temp,
            max_tokens=max_tokens if max_tokens is not None else eff_max_tokens,
            agent_slug=self.descriptor.slug,
            has_side_effects=has_side_effects,
            task_category=agent_task_cat,
        )
        user_uuid = None
        if context.user_id:
            try:
                from uuid import UUID

                user_uuid = context.user_id if isinstance(context.user_id, UUID) else UUID(str(context.user_id))
            except ValueError:
                user_uuid = None

        return await self.model_manager.generate(request, session=session, user_id=user_uuid)

    async def solve_with_reasoning_engine(
        self,
        prompt: str,
        *,
        context: AgentExecutionContext,
        reasoning_mode: str = "balanced",
        session: AsyncSession | None = None,
    ):
        """Invoke the shared Phase 13 Universal Reasoning Engine from any specialist agent."""
        from app.reasoning.universal_engine import universal_reasoning_engine

        mode = reasoning_mode if reasoning_mode in ("fast", "balanced", "deep") else "balanced"
        return await universal_reasoning_engine.solve(
            prompt=prompt,
            user_id=str(context.user_id or "guest"),
            reasoning_mode=mode,  # type: ignore[arg-type]
            conversation_id=context.conversation_id,
            session=session,
        )

    @staticmethod
    def extract_json_object(raw_text: str) -> dict[str, Any]:
        """Extract a JSON object from raw LLM text, safely handling inner markdown code blocks."""
        import ast

        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, count=1, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```\s*$", "", cleaned, count=1).strip()

        for candidate in (cleaned,):
            for strict in (True, False):
                try:
                    parsed = json.loads(candidate, strict=strict)
                    if isinstance(parsed, dict):
                        return parsed
                except json.JSONDecodeError:
                    pass

        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            sub = cleaned[start : end + 1]
            for strict in (True, False):
                try:
                    parsed = json.loads(sub, strict=strict)
                    if isinstance(parsed, dict):
                        return parsed
                except json.JSONDecodeError:
                    pass
            try:
                parsed_lit = ast.literal_eval(sub)
                if isinstance(parsed_lit, dict):
                    return parsed_lit
            except (ValueError, SyntaxError):
                pass

        raise ValueError("LLM response did not contain a valid JSON object.")

    async def invoke_structured_llm(
        self,
        user_prompt: str,
        *,
        schema: type[TOutput],
        context: AgentExecutionContext,
        history: list[AIMessage] | None = None,
        extra_system_instruction: str | None = None,
        session: AsyncSession | None = None,
    ) -> tuple[TOutput, AIResponse]:
        """Call the LLM and strictly validate its JSON output against a Pydantic schema."""
        schema_hint = json.dumps(schema.model_json_schema(), indent=2)
        strict_instruction = (
            "Respond ONLY with a single valid JSON object matching this JSON Schema "
            "(no markdown commentary outside JSON):\n"
            f"{schema_hint}"
        )
        combined_extra = (
            f"{extra_system_instruction}\n\n{strict_instruction}"
            if extra_system_instruction
            else strict_instruction
        )

        response = await self.invoke_llm(
            user_prompt,
            context=context,
            history=history,
            extra_system_instruction=combined_extra,
            session=session,
        )
        from app.nlp.quality import ResponseQualityEvaluator

        sanitized_content = ResponseQualityEvaluator.sanitize_output(response.content)
        try:
            raw_obj = self.extract_json_object(sanitized_content)
            validated = schema.model_validate(raw_obj)
            return validated, response
        except (ValueError, ValidationError) as first_exc:
            # Bounded 1-shot JSON repair before failing
            repair_prompt = (
                f"Your previous output failed JSON schema validation ({first_exc}). "
                "Return ONLY a single valid JSON object matching the schema with no commentary:\n"
                f"{sanitized_content[:2500]}"
            )
            try:
                repaired_resp = await self.invoke_llm(
                    repair_prompt,
                    context=context,
                    extra_system_instruction=strict_instruction,
                    temperature=0.0,
                    session=session,
                )
                raw_obj = self.extract_json_object(ResponseQualityEvaluator.sanitize_output(repaired_resp.content))
                validated = schema.model_validate(raw_obj)
                return validated, repaired_resp
            except Exception:
                raise AgentValidationError(
                    f"Structured output validation failed for agent '{self.descriptor.slug}': {first_exc}",
                    agent_slug=self.descriptor.slug,
                    details={"raw_preview": response.content[:500]},
                ) from first_exc

    @abstractmethod
    async def _execute_impl(
        self,
        validated_input: BaseModel,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        """Agent-specific core execution logic implemented by each specialized agent."""

    async def run(
        self,
        payload: dict[str, Any] | BaseModel,
        context: AgentExecutionContext | None = None,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        """Execute the full controlled lifecycle: RECEIVED -> VALIDATING -> PROCESSING -> COMPLETED/FAILED."""
        ctx = context or AgentExecutionContext(delegation_chain=[self.descriptor.slug])
        started_at = datetime.now(timezone.utc).isoformat()
        started_perf = perf_counter()

        if not self.enabled:
            self.state = AgentLifecycleState.FAILED
            self.last_error = f"Agent '{self.descriptor.slug}' is disabled."
            raise AgentDisabledError(self.descriptor.slug)

        self.state = AgentLifecycleState.RECEIVED
        self.logger.info(
            "Agent '%s' received execution_id=%s task_id=%s",
            self.descriptor.slug,
            ctx.execution_id,
            ctx.task_id or "-",
        )

        try:
            self._check_cancelled(ctx)
            self.state = AgentLifecycleState.VALIDATING
            validated_input = self.validate_input(payload)
            self._authorize(validated_input, ctx)

            self._check_cancelled(ctx)
            self.state = AgentLifecycleState.PROCESSING

            result = await asyncio.wait_for(
                self._execute_impl(validated_input, ctx, session=session),
                timeout=ctx.timeout_seconds,
            )
            self._check_cancelled(ctx)

            duration_ms = round((perf_counter() - started_perf) * 1000, 2)
            result.execution_id = ctx.execution_id
            result.agent_slug = self.descriptor.slug
            result.status = AgentLifecycleState.COMPLETED
            result.duration_ms = duration_ms
            result.started_at = started_at
            result.completed_at = datetime.now(timezone.utc).isoformat()

            self.state = AgentLifecycleState.COMPLETED
            self.last_execution_at = result.completed_at
            self.last_error = None
            self.consecutive_failures = 0
            self.logger.info(
                "Agent '%s' completed execution_id=%s in %.2fms (tokens=%d)",
                self.descriptor.slug,
                ctx.execution_id,
                duration_ms,
                result.usage.total_tokens,
            )
            return result
        except asyncio.TimeoutError as exc:
            self.state = AgentLifecycleState.FAILED
            self.last_error = f"Timed out after {ctx.timeout_seconds}s"
            raise AgentTimeoutError(self.descriptor.slug, ctx.timeout_seconds) from exc
        except asyncio.CancelledError as exc:
            self.state = AgentLifecycleState.CANCELLED
            self.last_error = "Execution cancelled"
            raise AgentCancelledError(self.descriptor.slug) from exc
        except AgentCancelledError:
            self.state = AgentLifecycleState.CANCELLED
            self.last_error = "Execution cancelled"
            raise
        except Exception as exc:
            self.state = AgentLifecycleState.FAILED
            self.last_error = str(exc)
            self.consecutive_failures += 1
            self.logger.warning(
                "Agent '%s' failed execution_id=%s: %s",
                self.descriptor.slug,
                ctx.execution_id,
                exc,
            )
            raise

    async def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        """Backward-compatible Phase 1 dict entrypoint delegating to run()."""
        res = await self.run(context)
        return res.to_dict()

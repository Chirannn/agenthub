"""Resilient ToolExecutor with rate limits, circuit breakers, timeouts, idempotency, and audit."""

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import monotonic, perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.audit import AuditManager
from app.tools.base import BaseTool
from app.tools.exceptions import (
    IntegrationConnectionError,
    ToolApprovalRequiredError,
    ToolCircuitOpenError,
    ToolError,
    ToolExecutionError,
    ToolPermissionError,
    ToolRateLimitError,
    ToolTimeoutError,
)
from app.tools.integrations.connections import IntegrationConnectionManager
from app.tools.permissions import PermissionManager
from app.tools.registry import ToolRegistryService
from app.tools.schemas import ToolExecutionResult
from app.tools.validation import redact_secrets, tag_untrusted_external_output


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    opened_until: float = 0.0
    threshold: int = 3
    reset_seconds: float = 30.0


@dataclass
class _IdempotencyEntry:
    result: ToolExecutionResult
    created_at: float = field(default_factory=monotonic)


class ToolExecutor:
    """Central execution pipeline enforcing safety, reliability, and observability."""

    def __init__(
        self,
        *,
        registry: ToolRegistryService,
        permissions: PermissionManager,
        audit: AuditManager,
        connections: IntegrationConnectionManager,
    ) -> None:
        self.registry = registry
        self.permissions = permissions
        self.audit = audit
        self.connections = connections
        self._rate_windows: dict[tuple[str, str], deque[float]] = {}
        self._circuits: dict[str, _CircuitState] = {}
        self._idempotency: dict[tuple[str, str], _IdempotencyEntry] = {}

    def _check_rate_limit(self, tool: BaseTool, user_id: str | None) -> None:
        key = (tool.descriptor.name, user_id or "anonymous")
        now = monotonic()
        window = self._rate_windows.setdefault(key, deque())
        while window and now - window[0] > 60.0:
            window.popleft()
        if len(window) >= max(1, tool.descriptor.rate_limit_per_minute):
            retry_after = max(1.0, 60.0 - (now - window[0]))
            raise ToolRateLimitError(tool.descriptor.name, retry_after_seconds=retry_after)
        window.append(now)

    def _check_circuit(self, tool_name: str) -> _CircuitState:
        state = self._circuits.setdefault(tool_name, _CircuitState())
        now = monotonic()
        if state.opened_until > now:
            raise ToolCircuitOpenError(tool_name, reset_in_seconds=state.opened_until - now)
        if state.opened_until > 0 and state.opened_until <= now:
            state.opened_until = 0.0
            state.consecutive_failures = 0
        return state

    def reset_resilience_state(self) -> None:
        """Clear runtime rate limits, circuit breakers, and idempotency cache (testing/admin)."""
        self._rate_windows.clear()
        self._circuits.clear()
        self._idempotency.clear()

    async def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        context: AgentExecutionContext,
        idempotency_key: str | None = None,
        explicitly_approved: bool = False,
        approval_id: str | None = None,
        timeout_seconds: float | None = None,
        session: AsyncSession | None = None,
    ) -> ToolExecutionResult:
        tool = self.registry.require(tool_name)
        desc = tool.descriptor
        execution_id = str(uuid4())
        started = perf_counter()

        # 1. Idempotency replay check (exact key scoped per user)
        if idempotency_key:
            cache_key = (context.user_id or "anonymous", f"{tool_name}:{idempotency_key}")
            cached = self._idempotency.get(cache_key)
            if cached and (monotonic() - cached.created_at) < 3600.0:
                replayed = cached.result.model_copy(
                    update={"replayed_idempotent": True, "timestamp": datetime.now(timezone.utc).isoformat()}
                )
                return replayed

        # 2. Input schema validation
        tool.validate_input(arguments)

        # 3. Permission & approval gate
        try:
            approval_status = self.permissions.authorize_or_raise(
                tool,
                arguments,
                context=context,
                explicitly_approved=explicitly_approved,
                approval_id=approval_id,
            )
        except (ToolPermissionError, ToolApprovalRequiredError) as exc:
            duration_ms = round((perf_counter() - started) * 1000, 2)
            await self.audit.record_execution(
                descriptor=desc,
                arguments=arguments,
                status="approval_required" if isinstance(exc, ToolApprovalRequiredError) else "blocked",
                duration_ms=duration_ms,
                execution_id=execution_id,
                user_id=context.user_id,
                task_id=context.task_id,
                approval_status="pending" if isinstance(exc, ToolApprovalRequiredError) else "denied",
                idempotency_key=idempotency_key,
                error_message=exc.message,
                session=session,
            )
            raise

        # 4. External integration credential check if required
        if desc.integration_name and not self.connections.is_connected(desc.integration_name, user_id=context.user_id):
            raise IntegrationConnectionError(desc.integration_name)

        # 5. Rate limiting & circuit breaker check
        self._check_rate_limit(tool, context.user_id)
        circuit = self._check_circuit(tool_name)

        effective_timeout = min(
            120.0,
            float(timeout_seconds or desc.timeout_seconds),
        )
        max_attempts = 2 if desc.is_idempotent else 1

        last_exc: Exception | None = None
        for attempt in range(max_attempts):
            try:
                raw_output = await asyncio.wait_for(
                    tool.execute(arguments, context=context),
                    timeout=effective_timeout,
                )
                duration_ms = round((perf_counter() - started) * 1000, 2)
                circuit.consecutive_failures = 0
                circuit.opened_until = 0.0
                desc.health_status = "healthy"

                normalized = (
                    tag_untrusted_external_output(raw_output, source=desc.integration_name or desc.name)
                    if desc.is_external
                    else redact_secrets(raw_output)
                )
                if not isinstance(normalized, dict):
                    normalized = {"value": normalized}

                summary = self._build_summary(desc.name, normalized)
                res = ToolExecutionResult(
                    execution_id=execution_id,
                    tool_name=desc.name,
                    category=desc.category,
                    status="success",
                    output=normalized,
                    normalized_summary=summary,
                    duration_ms=duration_ms,
                    idempotency_key=idempotency_key,
                    approval_id=approval_id,
                    untrusted_external_data=desc.is_external,
                    metadata={"attempts": attempt + 1, "approval_status": approval_status},
                )
                if idempotency_key:
                    self._idempotency[(context.user_id or "anonymous", f"{tool_name}:{idempotency_key}")] = _IdempotencyEntry(res)

                await self.audit.record_execution(
                    descriptor=desc,
                    arguments=arguments,
                    status="success",
                    duration_ms=duration_ms,
                    execution_id=execution_id,
                    user_id=context.user_id,
                    task_id=context.task_id,
                    approval_status=approval_status,
                    idempotency_key=idempotency_key,
                    result=normalized,
                    session=session,
                )
                return res
            except asyncio.TimeoutError:
                last_exc = ToolTimeoutError(desc.name, effective_timeout)
            except (ToolError,) as exc:
                last_exc = exc
                # Non-retryable domain/validation/connection failures fail immediately
                if exc.code in ("TOOL_VALIDATION_ERROR", "TOOL_PERMISSION_DENIED", "INTEGRATION_NOT_CONNECTED"):
                    break
            except Exception as exc:
                last_exc = ToolExecutionError(f"Tool '{desc.name}' execution error: {exc}", tool_name=desc.name)

            if attempt + 1 < max_attempts:
                await asyncio.sleep(0.15 * (attempt + 1))

        # Execution failed after allowed attempts
        duration_ms = round((perf_counter() - started) * 1000, 2)
        if not isinstance(last_exc, ToolError) or last_exc.code not in (
            "TOOL_VALIDATION_ERROR",
            "TOOL_PERMISSION_DENIED",
            "INTEGRATION_NOT_CONNECTED",
        ):
            circuit.consecutive_failures += 1
            if circuit.consecutive_failures >= circuit.threshold:
                circuit.opened_until = monotonic() + circuit.reset_seconds
                desc.health_status = "degraded"

        err_msg = last_exc.message if isinstance(last_exc, ToolError) else str(last_exc)
        await self.audit.record_execution(
            descriptor=desc,
            arguments=arguments,
            status="failed",
            duration_ms=duration_ms,
            execution_id=execution_id,
            user_id=context.user_id,
            task_id=context.task_id,
            approval_status=approval_status,
            idempotency_key=idempotency_key,
            error_message=err_msg,
            session=session,
        )
        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _build_summary(tool_name: str, output: dict[str, Any]) -> str:
        if "result" in output and tool_name == "calculator":
            return f"Computed {output.get('expression', '')} = {output['result']}."
        if "result_count" in output and tool_name == "web_search":
            return f"Retrieved {output['result_count']} web result(s) for '{output.get('query', '')}'."
        if "action" in output and tool_name == "workspace_files":
            return f"Workspace file action '{output['action']}' succeeded."
        if "status_code" in output and tool_name == "browser_navigate":
            return f"Fetched '{output.get('title') or output.get('url')}' (HTTP {output['status_code']})."
        return f"Tool '{tool_name}' executed successfully."

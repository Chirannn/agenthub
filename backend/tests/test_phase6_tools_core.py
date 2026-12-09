"""Unit tests for Phase 6 ToolManager, validation, permissions, approvals, rate limits, and resilience."""

import asyncio
from typing import Any

import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.tools.base import BaseTool
from app.tools.exceptions import (
    ToolApprovalRequiredError,
    ToolCircuitOpenError,
    ToolExecutionError,
    ToolPermissionError,
    ToolRateLimitError,
    ToolTimeoutError,
    ToolValidationError,
)
from app.tools.manager import ToolManager
from app.tools.schemas import ToolDescriptor
from app.tools.validation import redact_secrets


class _CountingTool(BaseTool):
    def __init__(self, *, name: str, is_idempotent: bool, delay: float = 0.0, fail: bool = False, rate_limit: int = 10) -> None:
        self.calls = 0
        self.delay = delay
        self.fail = fail
        self.descriptor = ToolDescriptor(
            name=name,
            category="custom",
            description="Test tool for resilience checks",
            capabilities=["test_resilience"],
            input_schema={
                "type": "object",
                "required": ["value"],
                "properties": {
                    "value": {"type": "integer", "minimum": 1, "maximum": 100},
                    "mode": {"type": "string", "enum": ["fast", "safe"]},
                },
            },
            requires_approval=False,
            is_idempotent=is_idempotent,
            timeout_seconds=0.2 if delay > 0 else 5.0,
            rate_limit_per_minute=rate_limit,
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("simulated upstream crash")
        return {"calls": self.calls, "value": arguments["value"]}


def test_secret_redaction_strips_sensitive_keys_and_tokens() -> None:
    payload = {
        "api_key": "AIzaSySecretKeyValue1234567890",
        "nested": {
            "authorization": "Bearer abcdefghijklmnop",
            "note": "Use ghp_1234567890abcdefghij and sk-proj1234567890abcdef carefully",
        },
    }
    cleaned = redact_secrets(payload)
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["nested"]["authorization"] == "[REDACTED]"
    assert "ghp_" not in cleaned["nested"]["note"]
    assert "sk-" not in cleaned["nested"]["note"]


@pytest.mark.asyncio
async def test_validation_toggle_and_approval_ownership() -> None:
    mgr = ToolManager()
    ctx = AgentExecutionContext(user_id="user-a", permissions=AgentPermissions())

    # Validation checks
    with pytest.raises(ToolValidationError):
        await mgr.execute_tool("calculator", {}, context=ctx)

    # Toggle off/on
    mgr.registry.set_enabled("calculator", False)
    with pytest.raises(ToolPermissionError):
        await mgr.execute_tool("calculator", {"expression": "2+2"}, context=ctx)
    mgr.registry.set_enabled("calculator", True)
    ok = await mgr.execute_tool("calculator", {"expression": "2+2"}, context=ctx)
    assert ok.output["result"] == 4.0

    # Missing permission blocks sandbox_code_exec cleanly
    with pytest.raises(ToolPermissionError):
        await mgr.execute_tool("sandbox_code_exec", {"code": "print(42)"}, context=ctx)

    # Approval creation + cross-user protection + decision + resume with approval_id
    draft_args = {
        "action": "draft_email",
        "title": "Release Signoff",
        "content": "Ready to ship Phase 6.",
        "recipient": "team@example.com",
    }
    with pytest.raises(ToolApprovalRequiredError) as exc_info:
        await mgr.execute_tool("productivity_action", draft_args, context=ctx)
    approval_id = exc_info.value.approval_id
    assert approval_id is not None

    with pytest.raises(ToolPermissionError):
        mgr.permissions.decide_approval(approval_id, decision="approved", decided_by="user-b", is_admin=False)

    decided = mgr.permissions.decide_approval(approval_id, decision="approved", decided_by="user-a")
    assert decided is not None and decided.status == "approved"

    res = await mgr.execute_tool(
        "productivity_action",
        draft_args,
        context=ctx,
        approval_id=approval_id,
    )
    assert res.status == "success"
    assert res.output["status"] == "draft_ready_for_dispatch"


@pytest.mark.asyncio
async def test_rate_limit_timeout_idempotency_and_circuit_breaker() -> None:
    mgr = ToolManager()
    ctx = AgentExecutionContext(user_id="user-1", permissions=AgentPermissions())

    # Rate limit + idempotency
    idem_tool = _CountingTool(name="custom_idem", is_idempotent=True, rate_limit=2)
    mgr.register_tool(idem_tool)

    first = await mgr.execute_tool("custom_idem", {"value": 10}, context=ctx, idempotency_key="k1")
    replay = await mgr.execute_tool("custom_idem", {"value": 10}, context=ctx, idempotency_key="k1")
    assert first.output["calls"] == 1
    assert replay.replayed_idempotent is True
    assert idem_tool.calls == 1  # not re-executed

    await mgr.execute_tool("custom_idem", {"value": 20}, context=ctx)
    with pytest.raises(ToolRateLimitError):
        await mgr.execute_tool("custom_idem", {"value": 30}, context=ctx)

    # Timeout
    slow_tool = _CountingTool(name="custom_slow", is_idempotent=False, delay=0.5)
    mgr.register_tool(slow_tool)
    with pytest.raises(ToolTimeoutError):
        await mgr.execute_tool("custom_slow", {"value": 5}, context=ctx, timeout_seconds=0.1)

    # Circuit breaker opens after 3 failures without blind retrying non-idempotent tool
    failing_tool = _CountingTool(name="custom_fail", is_idempotent=False, fail=True)
    mgr.register_tool(failing_tool)
    for _ in range(3):
        with pytest.raises(ToolExecutionError):
            await mgr.execute_tool("custom_fail", {"value": 1}, context=ctx)
    assert failing_tool.calls == 3  # exactly 1 attempt each, no blind retries
    with pytest.raises(ToolCircuitOpenError):
        await mgr.execute_tool("custom_fail", {"value": 1}, context=ctx)

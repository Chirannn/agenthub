"""Phase 3 tests for Coding sandbox security, Memory isolation, and Tool permissions."""

import json
import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_errors import AgentPermissionError
from app.agents.base.agent_registry import build_default_agent_registry
from app.agents.communication import AgentMessageBus
from app.agents.base.schemas import AgentMessageEnvelope
from app.integrations.ai.base import AIResponse, TokenUsage
from app.services.memory_service import memory_service
from app.services.sandbox_service import execute_python_sandbox


@pytest.fixture(autouse=True)
def clean_memory_store():
    memory_service.clear_memory()
    yield
    memory_service.clear_memory()


@pytest.mark.asyncio
async def test_sandbox_executes_python_and_strips_backend_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "top-secret-gemini-value")
    monkeypatch.setenv("APP_SECRET_KEY", "top-secret-app-value")

    ok = await execute_python_sandbox("print(2 + 2)")
    assert ok.executed is True
    assert ok.passed is True
    assert ok.stdout.strip() == "4"

    # Secrets must NOT be accessible inside sandbox
    leak_check = await execute_python_sandbox(
        "import os\nprint(os.environ.get('GEMINI_API_KEY', 'MISSING'), os.environ.get('APP_SECRET_KEY', 'MISSING'))"
    )
    assert leak_check.passed is True
    assert "top-secret" not in leak_check.stdout
    assert "MISSING MISSING" in leak_check.stdout

    # Network sockets must be blocked inside sandbox
    net_check = await execute_python_sandbox(
        "import socket\nsocket.socket()"
    )
    assert net_check.passed is False
    assert "disabled" in net_check.stderr

    # Timeout enforcement
    timeout_res = await execute_python_sandbox("while True:\n    pass", timeout_seconds=0.6)
    assert timeout_res.timed_out is True
    assert timeout_res.passed is False


@pytest.mark.asyncio
async def test_coding_agent_permission_and_sandbox_verification():
    payload = {
        "language": "python",
        "task_mode": "generate",
        "explanation": "Adds two numbers.",
        "code": "def add(a, b):\n    return a + b",
        "tests_code": "assert add(2, 3) == 5\nprint('TESTS_OK')",
        "issues_found": [],
        "verified_execution": True,  # Should be ignored unless sandbox actually runs
    }
    mgr = MagicMock()
    mgr.generate = AsyncMock(
        return_value=AIResponse("groq", "groq-test", json.dumps(payload), TokenUsage(10, 10, 20), 12.0)
    )
    registry = build_default_agent_registry(model_manager=mgr)

    # Without sandbox permission, requesting run_in_sandbox raises AgentPermissionError
    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "coding",
            {"prompt": "Write add", "run_in_sandbox": True},
            context=AgentExecutionContext(permissions=AgentPermissions(allow_sandbox_exec=False)),
        )

    # Without run_in_sandbox, verified_execution must stay False (never trust LLM self-claim)
    res_unverified = await registry.execute_agent(
        "coding",
        {"prompt": "Write add", "run_in_sandbox": False},
    )
    assert res_unverified.output["verified_execution"] is False

    # With allow_sandbox_exec=True, sandbox runs and verifies code
    res_verified = await registry.execute_agent(
        "coding",
        {"prompt": "Write add", "run_in_sandbox": True},
        context=AgentExecutionContext(permissions=AgentPermissions(allow_sandbox_exec=True)),
    )
    assert res_verified.output["verified_execution"] is True
    assert "TESTS_OK" in res_verified.output["sandbox_report"]["stdout"]


@pytest.mark.asyncio
async def test_memory_agent_isolation_policy_dedup_and_deletion():
    registry = build_default_agent_registry()
    user_a_write = AgentExecutionContext(
        user_id="11111111-1111-1111-1111-111111111111",
        permissions=AgentPermissions(allow_memory_read=True, allow_memory_write=True),
    )
    user_a_read_only = AgentExecutionContext(
        user_id="11111111-1111-1111-1111-111111111111",
        permissions=AgentPermissions(allow_memory_read=True, allow_memory_write=False),
    )
    user_b = AgentExecutionContext(
        user_id="22222222-2222-2222-2222-222222222222",
        permissions=AgentPermissions(allow_memory_read=True, allow_memory_write=True),
    )

    # Cannot store without policy_approved=True and allow_memory_write=True
    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "memory",
            {"prompt": "Remember key fact", "action": "store", "policy_approved": False},
            context=user_a_write,
        )
    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "memory",
            {"prompt": "Remember key fact", "action": "store", "policy_approved": True},
            context=user_a_read_only,
        )

    # Approved store succeeds and deduplicates
    stored1 = await registry.execute_agent(
        "memory",
        {"prompt": "AgentHub uses pgvector", "action": "store", "memory_type": "semantic", "policy_approved": True},
        context=user_a_write,
    )
    assert stored1.output["deduplicated"] is False
    mem_id = stored1.output["stored_record_id"]

    stored2 = await registry.execute_agent(
        "memory",
        {"prompt": "AgentHub uses pgvector", "action": "store", "memory_type": "semantic", "policy_approved": True},
        context=user_a_write,
    )
    assert stored2.output["deduplicated"] is True

    # User B cannot retrieve User A's memory or target User A
    b_res = await registry.execute_agent(
        "memory",
        {"prompt": "pgvector", "action": "retrieve", "memory_type": "semantic"},
        context=user_b,
    )
    assert len(b_res.output["records"]) == 0

    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "memory",
            {"prompt": "pgvector", "action": "retrieve", "target_user_id": "11111111-1111-1111-1111-111111111111"},
            context=user_b,
        )

    # User B cannot delete User A's memory
    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "memory",
            {"prompt": "delete", "action": "delete", "memory_id": mem_id},
            context=user_b,
        )

    # User A deletes own memory
    del_res = await registry.execute_agent(
        "memory",
        {"prompt": "delete", "action": "delete", "memory_id": mem_id},
        context=user_a_write,
    )
    assert del_res.output["deleted"] is True


@pytest.mark.asyncio
async def test_tool_agent_discovery_execution_and_permissions():
    registry = build_default_agent_registry()
    ctx_restricted = AgentExecutionContext(permissions=AgentPermissions(allow_sandbox_exec=False))

    disc = await registry.execute_agent("tools", {"prompt": "list", "action": "discover"}, context=ctx_restricted)
    tool_names = {t["name"] for t in disc.output["available_tools"]}
    assert {"calculator", "data_analysis", "file_processing", "document_generation", "web_search", "sandbox_code_exec"}.issubset(tool_names)

    calc = await registry.execute_agent(
        "tools",
        {"prompt": "calc", "action": "execute", "tool_name": "calculator", "arguments": {"expression": "(10 + 5) * 2"}},
        context=ctx_restricted,
    )
    assert calc.output["tool_result"]["result"] == 30.0

    stats = await registry.execute_agent(
        "tools",
        {"prompt": "stats", "action": "execute", "tool_name": "data_analysis", "arguments": {"values": [2, 4, 6]}},
        context=ctx_restricted,
    )
    assert stats.output["tool_result"]["mean"] == 4.0

    # Tool Agent cannot execute privileged sandbox tool without permission
    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "tools",
            {"prompt": "run", "action": "execute", "tool_name": "sandbox_code_exec", "arguments": {"code": "print(1)"}},
            context=ctx_restricted,
        )


def test_agent_message_bus_user_isolation():
    bus = AgentMessageBus()
    env = AgentMessageEnvelope(
        sender_agent="manager",
        receiver_agent="research",
        user_id="user-a",
        message_type="task_assignment",
        payload={"objective": "Secret"},
    )
    with pytest.raises(AgentPermissionError):
        bus.assert_message_access(env, AgentExecutionContext(user_id="user-b"))

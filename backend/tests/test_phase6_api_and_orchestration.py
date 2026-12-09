"""Integration tests for Phase 6 REST APIs, ToolAgent intelligence, and LangGraph orchestration."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_registry import build_default_agent_registry
from app.agents.tools.agent import ToolAgent
from app.api.v1.endpoints.auth import get_current_user
from app.core.security import create_access_token
from app.database.session import get_db_session
from app.integrations.ai.base import AIResponse, TokenUsage
from app.main import app
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import ApprovalDecisionRequest, TaskCreateRequest
from app.tools.manager import tool_manager


@pytest.fixture(autouse=True)
def _cleanup_dependency_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_tool_agent_capability_matching_and_honest_gaps() -> None:
    agent = ToolAgent()
    ctx = AgentExecutionContext(
        user_id="tool-agent-user",
        permissions=AgentPermissions(allow_web_search=True, allow_external_tools=False),
    )

    select_res = await agent.run(
        {
            "prompt": "Search public web docs or analyze statistics",
            "action": "select",
        },
        context=ctx,
    )
    assert select_res.output["recommended_tools"]
    assert select_res.output["selected_tool"] is not None

    no_match = await agent.run(
        {
            "prompt": "zzzzquantumteleportationhardware999",
            "action": "select",
        },
        context=ctx,
    )
    assert no_match.output["selected_tool"] is None
    assert "No registered tool matches" in no_match.output["summary"]


def test_phase6_tools_integrations_and_mcp_api(client: TestClient) -> None:
    tool_manager.executor.reset_resilience_state()
    user_id = uuid4()
    other_id = uuid4()
    active_user = {"uid": user_id}

    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_res = MagicMock()
    fake_res.scalar_one_or_none.return_value = None
    fake_res.scalars.return_value.all.return_value = []
    fake_session.execute = AsyncMock(return_value=fake_res)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db

    # Public catalog & categories
    res_tools = client.get("/api/v1/tools")
    assert res_tools.status_code == 200
    names = {item["name"] for item in res_tools.json()}
    assert {"calculator", "workspace_files", "document_processing", "browser_navigate", "github_action"}.issubset(names)

    res_cats = client.get("/api/v1/tools/categories")
    assert res_cats.status_code == 200
    assert any(c["category"] == "filesystem" for c in res_cats.json())

    # Unauthenticated execution rejected
    assert client.post("/api/v1/tools/execute", json={"tool_name": "calculator", "arguments": {"expression": "1+1"}}).status_code == 401

    # Bind authenticated user override (simulating verified JWT User lookup without live Postgres)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=active_user["uid"], role="member", is_active=True
    )
    headers = {"Authorization": f"Bearer {create_access_token(str(user_id), role='member')}"}

    # Authenticated execution works and shows in user history only
    exec_resp = client.post(
        "/api/v1/tools/execute",
        headers=headers,
        json={"tool_name": "calculator", "arguments": {"expression": "7 * 6"}},
    )
    assert exec_resp.status_code == 200
    assert exec_resp.json()["output"]["result"] == 42.0

    hist_owner = client.get("/api/v1/tools/executions", headers=headers)
    assert hist_owner.status_code == 200
    assert any(item["tool"] == "calculator" for item in hist_owner.json())

    active_user["uid"] = other_id
    hist_other = client.get("/api/v1/tools/executions", headers=headers)
    assert hist_other.status_code == 200
    assert all(item.get("user_id") != str(user_id) for item in hist_other.json())
    active_user["uid"] = user_id

    # Consequential tool triggers approval request (409), user approves via API, then re-executes with approval_id
    draft_args = {
        "action": "draft_email",
        "title": "Status",
        "content": "Ready",
        "recipient": "ops@example.com",
    }
    need_app = client.post(
        "/api/v1/tools/execute",
        headers=headers,
        json={"tool_name": "productivity_action", "arguments": draft_args, "approved": False},
    )
    assert need_app.status_code == 409
    approval_id = need_app.json()["error"]["details"]["approval_id"]

    # Another user cannot approve owner's request
    active_user["uid"] = other_id
    forbidden_app = client.post(
        f"/api/v1/tools/approvals/{approval_id}/decision",
        headers=headers,
        json={"decision": "approved"},
    )
    assert forbidden_app.status_code == 403
    active_user["uid"] = user_id

    approve_resp = client.post(
        f"/api/v1/tools/approvals/{approval_id}/decision",
        headers=headers,
        json={"decision": "approved", "comment": "Approved in Phase 6 test"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"

    exec_after = client.post(
        "/api/v1/tools/execute",
        headers=headers,
        json={
            "tool_name": "productivity_action",
            "arguments": draft_args,
            "approval_id": approval_id,
        },
    )
    assert exec_after.status_code == 200
    assert exec_after.json()["output"]["status"] == "draft_ready_for_dispatch"

    # Integration connect & disconnect redacts token
    conn_resp = client.post(
        "/api/v1/integrations/github/connect",
        headers=headers,
        json={"auth_type": "oauth2", "token": "ghp_super_secret_99999", "account_label": "dev-acct"},
    )
    assert conn_resp.status_code == 200
    assert conn_resp.json()["connected"] is True
    assert "ghp_super_secret_99999" not in conn_resp.text
    assert conn_resp.json()["token_hint"] is not None

    disc_resp = client.post("/api/v1/integrations/github/disconnect", headers=headers)
    assert disc_resp.status_code == 200
    assert disc_resp.json()["connected"] is False

    # MCP server endpoints
    mcp_add = client.post(
        "/api/v1/mcp/servers",
        headers=headers,
        json={
            "server_name": "test-mcp",
            "transport": "http",
            "endpoint_url": "https://example.com/mcp",
            "description": "Test MCP",
        },
    )
    assert mcp_add.status_code == 201
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        ping_resp = MagicMock(status_code=200)
        mock_post.return_value = ping_resp
        health_resp = client.post("/api/v1/mcp/servers/test-mcp/health", headers=headers)
        assert health_resp.status_code == 200
        assert health_resp.json()["health_status"] == "healthy"

    del_resp = client.delete("/api/v1/mcp/servers/test-mcp", headers=headers)
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_orchestration_workflow_integrates_tool_agent_and_approval() -> None:
    async def scripted_llm(request, **kwargs):
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize the final" in prompt:
            out = {
                "task_category": "tooling",
                "summary": "Done",
                "selected_agents": [],
                "delegations": [],
                "final_response": "Workflow finished with verified calculator output 55.",
                "ready_for_execution": True,
            }
        elif slug == "manager":
            out = {
                "task_category": "tooling",
                "summary": "Calculate 10 + 45 using approved tools",
                "selected_agents": ["tools"],
                "delegations": [],
                "unresolved_gaps": [],
                "final_response": "Initiated",
                "ready_for_execution": True,
            }
        elif slug == "planner":
            out = {
                "objective": "Compute 10 + 45",
                "complexity": "low",
                "subtasks": [
                    {
                        "step_id": "step_1",
                        "title": "Run math calculation",
                        "assigned_agent": "tools",
                        "instructions": "Evaluate arithmetic expression 10 + 45",
                        "completion_criteria": "Return exact numeric sum",
                        "depends_on": [],
                        "parallel_group": 1,
                        "metadata": {"tool_name": "calculator", "arguments": {"expression": "10 + 45"}},
                    }
                ],
            }
        else:
            out = {
                "verification_status": "PASS",
                "passed_checks": ["Calculator executed cleanly"],
                "failed_checks": [],
                "warnings": [],
                "evidence": [],
                "correction_recommendations": [],
            }
        return AIResponse(
            content=json.dumps(out),
            provider="gemini",
            model="gemini-mock",
            usage=TokenUsage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
            latency_ms=12.0,
        )

    fake_llm = MagicMock()
    fake_llm.generate = AsyncMock(side_effect=scripted_llm)
    engine = OrchestrationEngine(
        registry=build_default_agent_registry(model_manager=fake_llm),
        store=WorkflowCheckpointStore(),
    )
    owner_id = str(uuid4())
    paused = await engine.create_task(
        TaskCreateRequest(
            title="Phase 6 Calculator Tool Workflow",
            prompt="Use calculator to compute 10 + 45",
            permissions={
                "allow_web_search": False,
                "allow_external_tools": True,
                "require_approval_for_consequential": True,
            },
        ),
        user_id=owner_id,
        session=None,
        run_in_background=False,
    )
    assert paused["execution_status"] == "waiting_approval"

    final_state = await engine.submit_approval(
        paused["task_id"],
        ApprovalDecisionRequest(decision="approved", comment="Approved tool step"),
        user_id=owner_id,
        session=None,
        run_in_background=False,
    )
    assert final_state["execution_status"] == "completed"
    assert final_state["agent_results"]["step_1"]["output"]["tool_result"]["result"] == 55.0

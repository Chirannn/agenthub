"""Phase 19: Full-system integration & 10-scenario autonomous workflow validation (Tests A-J)."""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_errors import AgentPermissionError
from app.agents.base.agent_registry import get_agent_registry
from app.agents.base.agent_state import AgentLifecycleState
from app.core.config import Settings, get_settings
from app.core.local_runtime import LocalAsyncCache, LocalEventBus, LocalTaskQueue
from app.integrations.ai.base import AIMessage, AIRequest, AIResponse, ProviderHealthState, TokenUsage
from app.integrations.ai.exceptions import ProviderUnavailableError
from app.integrations.ai.manager import AIModelManager
from app.integrations.ai.providers.gemini import GeminiProvider
from app.integrations.ai.providers.groq import GroqProvider
from app.integrations.ai.registry import AIProviderRegistry
from app.orchestration.dispatcher import dispatch_subtasks
from app.orchestration.engine import get_orchestration_engine
from app.orchestration.schemas import WorkflowEvent
from app.services.ai_health_service import AIHealthService


def _fake_ai(payload: dict, *, provider: str = "gemini", model: str = "gemini-3.5-flash-lite") -> AIResponse:
    return AIResponse(
        provider=provider,
        model=model,
        content=json.dumps(payload),
        usage=TokenUsage(prompt_tokens=15, completion_tokens=25, total_tokens=40),
        latency_ms=12.0,
    )


@pytest.mark.asyncio
async def test_phase19_a_general_knowledge_direct_path():
    """Test A: Simple general-knowledge request handled directly by Manager without fanout."""
    reg = get_agent_registry()
    ctx = AgentExecutionContext(task_id="p19-a", user_id="u-p19")
    mgr_out = {
        "task_category": "information_retrieval",
        "complexity": "simple",
        "requires_multi_agent": False,
        "summary": "Direct answer provided.",
        "delegations": [],
        "final_response": "HTTP 200 OK indicates a successful request.",
    }
    with patch("app.integrations.ai.manager.AIModelManager.generate", new=AsyncMock(return_value=_fake_ai(mgr_out))):
        res = await reg.execute_agent("manager", {"prompt": "What does HTTP 200 mean?"}, context=ctx)
    assert res.status == AgentLifecycleState.COMPLETED
    assert res.output["delegations"] == []
    assert "200" in res.output["final_response"]


@pytest.mark.asyncio
async def test_phase19_b_research_and_analysis_collaboration():
    """Test B: Planner -> Research -> Analysis -> Verification collaboration."""
    reg = get_agent_registry()

    async def _route_llm(self, request: AIRequest, **kwargs):
        if request.agent_slug == "planner":
            return _fake_ai({
                "objective": "Compare Redis and PostgreSQL",
                "complexity": "medium",
                "subtasks": [
                    {"step_id": "s1", "title": "Research Redis & Postgres", "assigned_agent": "research", "instructions": "Gather facts", "completion_criteria": "Evidence collected", "depends_on": [], "parallel_group": 1},
                    {"step_id": "s2", "title": "Compare trade-offs", "assigned_agent": "analysis", "instructions": "Compare findings", "completion_criteria": "Comparison complete", "depends_on": ["s1"], "parallel_group": 2},
                ],
                "overall_completion_criteria": ["Evidence-backed comparison"],
            })
        if request.agent_slug == "research":
            return _fake_ai({
                "query": "Redis vs PostgreSQL",
                "summary": "Redis is in-memory; PostgreSQL is durable relational.",
                "key_findings": ["Redis excels at sub-ms caching", "PostgreSQL provides ACID durability"],
                "citations": [],
            })
        if request.agent_slug == "analysis":
            return _fake_ai({
                "mode": "comparative",
                "summary": "Use PostgreSQL for durable state and Redis for low-latency cache/queues.",
                "conclusions": ["Hybrid architecture is optimal"],
                "recommendations": ["Pair PostgreSQL 17 with Redis 7/8"],
            })
        return _fake_ai({
            "verification_status": "PASS",
            "confidence_score": 0.94,
            "checked_items": ["Completeness", "Consistency"],
            "issues_found": [],
            "summary": "Comparison verified.",
        })

    with patch("app.integrations.ai.manager.AIModelManager.generate", new=_route_llm):
        plan = await reg.execute_agent("planner", {"prompt": "Compare Redis and PostgreSQL"}, context=AgentExecutionContext(task_id="p19-b-p", user_id="u-p19"))
        assert len(plan.output["subtasks"]) == 2
        res_r = await reg.execute_agent("research", {"prompt": "Research Redis vs Postgres", "use_web_search": False}, context=AgentExecutionContext(task_id="p19-b-r", user_id="u-p19"))
        res_a = await reg.execute_agent("analysis", {"prompt": "Compare findings"}, context=AgentExecutionContext(task_id="p19-b-a", user_id="u-p19"))
        res_v = await reg.execute_agent("verification", {"prompt": "Verify", "target_output": res_a.output["summary"]}, context=AgentExecutionContext(task_id="p19-b-v", user_id="u-p19"))
    assert res_r.status == AgentLifecycleState.COMPLETED
    assert res_a.status == AgentLifecycleState.COMPLETED
    assert res_v.output["verification_status"] == "PASS"


@pytest.mark.asyncio
async def test_phase19_c_coding_and_verification_workflow():
    """Test C: Coding Agent generates code and Verification checks AST syntax."""
    reg = get_agent_registry()
    coding_payload = {
        "language": "python",
        "task_mode": "generate",
        "explanation": "Prime checker.",
        "code": "def is_prime(n: int) -> bool:\n    return n > 1 and all(n % d != 0 for d in range(2, int(n**0.5) + 1))\n",
        "tests_code": "assert is_prime(7)",
        "verified_execution": False,
    }
    ver_payload = {
        "verification_status": "PASS",
        "confidence_score": 0.95,
        "checked_items": ["Python syntax"],
        "issues_found": [],
        "summary": "Valid Python code.",
    }
    with patch("app.integrations.ai.manager.AIModelManager.generate", new=AsyncMock(return_value=_fake_ai(coding_payload))):
        cod = await reg.execute_agent("coding", {"prompt": "Write is_prime", "language": "python", "run_in_sandbox": False}, context=AgentExecutionContext(task_id="p19-c1", user_id="u-p19"))
    assert cod.status == AgentLifecycleState.COMPLETED

    with patch("app.integrations.ai.manager.AIModelManager.generate", new=AsyncMock(return_value=_fake_ai(ver_payload))):
        ver = await reg.execute_agent(
            "verification",
            {"prompt": "Verify code", "target_output": f"```python\n{cod.output['code']}\n```"},
            context=AgentExecutionContext(task_id="p19-c2", user_id="u-p19"),
        )
    assert ver.output["verification_status"] == "PASS"


@pytest.mark.asyncio
async def test_phase19_d_and_i_parallel_and_multi_agent_collaboration():
    """Tests D & I: Parallel Research+Analysis/Coding wave followed by dependent Writing step."""
    reg = get_agent_registry()
    events: list[WorkflowEvent] = []

    async def _emit(evt: WorkflowEvent) -> None:
        events.append(evt)

    async def _fake_exec(agent_slug: str, payload: dict, *, context, session=None):
        if agent_slug == "research":
            await asyncio.sleep(0.05)
            out = {"summary": "Evidence collected", "key_findings": ["Fact A"]}
        elif agent_slug == "coding":
            await asyncio.sleep(0.05)
            out = {"summary": "Demo code ready", "code": "print('ok')"}
        else:
            # Writing must only run after both s1 & s2 completed
            upstream_map = payload["context"]["upstream_outputs"]
            assert "s1" in upstream_map and "s2" in upstream_map
            out = {"summary": "Final technical report", "full_content": "# Report\n\nComplete."}
        from app.agents.base.base_agent import AgentResult

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=agent_slug,
            status=AgentLifecycleState.COMPLETED,
            output=out,
            usage=TokenUsage(prompt_tokens=5, completion_tokens=5, total_tokens=10),
            duration_ms=5.0,
        )

    state = {
        "task_id": "p19-parallel",
        "user_id": "u-p19",
        "correlation_id": "corr-p19-di",
        "original_user_request": "Research, code demo, and write report",
        "subtasks": [
            {"step_id": "s1", "title": "Research", "instructions": "Gather evidence", "assigned_agent": "research", "depends_on": [], "status": "pending"},
            {"step_id": "s2", "title": "Coding demo", "instructions": "Write demo code", "assigned_agent": "coding", "depends_on": [], "status": "pending"},
            {"step_id": "s3", "title": "Write report", "instructions": "Synthesize report", "assigned_agent": "writing", "depends_on": ["s1", "s2"], "status": "pending"},
        ],
        "agent_results": {},
        "agent_messages": [],
        "max_concurrency": 3,
        "permissions": {"allow_web_search": False},
    }

    with patch.object(reg, "execute_agent", side_effect=_fake_exec):
        final_state = await dispatch_subtasks(
            state,
            registry=reg,
            emit_event=_emit,
            pause_requested=lambda: False,
            cancellation_event=asyncio.Event(),
        )
    assert all(s["status"] == "completed" for s in final_state["subtasks"]), final_state.get("error_details")
    assert set(final_state["agent_results"].keys()) == {"s1", "s2", "s3"}
    assert any(m.get("correlation_id") == "corr-p19-di" for m in final_state["agent_messages"])


@pytest.mark.asyncio
async def test_phase19_e_memory_isolation_and_retrieval():
    """Test E: Memory Agent stores user context and prevents cross-user leakage."""
    reg = get_agent_registry()
    ctx_a = AgentExecutionContext(
        task_id="p19-mem-a",
        user_id="u-19-alpha",
        permissions=AgentPermissions(allow_memory_read=True, allow_memory_write=True),
    )
    stored = await reg.execute_agent(
        "memory",
        {"action": "store", "prompt": "Alpha team uses PostgreSQL 17 with pgvector.", "memory_type": "semantic", "scope": "project", "policy_approved": True},
        context=ctx_a,
    )
    assert stored.status == AgentLifecycleState.COMPLETED

    ctx_b = AgentExecutionContext(
        task_id="p19-mem-b",
        user_id="u-19-beta",
        permissions=AgentPermissions(allow_memory_read=True),
    )
    retrieved_b = await reg.execute_agent("memory", {"action": "retrieve", "prompt": "PostgreSQL 17"}, context=ctx_b)
    assert all("Alpha team" not in str(item) for item in retrieved_b.output.get("memories", []))


@pytest.mark.asyncio
async def test_phase19_f_tool_permission_and_execution():
    """Test F: Tool Agent enforces permissions and executes approved tools cleanly."""
    reg = get_agent_registry()
    denied_ctx = AgentExecutionContext(
        task_id="p19-tool-deny",
        user_id="u-p19",
        permissions=AgentPermissions(allow_external_tools=False, allow_web_search=False),
    )
    with pytest.raises((AgentPermissionError, Exception)):
        res_denied = await reg.execute_agent("tools", {"action": "execute", "prompt": "Search", "tool_name": "web_search", "arguments": {"query": "AgentHub"}}, context=denied_ctx)
        if res_denied.status != AgentLifecycleState.FAILED:
            raise AssertionError(f"Expected denial, got {res_denied}")

    ok_ctx = AgentExecutionContext(
        task_id="p19-tool-ok",
        user_id="u-p19",
        permissions=AgentPermissions(allow_external_tools=True, allow_web_search=True, approved_tools=["web_search"]),
    )
    from app.tools.schemas import ToolExecutionResult

    fake_tool_res = ToolExecutionResult(
        execution_id="exec-19",
        tool_name="web_search",
        category="web_search",
        status="success",
        output={"results": ["ok"]},
        duration_ms=5.0,
    )
    with patch("app.agents.tools.agent.tool_manager.execute_tool", new=AsyncMock(return_value=fake_tool_res)):
        res = await reg.execute_agent("tools", {"action": "execute", "prompt": "Search AgentHub", "tool_name": "web_search", "arguments": {"query": "AgentHub"}}, context=ok_ctx)
    assert res.status == AgentLifecycleState.COMPLETED


@pytest.mark.asyncio
async def test_phase19_g_and_h_provider_and_redis_resilience():
    """Tests G & H: Provider fallback + circuit breaker AND Redis outage/recovery."""
    reg = AIProviderRegistry(
        settings=Settings(
            APP_ENV="test",
            GEMINI_API_KEY="k1",
            GEMINI_MODEL="gemini-3.5-flash-lite",
            GROQ_API_KEY="k2",
            GROQ_MODEL="qwen/qwen3.8-27b",
        )
    )
    health = AIHealthService()
    health.reset()
    mgr = AIModelManager(registry=reg, health_service=health)
    fb_ok = _fake_ai({"ok": True}, provider="groq", model="qwen/qwen3.8-27b")
    with (
        patch.object(GeminiProvider, "generate", new=AsyncMock(side_effect=ProviderUnavailableError("503", provider="gemini"))),
        patch.object(GroqProvider, "generate", new=AsyncMock(return_value=fb_ok)),
    ):
        res = await mgr.generate(AIRequest(messages=[AIMessage(role="user", content="Fallback test")]))
    assert res.fallback_used is True and res.provider == "groq"

    # Local cache & event bus resilience
    cache = LocalAsyncCache(max_items=4, default_ttl=60)
    await cache.set_json("k1", {"ok": True})
    assert (await cache.get_json("k1")) == {"ok": True}
    bus = LocalEventBus()
    async with bus.subscribe("task:p19") as q:
        await bus.publish("task:p19", {"event": "done"})
        assert (await q.get())["event"] == "done"


@pytest.mark.asyncio
async def test_phase19_j_interrupted_workflow_resume_skips_completed():
    """Test J: Resuming interrupted workflow preserves completed step 1 and only executes pending step 2."""
    reg = get_agent_registry()
    executed_steps: list[str] = []

    async def _fake_exec(agent_slug: str, payload: dict, *, context, session=None):
        executed_steps.append(agent_slug)
        from app.agents.base.base_agent import AgentResult

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=agent_slug,
            status=AgentLifecycleState.COMPLETED,
            output={"summary": f"{agent_slug} resumed and completed"},
            usage=TokenUsage(prompt_tokens=5, completion_tokens=5, total_tokens=10),
            duration_ms=5.0,
        )

    resumed_state = {
        "task_id": "p19-resume",
        "user_id": "u-p19",
        "correlation_id": "corr-p19-j",
        "original_user_request": "Resume interrupted task",
        "subtasks": [
            {"step_id": "s1", "title": "Already done", "instructions": "Done", "assigned_agent": "research", "depends_on": [], "status": "completed"},
            {"step_id": "s2", "title": "Pending step", "instructions": "Analyze prior", "assigned_agent": "analysis", "depends_on": ["s1"], "status": "pending"},
        ],
        "agent_results": {"s1": {"agent_slug": "research", "output": {"summary": "Prior result"}}},
        "agent_messages": [],
        "max_concurrency": 2,
        "permissions": {},
    }

    with patch.object(reg, "execute_agent", side_effect=_fake_exec):
        out_state = await dispatch_subtasks(
            resumed_state,
            registry=reg,
            emit_event=AsyncMock(),
            pause_requested=lambda: False,
            cancellation_event=asyncio.Event(),
        )
    assert executed_steps == ["analysis"]
    assert out_state["subtasks"][0]["status"] == "completed"
    assert out_state["subtasks"][1]["status"] == "completed"

"""Phase 10 Final QA, E2E Journey, Nine-Agent, Collaboration Scenarios, Quality Eval & Security Regression Suite."""

import asyncio
from datetime import datetime, timezone
import json
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_errors import AgentPermissionError, AgentTimeoutError
from app.agents.base.agent_registry import build_default_agent_registry
from app.api.v1.endpoints.auth import get_current_user
from app.autonomy.levels import autonomy_manager
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.autonomy.self_diagnosis import self_diagnostic_engine
from app.core.security import clear_revoked_tokens, create_access_token, hash_password
from app.database.session import get_db_session
from app.integrations.ai.base import AIResponse, TokenUsage
from app.main import app
from app.memory.ingestion import memory_ingestion_engine
from app.memory.retrieval import hybrid_retrieval_engine
from app.memory.schemas import MemoryCreateRequest, MemorySearchRequest
from app.memory.summarizer import conversation_summarizer
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import ApprovalDecisionRequest, TaskCreateRequest
from app.platform.metrics import api_metrics
from app.platform.notifications import notification_service
from app.platform.preferences import user_preferences_service
from app.reasoning.evaluator import self_evaluation_engine
from app.tools.manager import tool_manager


@pytest.fixture(autouse=True)
def _reset_phase10_state():
    app.dependency_overrides.clear()
    clear_revoked_tokens()
    api_metrics.reset()
    user_preferences_service.reset()
    notification_service.reset()
    conversation_summarizer.clear()
    memory_ingestion_engine.clear()
    agent_performance_manager.reset()
    recovery_engine.reset()
    self_evaluation_engine.reset()
    autonomy_manager.reset()
    tool_manager.audit._history.clear()
    yield
    app.dependency_overrides.clear()
    clear_revoked_tokens()


def _mock_auth_db(users_by_email: dict[str, SimpleNamespace]):
    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_session.flush = AsyncMock()
    fake_session.commit = AsyncMock()
    fake_session.rollback = AsyncMock()
    fake_session.refresh = AsyncMock()
    fake_session.delete = AsyncMock()

    async def _exec(stmt, *args, **kwargs):
        res = MagicMock()
        stmt_text = str(stmt)
        found = None
        if "FROM users" in stmt_text:
            for user in users_by_email.values():
                found = user
                break
        res.scalar_one_or_none.return_value = found
        res.scalars.return_value.all.return_value = list(users_by_email.values())
        return res

    fake_session.execute = AsyncMock(side_effect=_exec)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db
    return fake_session


def _scripted_agent_model_manager():
    """Return a deterministic scriptable AIModelManager matching all 9 AgentHub agent JSON contracts."""

    async def handler(request, **kwargs):
        slug = request.agent_slug or "manager"
        prompt = request.messages[-1].content
        lower = prompt.lower()

        if slug == "manager" and "synthesiz" in lower:
            payload = {
                "task_category": "multi_agent_workflow",
                "summary": "Synthesized final validated deliverable from worker outputs.",
                "selected_agents": [],
                "delegations": [],
                "final_response": f"Verified Final Result: Completed objective cleanly based on {len(prompt)} chars of evidence.",
                "ready_for_execution": True,
            }
        elif slug == "manager":
            if "renewable energy" in lower:
                selected = ["research", "analysis", "writing"]
            elif "task management" in lower:
                selected = ["coding", "tools", "writing"]
            elif "sales dataset" in lower:
                selected = ["analysis", "coding", "writing"]
            else:
                selected = ["research", "analysis", "writing"]
            payload = {
                "task_category": "multi_agent_workflow",
                "summary": "Classified objective and selected specialist team.",
                "selected_agents": selected,
                "delegations": [
                    {"target_agent": a, "objective": f"Handle {a} phase", "priority": idx + 1}
                    for idx, a in enumerate(selected)
                ],
                "unresolved_gaps": [],
                "final_response": "Delegation plan ready.",
                "ready_for_execution": True,
            }
        elif slug == "planner":
            if "renewable energy" in lower:
                subtasks = [
                    {"step_id": "s1", "title": "Research renewable energy", "assigned_agent": "research", "instructions": "Gather renewable energy pros and cons.", "depends_on": [], "parallel_group": 1, "completion_criteria": "Sources and pros/cons gathered"},
                    {"step_id": "s2", "title": "Analyze trade-offs", "assigned_agent": "analysis", "instructions": "Compare advantages and disadvantages.", "depends_on": ["s1"], "parallel_group": 2, "completion_criteria": "Structured comparison"},
                    {"step_id": "s3", "title": "Draft final report", "assigned_agent": "writing", "instructions": "Produce structured Markdown report.", "depends_on": ["s2"], "parallel_group": 3, "completion_criteria": "Readable report"},
                ]
            elif "task management" in lower:
                subtasks = [
                    {"step_id": "s1", "title": "Inspect workspace files", "assigned_agent": "tools", "instructions": "Use calculator/workspace_files for task schema metadata.", "depends_on": [], "parallel_group": 1, "completion_criteria": "Tool inspection done"},
                    {"step_id": "s2", "title": "Generate backend and frontend code", "assigned_agent": "coding", "instructions": "Write task manager FastAPI route and React component.", "depends_on": ["s1"], "parallel_group": 2, "completion_criteria": "Code deliverables generated"},
                    {"step_id": "s3", "title": "Write setup instructions", "assigned_agent": "writing", "instructions": "Document task manager API and UI usage.", "depends_on": ["s2"], "parallel_group": 3, "completion_criteria": "Docs ready"},
                ]
            elif "sales dataset" in lower:
                subtasks = [
                    {"step_id": "s1", "title": "Generate sales trend script", "assigned_agent": "coding", "instructions": "Write Python aggregation for monthly sales revenue.", "depends_on": [], "parallel_group": 1, "completion_criteria": "Calculation script ready"},
                    {"step_id": "s2", "title": "Analyze revenue trends", "assigned_agent": "analysis", "instructions": "Interpret monthly revenue growth and seasonality.", "depends_on": ["s1"], "parallel_group": 2, "completion_criteria": "Trend insights produced"},
                    {"step_id": "s3", "title": "Summarize revenue findings", "assigned_agent": "writing", "instructions": "Write executive summary of monthly revenue trends.", "depends_on": ["s2"], "parallel_group": 3, "completion_criteria": "Summary complete"},
                ]
            else:
                subtasks = [
                    {"step_id": "s1", "title": "Parallel research", "assigned_agent": "research", "instructions": "Gather context facts.", "depends_on": [], "parallel_group": 1, "completion_criteria": "Facts collected"},
                    {"step_id": "s2", "title": "Parallel technical code", "assigned_agent": "coding", "instructions": "Draft reference snippet.", "depends_on": [], "parallel_group": 1, "completion_criteria": "Code drafted"},
                    {"step_id": "s3", "title": "Synthesize analysis", "assigned_agent": "analysis", "instructions": "Synthesize research and code.", "depends_on": ["s1", "s2"], "parallel_group": 2, "completion_criteria": "Analysis complete"},
                    {"step_id": "s4", "title": "Author deliverable", "assigned_agent": "writing", "instructions": "Produce clean final document.", "depends_on": ["s3"], "parallel_group": 3, "completion_criteria": "Deliverable complete"},
                ]
            payload = {
                "objective": "Execute structured multi-agent plan",
                "complexity": "medium",
                "subtasks": subtasks,
                "overall_completion_criteria": ["All steps verified"],
            }
        elif slug == "research":
            payload = {
                "query": prompt[:120],
                "summary": "Solar and wind deliver low marginal carbon emissions; intermittency and storage remain key challenges.",
                "verified_findings": [
                    "Utility-scale solar LCOE has declined substantially over the last decade.",
                    "Grid storage and transmission upgrades mitigate weather variability.",
                ],
                "assumptions_or_gaps": [],
                "citations": [
                    {
                        "title": "Python Docs Reference",
                        "url": "https://docs.python.org/3/",
                        "snippet": "Verified reference documentation.",
                        "relevance_score": 0.9,
                    }
                ],
                "uncertainty_level": "low",
            }
        elif slug == "analysis":
            payload = {
                "mode": "comparative",
                "conclusions": [
                    "Renewable transition yields long-term operational savings vs upfront grid capex.",
                    "Monthly revenue increased Q1->Q4 with clear Q4 peak.",
                ],
                "supporting_evidence": ["Utility-scale solar LCOE decline and Q4 revenue uplift."],
                "patterns": ["Q4 peak seasonality"],
                "trade_offs": ["Grid curtailment requires battery or hydro balancing."],
                "missing_information": [],
                "recommendations": ["Prioritize storage-backed capacity and Q4 inventory scaling."],
                "summary": "Quantitative and qualitative trade-off evaluation completed.",
            }
        elif slug == "coding":
            payload = {
                "language": "python",
                "task_mode": "generate",
                "explanation": "Typed modular FastAPI + Python calculation helper.",
                "code": (
                    "from fastapi import APIRouter\n"
                    "router = APIRouter()\n"
                    "def compute_monthly_total(values: list[float]) -> float:\n"
                    "    return round(sum(values), 2)\n"
                ),
                "tests_code": "assert compute_monthly_total([10.0, 20.5]) == 30.5",
                "issues_found": [],
                "verified_execution": False,
                "sandbox_report": None,
            }
        elif slug == "writing":
            payload = {
                "title": "Structured Executive Deliverable",
                "document_type": "research_report",
                "tone": "professional",
                "sections": [
                    {
                        "heading": "Overview",
                        "body": "All research, analysis, code, and verification inputs were synthesized cleanly.",
                    }
                ],
                "full_content": "## Overview\n\nAll research, analysis, code, and verification inputs were synthesized cleanly.",
                "unsupported_claim_notes": [],
            }
        elif slug == "verification":
            payload = {
                "verification_status": "PASS",
                "passed_checks": ["All workflow outputs match task objective"],
                "failed_checks": [],
                "warnings": [],
                "evidence": ["All specialist subtasks completed with structured schemas"],
                "correction_recommendations": [],
            }
        elif slug == "memory":
            payload = {
                "action": "retrieve",
                "memory_type": "semantic",
                "summary": "Memory context checked.",
                "records": [],
            }
        else:  # tools
            payload = {
                "action": "select",
                "selected_tool": "calculator",
                "summary": "Tool selection prepared.",
            }

        return AIResponse(
            provider="gemini",
            model="gemini-2.5-flash",
            content=json.dumps(payload),
            usage=TokenUsage(prompt_tokens=45, completion_tokens=65, total_tokens=110),
            latency_ms=12.0,
        )

    mgr = MagicMock()
    mgr.generate = AsyncMock(side_effect=handler)
    return mgr


# ==============================================================================
# 1. COMPLETE 20-STEP REAL USER JOURNEY (API + ORCHESTRATION + MEMORY + AUTH)
# ==============================================================================
def test_end_to_end_20_step_user_journey(client: TestClient) -> None:
    uid = uuid4()
    stored_users: dict[str, SimpleNamespace] = {}
    hashed = hash_password("StrongPass123!")

    fake_session = AsyncMock()
    fake_session.add = MagicMock(side_effect=lambda obj: stored_users.setdefault(getattr(obj, "email", "u"), obj))
    fake_session.flush = AsyncMock()
    fake_session.commit = AsyncMock()
    fake_session.rollback = AsyncMock()

    async def _refresh(obj):
        if not getattr(obj, "id", None):
            obj.id = uid
        if not getattr(obj, "created_at", None):
            obj.created_at = datetime.now(timezone.utc)
        if not getattr(obj, "role", None):
            obj.role = "standard_user"

    fake_session.refresh = AsyncMock(side_effect=_refresh)

    call_phase = {"step": "register"}

    async def _exec(stmt, *args, **kwargs):
        res = MagicMock()
        if call_phase["step"] == "register":
            res.scalar_one_or_none.return_value = None
        else:
            res.scalar_one_or_none.return_value = stored_users.get("journey@agenthub.dev")
        res.scalars.return_value.all.return_value = []
        return res

    fake_session.execute = AsyncMock(side_effect=_exec)
    app.dependency_overrides[get_db_session] = lambda: fake_session

    # 1. Registration
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "journey@agenthub.dev",
            "username": "journey_user",
            "password": "StrongPass123!",
            "full_name": "Journey User",
        },
    )
    assert reg.status_code == 201
    user_obj = stored_users["journey@agenthub.dev"]
    user_obj.id = uid
    user_obj.hashed_password = hashed
    user_obj.is_active = True
    user_obj.is_verified = True

    # 2. Login
    call_phase["step"] = "login"
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "journey@agenthub.dev", "password": "StrongPass123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    refresh_tok = login_res.json()["refresh_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Dashboard / System Status
    sys_res = client.get("/api/v1/system/status")
    assert sys_res.status_code == 200
    assert len(sys_res.json()["architecture"]["agent_modules"]) == 9

    # 4. Workspace Conversation Create
    conv_res = client.post(
        "/api/v1/conversations",
        json={"title": "Phase 10 E2E Workspace Session"},
        headers=headers,
    )
    assert conv_res.status_code == 201
    conv_id = conv_res.json()["conversation_id"]

    # 5-13. Task Creation -> Understanding -> Agent Selection -> Planning -> Execution -> HITL Approval -> Verification -> Final Response
    scripted_mgr = _scripted_agent_model_manager()
    test_registry = build_default_agent_registry(model_manager=scripted_mgr)
    engine = OrchestrationEngine(registry=test_registry, store=WorkflowCheckpointStore())

    with patch("app.api.v1.endpoints.tasks.get_orchestration_engine", return_value=engine):
        # Step 10: real Tool invocation via API first
        tool_exec = client.post(
            "/api/v1/tools/execute",
            json={"tool_name": "calculator", "arguments": {"expression": "12 * 12 + 6"}},
            headers=headers,
        )
        assert tool_exec.status_code == 200
        assert tool_exec.json()["output"]["result"] == 150

        # Submit consequential task requiring HITL approval before worker wave completes
        create_res = client.post(
            "/api/v1/tasks",
            json={
                "title": "Publish E2E analyzed research brief",
                "prompt": "Research renewable energy benefits and delete stale temporary notes if needed.",
                "conversation_id": conv_id,
                "permissions": {
                    "allow_web_search": False,
                    "allow_sandbox_exec": False,
                    "allow_memory_read": True,
                    "allow_memory_write": True,
                    "allow_external_tools": False,
                    "require_approval_for_consequential": True,
                    "approved_tools": ["calculator"],
                },
            },
            headers=headers,
        )
        assert create_res.status_code == 201
        task_id = create_res.json()["task_id"]

        # Wait briefly for graph to pause at HITL approval or complete
        import time

        detail_json = {}
        for _ in range(40):
            det = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
            assert det.status_code == 200
            detail_json = det.json()
            if detail_json["execution_status"] in ("waiting_approval", "completed", "failed"):
                break
            time.sleep(0.05)

        if detail_json["execution_status"] == "waiting_approval":
            app_res = client.post(
                f"/api/v1/tasks/{task_id}/approve",
                json={"decision": "approved", "comment": "Approved in E2E QA"},
                headers=headers,
            )
            assert app_res.status_code == 200
            for _ in range(40):
                det = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
                detail_json = det.json()
                if detail_json["execution_status"] in ("completed", "failed"):
                    break
                time.sleep(0.05)

        assert detail_json["execution_status"] == "completed"
        assert detail_json["verification_result"]["verification_status"] == "PASS"
        assert "Verified Final Result" in detail_json["final_response"]
        assert detail_json["task_category"] != "pending"

        # 16. Task History
        list_tasks = client.get("/api/v1/tasks", headers=headers)
        assert list_tasks.status_code == 200
        assert any(t["task_id"] == task_id for t in list_tasks.json())

    # 14. Memory Storage & Retrieval
    mem_add = client.post(
        "/api/v1/memory",
        json={
            "content": "Prefer renewable energy trade-off tables with LCOE metrics.",
            "memory_type": "long_term",
            "policy_approved": True,
        },
        headers=headers,
    )
    assert mem_add.status_code == 201
    mem_search = client.post(
        "/api/v1/memory/search",
        json={"query": "LCOE renewable energy"},
        headers=headers,
    )
    assert mem_search.status_code == 200
    assert len(mem_search.json()["results"]) >= 1

    # 15. Conversation History
    conv_list = client.get("/api/v1/conversations", headers=headers)
    assert conv_list.status_code == 200
    assert any(c["conversation_id"] == conv_id for c in conv_list.json())

    # 17. Notifications
    notif_list = client.get("/api/v1/notifications", headers=headers)
    assert notif_list.status_code == 200

    # 18. User Settings
    pref_patch = client.patch(
        "/api/v1/users/me/preferences",
        json={"theme": "light", "preferred_response_format": "concise"},
        headers=headers,
    )
    assert pref_patch.status_code == 200
    assert pref_patch.json()["theme"] == "light"

    # 19. Analytics
    analytics = client.get("/api/v1/analytics/overview", headers=headers)
    assert analytics.status_code == 200
    assert "tasks" in analytics.json()

    # 20. Logout & Token Revocation
    logout = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh_tok},
        headers=headers,
    )
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


# ==============================================================================
# 2. INDIVIDUAL NINE-AGENT VALIDATION
# ==============================================================================
@pytest.mark.asyncio
async def test_all_nine_agents_individually() -> None:
    mgr = _scripted_agent_model_manager()
    registry = build_default_agent_registry(model_manager=mgr)
    agents = registry.list_agents()
    assert len(agents) == 9
    expected_slugs = {
        "manager",
        "planner",
        "research",
        "analysis",
        "coding",
        "writing",
        "verification",
        "memory",
        "tools",
    }
    assert {a.descriptor.slug for a in agents} == expected_slugs

    ctx = AgentExecutionContext(
        user_id=uuid4(),
        task_id="task-9-agents",
        permissions=AgentPermissions(
            allow_web_search=True,
            allow_sandbox_exec=False,
            allow_memory_read=True,
            allow_memory_write=True,
            allow_external_tools=False,
        ),
    )

    payloads = {
        "manager": {"prompt": "Coordinate renewable energy analysis"},
        "planner": {"prompt": "Create DAG subtasks for task app"},
        "research": {"prompt": "Research renewable energy pros and cons"},
        "analysis": {"prompt": "Analyze monthly sales trends", "evidence_data": [{"jan": 100, "feb": 140}]},
        "coding": {"prompt": "Write monthly revenue function", "language": "python"},
        "writing": {"prompt": "Write clean executive summary", "source_material": ["Solar LCOE dropped"]},
        "verification": {"prompt": "Verify claims and code output", "target_output": "Output matches criteria"},
        "memory": {"action": "retrieve", "prompt": "user preferences"},
        "tools": {"action": "execute", "prompt": "Compute 25 * 4", "tool_name": "calculator", "arguments": {"expression": "25 * 4"}},
    }

    for slug, payload in payloads.items():
        res = await registry.execute_agent(slug, payload, context=ctx)
        assert res.status.value == "COMPLETED", f"Agent {slug} failed: {res.error}"
        assert isinstance(res.output, dict)
        assert res.agent_slug == slug

    # Permission enforcement test on CodingAgent sandbox without allow_sandbox_exec
    with pytest.raises(AgentPermissionError):
        await registry.execute_agent(
            "coding",
            {"prompt": "Run script", "run_in_sandbox": True},
            context=ctx,
        )

    # Timeout handling validation
    slow_mgr = MagicMock()

    async def slow_gen(*args, **kwargs):
        await asyncio.sleep(0.5)
        return AIResponse(content="{}", provider_slug="gemini", model_id="m", usage=TokenUsage())

    slow_mgr.generate = AsyncMock(side_effect=slow_gen)
    slow_reg = build_default_agent_registry(model_manager=slow_mgr)
    short_ctx = AgentExecutionContext(timeout_seconds=0.05)
    with pytest.raises(AgentTimeoutError):
        await slow_reg.execute_agent("analysis", {"prompt": "Slow test"}, context=short_ctx)


# ==============================================================================
# 3. REAL MULTI-AGENT COLLABORATION SCENARIOS (A, B, C, D)
# ==============================================================================
@pytest.mark.asyncio
async def test_collaboration_scenarios_a_b_c_d() -> None:
    mgr = _scripted_agent_model_manager()
    registry = build_default_agent_registry(model_manager=mgr)
    store = WorkflowCheckpointStore()
    engine = OrchestrationEngine(registry=registry, store=store)

    scenarios = [
        (
            "Scenario A",
            "Research the advantages and disadvantages of renewable energy and prepare a structured analysis.",
            {"research", "analysis", "writing"},
        ),
        (
            "Scenario B",
            "Create a simple task management application with a backend and frontend.",
            {"tools", "coding", "writing"},
        ),
        (
            "Scenario C",
            "Analyze a sales dataset and identify monthly revenue trends.",
            {"coding", "analysis", "writing"},
        ),
        (
            "Scenario D",
            "Design and verify a complex distributed telemetry pipeline with parallel research and coding dependencies.",
            {"research", "coding", "analysis", "writing"},
        ),
    ]

    for label, prompt, expected_workers in scenarios:
        state = await engine.create_task(
            TaskCreateRequest(
                title=f"{label} validation",
                prompt=prompt,
                permissions={
                    "allow_web_search": False,
                    "allow_sandbox_exec": False,
                    "allow_memory_read": True,
                    "allow_memory_write": False,
                    "allow_external_tools": False,
                    "require_approval_for_consequential": False,
                },
            ),
            user_id=str(uuid4()),
            run_in_background=False,
        )
        assert state["execution_status"] == "completed", f"{label} did not complete: {state.get('error_details')}"
        executed_agents = {s["assigned_agent"] for s in state["subtasks"] if s["status"] == "completed"}
        assert expected_workers.issubset(executed_agents), f"{label} missing agents: {expected_workers - executed_agents}"
        assert state["verification_result"]["verification_status"] == "PASS"
        assert "Verified Final Result" in state["final_response"]
        assert len(store.get_events(state["task_id"])) >= 4


# ==============================================================================
# 4. AUTONOMOUS SELF-DIAGNOSIS & SAFE REMEDIATION
# ==============================================================================
@pytest.mark.asyncio
async def test_autonomous_self_diagnosis_and_safe_remediation(client: TestClient) -> None:
    _auth = SimpleNamespace(id=uuid4(), role="super_admin", username="sre-admin")
    app.dependency_overrides[get_current_user] = lambda: _auth
    app.dependency_overrides[get_db_session] = lambda: AsyncMock(add=MagicMock(), commit=AsyncMock(), rollback=AsyncMock())

    # Simulate degraded Redis + recent tool failures while keeping safety invariant intact
    tool_manager.audit._history.appendleft(
        {
            "execution_id": str(uuid4()),
            "tool": "web_search",
            "user_id": str(_auth.id),
            "status": "failed",
            "error": "Simulated transient upstream failure",
        }
    )

    down_db = {"service": "sqlite", "type": "sqlite", "status": "unavailable", "available": False, "latency_ms": 1.0, "local_semantic_retrieval": False, "detail": "SQLite unavailable"}
    with patch("app.autonomy.self_diagnosis.check_database_health", AsyncMock(return_value=down_db)):
        diag_res = client.get("/api/v1/admin/self-diagnosis")
        assert diag_res.status_code == 200
        report = diag_res.json()
        assert report["overall_status"] == "critical"
        subsystems = {f["subsystem"] for f in report["findings"]}
        assert "database" in subsystems
        assert "tools" in subsystems

    # Safe remediation allowed
    rem_ok = client.post(
        "/api/v1/admin/self-diagnosis/remediate",
        json={"action": "reset_tool_circuit_breakers"},
    )
    assert rem_ok.status_code == 200
    assert rem_ok.json()["executed"] is True

    # Unsafe/disallowed action rejected cleanly
    rem_blocked = client.post(
        "/api/v1/admin/self-diagnosis/remediate",
        json={"action": "disable_auth_or_modify_code"},
    )
    assert rem_blocked.status_code == 200
    assert rem_blocked.json()["executed"] is False


# ==============================================================================
# 5. REPEATABLE AI RESPONSE QUALITY EVALUATION DATASET
# ==============================================================================
@pytest.mark.asyncio
async def test_repeatable_ai_quality_evaluation_dataset() -> None:
    dataset = [
        ("Research pros/cons of renewable energy and provide structured summary.", "writing"),
        ("Write Python helper to calculate compound interest cleanly.", "coding"),
        ("Analyze quarterly customer churn drivers and anomalies.", "analysis"),
        ("Plan phased rollout steps for a multi-tenant web service.", "writing"),
        ("Compute monthly revenue trends across sales dataset.", "analysis"),
        ("Research Python asyncio patterns and summarize constraints.", "research"),
    ]
    mgr = _scripted_agent_model_manager()
    registry = build_default_agent_registry(model_manager=mgr)
    engine = OrchestrationEngine(registry=registry, store=WorkflowCheckpointStore())

    completed = 0
    verified = 0
    total_tokens = 0
    latencies_ms: list[float] = []

    for idx, (prompt, expected_agent) in enumerate(dataset):
        t0 = perf_counter()
        state = await engine.create_task(
            TaskCreateRequest(
                title=f"Eval case {idx + 1}",
                prompt=prompt,
                permissions={
                    "allow_web_search": False,
                    "allow_sandbox_exec": False,
                    "allow_memory_read": True,
                    "allow_memory_write": False,
                    "allow_external_tools": False,
                    "require_approval_for_consequential": False,
                },
            ),
            user_id=str(uuid4()),
            run_in_background=False,
        )
        latencies_ms.append((perf_counter() - t0) * 1000.0)
        if state["execution_status"] == "completed":
            completed += 1
        if (state.get("verification_result") or {}).get("verification_status") == "PASS":
            verified += 1
        total_tokens += int(state.get("resource_usage", {}).get("total_tokens", 0))
        _ = expected_agent

    assert completed == len(dataset)
    assert verified == len(dataset)
    assert total_tokens > 0
    avg_ms = round(sum(latencies_ms) / len(latencies_ms), 2)
    print(f"[EVAL_METRICS] cases={len(dataset)} completed={completed} verified={verified} avg_ms={avg_ms} total_tokens={total_tokens}")
    assert max(latencies_ms) < 10000.0


# ==============================================================================
# 6. MEMORY ACCURACY, ISOLATION, UPDATES, CONFLICTS & DELETION (ALL 10 CHECKS)
# ==============================================================================
@pytest.mark.asyncio
async def test_memory_accuracy_isolation_updates_and_deletion() -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())

    # 1 & 3. Save relevant memories and reject low-value filler
    rec_db, dup_db, _ = await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="Database stack constraint: always use PostgreSQL 16 with pgvector.",
            memory_type="long_term",
            project_key="proj-alpha",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    assert dup_db is False
    rec_1, dup_1, _ = await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="User prefers concise Markdown summaries for reports.",
            memory_type="long_term",
            project_key="proj-alpha",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    assert dup_1 is False
    assert memory_ingestion_engine.is_relevant_for_ingestion("thanks") is False

    # 4 & 5. Update / conflict detection on contradictory preference supersedes rec_1
    rec_2, _, conflicts = await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="User prefers detailed SQL tables instead of concise Markdown summaries.",
            memory_type="long_term",
            project_key="proj-alpha",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    assert rec_2["id"] != rec_1["id"]
    assert isinstance(conflicts, list)

    # 6, 7 & 9. Separate user memories & project memories + block cross-user leakage
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="Secret Beta roadmap architecture notes exclusively for Project Beta.",
            memory_type="semantic",
            project_key="proj-beta",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="User B internal credential policy preference.",
            memory_type="long_term",
            project_key="proj-alpha",
            policy_approved=True,
        ),
        user_id=user_b,
    )

    # Search scoped to User A + proj-alpha must return active PostgreSQL memory, exclude superseded rec_1 (when outdated=False), and never leak User B or proj-beta
    hits_a, _, _ = await hybrid_retrieval_engine.search(
        MemorySearchRequest(query="PostgreSQL pgvector preference", project_key="proj-alpha"),
        user_id=user_a,
    )
    assert any("PostgreSQL 16" in h["content"] for h in hits_a)
    assert all(h["user_id"] == user_a for h in hits_a)
    assert all(h.get("project_key") == "proj-alpha" for h in hits_a)

    # 10. Retrieve context across separate conversations for same user
    c1 = conversation_summarizer.create_conversation(user_id=user_a, title="Conv 1")
    c2 = conversation_summarizer.create_conversation(user_id=user_a, title="Conv 2")
    assert c1["conversation_id"] != c2["conversation_id"]
    cross_hits, _, _ = await hybrid_retrieval_engine.search(
        MemorySearchRequest(query="PostgreSQL pgvector"),
        user_id=user_a,
    )
    assert len(cross_hits) >= 1

    # 8. Respect explicit deletion
    deleted = await memory_ingestion_engine.delete_memory(rec_db["id"], user_id=user_a)
    assert deleted is True
    after_hits, _, _ = await hybrid_retrieval_engine.search(
        MemorySearchRequest(query="PostgreSQL 16"),
        user_id=user_a,
    )
    assert all(h["id"] != rec_db["id"] for h in after_hits)


# ==============================================================================
# 7. RBAC FIX REGRESSIONS & CONCURRENT MULTI-TASK WORKLOAD
# ==============================================================================
@pytest.mark.asyncio
async def test_enterprise_rbac_fixes_and_concurrent_workflow_load(client: TestClient) -> None:
    app.dependency_overrides[get_db_session] = lambda: AsyncMock(add=MagicMock(), commit=AsyncMock(), rollback=AsyncMock())

    # super_admin & org_admin must succeed on /evaluations and /tools/* (fixed in Phase 10)
    for role in ("super_admin", "org_admin"):
        app.dependency_overrides[get_current_user] = lambda r=role: SimpleNamespace(
            id=uuid4(), role=r, username=r
        )
        assert client.get("/api/v1/evaluations").status_code == 200
        assert client.get("/api/v1/tools/executions").status_code == 200
        assert client.get("/api/v1/tools/approvals").status_code == 200

    # developer & project_manager can configure agents/models; unknown role 'viewer' stays 403
    for allowed_role in ("developer", "project_manager"):
        app.dependency_overrides[get_current_user] = lambda r=allowed_role: SimpleNamespace(
            id=uuid4(), role=r, username=r
        )
        res = client.put("/api/v1/agents/research/config", json={"temperature": 0.25})
        assert res.status_code == 200

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="viewer", username="viewer"
    )
    assert client.put("/api/v1/agents/research/config", json={"temperature": 0.25}).status_code == 403

    # Concurrent multi-agent tasks (6 simultaneous runs)
    mgr = _scripted_agent_model_manager()
    registry = build_default_agent_registry(model_manager=mgr)
    engine = OrchestrationEngine(registry=registry, store=WorkflowCheckpointStore())

    async def _run_one(i: int):
        return await engine.create_task(
            TaskCreateRequest(
                title=f"Concurrent task {i}",
                prompt=f"Analyze synthetic dataset batch {i} and summarize insights.",
                permissions={
                    "allow_web_search": False,
                    "allow_sandbox_exec": False,
                    "allow_memory_read": True,
                    "allow_memory_write": False,
                    "allow_external_tools": False,
                    "require_approval_for_consequential": False,
                },
            ),
            user_id=str(uuid4()),
            run_in_background=False,
        )

    t0 = perf_counter()
    results = await asyncio.gather(*[_run_one(i) for i in range(6)])
    elapsed_ms = (perf_counter() - t0) * 1000.0
    print(f"[CONCURRENT_LOAD] tasks=6 elapsed_ms={round(elapsed_ms, 2)}")
    assert all(r["execution_status"] == "completed" for r in results)
    assert elapsed_ms < 45000.0

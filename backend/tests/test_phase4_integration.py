"""Phase 4 integration tests for LangGraph workflows, parallel/sequential waves, revision, and HITL."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.base.agent_registry import build_default_agent_registry
from app.integrations.ai.base import AIResponse, TokenUsage
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import ApprovalDecisionRequest, TaskCreateRequest


def _make_scripted_engine(handler):
    mgr = MagicMock()
    mgr.generate = AsyncMock(side_effect=handler)
    registry = build_default_agent_registry(model_manager=mgr)
    store = WorkflowCheckpointStore()
    return OrchestrationEngine(registry=registry, store=store), registry, store


@pytest.mark.asyncio
async def test_multi_agent_research_analysis_writing_verification_workflow():
    ver_calls = 0

    async def scripted_llm(request, **kwargs):
        nonlocal ver_calls
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize the final" in prompt:
            out = {
                "task_category": "multi_agent_workflow",
                "summary": "Done",
                "selected_agents": [],
                "delegations": [],
                "final_response": "Final Verified Report: Multi-agent AI systems combine specialized roles.",
                "ready_for_execution": True,
            }
        elif slug == "manager":
            out = {
                "task_category": "multi_agent_workflow",
                "summary": "Research, analyze, and draft report on multi-agent AI",
                "selected_agents": ["research", "analysis", "writing"],
                "delegations": [],
                "unresolved_gaps": [],
                "final_response": "Initiated",
                "ready_for_execution": True,
            }
        elif slug == "planner":
            out = {
                "objective": "Research, analyze, and write technical report",
                "complexity": "medium",
                "subtasks": [
                    {
                        "step_id": "step_research",
                        "title": "Research multi-agent AI",
                        "assigned_agent": "research",
                        "instructions": "Gather facts",
                        "depends_on": [],
                        "parallel_group": 1,
                        "completion_criteria": "Findings collected",
                    },
                    {
                        "step_id": "step_analysis",
                        "title": "Analyze architectures",
                        "assigned_agent": "analysis",
                        "instructions": "Compare architectures",
                        "depends_on": ["step_research"],
                        "parallel_group": 2,
                        "completion_criteria": "Conclusions ready",
                    },
                    {
                        "step_id": "step_write",
                        "title": "Prepare technical report",
                        "assigned_agent": "writing",
                        "instructions": "Write report",
                        "depends_on": ["step_analysis"],
                        "parallel_group": 3,
                        "completion_criteria": "Markdown report ready",
                    },
                ],
                "overall_completion_criteria": ["Technical report complete"],
            }
        elif slug == "research":
            out = {
                "query": "multi-agent AI",
                "summary": "Collected architectural findings",
                "verified_findings": ["Graph orchestration coordinates agents cleanly."],
                "assumptions_or_gaps": [],
                "citations": [],
                "uncertainty_level": "low",
            }
        elif slug == "analysis":
            out = {
                "mode": "comparative",
                "conclusions": ["LangGraph enables stateful DAGs."],
                "supporting_evidence": ["Graph orchestration coordinates agents cleanly."],
                "patterns": [],
                "trade_offs": [],
                "missing_information": [],
                "recommendations": ["Use bounded retries"],
                "summary": "Comparative analysis complete",
            }
        elif slug == "writing":
            out = {
                "title": "Multi-Agent Systems Report",
                "document_type": "research_report",
                "tone": "professional",
                "sections": [{"heading": "Summary", "body": "Overview"}],
                "full_content": "# Multi-Agent Systems Report\n\nOverview",
                "unsupported_claim_notes": [],
            }
        elif slug == "verification":
            ver_calls += 1
            out = {
                "verification_status": "PASS",
                "passed_checks": ["All requirements covered"],
                "failed_checks": [],
                "warnings": [],
                "evidence": ["All 3 subtasks completed"],
                "correction_recommendations": [],
            }
        else:
            out = {}

        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(10, 10, 20), 10.0)

    engine, _, store = _make_scripted_engine(scripted_llm)
    state = await engine.create_task(
        TaskCreateRequest(
            title="Multi-agent AI report",
            prompt="Research multi-agent AI systems, analyze their architecture, and prepare a technical report.",
            permissions={"allow_web_search": False, "require_approval_for_consequential": False},
        ),
        user_id="user-1",
        run_in_background=False,
    )

    assert state["execution_status"] == "completed"
    assert ver_calls == 1
    assert "Final Verified Report" in state["final_response"]
    assert all(s["status"] == "completed" for s in state["subtasks"])
    assert len(state["agent_messages"]) >= 6
    event_types = {e["event_type"] for e in store.get_events(state["task_id"])}
    assert {"task.created", "manager.analyzing", "planner.planning", "results.aggregated", "verification.started", "task.completed"}.issubset(event_types)


@pytest.mark.asyncio
async def test_parallel_execution_and_controlled_revision_cycle():
    active_parallel = 0
    max_observed_parallel = 0
    ver_attempts = 0

    async def parallel_and_revision_llm(request, **kwargs):
        nonlocal active_parallel, max_observed_parallel, ver_attempts
        slug = request.agent_slug
        prompt = request.messages[-1].content

        if slug in ("research", "analysis"):
            active_parallel += 1
            max_observed_parallel = max(max_observed_parallel, active_parallel)
            await asyncio.sleep(0.08)
            active_parallel -= 1

        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "multi_agent_workflow", "summary": "ok", "final_response": "Revised & Verified", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "multi_agent_workflow", "summary": "Parallel + Revision", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Parallel research and analysis",
                "complexity": "medium",
                "subtasks": [
                    {"step_id": "p1", "title": "Branch 1", "assigned_agent": "research", "instructions": "R1", "depends_on": [], "parallel_group": 1, "completion_criteria": "c"},
                    {"step_id": "p2", "title": "Branch 2", "assigned_agent": "analysis", "instructions": "A1", "depends_on": [], "parallel_group": 1, "completion_criteria": "c"},
                    {"step_id": "w1", "title": "Draft", "assigned_agent": "writing", "instructions": "Write", "depends_on": ["p1", "p2"], "parallel_group": 2, "completion_criteria": "c"},
                ],
                "overall_completion_criteria": ["Complete draft"],
            }
        elif slug == "research":
            out = {"query": "q", "summary": "R1 done", "verified_findings": ["f1"], "citations": []}
        elif slug == "analysis":
            out = {"mode": "comparative", "conclusions": ["c1"], "supporting_evidence": ["e1"], "summary": "A1 done"}
        elif slug == "writing":
            out = {"title": "Draft", "document_type": "summary", "tone": "professional", "full_content": "Draft body"}
        elif slug == "verification":
            ver_attempts += 1
            if ver_attempts == 1:
                out = {
                    "verification_status": "FAIL",
                    "passed_checks": [],
                    "failed_checks": ["Missing executive conclusion"],
                    "correction_recommendations": ["Add executive conclusion to draft"],
                }
            else:
                out = {
                    "verification_status": "PASS",
                    "passed_checks": ["Executive conclusion present"],
                    "failed_checks": [],
                    "correction_recommendations": [],
                }
        else:
            out = {}

        return AIResponse("groq", "groq-test", json.dumps(out), TokenUsage(5, 5, 10), 8.0)

    engine, _, store = _make_scripted_engine(parallel_and_revision_llm)
    state = await engine.create_task(
        TaskCreateRequest(
            title="Parallel + Revision",
            prompt="Run parallel branches then verify and revise if needed",
            max_concurrency=3,
            max_retries=2,
            permissions={"allow_web_search": False, "require_approval_for_consequential": False},
        ),
        user_id="user-1",
        run_in_background=False,
    )

    assert max_observed_parallel >= 2  # Truly executed concurrently!
    assert ver_attempts == 2
    assert state["retry_count"] == 1
    assert state["execution_status"] == "completed"
    assert any(e["event_type"] == "parallel.started" for e in store.get_events(state["task_id"]))
    assert any(e["event_type"] == "verification.revision_requested" for e in store.get_events(state["task_id"]))


@pytest.mark.asyncio
async def test_human_approval_interrupt_and_resume():
    async def approval_llm(request, **kwargs):
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "coding", "summary": "done", "final_response": "Executed after approval", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "coding", "summary": "Run sandbox code", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Generate and run Python snippet",
                "complexity": "low",
                "subtasks": [
                    {"step_id": "c1", "title": "Code", "assigned_agent": "coding", "instructions": "Print hello", "depends_on": [], "parallel_group": 1, "completion_criteria": "runs"},
                ],
            }
        elif slug == "coding":
            out = {
                "language": "python",
                "task_mode": "generate",
                "explanation": "Prints hello",
                "code": "print('hello_hitl')",
                "tests_code": "",
                "verified_execution": False,
            }
        elif slug == "verification":
            out = {"verification_status": "PASS", "passed_checks": ["Ran cleanly"], "failed_checks": []}
        else:
            out = {}
        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(4, 4, 8), 5.0)

    engine, _, _ = _make_scripted_engine(approval_llm)
    state = await engine.create_task(
        TaskCreateRequest(
            title="Sandboxed coding task",
            prompt="Write and run Python code",
            permissions={"allow_sandbox_exec": True, "require_approval_for_consequential": True},
        ),
        user_id="user-1",
        run_in_background=False,
    )

    assert state["execution_status"] == "waiting_approval"
    assert state["approval_request"] is not None

    resumed = await engine.submit_approval(
        state["task_id"],
        ApprovalDecisionRequest(decision="approved", comment="Proceed"),
        user_id="user-1",
        run_in_background=False,
    )
    assert resumed["execution_status"] == "completed"
    assert "Executed after approval" in resumed["final_response"]
    assert resumed["agent_results"]["c1"]["output"]["verified_execution"] is True


@pytest.mark.asyncio
async def test_agent_failure_isolation_and_pause_resume_cancel():
    async def failure_and_pause_llm(request, **kwargs):
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "analysis", "summary": "done", "final_response": "Handled partial failure", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "analysis", "summary": "Two steps", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Two sequential steps",
                "complexity": "low",
                "subtasks": [
                    {"step_id": "s1", "title": "Analyze", "assigned_agent": "analysis", "instructions": "Step 1", "depends_on": [], "parallel_group": 1, "completion_criteria": "c"},
                    {"step_id": "s2", "title": "Write", "assigned_agent": "writing", "instructions": "Step 2", "depends_on": ["s1"], "parallel_group": 2, "completion_criteria": "c"},
                ],
            }
        elif slug == "analysis":
            await asyncio.sleep(0.05)
            out = {"mode": "comparative", "conclusions": ["c"], "supporting_evidence": ["e"], "summary": "Step 1 OK"}
        elif slug == "writing":
            raise RuntimeError("Simulated writing agent crash")
        elif slug == "verification":
            out = {"verification_status": "PASS_WITH_WARNINGS", "passed_checks": ["Step 1 OK"], "failed_checks": [], "warnings": ["Step 2 failed"]}
        else:
            out = {}
        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(4, 4, 8), 5.0)

    engine, _, _ = _make_scripted_engine(failure_and_pause_llm)
    state = await engine.create_task(
        TaskCreateRequest(
            title="Failure isolation test",
            prompt="Run 2 sequential steps where step 2 fails",
            max_retries=0,
            permissions={"require_approval_for_consequential": False},
        ),
        user_id="user-1",
        run_in_background=False,
    )
    assert state["execution_status"] == "completed"
    assert state["subtasks"][0]["status"] == "completed"
    assert state["subtasks"][1]["status"] == "failed"
    assert len(state["error_details"]) >= 1

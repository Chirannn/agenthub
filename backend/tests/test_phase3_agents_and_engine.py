"""Phase 3 tests for all 9 specialized agents, BaseAgent lifecycle, and communication."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_errors import (
    AgentCancelledError,
    AgentDisabledError,
    AgentLoopError,
    AgentTimeoutError,
    AgentValidationError,
)
from app.agents.base.agent_registry import build_default_agent_registry
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.communication import AgentMessageBus
from app.integrations.ai.base import AIResponse, TokenUsage


def _mock_manager_with_json(payload_dict: dict):
    mgr = MagicMock()
    mgr.generate = AsyncMock(
        return_value=AIResponse(
            provider="gemini",
            model="gemini-test",
            content=json.dumps(payload_dict),
            usage=TokenUsage(prompt_tokens=15, completion_tokens=10, total_tokens=25),
            latency_ms=18.0,
        )
    )
    return mgr


def test_all_nine_agents_registered_with_distinct_roles():
    registry = build_default_agent_registry()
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
    assert len({a.descriptor.role for a in agents}) == 9
    assert all(bool(a.system_prompt.strip()) for a in agents)


@pytest.mark.asyncio
async def test_manager_agent_delegates_and_logs_communication():
    mgr = _mock_manager_with_json(
        {
            "task_category": "multi_agent_workflow",
            "summary": "Research and write report",
            "selected_agents": ["research", "writing"],
            "delegations": [
                {"target_agent": "research", "objective": "Gather facts", "priority": 1, "depends_on": []},
                {"target_agent": "writing", "objective": "Draft report", "priority": 2, "depends_on": ["research"]},
            ],
            "unresolved_gaps": [],
            "final_response": "Delegation plan prepared.",
            "ready_for_execution": True,
        }
    )
    registry = build_default_agent_registry(model_manager=mgr)
    manager_agent = registry.get("manager")
    assert manager_agent is not None

    ctx = AgentExecutionContext(user_id="user-1", task_id="task-1", delegation_chain=["manager"])
    res = await manager_agent.run({"prompt": "Research AI and prepare a report"}, ctx)
    assert res.status == AgentLifecycleState.COMPLETED
    assert res.output["task_category"] == "multi_agent_workflow"
    assert res.usage.total_tokens == 25


@pytest.mark.asyncio
async def test_planner_agent_validates_dag_dependencies():
    mgr = _mock_manager_with_json(
        {
            "objective": "Compare cloud AI",
            "complexity": "medium",
            "subtasks": [
                {
                    "step_id": "s1",
                    "title": "Research",
                    "assigned_agent": "research",
                    "instructions": "Collect specs",
                    "depends_on": [],
                    "parallel_group": 1,
                    "completion_criteria": "Sources listed",
                },
                {
                    "step_id": "s2",
                    "title": "Analyze",
                    "assigned_agent": "analysis",
                    "instructions": "Compare",
                    "depends_on": ["s1"],
                    "parallel_group": 2,
                    "completion_criteria": "Matrix ready",
                },
            ],
            "overall_completion_criteria": ["Report verified"],
            "risks": [],
        }
    )
    registry = build_default_agent_registry(model_manager=mgr)
    res = await registry.execute_agent("planner", {"prompt": "Compare AI technologies"})
    assert res.status == AgentLifecycleState.COMPLETED
    assert len(res.output["subtasks"]) == 2

    # Invalid dependency reference must fail validation
    bad_mgr = _mock_manager_with_json(
        {
            "objective": "Bad plan",
            "complexity": "low",
            "subtasks": [
                {
                    "step_id": "s1",
                    "title": "Step",
                    "assigned_agent": "analysis",
                    "instructions": "Do",
                    "depends_on": ["missing-step"],
                    "parallel_group": 1,
                    "completion_criteria": "Done",
                }
            ],
        }
    )
    bad_reg = build_default_agent_registry(model_manager=bad_mgr)
    with pytest.raises(AgentValidationError):
        await bad_reg.execute_agent("planner", {"prompt": "Bad plan"})


@pytest.mark.asyncio
async def test_research_agent_strips_unverified_citations():
    mgr = _mock_manager_with_json(
        {
            "query": "pgvector",
            "summary": "Summary",
            "verified_findings": ["pgvector adds vector search to Postgres."],
            "assumptions_or_gaps": [],
            "citations": [
                {"title": "Real", "url": "https://example.com/real", "snippet": "ok", "relevance_score": 0.9},
                {"title": "Fake", "url": "https://invented.invalid/fake", "snippet": "fake", "relevance_score": 0.8},
            ],
            "uncertainty_level": "low",
        }
    )
    registry = build_default_agent_registry(model_manager=mgr)
    res = await registry.execute_agent(
        "research",
        {
            "prompt": "Explain pgvector",
            "use_web_search": False,
            "provided_sources": [{"title": "Real", "url": "https://example.com/real", "snippet": "ok"}],
        },
    )
    assert len(res.output["citations"]) == 1
    assert res.output["citations"][0]["url"] == "https://example.com/real"
    assert res.warnings


@pytest.mark.asyncio
async def test_analysis_and_writing_agents():
    analysis_mgr = _mock_manager_with_json(
        {
            "mode": "swot",
            "conclusions": ["Gemini excels at multimodal context."],
            "supporting_evidence": ["1M token context window"],
            "patterns": ["Low latency"],
            "trade_offs": ["Cost vs speed"],
            "missing_information": [],
            "recommendations": ["Use Groq fallback"],
            "summary": "SWOT complete.",
        }
    )
    a_reg = build_default_agent_registry(model_manager=analysis_mgr)
    a_res = await a_reg.execute_agent("analysis", {"prompt": "SWOT analysis", "analysis_mode": "swot"})
    assert a_res.output["conclusions"] == ["Gemini excels at multimodal context."]

    writing_mgr = _mock_manager_with_json(
        {
            "title": "Architecture Brief",
            "document_type": "technical_documentation",
            "tone": "professional",
            "sections": [{"heading": "Overview", "body": "Details"}],
            "full_content": "## Overview\nDetails",
            "unsupported_claim_notes": [],
        }
    )
    w_reg = build_default_agent_registry(model_manager=writing_mgr)
    w_res = await w_reg.execute_agent(
        "writing",
        {"prompt": "Write docs", "generate_downloadable_artifact": True},
    )
    assert w_res.output["artifact"]["filename"] == "architecture-brief.md"


@pytest.mark.asyncio
async def test_verification_agent_deterministic_override_on_failed_tests():
    # Even if LLM says PASS, failed test_results must force FAIL
    mgr = _mock_manager_with_json(
        {
            "verification_status": "PASS",
            "passed_checks": ["Looks fine"],
            "failed_checks": [],
            "warnings": [],
            "evidence": [],
            "correction_recommendations": [],
        }
    )
    registry = build_default_agent_registry(model_manager=mgr)
    res = await registry.execute_agent(
        "verification",
        {
            "prompt": "Verify coding output",
            "target_output": "print(1)",
            "test_results": {"executed": True, "passed": False},
        },
    )
    assert res.output["verification_status"] == "FAIL"
    assert res.output["failed_checks"]


@pytest.mark.asyncio
async def test_lifecycle_cancellation_timeout_disabled_and_loop_guard():
    mgr = _mock_manager_with_json({"task_category": "research", "summary": "s", "final_response": "f"})
    registry = build_default_agent_registry(model_manager=mgr)
    agent = registry.get("analysis")
    assert agent is not None

    # Input validation
    with pytest.raises(AgentValidationError):
        await agent.run({"prompt": ""})

    # Disabled agent
    registry.set_enabled("analysis", False)
    with pytest.raises(AgentDisabledError):
        await agent.run({"prompt": "Analyze"})
    registry.set_enabled("analysis", True)

    # Pre-cancelled context
    ctx = AgentExecutionContext(delegation_chain=["analysis"])
    ctx.cancel()
    with pytest.raises(AgentCancelledError):
        await agent.run({"prompt": "Analyze"}, ctx)
    assert agent.state == AgentLifecycleState.CANCELLED

    # Timeout guard
    async def slow_llm(*args, **kwargs):
        await asyncio.sleep(1.5)
        return AIResponse("gemini", "gemini-test", "{}", TokenUsage(), 10.0)

    agent.model_manager.generate = slow_llm
    with pytest.raises(AgentTimeoutError):
        await agent.run({"prompt": "Slow task"}, AgentExecutionContext(timeout_seconds=0.05))

    # Circular delegation guard
    parent_ctx = AgentExecutionContext(delegation_chain=["manager", "planner"])
    with pytest.raises(AgentLoopError):
        parent_ctx.derive_child_context("manager")

    # Message bus loop prevention
    bus = AgentMessageBus()
    with pytest.raises(AgentLoopError):
        await bus.send(
            sender_agent="manager",
            receiver_agent="manager",
            message_type="task_assignment",
            payload={},
            context=parent_ctx,
        )

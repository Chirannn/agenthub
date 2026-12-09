"""Unit tests for Phase 7 Reasoning Engine, Task Understanding, Adaptive Planning, Memory, and Evaluation."""

import pytest

from app.agents.base.agent_registry import build_default_agent_registry
from app.autonomy.performance import AgentPerformanceManager
from app.memory.ingestion import memory_ingestion_engine
from app.memory.schemas import MemoryCreateRequest
from app.reasoning.decision_engine import ContextAwareDecisionEngine
from app.reasoning.decomposition import TaskDecomposer
from app.reasoning.evaluator import SelfEvaluationEngine
from app.reasoning.reflection import ReflectionEngine
from app.reasoning.strategy import StrategySelector
from app.reasoning.task_analyzer import TaskAnalyzer


def test_task_understanding_categories_complexity_and_ambiguity() -> None:
    analyzer = TaskAnalyzer()

    ambig = analyzer.analyze("fix it")
    assert ambig.ready_for_execution is False
    assert len(ambig.missing_information) >= 1
    assert len(ambig.clarification_questions) >= 1

    clear_debug = analyzer.analyze(
        "Debug the TypeError exception in the Python CSV parser when empty rows are passed."
    )
    assert clear_debug.ready_for_execution is True
    assert clear_debug.task_category == "debugging"
    assert "root_cause_analysis" in clear_debug.required_capabilities

    clear_lookup = analyzer.analyze("What is FastAPI?")
    assert clear_lookup.ready_for_execution is True
    assert clear_lookup.task_category == "information_retrieval"
    assert clear_lookup.complexity == "low"

    complex_proj = analyzer.analyze(
        "Design a full project architecture for a multi-tenant microservice platform, "
        "implement the API endpoints, add integration tests, and then draft deployment documentation "
        "including monitoring and rollback workflows."
    )
    assert complex_proj.task_category == "project_development"
    assert complex_proj.complexity == "high"


def test_adaptive_strategy_and_replanning_preserves_completed_steps() -> None:
    analyzer = TaskAnalyzer()
    selector = StrategySelector()
    decomposer = TaskDecomposer()

    analysis = analyzer.analyze(
        "Research multi-agent patterns, analyze trade-offs, and write a technical report."
    )
    strategy = selector.select(analysis)
    plan = decomposer.decompose(analysis, strategy)
    assert len(plan.subtasks) >= 2
    assert plan.plan_id

    existing = [s.model_dump() for s in plan.subtasks]
    existing[0]["status"] = "completed"
    existing[1]["status"] = "failed"
    failed_id = existing[1]["step_id"]

    replanned = decomposer.replan_preserving_completed(
        plan.model_dump(),
        existing,
        reason="Simulated agent failure",
        failed_step_id=failed_id,
        unavailable_agents={existing[1]["assigned_agent"]},
        strategy=strategy,
        analysis=analysis,
    )
    assert replanned.replan_reason == "Simulated agent failure"
    assert existing[0]["step_id"] in replanned.preserved_steps
    assert replanned.subtasks[0].status == "completed"
    assert replanned.subtasks[1].status == "pending"


@pytest.mark.asyncio
async def test_performance_aware_routing_isolates_external_provider_outages() -> None:
    perf = AgentPerformanceManager()
    # Agent A had 3 external provider outages -> internal reliability should NOT be unfairly penalized
    for _ in range(3):
        await perf.record_execution("research", success=False, duration_ms=400.0, external_cause=True)
    await perf.record_execution("research", success=True, duration_ms=300.0)

    # Agent B had 3 internal failures
    for _ in range(3):
        await perf.record_execution("analysis", success=False, duration_ms=400.0, external_cause=False)

    assert perf.get_agent_metrics("research")["success_rate"] == 1.0
    assert perf.get_agent_metrics("analysis")["success_rate"] < 0.5

    registry = build_default_agent_registry()
    decision_engine = ContextAwareDecisionEngine(perf_manager=perf)
    analysis = TaskAnalyzer().analyze("Research and investigate recent AI safety benchmarks.")
    ranked = decision_engine.rank_agents(analysis=analysis, registry=registry)
    assert ranked[0]["agent_slug"] == "research"


@pytest.mark.asyncio
async def test_self_evaluation_confidence_and_bounded_reflection() -> None:
    evaluator = SelfEvaluationEngine()
    reflector = ReflectionEngine()

    good_eval = await evaluator.evaluate(
        task_id="task-good",
        objective="Summarize FastAPI dependency injection benefits",
        output_text=(
            "FastAPI dependency injection provides clean separation of concerns, automatic validation, "
            "and straightforward test overrides for database sessions and authentication."
        ),
        requirements=["Summarize FastAPI dependency injection benefits"],
        subtasks=[{"step_id": "s1", "title": "Draft", "status": "completed", "assigned_agent": "writing"}],
        verification_result={"verification_status": "PASS", "failed_checks": []},
    )
    assert good_eval.evaluation_status == "PASS"
    assert good_eval.quality_score >= 0.7
    assert good_eval.confidence_score < 1.0  # Confidence is bounded, never absolute proof
    assert "not proof of correctness" in good_eval.confidence_note

    refl_good = reflector.reflect(
        evaluation=good_eval,
        critique=evaluator.critic.critique(
            objective="Summarize FastAPI dependency injection benefits",
            requirements=["Summarize FastAPI dependency injection benefits"],
            output_text="FastAPI dependency injection provides clean separation and test overrides.",
            subtasks=[{"step_id": "s1", "title": "Draft", "status": "completed", "assigned_agent": "writing"}],
            verification_result={"verification_status": "PASS", "failed_checks": []},
        ),
    )
    assert refl_good.should_revise is False
    assert refl_good.acceptable_as_is is True

    bad_eval = await evaluator.evaluate(
        task_id="task-bad",
        objective="Produce verified security report",
        output_text="Everything passed 100% verified.",
        requirements=["Include verified security checks"],
        subtasks=[{"step_id": "s1", "title": "Verify", "status": "failed", "assigned_agent": "coding"}],
        verification_result={"verification_status": "FAIL", "failed_checks": ["Unit tests failed"]},
    )
    assert bad_eval.evaluation_status == "FAIL"
    assert bad_eval.confidence_score < 0.6


@pytest.mark.asyncio
async def test_memory_aware_decision_isolates_users_and_prioritizes_instructions() -> None:
    memory_ingestion_engine.clear()
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="User prefers concise bulleted Python architecture notes.",
            memory_type="long_term",
            scope="user",
            source="user_explicit",
        ),
        user_id="user-alpha",
    )
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="User beta confidential project decision.",
            memory_type="long_term",
            scope="user",
            source="user_explicit",
        ),
        user_id="user-beta",
    )

    decision_engine = ContextAwareDecisionEngine()
    memories = await decision_engine.retrieve_relevant_context(
        query="Python architecture notes",
        user_id="user-alpha",
        allow_memory_read=True,
    )
    assert len(memories) >= 1
    assert all("beta" not in m["content"].lower() for m in memories)
    assert "explicit user instructions take precedence" in memories[0]["priority_note"].lower()

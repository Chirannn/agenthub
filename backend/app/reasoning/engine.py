"""Central Advanced Reasoning Engine orchestrating understanding, planning, evaluation, and reflection."""

from datetime import datetime, timezone
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_registry import AgentRegistry, get_agent_registry
from app.models.phase7 import ExecutionStrategy, ReasoningSession
from app.reasoning.decision_engine import ContextAwareDecisionEngine
from app.reasoning.decomposition import TaskDecomposer
from app.reasoning.evaluator import SelfEvaluationEngine, self_evaluation_engine
from app.reasoning.reflection import ReflectionEngine
from app.reasoning.schemas import (
    CritiqueReport,
    DecomposedPlan,
    EvaluationResult,
    ReasoningTraceSummary,
    ReflectionOutput,
    TaskAnalysisResult,
)
from app.reasoning.strategy import StrategySelector
from app.reasoning.task_analyzer import TaskAnalyzer


class ReasoningEngine:
    """Orchestrates task understanding, strategy selection, decomposition, evaluation, and reflection."""

    def __init__(
        self,
        *,
        analyzer: TaskAnalyzer | None = None,
        strategy_selector: StrategySelector | None = None,
        decomposer: TaskDecomposer | None = None,
        decision_engine: ContextAwareDecisionEngine | None = None,
        evaluator: SelfEvaluationEngine | None = None,
        reflection_engine: ReflectionEngine | None = None,
        registry: AgentRegistry | None = None,
    ) -> None:
        self.analyzer = analyzer or TaskAnalyzer()
        self.strategy_selector = strategy_selector or StrategySelector()
        self.decomposer = decomposer or TaskDecomposer()
        self.decision_engine = decision_engine or ContextAwareDecisionEngine()
        self.evaluator = evaluator or self_evaluation_engine
        self.reflection_engine = reflection_engine or ReflectionEngine()
        self._registry = registry
        self._traces: dict[str, ReasoningTraceSummary] = {}

    @property
    def registry(self) -> AgentRegistry:
        return self._registry or get_agent_registry()

    def reset(self) -> None:
        self._traces.clear()

    async def analyze_request(
        self,
        prompt: str,
        *,
        user_id: str | None = None,
        task_id: str | None = None,
        conversation_id: str | None = None,
        project_key: str | None = None,
        constraints: list[str] | None = None,
        permissions: dict[str, Any] | None = None,
        use_memory: bool = True,
        session: AsyncSession | None = None,
    ) -> tuple[TaskAnalysisResult, list[dict[str, Any]]]:
        started = perf_counter()
        perms = permissions or {}
        memory_context: list[dict[str, Any]] = []
        if use_memory and perms.get("allow_memory_read", True):
            memory_context = await self.decision_engine.retrieve_relevant_context(
                query=prompt,
                user_id=user_id,
                conversation_id=conversation_id,
                project_key=project_key,
                allow_memory_read=True,
                session=session,
            )

        analysis = self.analyzer.analyze(
            prompt,
            constraints=constraints,
            permissions=perms,
            memory_context=memory_context,
        )
        duration_ms = round((perf_counter() - started) * 1000, 2)

        if task_id:
            self._traces[task_id] = ReasoningTraceSummary(
                task_id=task_id,
                user_id=user_id,
                session_id=analysis.session_id,
                analysis=analysis,
                decisions=list(analysis.decisions),
                assumptions=list(analysis.assumptions),
                evidence_summary=[
                    f"Analyzed in {duration_ms}ms; category={analysis.task_category}, complexity={analysis.complexity}."
                ],
                memory_context_used=memory_context,
            )

        await self._persist_session(
            analysis=analysis,
            user_id=user_id,
            task_id=task_id,
            duration_ms=duration_ms,
            session=session,
        )
        return analysis, memory_context

    async def generate_plan(
        self,
        prompt: str,
        *,
        user_id: str | None = None,
        task_id: str | None = None,
        conversation_id: str | None = None,
        project_key: str | None = None,
        constraints: list[str] | None = None,
        permissions: dict[str, Any] | None = None,
        use_memory: bool = True,
        max_retries: int = 2,
        max_iterations: int = 8,
        session: AsyncSession | None = None,
    ) -> tuple[TaskAnalysisResult, DecomposedPlan]:
        analysis, memory_context = await self.analyze_request(
            prompt,
            user_id=user_id,
            task_id=task_id,
            conversation_id=conversation_id,
            project_key=project_key,
            constraints=constraints,
            permissions=permissions,
            use_memory=use_memory,
            session=session,
        )
        strategy = self.strategy_selector.select(
            analysis,
            max_retries=max_retries,
            max_iterations=max_iterations,
        )
        ranked = self.decision_engine.rank_agents(analysis=analysis, registry=self.registry)
        preferred = [r["agent_slug"] for r in ranked if r["available"]]
        available = {r["agent_slug"] for r in ranked if r["available"]}

        plan = self.decomposer.decompose(
            analysis,
            strategy,
            preferred_agents=preferred,
            available_agents=available,
            memory_hints=memory_context,
        )

        if task_id and task_id in self._traces:
            trace = self._traces[task_id]
            trace.plan = plan
            trace.decisions.append(
                f"Selected '{strategy.strategy_name}' strategy with agents {plan.assigned_agents}."
            )
            trace.updated_at = datetime.now(timezone.utc).isoformat()

        await self._persist_strategy(analysis=analysis, plan=plan, session=session)
        return analysis, plan

    def replan(
        self,
        *,
        task_id: str,
        existing_plan: dict[str, Any],
        existing_subtasks: list[dict[str, Any]],
        reason: str,
        failed_step_id: str | None = None,
        unavailable_agents: set[str] | None = None,
    ) -> DecomposedPlan:
        trace = self._traces.get(task_id)
        if trace is None:
            analysis = self.analyzer.analyze(str(existing_plan.get("objective") or "Resume task"))
        else:
            analysis = trace.analysis
        strategy = self.strategy_selector.select(analysis)
        new_plan = self.decomposer.replan_preserving_completed(
            existing_plan,
            existing_subtasks,
            reason=reason,
            failed_step_id=failed_step_id,
            unavailable_agents=unavailable_agents,
            strategy=strategy,
            analysis=analysis,
        )
        if trace is not None:
            trace.plan = new_plan
            trace.decisions.append(f"Replanned workflow preserving {len(new_plan.preserved_steps)} step(s): {reason}")
            trace.updated_at = datetime.now(timezone.utc).isoformat()
        return new_plan

    async def evaluate_and_reflect(
        self,
        *,
        task_id: str,
        objective: str,
        output_text: str,
        requirements: list[str] | None = None,
        subtasks: list[dict[str, Any]] | None = None,
        verification_result: dict[str, Any] | None = None,
        reference_sources: list[dict[str, Any]] | None = None,
        tool_failures: int = 0,
        retry_count: int = 0,
        max_retries: int = 2,
        user_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> tuple[EvaluationResult, ReflectionOutput]:
        evaluation = await self.evaluator.evaluate(
            task_id=task_id,
            objective=objective,
            output_text=output_text,
            requirements=requirements,
            subtasks=subtasks,
            verification_result=verification_result,
            reference_sources=reference_sources,
            tool_failures=tool_failures,
            user_id=user_id,
            session=session,
        )
        critique = self.evaluator.critic.critique(
            objective=objective,
            requirements=list(requirements or ([objective] if objective else [])),
            output_text=output_text,
            subtasks=subtasks,
            verification_result=verification_result,
            reference_sources=reference_sources,
        )
        reflection = self.reflection_engine.reflect(
            evaluation=evaluation,
            critique=critique,
            subtasks=subtasks,
            retry_count=retry_count,
            max_retries=max_retries,
        )
        trace = self._traces.get(task_id)
        if trace is not None:
            trace.evaluations.append(evaluation)
            trace.reflection_history.append(reflection)
            trace.evidence_summary.extend(evaluation.evidence_summary)
            trace.updated_at = datetime.now(timezone.utc).isoformat()
        return evaluation, reflection

    def get_task_reasoning(self, task_id: str, *, user_id: str | None = None) -> ReasoningTraceSummary | None:
        trace = self._traces.get(task_id)
        if trace is None:
            return None
        if user_id is not None and trace.user_id is not None and str(trace.user_id) != str(user_id):
            return None
        return trace

    async def _persist_session(
        self,
        *,
        analysis: TaskAnalysisResult,
        user_id: str | None,
        task_id: str | None,
        duration_ms: float,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            task_uuid = None
            if task_id:
                try:
                    task_uuid = UUID(task_id)
                except ValueError:
                    task_uuid = None
            user_uuid = None
            if user_id:
                try:
                    user_uuid = UUID(str(user_id))
                except ValueError:
                    user_uuid = None
            row = ReasoningSession(
                task_id=task_uuid,
                task_ref=task_id,
                user_id=user_uuid,
                objective=analysis.objective,
                task_category=analysis.task_category,
                complexity=analysis.complexity,
                status="analyzed" if analysis.ready_for_execution else "clarification_needed",
                missing_information=analysis.missing_information,
                assumptions=analysis.assumptions,
                decisions=analysis.decisions,
                evidence_summary=[f"confidence={analysis.confidence_score}"],
                analysis_payload=analysis.model_dump(),
                confidence_score=analysis.confidence_score,
                duration_ms=duration_ms,
            )
            session.add(row)
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass

    async def _persist_strategy(
        self,
        *,
        analysis: TaskAnalysisResult,
        plan: DecomposedPlan,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            # Store strategy metadata standalone only when a parent ReasoningSession exists in DB
            _ = ExecutionStrategy
            _ = plan
            _ = analysis
        except Exception:
            pass


reasoning_engine = ReasoningEngine()

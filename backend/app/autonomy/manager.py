"""Autonomous Execution Manager coordinating LangGraph workflows, budgets, and status views."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.autonomy.levels import AutonomyManager, autonomy_manager
from app.orchestration.engine import OrchestrationEngine, get_orchestration_engine
from app.orchestration.schemas import TaskCreateRequest
from app.orchestration.state import WorkflowState
from app.reasoning.engine import ReasoningEngine, reasoning_engine


class AutonomousExecutionManager:
    """High-level coordinator uniting ReasoningEngine, AutonomyManager, and LangGraph Orchestration."""

    def __init__(
        self,
        *,
        orchestration: OrchestrationEngine | None = None,
        reasoning: ReasoningEngine | None = None,
        autonomy: AutonomyManager | None = None,
    ) -> None:
        self._orchestration = orchestration
        self.reasoning = reasoning or reasoning_engine
        self.autonomy = autonomy or autonomy_manager

    @property
    def orchestration(self) -> OrchestrationEngine:
        return self._orchestration or get_orchestration_engine()

    async def launch_autonomous_task(
        self,
        request: TaskCreateRequest,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
        run_in_background: bool = True,
    ) -> WorkflowState:
        return await self.orchestration.create_task(
            request,
            user_id=user_id,
            session=session,
            run_in_background=run_in_background,
        )

    async def get_task_autonomy_status(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        state = await self.orchestration.get_task(task_id, user_id=user_id, session=session)
        subtasks = list(state.get("subtasks", []))
        completed = [s for s in subtasks if s.get("status") == "completed"]
        pending = [s for s in subtasks if s.get("status") in ("pending", "running")]
        failed = [s for s in subtasks if s.get("status") in ("failed", "blocked")]
        return {
            "task_id": str(state["task_id"]),
            "objective": state.get("task_objective") or state.get("original_user_request", ""),
            "autonomy_level": int(state.get("autonomy_level", 2)),
            "execution_status": state.get("execution_status", "pending"),
            "current_stage": state.get("current_stage", "created"),
            "reasoning_stage": state.get("reasoning_stage", state.get("current_stage", "created")),
            "execution_strategy": state.get("execution_strategy", {}),
            "execution_plan": state.get("execution_plan", {}),
            "active_agents": [s.get("assigned_agent") for s in subtasks if s.get("status") == "running"],
            "completed_subtasks": completed,
            "pending_subtasks": pending,
            "failed_subtasks": failed,
            "recovery_attempts": list(state.get("recovery_attempts", [])),
            "failure_incidents": list(state.get("failure_incidents", [])),
            "verification_result": state.get("verification_result"),
            "evaluation_result": state.get("evaluation_result"),
            "replan_count": int(state.get("replan_count", 0)),
            "iteration_count": int(state.get("iteration_count", 0)),
            "max_iterations": int(state.get("max_iterations", 8)),
            "resource_usage": dict(state.get("resource_usage", {})),
            "timestamps": dict(state.get("timestamps", {})),
        }

    async def stop_task(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> WorkflowState:
        return await self.orchestration.cancel_task(task_id, user_id=user_id, session=session)


autonomous_execution_manager = AutonomousExecutionManager()

"""Central Agent Registry managing all nine specialized AgentHub agents."""

from collections import deque
from typing import Any

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.services.ai_config_service import ai_config_service


class AgentRegistry:
    """Discovers, configures, monitors, and executes registered specialized agents."""

    def __init__(self, max_history: int = 200) -> None:
        self._agents: dict[str, BaseAgent] = {}
        self._execution_history: deque[dict[str, Any]] = deque(maxlen=max_history)

    def register(self, agent: BaseAgent) -> None:
        """Register an agent instance by its unique slug."""
        self._agents[agent.descriptor.slug] = agent

    def get(self, slug_or_name: str) -> BaseAgent | None:
        """Retrieve a registered agent by slug."""
        return self._agents.get(slug_or_name.lower().strip())

    def list_agents(self) -> list[BaseAgent]:
        """Return all registered agents."""
        return list(self._agents.values())

    def set_enabled(self, slug: str, enabled: bool) -> BaseAgent | None:
        """Enable or disable an agent dynamically."""
        agent = self.get(slug)
        if agent is None:
            return None
        agent.enabled = enabled
        if not enabled:
            agent.state = AgentLifecycleState.IDLE
        return agent

    def record_execution(self, result: AgentResult, *, user_id: str | None = None, task_id: str | None = None) -> None:
        """Record an agent execution outcome in runtime telemetry."""
        entry = result.to_dict()
        entry["user_id"] = user_id
        entry["task_id"] = task_id
        self._execution_history.appendleft(entry)

    def record_failure(
        self,
        *,
        execution_id: str,
        agent_slug: str,
        error: str,
        status: AgentLifecycleState = AgentLifecycleState.FAILED,
        user_id: str | None = None,
        task_id: str | None = None,
    ) -> None:
        """Record a failed or cancelled execution attempt."""
        self._execution_history.appendleft(
            {
                "execution_id": execution_id,
                "agent_slug": agent_slug,
                "status": status.value,
                "output": {},
                "error": error,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "duration_ms": 0.0,
                "user_id": user_id,
                "task_id": task_id,
            }
        )

    def get_execution_history(
        self,
        *,
        agent_slug: str | None = None,
        user_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return recorded execution history scoped by optional agent and user."""
        rows: list[dict[str, Any]] = []
        for item in self._execution_history:
            item_user = item.get("user_id")
            if item_user is not None and user_id is not None and str(item_user) != str(user_id):
                continue
            if item_user is not None and user_id is None:
                continue
            if agent_slug and item.get("agent_slug") != agent_slug:
                continue
            rows.append(item)
            if len(rows) >= limit:
                break
        return rows

    def describe_agent(self, agent: BaseAgent) -> dict[str, Any]:
        """Return full metadata, runtime binding, and status for a single agent."""
        provider, model, temp, max_tokens = agent._get_effective_model_binding()
        return {
            "slug": agent.descriptor.slug,
            "name": agent.descriptor.name,
            "role": agent.descriptor.role,
            "description": agent.descriptor.description,
            "capabilities": agent.descriptor.capabilities,
            "permission_boundaries": agent.descriptor.permission_boundaries,
            "enabled": agent.enabled,
            "status": agent.state.value,
            "assigned_provider": provider,
            "assigned_model": model,
            "temperature": temp,
            "max_tokens": max_tokens,
            "last_execution_at": agent.last_execution_at,
            "last_error": agent.last_error,
            "system_prompt_preview": agent.system_prompt[:240],
        }

    def list_summaries(self) -> list[dict[str, Any]]:
        """Return serialized metadata and status for all registered agents."""
        return [self.describe_agent(agent) for agent in self._agents.values()]

    async def execute_agent(
        self,
        slug: str,
        payload: dict[str, Any],
        *,
        context: AgentExecutionContext | None = None,
        session=None,
    ) -> AgentResult:
        """Execute a registered agent through its controlled lifecycle and record telemetry."""
        agent = self.get(slug)
        if agent is None:
            raise KeyError(f"Unknown agent '{slug}'.")
        ctx = context or AgentExecutionContext(delegation_chain=[slug])
        user_str = str(ctx.user_id) if ctx.user_id else None
        try:
            result = await agent.run(payload, ctx, session=session)
            self.record_execution(result, user_id=user_str, task_id=ctx.task_id)
            return result
        except Exception as exc:
            self.record_failure(
                execution_id=ctx.execution_id,
                agent_slug=slug,
                error=str(exc),
                status=agent.state,
                user_id=user_str,
                task_id=ctx.task_id,
            )
            raise


_default_registry: AgentRegistry | None = None


def build_default_agent_registry(model_manager: AIModelManager | None = None) -> AgentRegistry:
    """Instantiate and register all nine specialized AgentHub agents."""
    from app.agents.analysis.agent import AnalysisAgent
    from app.agents.coding.agent import CodingAgent
    from app.agents.manager.agent import ManagerAgent
    from app.agents.memory.agent import MemoryAgent
    from app.agents.planner.agent import PlannerAgent
    from app.agents.research.agent import ResearchAgent
    from app.agents.tools.agent import ToolAgent
    from app.agents.verification.agent import VerificationAgent
    from app.agents.writing.agent import WritingAgent

    mgr = model_manager or get_model_manager()
    registry = AgentRegistry()
    for agent_cls in (
        ManagerAgent,
        PlannerAgent,
        ResearchAgent,
        AnalysisAgent,
        CodingAgent,
        WritingAgent,
        VerificationAgent,
        MemoryAgent,
        ToolAgent,
    ):
        registry.register(agent_cls(model_manager=mgr))
    return registry


def get_agent_registry() -> AgentRegistry:
    """Return the singleton AgentRegistry initialized with all nine agents."""
    global _default_registry
    if _default_registry is None:
        _default_registry = build_default_agent_registry()
    return _default_registry


def reset_agent_registry() -> None:
    """Reset the singleton registry (used in tests)."""
    global _default_registry
    _default_registry = None

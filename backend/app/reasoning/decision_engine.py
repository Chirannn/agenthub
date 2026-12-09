"""Context-aware Decision Engine combining Phase 5 Memory and Agent Performance Intelligence."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_registry import AgentRegistry
from app.autonomy.performance import AgentPerformanceManager, agent_performance_manager
from app.memory.manager import context_engine
from app.reasoning.schemas import TaskAnalysisResult


class ContextAwareDecisionEngine:
    """Retrieves authorized relevant memories and ranks agents fairly across multiple factors."""

    def __init__(self, perf_manager: AgentPerformanceManager | None = None) -> None:
        self.perf_manager = perf_manager or agent_performance_manager

    async def retrieve_relevant_context(
        self,
        *,
        query: str,
        user_id: str | None,
        conversation_id: str | None = None,
        project_key: str | None = None,
        allow_memory_read: bool = True,
        session: AsyncSession | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve user-isolated memories only when authorized and relevant."""
        if not user_id or not allow_memory_read:
            return []
        try:
            pkg = await context_engine.build_context_package(
                query=query,
                user_id=str(user_id),
                agent_slug="manager",
                conversation_id=conversation_id,
                project_key=project_key,
                token_budget=600,
                limit=5,
                session=session,
            )
            relevant: list[dict[str, Any]] = []
            for mem in pkg.memories:
                dumped = mem.model_dump()
                # Filter unauthorized cross-user memories defensively
                owner = dumped.get("user_id")
                if owner is not None and str(owner) != str(user_id):
                    continue
                dumped["priority_note"] = "Historical context only; explicit user instructions take precedence."
                relevant.append(dumped)
            return relevant
        except Exception:
            return []

    def rank_agents(
        self,
        *,
        analysis: TaskAnalysisResult,
        registry: AgentRegistry,
    ) -> list[dict[str, Any]]:
        """Rank specialist agents using capabilities, reliability, availability, complexity, and quality."""
        req_caps = set(analysis.required_capabilities)
        ranked: list[dict[str, Any]] = []

        for agent in registry.list_agents():
            slug = agent.descriptor.slug
            if slug in ("manager", "planner"):
                continue
            caps = set(agent.descriptor.capabilities)
            overlap = len(req_caps & caps)
            base_match = overlap / max(1, len(req_caps)) if req_caps else 0.3

            # Boost domain-aligned agents by task category
            category_boost = 0.0
            if analysis.task_category in ("research", "information_retrieval") and slug == "research":
                category_boost = 0.45
            elif analysis.task_category in ("coding", "debugging") and slug == "coding":
                category_boost = 0.45
            elif analysis.task_category in ("data_analysis", "problem_solving") and slug == "analysis":
                category_boost = 0.45
            elif analysis.task_category == "document_generation" and slug == "writing":
                category_boost = 0.45
            elif analysis.task_category == "external_tool_operations" and slug == "tools":
                category_boost = 0.50

            capability_score = min(1.0, base_match + category_boost)
            routing_score = self.perf_manager.score_agent_for_task(
                slug,
                capability_match=capability_score,
                available=agent.enabled,
                complexity=analysis.complexity,
            )
            ranked.append(
                {
                    "agent_slug": slug,
                    "available": agent.enabled,
                    "capability_score": round(capability_score, 3),
                    "routing_score": routing_score,
                }
            )

        ranked.sort(key=lambda item: item["routing_score"], reverse=True)
        return ranked

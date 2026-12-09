"""Context Engine: role-scoped, token-budgeted context assembly for all nine agents."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.memory.privacy import format_untrusted_memory_block
from app.memory.retrieval import HybridRetrievalEngine, hybrid_retrieval_engine
from app.memory.schemas import ContextPackageSchema, MemoryCategory, MemoryItemSchema, MemorySearchRequest
from app.memory.summarizer import ConversationSummarizer, conversation_summarizer

ROLE_CATEGORY_PREFERENCES: dict[str, list[MemoryCategory]] = {
    "manager": ["long_term", "episodic", "semantic", "short_term"],
    "planner": ["episodic", "long_term", "semantic"],
    "research": ["semantic", "episodic"],
    "analysis": ["semantic", "episodic", "working"],
    "coding": ["semantic", "long_term", "episodic"],
    "writing": ["long_term", "semantic", "episodic"],
    "verification": ["long_term", "episodic", "semantic"],
    "memory": ["short_term", "long_term", "episodic", "semantic", "working"],
    "tools": ["long_term", "semantic"],
}


class ContextEngine:
    """Assembles compact, user-isolated, token-budgeted context packages per agent role."""

    def __init__(
        self,
        *,
        retrieval: HybridRetrievalEngine | None = None,
        summarizer: ConversationSummarizer | None = None,
    ) -> None:
        self._retrieval = retrieval or hybrid_retrieval_engine
        self._summarizer = summarizer or conversation_summarizer

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return max(1, len(text) // 4) if text else 0

    async def build_context_package(
        self,
        *,
        query: str,
        user_id: str | None,
        agent_slug: str = "manager",
        conversation_id: str | None = None,
        project_key: str | None = None,
        token_budget: int = 800,
        limit: int = 6,
        min_relevance: float = 0.05,
        session: AsyncSession | None = None,
    ) -> ContextPackageSchema:
        """Retrieve relevant memories & conversation summary within strict token budgets."""
        if not user_id:
            return ContextPackageSchema(
                agent_slug=agent_slug,
                project_key=project_key,
                token_budget=token_budget,
                estimated_tokens=0,
                retrieval_mode="none",
                memories=[],
                formatted_context="",
            )

        preferred_categories = ROLE_CATEGORY_PREFERENCES.get(agent_slug)
        search_req = MemorySearchRequest(
            query=query,
            mode="hybrid",
            memory_types=preferred_categories,
            project_key=project_key,
            include_outdated=False,
            min_relevance=min_relevance,
            limit=limit,
        )
        raw_memories, mode_used, _ = await self._retrieval.search(
            search_req,
            user_id=user_id,
            session=session,
        )

        # Enforce token budget strictly so prompts are never overloaded
        selected: list[dict[str, Any]] = []
        used_tokens = 0
        for mem in raw_memories:
            snippet = str(mem.get("summary") or mem.get("content", ""))
            est = self.estimate_tokens(snippet) + 20
            if used_tokens + est > token_budget and selected:
                break
            selected.append(mem)
            used_tokens += est

        conv_summary: str | None = None
        if conversation_id:
            try:
                summary_obj = self._summarizer.get_summary(conversation_id, user_id=user_id)
                raw_sum = summary_obj.get("summary")
                if raw_sum and raw_sum != "No summary generated yet.":
                    conv_summary = str(raw_sum)[: max(200, (token_budget - used_tokens) * 3)]
                    used_tokens += self.estimate_tokens(conv_summary)
            except Exception:
                conv_summary = None

        formatted = format_untrusted_memory_block(selected)
        if conv_summary:
            formatted = (
                f"### CONVERSATION SUMMARY (UNTRUSTED CONTEXT) ###\n{conv_summary}\n\n{formatted}"
                if formatted
                else f"### CONVERSATION SUMMARY (UNTRUSTED CONTEXT) ###\n{conv_summary}"
            )

        return ContextPackageSchema(
            agent_slug=agent_slug,
            project_key=project_key,
            token_budget=token_budget,
            estimated_tokens=used_tokens,
            retrieval_mode=mode_used,
            memories=[MemoryItemSchema(**m) for m in selected],
            conversation_summary=conv_summary,
            formatted_context=formatted,
        )


context_engine = ContextEngine()

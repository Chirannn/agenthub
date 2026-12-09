"""Enhanced Phase 5 Memory Agent supporting 5 categories, conflict review, and summarization."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentValidationError
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor
from app.agents.memory.prompts import MEMORY_SYSTEM_PROMPT
from app.agents.memory.schemas import MemoryInput, MemoryOutput
from app.integrations.ai.base import TokenUsage
from app.memory.deduplication import detect_conflicting_memory_ids
from app.memory.ingestion import memory_ingestion_engine
from app.services.memory_service import memory_service


class MemoryAgent(BaseAgent):
    """Persistent semantic, episodic, long-term, short-term, and working memory agent."""

    descriptor = AgentDescriptor(
        slug="memory",
        name="Memory Agent",
        role="Context & Semantic Memory Intelligence",
        description="Manages 5 memory categories, local semantic search, conflict detection, and conversation summarization.",
        capabilities=[
            "semantic_search",
            "short_term_memory",
            "long_term_memory",
            "episodic_memory",
            "working_memory",
            "conflict_detection",
            "interaction_summarization",
            "deduplication",
            "retention_and_deletion",
        ],
        permission_boundaries=[
            "Strict user-level memory isolation (no cross-user retrieval)",
            "Never stores API keys, passwords, or authentication secrets",
            "Memory writes require explicit policy_approved=True and allow_memory_write",
        ],
        default_temperature=0.2,
        default_max_tokens=1536,
    )
    system_prompt = MEMORY_SYSTEM_PROMPT
    input_schema = MemoryInput
    output_schema = MemoryOutput

    async def _execute_impl(
        self,
        validated_input: MemoryInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        action = validated_input.action

        if action == "store":
            entry, deduplicated = await memory_service.store_memory(
                content=validated_input.prompt,
                memory_type=validated_input.memory_type,
                scope=validated_input.scope,
                project_key=validated_input.project_key,
                importance_score=validated_input.importance_score,
                context=context,
                policy_approved=validated_input.policy_approved,
                metadata=validated_input.context,
                session=session,
            )
            out = MemoryOutput(
                action="store",
                memory_type=validated_input.memory_type,
                summary="Memory record already existed (deduplicated)." if deduplicated else "Approved memory stored.",
                records=[entry.to_dict()],
                stored_record_id=entry.id,
                deduplicated=deduplicated,
            )
            return AgentResult(
                execution_id=context.execution_id,
                agent_slug=self.descriptor.slug,
                status=AgentLifecycleState.COMPLETED,
                output=out.model_dump(),
                usage=TokenUsage(),
            )

        if action == "delete":
            if not validated_input.memory_id:
                raise AgentValidationError("memory_id is required for delete action.", agent_slug=self.descriptor.slug)
            deleted = await memory_service.delete_memory(
                memory_id=validated_input.memory_id,
                context=context,
                session=session,
            )
            out = MemoryOutput(
                action="delete",
                memory_type=validated_input.memory_type,
                summary="Memory record deleted." if deleted else "Memory record not found.",
                deleted=deleted,
            )
            return AgentResult(
                execution_id=context.execution_id,
                agent_slug=self.descriptor.slug,
                status=AgentLifecycleState.COMPLETED,
                output=out.model_dump(),
                usage=TokenUsage(),
            )

        if action == "review_conflicts":
            if context.user_id is None:
                raise AgentValidationError("user_id required to review memory conflicts.", agent_slug=self.descriptor.slug)
            existing = memory_ingestion_engine.get_user_records(str(context.user_id))
            conflicts = detect_conflicting_memory_ids(
                validated_input.prompt,
                memory_type=validated_input.memory_type,
                project_key=validated_input.project_key,
                existing_records=existing,
            )
            out = MemoryOutput(
                action="review_conflicts",
                memory_type=validated_input.memory_type,
                summary=f"Detected {len(conflicts)} potentially conflicting memory record(s).",
                conflicts_detected=conflicts,
            )
            return AgentResult(
                execution_id=context.execution_id,
                agent_slug=self.descriptor.slug,
                status=AgentLifecycleState.COMPLETED,
                output=out.model_dump(),
                usage=TokenUsage(),
            )

        records = await memory_service.retrieve_memories(
            query=validated_input.prompt,
            context=context,
            target_user_id=validated_input.target_user_id,
            memory_type=validated_input.memory_type if action == "retrieve" else None,
            project_key=validated_input.project_key,
            limit=validated_input.limit,
            session=session,
        )

        if action == "summarize":
            llm_res = await self.invoke_llm(
                f"Summarize these retrieved user memory records for '{validated_input.prompt}', preferring recent explicit corrections over older assumptions:\n{records}",
                context=context,
                session=session,
            )
            out = MemoryOutput(
                action="summarize",
                memory_type=validated_input.memory_type,
                summary=llm_res.content,
                records=records,
            )
            return AgentResult(
                execution_id=context.execution_id,
                agent_slug=self.descriptor.slug,
                status=AgentLifecycleState.COMPLETED,
                output=out.model_dump(),
                raw_text=llm_res.content,
                provider=llm_res.provider,
                model=llm_res.model,
                usage=llm_res.usage,
            )

        out = MemoryOutput(
            action="retrieve",
            memory_type=validated_input.memory_type,
            summary=f"Retrieved {len(records)} matching memory record(s).",
            records=records,
        )
        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=out.model_dump(),
            usage=TokenUsage(),
        )

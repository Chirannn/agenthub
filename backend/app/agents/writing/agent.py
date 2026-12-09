"""Writing Agent implementation with optional downloadable document generation."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor
from app.agents.writing.prompts import WRITING_SYSTEM_PROMPT
from app.agents.writing.schemas import WritingInput, WritingOutput
from app.services.tool_runtime_service import tool_runtime_service


class WritingAgent(BaseAgent):
    """Technical and professional authoring agent."""

    descriptor = AgentDescriptor(
        slug="writing",
        name="Writing Agent",
        role="Technical Authoring & Reports",
        description="Authors technical documentation, reports, summaries, outlines, and downloadable artifacts.",
        capabilities=[
            "technical_documentation",
            "research_reports",
            "executive_summaries",
            "outlines",
            "document_artifact_formatting",
        ],
        permission_boundaries=[
            "Formats documents strictly from provided context without inventing citations",
        ],
        default_temperature=0.45,
        default_max_tokens=3072,
    )
    system_prompt = WRITING_SYSTEM_PROMPT
    input_schema = WritingInput
    output_schema = WritingOutput

    async def _execute_impl(
        self,
        validated_input: WritingInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        prompt = (
            f"Document Type: {validated_input.document_type}\n"
            f"Tone: {validated_input.tone}\n"
            f"Format: {validated_input.output_format}\n"
            f"Brief:\n{validated_input.prompt}\n\n"
            f"Source Context:\n{validated_input.context}"
        )
        writing_out, llm_res = await self.invoke_structured_llm(
            prompt,
            schema=WritingOutput,
            context=context,
            session=session,
        )
        from app.nlp.quality import ResponseQualityEvaluator

        writing_out.full_content = ResponseQualityEvaluator.sanitize_output(writing_out.full_content)
        writing_out.title = ResponseQualityEvaluator.sanitize_output(writing_out.title)

        if validated_input.generate_downloadable_artifact:
            writing_out.artifact = await tool_runtime_service.execute_tool(
                "document_generation",
                {
                    "title": writing_out.title,
                    "content": writing_out.full_content,
                    "format": validated_input.output_format,
                },
                context=context,
            )

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=writing_out.model_dump(),
            raw_text=llm_res.content,
            provider=llm_res.provider,
            model=llm_res.model,
            usage=llm_res.usage,
        )

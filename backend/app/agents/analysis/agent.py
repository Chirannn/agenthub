"""Analysis Agent implementation for comparative, SWOT, and logical evaluation."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.analysis.prompts import ANALYSIS_SYSTEM_PROMPT
from app.agents.analysis.schemas import AnalysisInput, AnalysisOutput
from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor


class AnalysisAgent(BaseAgent):
    """Analytical reasoning agent separating conclusions from supporting evidence."""

    descriptor = AgentDescriptor(
        slug="analysis",
        name="Analysis Agent",
        role="Analytical Reasoning & Decision Support",
        description="Performs comparative analysis, SWOT evaluation, pattern discovery, and evidence-backed decision support.",
        capabilities=[
            "comparative_analysis",
            "swot_analysis",
            "data_interpretation",
            "logical_evaluation",
            "decision_support",
        ],
        permission_boundaries=[
            "Operates strictly on supplied context and evidence data",
        ],
        default_temperature=0.25,
        default_max_tokens=2500,
    )
    system_prompt = ANALYSIS_SYSTEM_PROMPT
    input_schema = AnalysisInput
    output_schema = AnalysisOutput

    async def _execute_impl(
        self,
        validated_input: AnalysisInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        from app.reasoning.computation import computation_engine

        comp = computation_engine.solve_equation_or_expression(validated_input.prompt)
        calc_block = (
            f"\n\nVerified Deterministic Calculation:\n{comp.result_text} ({comp.verification_note})"
            if comp and comp.handled
            else ""
        )
        prompt = (
            f"Analysis Mode: {validated_input.analysis_mode}\n"
            f"Objective:\n{validated_input.prompt}\n\n"
            f"Evidence & Context:\n{validated_input.evidence_data or validated_input.context}"
            f"{calc_block}"
        )
        analysis_out, llm_res = await self.invoke_structured_llm(
            prompt,
            schema=AnalysisOutput,
            context=context,
            session=session,
        )
        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=analysis_out.model_dump(),
            raw_text=llm_res.content,
            provider=llm_res.provider,
            model=llm_res.model,
            usage=llm_res.usage,
        )

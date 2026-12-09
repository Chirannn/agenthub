"""Manager Agent implementation for task classification, delegation, and aggregation."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentLoopError, AgentValidationError
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor
from app.agents.communication import agent_message_bus
from app.agents.manager.prompts import MANAGER_SYSTEM_PROMPT
from app.agents.manager.schemas import ManagerInput, ManagerOutput
from app.autonomy.performance import agent_performance_manager
from app.reasoning.task_analyzer import TaskAnalyzer

_analyzer = TaskAnalyzer()


class ManagerAgent(BaseAgent):
    """Central coordination agent responsible for classifying tasks and planning delegations."""

    descriptor = AgentDescriptor(
        slug="manager",
        name="Manager Agent",
        role="Central Coordinator",
        description="Classifies user requests, selects specialist agents, coordinates delegations, and aggregates results.",
        capabilities=[
            "task_classification",
            "agent_selection",
            "delegation_planning",
            "result_aggregation",
            "failure_resolution",
        ],
        permission_boundaries=[
            "Cannot bypass specialist agent permissions",
            "Cannot delegate to itself (loop prevention)",
        ],
        default_temperature=0.2,
        default_max_tokens=2048,
    )
    system_prompt = MANAGER_SYSTEM_PROMPT
    input_schema = ManagerInput
    output_schema = ManagerOutput

    async def _execute_impl(
        self,
        validated_input: ManagerInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        prompt_parts = [f"User Request:\n{validated_input.prompt}"]
        if validated_input.instructions:
            prompt_parts.append(f"Additional Instructions:\n{validated_input.instructions}")
        prompt_parts.append(f"Available Specialist Agents: {', '.join(validated_input.available_agents)}")
        if validated_input.agent_outputs:
            prompt_parts.append(f"Completed Agent Outputs to Aggregate:\n{validated_input.agent_outputs}")

        structured, llm_res = await self.invoke_structured_llm(
            "\n\n".join(prompt_parts),
            schema=ManagerOutput,
            context=context,
            session=session,
        )

        # Phase 7 enrichment: fill missing structured understanding & fair performance hints
        analysis = _analyzer.analyze(validated_input.prompt)
        if not structured.objective:
            structured.objective = structured.summary or analysis.objective
        if structured.detailed_category == "multi_step_workflows":
            structured.detailed_category = analysis.task_category
        if not structured.expected_output:
            structured.expected_output = analysis.expected_output
        if not structured.required_capabilities:
            structured.required_capabilities = analysis.required_capabilities
        if not structured.required_permissions:
            structured.required_permissions = analysis.required_permissions
        if not structured.completion_criteria:
            structured.completion_criteria = analysis.completion_criteria
        if not structured.dependencies:
            structured.dependencies = analysis.dependencies
        if not structured.unresolved_gaps and analysis.missing_information and not validated_input.agent_outputs:
            # Do not falsely block follow-up requests that belong to an existing conversation
            if not context.conversation_id:
                structured.unresolved_gaps = list(analysis.missing_information)
                structured.clarification_questions = list(analysis.clarification_questions)
                structured.ready_for_execution = False
        if structured.risk_level == "low" and analysis.risk_level != "low":
            structured.risk_level = analysis.risk_level
        # Attach performance context silently in shared_data if available
        context.shared_data["agent_performance_snapshot"] = agent_performance_manager.list_agent_metrics()

        # Enforce delegation boundary: never delegate to self, unapproved, or duplicate targets
        allowed = set(validated_input.available_agents)
        seen_delegations: set[tuple[str, str]] = set()
        for step in structured.delegations:
            if step.target_agent == self.descriptor.slug:
                raise AgentLoopError("Manager Agent cannot delegate to itself.", agent_slug=self.descriptor.slug)
            if step.target_agent not in allowed:
                raise AgentValidationError(
                    f"Manager selected unavailable agent '{step.target_agent}'.",
                    agent_slug=self.descriptor.slug,
                )
            key = (step.target_agent, step.objective.strip().lower())
            if key in seen_delegations:
                continue
            seen_delegations.add(key)
            await agent_message_bus.send(
                sender_agent=self.descriptor.slug,
                receiver_agent=step.target_agent,
                message_type="task_assignment",
                payload={"objective": step.objective, "priority": step.priority},
                expected_output=f"Structured result for: {step.objective[:120]}",
                context=context,
                session=session,
            )

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=structured.model_dump(),
            raw_text=llm_res.content,
            provider=llm_res.provider,
            model=llm_res.model,
            usage=llm_res.usage,
        )

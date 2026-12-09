"""Planner Agent implementation producing structured DAG execution plans."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentValidationError
from app.agents.base.agent_result import AgentResult
from app.agents.base.agent_state import AgentLifecycleState
from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor
from app.agents.planner.prompts import PLANNER_SYSTEM_PROMPT
from app.agents.planner.schemas import ExecutionPlanOutput, PlannerInput


class PlannerAgent(BaseAgent):
    """Task decomposition agent converting objectives into DAG subtasks."""

    descriptor = AgentDescriptor(
        slug="planner",
        name="Planner Agent",
        role="Task Decomposition & DAG Planner",
        description="Decomposes complex goals into ordered, parallelizable subtasks with dependencies and completion criteria.",
        capabilities=[
            "task_decomposition",
            "dependency_mapping",
            "parallel_grouping",
            "complexity_estimation",
            "completion_criteria",
        ],
        permission_boundaries=[
            "Produces plans only; does not execute side-effect tools directly",
        ],
        default_temperature=0.2,
        default_max_tokens=2048,
    )
    system_prompt = PLANNER_SYSTEM_PROMPT
    input_schema = PlannerInput
    output_schema = ExecutionPlanOutput

    async def _execute_impl(
        self,
        validated_input: PlannerInput,
        context: AgentExecutionContext,
        *,
        session: AsyncSession | None = None,
    ) -> AgentResult:
        prompt = f"Objective:\n{validated_input.prompt}"
        if validated_input.constraints:
            prompt += "\n\nConstraints:\n- " + "\n- ".join(validated_input.constraints)
        if validated_input.instructions:
            prompt += f"\n\nAdditional Instructions:\n{validated_input.instructions}"

        plan, llm_res = await self.invoke_structured_llm(
            prompt,
            schema=ExecutionPlanOutput,
            context=context,
            session=session,
        )

        # Phase 7 adaptive strategy & risk metadata enrichment
        if plan.execution_strategy == "targeted_pipeline":
            plan.execution_strategy = (
                "direct_execution"
                if plan.complexity == "low"
                else ("multi_agent_dag" if plan.complexity == "high" else "targeted_pipeline")
            )
        if not plan.expected_outputs:
            plan.expected_outputs = [s.expected_output or s.completion_criteria or s.title for s in plan.subtasks]
        if not plan.risk_assessment:
            plan.risk_assessment = {"risks": plan.risks, "subtask_count": len(plan.subtasks)}

        # Deterministic DAG check: validate all depends_on IDs exist and graph is acyclic
        step_ids = {s.step_id for s in plan.subtasks}
        adj: dict[str, list[str]] = {}
        for step in plan.subtasks:
            for dep in step.depends_on:
                if dep not in step_ids:
                    raise AgentValidationError(
                        f"Plan step '{step.step_id}' references unknown dependency '{dep}'.",
                        agent_slug=self.descriptor.slug,
                    )
                if dep == step.step_id:
                    raise AgentValidationError(
                        f"Plan step '{step.step_id}' cannot depend on itself.",
                        agent_slug=self.descriptor.slug,
                    )
            adj[step.step_id] = list(step.depends_on)

        # Cycle detection via DFS coloring (0=unvisited, 1=visiting, 2=visited)
        color: dict[str, int] = {}

        def _has_cycle(node: str) -> bool:
            state = color.get(node, 0)
            if state == 1:
                return True
            if state == 2:
                return False
            color[node] = 1
            for nxt in adj.get(node, []):
                if _has_cycle(nxt):
                    return True
            color[node] = 2
            return False

        for sid in step_ids:
            if _has_cycle(sid):
                raise AgentValidationError(
                    f"Plan contains a cyclic dependency involving step '{sid}'.",
                    agent_slug=self.descriptor.slug,
                )

        return AgentResult(
            execution_id=context.execution_id,
            agent_slug=self.descriptor.slug,
            status=AgentLifecycleState.COMPLETED,
            output=plan.model_dump(),
            raw_text=llm_res.content,
            provider=llm_res.provider,
            model=llm_res.model,
            usage=llm_res.usage,
        )

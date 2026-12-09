"""Adaptive Task Decomposition & Dynamic Replanning preserving valid completed work."""

from typing import Any

from app.reasoning.schemas import (
    DecomposedPlan,
    StrategySelection,
    SubtaskBlueprint,
    TaskAnalysisResult,
)


class TaskDecomposer:
    """Builds complexity-appropriate execution plans and replans dynamically around failures."""

    _CATEGORY_AGENT_PIPELINES: dict[str, list[tuple[str, str, str]]] = {
        "information_retrieval": [
            ("research", "Retrieve relevant verified information", "Verified facts and sources returned"),
        ],
        "research": [
            ("research", "Gather authoritative sources and findings", "Referenced findings gathered"),
            ("analysis", "Synthesize and evaluate findings", "Trade-offs and insights synthesized"),
        ],
        "data_analysis": [
            ("analysis", "Analyze data and metrics", "Quantitative insights and patterns produced"),
            ("writing", "Summarize analysis findings", "Clear structured analytical summary"),
        ],
        "coding": [
            ("analysis", "Design solution architecture and edge cases", "Implementation plan defined"),
            ("coding", "Implement code and run safe validation", "Validated implementation produced"),
        ],
        "debugging": [
            ("analysis", "Diagnose root cause from symptoms and logs", "Root cause hypothesis confirmed"),
            ("coding", "Produce targeted fix and regression check", "Fix and test result validated"),
        ],
        "document_generation": [
            ("writing", "Draft structured deliverable document", "Complete document produced"),
        ],
        "project_development": [
            ("research", "Inspect domain constraints and technical options", "Technical baseline established"),
            ("analysis", "Design architecture and module dependencies", "Architecture blueprint defined"),
            ("coding", "Implement core components and tests", "Tested implementation produced"),
            ("writing", "Produce technical documentation", "Documentation completed"),
        ],
        "planning": [
            ("analysis", "Assess constraints, risks, and milestones", "Milestone plan structured"),
        ],
        "problem_solving": [
            ("analysis", "Analyze problem and evaluate candidate approaches", "Recommended solution justified"),
        ],
        "multi_step_workflows": [
            ("research", "Collect required background context", "Context assembled"),
            ("analysis", "Evaluate options and structure solution", "Solution structured"),
            ("writing", "Compile final deliverable", "Deliverable compiled"),
        ],
        "external_tool_operations": [
            ("tools", "Match and execute authorized tool workflow", "Tool operation completed and audited"),
        ],
    }

    def decompose(
        self,
        analysis: TaskAnalysisResult,
        strategy: StrategySelection,
        *,
        preferred_agents: list[str] | None = None,
        available_agents: set[str] | None = None,
        memory_hints: list[dict[str, Any]] | None = None,
    ) -> DecomposedPlan:
        available = available_agents or {
            "research",
            "analysis",
            "coding",
            "writing",
            "verification",
            "memory",
            "tools",
        }
        pipeline = list(self._CATEGORY_AGENT_PIPELINES.get(analysis.task_category, [("analysis", "Analyze objective", "Solution produced")]))

        # Simple tasks use minimal direct execution
        if strategy.strategy_name == "direct_execution":
            primary_agent, title, criteria = pipeline[0]
            if preferred_agents:
                for p in preferred_agents:
                    if p in available and p not in ("manager", "planner", "verification"):
                        primary_agent = p
                        break
            if primary_agent not in available:
                primary_agent = next((a for a in available if a not in ("manager", "planner")), "analysis")
            subtasks = [
                SubtaskBlueprint(
                    step_id="step_1",
                    title=title,
                    assigned_agent=primary_agent,
                    instructions=analysis.problem_statement,
                    depends_on=[],
                    parallel_group=1,
                    expected_output=analysis.expected_output,
                    completion_criteria=criteria,
                )
            ]
        else:
            subtasks = []
            prev_step_id: str | None = None
            for idx, (agent_slug, title, criteria) in enumerate(pipeline, start=1):
                chosen = agent_slug if agent_slug in available else "analysis"
                step_id = f"step_{idx}"
                deps = [prev_step_id] if prev_step_id else []
                subtasks.append(
                    SubtaskBlueprint(
                        step_id=step_id,
                        title=title,
                        assigned_agent=chosen,
                        instructions=f"{title} for objective: {analysis.objective}",
                        depends_on=deps,
                        parallel_group=idx,
                        expected_output=criteria,
                        completion_criteria=criteria,
                    )
                )
                prev_step_id = step_id

            # Add Verification step for medium/high complexity when available
            if "verification" in available and all(s.assigned_agent != "verification" for s in subtasks):
                verify_step_id = f"step_{len(subtasks) + 1}"
                subtasks.append(
                    SubtaskBlueprint(
                        step_id=verify_step_id,
                        title="Verify completeness and quality",
                        assigned_agent="verification",
                        instructions=f"Verify all outputs against criteria for: {analysis.objective}",
                        depends_on=[subtasks[-1].step_id],
                        parallel_group=len(subtasks) + 1,
                        expected_output="Verification report",
                        completion_criteria="All requirements verified without critical contradictions.",
                    )
                )

        if memory_hints and subtasks:
            subtasks[0].metadata["memory_hints_count"] = len(memory_hints)

        return self._assemble_plan(analysis=analysis, strategy=strategy, subtasks=subtasks)

    def replan_preserving_completed(
        self,
        existing_plan: dict[str, Any],
        existing_subtasks: list[dict[str, Any]],
        *,
        reason: str,
        failed_step_id: str | None = None,
        unavailable_agents: set[str] | None = None,
        alternative_agent_map: dict[str, str] | None = None,
        strategy: StrategySelection,
        analysis: TaskAnalysisResult,
    ) -> DecomposedPlan:
        """Adapt plan after failure while preserving valid completed subtasks."""
        blocked_agents = unavailable_agents or set()
        alt_map = alternative_agent_map or {
            "research": "analysis",
            "tools": "research",
            "coding": "analysis",
            "writing": "analysis",
        }

        preserved_ids: list[str] = []
        adapted_subtasks: list[SubtaskBlueprint] = []
        for idx, sub in enumerate(existing_subtasks, start=1):
            sid = str(sub.get("step_id") or f"step_{idx}")
            status = sub.get("status", "pending")
            assigned = str(sub.get("assigned_agent", "analysis"))

            # Preserve completed steps that were not invalidated
            if status == "completed" and sid != failed_step_id:
                preserved_ids.append(sid)
                adapted_subtasks.append(
                    SubtaskBlueprint(
                        step_id=sid,
                        title=str(sub.get("title", sid)),
                        assigned_agent=assigned,
                        instructions=str(sub.get("instructions", "")),
                        depends_on=list(sub.get("depends_on", [])),
                        parallel_group=int(sub.get("parallel_group", idx)),
                        expected_output=str(sub.get("summary", "")),
                        completion_criteria=str(sub.get("completion_criteria", "")),
                        status="completed",
                        metadata=dict(sub.get("metadata", {})),
                    )
                )
                continue

            # Reassign failed or blocked agent if an alternative exists
            new_agent = assigned
            if assigned in blocked_agents or sid == failed_step_id:
                new_agent = alt_map.get(assigned, "analysis")
            adapted_subtasks.append(
                SubtaskBlueprint(
                    step_id=sid,
                    title=str(sub.get("title", sid)),
                    assigned_agent=new_agent,
                    instructions=f"{sub.get('instructions', '')}\n[Adapted after: {reason}]".strip(),
                    depends_on=list(sub.get("depends_on", [])),
                    parallel_group=int(sub.get("parallel_group", idx)),
                    expected_output=str(sub.get("expected_output", "")),
                    completion_criteria=str(sub.get("completion_criteria", "")),
                    status="pending",
                    metadata={**dict(sub.get("metadata", {})), "replanned": True},
                )
            )

        if not adapted_subtasks:
            return self.decompose(analysis, strategy)

        plan = self._assemble_plan(
            analysis=analysis,
            strategy=strategy,
            subtasks=adapted_subtasks,
            replan_reason=reason,
            preserved_steps=preserved_ids,
        )
        return plan

    @staticmethod
    def _assemble_plan(
        *,
        analysis: TaskAnalysisResult,
        strategy: StrategySelection,
        subtasks: list[SubtaskBlueprint],
        replan_reason: str | None = None,
        preserved_steps: list[str] | None = None,
    ) -> DecomposedPlan:
        assigned = list(dict.fromkeys(s.assigned_agent for s in subtasks))
        deps = {s.step_id: list(s.depends_on) for s in subtasks}
        expected = [s.expected_output or s.title for s in subtasks]
        return DecomposedPlan(
            objective=analysis.objective,
            complexity=analysis.complexity,
            execution_strategy=strategy,
            subtasks=subtasks,
            assigned_agents=assigned,
            dependencies=deps,
            expected_outputs=expected,
            completion_criteria=analysis.completion_criteria,
            risk_assessment={
                "risk_level": analysis.risk_level,
                "required_permissions": analysis.required_permissions,
                "dependencies": analysis.dependencies,
            },
            retry_limits={
                "max_retries": strategy.max_retries,
                "max_iterations": strategy.max_iterations,
            },
            replan_reason=replan_reason,
            preserved_steps=list(preserved_steps or []),
        )

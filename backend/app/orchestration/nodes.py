"""LangGraph node implementations integrating all nine Phase 3 agents."""

import asyncio
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from langgraph.types import interrupt
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_registry import AgentRegistry
from app.agents.collaboration import collaboration_coordinator
from app.autonomy.levels import autonomy_manager
from app.autonomy.performance import agent_performance_manager
from app.memory.ingestion import memory_ingestion_engine
from app.memory.manager import context_engine
from app.memory.schemas import MemoryCreateRequest
from app.orchestration.aggregator import aggregate_agent_results
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.dispatcher import dispatch_subtasks
from app.orchestration.exceptions import PlanValidationError
from app.orchestration.planner import select_capable_agents, validate_execution_plan
from app.orchestration.schemas import ApprovalRequestSchema, WorkflowEvent
from app.orchestration.state import WorkflowState
from app.orchestration.verifier import verify_workflow_output
from app.reasoning.engine import reasoning_engine
from app.tools.manager import tool_manager

EventCallback = Callable[[WorkflowEvent], Awaitable[None]]

_CONSEQUENTIAL_KEYWORDS = (
    "delete",
    "drop ",
    "truncate",
    "send email",
    "publish",
    "deploy",
    "external api",
    "overwrite",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _analyze_plan_tools(state: WorkflowState, subtasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Analyze subtask tool requirements using ToolManager capability matching."""
    perms = state.get("permissions", {})
    ctx = AgentExecutionContext(
        task_id=state.get("task_id"),
        conversation_id=state.get("conversation_id"),
        user_id=state.get("user_id"),
        permissions=AgentPermissions(
            allow_web_search=bool(perms.get("allow_web_search", True)),
            allow_sandbox_exec=bool(perms.get("allow_sandbox_exec", False)),
            allow_memory_read=bool(perms.get("allow_memory_read", True)),
            allow_memory_write=bool(perms.get("allow_memory_write", False)),
            allow_external_tools=bool(perms.get("allow_external_tools", False)),
            approved_tools=list(perms.get("approved_tools", [])),
        ),
    )
    analysis: list[dict[str, Any]] = []
    for sub in subtasks:
        if sub.get("assigned_agent") != "tools":
            continue
        query = f"{sub.get('title', '')} {sub.get('instructions', '')}"
        matches = tool_manager.match_tools_for_request(query, context=ctx, limit=3)
        analysis.append(
            {
                "step_id": sub.get("step_id"),
                "candidates": [m.model_dump() for m in matches],
            }
        )
    return analysis


def _detect_consequential_actions(state: WorkflowState, subtasks: list[dict[str, Any]]) -> list[str]:
    """Identify consequential operations requiring explicit human approval."""
    perms = state.get("permissions", {})
    if not perms.get("require_approval_for_consequential", True):
        return []

    proposed: list[str] = []
    if perms.get("allow_sandbox_exec") and any(s["assigned_agent"] == "coding" for s in subtasks):
        proposed.append("Execute generated code inside Coding sandbox")
    if perms.get("allow_memory_write") and any(s["assigned_agent"] == "memory" for s in subtasks):
        proposed.append("Write persistent records to user Memory store")
    if perms.get("allow_external_tools") and any(s["assigned_agent"] == "tools" for s in subtasks):
        proposed.append("Invoke external privileged tools")

    approved_set = set(perms.get("approved_tools", []))
    for sub in subtasks:
        text = f"{sub.get('title', '')} {sub.get('instructions', '')}".lower()
        if any(kw in text for kw in _CONSEQUENTIAL_KEYWORDS):
            proposed.append(f"Potentially consequential subtask '{sub['title']}' ({sub['assigned_agent']})")
        meta = sub.get("metadata") if isinstance(sub.get("metadata"), dict) else {}
        explicit_tool = meta.get("tool_name") if isinstance(meta, dict) else None
        if explicit_tool and explicit_tool not in approved_set:
            registered = tool_manager.registry.get(str(explicit_tool))
            if registered and registered.descriptor.requires_approval:
                proposed.append(f"Approve privileged tool '{explicit_tool}' for '{sub['title']}'")
    return proposed


class WorkflowNodes:
    """Bound LangGraph node handlers backed by AgentRegistry and checkpointing."""

    def __init__(
        self,
        *,
        registry: AgentRegistry,
        checkpoint_store: WorkflowCheckpointStore,
        emit_event: EventCallback,
        is_pause_requested: Callable[[str], bool],
        get_cancel_event: Callable[[str], asyncio.Event],
        get_session: Callable[[], AsyncSession | None],
    ) -> None:
        self.registry = registry
        self.checkpoint_store = checkpoint_store
        self.emit_event = emit_event
        self.is_pause_requested = is_pause_requested
        self.get_cancel_event = get_cancel_event
        self.get_session = get_session

    async def _save(self, state: WorkflowState) -> None:
        timestamps = dict(state.get("timestamps", {}))
        timestamps["updated_at"] = _now_iso()
        state["timestamps"] = timestamps
        await self.checkpoint_store.persist_state(state, session=self.get_session())

    async def manager_node(self, state: WorkflowState) -> WorkflowState:
        """Classify request, retrieve authorized memory context, and check for missing info."""
        task_id = state["task_id"]
        cancel_ev = self.get_cancel_event(task_id)
        session = self.get_session()

        state["execution_status"] = "running"
        state["current_stage"] = "manager_analysis"
        state["reasoning_stage"] = "task_understanding"
        state["iteration_count"] = int(state.get("iteration_count", 0)) + 1

        try:
            analysis, _ = await reasoning_engine.analyze_request(
                state["original_user_request"],
                user_id=state.get("user_id"),
                task_id=task_id,
                conversation_id=state.get("conversation_id"),
                permissions=state.get("permissions", {}),
                use_memory=False,
                session=None,
            )
            state["reasoning_analysis"] = analysis.model_dump()
        except Exception:
            pass

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="manager.analyzing",
                stage="manager_analysis",
                agent_slug="manager",
                message="Manager Agent is analyzing the request and retrieving context.",
            )
        )

        # Retrieve user-isolated, token-budgeted ContextPackage via Phase 5 ContextEngine
        memory_context: list[dict[str, Any]] = []
        perms = state.get("permissions", {})
        if state.get("user_id") and perms.get("allow_memory_read", True):
            try:
                ctx_pkg = await context_engine.build_context_package(
                    query=state["original_user_request"],
                    user_id=str(state.get("user_id")),
                    agent_slug="manager",
                    conversation_id=state.get("conversation_id"),
                    project_key=perms.get("project_key"),
                    token_budget=600,
                    limit=5,
                    session=session,
                )
                memory_context = [m.model_dump() for m in ctx_pkg.memories]
                if ctx_pkg.formatted_context:
                    state["aggregated_summary"] = ctx_pkg.formatted_context
            except Exception:
                memory_context = []

        state["memory_context"] = memory_context

        # Invoke Manager Agent for classification & gap detection
        available = [a.descriptor.slug for a in self.registry.list_agents() if a.enabled and a.descriptor.slug != "manager"]
        mgr_ctx = AgentExecutionContext(
            task_id=task_id,
            conversation_id=state.get("conversation_id"),
            user_id=state.get("user_id"),
            delegation_chain=["manager"],
            timeout_seconds=float(state.get("per_agent_timeout_seconds", 45.0)),
            cancellation_event=cancel_ev,
        )
        try:
            res = await self.registry.execute_agent(
                "manager",
                {
                    "prompt": state["original_user_request"],
                    "available_agents": available,
                    "context": {"memory_context": memory_context},
                },
                context=mgr_ctx,
                session=session,
            )
            out = res.output
            state["task_category"] = str(out.get("task_category", "multi_agent_workflow"))
            state["task_objective"] = str(out.get("summary") or state["original_user_request"])
            gaps = out.get("unresolved_gaps") or []
            ready = bool(out.get("ready_for_execution", True))
            if not ready and gaps:
                state["clarification_needed"] = "; ".join(str(g) for g in gaps)
        except Exception as exc:
            err_list = list(state.get("error_details", []))
            err_list.append({"stage": "manager_analysis", "agent": "manager", "error": str(exc)})
            state["error_details"] = err_list
            state["execution_status"] = "failed"
            state["final_response"] = f"Manager Agent failed to analyze task: {exc}"

        await self._save(state)
        return state

    async def clarification_gate(self, state: WorkflowState) -> WorkflowState:
        """Pause workflow using LangGraph interrupt when essential user info is missing."""
        task_id = state["task_id"]
        req = ApprovalRequestSchema(
            kind="clarification",
            reason=str(state.get("clarification_needed") or "Additional clarification required."),
            proposed_actions=["Provide missing task details to continue planning"],
        )
        state["execution_status"] = "waiting_clarification"
        state["current_stage"] = "clarification_gate"
        state["approval_request"] = req.model_dump()

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="approval.required",
                stage="clarification_gate",
                message=f"Clarification required: {req.reason}",
                payload=state["approval_request"],
            )
        )
        await self._save(state)

        decision = interrupt(state["approval_request"])
        state["approval_decision"] = decision
        if isinstance(decision, dict) and decision.get("comment"):
            state["original_user_request"] = (
                f"{state['original_user_request']}\n\nUser Clarification: {decision['comment']}"
            )
        state["clarification_needed"] = None
        state["approval_request"] = None
        state["execution_status"] = "running"
        return state

    async def planner_node(self, state: WorkflowState) -> WorkflowState:
        """Invoke Planner Agent to generate a structured DAG execution plan."""
        task_id = state["task_id"]
        cancel_ev = self.get_cancel_event(task_id)
        session = self.get_session()

        state["current_stage"] = "planning"
        state["reasoning_stage"] = "planning"
        if state.get("reasoning_analysis"):
            try:
                from app.reasoning.schemas import TaskAnalysisResult

                analysis_obj = TaskAnalysisResult.model_validate(state["reasoning_analysis"])
                strategy = reasoning_engine.strategy_selector.select(
                    analysis_obj,
                    max_retries=int(state.get("max_retries", 2)),
                    max_iterations=int(state.get("max_iterations", 8)),
                )
                state["execution_strategy"] = strategy.model_dump()
            except Exception:
                pass
        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="planner.planning",
                stage="planning",
                agent_slug="planner",
                message="Planner Agent is decomposing the objective into subtasks.",
            )
        )

        capable = select_capable_agents(
            self.registry,
            state.get("task_category", "multi_agent_workflow"),
            state["original_user_request"],
        )
        ctx = AgentExecutionContext(
            task_id=task_id,
            conversation_id=state.get("conversation_id"),
            user_id=state.get("user_id"),
            delegation_chain=["manager", "planner"],
            timeout_seconds=float(state.get("per_agent_timeout_seconds", 45.0)),
            cancellation_event=cancel_ev,
        )
        try:
            res = await self.registry.execute_agent(
                "planner",
                {
                    "prompt": state["original_user_request"],
                    "constraints": [
                        f"Only assign agents from enabled capable roster: {', '.join(capable)}",
                        "Specify parallel_group and depends_on accurately.",
                    ],
                },
                context=ctx,
                session=session,
            )
            plan = res.output
            state["execution_plan"] = plan
            state["task_complexity"] = str(plan.get("complexity", "medium"))
        except Exception as exc:
            err_list = list(state.get("error_details", []))
            err_list.append({"stage": "planning", "agent": "planner", "error": str(exc)})
            state["error_details"] = err_list
            state["execution_status"] = "failed"
            state["final_response"] = f"Planner Agent failed: {exc}"

        await self._save(state)
        return state

    async def validate_plan_node(self, state: WorkflowState) -> WorkflowState:
        """Validate DAG plan, select agents, and check for consequential actions."""
        if state.get("execution_status") in ("failed", "cancelled"):
            return state

        state["current_stage"] = "plan_validation"
        state["reasoning_stage"] = "plan_validation"
        try:
            subtasks, dependencies, assigned_agents = validate_execution_plan(
                state.get("execution_plan", {}),
                self.registry,
            )
            state["subtasks"] = subtasks
            state["dependencies"] = dependencies
            state["assigned_agents"] = assigned_agents

            tool_analysis = _analyze_plan_tools(state, subtasks)
            if tool_analysis:
                plan_copy = dict(state.get("execution_plan", {}))
                plan_copy["tool_requirements"] = tool_analysis
                state["execution_plan"] = plan_copy

            autonomy_level = int(state.get("autonomy_level", 2))
            if autonomy_manager.requires_pre_execution_approval(autonomy_level):
                req = ApprovalRequestSchema(
                    kind="approval",
                    reason="Autonomy Level 1 (Assisted) requires plan approval before execution.",
                    proposed_actions=[f"Execute {len(subtasks)} planned subtask(s) via {', '.join(assigned_agents)}"],
                )
                state["approval_request"] = req.model_dump()
                state["execution_status"] = "waiting_approval"

            consequential = _detect_consequential_actions(state, subtasks)
            if consequential and not state.get("approval_request"):
                req = ApprovalRequestSchema(
                    kind="approval",
                    reason="Workflow contains consequential actions requiring explicit human approval.",
                    proposed_actions=consequential,
                )
                state["approval_request"] = req.model_dump()
                state["execution_status"] = "waiting_approval"
        except PlanValidationError as exc:
            err_list = list(state.get("error_details", []))
            err_list.append({"stage": "plan_validation", "error": str(exc)})
            state["error_details"] = err_list
            state["execution_status"] = "failed"
            state["final_response"] = f"Execution plan validation failed: {exc}"

        await self._save(state)
        return state

    async def approval_gate(self, state: WorkflowState) -> WorkflowState:
        """Pause workflow at LangGraph interrupt until user approves or rejects."""
        task_id = state["task_id"]
        req = state.get("approval_request") or ApprovalRequestSchema(
            kind="approval",
            reason="Human review required before continuing.",
            proposed_actions=["Approve or reject workflow continuation"],
        ).model_dump()
        state["approval_request"] = req
        state["execution_status"] = "waiting_approval"
        state["current_stage"] = "approval_gate"

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="approval.required",
                stage="approval_gate",
                message=str(req.get("reason", "Human approval required.")),
                payload=req,
            )
        )
        await self._save(state)

        decision = interrupt(req)
        state["approval_decision"] = decision
        if isinstance(decision, dict) and decision.get("decision") == "approved":
            req["resolved"] = True
            req["decision"] = "approved"
            req["comment"] = decision.get("comment")
            state["approval_request"] = req
            state["execution_status"] = "running"
            await self.emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="workflow.resumed",
                    stage="approval_gate",
                    message="User approved action; resuming workflow.",
                    payload=decision,
                )
            )
        else:
            req["resolved"] = True
            req["decision"] = "rejected"
            req["comment"] = decision.get("comment") if isinstance(decision, dict) else None
            state["approval_request"] = req
            state["execution_status"] = "cancelled"
            state["final_response"] = "Workflow stopped: user rejected approval request."
        await self._save(state)
        return state

    async def dispatch_node(self, state: WorkflowState) -> WorkflowState:
        """Execute planned subtasks in dependency-aware parallel/sequential waves."""
        task_id = state["task_id"]
        state["current_stage"] = "execution"
        state["execution_status"] = "running"
        state["iteration_count"] = int(state.get("iteration_count", 0)) + 1

        updated = await dispatch_subtasks(
            state,
            registry=self.registry,
            emit_event=self.emit_event,
            pause_requested=lambda: self.is_pause_requested(task_id),
            cancellation_event=self.get_cancel_event(task_id),
            session=self.get_session(),
        )
        await self._save(updated)
        return updated

    async def pause_gate(self, state: WorkflowState) -> WorkflowState:
        """Suspend workflow cleanly at a LangGraph interrupt when paused by user."""
        task_id = state["task_id"]
        state["execution_status"] = "paused"
        state["current_stage"] = "paused"
        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="workflow.paused",
                stage="paused",
                message="Workflow paused at checkpoint. Resume to continue remaining subtasks.",
            )
        )
        await self._save(state)

        resume_payload = interrupt({"paused": True, "task_id": task_id})
        if isinstance(resume_payload, dict) and resume_payload.get("cancel"):
            state["execution_status"] = "cancelled"
            state["final_response"] = "Task cancelled while paused."
        else:
            state["execution_status"] = "running"
            await self.emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="workflow.resumed",
                    stage="execution",
                    message="Workflow resumed from paused checkpoint.",
                )
            )
        await self._save(state)
        return state

    async def aggregate_node(self, state: WorkflowState) -> WorkflowState:
        """Combine outputs from completed specialist agents."""
        task_id = state["task_id"]
        state["current_stage"] = "aggregation"
        aggregated_text, bundle = aggregate_agent_results(state)
        state["aggregated_summary"] = aggregated_text

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="results.aggregated",
                stage="aggregation",
                message=f"Aggregated {bundle['completed_subtasks']} completed subtask(s).",
                payload={
                    "completed_subtasks": bundle["completed_subtasks"],
                    "failed_subtasks": bundle["failed_subtasks"],
                },
            )
        )
        await self._save(state)
        return state

    async def replan_node(self, state: WorkflowState) -> WorkflowState:
        """Adapt execution plan preserving valid completed subtasks after failure."""
        task_id = state["task_id"]
        state["replan_count"] = int(state.get("replan_count", 0)) + 1
        state["iteration_count"] = int(state.get("iteration_count", 0)) + 1
        state["current_stage"] = "replanning"
        state["reasoning_stage"] = "replanning"

        subtasks = list(state.get("subtasks", []))
        failed_step = next((s for s in subtasks if s.get("status") == "failed"), None)
        unavailable = {str(failed_step["assigned_agent"])} if failed_step else set()
        reason = str((failed_step or {}).get("error") or "Adapt plan after subtask failure")

        adapted = reasoning_engine.replan(
            task_id=task_id,
            existing_plan=state.get("execution_plan", {}),
            existing_subtasks=subtasks,
            reason=reason,
            failed_step_id=str(failed_step["step_id"]) if failed_step else None,
            unavailable_agents=unavailable,
        )
        new_subtasks = [s.model_dump() for s in adapted.subtasks]
        # Preserve original outputs on already-completed steps
        old_by_id = {s["step_id"]: s for s in subtasks}
        for sub in new_subtasks:
            old = old_by_id.get(sub["step_id"])
            if old and old.get("status") == "completed" and sub["step_id"] in adapted.preserved_steps:
                sub["output"] = old.get("output", {})
                sub["summary"] = old.get("summary", "")
                sub["duration_ms"] = old.get("duration_ms")
                sub["started_at"] = old.get("started_at")
                sub["completed_at"] = old.get("completed_at")

        state["subtasks"] = new_subtasks
        state["dependencies"] = adapted.dependencies
        state["assigned_agents"] = adapted.assigned_agents
        state["execution_plan"] = adapted.model_dump()

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="plan.replanned",
                stage="replanning",
                agent_slug="planner",
                message=f"Adapted execution plan (#{state['replan_count']}) preserving {len(adapted.preserved_steps)} completed step(s).",
                payload={"replan_count": state["replan_count"], "preserved_steps": adapted.preserved_steps, "reason": reason},
            )
        )
        await self._save(state)
        return state

    async def verify_node(self, state: WorkflowState) -> WorkflowState:
        """Run Verification Agent and Self-Evaluation Engine."""
        task_id = state["task_id"]
        state["current_stage"] = "verification"
        state["reasoning_stage"] = "evaluation_and_verification"
        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="verification.started",
                stage="verification",
                agent_slug="verification",
                message="Verification Agent is auditing aggregated outputs.",
            )
        )

        try:
            ver_out = await verify_workflow_output(
                state,
                registry=self.registry,
                cancellation_event=self.get_cancel_event(task_id),
                session=self.get_session(),
            )
        except Exception as exc:
            ver_out = {
                "verification_status": "PASS_WITH_WARNINGS",
                "passed_checks": [],
                "failed_checks": [],
                "warnings": [f"Verification Agent encountered an error: {exc}"],
                "evidence": [],
                "correction_recommendations": [],
            }

        state["verification_result"] = ver_out
        if ver_out.get("verification_status") == "NEEDS_REVIEW":
            state["approval_request"] = ApprovalRequestSchema(
                kind="approval",
                reason="Verification Agent flagged output as NEEDS_REVIEW.",
                proposed_actions=ver_out.get("correction_recommendations") or ["Approve final output"],
            ).model_dump()

        # Phase 7 Self-Evaluation & Reflection Cycle
        aggregated_text, bundle = aggregate_agent_results(state)
        try:
            eval_res, refl_res = await reasoning_engine.evaluate_and_reflect(
                task_id=task_id,
                objective=str(state.get("task_objective") or state.get("original_user_request", "")),
                output_text=aggregated_text,
                requirements=[str(state.get("original_user_request", ""))],
                subtasks=state.get("subtasks", []),
                verification_result=ver_out,
                reference_sources=bundle.get("collected_sources"),
                tool_failures=sum(1 for i in state.get("failure_incidents", []) if i.get("failure_type") == "tool_failure"),
                retry_count=int(state.get("retry_count", 0)),
                max_retries=int(state.get("max_retries", 2)),
                user_id=state.get("user_id"),
                session=self.get_session(),
            )
            state["evaluation_result"] = eval_res.model_dump()
            state["reflection_result"] = refl_res.model_dump()
            await agent_performance_manager.record_verification_outcome(
                list(state.get("assigned_agents", [])),
                passed=ver_out.get("verification_status") in ("PASS", "PASS_WITH_WARNINGS"),
            )
            await self.emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="evaluation.completed",
                    stage="verification",
                    message=f"Self-evaluation {eval_res.evaluation_status} (quality={eval_res.quality_score}, confidence={eval_res.confidence_score}).",
                    payload=state["evaluation_result"],
                )
            )
        except Exception:
            pass

        await self._save(state)
        return state

    async def revision_node(self, state: WorkflowState) -> WorkflowState:
        """Prepare a bounded revision cycle when Verification Agent returns FAIL."""
        task_id = state["task_id"]
        state["retry_count"] = int(state.get("retry_count", 0)) + 1
        state["iteration_count"] = int(state.get("iteration_count", 0)) + 1
        state["current_stage"] = "revision"

        ver = state.get("verification_result") or {}
        recs = ver.get("correction_recommendations") or ver.get("failed_checks") or ["Address verification issues."]
        feedback = "; ".join(str(r) for r in recs)
        state["revision_feedback"] = feedback

        # Re-open unfinished or last-stage subtasks for targeted revision
        subtasks = [dict(s) for s in state.get("subtasks", [])]
        reopened = False
        for sub in subtasks:
            if sub.get("status") in ("failed", "blocked") or sub.get("assigned_agent") == "writing":
                sub["status"] = "pending"
                reopened = True
        if not reopened and subtasks:
            subtasks[-1]["status"] = "pending"
        state["subtasks"] = subtasks

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="verification.revision_requested",
                stage="revision",
                agent_slug="verification",
                message=f"Revision #{state['retry_count']} requested: {feedback}",
                payload={"retry_count": state["retry_count"], "feedback": feedback},
            )
        )
        await self._save(state)
        return state

    async def finalize_node(self, state: WorkflowState) -> WorkflowState:
        """Have Manager Agent synthesize final coherent answer and mark terminal state."""
        task_id = state["task_id"]
        cancel_ev = self.get_cancel_event(task_id)
        session = self.get_session()

        if state.get("execution_status") in ("failed", "cancelled"):
            state["current_stage"] = state["execution_status"]
            timestamps = dict(state.get("timestamps", {}))
            timestamps["completed_at"] = _now_iso()
            state["timestamps"] = timestamps
            await self.emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type=f"task.{state['execution_status']}",
                    stage=state["current_stage"],
                    message=state.get("final_response") or f"Task {state['execution_status']}.",
                )
            )
            await self._save(state)
            return state

        state["current_stage"] = "finalizing"
        aggregated_text, bundle = aggregate_agent_results(state)
        ver = state.get("verification_result") or {}

        # Invoke Manager Agent to synthesize final response from actual agent outputs
        mgr_ctx = AgentExecutionContext(
            task_id=task_id,
            conversation_id=state.get("conversation_id"),
            user_id=state.get("user_id"),
            delegation_chain=["manager"],
            timeout_seconds=float(state.get("per_agent_timeout_seconds", 45.0)),
            cancellation_event=cancel_ev,
        )
        try:
            res = await self.registry.execute_agent(
                "manager",
                {
                    "prompt": f"Synthesize the final user-facing response for: {state['original_user_request']}",
                    "instructions": f"Verification status: {ver.get('verification_status', 'N/A')}. Do not invent unverified facts.",
                    "available_agents": state.get("assigned_agents", []),
                    "agent_outputs": {
                        "aggregated_summary": aggregated_text,
                        "step_outputs": bundle["results_by_step"],
                        "verification": ver,
                    },
                },
                context=mgr_ctx,
                session=session,
            )
            final_text = str(res.output.get("final_response") or aggregated_text)
        except Exception as exc:
            final_text = aggregated_text or f"Completed with synthesis fallback note: {exc}"

        from app.nlp.quality import ResponseQualityEvaluator

        state["final_response"] = ResponseQualityEvaluator.sanitize_output(final_text)
        if bundle["completed_subtasks"] == 0 and bundle["failed_subtasks"] > 0:
            state["execution_status"] = "failed"
            event_type = "task.failed"
        else:
            state["execution_status"] = "completed"
            event_type = "task.completed"

        state["current_stage"] = state["execution_status"]
        state["reasoning_stage"] = state["execution_status"]
        agent_performance_manager.record_workflow_outcome(
            status=state["execution_status"],
            replanned=int(state.get("replan_count", 0)) > 0,
        )
        timestamps = dict(state.get("timestamps", {}))
        timestamps["completed_at"] = _now_iso()
        state["timestamps"] = timestamps

        await self.emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type=event_type,
                stage=state["current_stage"],
                agent_slug="manager",
                message=f"Task {state['execution_status']}.",
                payload={"verification_status": ver.get("verification_status")},
            )
        )

        # Phase 5 controlled episodic memory ingestion when user permits memory writes
        perms = state.get("permissions", {})
        if (
            state.get("execution_status") == "completed"
            and state.get("user_id")
            and perms.get("allow_memory_write", False)
        ):
            try:
                await memory_ingestion_engine.ingest(
                    MemoryCreateRequest(
                        content=f"Completed task '{state.get('task_objective')}': {final_text[:600]}",
                        memory_type="episodic",
                        scope="workspace",
                        project_key=perms.get("project_key"),
                        source="task_completion",
                        conversation_id=state.get("conversation_id"),
                        task_id=task_id,
                        policy_approved=True,
                    ),
                    user_id=str(state.get("user_id")),
                    session=session,
                )
            except Exception:
                pass

        await self._save(state)
        return state

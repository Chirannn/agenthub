"""Dependency-aware parallel and sequential subtask dispatcher."""

import asyncio
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.agents.base.agent_errors import AgentCancelledError
from app.agents.base.agent_registry import AgentRegistry
from app.agents.collaboration import collaboration_coordinator
from app.agents.communication import agent_message_bus
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.memory.privacy import format_untrusted_memory_block
from app.orchestration.schemas import WorkflowEvent
from app.orchestration.state import WorkflowState

EventCallback = Callable[[WorkflowEvent], Awaitable[None]]


def _build_agent_payload(
    subtask: dict[str, Any],
    state: WorkflowState,
    upstream_outputs: dict[str, Any],
) -> dict[str, Any]:
    """Construct least-privilege agent input payload from subtask & upstream dependencies."""
    agent_slug = subtask["assigned_agent"]
    instructions = subtask["instructions"]
    revision_note = state.get("revision_feedback")
    if revision_note:
        instructions = f"{instructions}\n\nRevision Feedback:\n{revision_note}"

    role_categories = {
        "planner": {"episodic", "long_term", "semantic"},
        "research": {"semantic", "episodic"},
        "analysis": {"semantic", "episodic", "working"},
        "coding": {"semantic", "long_term", "episodic"},
        "writing": {"long_term", "semantic", "episodic"},
        "verification": {"long_term", "episodic", "semantic"},
        "tools": {"long_term", "semantic"},
    }.get(agent_slug, {"semantic", "long_term"})

    scoped_memories = [
        m for m in state.get("memory_context", [])
        if m.get("memory_type", "semantic") in role_categories
    ]
    formatted_mem = format_untrusted_memory_block(scoped_memories)
    if formatted_mem:
        instructions = f"{instructions}\n\n{formatted_mem}"

    base_payload: dict[str, Any] = {
        "prompt": instructions,
        "instructions": f"Task Objective: {state.get('task_objective') or state.get('original_user_request')}",
        "context": {
            "step_id": subtask["step_id"],
            "completion_criteria": subtask.get("completion_criteria", ""),
            "upstream_outputs": upstream_outputs,
            "memory_context": scoped_memories,
            "formatted_memory_context": formatted_mem,
        },
    }

    if agent_slug == "analysis":
        base_payload["evidence_data"] = list(upstream_outputs.values())
    elif agent_slug == "research":
        base_payload["use_web_search"] = bool(state.get("permissions", {}).get("allow_web_search", True))
    elif agent_slug == "coding":
        base_payload["run_in_sandbox"] = bool(state.get("permissions", {}).get("allow_sandbox_exec", False))
    elif agent_slug == "writing":
        base_payload["document_type"] = "research_report"
        base_payload["generate_downloadable_artifact"] = True
    elif agent_slug == "verification":
        base_payload["target_output"] = upstream_outputs
        base_payload["requirements"] = [state.get("original_user_request", "")]
    elif agent_slug == "tools":
        meta = subtask.get("metadata") if isinstance(subtask.get("metadata"), dict) else {}
        if meta.get("tool_name"):
            base_payload["action"] = "execute"
            base_payload["tool_name"] = meta["tool_name"]
            base_payload["arguments"] = meta.get("arguments", {})
        else:
            base_payload["action"] = "select"

    return base_payload


async def dispatch_subtasks(
    state: WorkflowState,
    *,
    registry: AgentRegistry,
    emit_event: EventCallback,
    pause_requested: Callable[[], bool],
    cancellation_event: asyncio.Event,
    session: AsyncSession | None = None,
) -> WorkflowState:
    """Execute subtasks in dependency-ordered parallel/sequential waves."""
    task_id = state["task_id"]
    correlation_id = state.get("correlation_id", task_id)
    subtasks = [dict(s) for s in state.get("subtasks", [])]
    agent_results: dict[str, dict[str, Any]] = dict(state.get("agent_results", {}))
    agent_messages: list[dict[str, Any]] = list(state.get("agent_messages", []))
    error_details: list[dict[str, Any]] = list(state.get("error_details", []))
    failure_incidents: list[dict[str, Any]] = list(state.get("failure_incidents", []))
    recovery_attempts: list[dict[str, Any]] = list(state.get("recovery_attempts", []))
    autonomy_level = int(state.get("autonomy_level", 2))
    resource_usage: dict[str, Any] = dict(
        state.get("resource_usage") or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "duration_ms": 0.0}
    )

    max_concurrency = max(1, int(state.get("max_concurrency", 3)))
    per_agent_timeout = float(state.get("per_agent_timeout_seconds", 45.0))
    perms_dict = state.get("permissions", {})
    semaphore = asyncio.Semaphore(max_concurrency)

    by_id = {s["step_id"]: s for s in subtasks}

    async def _run_single_subtask(sub: dict[str, Any]) -> None:
        step_id = sub["step_id"]
        agent_slug = sub["assigned_agent"]
        has_side_effects = agent_slug in ("memory", "tools") and bool(
            perms_dict.get("allow_memory_write") or perms_dict.get("allow_external_tools")
        )
        max_step_retries = 0 if has_side_effects else min(1, int(state.get("max_retries", 1)))

        upstream = {
            dep_id: agent_results[dep_id].get("output", {})
            for dep_id in sub.get("depends_on", [])
            if dep_id in agent_results
        }

        async with semaphore:
            if cancellation_event.is_set():
                raise AgentCancelledError(agent_slug)

            # Record structured task assignment envelope (DB persistence serialized after wave)
            env = await agent_message_bus.send(
                sender_agent="manager",
                receiver_agent=agent_slug,
                message_type="task_assignment",
                payload={
                    "step_id": step_id,
                    "title": sub["title"],
                    "correlation_id": correlation_id,
                },
                correlation_id=correlation_id,
                context=AgentExecutionContext(
                    task_id=task_id,
                    conversation_id=state.get("conversation_id"),
                    user_id=state.get("user_id"),
                    delegation_chain=["manager", "planner"],
                ),
                session=None,
            )
            agent_messages.append({**env.model_dump(), "correlation_id": correlation_id})

            await emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="agent.assigned",
                    stage="dispatch",
                    agent_slug=agent_slug,
                    message=f"Assigned subtask '{sub['title']}' to {agent_slug}.",
                    payload={"step_id": step_id, "depends_on": sub.get("depends_on", [])},
                )
            )

            sub["status"] = "running"
            sub["started_at"] = datetime.now(timezone.utc).isoformat()
            started_perf = perf_counter()

            await emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="agent.started",
                    stage="execution",
                    agent_slug=agent_slug,
                    message=f"{agent_slug} started '{sub['title']}'.",
                    payload={"step_id": step_id},
                )
            )

            payload = _build_agent_payload(sub, state, upstream)
            last_exc: Exception | None = None

            for attempt in range(max_step_retries + 1):
                if cancellation_event.is_set():
                    raise AgentCancelledError(agent_slug)
                try:
                    ctx = AgentExecutionContext(
                        task_id=task_id,
                        conversation_id=state.get("conversation_id"),
                        user_id=state.get("user_id"),
                        permissions=AgentPermissions(
                            allow_web_search=bool(perms_dict.get("allow_web_search", True)),
                            allow_sandbox_exec=bool(perms_dict.get("allow_sandbox_exec", False)),
                            allow_memory_read=bool(perms_dict.get("allow_memory_read", True)),
                            allow_memory_write=bool(perms_dict.get("allow_memory_write", False)),
                            allow_external_tools=bool(perms_dict.get("allow_external_tools", False)),
                            approved_tools=list(perms_dict.get("approved_tools", [])),
                        ),
                        delegation_chain=["manager", agent_slug],
                        timeout_seconds=per_agent_timeout,
                        cancellation_event=cancellation_event,
                    )
                    res = await registry.execute_agent(agent_slug, payload, context=ctx, session=None)
                    duration_ms = round((perf_counter() - started_perf) * 1000, 2)
                    sub["status"] = "completed"
                    sub["attempts"] = attempt + 1
                    sub["completed_at"] = datetime.now(timezone.utc).isoformat()
                    sub["duration_ms"] = duration_ms
                    sub["output"] = res.output
                    sub["summary"] = str(res.output.get("summary") or f"{agent_slug} completed {sub['title']}.")
                    sub["error"] = None

                    resource_usage["prompt_tokens"] = int(resource_usage.get("prompt_tokens", 0)) + res.usage.prompt_tokens
                    resource_usage["completion_tokens"] = int(resource_usage.get("completion_tokens", 0)) + res.usage.completion_tokens
                    resource_usage["total_tokens"] = int(resource_usage.get("total_tokens", 0)) + res.usage.total_tokens
                    resource_usage["duration_ms"] = round(float(resource_usage.get("duration_ms", 0.0)) + duration_ms, 2)

                    await agent_performance_manager.record_execution(
                        agent_slug,
                        success=True,
                        duration_ms=duration_ms,
                        tokens=res.usage.total_tokens,
                        retries=attempt,
                        tool_name=(sub.get("metadata") or {}).get("tool_name") if isinstance(sub.get("metadata"), dict) else None,
                    )

                    structured_res = {
                        "agent_id": agent_slug,
                        "task_id": task_id,
                        "step_id": step_id,
                        "status": res.status.value,
                        "result": res.output,
                        "output": res.output,
                        "summary": sub["summary"],
                        "messages": [],
                        "errors": [],
                        "execution_duration": duration_ms,
                        "metadata": {
                            "execution_id": res.execution_id,
                            "provider": res.provider,
                            "model": res.model,
                            "usage": {
                                "prompt_tokens": res.usage.prompt_tokens,
                                "completion_tokens": res.usage.completion_tokens,
                                "total_tokens": res.usage.total_tokens,
                            },
                            "correlation_id": correlation_id,
                        },
                    }
                    agent_results[step_id] = structured_res

                    deliv_env = await agent_message_bus.send(
                        sender_agent=agent_slug,
                        receiver_agent="manager",
                        message_type="result_delivery",
                        payload={"step_id": step_id, "summary": sub["summary"], "correlation_id": correlation_id},
                        context=ctx,
                        session=None,
                    )
                    agent_messages.append({**deliv_env.model_dump(), "correlation_id": correlation_id})

                    await emit_event(
                        WorkflowEvent(
                            task_id=task_id,
                            event_type="agent.completed",
                            stage="execution",
                            agent_slug=agent_slug,
                            message=f"{agent_slug} completed '{sub['title']}' in {duration_ms}ms.",
                            payload={"step_id": step_id, "duration_ms": duration_ms, "summary": sub["summary"]},
                        )
                    )
                    return
                except AgentCancelledError:
                    sub["status"] = "cancelled"
                    raise
                except Exception as exc:
                    last_exc = exc
                    sub["retries"] = attempt + 1
                    if attempt < max_step_retries:
                        await asyncio.sleep(0.3 * (2**attempt))

            # Exhausted bounded retries: detect incident, attempt Level 3+ safe recovery, or isolate failure
            duration_ms = round((perf_counter() - started_perf) * 1000, 2)
            err_msg = str(last_exc or "Subtask failed.")
            meta = sub.get("metadata") if isinstance(sub.get("metadata"), dict) else {}
            tool_name = str(meta.get("tool_name")) if meta.get("tool_name") else None
            incident, rec_decision = await recovery_engine.detect_and_plan_recovery(
                task_id=task_id,
                error_message=err_msg,
                agent_slug=agent_slug,
                tool_name=tool_name,
                stage="execution",
                is_idempotent=not has_side_effects,
                attempt_number=max_step_retries,
                max_retries=max_step_retries,
                user_id=state.get("user_id"),
                diagnostics={"step_id": step_id, "title": sub.get("title")},
                session=None,
            )
            failure_incidents.append(incident.model_dump())
            await agent_performance_manager.record_execution(
                agent_slug,
                success=False,
                duration_ms=duration_ms,
                retries=max_step_retries,
                external_cause=incident.external_cause,
                tool_name=tool_name,
            )

            # Bounded alternative-agent / alternative-tool recovery under Level 3+ controlled autonomy
            if (
                autonomy_level >= 3
                and rec_decision.safe_to_recover
                and rec_decision.strategy in ("alternative_agent", "alternative_tool")
            ):
                alt_slug = rec_decision.alternative_agent or agent_slug
                alt_agent = registry.get(alt_slug)
                if alt_agent and alt_agent.enabled:
                    await emit_event(
                        WorkflowEvent(
                            task_id=task_id,
                            event_type="recovery.attempted",
                            stage="recovering",
                            agent_slug=alt_slug,
                            message=f"Attempting bounded recovery ({rec_decision.strategy}) for '{sub['title']}'.",
                            payload={"step_id": step_id, "strategy": rec_decision.strategy, "target_agent": alt_slug},
                        )
                    )
                    rec_started = perf_counter()
                    try:
                        alt_sub = dict(sub)
                        alt_sub["assigned_agent"] = alt_slug
                        if rec_decision.alternative_tool:
                            alt_meta = dict(meta)
                            alt_meta["tool_name"] = rec_decision.alternative_tool
                            alt_sub["metadata"] = alt_meta
                        alt_payload = _build_agent_payload(alt_sub, state, upstream)
                        alt_ctx = AgentExecutionContext(
                            task_id=task_id,
                            conversation_id=state.get("conversation_id"),
                            user_id=state.get("user_id"),
                            permissions=AgentPermissions(
                                allow_web_search=bool(perms_dict.get("allow_web_search", True)),
                                allow_sandbox_exec=bool(perms_dict.get("allow_sandbox_exec", False)),
                                allow_memory_read=bool(perms_dict.get("allow_memory_read", True)),
                                allow_memory_write=bool(perms_dict.get("allow_memory_write", False)),
                                allow_external_tools=bool(perms_dict.get("allow_external_tools", False)),
                                approved_tools=list(perms_dict.get("approved_tools", [])),
                            ),
                            delegation_chain=["manager", alt_slug],
                            timeout_seconds=per_agent_timeout,
                            cancellation_event=cancellation_event,
                        )
                        rec_res = await registry.execute_agent(alt_slug, alt_payload, context=alt_ctx, session=None)
                        rec_ms = round((perf_counter() - rec_started) * 1000, 2)
                        await recovery_engine.record_recovery_outcome(
                            incident.incident_id,
                            strategy=rec_decision.strategy,
                            success=True,
                            duration_ms=rec_ms,
                            details={"recovered_by_agent": alt_slug, "step_id": step_id},
                        )
                        recovery_attempts.append(
                            {"incident_id": incident.incident_id, "step_id": step_id, "strategy": rec_decision.strategy, "success": True}
                        )
                        sub["status"] = "completed"
                        sub["assigned_agent"] = alt_slug
                        sub["completed_at"] = datetime.now(timezone.utc).isoformat()
                        sub["duration_ms"] = round(duration_ms + rec_ms, 2)
                        sub["output"] = rec_res.output
                        sub["summary"] = str(rec_res.output.get("summary") or f"Recovered via {alt_slug}.")
                        sub["error"] = None
                        agent_results[step_id] = {
                            "agent_id": alt_slug,
                            "task_id": task_id,
                            "step_id": step_id,
                            "status": rec_res.status.value,
                            "result": rec_res.output,
                            "output": rec_res.output,
                            "summary": sub["summary"],
                            "messages": [],
                            "errors": [],
                            "execution_duration": sub["duration_ms"],
                            "metadata": {"recovered": True, "incident_id": incident.incident_id},
                        }
                        await agent_performance_manager.record_execution(
                            alt_slug,
                            success=True,
                            duration_ms=rec_ms,
                            tokens=rec_res.usage.total_tokens,
                        )
                        await emit_event(
                            WorkflowEvent(
                                task_id=task_id,
                                event_type="recovery.succeeded",
                                stage="execution",
                                agent_slug=alt_slug,
                                message=f"Recovered '{sub['title']}' using '{alt_slug}'.",
                                payload={"step_id": step_id, "incident_id": incident.incident_id},
                            )
                        )
                        return
                    except Exception as rec_exc:
                        rec_ms = round((perf_counter() - rec_started) * 1000, 2)
                        await recovery_engine.record_recovery_outcome(
                            incident.incident_id,
                            strategy=rec_decision.strategy,
                            success=False,
                            duration_ms=rec_ms,
                            details={"error": str(rec_exc)},
                        )
                        recovery_attempts.append(
                            {"incident_id": incident.incident_id, "step_id": step_id, "strategy": rec_decision.strategy, "success": False}
                        )

            sub["status"] = "failed"
            sub["completed_at"] = datetime.now(timezone.utc).isoformat()
            sub["duration_ms"] = duration_ms
            sub["error"] = err_msg
            error_details.append({"step_id": step_id, "agent": agent_slug, "error": err_msg})
            agent_results[step_id] = {
                "agent_id": agent_slug,
                "task_id": task_id,
                "step_id": step_id,
                "status": "FAILED",
                "result": {},
                "output": {},
                "summary": f"{agent_slug} failed: {err_msg}",
                "messages": [],
                "errors": [err_msg],
                "execution_duration": duration_ms,
                "metadata": {"correlation_id": correlation_id},
            }

            err_env = await agent_message_bus.send(
                sender_agent=agent_slug,
                receiver_agent="manager",
                message_type="error_report",
                payload={"step_id": step_id, "error": err_msg, "correlation_id": correlation_id},
                context=AgentExecutionContext(task_id=task_id, user_id=state.get("user_id")),
                session=None,
            )
            agent_messages.append({**err_env.model_dump(), "correlation_id": correlation_id})

            await emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="agent.failed",
                    stage="execution",
                    agent_slug=agent_slug,
                    message=f"{agent_slug} failed on '{sub['title']}': {err_msg}",
                    payload={"step_id": step_id, "error": err_msg},
                )
            )

    # Wave scheduling loop respecting dependencies, pause, and cancellation
    while True:
        if cancellation_event.is_set():
            state["execution_status"] = "cancelled"
            break
        if pause_requested():
            state["execution_status"] = "paused"
            break

        ready = [
            s
            for s in subtasks
            if s["status"] == "pending"
            and all(by_id[dep]["status"] == "completed" for dep in s.get("depends_on", []) if dep in by_id)
        ]

        if not ready:
            # Mark any pending subtasks blocked by failed upstream dependencies
            for s in subtasks:
                if s["status"] == "pending":
                    failed_deps = [d for d in s.get("depends_on", []) if d in by_id and by_id[d]["status"] in ("failed", "blocked")]
                    if failed_deps:
                        s["status"] = "blocked"
                        s["error"] = f"Blocked by failed dependencies: {', '.join(failed_deps)}"
            break

        if len(ready) > 1:
            await emit_event(
                WorkflowEvent(
                    task_id=task_id,
                    event_type="parallel.started",
                    stage="execution",
                    message=f"Executing {len(ready)} independent subtasks in parallel.",
                    payload={"step_ids": [s["step_id"] for s in ready]},
                )
            )

        await asyncio.gather(*(_run_single_subtask(s) for s in ready))

    state["subtasks"] = subtasks
    state["agent_results"] = agent_results
    state["agent_messages"] = agent_messages
    state["error_details"] = error_details
    state["failure_incidents"] = failure_incidents
    state["recovery_attempts"] = recovery_attempts
    state["resource_usage"] = resource_usage
    conflicts = collaboration_coordinator.detect_output_conflicts(agent_results)
    if conflicts:
        state["revision_feedback"] = "; ".join(conflicts)
    return state

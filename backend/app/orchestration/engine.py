"""Main Multi-Agent Orchestration Engine managing task lifecycle, HITL, and SSE/WS events."""

import asyncio
from collections.abc import AsyncIterator
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_registry import AgentRegistry, get_agent_registry
from app.api.v1.endpoints.ws import ws_manager
from app.autonomy.levels import autonomy_manager
from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import check_database_health, get_session_factory
from app.orchestration.checkpoint import WorkflowCheckpointStore, checkpoint_store
from app.orchestration.exceptions import (
    TaskControlError,
    TaskNotFoundError,
    TaskPermissionError,
)
from app.orchestration.graph import build_workflow_graph
from app.orchestration.nodes import WorkflowNodes
from app.orchestration.schemas import (
    ApprovalDecisionRequest,
    TaskCreateRequest,
    WorkflowEvent,
)
from app.orchestration.state import WorkflowState

logger = get_logger("agenthub.orchestration.engine")

_active_db_session: ContextVar[AsyncSession | None] = ContextVar("_active_db_session", default=None)


class OrchestrationEngine:
    """Coordinates LangGraph multi-agent execution, persistence, recovery, and streaming."""

    def __init__(
        self,
        *,
        registry: AgentRegistry | None = None,
        store: WorkflowCheckpointStore | None = None,
    ) -> None:
        self._registry = registry
        self.store = store or checkpoint_store
        self._running_tasks: dict[str, asyncio.Task[Any]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._pause_flags: dict[str, bool] = {}
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}

        nodes = WorkflowNodes(
            registry=self.registry,
            checkpoint_store=self.store,
            emit_event=self._emit_event,
            is_pause_requested=lambda tid: self._pause_flags.get(tid, False),
            get_cancel_event=self._get_cancel_event,
            get_session=lambda: _active_db_session.get(),
        )
        self.graph = build_workflow_graph(nodes, checkpointer=self.store.langgraph_saver)

    @property
    def registry(self) -> AgentRegistry:
        return self._registry or get_agent_registry()

    def reset(self) -> None:
        """Cancel active tasks and reset runtime state (used in tests)."""
        for ev in self._cancel_events.values():
            ev.set()
        for t in self._running_tasks.values():
            if not t.done():
                t.cancel()
        self._running_tasks.clear()
        self._cancel_events.clear()
        self._pause_flags.clear()
        self._subscribers.clear()
        self.store.clear()

    def _get_cancel_event(self, task_id: str) -> asyncio.Event:
        if task_id not in self._cancel_events:
            self._cancel_events[task_id] = asyncio.Event()
        return self._cancel_events[task_id]

    async def _emit_event(self, event: WorkflowEvent) -> None:
        payload = event.model_dump()
        self.store.append_event(event.task_id, payload)
        for q in list(self._subscribers.get(event.task_id, [])):
            await q.put(payload)
        try:
            from app.core.local_runtime import local_event_bus

            await local_event_bus.publish(f"task:{event.task_id}", payload)
            await local_event_bus.publish("monitor", payload)
        except Exception:
            pass
        try:
            await ws_manager.broadcast_json(
                {
                    "event": f"orchestration.{event.event_type}",
                    "timestamp": event.timestamp,
                    "data": payload,
                }
            )
        except Exception:
            pass
        if event.event_type in ("task.completed", "task.failed", "approval.required"):
            try:
                state = self.store.get_runtime_state(event.task_id)
                owner_uid = state.get("user_id") if state else None
                if owner_uid:
                    from app.platform.notifications import notification_service

                    cat = "approval" if event.event_type == "approval.required" else (
                        "failure" if event.event_type == "task.failed" else "task"
                    )
                    sev = "warning" if event.event_type == "approval.required" else (
                        "error" if event.event_type == "task.failed" else "success"
                    )
                    await notification_service.notify(
                        user_id=str(owner_uid),
                        category=cat,
                        severity=sev,
                        title=f"Workflow {event.event_type.replace('.', ' ').title()}",
                        message=event.message,
                        resource_type="task",
                        resource_id=event.task_id,
                    )
            except Exception:
                pass

    @staticmethod
    def _assert_access(state: WorkflowState, user_id: str | None) -> None:
        owner = state.get("user_id")
        if owner is None:
            return
        if user_id is None or str(owner) != str(user_id):
            raise TaskPermissionError("You do not have permission to access this task.")

    async def _get_state_or_404(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> WorkflowState:
        state = self.store.get_runtime_state(task_id)
        if state is None and session is not None:
            state = await self.store.load_from_db(task_id, session=session)
        if state is None:
            raise TaskNotFoundError(task_id)
        self._assert_access(state, user_id)
        return state

    async def create_task(
        self,
        request: TaskCreateRequest,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
        run_in_background: bool = True,
    ) -> WorkflowState:
        """Create, persist, and optionally launch a new multi-agent workflow."""
        task_id = str(uuid4())
        correlation_id = str(uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()

        autonomy_cfg = autonomy_manager.get_settings(user_id=user_id)
        requested_level = request.autonomy_level
        if requested_level is not None and requested_level > autonomy_cfg.max_allowed_level:
            from app.reasoning.exceptions import AutonomyPolicyError

            raise AutonomyPolicyError(
                f"Requested autonomy level {requested_level} exceeds configured max allowed level {autonomy_cfg.max_allowed_level}."
            )
        effective_autonomy = requested_level if requested_level is not None else autonomy_cfg.autonomy_level

        initial_state: WorkflowState = {
            "task_id": task_id,
            "conversation_id": request.conversation_id,
            "user_id": user_id,
            "correlation_id": correlation_id,
            "original_user_request": request.prompt,
            "task_objective": request.title,
            "task_complexity": "pending",
            "task_category": "pending",
            "execution_plan": {},
            "subtasks": [],
            "dependencies": {},
            "assigned_agents": [],
            "memory_context": [],
            "agent_messages": [],
            "agent_results": {},
            "aggregated_summary": "",
            "execution_status": "pending",
            "current_stage": "created",
            "verification_result": None,
            "approval_request": None,
            "approval_decision": None,
            "clarification_needed": None,
            "revision_feedback": None,
            "retry_count": 0,
            "max_retries": min(request.max_retries, autonomy_cfg.max_retries),
            "iteration_count": 0,
            "max_iterations": min(request.max_iterations, autonomy_cfg.max_iterations),
            "max_concurrency": request.max_concurrency,
            "per_agent_timeout_seconds": request.per_agent_timeout_seconds,
            "task_timeout_seconds": request.task_timeout_seconds,
            "permissions": request.permissions,
            "error_details": [],
            "final_response": "",
            "timestamps": {"created_at": now_iso, "updated_at": now_iso},
            "autonomy_level": effective_autonomy,
            "reasoning_stage": "created",
            "reasoning_analysis": {},
            "execution_strategy": {},
            "evaluation_result": None,
            "reflection_result": None,
            "failure_incidents": [],
            "recovery_attempts": [],
            "replan_count": 0,
            "max_replans": 2,
            "resource_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "duration_ms": 0.0},
        }

        await self.store.persist_state(initial_state, session=session)
        await self._emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="task.created",
                stage="created",
                message=f"Task '{request.title}' created.",
                payload={"correlation_id": correlation_id},
            )
        )

        if run_in_background:
            self._launch_graph(task_id, initial_state)
        else:
            await self._execute_graph(task_id, initial_state, session=session)
        return self.store.get_runtime_state(task_id) or initial_state

    def _launch_graph(self, task_id: str, input_or_command: Any) -> None:
        existing = self._running_tasks.get(task_id)
        if existing is not None and not existing.done():
            raise TaskControlError(f"Task '{task_id}' is already executing.")
        self._pause_flags[task_id] = False
        task = asyncio.create_task(self._execute_graph(task_id, input_or_command))
        self._running_tasks[task_id] = task

    async def _execute_graph(
        self,
        task_id: str,
        input_or_command: Any,
        *,
        session: AsyncSession | None = None,
    ) -> WorkflowState | None:
        config = {
            "configurable": {"thread_id": task_id},
            "recursion_limit": 40,
        }
        cancel_ev = self._get_cancel_event(task_id)
        current = self.store.get_runtime_state(task_id)
        timeout = float((current or {}).get("task_timeout_seconds", 240.0))

        # Bind optional DB session cleanly via ContextVar (skip probe if DB unreachable)
        token = None
        owned_session: AsyncSession | None = None
        if session is not None:
            token = _active_db_session.set(session)
        elif get_settings().APP_ENV != "test":
            try:
                db_health = await check_database_health()
                if db_health.get("available"):
                    owned_session = get_session_factory()()
                    token = _active_db_session.set(owned_session)
            except Exception:
                token = None

        try:
            if cancel_ev.is_set():
                return current
            await asyncio.wait_for(
                self.graph.ainvoke(input_or_command, config=config),
                timeout=timeout,
            )
            snapshot = await self.graph.aget_state(config)
            if snapshot and snapshot.values:
                merged = dict(snapshot.values)
                await self.store.persist_state(merged, session=_active_db_session.get())  # type: ignore[arg-type]
                return merged  # type: ignore[return-value]
            return self.store.get_runtime_state(task_id)
        except asyncio.TimeoutError:
            st = self.store.get_runtime_state(task_id)
            if st:
                st["execution_status"] = "failed"
                st["current_stage"] = "timeout"
                st["final_response"] = f"Workflow exceeded task timeout ({timeout}s)."
                errs = list(st.get("error_details", []))
                errs.append({"stage": "workflow", "error": st["final_response"]})
                st["error_details"] = errs
                await self.store.persist_state(st, session=_active_db_session.get())
                await self._emit_event(
                    WorkflowEvent(
                        task_id=task_id,
                        event_type="task.failed",
                        stage="timeout",
                        message=st["final_response"],
                    )
                )
            return st
        except asyncio.CancelledError:
            st = self.store.get_runtime_state(task_id)
            if st and st.get("execution_status") not in ("completed", "failed"):
                st["execution_status"] = "cancelled"
                st["current_stage"] = "cancelled"
                st["final_response"] = "Task cancelled by user."
                await self.store.persist_state(st, session=_active_db_session.get())
                await self._emit_event(
                    WorkflowEvent(
                        task_id=task_id,
                        event_type="task.cancelled",
                        stage="cancelled",
                        message="Task cancelled by user.",
                    )
                )
            return st
        except Exception as exc:
            logger.exception("Unhandled orchestration error for task %s", task_id)
            st = self.store.get_runtime_state(task_id)
            if st:
                st["execution_status"] = "failed"
                st["current_stage"] = "failed"
                st["final_response"] = f"Workflow failed: {exc}"
                errs = list(st.get("error_details", []))
                errs.append({"stage": "workflow", "error": str(exc)})
                st["error_details"] = errs
                await self.store.persist_state(st, session=_active_db_session.get())
                await self._emit_event(
                    WorkflowEvent(
                        task_id=task_id,
                        event_type="task.failed",
                        stage="failed",
                        message=str(exc),
                    )
                )
            return st
        finally:
            if token is not None:
                _active_db_session.reset(token)
            if owned_session is not None:
                await owned_session.close()

    async def list_tasks(self, *, user_id: str | None) -> list[WorkflowState]:
        """List tasks visible to the authenticated user."""
        items: list[WorkflowState] = []
        for state in self.store.list_runtime_states():
            owner = state.get("user_id")
            if owner is not None and (user_id is None or str(owner) != str(user_id)):
                continue
            items.append(state)
        items.sort(key=lambda x: (x.get("timestamps") or {}).get("created_at", ""), reverse=True)
        return items

    async def get_task(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> WorkflowState:
        return await self._get_state_or_404(task_id, user_id=user_id, session=session)

    async def pause_task(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> WorkflowState:
        state = await self._get_state_or_404(task_id, user_id=user_id, session=session)
        if state.get("execution_status") in ("completed", "failed", "cancelled"):
            raise TaskControlError(f"Cannot pause task in '{state.get('execution_status')}' state.")
        self._pause_flags[task_id] = True
        state["execution_status"] = "paused"
        state["current_stage"] = "paused"
        await self.store.persist_state(state, session=session)
        await self._emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="workflow.paused",
                stage="paused",
                message="Pause requested by user.",
            )
        )
        return state

    async def resume_task(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
        run_in_background: bool = True,
    ) -> WorkflowState:
        state = await self._get_state_or_404(task_id, user_id=user_id, session=session)
        status = state.get("execution_status")
        if status not in ("paused", "pending"):
            raise TaskControlError(f"Cannot resume task in '{status}' state.")

        self._pause_flags[task_id] = False
        state["execution_status"] = "running"
        await self.store.persist_state(state, session=session)

        config = {"configurable": {"thread_id": task_id}}
        snapshot = await self.graph.aget_state(config)
        if snapshot and snapshot.next:
            payload: Any = Command(resume={"resume": True})
        else:
            payload = state

        if run_in_background:
            self._launch_graph(task_id, payload)
        else:
            await self._execute_graph(task_id, payload, session=session)
        return self.store.get_runtime_state(task_id) or state

    async def submit_approval(
        self,
        task_id: str,
        decision: ApprovalDecisionRequest,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
        run_in_background: bool = True,
    ) -> WorkflowState:
        state = await self._get_state_or_404(task_id, user_id=user_id, session=session)
        if state.get("execution_status") not in ("waiting_approval", "waiting_clarification"):
            raise TaskControlError(
                f"Task '{task_id}' is not waiting for approval or clarification."
            )

        resume_data = decision.model_dump()
        config = {"configurable": {"thread_id": task_id}}
        snapshot = await self.graph.aget_state(config)
        payload: Any = Command(resume=resume_data) if (snapshot and snapshot.next) else state

        if run_in_background:
            self._launch_graph(task_id, payload)
        else:
            await self._execute_graph(task_id, payload, session=session)
        return self.store.get_runtime_state(task_id) or state

    async def cancel_task(
        self,
        task_id: str,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> WorkflowState:
        state = await self._get_state_or_404(task_id, user_id=user_id, session=session)
        if state.get("execution_status") in ("completed", "failed", "cancelled"):
            return state

        self._get_cancel_event(task_id).set()
        running = self._running_tasks.get(task_id)
        if running is not None and not running.done():
            running.cancel()

        state["execution_status"] = "cancelled"
        state["current_stage"] = "cancelled"
        state["final_response"] = "Task cancelled by user."
        timestamps = dict(state.get("timestamps", {}))
        timestamps["completed_at"] = datetime.now(timezone.utc).isoformat()
        state["timestamps"] = timestamps
        await self.store.persist_state(state, session=session)
        await self._emit_event(
            WorkflowEvent(
                task_id=task_id,
                event_type="task.cancelled",
                stage="cancelled",
                message="Task cancelled by user.",
            )
        )
        return state

    async def recover_interrupted_tasks(self, session: AsyncSession | None = None) -> list[str]:
        """Recover unfinished persisted tasks from PostgreSQL safely without duplication."""
        recovered = await self.store.find_interrupted_db_tasks(session=session)
        recovered_ids: list[str] = []
        for st in recovered:
            tid = str(st["task_id"])
            if st.get("execution_status") == "running":
                # Mark previously crashed 'running' tasks as paused for safe manual/auto resume
                st["execution_status"] = "paused"
                st["current_stage"] = "recovered_paused"
                await self.store.persist_state(st, session=session)
            recovered_ids.append(tid)
        return recovered_ids

    async def subscribe_events(self, task_id: str) -> AsyncIterator[dict[str, Any]]:
        """Yield historical + live workflow events for SSE consumers without race drops."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        subs = self._subscribers.setdefault(task_id, [])
        subs.append(queue)
        terminal_types = {"task.completed", "task.failed", "task.cancelled"}
        seen_ids: set[str] = set()
        saw_terminal = False
        try:
            for existing in self.store.get_events(task_id):
                eid = existing.get("event_id")
                if eid:
                    seen_ids.add(eid)
                if existing.get("event_type") in terminal_types:
                    saw_terminal = True
                yield existing

            if saw_terminal:
                return

            while True:
                evt = await queue.get()
                eid = evt.get("event_id")
                if eid and eid in seen_ids:
                    continue
                if eid:
                    seen_ids.add(eid)
                yield evt
                if evt.get("event_type") in terminal_types:
                    break
        finally:
            if task_id in self._subscribers and queue in self._subscribers[task_id]:
                self._subscribers[task_id].remove(queue)


_engine_instance: OrchestrationEngine | None = None


def get_orchestration_engine() -> OrchestrationEngine:
    """Return the singleton Phase 4 OrchestrationEngine instance."""
    global _engine_instance
    if _engine_instance is None:
        _engine_instance = OrchestrationEngine()
    return _engine_instance

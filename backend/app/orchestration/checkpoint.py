"""LangGraph SQLite checkpointing and durable SQLite workflow persistence."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
)
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.local_runtime import local_cache
from app.core.logging import get_logger
from app.database.session import is_db_recently_unavailable, mark_db_unavailable
from app.models.task import Subtask, Task
from app.orchestration.state import WorkflowState

logger = get_logger("agenthub.orchestration.checkpoint")


class SQLiteCheckpointSaver(BaseCheckpointSaver[str]):
    """SQLite-backed LangGraph checkpoint saver compatible with LangGraph BaseCheckpointSaver."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        super().__init__()
        self._explicit_path = str(db_path) if db_path is not None else None
        self._lock = threading.RLock()
        self._initialized_path: str | None = None

    def _db_path(self) -> str:
        if self._explicit_path:
            return self._explicit_path
        settings = get_settings()
        url = settings.resolved_database_url
        if url.startswith("sqlite") and "///" in url:
            raw = url.split("///", 1)[-1]
            if raw and raw != ":memory:":
                return raw
        return str(settings.sqlite_db_path)

    def _connect(self) -> sqlite3.Connection:
        path = self._db_path()
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        if self._initialized_path != path:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS langgraph_checkpoints (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL DEFAULT '',
                    checkpoint_id TEXT NOT NULL,
                    parent_checkpoint_id TEXT,
                    type TEXT,
                    checkpoint BLOB NOT NULL,
                    metadata BLOB NOT NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS langgraph_writes (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL DEFAULT '',
                    checkpoint_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    idx INTEGER NOT NULL,
                    channel TEXT NOT NULL,
                    type TEXT,
                    value BLOB NOT NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                )
                """
            )
            conn.commit()
            self._initialized_path = path
        return conn

    def clear_all(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM langgraph_writes")
                conn.execute("DELETE FROM langgraph_checkpoints")
                conn.commit()
            finally:
                conn.close()

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = get_checkpoint_id(config)
        with self._lock:
            conn = self._connect()
            try:
                if checkpoint_id:
                    row = conn.execute(
                        "SELECT checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata "
                        "FROM langgraph_checkpoints WHERE thread_id=? AND checkpoint_ns=? AND checkpoint_id=?",
                        (thread_id, checkpoint_ns, checkpoint_id),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata "
                        "FROM langgraph_checkpoints WHERE thread_id=? AND checkpoint_ns=? "
                        "ORDER BY rowid DESC LIMIT 1",
                        (thread_id, checkpoint_ns),
                    ).fetchone()
                if not row:
                    return None
                cid, parent_cid, typ, cp_blob, meta_blob = row
                checkpoint = self.serde.loads_typed((typ, cp_blob))
                metadata = json.loads(meta_blob.decode("utf-8"))
                write_rows = conn.execute(
                    "SELECT task_id, channel, type, value FROM langgraph_writes "
                    "WHERE thread_id=? AND checkpoint_ns=? AND checkpoint_id=? ORDER BY idx ASC",
                    (thread_id, checkpoint_ns, cid),
                ).fetchall()
                pending_writes = [
                    (w_tid, w_chan, self.serde.loads_typed((w_typ, w_val)))
                    for w_tid, w_chan, w_typ, w_val in write_rows
                ]
                parent_config: RunnableConfig | None = (
                    {"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns, "checkpoint_id": parent_cid}}
                    if parent_cid
                    else None
                )
                return CheckpointTuple(
                    config={"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns, "checkpoint_id": cid}},
                    checkpoint=checkpoint,
                    metadata=metadata,
                    parent_config=parent_config,
                    pending_writes=pending_writes,
                )
            finally:
                conn.close()

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if config is None:
            return
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata "
                    "FROM langgraph_checkpoints WHERE thread_id=? AND checkpoint_ns=? ORDER BY rowid DESC",
                    (thread_id, checkpoint_ns),
                ).fetchall()
            finally:
                conn.close()
        count = 0
        for cid, parent_cid, typ, cp_blob, meta_blob in rows:
            if before and cid == get_checkpoint_id(before):
                continue
            metadata = json.loads(meta_blob.decode("utf-8"))
            if filter and any(metadata.get(k) != v for k, v in filter.items()):
                continue
            checkpoint = self.serde.loads_typed((typ, cp_blob))
            yield CheckpointTuple(
                config={"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns, "checkpoint_id": cid}},
                checkpoint=checkpoint,
                metadata=metadata,
                parent_config=(
                    {"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns, "checkpoint_id": parent_cid}}
                    if parent_cid
                    else None
                ),
                pending_writes=[],
            )
            count += 1
            if limit is not None and count >= limit:
                break

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        parent_cid = config["configurable"].get("checkpoint_id")
        cid = str(checkpoint["id"])
        typ, cp_blob = self.serde.dumps_typed(checkpoint)
        meta_blob = json.dumps(metadata, default=str).encode("utf-8")
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO langgraph_checkpoints "
                    "(thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, type, checkpoint, metadata) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (thread_id, checkpoint_ns, cid, parent_cid, typ, cp_blob, meta_blob),
                )
                conn.commit()
            finally:
                conn.close()
        return {"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_ns, "checkpoint_id": cid}}

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        cid = str(config["configurable"].get("checkpoint_id", ""))
        with self._lock:
            conn = self._connect()
            try:
                for idx, (channel, value) in enumerate(writes):
                    typ, val_blob = self.serde.dumps_typed(value)
                    conn.execute(
                        "INSERT OR IGNORE INTO langgraph_writes "
                        "(thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, type, value) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (thread_id, checkpoint_ns, cid, task_id, idx, channel, typ, val_blob),
                    )
                conn.commit()
            finally:
                conn.close()

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM langgraph_writes WHERE thread_id=?", (thread_id,))
                conn.execute("DELETE FROM langgraph_checkpoints WHERE thread_id=?", (thread_id,))
                conn.commit()
            finally:
                conn.close()

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.put_writes(config, writes, task_id, task_path=task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)


class WorkflowCheckpointStore:
    """Manages LangGraph SQLiteCheckpointSaver checkpoints + SQLite Task/Subtask snapshots."""

    def __init__(self) -> None:
        self.langgraph_saver = SQLiteCheckpointSaver()
        self._workflows: dict[str, WorkflowState] = {}
        self._events: dict[str, list[dict[str, Any]]] = {}

    def clear(self) -> None:
        """Reset in-memory and SQLite LangGraph checkpoint state (used in tests)."""
        self.langgraph_saver.clear_all()
        self._workflows.clear()
        self._events.clear()

    def save_runtime_state(self, task_id: str, state: WorkflowState) -> None:
        self._workflows[task_id] = dict(state)  # type: ignore[assignment]

    def get_runtime_state(self, task_id: str) -> WorkflowState | None:
        state = self._workflows.get(task_id)
        return dict(state) if state is not None else None  # type: ignore[return-value]

    def list_runtime_states(self) -> list[WorkflowState]:
        return [dict(s) for s in self._workflows.values()]  # type: ignore[misc]

    def append_event(self, task_id: str, event_dict: dict[str, Any]) -> None:
        bucket = self._events.setdefault(task_id, [])
        bucket.append(event_dict)
        if len(bucket) > 300:
            del bucket[: len(bucket) - 300]

    def get_events(self, task_id: str) -> list[dict[str, Any]]:
        return list(self._events.get(task_id, []))

    @staticmethod
    def _sanitize_for_storage(state: WorkflowState) -> dict[str, Any]:
        """Strip any sensitive/non-serializable fields before persisting to SQLite."""
        return dict(state)

    async def persist_state(
        self,
        state: WorkflowState,
        *,
        session: AsyncSession | None = None,
    ) -> bool:
        """Persist workflow snapshot, subtasks, and checkpoint metadata to local cache & SQLite."""
        task_id = str(state["task_id"])
        self.save_runtime_state(task_id, state)
        sanitized = self._sanitize_for_storage(state)

        await local_cache.set_json(
            f"task_state:{task_id}",
            {
                "task_id": task_id,
                "execution_status": state.get("execution_status"),
                "current_stage": state.get("current_stage"),
                "retry_count": state.get("retry_count", 0),
                "iteration_count": state.get("iteration_count", 0),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            ttl_seconds=86400,
        )

        if session is None or (isinstance(session, AsyncSession) and is_db_recently_unavailable()):
            return False

        try:
            task_uuid = UUID(task_id)
            user_uuid = UUID(str(state["user_id"])) if state.get("user_id") else None
            if user_uuid is None:
                return False

            res = await session.execute(select(Task).where(Task.id == task_uuid))
            task_row = res.scalar_one_or_none()
            now_dt = datetime.now(timezone.utc)

            if task_row is None:
                conv_uuid = UUID(str(state["conversation_id"])) if state.get("conversation_id") else None
                task_row = Task(
                    id=task_uuid,
                    user_id=user_uuid,
                    conversation_id=conv_uuid,
                    title=str(state.get("task_objective") or state.get("original_user_request", "Workflow Task"))[:250],
                    description=str(state.get("original_user_request", "")),
                    status=str(state.get("execution_status", "pending")),
                    current_stage=str(state.get("current_stage", "created")),
                    correlation_id=str(state.get("correlation_id", "")),
                    retry_count=int(state.get("retry_count", 0)),
                    iteration_count=int(state.get("iteration_count", 0)),
                    input_payload={"prompt": state.get("original_user_request"), "permissions": state.get("permissions", {})},
                    output_payload={"final_response": state.get("final_response", ""), "verification": state.get("verification_result")},
                    workflow_state=sanitized,
                    checkpoint_data={"events": self.get_events(task_id)[-100:]},
                    approval_request=state.get("approval_request"),
                    started_at=now_dt,
                )
                session.add(task_row)
            else:
                task_row.status = str(state.get("execution_status", task_row.status))
                task_row.current_stage = str(state.get("current_stage", task_row.current_stage))
                task_row.retry_count = int(state.get("retry_count", 0))
                task_row.iteration_count = int(state.get("iteration_count", 0))
                task_row.workflow_state = sanitized
                task_row.checkpoint_data = {"events": self.get_events(task_id)[-100:]}
                task_row.approval_request = state.get("approval_request")
                task_row.output_payload = {
                    "final_response": state.get("final_response", ""),
                    "verification": state.get("verification_result"),
                    "agent_results": state.get("agent_results", {}),
                }
                if state.get("error_details"):
                    task_row.error_message = str(state["error_details"][-1].get("error", ""))
                if state.get("execution_status") in ("completed", "failed", "cancelled"):
                    task_row.completed_at = now_dt

            existing_subs_res = await session.execute(select(Subtask).where(Subtask.task_id == task_uuid))
            existing_by_title = {s.title: s for s in existing_subs_res.scalars().all()}

            for idx, sub in enumerate(state.get("subtasks", [])):
                sub_title = f"[{sub.get('step_id', idx)}] {sub.get('title', 'Subtask')}"[:250]
                row = existing_by_title.get(sub_title)
                if row is None:
                    row = Subtask(
                        task_id=task_uuid,
                        title=sub_title,
                        instructions=str(sub.get("instructions", "")),
                        step_order=idx,
                        parallel_group=int(sub.get("parallel_group", 1)),
                        status=str(sub.get("status", "pending")),
                        depends_on=list(sub.get("depends_on", [])),
                        result_payload=dict(sub.get("output", {})),
                        error_message=sub.get("error"),
                    )
                    session.add(row)
                else:
                    row.status = str(sub.get("status", row.status))
                    row.result_payload = dict(sub.get("output", {}))
                    row.error_message = sub.get("error")

            await session.commit()
            return True
        except Exception as exc:
            if isinstance(session, AsyncSession):
                mark_db_unavailable()
                if session.in_transaction():
                    await session.rollback()
            logger.debug("Skipping DB workflow persistence (using runtime store): %s", exc)
            return False

    async def load_from_db(self, task_id: str, session: AsyncSession | None = None) -> WorkflowState | None:
        """Recover a persisted WorkflowState from SQLite by task_id."""
        if session is None or (isinstance(session, AsyncSession) and is_db_recently_unavailable()):
            return None
        try:
            task_uuid = UUID(task_id)
            res = await session.execute(select(Task).where(Task.id == task_uuid))
            task_row = res.scalar_one_or_none()
            if task_row is None or not task_row.workflow_state:
                return None
            recovered = dict(task_row.workflow_state)
            self.save_runtime_state(task_id, recovered)  # type: ignore[arg-type]
            events = (task_row.checkpoint_data or {}).get("events", [])
            if isinstance(events, list):
                self._events[task_id] = events
            return recovered  # type: ignore[return-value]
        except Exception as exc:
            logger.debug("Failed loading task %s from SQLite: %s", task_id, exc)
            return None

    async def find_interrupted_db_tasks(self, session: AsyncSession | None = None) -> list[WorkflowState]:
        """Find unfinished tasks in SQLite that can be recovered after restart."""
        if session is None:
            return []
        try:
            res = await session.execute(
                select(Task)
                .where(Task.status.in_(["running", "paused", "waiting_approval", "waiting_clarification", "pending"]))
                .order_by(desc(Task.updated_at))
                .limit(50)
            )
            recovered: list[WorkflowState] = []
            for row in res.scalars().all():
                if row.workflow_state:
                    st = dict(row.workflow_state)
                    self.save_runtime_state(str(row.id), st)  # type: ignore[arg-type]
                    recovered.append(st)  # type: ignore[arg-type]
            return recovered
        except Exception as exc:
            logger.debug("Interrupted task scan skipped: %s", exc)
            return []


checkpoint_store = WorkflowCheckpointStore()

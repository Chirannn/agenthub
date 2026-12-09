"""Standardized Agent-to-Agent Communication Protocol bus and log persistence."""

from collections import deque
import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentLoopError, AgentPermissionError
from app.agents.base.schemas import AgentMessageEnvelope, AgentMessageType
from app.core.logging import get_logger
from app.models.task import AgentCommunicationLog

logger = get_logger("agenthub.agents.comm")


class AgentMessageBus:
    """Routes structured inter-agent messages with user isolation and loop guards."""

    def __init__(self, max_memory_logs: int = 300) -> None:
        self._logs: deque[dict[str, Any]] = deque(maxlen=max_memory_logs)
        self._recent_fingerprints: deque[str] = deque(maxlen=500)

    def clear(self) -> None:
        self._logs.clear()
        self._recent_fingerprints.clear()

    @staticmethod
    def _fingerprint(
        *,
        task_id: str | None,
        sender_agent: str,
        receiver_agent: str,
        message_type: str,
        payload: dict[str, Any],
    ) -> str:
        raw = json.dumps(
            {
                "task_id": task_id,
                "sender": sender_agent,
                "receiver": receiver_agent,
                "type": message_type,
                "payload": payload,
            },
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    async def send(
        self,
        *,
        sender_agent: str,
        receiver_agent: str,
        message_type: AgentMessageType,
        payload: dict[str, Any],
        context: AgentExecutionContext,
        correlation_id: str | None = None,
        expected_output: str | None = None,
        execution_status: str = "dispatched",
        allow_duplicate: bool = True,
        session: AsyncSession | None = None,
    ) -> AgentMessageEnvelope:
        """Validate, deduplicate, log, and emit a structured agent-to-agent message."""
        if sender_agent == receiver_agent:
            raise AgentLoopError(
                f"Self-messaging blocked for agent '{sender_agent}'.",
                agent_slug=sender_agent,
            )

        if receiver_agent in context.delegation_chain and message_type == "task_assignment":
            raise AgentLoopError(
                f"Circular task_assignment blocked: {' -> '.join(context.delegation_chain)} -> {receiver_agent}.",
                agent_slug=receiver_agent,
            )

        fp = self._fingerprint(
            task_id=context.task_id,
            sender_agent=sender_agent,
            receiver_agent=receiver_agent,
            message_type=message_type,
            payload=payload,
        )
        if not allow_duplicate and fp in self._recent_fingerprints:
            raise AgentLoopError(
                f"Duplicate {message_type} blocked for {sender_agent} -> {receiver_agent} (task={context.task_id}).",
                agent_slug=receiver_agent,
            )
        self._recent_fingerprints.append(fp)

        envelope = AgentMessageEnvelope(
            correlation_id=correlation_id or context.task_id or context.execution_id,
            sender_agent=sender_agent,
            receiver_agent=receiver_agent,
            task_id=context.task_id,
            conversation_id=context.conversation_id,
            user_id=str(context.user_id) if context.user_id else None,
            message_type=message_type,
            payload=payload,
            expected_output=expected_output,
            execution_status=execution_status,
            context_summary={
                "execution_id": context.execution_id,
                "delegation_chain": context.delegation_chain,
            },
        )

        record = envelope.model_dump()
        self._logs.appendleft(record)
        logger.info(
            "AgentMessage [%s] %s -> %s (task=%s)",
            message_type,
            sender_agent,
            receiver_agent,
            context.task_id or "-",
        )

        if session is not None:
            try:
                task_uuid = UUID(context.task_id) if context.task_id else None
                if task_uuid is not None:
                    db_row = AgentCommunicationLog(
                        task_id=task_uuid,
                        message_type=message_type,
                        summary=f"{sender_agent} -> {receiver_agent}: {message_type}",
                        payload=record,
                    )
                    session.add(db_row)
                    await session.commit()
            except Exception as exc:
                logger.debug("Skipping DB AgentCommunicationLog write: %s", exc)
                await session.rollback()

        return envelope

    def list_messages(
        self,
        *,
        user_id: str | None = None,
        agent_slug: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return communication logs filtered strictly by authorized user scope."""
        results: list[dict[str, Any]] = []
        for item in self._logs:
            msg_user = item.get("user_id")
            if msg_user is not None and user_id is not None and str(msg_user) != str(user_id):
                continue
            if msg_user is not None and user_id is None:
                # Unauthenticated callers cannot read user-owned agent messages
                continue
            if agent_slug and item.get("sender_agent") != agent_slug and item.get("receiver_agent") != agent_slug:
                continue
            results.append(item)
            if len(results) >= limit:
                break
        return results

    def assert_message_access(self, envelope: AgentMessageEnvelope, context: AgentExecutionContext) -> None:
        """Ensure an agent cannot consume a message belonging to another user."""
        if envelope.user_id is None:
            return
        if context.user_id is None or str(envelope.user_id) != str(context.user_id):
            raise AgentPermissionError(
                "Cross-user agent message access denied.",
                agent_slug=envelope.receiver_agent,
            )


agent_message_bus = AgentMessageBus()

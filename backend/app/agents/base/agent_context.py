"""Isolated execution context carrying permissions, loop guards, and cancellation."""

import asyncio
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from app.agents.base.agent_errors import AgentLoopError, AgentPermissionError


@dataclass(slots=True)
class AgentPermissions:
    """Explicit capability boundaries enforced during agent execution."""

    allow_web_search: bool = True
    allow_sandbox_exec: bool = False
    allow_memory_read: bool = True
    allow_memory_write: bool = False
    allow_external_tools: bool = False
    approved_tools: list[str] = field(default_factory=list)


@dataclass
class AgentExecutionContext:
    """Per-execution context passed through BaseAgent and inter-agent messages."""

    execution_id: str = field(default_factory=lambda: str(uuid4()))
    task_id: str | None = None
    conversation_id: str | None = None
    user_id: UUID | str | None = None
    permissions: AgentPermissions = field(default_factory=AgentPermissions)
    delegation_chain: list[str] = field(default_factory=list)
    max_delegation_depth: int = 6
    timeout_seconds: float = 45.0
    shared_data: dict[str, Any] = field(default_factory=dict)
    cancellation_event: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def is_cancelled(self) -> bool:
        return self.cancellation_event.is_set()

    def cancel(self) -> None:
        """Signal cooperative cancellation for this execution."""
        self.cancellation_event.set()

    def derive_child_context(self, next_agent_slug: str) -> "AgentExecutionContext":
        """Create a bounded child context while guarding against infinite delegation loops."""
        if len(self.delegation_chain) >= self.max_delegation_depth:
            raise AgentLoopError(
                f"Maximum delegation depth ({self.max_delegation_depth}) exceeded before '{next_agent_slug}'.",
                agent_slug=next_agent_slug,
            )
        if next_agent_slug in self.delegation_chain:
            raise AgentLoopError(
                f"Circular agent delegation detected: {' -> '.join(self.delegation_chain)} -> {next_agent_slug}.",
                agent_slug=next_agent_slug,
            )
        return AgentExecutionContext(
            execution_id=str(uuid4()),
            task_id=self.task_id,
            conversation_id=self.conversation_id,
            user_id=self.user_id,
            permissions=self.permissions,
            delegation_chain=[*self.delegation_chain, next_agent_slug],
            max_delegation_depth=self.max_delegation_depth,
            timeout_seconds=self.timeout_seconds,
            shared_data=dict(self.shared_data),
            cancellation_event=self.cancellation_event,
        )

    def assert_user_access(self, resource_user_id: UUID | str | None, *, agent_slug: str) -> None:
        """Prevent unauthorized cross-user access to tasks, conversations, or memories."""
        if resource_user_id is None:
            return
        if self.user_id is None:
            raise AgentPermissionError(
                "User authentication context is required to access user-scoped resources.",
                agent_slug=agent_slug,
            )
        if str(self.user_id) != str(resource_user_id):
            raise AgentPermissionError(
                "Cross-user resource access denied.",
                agent_slug=agent_slug,
            )

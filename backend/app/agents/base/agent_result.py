"""Standardized execution result returned by all AgentHub agents."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.agents.base.agent_state import AgentLifecycleState
from app.integrations.ai.base import TokenUsage


@dataclass(slots=True)
class AgentResult:
    """Structured execution outcome from an agent invocation."""

    execution_id: str
    agent_slug: str
    status: AgentLifecycleState
    output: dict[str, Any] = field(default_factory=dict)
    raw_text: str = ""
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    duration_ms: float = 0.0
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "execution_id": self.execution_id,
            "agent_slug": self.agent_slug,
            "status": self.status.value,
            "output": self.output,
            "raw_text": self.raw_text,
            "provider": self.provider,
            "model": self.model,
            "usage": {
                "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens,
                "total_tokens": self.usage.total_tokens,
            },
            "duration_ms": self.duration_ms,
            "error": self.error,
            "warnings": self.warnings,
            "metadata": self.metadata,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

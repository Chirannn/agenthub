"""Controlled lifecycle states for AgentHub agents."""

from enum import Enum


class AgentLifecycleState(str, Enum):
    """Execution lifecycle state machine for every AgentHub agent."""

    IDLE = "IDLE"
    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    PROCESSING = "PROCESSING"
    WAITING = "WAITING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"

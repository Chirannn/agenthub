"""Backward-compatible re-exports for BaseAgent and AgentDescriptor."""

from app.agents.base.base_agent import BaseAgent
from app.agents.base.schemas import AgentDescriptor

__all__ = ["AgentDescriptor", "BaseAgent"]

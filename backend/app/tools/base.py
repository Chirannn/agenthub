"""BaseTool abstract contract for all AgentHub tools."""

from abc import ABC, abstractmethod
from typing import Any

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.schemas import ToolDescriptor
from app.tools.validation import validate_tool_arguments


class BaseTool(ABC):
    """Unified interface for builtin, sandbox, API, custom, and MCP tools."""

    descriptor: ToolDescriptor

    def validate_input(self, arguments: dict[str, Any]) -> None:
        """Validate input payload against this tool's schema."""
        validate_tool_arguments(
            self.descriptor.input_schema,
            arguments,
            tool_name=self.descriptor.name,
        )

    def requires_runtime_approval(self, arguments: dict[str, Any]) -> tuple[bool, str | None]:
        """Override when only certain actions/operations are consequential."""
        if self.descriptor.requires_approval:
            return True, f"Tool '{self.descriptor.name}' performs privileged or external operations."
        return False, None

    @abstractmethod
    async def execute(
        self,
        arguments: dict[str, Any],
        *,
        context: AgentExecutionContext,
    ) -> dict[str, Any]:
        """Execute validated tool action within permission and timeout boundaries."""

    async def health_check(self) -> dict[str, Any]:
        """Return health metadata for this tool."""
        return {
            "tool_name": self.descriptor.name,
            "status": self.descriptor.health_status,
            "is_enabled": self.descriptor.is_enabled,
        }

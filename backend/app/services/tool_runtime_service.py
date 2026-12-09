"""Backward-compatible facade delegating Phase 3-5 tool calls to Phase 6 ToolManager."""

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentPermissionError, AgentValidationError
from app.tools.exceptions import (
    ToolApprovalRequiredError,
    ToolNotFoundError,
    ToolPermissionError,
    ToolValidationError,
)
from app.tools.integrations.custom import CallableCustomTool
from app.tools.manager import tool_manager
from app.tools.schemas import ToolDescriptor


@dataclass
class RegisteredTool:
    """Legacy descriptor preserved for backwards compatibility with Phase 3-5 callers."""

    name: str
    category: str
    description: str
    requires_approval: bool
    required_permission: str | None
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolRuntimeService:
    """Facade wrapping Phase 6 `tool_manager` with Phase 3 agent exception translation."""

    def register(self, tool: RegisteredTool) -> None:
        async def _adapter(args: dict[str, Any], _ctx: AgentExecutionContext) -> dict[str, Any]:
            return await tool.handler(args)

        desc = ToolDescriptor(
            name=tool.name,
            category=tool.category if tool.category in (
                "web_search", "browser", "filesystem", "documents", "code",
                "productivity", "developer", "custom", "mcp", "data",
            ) else "custom",
            description=tool.description,
            requires_approval=tool.requires_approval,
            required_permissions=[tool.required_permission] if tool.required_permission else [],
            input_schema=tool.input_schema,
        )
        tool_manager.register_tool(CallableCustomTool(desc, _adapter))

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": d.name,
                "category": d.category,
                "description": d.description,
                "capabilities": d.capabilities,
                "requires_approval": d.requires_approval,
                "required_permission": d.required_permissions[0] if d.required_permissions else None,
                "required_permissions": d.required_permissions,
                "input_schema": d.input_schema,
                "is_enabled": d.is_enabled,
                "is_external": d.is_external,
                "integration_name": d.integration_name,
            }
            for d in tool_manager.list_tools(include_disabled=False)
        ]

    def get_history(self, limit: int = 50) -> list[dict[str, Any]]:
        return tool_manager.audit.get_history(limit=limit)

    async def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        context: AgentExecutionContext,
    ) -> dict[str, Any]:
        try:
            res = await tool_manager.execute_tool(tool_name, arguments, context=context)
            return res.output
        except (ToolPermissionError, ToolApprovalRequiredError) as exc:
            raise AgentPermissionError(exc.message, agent_slug="tools") from exc
        except (ToolNotFoundError, ToolValidationError) as exc:
            raise AgentValidationError(exc.message, agent_slug="tools") from exc


tool_runtime_service = ToolRuntimeService()

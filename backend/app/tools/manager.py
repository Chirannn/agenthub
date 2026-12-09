"""Central ToolManager orchestrating discovery, capability matching, execution, approvals, and MCP."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.audit import AuditManager
from app.tools.base import BaseTool
from app.tools.executor import ToolExecutor
from app.tools.integrations.browser import BrowserAutomationTool
from app.tools.integrations.code import CodeAnalyzeTool, SandboxCodeExecTool
from app.tools.integrations.connections import IntegrationConnectionManager
from app.tools.integrations.custom import CalculatorTool, DataAnalysisTool
from app.tools.integrations.developer import GitHubDeveloperTool
from app.tools.integrations.documents import (
    DocumentGenerationTool,
    DocumentProcessingTool,
    FileProcessingTool,
    PdfExtractionTool,
)
from app.tools.integrations.filesystem import FileSystemTool
from app.tools.integrations.mcp import MCPClientManager
from app.tools.integrations.productivity import ProductivityTool
from app.tools.integrations.web_search import WebSearchTool
from app.tools.permissions import PermissionManager
from app.tools.registry import ToolRegistryService
from app.tools.schemas import ToolCapabilityMatch, ToolDescriptor, ToolExecutionResult


class ToolManager:
    """Single source of truth for Phase 6 tools, integrations, approvals, and MCP servers."""

    def __init__(self) -> None:
        self.registry = ToolRegistryService()
        self.permissions = PermissionManager()
        self.audit = AuditManager()
        self.connections = IntegrationConnectionManager()
        self.mcp = MCPClientManager(self.registry)
        self.executor = ToolExecutor(
            registry=self.registry,
            permissions=self.permissions,
            audit=self.audit,
            connections=self.connections,
        )
        self._register_default_tools()

    def _register_default_tools(self) -> None:
        defaults: list[BaseTool] = [
            CalculatorTool(),
            DataAnalysisTool(),
            FileProcessingTool(),
            DocumentGenerationTool(),
            PdfExtractionTool(),
            DocumentProcessingTool(),
            WebSearchTool(self.connections),
            BrowserAutomationTool(),
            FileSystemTool(),
            SandboxCodeExecTool(),
            CodeAnalyzeTool(),
            ProductivityTool(),
            GitHubDeveloperTool(self.connections),
        ]
        for tool in defaults:
            self.registry.register(tool)

    def register_tool(self, tool: BaseTool) -> None:
        self.registry.register(tool)

    def list_tools(
        self,
        *,
        category: str | None = None,
        include_disabled: bool = True,
    ) -> list[ToolDescriptor]:
        return self.registry.list_tools(category=category, include_disabled=include_disabled)

    def match_tools_for_request(
        self,
        objective: str,
        *,
        context: AgentExecutionContext,
        category: str | None = None,
        limit: int = 5,
    ) -> list[ToolCapabilityMatch]:
        """Rank tools against a natural-language task objective and evaluate readiness."""
        scored = self.registry.search_by_capability(objective, category=category, limit=limit)
        matches: list[ToolCapabilityMatch] = []
        for tool, score in scored:
            desc = tool.descriptor
            missing_perms = self.permissions.missing_permissions(tool, context)
            missing_integration: str | None = None
            if desc.integration_name and not self.connections.is_connected(
                desc.integration_name, user_id=context.user_id
            ):
                missing_integration = desc.integration_name
            ready = len(missing_perms) == 0 and missing_integration is None
            matches.append(
                ToolCapabilityMatch(
                    tool_name=desc.name,
                    category=desc.category,
                    score=score,
                    reason=f"Matched capabilities {desc.capabilities[:3]} for {desc.category}.",
                    requires_approval=desc.requires_approval,
                    missing_permissions=missing_perms,
                    missing_integration=missing_integration,
                    is_ready=ready,
                )
            )
        return matches

    async def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        context: AgentExecutionContext,
        idempotency_key: str | None = None,
        explicitly_approved: bool = False,
        approval_id: str | None = None,
        timeout_seconds: float | None = None,
        session: AsyncSession | None = None,
    ) -> ToolExecutionResult:
        return await self.executor.execute(
            tool_name,
            arguments,
            context=context,
            idempotency_key=idempotency_key,
            explicitly_approved=explicitly_approved,
            approval_id=approval_id,
            timeout_seconds=timeout_seconds,
            session=session,
        )


tool_manager = ToolManager()

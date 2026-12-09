"""Trusted MCP (Model Context Protocol) server client & tool discovery manager."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any

import httpx

from app.agents.base.agent_context import AgentExecutionContext
from app.core.config import get_settings
from app.tools.base import BaseTool
from app.tools.exceptions import MCPError, ToolExecutionError
from app.tools.registry import ToolRegistryService
from app.tools.schemas import (
    MCPServerDescriptor,
    MCPServerRegistrationRequest,
    ToolDescriptor,
)
from app.tools.validation import validate_safe_external_url


@dataclass
class _RegisteredMCPServer:
    descriptor: MCPServerDescriptor
    auth_token: str | None = None
    timeout_seconds: float = 10.0
    discovered_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)


class MCPToolAdapter(BaseTool):
    """Wraps a discovered remote MCP server tool inside AgentHub's safety pipeline."""

    def __init__(
        self,
        *,
        manager: "MCPClientManager",
        server_name: str,
        remote_tool_name: str,
        description: str,
        input_schema: dict[str, Any],
        requires_approval: bool,
        timeout_seconds: float,
    ) -> None:
        self._manager = manager
        self._server_name = server_name
        self._remote_tool_name = remote_tool_name
        self.descriptor = ToolDescriptor(
            name=f"mcp.{server_name}.{remote_tool_name}",
            category="mcp",
            description=description or f"MCP tool '{remote_tool_name}' on server '{server_name}'.",
            capabilities=["mcp", server_name, remote_tool_name],
            input_schema=input_schema or {"type": "object", "properties": {}},
            output_schema={"type": "object"},
            required_permissions=["allow_external_tools"],
            requires_approval=requires_approval,
            is_external=True,
            is_idempotent=False,
            integration_name="mcp",
            timeout_seconds=timeout_seconds,
            rate_limit_per_minute=20,
            consequential_actions=[f"mcp:{server_name}:{remote_tool_name}"] if requires_approval else [],
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        return await self._manager.invoke_tool(
            server_name=self._server_name,
            remote_tool_name=self._remote_tool_name,
            arguments=arguments,
        )


class MCPClientManager:
    """Manages trusted configured MCP HTTP/SSE servers, discovery, health, and calls."""

    def __init__(self, registry: ToolRegistryService) -> None:
        self._registry = registry
        self._servers: dict[str, _RegisteredMCPServer] = {}
        self._load_configured_servers()

    def _load_configured_servers(self) -> None:
        raw = get_settings().MCP_SERVERS_JSON.strip()
        if not raw:
            return
        try:
            items = json.loads(raw)
        except Exception:
            return
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                req = MCPServerRegistrationRequest(**item)
                self.register_server(req)
            except Exception:
                continue

    def register_server(self, req: MCPServerRegistrationRequest) -> MCPServerDescriptor:
        if not req.trusted:
            raise MCPError("Untrusted MCP servers cannot be registered.", server_name=req.server_name, status_code=403)
        validate_safe_external_url(req.endpoint_url)
        desc = MCPServerDescriptor(
            server_name=req.server_name,
            transport=req.transport,
            endpoint_url=req.endpoint_url.rstrip("/"),
            description=req.description,
            trusted=True,
            requires_approval=req.requires_approval,
            is_enabled=True,
            health_status="unknown",
        )
        self._servers[req.server_name] = _RegisteredMCPServer(
            descriptor=desc,
            auth_token=req.auth_token,
            timeout_seconds=req.timeout_seconds,
        )
        return desc

    def remove_server(self, server_name: str) -> bool:
        entry = self._servers.pop(server_name, None)
        if entry is None:
            return False
        for tool_name in list(entry.discovered_schemas):
            self._registry.unregister(f"mcp.{server_name}.{tool_name}")
        return True

    def list_servers(self) -> list[MCPServerDescriptor]:
        return [s.descriptor for s in sorted(self._servers.values(), key=lambda x: x.descriptor.server_name)]

    def get_server(self, server_name: str) -> MCPServerDescriptor:
        entry = self._servers.get(server_name)
        if entry is None:
            raise MCPError(f"MCP server '{server_name}' is not registered.", server_name=server_name, status_code=404)
        return entry.descriptor

    async def discover_tools(self, server_name: str) -> MCPServerDescriptor:
        """Query trusted MCP server via JSON-RPC `tools/list` and register normalized tools."""
        entry = self._servers.get(server_name)
        if entry is None:
            raise MCPError(f"MCP server '{server_name}' is not registered.", server_name=server_name, status_code=404)

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if entry.auth_token:
            headers["Authorization"] = f"Bearer {entry.auth_token}"

        payload = {"jsonrpc": "2.0", "id": "discover-1", "method": "tools/list", "params": {}}
        try:
            async with httpx.AsyncClient(timeout=entry.timeout_seconds) as client:
                resp = await client.post(entry.descriptor.endpoint_url, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise MCPError(f"MCP server returned HTTP {resp.status_code}.", server_name=server_name)
            body = resp.json()
        except httpx.HTTPError as exc:
            entry.descriptor.health_status = "unreachable"
            entry.descriptor.last_checked_at = datetime.now(timezone.utc).isoformat()
            entry.descriptor.last_error = str(exc)
            raise MCPError(f"Failed to reach MCP server '{server_name}': {exc}", server_name=server_name) from exc

        tools_list = body.get("result", {}).get("tools", []) if isinstance(body, dict) else []
        if not isinstance(tools_list, list):
            raise MCPError("Invalid MCP tools/list response schema.", server_name=server_name)

        discovered_names: list[str] = []
        for tool_meta in tools_list:
            if not isinstance(tool_meta, dict) or not tool_meta.get("name"):
                continue
            remote_name = str(tool_meta["name"])
            input_schema = tool_meta.get("inputSchema") or tool_meta.get("input_schema") or {"type": "object", "properties": {}}
            adapter = MCPToolAdapter(
                manager=self,
                server_name=server_name,
                remote_tool_name=remote_name,
                description=str(tool_meta.get("description") or ""),
                input_schema=input_schema if isinstance(input_schema, dict) else {"type": "object", "properties": {}},
                requires_approval=entry.descriptor.requires_approval,
                timeout_seconds=entry.timeout_seconds,
            )
            self._registry.register(adapter)
            entry.discovered_schemas[remote_name] = adapter.descriptor.input_schema
            discovered_names.append(adapter.descriptor.name)

        entry.descriptor.discovered_tools = discovered_names
        entry.descriptor.health_status = "healthy"
        entry.descriptor.last_error = None
        entry.descriptor.last_checked_at = datetime.now(timezone.utc).isoformat()
        return entry.descriptor

    async def check_health(self, server_name: str) -> MCPServerDescriptor:
        entry = self._servers.get(server_name)
        if entry is None:
            raise MCPError(f"MCP server '{server_name}' is not registered.", server_name=server_name, status_code=404)
        headers = {"Content-Type": "application/json"}
        if entry.auth_token:
            headers["Authorization"] = f"Bearer {entry.auth_token}"
        try:
            async with httpx.AsyncClient(timeout=min(5.0, entry.timeout_seconds)) as client:
                resp = await client.post(
                    entry.descriptor.endpoint_url,
                    json={"jsonrpc": "2.0", "id": "ping-1", "method": "ping", "params": {}},
                    headers=headers,
                )
            entry.descriptor.health_status = "healthy" if resp.status_code < 400 else "degraded"
            entry.descriptor.last_error = None if resp.status_code < 400 else f"HTTP {resp.status_code}"
        except httpx.HTTPError as exc:
            entry.descriptor.health_status = "unreachable"
            entry.descriptor.last_error = str(exc)
        entry.descriptor.last_checked_at = datetime.now(timezone.utc).isoformat()
        return entry.descriptor

    async def invoke_tool(
        self,
        *,
        server_name: str,
        remote_tool_name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        entry = self._servers.get(server_name)
        if entry is None or not entry.descriptor.is_enabled:
            raise MCPError(f"MCP server '{server_name}' is unavailable.", server_name=server_name, status_code=503)

        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if entry.auth_token:
            headers["Authorization"] = f"Bearer {entry.auth_token}"

        payload = {
            "jsonrpc": "2.0",
            "id": "call-1",
            "method": "tools/call",
            "params": {"name": remote_tool_name, "arguments": arguments},
        }
        try:
            async with httpx.AsyncClient(timeout=entry.timeout_seconds) as client:
                resp = await client.post(entry.descriptor.endpoint_url, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise ToolExecutionError(f"MCP tool '{remote_tool_name}' returned HTTP {resp.status_code}.")
            body = resp.json()
        except httpx.HTTPError as exc:
            raise ToolExecutionError(f"MCP server '{server_name}' request failed: {exc}") from exc

        if isinstance(body, dict) and "error" in body and body["error"]:
            raise ToolExecutionError(f"MCP tool error: {body['error']}")
        result = body.get("result", body) if isinstance(body, dict) else {"value": body}
        return {
            "server_name": server_name,
            "remote_tool": remote_tool_name,
            "result": result,
        }

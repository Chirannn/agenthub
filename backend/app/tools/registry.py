"""Centralized ToolRegistryService supporting discovery, capability search, and toggles."""

import re
from typing import Any

from app.tools.base import BaseTool
from app.tools.exceptions import ToolNotFoundError
from app.tools.schemas import ToolDescriptor


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


class ToolRegistryService:
    """In-process registry for validated AgentHub and MCP tools."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.descriptor.name] = tool

    def unregister(self, tool_name: str) -> bool:
        return self._tools.pop(tool_name, None) is not None

    def get(self, tool_name: str) -> BaseTool | None:
        return self._tools.get(tool_name)

    def require(self, tool_name: str) -> BaseTool:
        tool = self._tools.get(tool_name)
        if tool is None:
            raise ToolNotFoundError(tool_name)
        return tool

    def set_enabled(self, tool_name: str, is_enabled: bool) -> ToolDescriptor:
        tool = self.require(tool_name)
        tool.descriptor.is_enabled = is_enabled
        return tool.descriptor

    def list_tools(
        self,
        *,
        category: str | None = None,
        include_disabled: bool = True,
    ) -> list[ToolDescriptor]:
        items = [t.descriptor for t in self._tools.values()]
        if category:
            items = [d for d in items if d.category == category]
        if not include_disabled:
            items = [d for d in items if d.is_enabled]
        return sorted(items, key=lambda d: (d.category, d.name))

    def categories_summary(self) -> list[dict[str, Any]]:
        counts: dict[str, dict[str, int]] = {}
        for tool in self._tools.values():
            cat = tool.descriptor.category
            bucket = counts.setdefault(cat, {"total": 0, "enabled": 0, "approval_required": 0})
            bucket["total"] += 1
            if tool.descriptor.is_enabled:
                bucket["enabled"] += 1
            if tool.descriptor.requires_approval:
                bucket["approval_required"] += 1
        return [
            {"category": cat, **stats}
            for cat, stats in sorted(counts.items(), key=lambda kv: kv[0])
        ]

    def search_by_capability(
        self,
        query: str,
        *,
        category: str | None = None,
        limit: int = 5,
    ) -> list[tuple[BaseTool, float]]:
        """Score tools deterministically against query tokens, capabilities, and descriptions."""
        q_tokens = _tokenize(query)
        scored: list[tuple[BaseTool, float]] = []
        for tool in self._tools.values():
            desc = tool.descriptor
            if not desc.is_enabled:
                continue
            if category and desc.category != category:
                continue
            name_tokens = _tokenize(desc.name.replace("_", " "))
            cap_tokens = _tokenize(" ".join(desc.capabilities))
            desc_tokens = _tokenize(desc.description)
            cat_tokens = _tokenize(desc.category)

            score = 0.0
            if q_tokens:
                score += 3.0 * len(q_tokens & name_tokens)
                score += 2.2 * len(q_tokens & cap_tokens)
                score += 1.5 * len(q_tokens & cat_tokens)
                score += 0.8 * len(q_tokens & desc_tokens)
                # Boost exact substring match on tool name
                if desc.name.lower() in query.lower():
                    score += 5.0
            else:
                score = 1.0

            if score > 0:
                scored.append((tool, round(score, 2)))

        scored.sort(key=lambda pair: (-pair[1], pair[0].descriptor.name))
        return scored[:limit]

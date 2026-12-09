"""Web Search integration supporting DuckDuckGo and optional Brave/Serper APIs."""

from typing import Any
from urllib.parse import urlparse

import httpx

from app.agents.base.agent_context import AgentExecutionContext
from app.core.config import get_settings
from app.tools.base import BaseTool
from app.tools.exceptions import ToolExecutionError, ToolValidationError
from app.tools.integrations.connections import IntegrationConnectionManager
from app.tools.schemas import ToolDescriptor


class WebSearchTool(BaseTool):
    """Query public web search APIs with normalized source links and rate limiting."""

    def __init__(self, connections: IntegrationConnectionManager) -> None:
        self._connections = connections
        self.descriptor = ToolDescriptor(
            name="web_search",
            category="web_search",
            description="Search public web sources for documentation, facts, and reference URLs.",
            capabilities=["web_search", "research", "citations", "url_discovery", "current_events"],
            input_schema={
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 400},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 10},
                },
            },
            output_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "provider": {"type": "string"},
                    "result_count": {"type": "integer"},
                    "results": {"type": "array"},
                },
            },
            required_permissions=["allow_web_search"],
            requires_approval=True,
            is_external=True,
            is_idempotent=True,
            integration_name="web_search",
            timeout_seconds=12.0,
            rate_limit_per_minute=20,
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        query = str(arguments["query"]).strip()
        if not query:
            raise ToolValidationError("Search query cannot be empty.", tool_name=self.descriptor.name)
        max_results = min(max(int(arguments.get("max_results", 5)), 1), 10)

        settings = get_settings()
        user_api_key = self._connections.get_token("web_search", user_id=context.user_id)
        brave_key = user_api_key or settings.BRAVE_SEARCH_API_KEY
        serper_key = settings.SERPER_API_KEY

        if brave_key:
            return await self._search_brave(query, max_results, brave_key)
        if serper_key:
            return await self._search_serper(query, max_results, serper_key)
        return await self._search_duckduckgo(query, max_results)

    async def _search_brave(self, query: str, max_results: int, api_key: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": max_results},
                headers={"Accept": "application/json", "X-Subscription-Token": api_key},
            )
            if resp.status_code >= 400:
                raise ToolExecutionError(f"Brave Search returned HTTP {resp.status_code}.", tool_name="web_search")
            data = resp.json()
        raw_items = data.get("web", {}).get("results", [])
        results = [
            {
                "title": str(item.get("title") or "")[:160],
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("description") or "")[:400],
            }
            for item in raw_items[:max_results]
            if urlparse(str(item.get("url") or "")).scheme in ("http", "https")
        ]
        return {"query": query, "provider": "brave", "result_count": len(results), "results": results}

    async def _search_serper(self, query: str, max_results: int, api_key: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://google.serper.dev/search",
                json={"q": query, "num": max_results},
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            )
            if resp.status_code >= 400:
                raise ToolExecutionError(f"Serper returned HTTP {resp.status_code}.", tool_name="web_search")
            data = resp.json()
        raw_items = data.get("organic", [])
        results = [
            {
                "title": str(item.get("title") or "")[:160],
                "url": str(item.get("link") or ""),
                "snippet": str(item.get("snippet") or "")[:400],
            }
            for item in raw_items[:max_results]
            if urlparse(str(item.get("link") or "")).scheme in ("http", "https")
        ]
        return {"query": query, "provider": "serper", "result_count": len(results), "results": results}

    async def _search_duckduckgo(self, query: str, max_results: int) -> dict[str, Any]:
        results: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
            )
            if resp.status_code == 200:
                data = resp.json()
                abstract_url = str(data.get("AbstractURL") or "").strip()
                abstract_text = str(data.get("AbstractText") or "").strip()
                if abstract_url and abstract_text and urlparse(abstract_url).scheme in ("http", "https"):
                    seen_urls.add(abstract_url)
                    results.append(
                        {
                            "title": str(data.get("Heading") or query),
                            "url": abstract_url,
                            "snippet": abstract_text,
                        }
                    )
                for topic in data.get("RelatedTopics", []):
                    if len(results) >= max_results:
                        break
                    if isinstance(topic, dict) and topic.get("FirstURL") and topic.get("Text"):
                        u = str(topic["FirstURL"]).strip()
                        if u not in seen_urls and urlparse(u).scheme in ("http", "https"):
                            seen_urls.add(u)
                            results.append(
                                {
                                    "title": str(topic["Text"]).split(" - ")[0][:120],
                                    "url": u,
                                    "snippet": str(topic["Text"]),
                                }
                            )
        return {"query": query, "provider": "duckduckgo", "result_count": len(results), "results": results}

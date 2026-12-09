"""Safe, domain-allowlisted browser automation tool (isolated HTTP/HTML extractor)."""

from html.parser import HTMLParser
import re
from typing import Any
from urllib.parse import urljoin

import httpx

from app.agents.base.agent_context import AgentExecutionContext
from app.core.config import get_settings
from app.tools.base import BaseTool
from app.tools.exceptions import ToolExecutionError, ToolValidationError
from app.tools.schemas import ToolDescriptor
from app.tools.validation import validate_safe_external_url


class _SafeHTMLTextParser(HTMLParser):
    """Extract page title, visible text, and anchor links while dropping script/style blocks."""

    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.links: list[dict[str, str]] = []
        self._current_href: str | None = None
        self._current_link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif tag_l == "title":
            self._in_title = True
        elif tag_l == "a":
            attr_map = dict(attrs)
            href = attr_map.get("href")
            if href and len(self.links) < 40:
                self._current_href = urljoin(self.base_url, href)
                self._current_link_text = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag_l == "title":
            self._in_title = False
        elif tag_l == "a" and self._current_href:
            label = " ".join(self._current_link_text).strip()[:120]
            self.links.append({"label": label or self._current_href, "url": self._current_href})
            self._current_href = None
            self._current_link_text = []

    def handle_data(self, data: str) -> None:
        cleaned = re.sub(r"\s+", " ", data).strip()
        if not cleaned or self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(cleaned)
        else:
            self.text_parts.append(cleaned)
            if self._current_href:
                self._current_link_text.append(cleaned)


class BrowserAutomationTool(BaseTool):
    """Domain-allowlisted web page reader and structured extractor with approval on form actions."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="browser_navigate",
            category="browser",
            description=(
                "Safely navigate allowlisted public web pages, extract readable text/links, "
                "and inspect page metadata without bypassing logins or CAPTCHAs."
            ),
            capabilities=["browse_url", "extract_webpage", "extract_links", "screenshot_stub", "form_preview"],
            input_schema={
                "type": "object",
                "required": ["url"],
                "properties": {
                    "url": {"type": "string", "minLength": 8, "maxLength": 1000},
                    "action": {
                        "type": "string",
                        "enum": ["navigate", "extract_text", "extract_links", "submit_form"],
                    },
                    "form_data": {"type": "object"},
                    "max_chars": {"type": "integer", "minimum": 200, "maximum": 12000},
                },
            },
            output_schema={
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "status_code": {"type": "integer"},
                    "title": {"type": "string"},
                    "text_excerpt": {"type": "string"},
                    "links": {"type": "array"},
                },
            },
            required_permissions=["allow_external_tools"],
            requires_approval=True,
            is_external=True,
            is_idempotent=True,
            integration_name="browser",
            timeout_seconds=15.0,
            rate_limit_per_minute=15,
            consequential_actions=["submit_form"],
        )

    def validate_input(self, arguments: dict[str, Any]) -> None:
        super().validate_input(arguments)
        validate_safe_external_url(
            str(arguments["url"]),
            allowed_domains=self._allowed_domains(),
        )

    def requires_runtime_approval(self, arguments: dict[str, Any]) -> tuple[bool, str | None]:
        action = str(arguments.get("action", "navigate"))
        if action == "submit_form":
            return True, "Submitting a web form is a consequential browser action and requires explicit approval."
        return True, f"External browser fetch for '{arguments.get('url', '')}' requires authorization."

    @staticmethod
    def _allowed_domains() -> list[str]:
        raw = get_settings().TOOL_BROWSER_ALLOWED_DOMAINS
        return [d.strip().lower() for d in raw.split(",") if d.strip()]

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        action = str(arguments.get("action", "navigate"))
        url = validate_safe_external_url(
            str(arguments["url"]),
            allowed_domains=self._allowed_domains(),
        )
        max_chars = min(max(int(arguments.get("max_chars", 4000)), 200), 12000)

        if action == "submit_form":
            form_data = arguments.get("form_data")
            if not isinstance(form_data, dict):
                raise ToolValidationError("'form_data' object is required for submit_form.", tool_name="browser_navigate")
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
                resp = await client.post(url, data=form_data)
            return {
                "url": str(resp.url),
                "action": "submit_form",
                "status_code": resp.status_code,
                "title": "Form Submission Response",
                "text_excerpt": resp.text[:max_chars],
                "links": [],
            }

        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "AgentHub-SafeBrowser/1.0"})
        if resp.status_code in (401, 403):
            raise ToolExecutionError(
                f"Target page returned HTTP {resp.status_code} (authentication or anti-bot block is never bypassed).",
                tool_name="browser_navigate",
            )

        validate_safe_external_url(str(resp.url), allowed_domains=self._allowed_domains())

        content_type = resp.headers.get("content-type", "")
        if "html" in content_type.lower() or "<html" in resp.text[:500].lower():
            parser = _SafeHTMLTextParser(str(resp.url))
            parser.feed(resp.text[:250_000])
            title = " ".join(parser.title_parts).strip()[:200]
            body = " ".join(parser.text_parts).strip()[:max_chars]
            links = parser.links
        else:
            title = str(resp.url)
            body = resp.text[:max_chars]
            links = []

        if action == "extract_links":
            return {
                "url": str(resp.url),
                "action": action,
                "status_code": resp.status_code,
                "title": title,
                "links": links,
                "link_count": len(links),
            }
        return {
            "url": str(resp.url),
            "action": action,
            "status_code": resp.status_code,
            "title": title,
            "text_excerpt": body,
            "links": links[:15],
        }

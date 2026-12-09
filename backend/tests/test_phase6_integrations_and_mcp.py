"""Tests for Phase 6 integrations: workspace FS, documents, browser, web search, GitHub, productivity, MCP."""

import base64
import io
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import zipfile

import pytest

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.tools.exceptions import (
    IntegrationConnectionError,
    MCPError,
    ToolApprovalRequiredError,
    ToolValidationError,
)
from app.tools.integrations.filesystem import FileSystemTool
from app.tools.manager import ToolManager
from app.tools.schemas import ConnectIntegrationRequest, MCPServerRegistrationRequest


def _make_minimal_xlsx_bytes() -> bytes:
    shared_strings = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>Metric</t></si><si><t>Score</t></si><si><t>Latency</t></si>"
        "</sst>"
    )
    sheet1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>42</v></c></row>'
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", shared_strings)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_sandboxed_filesystem_traversal_and_crud(tmp_path: Path) -> None:
    mgr = ToolManager()
    mgr.register_tool(FileSystemTool(workspace_root=tmp_path))
    ctx = AgentExecutionContext(user_id="fs-user", permissions=AgentPermissions())

    # Write + read + list inside sandbox
    wr = await mgr.execute_tool(
        "workspace_files",
        {"action": "write", "path": "notes/summary.md", "content": "# Hello Sandbox"},
        context=ctx,
    )
    assert wr.output["written"] is True

    rd = await mgr.execute_tool(
        "workspace_files",
        {"action": "read", "path": "notes/summary.md"},
        context=ctx,
    )
    assert rd.output["content"] == "# Hello Sandbox"

    ls = await mgr.execute_tool("workspace_files", {"action": "list", "path": "notes"}, context=ctx)
    assert len(ls.output["entries"]) == 1

    # Traversal and dangerous extensions blocked
    for bad_path in ("../escape.txt", "/etc/passwd", r"C:\Windows\win.ini", "script.ps1"):
        with pytest.raises(ToolValidationError):
            await mgr.execute_tool(
                "workspace_files",
                {"action": "write", "path": bad_path, "content": "bad"},
                context=ctx,
            )

    # Overwrite & delete require explicit approval
    with pytest.raises(ToolApprovalRequiredError):
        await mgr.execute_tool(
            "workspace_files",
            {"action": "write", "path": "notes/summary.md", "content": "overwrite"},
            context=ctx,
        )
    with pytest.raises(ToolApprovalRequiredError):
        await mgr.execute_tool("workspace_files", {"action": "delete", "path": "notes/summary.md"}, context=ctx)

    deleted = await mgr.execute_tool(
        "workspace_files",
        {"action": "delete", "path": "notes/summary.md"},
        context=ctx,
        explicitly_approved=True,
    )
    assert deleted.output["deleted"] is True


@pytest.mark.asyncio
async def test_document_processing_docx_xlsx_and_code_analysis() -> None:
    mgr = ToolManager()
    ctx = AgentExecutionContext(user_id="doc-user", permissions=AgentPermissions())

    # Create & parse DOCX
    doc_out = await mgr.execute_tool(
        "document_generation",
        {"title": "Quarterly Report", "content": "Revenue grew 18 percent.", "format": "docx"},
        context=ctx,
    )
    parsed_docx = await mgr.execute_tool(
        "document_processing",
        {"format": "docx", "content_base64": doc_out.output["content_base64"]},
        context=ctx,
    )
    assert "Revenue grew 18 percent." in parsed_docx.output["text"]

    # Parse XLSX
    xlsx_b64 = base64.b64encode(_make_minimal_xlsx_bytes()).decode("ascii")
    parsed_xlsx = await mgr.execute_tool(
        "document_processing",
        {"format": "xlsx", "content_base64": xlsx_b64},
        context=ctx,
    )
    assert parsed_xlsx.output["rows"][0] == ["Metric", "Score"]
    assert parsed_xlsx.output["rows"][1] == ["Latency", "42"]

    # Static AST code analysis
    analyzed = await mgr.execute_tool(
        "code_analyze",
        {"code": "import math\ndef area(r):\n    return math.pi * r * r\n"},
        context=ctx,
    )
    assert analyzed.output["functions"] == ["area"]
    assert "math" in analyzed.output["imports"]


@pytest.mark.asyncio
async def test_browser_web_search_github_productivity_and_mcp_mocked() -> None:
    mgr = ToolManager()
    ctx = AgentExecutionContext(
        user_id="ext-user",
        permissions=AgentPermissions(allow_web_search=True, allow_external_tools=True),
    )

    # Browser SSRF protection & domain allowlist
    with pytest.raises(ToolValidationError):
        await mgr.execute_tool("browser_navigate", {"url": "http://127.0.0.1:8000/admin"}, context=ctx)
    with pytest.raises(ToolValidationError):
        await mgr.execute_tool("browser_navigate", {"url": "https://unapproved-domain.invalid/test"}, context=ctx)
    with pytest.raises(ToolApprovalRequiredError):
        await mgr.execute_tool(
            "browser_navigate",
            {"url": "https://example.com", "action": "submit_form", "form_data": {"q": "x"}},
            context=ctx,
        )

    mock_html_resp = MagicMock(
        status_code=200,
        url="https://example.com/guide",
        headers={"content-type": "text/html"},
        text="<html><head><title>Example Guide</title><script>alert(1)</script></head>"
        "<body><h1>Docs</h1><p>Trusted guide paragraph.</p><a href='/ref'>Reference</a></body></html>",
    )
    mock_ddg_resp = MagicMock(status_code=200)
    mock_ddg_resp.json.return_value = {
        "Heading": "FastAPI",
        "AbstractURL": "https://fastapi.tiangolo.com",
        "AbstractText": "FastAPI framework",
        "RelatedTopics": [],
    }
    mock_github_resp = MagicMock(status_code=200)
    mock_github_resp.json.return_value = {
        "full_name": "tiangolo/fastapi",
        "description": "FastAPI",
        "default_branch": "master",
        "stargazers_count": 75000,
        "open_issues_count": 120,
        "html_url": "https://github.com/tiangolo/fastapi",
    }

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.return_value = mock_html_resp
        b_res = await mgr.execute_tool(
            "browser_navigate",
            {"url": "https://example.com/guide"},
            context=ctx,
            explicitly_approved=True,
        )
        assert b_res.untrusted_external_data is True
        assert b_res.output["title"] == "Example Guide"
        assert "alert(1)" not in b_res.output["text_excerpt"]

        mock_get.return_value = mock_ddg_resp
        w_res = await mgr.execute_tool("web_search", {"query": "FastAPI"}, context=ctx)
        assert w_res.output["result_count"] == 1
        assert w_res.output["provider"] == "duckduckgo"

        # GitHub fails cleanly without connection, succeeds after connect
        with pytest.raises(IntegrationConnectionError):
            await mgr.execute_tool(
                "github_action",
                {"action": "repo_info", "owner": "tiangolo", "repo": "fastapi"},
                context=ctx,
                explicitly_approved=True,
            )

        mgr.connections.connect(
            "github",
            user_id="ext-user",
            request=ConnectIntegrationRequest(auth_type="oauth2", token="ghp_test_secret_token_987654"),
        )
        mock_get.return_value = mock_github_resp
        gh_res = await mgr.execute_tool(
            "github_action",
            {"action": "repo_info", "owner": "tiangolo", "repo": "fastapi"},
            context=ctx,
            explicitly_approved=True,
        )
        assert gh_res.output["full_name"] == "tiangolo/fastapi"
        # Ensure raw token is never exposed in audit history
        assert "ghp_test_secret_token_987654" not in str(mgr.audit.get_history(limit=10))

    # Productivity local note works; draft_email requires approval
    note = await mgr.execute_tool(
        "productivity_action",
        {"action": "create_note", "title": "Standup", "content": "Review Phase 6 PR"},
        context=ctx,
    )
    assert note.output["created"] is True
    with pytest.raises(ToolApprovalRequiredError):
        await mgr.execute_tool(
            "productivity_action",
            {"action": "draft_email", "title": "Hi", "content": "Update", "recipient": "dev@example.com"},
            context=ctx,
        )

    # MCP server registration, discovery, execution, and cleanup
    with pytest.raises(MCPError):
        mgr.mcp.register_server(
            MCPServerRegistrationRequest(
                server_name="bad",
                endpoint_url="https://example.com/mcp",
                trusted=False,
            )
        )

    mgr.mcp.register_server(
        MCPServerRegistrationRequest(
            server_name="docs",
            endpoint_url="https://mcp.example.com/rpc",
            requires_approval=True,
        )
    )
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        disc_resp = MagicMock(status_code=200)
        disc_resp.json.return_value = {
            "jsonrpc": "2.0",
            "id": "discover-1",
            "result": {
                "tools": [
                    {
                        "name": "lookup",
                        "description": "Lookup external documentation",
                        "inputSchema": {"type": "object", "required": ["topic"], "properties": {"topic": {"type": "string"}}},
                    }
                ]
            },
        }
        call_resp = MagicMock(status_code=200)
        call_resp.json.return_value = {"jsonrpc": "2.0", "id": "call-1", "result": {"doc": "MCP verified"}}
        mock_post.side_effect = [disc_resp, call_resp]

        srv = await mgr.mcp.discover_tools("docs")
        assert "mcp.docs.lookup" in srv.discovered_tools

        mcp_res = await mgr.execute_tool(
            "mcp.docs.lookup",
            {"topic": "oauth"},
            context=ctx,
            explicitly_approved=True,
        )
        assert mcp_res.output["result"]["doc"] == "MCP verified"
        assert mcp_res.untrusted_external_data is True

    assert mgr.mcp.remove_server("docs") is True
    assert mgr.registry.get("mcp.docs.lookup") is None

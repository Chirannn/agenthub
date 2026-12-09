"""GitHub developer integration tool with least-privilege checks and approval on mutations."""

from typing import Any

import httpx

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.base import BaseTool
from app.tools.exceptions import IntegrationConnectionError, ToolExecutionError, ToolValidationError
from app.tools.integrations.connections import IntegrationConnectionManager
from app.tools.schemas import ToolDescriptor


class GitHubDeveloperTool(BaseTool):
    """Interact with GitHub REST API v3 repositories, issues, PRs, and approved comments."""

    def __init__(self, connections: IntegrationConnectionManager) -> None:
        self._connections = connections
        self.descriptor = ToolDescriptor(
            name="github_action",
            category="developer",
            description="Inspect GitHub repositories, issues, and pull requests, or post approved issue comments.",
            capabilities=["github_repo", "list_issues", "list_pull_requests", "github_file", "create_issue_comment"],
            input_schema={
                "type": "object",
                "required": ["action", "owner", "repo"],
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["repo_info", "list_issues", "list_prs", "create_issue_comment"],
                    },
                    "owner": {"type": "string", "minLength": 1, "maxLength": 100},
                    "repo": {"type": "string", "minLength": 1, "maxLength": 100},
                    "issue_number": {"type": "integer", "minimum": 1},
                    "body": {"type": "string", "maxLength": 4000},
                },
            },
            output_schema={"type": "object"},
            required_permissions=["allow_external_tools"],
            requires_approval=True,
            is_external=True,
            is_idempotent=False,
            integration_name="github",
            timeout_seconds=12.0,
            rate_limit_per_minute=20,
            consequential_actions=["create_issue_comment"],
        )

    def requires_runtime_approval(self, arguments: dict[str, Any]) -> tuple[bool, str | None]:
        action = str(arguments.get("action", "repo_info"))
        if action == "create_issue_comment":
            return True, "Posting a GitHub issue comment mutates an external repository and requires approval."
        return True, f"External GitHub API action '{action}' requires authorization."

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        token = self._connections.get_token("github", user_id=context.user_id)
        if not token:
            raise IntegrationConnectionError("github")

        action = str(arguments["action"])
        owner = str(arguments["owner"]).strip()
        repo = str(arguments["repo"]).strip()
        if "/" in owner or "/" in repo:
            raise ToolValidationError("Invalid repository owner or name.", tool_name="github_action")

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "AgentHub-GitHubTool/1.0",
        }
        base_url = f"https://api.github.com/repos/{owner}/{repo}"

        async with httpx.AsyncClient(timeout=10.0) as client:
            if action == "repo_info":
                resp = await client.get(base_url, headers=headers)
            elif action == "list_issues":
                resp = await client.get(f"{base_url}/issues", params={"per_page": 10}, headers=headers)
            elif action == "list_prs":
                resp = await client.get(f"{base_url}/pulls", params={"per_page": 10}, headers=headers)
            elif action == "create_issue_comment":
                issue_number = arguments.get("issue_number")
                body = str(arguments.get("body") or "").strip()
                if not isinstance(issue_number, int) or not body:
                    raise ToolValidationError(
                        "'issue_number' (int) and non-empty 'body' are required for create_issue_comment.",
                        tool_name="github_action",
                    )
                resp = await client.post(
                    f"{base_url}/issues/{issue_number}/comments",
                    json={"body": body},
                    headers=headers,
                )
            else:
                raise ToolValidationError(f"Unsupported github action '{action}'.", tool_name="github_action")

        if resp.status_code >= 400:
            raise ToolExecutionError(f"GitHub API returned HTTP {resp.status_code}.", tool_name="github_action")
        data = resp.json()

        if action == "repo_info":
            return {
                "action": action,
                "full_name": data.get("full_name"),
                "description": data.get("description"),
                "default_branch": data.get("default_branch"),
                "stars": data.get("stargazers_count"),
                "open_issues": data.get("open_issues_count"),
                "html_url": data.get("html_url"),
            }
        if action in ("list_issues", "list_prs"):
            items = [
                {
                    "number": item.get("number"),
                    "title": item.get("title"),
                    "state": item.get("state"),
                    "html_url": item.get("html_url"),
                }
                for item in (data if isinstance(data, list) else [])[:10]
            ]
            return {"action": action, "count": len(items), "items": items}
        return {
            "action": action,
            "comment_id": data.get("id"),
            "html_url": data.get("html_url"),
        }

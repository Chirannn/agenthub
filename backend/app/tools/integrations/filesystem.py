"""Restricted sandboxed workspace file management tool."""

from pathlib import Path
from typing import Any

from app.agents.base.agent_context import AgentExecutionContext
from app.core.config import ROOT_DIR, get_settings
from app.tools.base import BaseTool
from app.tools.exceptions import ToolNotFoundError, ToolValidationError
from app.tools.schemas import ToolDescriptor

_BLOCKED_EXTENSIONS = {".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".msi", ".vbs"}
_ALLOWED_TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".html",
    ".css",
    ".log",
    ".xml",
}


class FileSystemTool(BaseTool):
    """Sandboxed file read/write/list/delete scoped strictly inside the configured workspace root."""

    def __init__(self, workspace_root: Path | None = None) -> None:
        self._explicit_root = workspace_root
        self.descriptor = ToolDescriptor(
            name="workspace_files",
            category="filesystem",
            description="Safely list, read, write, or delete files inside the isolated AgentHub workspace.",
            capabilities=["list_files", "read_file", "write_file", "delete_file", "workspace_storage"],
            input_schema={
                "type": "object",
                "required": ["action"],
                "properties": {
                    "action": {"type": "string", "enum": ["list", "read", "write", "delete"]},
                    "path": {"type": "string", "maxLength": 300},
                    "content": {"type": "string"},
                    "overwrite": {"type": "boolean"},
                },
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=False,
            integration_name="filesystem",
            timeout_seconds=10.0,
            rate_limit_per_minute=40,
            consequential_actions=["delete", "overwrite"],
        )

    def _workspace_root(self) -> Path:
        if self._explicit_root is not None:
            root = self._explicit_root
        else:
            configured = get_settings().TOOL_WORKSPACE_DIR.strip()
            root = Path(configured) if configured else (ROOT_DIR / "workspace_sandbox")
        root.mkdir(parents=True, exist_ok=True)
        return root.resolve()

    def _resolve_safe_path(self, rel_path: str, *, allow_root: bool = False) -> Path:
        root = self._workspace_root()
        cleaned = (rel_path or "").strip().replace("\\", "/")
        if not cleaned or cleaned == ".":
            if allow_root:
                return root
            raise ToolValidationError("A relative file path is required.", tool_name="workspace_files")
        if cleaned.startswith("/") or ":" in cleaned or ".." in Path(cleaned).parts:
            raise ToolValidationError(
                "Path traversal or absolute host paths are forbidden outside the sandbox workspace.",
                tool_name="workspace_files",
            )
        target = (root / cleaned).resolve()
        if target != root and root not in target.parents:
            raise ToolValidationError(
                "Resolved path escapes the sandboxed workspace root.",
                tool_name="workspace_files",
            )
        if target.is_symlink():
            raise ToolValidationError("Symlinks are forbidden inside the sandbox workspace.", tool_name="workspace_files")
        return target

    def validate_input(self, arguments: dict[str, Any]) -> None:
        super().validate_input(arguments)
        action = str(arguments.get("action", "list"))
        if action in ("read", "write", "delete"):
            target = self._resolve_safe_path(str(arguments.get("path") or ""))
            ext = target.suffix.lower()
            if ext in _BLOCKED_EXTENSIONS:
                raise ToolValidationError(f"Executable or unsafe file type '{ext}' is blocked.", tool_name="workspace_files")

    def requires_runtime_approval(self, arguments: dict[str, Any]) -> tuple[bool, str | None]:
        action = str(arguments.get("action", "list"))
        if action == "delete":
            return True, f"Deleting workspace file '{arguments.get('path', '')}' requires explicit user approval."
        if action == "write":
            raw_path = str(arguments.get("path", ""))
            try:
                target = self._resolve_safe_path(raw_path)
                if target.exists():
                    return True, f"Overwriting existing file '{raw_path}' requires explicit user approval."
            except ToolValidationError:
                pass
        return False, None

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        action = str(arguments["action"])
        root = self._workspace_root()
        max_bytes = get_settings().TOOL_MAX_FILE_SIZE_BYTES

        if action == "list":
            rel = str(arguments.get("path") or ".")
            target = self._resolve_safe_path(rel, allow_root=True)
            if not target.exists():
                raise ToolNotFoundError("workspace_files", f"Directory '{rel}' does not exist in workspace.")
            entries = []
            for child in sorted(target.iterdir()):
                rel_child = child.relative_to(root).as_posix()
                entries.append(
                    {
                        "path": rel_child,
                        "is_dir": child.is_dir(),
                        "size_bytes": child.stat().st_size if child.is_file() else 0,
                    }
                )
            return {"action": "list", "directory": target.relative_to(root).as_posix() if target != root else ".", "entries": entries[:200]}

        rel_path = str(arguments.get("path") or "")
        target = self._resolve_safe_path(rel_path)
        ext = target.suffix.lower()
        if ext in _BLOCKED_EXTENSIONS:
            raise ToolValidationError(f"Executable or unsafe file type '{ext}' is blocked.", tool_name="workspace_files")

        if action == "read":
            if not target.exists() or not target.is_file():
                raise ToolNotFoundError("workspace_files", f"File '{rel_path}' was not found in workspace.")
            size = target.stat().st_size
            if size > max_bytes:
                raise ToolValidationError(
                    f"File size ({size} bytes) exceeds limit ({max_bytes} bytes).",
                    tool_name="workspace_files",
                )
            content = target.read_text(encoding="utf-8", errors="replace")
            return {
                "action": "read",
                "path": target.relative_to(root).as_posix(),
                "size_bytes": size,
                "content": content,
            }

        if action == "write":
            if ext and ext not in _ALLOWED_TEXT_EXTENSIONS:
                raise ToolValidationError(f"Extension '{ext}' is not in the allowed workspace write list.", tool_name="workspace_files")
            content = arguments.get("content")
            if not isinstance(content, str):
                raise ToolValidationError("'content' string is required for write action.", tool_name="workspace_files")
            raw_bytes = content.encode("utf-8")
            if len(raw_bytes) > max_bytes:
                raise ToolValidationError(
                    f"Write payload ({len(raw_bytes)} bytes) exceeds max limit ({max_bytes} bytes).",
                    tool_name="workspace_files",
                )
            if target.exists() and not arguments.get("overwrite", True):
                raise ToolValidationError(f"File '{rel_path}' already exists and overwrite=False.", tool_name="workspace_files")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return {
                "action": "write",
                "path": target.relative_to(root).as_posix(),
                "size_bytes": len(raw_bytes),
                "written": True,
            }

        if action == "delete":
            if not target.exists():
                raise ToolNotFoundError("workspace_files", f"File '{rel_path}' does not exist.")
            if target.is_dir():
                raise ToolValidationError("Directory deletion is disabled for safety; delete individual files.", tool_name="workspace_files")
            target.unlink()
            return {"action": "delete", "path": rel_path, "deleted": True}

        raise ToolValidationError(f"Unsupported workspace_files action '{action}'.", tool_name="workspace_files")

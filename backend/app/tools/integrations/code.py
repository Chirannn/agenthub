"""Sandboxed code execution and safe static code analysis tools."""

import ast
from typing import Any

from app.agents.base.agent_context import AgentExecutionContext
from app.services.sandbox_service import execute_python_sandbox
from app.tools.base import BaseTool
from app.tools.exceptions import ToolValidationError
from app.tools.schemas import ToolDescriptor


class SandboxCodeExecTool(BaseTool):
    """Execute Python snippets inside an isolated secret-free subprocess sandbox."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="sandbox_code_exec",
            category="code",
            description="Execute Python code inside an isolated, secret-free sandbox with timeout.",
            capabilities=["python_exec", "run_code", "test_snippet", "verify_script"],
            input_schema={
                "type": "object",
                "required": ["code"],
                "properties": {
                    "code": {"type": "string", "minLength": 1, "maxLength": 20000},
                    "timeout_seconds": {"type": "number", "minimum": 0.5, "maximum": 30.0},
                },
            },
            output_schema={"type": "object"},
            required_permissions=["allow_sandbox_exec"],
            requires_approval=True,
            is_external=False,
            is_idempotent=False,
            integration_name="code",
            timeout_seconds=25.0,
            rate_limit_per_minute=20,
            consequential_actions=["code_execution"],
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        code = str(arguments["code"])
        timeout = float(arguments.get("timeout_seconds", 5.0))
        res = await execute_python_sandbox(code, timeout_seconds=timeout)
        return {
            "executed": res.executed,
            "passed": res.passed,
            "exit_code": res.exit_code,
            "stdout": res.stdout,
            "stderr": res.stderr,
            "duration_ms": res.duration_ms,
            "timed_out": res.timed_out,
        }


class CodeAnalyzeTool(BaseTool):
    """Perform read-only AST inspection of Python code without executing it."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="code_analyze",
            category="code",
            description="Analyze Python source via AST to list functions, classes, imports, and potential hazards safely.",
            capabilities=["code_review", "ast_analysis", "lint_check", "syntax_check"],
            input_schema={
                "type": "object",
                "required": ["code"],
                "properties": {"code": {"type": "string", "minLength": 1, "maxLength": 40000}},
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=True,
            integration_name="code",
            timeout_seconds=5.0,
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        code = str(arguments["code"])
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            raise ToolValidationError(f"Syntax error at line {exc.lineno}: {exc.msg}", tool_name="code_analyze") from exc

        functions: list[str] = []
        classes: list[str] = []
        imports: list[str] = []
        warnings: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(node.name)
            elif isinstance(node, ast.ClassDef):
                classes.append(node.name)
            elif isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in ("eval", "exec", "__import__"):
                    warnings.append(f"Dynamic execution call '{node.func.id}' detected.")
        return {
            "valid_syntax": True,
            "line_count": len(code.splitlines()),
            "functions": functions[:50],
            "classes": classes[:50],
            "imports": sorted(set(imports))[:50],
            "warnings": warnings,
        }

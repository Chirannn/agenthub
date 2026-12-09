"""Built-in safe computation, data analysis, and extensible custom tool adapter."""

import ast
from collections.abc import Awaitable, Callable
import operator
from statistics import mean, median
from typing import Any

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.base import BaseTool
from app.tools.exceptions import ToolValidationError
from app.tools.schemas import ToolDescriptor

_ALLOWED_MATH_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_ALLOWED_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _safe_eval_math_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_MATH_OPS:
        left = _safe_eval_math_node(node.left)
        right = _safe_eval_math_node(node.right)
        return float(_ALLOWED_MATH_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY_OPS:
        return float(_ALLOWED_UNARY_OPS[type(node.op)](_safe_eval_math_node(node.operand)))
    raise ValueError("Unsupported expression syntax")


class CalculatorTool(BaseTool):
    """Evaluate bounded arithmetic expressions via AST without exec/eval."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="calculator",
            category="data",
            description="Safely evaluate arithmetic expressions (+, -, *, /, **, %) using AST parsing.",
            capabilities=["math", "arithmetic", "calculate", "expression"],
            input_schema={
                "type": "object",
                "required": ["expression"],
                "properties": {"expression": {"type": "string", "minLength": 1, "maxLength": 200}},
            },
            output_schema={"type": "object", "properties": {"expression": {"type": "string"}, "result": {"type": "number"}}},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=True,
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        expr = str(arguments["expression"]).strip()
        try:
            tree = ast.parse(expr, mode="eval")
            value = _safe_eval_math_node(tree)
        except Exception as exc:
            raise ToolValidationError(f"Invalid math expression: {exc}", tool_name="calculator") from exc
        return {"expression": expr, "result": value}


class DataAnalysisTool(BaseTool):
    """Compute descriptive statistics on numeric series."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="data_analysis",
            category="data",
            description="Compute descriptive statistics (count, min, max, sum, mean, median) for numeric datasets.",
            capabilities=["statistics", "mean", "median", "summarize_numbers", "analytics"],
            input_schema={
                "type": "object",
                "required": ["values"],
                "properties": {
                    "values": {"type": "array", "items": {"type": "number"}},
                },
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=True,
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        raw_vals = arguments["values"]
        if not isinstance(raw_vals, list) or not raw_vals:
            raise ToolValidationError("'values' must be a non-empty list of numbers.", tool_name="data_analysis")
        try:
            nums = [float(v) for v in raw_vals]
        except (TypeError, ValueError) as exc:
            raise ToolValidationError("'values' must contain numeric values only.", tool_name="data_analysis") from exc
        return {
            "count": len(nums),
            "min": min(nums),
            "max": max(nums),
            "sum": sum(nums),
            "mean": round(mean(nums), 6),
            "median": round(median(nums), 6),
        }


class CallableCustomTool(BaseTool):
    """Adapter allowing declarative custom tools to plug into ToolRegistryService."""

    def __init__(
        self,
        descriptor: ToolDescriptor,
        handler: Callable[[dict[str, Any], AgentExecutionContext], Awaitable[dict[str, Any]]],
    ) -> None:
        self.descriptor = descriptor
        self._handler = handler

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        return await self._handler(arguments, context)

"""Deterministic Mathematical & Computational Engine powered by SymPy, NumPy, and Sandboxed Python."""

from dataclasses import dataclass, field
import re
from typing import Any

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from app.services.sandbox_service import execute_python_sandbox

_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)

_ALLOWED_SYMPY_LOCALS: dict[str, Any] = {
    "x": sp.Symbol("x"),
    "y": sp.Symbol("y"),
    "z": sp.Symbol("z"),
    "t": sp.Symbol("t"),
    "n": sp.Symbol("n"),
    "pi": sp.pi,
    "e": sp.E,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "sqrt": sp.sqrt,
    "log": sp.log,
    "ln": sp.ln,
    "exp": sp.exp,
    "abs": sp.Abs,
}


@dataclass(slots=True)
class ComputationResult:
    """Structured result from deterministic math or sandboxed Python computation."""

    handled: bool
    operation: str
    input_expression: str
    result_text: str = ""
    exact_values: list[str] = field(default_factory=list)
    verified: bool = False
    verification_note: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "handled": self.handled,
            "operation": self.operation,
            "input_expression": self.input_expression,
            "result_text": self.result_text,
            "exact_values": self.exact_values,
            "verified": self.verified,
            "verification_note": self.verification_note,
            "error": self.error,
        }


class ComputationEngine:
    """Performs deterministic symbolic/numeric math and sandboxed Python verification."""

    @staticmethod
    def _clean_math_expr(raw: str) -> str:
        s = raw.strip().rstrip("?.!").replace("^", "**")
        # Strip common natural-language prefixes
        s = re.sub(
            r"^(?:solve|calculate|compute|evaluate|simplify|what\s+is|find\s+the\s+roots?\s+of)\s+",
            "",
            s,
            flags=re.IGNORECASE,
        ).strip()
        return s

    def solve_equation_or_expression(self, prompt: str) -> ComputationResult | None:
        """Detect and deterministically solve equations, derivatives, integrals, or arithmetic."""
        text = prompt.strip()
        lower = text.lower()

        # 1. Derivative request: e.g. "derivative of x^3 + 2x"
        deriv_match = re.search(r"derivative\s+of\s+([^\n?.!]+)", lower)
        if deriv_match:
            expr_str = self._clean_math_expr(deriv_match.group(1))
            try:
                expr = parse_expr(expr_str, local_dict=_ALLOWED_SYMPY_LOCALS, transformations=_TRANSFORMS)
                x = _ALLOWED_SYMPY_LOCALS["x"]
                d = sp.diff(expr, x)
                return ComputationResult(
                    handled=True,
                    operation="derivative",
                    input_expression=str(expr),
                    result_text=f"d/dx ({expr}) = {d}",
                    exact_values=[str(d)],
                    verified=True,
                    verification_note="Computed symbolically with SymPy.",
                )
            except Exception as exc:
                return ComputationResult(
                    handled=False, operation="derivative", input_expression=expr_str, error=str(exc)
                )

        # 2. Integral request: e.g. "integral of x^2 + 1"
        int_match = re.search(r"integral\s+of\s+([^\n?.!]+)", lower)
        if int_match:
            expr_str = self._clean_math_expr(int_match.group(1))
            try:
                expr = parse_expr(expr_str, local_dict=_ALLOWED_SYMPY_LOCALS, transformations=_TRANSFORMS)
                x = _ALLOWED_SYMPY_LOCALS["x"]
                integral = sp.integrate(expr, x)
                check_diff = sp.simplify(sp.diff(integral, x) - expr) == 0
                return ComputationResult(
                    handled=True,
                    operation="integral",
                    input_expression=str(expr),
                    result_text=f"∫ ({expr}) dx = {integral} + C",
                    exact_values=[str(integral)],
                    verified=bool(check_diff),
                    verification_note="Verified by differentiating the antiderivative." if check_diff else "",
                )
            except Exception as exc:
                return ComputationResult(
                    handled=False, operation="integral", input_expression=expr_str, error=str(exc)
                )

        # 3. Algebraic equation with '=' (e.g. "x^2 - 5x + 6 = 0" or "2x + 3 = 11")
        eq_match = re.search(
            r"([A-Za-z0-9_+\-*/^().\s]+=\s*[+-]?\s*[A-Za-z0-9_+\-*/^().]+(?:\s*[+\-*/^]\s*[A-Za-z0-9_+\-*/^().]+)*)",
            text,
        )
        if eq_match:
            raw_eq = eq_match.group(1).strip()
            lhs_raw, rhs_raw = raw_eq.split("=", 1)
            lhs_clean = self._clean_math_expr(lhs_raw)
            rhs_clean = self._clean_math_expr(re.split(r"\s+(?:and|then|verify|check)\b", rhs_raw, flags=re.IGNORECASE)[0])
            try:
                lhs = parse_expr(lhs_clean, local_dict=_ALLOWED_SYMPY_LOCALS, transformations=_TRANSFORMS)
                rhs = parse_expr(rhs_clean, local_dict=_ALLOWED_SYMPY_LOCALS, transformations=_TRANSFORMS)
                expr = sp.simplify(lhs - rhs)
                free_syms = sorted(expr.free_symbols, key=lambda s: s.name)
                if free_syms:
                    target_sym = free_syms[0]
                    sols = sp.solve(sp.Eq(lhs, rhs), target_sym)
                    # Independent substitution check
                    all_ok = all(sp.simplify((lhs - rhs).subs(target_sym, sol)) == 0 for sol in sols) if sols else False
                    sol_strs = [str(s) for s in sols]
                    return ComputationResult(
                        handled=True,
                        operation="equation_solve",
                        input_expression=f"{lhs} = {rhs}",
                        result_text=f"{target_sym} = {', '.join(sol_strs)}" if sol_strs else "No solution found",
                        exact_values=sol_strs,
                        verified=all_ok,
                        verification_note=(
                            f"Independently verified by substituting {target_sym} back into {lhs} = {rhs}."
                            if all_ok
                            else "Symbolic solve completed."
                        ),
                    )
            except Exception:
                pass

        # 4. Pure arithmetic / numeric expression (e.g. "calculate 25 * 48 + 120")
        arith_match = re.search(
            r"(?:calculate|compute|evaluate|what\s+is)\s+([0-9+\-*/^().\s]+)",
            lower,
        )
        if arith_match:
            expr_str = arith_match.group(1).strip()
            if any(op in expr_str for op in ("+", "-", "*", "/", "^")):
                try:
                    expr = parse_expr(expr_str.replace("^", "**"), local_dict={}, transformations=_TRANSFORMS)
                    val = sp.simplify(expr)
                    num = float(val.evalf()) if val.is_real else str(val)
                    return ComputationResult(
                        handled=True,
                        operation="arithmetic",
                        input_expression=expr_str,
                        result_text=f"{expr_str} = {val} (≈ {num})" if isinstance(num, float) and not val.is_Integer else f"{expr_str} = {val}",
                        exact_values=[str(val)],
                        verified=True,
                        verification_note="Evaluated deterministically with SymPy.",
                    )
                except Exception:
                    pass

        return None

    @staticmethod
    async def run_sandboxed_python(code: str, *, timeout_seconds: float = 5.0) -> dict[str, Any]:
        """Execute verification Python code inside the secret-free subprocess sandbox."""
        res = await execute_python_sandbox(code, timeout_seconds=min(timeout_seconds, 15.0))
        return {
            "executed": res.executed,
            "passed": res.passed,
            "exit_code": res.exit_code,
            "stdout": res.stdout,
            "stderr": res.stderr,
            "duration_ms": res.duration_ms,
            "timed_out": res.timed_out,
        }


computation_engine = ComputationEngine()

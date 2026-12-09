"""Phase 13 Universal Reasoning Engine tests (Math, Verification, Strategies, Modes, API, Benchmark)."""

from unittest.mock import AsyncMock, patch

import pytest

from app.evaluation.phase13_benchmark import run_phase13_offline_benchmark
from app.integrations.ai.base import AIResponse, TokenUsage
from app.reasoning.answer_verifier import answer_verifier
from app.reasoning.computation import computation_engine
from app.reasoning.universal_engine import universal_reasoning_engine


def test_computation_engine_symbolic_math_and_verification():
    quad = computation_engine.solve_equation_or_expression("Solve x^2 - 5x + 6 = 0")
    assert quad is not None and quad.handled and quad.verified
    assert set(quad.exact_values) == {"2", "3"}

    deriv = computation_engine.solve_equation_or_expression("Find the derivative of x^3 + 2x")
    assert deriv is not None and deriv.handled and deriv.verified
    assert "3*x**2 + 2" in deriv.exact_values[0]

    integ = computation_engine.solve_equation_or_expression("Compute the integral of 3x^2")
    assert integ is not None and integ.handled and integ.verified
    assert "x**3" in integ.exact_values[0]

    arith = computation_engine.solve_equation_or_expression("Calculate 25 * 48 + 120")
    assert arith is not None and arith.handled and arith.verified
    assert arith.exact_values == ["1320"]


@pytest.mark.asyncio
async def test_computation_engine_sandboxed_python():
    res = await computation_engine.run_sandboxed_python("print(sum(range(1, 11)))")
    assert res["executed"] is True
    assert res["passed"] is True
    assert res["stdout"].strip() == "55"


def test_answer_verifier_checks_math_and_completeness():
    quad = computation_engine.solve_equation_or_expression("x^2 - 5x + 6 = 0")
    ok_ver = answer_verifier.verify(
        user_prompt="Solve x^2 - 5x + 6 = 0",
        answer_text="Factoring gives (x - 2)(x - 3) = 0, so x = 2 and x = 3.",
        computation=quad,
    )
    assert ok_ver.passed is True
    assert ok_ver.math_verified is True

    bad_ver = answer_verifier.verify(
        user_prompt="Solve x^2 - 5x + 6 = 0",
        answer_text="The answer is x = 99.",
        computation=quad,
    )
    assert bad_ver.math_verified is False

    multi_ver = answer_verifier.verify(
        user_prompt="What is cloud computing? How does encryption work?",
        answer_text="Cloud computing delivers hosted compute and storage over the internet.",
    )
    assert len(multi_ver.missing_sub_questions) == 1


@pytest.mark.asyncio
async def test_universal_reasoning_engine_modes_and_strategies():
    mock_resp = AIResponse(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        content="<think>internal</think>Solving x^2 - 5x + 6 = 0 gives x = 2 and x = 3.",
        usage=TokenUsage(prompt_tokens=20, completion_tokens=15, total_tokens=35),
        latency_ms=30.0,
    )
    with patch("app.integrations.ai.manager.AIModelManager.generate", new=AsyncMock(return_value=mock_resp)):
        res = await universal_reasoning_engine.solve(
            prompt="Solve x^2 - 5x + 6 = 0",
            user_id="test-ure-user",
            reasoning_mode="balanced",
        )
    assert res.strategy == "mathematical"
    assert res.reasoning_mode == "balanced"
    assert "<think>" not in res.content
    assert res.calculations is not None and res.calculations["verified"] is True
    assert res.verification.math_verified is True
    assert "sympy_computation" in res.tools_used


def test_phase13_benchmark_suite():
    report = run_phase13_offline_benchmark()
    assert report.total_cases >= 10
    assert report.task_success_rate == 1.0
    assert report.failed_cases == 0


def test_phase13_reasoning_and_chat_endpoints(client):
    modes_resp = client.get("/api/v1/reasoning/modes")
    assert modes_resp.status_code == 200
    mode_ids = {m["id"] for m in modes_resp.json()}
    assert mode_ids == {"fast", "balanced", "deep"}

    mock_resp = AIResponse(
        provider="gemini",
        model="gemini-3.5-flash-lite",
        content="The internet is a global network of interconnected computers using TCP/IP.",
        usage=TokenUsage(prompt_tokens=15, completion_tokens=15, total_tokens=30),
        latency_ms=25.0,
    )
    with patch("app.integrations.ai.manager.AIModelManager.generate", new=AsyncMock(return_value=mock_resp)):
        solve_resp = client.post(
            "/api/v1/reasoning/solve",
            json={"prompt": "Explain how the internet works.", "reasoning_mode": "fast"},
        )
        assert solve_resp.status_code == 200
        data = solve_resp.json()
        assert data["reasoning_mode"] == "fast"
        assert data["strategy"] == "direct"
        assert data["verification"]["passed"] is True

        chat_resp = client.post(
            "/api/v1/chat",
            json={"prompt": "Explain how the internet works.", "reasoning_mode": "deep"},
        )
        assert chat_resp.status_code == 200
        assert chat_resp.json()["reasoning_mode"] == "deep"

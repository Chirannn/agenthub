"""Phase 14 Cognitive Intelligence, Collaborative Reasoning, Verification & Benchmark Tests."""

from unittest.mock import AsyncMock, patch

import pytest

from app.evaluation.phase14_benchmark import run_phase14_benchmark
from app.integrations.ai.base import AIMessage, AIResponse, TokenUsage
from app.integrations.ai.manager import AIModelManager
from app.integrations.ai.registry import AIProviderRegistry
from app.memory.summarizer import conversation_summarizer
from app.nlp.context import conversation_context_service
from app.reasoning.answer_verifier import answer_verifier
from app.reasoning.collaborative import CollaborativeReasoningService
from app.tools.integrations.documents import _create_docx_bytes


@pytest.mark.asyncio
async def test_collaborative_reasoning_multi_model_synthesis():
    class _Cfg:
        GEMINI_API_KEY = "g-key"
        GEMINI_MODEL = "gemini-3.5-flash-lite"
        GEMINI_TIMEOUT_SECONDS = 10.0
        GEMINI_MAX_RETRIES = 0
        GROQ_API_KEY = "q-key"
        GROQ_MODEL = "qwen/qwen3.8-27b"
        GROQ_TIMEOUT_SECONDS = 10.0
        GROQ_MAX_RETRIES = 0

    reg = AIProviderRegistry(settings=_Cfg())  # type: ignore[arg-type]
    mgr = AIModelManager(registry=reg)
    collab = CollaborativeReasoningService(model_manager=mgr)

    profiles = collab.select_collaborative_models(required_capabilities=["reasoning"])
    assert len(profiles) == 2
    assert {p.provider for p in profiles} == {"gemini", "groq"}

    with patch.object(
        mgr,
        "generate",
        new=AsyncMock(
            side_effect=[
                AIResponse(
                    provider="gemini",
                    model="gemini-3.5-flash-lite",
                    content="Candidate 1 answer: use indexing and connection pooling.",
                    usage=TokenUsage(10, 10, 20),
                    latency_ms=20.0,
                ),
                AIResponse(
                    provider="groq",
                    model="qwen/qwen3.8-27b",
                    content="Candidate 2 answer: also avoid N+1 queries.",
                    usage=TokenUsage(10, 10, 20),
                    latency_ms=18.0,
                ),
                AIResponse(
                    provider="gemini",
                    model="gemini-3.5-flash-lite",
                    content="Synthesized: use indexing, connection pooling, and avoid N+1 queries.",
                    usage=TokenUsage(30, 15, 45),
                    latency_ms=25.0,
                ),
            ]
        ),
    ):
        res = await collab.solve_collaboratively(
            messages=[AIMessage(role="user", content="How to optimize DB queries?")],
            system_instruction="Be thorough.",
            required_capabilities=["reasoning"],
        )
    assert len(res.models_consulted) == 2
    assert "N+1" in res.content
    assert res.usage.total_tokens == 85


def test_answer_verifier_ast_and_citation_grounding():
    bad_code_ver = answer_verifier.verify(
        user_prompt="Write a Python function",
        answer_text="```python\ndef broken(:\n  pass\n```",
        strategy="programming",
    )
    assert any("syntax error" in w.lower() for w in bad_code_ver.warnings)

    good_code_ver = answer_verifier.verify(
        user_prompt="Write a Python function",
        answer_text="```python\ndef ok(x):\n    return x + 1\n```",
        strategy="programming",
    )
    assert "python_code_ast_valid" in good_code_ver.checks_passed

    bad_cite_ver = answer_verifier.verify(
        user_prompt="Research topic",
        answer_text="According to https://invented.invalid/123 this is true.",
        strategy="research",
        search_results=[{"url": "https://verified.org/abc", "title": "Verified", "snippet": "Ok"}],
    )
    assert any("not present in retrieved sources" in w for w in bad_cite_ver.warnings)


def test_phase14_document_extract_and_feedback_endpoints(client):
    # 1. TXT extraction
    txt_resp = client.post(
        "/api/v1/chat/extract-document",
        files={"file": ("notes.txt", b"Luna project milestone 1: complete.", "text/plain")},
    )
    assert txt_resp.status_code == 200
    assert "Luna project milestone 1" in txt_resp.json()["extracted_text"]

    # 2. DOCX extraction
    docx_bytes = _create_docx_bytes("Spec", "Use FastAPI and SymPy.")
    docx_resp = client.post(
        "/api/v1/chat/extract-document",
        files={"file": ("spec.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert docx_resp.status_code == 200
    assert "Use FastAPI and SymPy." in docx_resp.json()["extracted_text"]

    # 3. Feedback endpoint
    fb_resp = client.post(
        "/api/v1/chat/feedback",
        json={"helpful": True, "reasoning_mode": "balanced", "strategy": "mathematical", "model": "gemini-3.5-flash-lite"},
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["recorded"] is True
    assert fb_resp.json()["positive_rate"] == 1.0


def test_phase14_18_category_benchmark():
    report = run_phase14_benchmark()
    assert report["phase14"]["total_cases"] == 18
    assert report["phase14"]["task_success_rate"] == 1.0
    assert report["phase14"]["failed_cases"] == 0

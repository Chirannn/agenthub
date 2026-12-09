"""Phase 12 comprehensive tests for NLP, Model Routing, Vision, OCR, Image Processing, Multimodal & Security."""

import io
from unittest.mock import AsyncMock, patch

from PIL import Image, ImageDraw, ImageFont
import pytest

from app.evaluation.ai_quality_eval import ai_quality_eval
from app.integrations.ai.base import AIMessage, AIRequest, AIResponse, TokenUsage
from app.integrations.ai.exceptions import ProviderConfigurationError, ProviderRateLimitError
from app.integrations.ai.manager import AIModelManager
from app.integrations.ai.model_registry import model_capability_registry
from app.integrations.ai.model_router import IntelligentModelRouter
from app.integrations.ai.providers.gemini import GeminiProvider
from app.integrations.ai.providers.groq import GroqProvider
from app.integrations.ai.registry import AIProviderRegistry
from app.integrations.ai.schemas import AIContentPart
from app.memory.summarizer import conversation_summarizer
from app.nlp.context import conversation_context_service
from app.nlp.nlu import nlu_service
from app.nlp.quality import response_quality_evaluator
from app.vision.image_processing import image_processing_service
from app.vision.ocr import ocr_service
from app.vision.storage import ImageValidationError, image_store


def _make_png_bytes(width: int = 320, height: int = 120, text: str | None = None) -> bytes:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    # Draw distinct geometric shapes
    draw.rectangle([10, 10, 60, 60], fill=(220, 40, 40))
    if text:
        font = ImageFont.load_default(size=22) if hasattr(ImageFont, "load_default") else ImageFont.load_default()
        draw.text((20, 45), text, fill=(0, 0, 0), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _reset_phase12_stores():
    image_store.clear()
    conversation_context_service.clear()
    conversation_summarizer.clear()
    yield
    image_store.clear()
    conversation_context_service.clear()
    conversation_summarizer.clear()


# ---------------------------------------------------------------------------
# 1. Model Capability Registry, Intelligent Router & Provider Adapters
# ---------------------------------------------------------------------------


def test_model_registry_and_router_never_routes_vision_to_text_only():
    router = IntelligentModelRouter(capability_registry=model_capability_registry)
    reg = AIProviderRegistry()

    vision_req = AIRequest(
        messages=[
            AIMessage(
                role="user",
                content="What is in this image?",
                parts=[AIContentPart(type="image_base64", mime_type="image/png", data_base64="AAAA")],
            )
        ]
    )
    sel = router.select_model(
        vision_req,
        provider_registry=reg,
        preferred_provider="groq",
        preferred_model="llama-3.3-70b-versatile",  # text-only model!
        require_configured=False,
    )
    assert sel.profile.supports_vision is True
    assert sel.model_id != "llama-3.3-70b-versatile"


def test_groq_adapter_rejects_images_on_text_only_model():
    groq = GroqProvider(api_key="test-key", default_model="llama-3.3-70b-versatile")
    req = AIRequest(
        messages=[
            AIMessage(
                role="user",
                content="Describe",
                parts=[AIContentPart(type="image_base64", mime_type="image/png", data_base64="AAAA")],
            )
        ],
        model="llama-3.3-70b-versatile",
    )
    with pytest.raises(ProviderConfigurationError):
        groq._ensure_model_supports_request("llama-3.3-70b-versatile", req)


def test_gemini_and_groq_multimodal_payload_formatting():
    gemini = GeminiProvider(api_key="test-key", default_model="gemini-2.5-flash")
    req = AIRequest(
        messages=[
            AIMessage(
                role="user",
                content="Explain diagram",
                parts=[AIContentPart(type="image_base64", mime_type="image/png", data_base64="QUJD")],
            )
        ],
        system_instruction="Be accurate.",
    )
    g_payload = gemini._build_payload(req)
    parts = g_payload["contents"][0]["parts"]
    assert any("inlineData" in p and p["inlineData"]["data"] == "QUJD" for p in parts)

    groq = GroqProvider(api_key="test-key", default_model="meta-llama/llama-4-scout-17b-16e-instruct")
    q_msgs = groq._build_messages(req)
    user_content = q_msgs[-1]["content"]
    assert isinstance(user_content, list)
    assert any(p["type"] == "image_url" and "data:image/png;base64,QUJD" in p["image_url"]["url"] for p in user_content)


@pytest.mark.asyncio
async def test_compatible_vision_fallback_skips_text_only_models():
    class _Cfg:
        GEMINI_API_KEY = "g-key"
        GEMINI_MODEL = "gemini-2.5-flash"
        GEMINI_TIMEOUT_SECONDS = 10.0
        GEMINI_MAX_RETRIES = 0
        GROQ_API_KEY = "q-key"
        GROQ_MODEL = "llama-3.3-70b-versatile"  # text-only default on groq!
        GROQ_TIMEOUT_SECONDS = 10.0
        GROQ_MAX_RETRIES = 0

    reg = AIProviderRegistry(settings=_Cfg())  # type: ignore[arg-type]
    manager = AIModelManager(registry=reg)

    vision_req = AIRequest(
        messages=[
            AIMessage(
                role="user",
                content="Describe",
                parts=[AIContentPart(type="image_base64", mime_type="image/png", data_base64="AAAA")],
            )
        ],
        provider="gemini",
        model="gemini-2.5-flash",
    )

    with (
        patch.object(
            reg.get("gemini"),
            "generate",
            new=AsyncMock(side_effect=ProviderRateLimitError("429", provider="gemini")),
        ),
        patch.object(
            reg.get("groq"),
            "generate",
            new=AsyncMock(
                return_value=AIResponse(
                    provider="groq",
                    model="meta-llama/llama-4-scout-17b-16e-instruct",
                    content="A red square on a white background.",
                    usage=TokenUsage(prompt_tokens=20, completion_tokens=10, total_tokens=30),
                    latency_ms=42.0,
                )
            ),
        ) as groq_gen,
    ):
        res = await manager.generate(vision_req)
        assert res.fallback_used is True
        assert res.provider == "groq"
        called_req = groq_gen.call_args.args[0]
        # Must NOT fall back to text-only llama-3.3-70b-versatile; must pick vision-capable Llama 4
        assert "llama-4" in called_req.model


# ---------------------------------------------------------------------------
# 2. Image Storage Security, Image Processing & Real OCR
# ---------------------------------------------------------------------------


def test_image_store_security_and_ownership():
    # Reject fake PNG (plain text disguised as .png)
    with pytest.raises(ImageValidationError):
        image_store.save_image(b"not an image at all", user_id="user-1", filename="fake.png")

    png = _make_png_bytes(200, 100)
    rec = image_store.save_image(png, user_id="user-1", filename="valid.png", claimed_mime_type="image/png")
    assert rec.width == 200
    assert rec.height == 100
    assert rec.format == "PNG"

    # Cross-user access must be rejected with 403
    with pytest.raises(ImageValidationError) as exc_info:
        image_store.get_record(rec.image_id, user_id="user-2")
    assert exc_info.value.status_code == 403


def test_deterministic_image_processing_operations():
    png = _make_png_bytes(400, 300)
    rec = image_store.save_image(png, user_id="user-1", filename="photo.png")

    resized = image_processing_service.process(
        rec.image_id, user_id="user-1", operation="resize", params={"width": 800, "height": 600}
    )
    assert resized.output_record.width == 800
    assert resized.output_record.height == 600
    assert resized.output_record.parent_image_id == rec.image_id

    gray = image_processing_service.process(rec.image_id, user_id="user-1", operation="grayscale")
    assert gray.output_record.format == "PNG"

    webp = image_processing_service.process(
        rec.image_id, user_id="user-1", operation="convert", params={"format": "WEBP", "quality": 85}
    )
    assert webp.output_record.format == "WEBP"
    assert webp.output_record.mime_type == "image/webp"

    meta = image_processing_service.inspect_metadata(rec.image_id, user_id="user-1")
    assert meta["width"] == 400
    assert meta["height"] == 300


def test_real_ocr_service_extracts_text():
    png = _make_png_bytes(640, 160, text="AgentHub OCR 2026")
    rec = image_store.save_image(png, user_id="user-1", filename="ocr_test.png")
    ocr_res = ocr_service.extract_text(rec.image_id, user_id="user-1")
    assert ocr_res.engine == "rapidocr_onnxruntime"
    assert "agenthub" in ocr_res.extracted_text.lower() or "2026" in ocr_res.extracted_text


# ---------------------------------------------------------------------------
# 3. NLU, Quality Evaluation & Repeatable Eval Framework
# ---------------------------------------------------------------------------


def test_ai_quality_evaluation_framework():
    nlp_report = ai_quality_eval.evaluate_nlu_and_routing()
    assert nlp_report.task_success_rate == 1.0
    assert nlp_report.failed_cases == 0

    sample_png = _make_png_bytes(640, 160, text="AgentHub Phase 12")
    vis_report = ai_quality_eval.evaluate_ocr_and_image_processing(
        sample_png,
        expected_text="AgentHub Phase 12",
    )
    assert vis_report.task_success_rate >= 0.5
    assert any(r.case_id == "img_resize_800x600" and r.passed for r in vis_report.results)


# ---------------------------------------------------------------------------
# 4. End-to-End FastAPI Endpoints (/chat, /images/*, /models/capabilities)
# ---------------------------------------------------------------------------


def test_phase12_chat_and_image_api_endpoints(client):
    from types import SimpleNamespace
    from uuid import uuid4
    from app.api.v1.endpoints.auth import get_current_user, get_optional_current_user
    from app.database.session import get_db_session
    from app.main import app

    user_a = SimpleNamespace(id=uuid4(), email="p12_a@example.com", role="user", is_active=True)
    user_b = SimpleNamespace(id=uuid4(), email="p12_b@example.com", role="user", is_active=True)
    active_user = {"current": user_a}

    async def _override_user():
        return active_user["current"]

    async def _override_db():
        yield AsyncMock()

    app.dependency_overrides[get_current_user] = _override_user
    app.dependency_overrides[get_optional_current_user] = _override_user
    app.dependency_overrides[get_db_session] = _override_db
    try:
        # 1. Model capabilities endpoint
        cap_resp = client.get("/api/v1/models/capabilities")
        assert cap_resp.status_code == 200
        caps = cap_resp.json()
        assert any(m["supports_vision"] for m in caps)

        # 2. Upload image as User A
        png = _make_png_bytes(640, 160, text="Hello AgentHub")
        up_resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("hello.png", png, "image/png")},
        )
        assert up_resp.status_code == 201
        img_data = up_resp.json()
        img_id = img_data["image_id"]

        # 3. Cross-user download blocked (403)
        active_user["current"] = user_b
        dl_forbidden = client.get(f"/api/v1/images/{img_id}/download")
        assert dl_forbidden.status_code == 403

        # 4. Owner download succeeds
        active_user["current"] = user_a
        dl_ok = client.get(f"/api/v1/images/{img_id}/download")
        assert dl_ok.status_code == 200
        assert dl_ok.headers["content-type"] == "image/png"

        # 5. Deterministic resize via /images/{id}/process
        proc_resp = client.post(
            f"/api/v1/images/{img_id}/process",
            json={"operation": "resize", "params": {"width": 800, "height": 600}},
        )
        assert proc_resp.status_code == 200
        assert proc_resp.json()["output_image"]["width"] == 800
        assert proc_resp.json()["output_image"]["height"] == 600

        # 6. OCR via /images/{id}/ocr
        ocr_resp = client.post(f"/api/v1/images/{img_id}/ocr")
        assert ocr_resp.status_code == 200
        assert "agenthub" in ocr_resp.json()["extracted_text"].lower() or "hello" in ocr_resp.json()["extracted_text"].lower()

        # 7. Chat endpoint with follow-up context (mocking AIModelManager.generate)
        with patch(
            "app.integrations.ai.manager.AIModelManager.generate",
            new=AsyncMock(
                side_effect=[
                    AIResponse(
                        provider="gemini",
                        model="gemini-2.5-flash",
                        content="1. Machine learning learns from data.\n2. It generalizes patterns.",
                        usage=TokenUsage(prompt_tokens=15, completion_tokens=20, total_tokens=35),
                        latency_ms=50.0,
                    ),
                    AIResponse(
                        provider="gemini",
                        model="gemini-2.5-flash",
                        content="Point 2 means the model applies learned patterns to unseen inputs.",
                        usage=TokenUsage(prompt_tokens=35, completion_tokens=15, total_tokens=50),
                        latency_ms=45.0,
                    ),
                ]
            ),
        ) as mock_gen:
            c1 = client.post(
                "/api/v1/chat",
                json={"prompt": "Explain machine learning in two points."},
            )
            assert c1.status_code == 200
            conv_id = c1.json()["conversation_id"]

            c2 = client.post(
                "/api/v1/chat",
                json={"prompt": "Now explain the second point.", "conversation_id": conv_id},
            )
            assert c2.status_code == 200
            # Verify conversation history was actually passed on the second turn!
            second_req = mock_gen.call_args_list[1].args[0]
            assert len(second_req.messages) >= 3
            assert any("Machine learning learns from data" in m.content for m in second_req.messages)

        # 8. Chat endpoint with image resize instruction (deterministic, no LLM needed)
        c_proc = client.post(
            "/api/v1/chat",
            json={"prompt": "Resize this image to 800 by 600 pixels.", "image_ids": [img_id]},
        )
        assert c_proc.status_code == 200
        assert c_proc.json()["execution_mode"] == "multimodal"
        assert len(c_proc.json()["processed_outputs"]) == 1
        assert c_proc.json()["processed_outputs"][0]["output_image"]["width"] == 800
    finally:
        app.dependency_overrides.clear()

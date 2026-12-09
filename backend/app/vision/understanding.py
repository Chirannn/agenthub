"""Real Computer Vision & Visual Question Answering Service."""

import base64
from dataclasses import dataclass, field
import io
from typing import Any
from uuid import UUID

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.ai.base import AIMessage, AIRequest, TokenUsage
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.integrations.ai.schemas import AIContentPart
from app.vision.storage import SecureImageStore, StoredImageRecord, image_store

_VISION_SYSTEM_PROMPT = """You are AgentHub's Computer Vision & Visual Understanding Engine.
Analyze the provided image(s) carefully and answer the user's request accurately.

Strict grounding rules:
1. Describe ONLY objects, text, colors, layout, diagrams, charts, or details that are actually visible in the image(s).
2. NEVER invent, guess, or hallucinate unseen objects, labels, numbers, or text.
3. If an area is blurry, low-resolution, cropped, or ambiguous, explicitly state your uncertainty.
4. For comparisons, systematically compare the visible differences and similarities across all provided images.
5. For diagrams and charts, explain the visible components, connections, axes, trends, and labels faithfully."""


@dataclass(slots=True)
class VisionAnalysisResult:
    """Structured result from a vision-capable AI model."""

    content: str
    image_ids: list[str]
    task_type: str
    provider: str
    model: str
    usage: TokenUsage
    latency_ms: float
    fallback_used: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "content": self.content,
            "image_ids": self.image_ids,
            "task_type": self.task_type,
            "provider": self.provider,
            "model": self.model,
            "usage": {
                "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens,
                "total_tokens": self.usage.total_tokens,
            },
            "latency_ms": self.latency_ms,
            "fallback_used": self.fallback_used,
            "notes": self.notes,
        }


class VisionUnderstandingService:
    """Performs real image understanding, VQA, diagram/chart analysis, and image comparison."""

    def __init__(
        self,
        *,
        store: SecureImageStore | None = None,
        model_manager: AIModelManager | None = None,
    ) -> None:
        self.store = store or image_store
        self._model_manager = model_manager

    @property
    def model_manager(self) -> AIModelManager:
        return self._model_manager or get_model_manager()

    @staticmethod
    def _prepare_image_part(record: StoredImageRecord, raw_bytes: bytes) -> tuple[AIContentPart, str | None]:
        """Convert image bytes to a vision-API-compatible base64 part (normalizing BMP/GIF to PNG)."""
        note: str | None = None
        mime = record.mime_type
        payload_bytes = raw_bytes
        if record.format in ("GIF", "BMP") or record.frame_count > 1:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                if getattr(img, "n_frames", 1) > 1:
                    img.seek(0)
                    note = f"Image '{record.filename}' has {record.frame_count} frames; analyzing frame 1."
                buf = io.BytesIO()
                img.convert("RGB").save(buf, format="PNG")
                payload_bytes = buf.getvalue()
                mime = "image/png"
        b64 = base64.b64encode(payload_bytes).decode("ascii")
        return AIContentPart(type="image_base64", mime_type=mime, data_base64=b64), note

    async def analyze(
        self,
        image_ids: list[str],
        prompt: str,
        *,
        user_id: str,
        task_type: str = "general_vision",
        history: list[AIMessage] | None = None,
        provider: str | None = None,
        model: str | None = None,
        session: AsyncSession | None = None,
    ) -> VisionAnalysisResult:
        """Analyze one or more owned images using a verified vision-capable model."""
        if not image_ids:
            raise ValueError("At least one image_id is required for vision analysis.")

        parts: list[AIContentPart] = []
        notes: list[str] = []
        for idx, img_id in enumerate(image_ids, start=1):
            record, raw_bytes = self.store.read_bytes(img_id, user_id=user_id)
            part, note = self._prepare_image_part(record, raw_bytes)
            if len(image_ids) > 1:
                parts.append(AIContentPart(type="text", text=f"[Image {idx}: {record.filename} ({record.width}x{record.height})]"))
            parts.append(part)
            if note:
                notes.append(note)

        messages = list(history or [])
        messages.append(AIMessage(role="user", content=prompt, parts=parts))

        user_uuid: UUID | None = None
        try:
            user_uuid = UUID(str(user_id))
        except ValueError:
            user_uuid = None

        request = AIRequest(
            messages=messages,
            provider=provider,
            model=model,
            system_instruction=_VISION_SYSTEM_PROMPT,
            temperature=0.2,
            max_tokens=2048,
            required_capabilities=["vision"],
            task_category=task_type,
            allow_fallback=True,
        )
        response = await self.model_manager.generate(request, session=session, user_id=user_uuid)
        return VisionAnalysisResult(
            content=response.content,
            image_ids=list(image_ids),
            task_type=task_type,
            provider=response.provider,
            model=response.model,
            usage=response.usage,
            latency_ms=response.latency_ms,
            fallback_used=response.fallback_used,
            notes=notes,
        )

    async def compare_images(
        self,
        image_ids: list[str],
        *,
        user_id: str,
        prompt: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        session: AsyncSession | None = None,
    ) -> VisionAnalysisResult:
        """Compare two or more owned images and explain their visual differences."""
        if len(image_ids) < 2:
            raise ValueError("At least two images are required for comparison.")
        effective_prompt = prompt or "Compare these images thoroughly and explain all visible similarities and differences."
        return await self.analyze(
            image_ids,
            effective_prompt,
            user_id=user_id,
            task_type="image_comparison",
            provider=provider,
            model=model,
            session=session,
        )


vision_service = VisionUnderstandingService()

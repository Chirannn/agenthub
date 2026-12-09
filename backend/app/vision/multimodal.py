"""Unified Multimodal Processing Pipeline combining Text, Images, OCR, and Image Processing."""

from dataclasses import dataclass, field
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.ai.base import AIMessage, TokenUsage
from app.vision.image_processing import ImageProcessingService, image_processing_service
from app.vision.ocr import OCRService, ocr_service
from app.vision.storage import SecureImageStore, image_store
from app.vision.understanding import VisionUnderstandingService, vision_service


@dataclass(slots=True)
class MultimodalResult:
    """Unified response from the multimodal processing pipeline."""

    content: str
    modalities_used: list[str]
    image_ids: list[str] = field(default_factory=list)
    processed_outputs: list[dict[str, Any]] = field(default_factory=list)
    ocr_results: list[dict[str, Any]] = field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    fallback_used: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "content": self.content,
            "modalities_used": self.modalities_used,
            "image_ids": self.image_ids,
            "processed_outputs": self.processed_outputs,
            "ocr_results": self.ocr_results,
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


class MultimodalProcessingService:
    """Coordinates deterministic image processing, OCR, and vision-LLM understanding."""

    def __init__(
        self,
        *,
        store: SecureImageStore | None = None,
        processor: ImageProcessingService | None = None,
        ocr: OCRService | None = None,
        vision: VisionUnderstandingService | None = None,
    ) -> None:
        self.store = store or image_store
        self.processor = processor or image_processing_service
        self.ocr = ocr or ocr_service
        self.vision = vision or vision_service

    @staticmethod
    def detect_image_transform_intent(prompt: str) -> tuple[str, dict[str, Any]] | None:
        """Detect deterministic image transformation instructions (e.g., 'resize to 800x600')."""
        lower = prompt.lower().strip()
        resize_match = re.search(
            r"resize(?:\s+(?:this|the|my|an?))?(?:\s+image)?\s+(?:to\s+)?(\d{2,4})\s*(?:x|×|by|\*)\s*(\d{2,4})",
            lower,
        )
        if resize_match:
            return "resize", {"width": int(resize_match.group(1)), "height": int(resize_match.group(2))}
        if "thumbnail" in lower:
            return "thumbnail", {"max_size": 256}
        if "grayscale" in lower or "black and white" in lower or "greyscale" in lower:
            return "grayscale", {}
        rot_match = re.search(r"rotate(?:\s+by)?\s+(-?\d{1,3})\s*(?:deg|degrees)?", lower)
        if rot_match:
            return "rotate", {"angle": float(rot_match.group(1))}
        if "flip horizontal" in lower or "mirror" in lower:
            return "flip", {"direction": "horizontal"}
        if "flip vertical" in lower:
            return "flip", {"direction": "vertical"}
        if "compress" in lower:
            return "compress", {"quality": 75}
        if "enhance" in lower or "sharpen" in lower:
            return "enhance", {}
        conv_match = re.search(r"convert(?:\s+to)?\s+(png|jpe?g|webp|bmp|gif)", lower)
        if conv_match:
            fmt = conv_match.group(1).upper()
            if fmt == "JPG":
                fmt = "JPEG"
            return "convert", {"format": fmt}
        return None

    @staticmethod
    def is_ocr_intent(prompt: str) -> bool:
        lower = prompt.lower()
        return any(
            phrase in lower
            for phrase in (
                "extract text",
                "extract the text",
                "ocr",
                "what is written",
                "read the text",
                "transcribe the text",
                "text in this image",
                "text from this image",
            )
        )

    async def process_request(
        self,
        *,
        prompt: str,
        user_id: str,
        image_ids: list[str] | None = None,
        document_text: str | None = None,
        history: list[AIMessage] | None = None,
        provider: str | None = None,
        model: str | None = None,
        session: AsyncSession | None = None,
    ) -> MultimodalResult:
        """Execute the full multimodal pipeline for text + images + optional document context."""
        img_ids = list(image_ids or [])
        modalities: list[str] = ["text"]
        if img_ids:
            modalities.append("image")
        if document_text:
            modalities.append("document")

        # 1. Deterministic Image Processing fast-path (no LLM needed for simple transforms)
        if img_ids:
            transform = self.detect_image_transform_intent(prompt)
            if transform is not None:
                op, params = transform
                processed_outputs: list[dict[str, Any]] = []
                lines: list[str] = []
                for img_id in img_ids:
                    res = self.processor.process(img_id, user_id=user_id, operation=op, params=params)
                    out_dict = res.to_dict()
                    processed_outputs.append(out_dict)
                    out_img = out_dict["output_image"]
                    lines.append(
                        f"Processed '{out_img['filename']}' ({op}): {out_img['width']}x{out_img['height']} "
                        f"{out_img['format']} ({out_img['size_bytes']} bytes). Ready for download."
                    )
                return MultimodalResult(
                    content="\n".join(lines),
                    modalities_used=modalities + ["image_processing"],
                    image_ids=img_ids,
                    processed_outputs=processed_outputs,
                    provider="local_pillow",
                    model="pillow",
                )

        # 2. OCR Extraction (run local RapidOCR; optionally enrich with Vision LLM if available)
        ocr_results: list[dict[str, Any]] = []
        if img_ids and self.is_ocr_intent(prompt):
            for img_id in img_ids:
                ocr_res = self.ocr.extract_text(img_id, user_id=user_id)
                ocr_results.append(ocr_res.to_dict())

            # If local OCR succeeded and found text, return cleanly (or combine with vision if requested)
            extracted_blocks = [
                f"**Extracted Text ({r['engine']})**:\n{r['extracted_text'] or '[No readable text detected]'}"
                for r in ocr_results
            ]
            notes = [n for r in ocr_results for n in r.get("notes", [])]
            return MultimodalResult(
                content="\n\n".join(extracted_blocks),
                modalities_used=modalities + ["ocr"],
                image_ids=img_ids,
                ocr_results=ocr_results,
                provider="local_ocr",
                model="rapidocr_onnxruntime",
                notes=notes,
            )

        # 3. Vision / Multimodal Understanding via Vision-Capable Model
        effective_prompt = prompt
        if document_text:
            effective_prompt = f"Document Context:\n{document_text[:12000]}\n\nUser Request:\n{prompt}"

        task_type = "image_comparison" if len(img_ids) >= 2 else "multimodal_vqa"
        vis_res = await self.vision.analyze(
            img_ids,
            effective_prompt,
            user_id=user_id,
            task_type=task_type,
            history=history,
            provider=provider,
            model=model,
            session=session,
        )
        return MultimodalResult(
            content=vis_res.content,
            modalities_used=modalities + ["vision"],
            image_ids=img_ids,
            provider=vis_res.provider,
            model=vis_res.model,
            usage=vis_res.usage,
            latency_ms=vis_res.latency_ms,
            fallback_used=vis_res.fallback_used,
            notes=vis_res.notes,
        )


multimodal_service = MultimodalProcessingService()

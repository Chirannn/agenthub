"""OCR and Document Visual Intelligence Service using RapidOCR + optional Vision LLM."""

from dataclasses import dataclass, field
import io
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from app.vision.storage import SecureImageStore, image_store

try:
    from rapidocr_onnxruntime import RapidOCR

    _RAPIDOCR_AVAILABLE = True
except Exception:
    RapidOCR = None  # type: ignore[assignment]
    _RAPIDOCR_AVAILABLE = False


@dataclass(slots=True)
class OCRTextRegion:
    """Single detected text region with bounding box, text, and confidence."""

    text: str
    confidence: float
    bbox: list[list[float]] = field(default_factory=list)
    uncertain: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "confidence": round(self.confidence, 4),
            "bbox": self.bbox,
            "uncertain": self.uncertain,
        }


@dataclass(slots=True)
class OCRResult:
    """Structured OCR output preserving reading order and uncertainty flags."""

    image_id: str
    engine: str
    extracted_text: str
    regions: list[OCRTextRegion] = field(default_factory=list)
    uncertain_regions: int = 0
    average_confidence: float = 0.0
    supported_languages: list[str] = field(default_factory=lambda: ["en", "zh"])
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "image_id": self.image_id,
            "engine": self.engine,
            "extracted_text": self.extracted_text,
            "region_count": len(self.regions),
            "uncertain_regions": self.uncertain_regions,
            "average_confidence": round(self.average_confidence, 4),
            "supported_languages": self.supported_languages,
            "regions": [r.to_dict() for r in self.regions],
            "notes": self.notes,
        }


class OCRService:
    """Extracts text from screenshots, scanned documents, and photos with confidence reporting."""

    CONFIDENCE_THRESHOLD = 0.55

    def __init__(self, store: SecureImageStore | None = None) -> None:
        self.store = store or image_store
        self._engine: Any | None = None

    def _get_engine(self) -> Any:
        if not _RAPIDOCR_AVAILABLE:
            raise RuntimeError("RapidOCR engine is not available in this environment.")
        if self._engine is None:
            self._engine = RapidOCR()
        return self._engine

    @staticmethod
    def _preprocess_for_ocr(raw_bytes: bytes, *, upscale_small: bool = True) -> np.ndarray:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if getattr(img, "n_frames", 1) > 1:
                img.seek(0)
            rgb = img.convert("RGB")
            # Upscale very small screenshots/crops for cleaner text recognition
            if upscale_small and (rgb.width < 600 or rgb.height < 200):
                scale = 2
                rgb = rgb.resize((rgb.width * scale, rgb.height * scale), Image.Resampling.LANCZOS)
            rgb = ImageOps.autocontrast(rgb, cutoff=0.5)
            return np.array(rgb)

    def extract_text(
        self,
        image_id: str,
        *,
        user_id: str,
        preprocess: bool = True,
    ) -> OCRResult:
        """Run local RapidOCR on an owned image and return reading-order text and regions."""
        record, raw_bytes = self.store.read_bytes(image_id, user_id=user_id)
        engine = self._get_engine()

        arr = (
            self._preprocess_for_ocr(raw_bytes)
            if preprocess
            else np.array(Image.open(io.BytesIO(raw_bytes)).convert("RGB"))
        )
        raw_results, _ = engine(arr)

        regions: list[OCRTextRegion] = []
        if raw_results:
            # Sort by top-y then left-x to preserve natural reading order
            def _sort_key(item: Any) -> tuple[float, float]:
                box = item[0]
                ys = [pt[1] for pt in box]
                xs = [pt[0] for pt in box]
                return (round(min(ys) / 12.0), min(xs))

            sorted_items = sorted(raw_results, key=_sort_key)
            for box, text, conf in sorted_items:
                c = float(conf)
                uncertain = c < self.CONFIDENCE_THRESHOLD
                regions.append(
                    OCRTextRegion(
                        text=str(text),
                        confidence=c,
                        bbox=[[float(pt[0]), float(pt[1])] for pt in box],
                        uncertain=uncertain,
                    )
                )

        uncertain_count = sum(1 for r in regions if r.uncertain)
        avg_conf = sum(r.confidence for r in regions) / len(regions) if regions else 0.0
        lines = [
            f"{r.text} [uncertain]" if r.uncertain else r.text
            for r in regions
        ]
        notes: list[str] = []
        if record.frame_count > 1:
            notes.append(f"Animated image ({record.frame_count} frames): OCR ran on frame 1.")
        if not regions:
            notes.append("No readable text detected in the image.")
        elif uncertain_count > 0:
            notes.append(
                f"{uncertain_count} region(s) had confidence below {self.CONFIDENCE_THRESHOLD} and are marked [uncertain]."
            )

        return OCRResult(
            image_id=image_id,
            engine="rapidocr_onnxruntime",
            extracted_text="\n".join(lines),
            regions=regions,
            uncertain_regions=uncertain_count,
            average_confidence=avg_conf,
            notes=notes,
        )


ocr_service = OCRService()

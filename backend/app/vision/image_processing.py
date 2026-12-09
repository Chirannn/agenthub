"""Deterministic Image Processing Service powered by Pillow."""

from dataclasses import dataclass, field
import io
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app.vision.storage import ALLOWED_IMAGE_FORMATS, ImageValidationError, SecureImageStore, StoredImageRecord, image_store


@dataclass(slots=True)
class ImageTransformResult:
    """Result of a deterministic image transformation."""

    operation: str
    source_image_id: str
    output_record: StoredImageRecord
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "source_image_id": self.source_image_id,
            "output_image": self.output_record.to_public_dict(),
            "details": self.details,
        }


class ImageProcessingService:
    """Performs deterministic image transformations and metadata extraction without wasting LLM calls."""

    def __init__(self, store: SecureImageStore | None = None) -> None:
        self.store = store or image_store

    def inspect_metadata(self, image_id: str, *, user_id: str) -> dict[str, Any]:
        """Extract dimensions, format, mode, frame count, and safe EXIF tags."""
        record, raw_bytes = self.store.read_bytes(image_id, user_id=user_id)
        with Image.open(io.BytesIO(raw_bytes)) as img:
            exif_summary: dict[str, str] = {}
            try:
                exif = img.getexif()
                if exif:
                    for tag_id, val in list(exif.items())[:20]:
                        exif_summary[str(tag_id)] = str(val)[:120]
            except Exception:
                pass
            return {
                **record.to_public_dict(),
                "mode": img.mode,
                "bands": list(img.getbands()),
                "is_animated": getattr(img, "is_animated", False),
                "exif_tag_count": len(exif_summary),
                "exif_sample": exif_summary,
            }

    @staticmethod
    def _encode_image(img: Image.Image, target_format: str, *, quality: int = 90) -> bytes:
        fmt = target_format.upper()
        if fmt == "JPG":
            fmt = "JPEG"
        if fmt not in ALLOWED_IMAGE_FORMATS:
            raise ImageValidationError(f"Unsupported target format '{target_format}'.")

        out = img
        if fmt in ("JPEG", "BMP") and out.mode in ("RGBA", "LA", "P"):
            out = out.convert("RGB")
        buf = io.BytesIO()
        save_kwargs: dict[str, Any] = {}
        if fmt in ("JPEG", "WEBP"):
            save_kwargs["quality"] = max(10, min(100, int(quality)))
        if fmt == "PNG":
            save_kwargs["optimize"] = True
        out.save(buf, format=fmt, **save_kwargs)
        return buf.getvalue()

    def _save_transformed(
        self,
        img: Image.Image,
        *,
        source: StoredImageRecord,
        user_id: str,
        operation: str,
        target_format: str | None = None,
        quality: int = 90,
        details: dict[str, Any] | None = None,
    ) -> ImageTransformResult:
        fmt = (target_format or source.format).upper()
        if fmt == "JPG":
            fmt = "JPEG"
        raw_out = self._encode_image(img, fmt, quality=quality)
        ext = "jpg" if fmt == "JPEG" else fmt.lower()
        stem = Path(source.filename).stem
        out_name = f"{stem}_{operation}.{ext}"
        out_record = self.store.save_image(
            raw_out,
            user_id=user_id,
            filename=out_name,
            conversation_id=source.conversation_id,
            is_processed_output=True,
            parent_image_id=source.image_id,
        )
        return ImageTransformResult(
            operation=operation,
            source_image_id=source.image_id,
            output_record=out_record,
            details=details or {},
        )

    def process(
        self,
        image_id: str,
        *,
        user_id: str,
        operation: str,
        params: dict[str, Any] | None = None,
    ) -> ImageTransformResult:
        """Apply a deterministic image processing operation and store the output file."""
        op = operation.lower().strip()
        p = params or {}
        record, raw_bytes = self.store.read_bytes(image_id, user_id=user_id)

        with Image.open(io.BytesIO(raw_bytes)) as src_img:
            # Handle animated GIFs by taking first frame safely
            if getattr(src_img, "n_frames", 1) > 1:
                src_img.seek(0)
            img = src_img.copy()

        if op == "resize":
            width = int(p.get("width") or img.width)
            height = int(p.get("height") or img.height)
            if width <= 0 or height <= 0 or width > 8192 or height > 8192:
                raise ImageValidationError("Resize width and height must be between 1 and 8192.")
            keep_aspect = bool(p.get("keep_aspect", False))
            if keep_aspect:
                img.thumbnail((width, height), Image.Resampling.LANCZOS)
            else:
                img = img.resize((width, height), Image.Resampling.LANCZOS)
            return self._save_transformed(
                img,
                source=record,
                user_id=user_id,
                operation="resize",
                target_format=p.get("format"),
                details={"width": img.width, "height": img.height, "keep_aspect": keep_aspect},
            )

        if op == "thumbnail":
            max_size = int(p.get("max_size", 256))
            max_size = max(16, min(2048, max_size))
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            return self._save_transformed(
                img,
                source=record,
                user_id=user_id,
                operation="thumbnail",
                target_format=p.get("format"),
                details={"width": img.width, "height": img.height},
            )

        if op == "crop":
            left = max(0, int(p.get("left", 0)))
            top = max(0, int(p.get("top", 0)))
            right = min(img.width, int(p.get("right", img.width)))
            bottom = min(img.height, int(p.get("bottom", img.height)))
            if right <= left or bottom <= top:
                raise ImageValidationError("Invalid crop coordinates: right > left and bottom > top required.")
            img = img.crop((left, top, right, bottom))
            return self._save_transformed(
                img,
                source=record,
                user_id=user_id,
                operation="crop",
                details={"box": [left, top, right, bottom], "width": img.width, "height": img.height},
            )

        if op == "rotate":
            angle = float(p.get("angle", 90))
            expand = bool(p.get("expand", True))
            img = img.rotate(angle, expand=expand, resample=Image.Resampling.BICUBIC)
            return self._save_transformed(
                img,
                source=record,
                user_id=user_id,
                operation="rotate",
                details={"angle": angle, "width": img.width, "height": img.height},
            )

        if op == "flip":
            direction = str(p.get("direction", "horizontal")).lower()
            if direction == "vertical":
                img = ImageOps.flip(img)
            else:
                img = ImageOps.mirror(img)
            return self._save_transformed(
                img,
                source=record,
                user_id=user_id,
                operation=f"flip_{direction}",
                details={"direction": direction},
            )

        if op in ("compress", "convert"):
            target_fmt = str(p.get("format") or ("JPEG" if op == "compress" else "WEBP")).upper()
            quality = int(p.get("quality", 75 if op == "compress" else 90))
            return self._save_transformed(
                img,
                source=record,
                user_id=user_id,
                operation=op,
                target_format=target_fmt,
                quality=quality,
                details={"format": target_fmt, "quality": quality},
            )

        if op == "grayscale":
            img = ImageOps.grayscale(img)
            return self._save_transformed(img, source=record, user_id=user_id, operation="grayscale")

        if op == "brightness":
            factor = max(0.1, min(3.0, float(p.get("factor", 1.2))))
            img = ImageEnhance.Brightness(img).enhance(factor)
            return self._save_transformed(
                img, source=record, user_id=user_id, operation="brightness", details={"factor": factor}
            )

        if op == "contrast":
            factor = max(0.1, min(3.0, float(p.get("factor", 1.25))))
            img = ImageEnhance.Contrast(img).enhance(factor)
            return self._save_transformed(
                img, source=record, user_id=user_id, operation="contrast", details={"factor": factor}
            )

        if op == "sharpness":
            factor = max(0.0, min(3.0, float(p.get("factor", 1.5))))
            img = ImageEnhance.Sharpness(img).enhance(factor)
            return self._save_transformed(
                img, source=record, user_id=user_id, operation="sharpness", details={"factor": factor}
            )

        if op == "denoise":
            size = int(p.get("kernel_size", 3))
            if size not in (3, 5):
                size = 3
            img = img.filter(ImageFilter.MedianFilter(size=size))
            return self._save_transformed(
                img, source=record, user_id=user_id, operation="denoise", details={"kernel_size": size}
            )

        if op in ("enhance", "auto_enhance"):
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img = ImageOps.autocontrast(img, cutoff=1)
            img = ImageEnhance.Sharpness(img).enhance(1.2)
            return self._save_transformed(img, source=record, user_id=user_id, operation="enhance")

        raise ImageValidationError(
            f"Unsupported image processing operation '{operation}'. "
            "Supported: resize, thumbnail, crop, rotate, flip, compress, convert, grayscale, "
            "brightness, contrast, sharpness, denoise, enhance."
        )


image_processing_service = ImageProcessingService()

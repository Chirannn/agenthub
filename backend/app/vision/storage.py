"""Secure, user-isolated image attachment storage with magic-byte & dimension validation."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from PIL import Image, UnidentifiedImageError

from app.core.exceptions import AgentHubError

# Prevent decompression bomb attacks
Image.MAX_IMAGE_PIXELS = 67_108_864  # 8192 x 8192

ALLOWED_IMAGE_FORMATS: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "BMP": "image/bmp",
}

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_IMAGE_WIDTH = 8192
MAX_IMAGE_HEIGHT = 8192


class ImageValidationError(AgentHubError):
    """Raised when an uploaded image fails format, size, dimension, or decoding checks."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message, code="INVALID_IMAGE", status_code=status_code)


@dataclass(slots=True)
class StoredImageRecord:
    """Metadata for an authorized, validated image stored on disk."""

    image_id: str
    user_id: str
    filename: str
    mime_type: str
    format: str
    width: int
    height: int
    size_bytes: int
    frame_count: int
    file_path: str
    conversation_id: str | None = None
    is_processed_output: bool = False
    parent_image_id: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "image_id": self.image_id,
            "filename": self.filename,
            "mime_type": self.mime_type,
            "format": self.format,
            "width": self.width,
            "height": self.height,
            "size_bytes": self.size_bytes,
            "frame_count": self.frame_count,
            "conversation_id": self.conversation_id,
            "is_processed_output": self.is_processed_output,
            "parent_image_id": self.parent_image_id,
            "created_at": self.created_at,
        }


def _safe_filename(name: str) -> str:
    base = Path(name or "image.png").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned[:120] or "image.png"


def _safe_user_dir_name(user_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", user_id or "anonymous")[:64]


class SecureImageStore:
    """Manages validated, user-scoped image uploads and processed outputs."""

    def __init__(self, base_dir: Path | None = None) -> None:
        default_dir = Path(__file__).resolve().parents[3] / "data" / "attachments"
        self.base_dir = Path(os.environ.get("AGENTHUB_ATTACHMENT_DIR", str(base_dir or default_dir)))
        self._records: dict[str, StoredImageRecord] = {}

    def clear(self) -> None:
        """Clear in-memory index (used in tests)."""
        self._records.clear()

    def validate_and_decode(
        self,
        raw_bytes: bytes,
        *,
        claimed_mime_type: str | None = None,
    ) -> tuple[str, str, int, int, int]:
        """Verify image bytes using Pillow magic-header & full decode; never trust extension."""
        if not raw_bytes:
            raise ImageValidationError("Uploaded image file is empty.")
        if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
            raise ImageValidationError(
                f"Image exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
                status_code=413,
            )

        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.verify()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                fmt = (img.format or "").upper()
                if fmt not in ALLOWED_IMAGE_FORMATS:
                    raise ImageValidationError(
                        f"Unsupported image format '{fmt or 'unknown'}'. Allowed: JPEG, PNG, WEBP, GIF, BMP."
                    )
                width, height = img.size
                if width <= 0 or height <= 0:
                    raise ImageValidationError("Image has invalid zero dimensions.")
                if width > MAX_IMAGE_WIDTH or height > MAX_IMAGE_HEIGHT:
                    raise ImageValidationError(
                        f"Image dimensions ({width}x{height}) exceed maximum {MAX_IMAGE_WIDTH}x{MAX_IMAGE_HEIGHT}."
                    )
                frame_count = getattr(img, "n_frames", 1)
                # Force full pixel decode to catch truncated/corrupted payloads
                img.load()
        except ImageValidationError:
            raise
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ImageValidationError(f"Failed to safely decode image: {exc}") from exc

        actual_mime = ALLOWED_IMAGE_FORMATS[fmt]
        if claimed_mime_type:
            claimed = claimed_mime_type.lower().split(";")[0].strip()
            if claimed and claimed.startswith("image/") and claimed != actual_mime:
                # Allow image/jpg alias for JPEG
                if not (claimed == "image/jpg" and actual_mime == "image/jpeg"):
                    raise ImageValidationError(
                        f"MIME type mismatch: claimed '{claimed}' but actual image is '{actual_mime}'."
                    )
        return fmt, actual_mime, width, height, int(frame_count)

    def save_image(
        self,
        raw_bytes: bytes,
        *,
        user_id: str,
        filename: str = "image.png",
        claimed_mime_type: str | None = None,
        conversation_id: str | None = None,
        is_processed_output: bool = False,
        parent_image_id: str | None = None,
    ) -> StoredImageRecord:
        """Validate, safely decode, and store an image under the user's isolated folder."""
        fmt, mime_type, width, height, frame_count = self.validate_and_decode(
            raw_bytes,
            claimed_mime_type=claimed_mime_type,
        )
        image_id = str(uuid4())
        ext = "jpg" if fmt == "JPEG" else fmt.lower()
        user_dir = self.base_dir / _safe_user_dir_name(user_id)
        user_dir.mkdir(parents=True, exist_ok=True)
        dest_path = user_dir / f"{image_id}.{ext}"
        dest_path.write_bytes(raw_bytes)

        record = StoredImageRecord(
            image_id=image_id,
            user_id=str(user_id),
            filename=_safe_filename(filename),
            mime_type=mime_type,
            format=fmt,
            width=width,
            height=height,
            size_bytes=len(raw_bytes),
            frame_count=frame_count,
            file_path=str(dest_path),
            conversation_id=conversation_id,
            is_processed_output=is_processed_output,
            parent_image_id=parent_image_id,
        )
        self._records[image_id] = record
        return record

    def get_record(self, image_id: str, *, user_id: str) -> StoredImageRecord:
        """Return an owned image record or raise authorization/not-found error."""
        record = self._records.get(image_id)
        if record is None:
            raise ImageValidationError(f"Image '{image_id}' not found.", status_code=404)
        if str(record.user_id) != str(user_id):
            raise ImageValidationError("You do not have permission to access this image.", status_code=403)
        return record

    def read_bytes(self, image_id: str, *, user_id: str) -> tuple[StoredImageRecord, bytes]:
        """Read owned image bytes from disk."""
        record = self.get_record(image_id, user_id=user_id)
        path = Path(record.file_path)
        if not path.exists():
            raise ImageValidationError(f"Image file for '{image_id}' is missing.", status_code=404)
        return record, path.read_bytes()

    def delete_image(self, image_id: str, *, user_id: str) -> bool:
        """Securely delete an owned image from disk and index."""
        record = self.get_record(image_id, user_id=user_id)
        path = Path(record.file_path)
        if path.exists():
            path.unlink()
        self._records.pop(image_id, None)
        return True

    def list_user_images(
        self,
        *,
        user_id: str,
        conversation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """List images owned by a user, optionally filtered by conversation."""
        items = [
            rec.to_public_dict()
            for rec in self._records.values()
            if str(rec.user_id) == str(user_id)
            and (conversation_id is None or rec.conversation_id == conversation_id)
        ]
        items.sort(key=lambda x: x["created_at"], reverse=True)
        return items


image_store = SecureImageStore()

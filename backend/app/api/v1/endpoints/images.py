"""Authenticated Image Upload, Processing, OCR, Vision Analysis & Comparison endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_optional_current_user
from app.database.session import get_db_session
from app.integrations.ai.exceptions import AllProvidersFailedError, ProviderConfigurationError
from app.nlp.context import conversation_context_service
from app.vision.image_processing import image_processing_service
from app.vision.ocr import ocr_service
from app.vision.storage import ImageValidationError, image_store
from app.vision.understanding import vision_service

router = APIRouter(prefix="/images", tags=["Vision & Image Processing"])


class ImageProcessRequest(BaseModel):
    operation: str = Field(min_length=2, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


class ImageAnalyzeRequest(BaseModel):
    prompt: str = Field(default="Describe everything you can identify in this image.", min_length=1, max_length=20_000)
    task_type: str = Field(default="general_vision", max_length=64)
    provider: str | None = None
    model: str | None = None


class ImageCompareRequest(BaseModel):
    image_ids: list[str] = Field(min_length=2, max_length=6)
    prompt: str | None = Field(default=None, max_length=20_000)
    provider: str | None = None
    model: str | None = None


@router.post("/upload", status_code=status.HTTP_201_CREATED, summary="Upload and validate an image")
async def upload_image(
    file: UploadFile = File(...),
    conversation_id: str | None = Form(default=None),
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Validate MIME type, magic bytes, dimensions, and store an owned image."""
    user_id = (str(current_user.id) if current_user else "guest")
    raw_bytes = await file.read()
    try:
        record = image_store.save_image(
            raw_bytes,
            user_id=user_id,
            filename=file.filename or "upload.png",
            claimed_mime_type=file.content_type,
            conversation_id=conversation_id,
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if conversation_id:
        conversation_context_service.bind_images(conversation_id, [record.image_id])

    return {
        **record.to_public_dict(),
        "download_url": f"/api/v1/images/{record.image_id}/download",
    }


@router.get("", summary="List user's uploaded and processed images")
async def list_images(
    conversation_id: str | None = Query(default=None),
    current_user=Depends(get_optional_current_user),
) -> list[dict[str, Any]]:
    """Return metadata for images owned by the authenticated user."""
    items = image_store.list_user_images(user_id=(str(current_user.id) if current_user else "guest"), conversation_id=conversation_id)
    return [
        {**item, "download_url": f"/api/v1/images/{item['image_id']}/download"}
        for item in items
    ]


@router.get("/{image_id}/metadata", summary="Inspect image dimensions, format, and EXIF summary")
async def get_image_metadata(
    image_id: str,
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    try:
        return image_processing_service.inspect_metadata(image_id, user_id=(str(current_user.id) if current_user else "guest"))
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{image_id}/download", summary="Download an owned uploaded or processed image")
async def download_image(
    image_id: str,
    current_user=Depends(get_optional_current_user),
) -> Response:
    try:
        record, raw_bytes = image_store.read_bytes(image_id, user_id=(str(current_user.id) if current_user else "guest"))
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return Response(
        content=raw_bytes,
        media_type=record.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{record.filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{image_id}", summary="Delete an owned image")
async def delete_image(
    image_id: str,
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    try:
        deleted = image_store.delete_image(image_id, user_id=(str(current_user.id) if current_user else "guest"))
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"deleted": deleted, "image_id": image_id}


@router.post("/{image_id}/process", summary="Apply deterministic image transformation")
async def process_image(
    image_id: str,
    payload: ImageProcessRequest,
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Execute deterministic Pillow image processing and return downloadable output metadata."""
    try:
        result = image_processing_service.process(
            image_id,
            user_id=(str(current_user.id) if current_user else "guest"),
            operation=payload.operation,
            params=payload.params,
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    out = result.to_dict()
    out["output_image"]["download_url"] = f"/api/v1/images/{out['output_image']['image_id']}/download"
    return out


@router.post("/{image_id}/ocr", summary="Extract text from an image using OCR")
async def ocr_image(
    image_id: str,
    preprocess: bool = Query(default=True),
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Run local RapidOCR on an owned image and return reading-order text and confidence regions."""
    try:
        result = ocr_service.extract_text(
            image_id,
            user_id=(str(current_user.id) if current_user else "guest"),
            preprocess=preprocess,
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return result.to_dict()


@router.post("/{image_id}/analyze", summary="Analyze an image with a vision-capable AI model")
async def analyze_image(
    image_id: str,
    payload: ImageAnalyzeRequest,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Run real visual understanding on an owned image."""
    try:
        result = await vision_service.analyze(
            [image_id],
            payload.prompt,
            user_id=(str(current_user.id) if current_user else "guest"),
            task_type=payload.task_type,
            provider=payload.provider,
            model=payload.model,
            session=session,
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except (ProviderConfigurationError, AllProvidersFailedError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return result.to_dict()


@router.post("/compare", summary="Compare two or more owned images visually")
async def compare_images(
    payload: ImageCompareRequest,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Compare multiple owned images using a vision-capable AI model."""
    try:
        result = await vision_service.compare_images(
            payload.image_ids,
            user_id=(str(current_user.id) if current_user else "guest"),
            prompt=payload.prompt,
            provider=payload.provider,
            model=payload.model,
            session=session,
        )
    except ImageValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except (ProviderConfigurationError, AllProvidersFailedError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return result.to_dict()

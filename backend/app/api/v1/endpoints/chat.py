"""Context-aware NLP & Multimodal Chat endpoints (unary and SSE streaming)."""

import io
import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_optional_current_user
from app.database.session import get_db_session
from app.integrations.ai.exceptions import AllProvidersFailedError, ProviderConfigurationError
from app.memory.summarizer import conversation_summarizer
from app.nlp.generation import response_generation_service
from app.reasoning.universal_engine import universal_reasoning_engine

router = APIRouter(prefix="/chat", tags=["Chat & Multimodal AI"])


class ChatRequestSchema(BaseModel):
    """Validated request payload for context-aware chat and multimodal generation."""

    prompt: str = Field(min_length=1, max_length=100_000)
    conversation_id: str | None = None
    image_ids: list[str] = Field(default_factory=list, max_length=8)
    document_text: str | None = Field(default=None, max_length=100_000)
    project_key: str | None = None
    reasoning_mode: Literal["fast", "balanced", "deep"] = "balanced"
    response_style: str | None = Field(default=None, max_length=200)
    allow_memory_read: bool = True
    allow_web_search: bool = False
    allow_code_exec: bool = False
    provider: str | None = None
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)


@router.post("", summary="Send a context-aware NLP or multimodal chat message")
async def chat_complete(
    payload: ChatRequestSchema,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Process a user message with full conversation history, NLU, and multimodal support."""
    user_id = str(current_user.id) if current_user else "guest"
    conv_id = payload.conversation_id

    if not conv_id:
        created = conversation_summarizer.create_conversation(
            user_id=user_id,
            title=payload.prompt.strip()[:80] or "New Chat",
            project_key=payload.project_key,
        )
        conv_id = created["conversation_id"]
    else:
        # Verify ownership before appending
        conversation_summarizer.get_conversation(conv_id, user_id=user_id)

    conversation_summarizer.append_message(
        conv_id,
        user_id=user_id,
        role="user",
        content=payload.prompt,
    )

    try:
        result = await universal_reasoning_engine.solve(
            prompt=payload.prompt,
            user_id=user_id,
            reasoning_mode=payload.reasoning_mode,
            conversation_id=conv_id,
            image_ids=payload.image_ids,
            document_text=payload.document_text,
            project_key=payload.project_key,
            response_style=payload.response_style,
            allow_memory_read=payload.allow_memory_read,
            allow_web_search=payload.allow_web_search,
            allow_code_exec=payload.allow_code_exec,
            provider=payload.provider,
            model=payload.model,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            session=session,
        )
    except (ProviderConfigurationError, AllProvidersFailedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    conversation_summarizer.append_message(
        conv_id,
        user_id=user_id,
        role="assistant",
        content=result.content,
    )

    return {
        "conversation_id": conv_id,
        **result.to_dict(),
    }


@router.post("/stream", summary="Stream a context-aware NLP or multimodal chat response")
async def chat_stream(
    payload: ChatRequestSchema,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    """Stream SSE events for a context-aware chat or multimodal request."""
    user_id = str(current_user.id) if current_user else "guest"
    conv_id = payload.conversation_id

    if not conv_id:
        created = conversation_summarizer.create_conversation(
            user_id=user_id,
            title=payload.prompt.strip()[:80] or "New Chat",
            project_key=payload.project_key,
        )
        conv_id = created["conversation_id"]
    else:
        conversation_summarizer.get_conversation(conv_id, user_id=user_id)

    conversation_summarizer.append_message(
        conv_id,
        user_id=user_id,
        role="user",
        content=payload.prompt,
    )

    async def event_stream():
        full_parts: list[str] = []
        yield f"data: {json.dumps({'event': 'conversation', 'conversation_id': conv_id})}\n\n"
        try:
            async for evt in response_generation_service.stream_response(
                prompt=payload.prompt,
                user_id=user_id,
                conversation_id=conv_id,
                image_ids=payload.image_ids,
                project_key=payload.project_key,
                allow_memory_read=payload.allow_memory_read,
                provider=payload.provider,
                model=payload.model,
                temperature=payload.temperature if payload.temperature is not None else 0.3,
                max_tokens=payload.max_tokens if payload.max_tokens is not None else 2048,
                session=session,
            ):
                if evt.get("event") == "delta" and evt.get("delta"):
                    full_parts.append(str(evt["delta"]))
                elif evt.get("event") == "done" and evt.get("content") and not full_parts:
                    full_parts.append(str(evt["content"]))
                yield f"data: {json.dumps({**evt, 'conversation_id': conv_id})}\n\n"

            final_text = "".join(full_parts).strip()
            if final_text:
                conversation_summarizer.append_message(
                    conv_id,
                    user_id=user_id,
                    role="assistant",
                    content=final_text,
                )
        except Exception as exc:
            yield f"data: {json.dumps({'event': 'error', 'error': str(exc), 'conversation_id': conv_id})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


_FEEDBACK_LOG: list[dict[str, Any]] = []


class ChatFeedbackRequest(BaseModel):
    conversation_id: str | None = None
    helpful: bool
    reasoning_mode: str | None = None
    strategy: str | None = None
    model: str | None = None
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/extract-document", summary="Extract readable text from PDF, DOCX, XLSX, or text documents")
async def extract_document_text(
    file: UploadFile = File(...),
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Safely parse uploaded PDF, DOCX, XLSX, CSV, JSON, or plain text documents."""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded document is empty.")
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Document exceeds 10 MB limit.")

    filename = Path(file.filename or "document.txt").name
    ext = Path(filename).suffix.lower()
    extracted = ""
    page_count: int | None = None

    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            page_count = len(reader.pages)
            pages_text: list[str] = []
            for idx, page in enumerate(reader.pages[:50], start=1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    pages_text.append(f"[Page {idx}]\n{txt}")
            extracted = "\n\n".join(pages_text)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Unable to parse PDF: {exc}") from exc
    elif ext == ".docx":
        from app.tools.integrations.documents import _read_docx_bytes

        extracted = _read_docx_bytes(raw)
    elif ext == ".xlsx":
        from app.tools.integrations.documents import _read_xlsx_bytes

        wb = _read_xlsx_bytes(raw)
        extracted = json.dumps(wb, indent=2)
    else:
        extracted = raw.decode("utf-8", errors="replace")

    return {
        "filename": filename,
        "format": ext.lstrip(".") or "txt",
        "page_count": page_count,
        "char_count": len(extracted),
        "extracted_text": extracted[:60_000],
    }


@router.post("/feedback", summary="Record user feedback on an AI response for quality tracking")
async def record_chat_feedback(
    payload: ChatFeedbackRequest,
    current_user=Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Store explicit user feedback metrics without modifying production code or training on private data."""
    entry = {
        "user_id": str(current_user.id) if current_user else "guest",
        "conversation_id": payload.conversation_id,
        "helpful": payload.helpful,
        "reasoning_mode": payload.reasoning_mode,
        "strategy": payload.strategy,
        "model": payload.model,
        "comment": payload.comment,
    }
    _FEEDBACK_LOG.append(entry)
    total = len(_FEEDBACK_LOG)
    positive = sum(1 for f in _FEEDBACK_LOG if f["helpful"])
    return {
        "recorded": True,
        "total_feedback": total,
        "positive_rate": round(positive / total, 4) if total else 0.0,
    }

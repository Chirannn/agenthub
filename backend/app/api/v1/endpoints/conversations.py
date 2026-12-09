"""Authenticated Conversation & Incremental Summarization endpoints."""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.memory.schemas import (
    ConversationCreateRequest,
    ConversationMessageAppendRequest,
    ConversationSummaryResponse,
)
from app.memory.summarizer import conversation_summarizer

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("", summary="List authenticated user's conversations")
async def list_conversations(current_user=Depends(get_current_user)) -> list[dict]:
    """Return conversation sessions owned by the authenticated user."""
    return conversation_summarizer.list_conversations(user_id=str(current_user.id))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create conversation session")
async def create_conversation(
    payload: ConversationCreateRequest,
    current_user=Depends(get_current_user),
) -> dict:
    """Create a conversation session with optional initial messages."""
    return conversation_summarizer.create_conversation(
        user_id=str(current_user.id),
        title=payload.title,
        project_key=payload.project_key,
        initial_messages=payload.messages,
    )


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


@router.get("/{conversation_id}", summary="Get conversation with messages")
async def get_conversation(
    conversation_id: str,
    current_user=Depends(get_current_user),
) -> dict:
    """Return owned conversation details and messages for continuation."""
    return conversation_summarizer.get_conversation(
        conversation_id,
        user_id=str(current_user.id),
    )


@router.patch("/{conversation_id}", summary="Rename or archive conversation")
async def update_conversation(
    conversation_id: str,
    payload: ConversationUpdateRequest,
    current_user=Depends(get_current_user),
) -> dict:
    """Rename or archive an owned conversation."""
    return conversation_summarizer.update_conversation(
        conversation_id,
        user_id=str(current_user.id),
        title=payload.title,
        status=payload.status,
    )


@router.delete("/{conversation_id}", summary="Delete owned conversation")
async def delete_conversation(
    conversation_id: str,
    current_user=Depends(get_current_user),
) -> dict:
    """Permanently delete an owned conversation from runtime history."""
    deleted = conversation_summarizer.delete_conversation(
        conversation_id,
        user_id=str(current_user.id),
    )
    return {"deleted": deleted, "conversation_id": conversation_id}


@router.post("/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def append_conversation_message(
    conversation_id: str,
    payload: ConversationMessageAppendRequest,
    current_user=Depends(get_current_user),
) -> dict:
    """Append a message to an owned conversation."""
    return conversation_summarizer.append_message(
        conversation_id,
        user_id=str(current_user.id),
        role=payload.role,
        content=payload.content,
    )


@router.get("/{conversation_id}/summary", response_model=ConversationSummaryResponse)
async def get_conversation_summary(
    conversation_id: str,
    current_user=Depends(get_current_user),
) -> ConversationSummaryResponse:
    """Retrieve the current incremental summary, decisions, and constraints."""
    summary = conversation_summarizer.get_summary(
        conversation_id,
        user_id=str(current_user.id),
    )
    return ConversationSummaryResponse(**summary)


@router.post("/{conversation_id}/summarize", response_model=ConversationSummaryResponse)
async def summarize_conversation(
    conversation_id: str,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummaryResponse:
    """Incrementally generate or update the conversation summary."""
    summary = await conversation_summarizer.summarize_incremental(
        conversation_id,
        user_id=str(current_user.id),
        session=session,
    )
    return ConversationSummaryResponse(**summary)

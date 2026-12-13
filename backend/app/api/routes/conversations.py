from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentUser, require_user
from app.repositories.conversations import ConversationRepository
from app.schemas.chat import ConversationResponse, ConversationSummary, MessageResponse


router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationSummary])
def list_conversations(
    offset: int = 0,
    limit: int = 50,
    session: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_user),
) -> list[ConversationSummary]:
    if offset < 0 or not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="offset must be non-negative and limit must be 1..100.")
    return [ConversationSummary.model_validate(item, from_attributes=True) for item in ConversationRepository(session).list(current_user.user_id, offset, limit)]


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: str,
    session: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_user),
) -> ConversationResponse:
    item = ConversationRepository(session).detail(conversation_id, current_user.user_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return ConversationResponse(
        conversation_id=item.conversation_id,
        title=item.title,
        created_at=item.created_at,
        updated_at=item.updated_at,
        messages=[
            MessageResponse(
                message_id=message.message_id,
                role=message.role,
                content=message.content,
                created_at=message.created_at,
                metadata=message.message_metadata,
            )
            for message in sorted(item.messages, key=lambda message: message.created_at)
        ],
    )

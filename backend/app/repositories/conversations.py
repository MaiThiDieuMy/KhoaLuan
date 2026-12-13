from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Conversation, Message


class ConversationRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_or_create(self, conversation_id: str | None, title: str, user_id: str | None = None) -> Conversation:
        if conversation_id:
            conversation = self.session.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user_id:
                raise LookupError("Conversation not found")
            return conversation
        conversation = Conversation(title=title[:200], user_id=user_id)
        self.session.add(conversation)
        self.session.flush()
        return conversation

    def add_message(self, conversation: Conversation, role: str, content: str, metadata: dict | None = None) -> Message:
        message = Message(conversation_id=conversation.conversation_id, role=role, content=content, message_metadata=metadata or {})
        conversation.updated_at = datetime.now(timezone.utc)
        self.session.add(message)
        self.session.flush()
        return message

    def list(self, user_id: str, offset: int, limit: int) -> list[Conversation]:
        return list(
            self.session.scalars(
                select(Conversation)
                .where(Conversation.user_id == user_id)
                .order_by(Conversation.updated_at.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )

    def detail(self, conversation_id: str, user_id: str) -> Conversation | None:
        return self.session.scalar(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.conversation_id == conversation_id, Conversation.user_id == user_id)
        )

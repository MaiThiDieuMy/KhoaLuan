from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document


class DocumentRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, document_id: str) -> Document | None:
        return self.session.get(Document, document_id)

    def list(self, offset: int, limit: int) -> tuple[list[Document], int]:
        query = select(Document).order_by(Document.downloaded_at.desc())
        items = list(self.session.scalars(query.offset(offset).limit(limit)).all())
        return items, int(self.session.scalar(select(func.count()).select_from(Document)) or 0)

    def list_advisory_ready(self, offset: int, limit: int) -> tuple[list[Document], int]:
        """Return only sources that are eligible for customer-facing advice."""
        conditions = (Document.retrieval_scope == "advisory", Document.status == "ready")
        query = select(Document).where(*conditions).order_by(Document.downloaded_at.desc())
        items = list(self.session.scalars(query.offset(offset).limit(limit)).all())
        total = self.session.scalar(select(func.count()).select_from(Document).where(*conditions))
        return items, int(total or 0)

    def get_advisory_ready(self, document_id: str) -> Document | None:
        return self.session.scalar(
            select(Document).where(
                Document.document_id == document_id,
                Document.retrieval_scope == "advisory",
                Document.status == "ready",
            )
        )

    def duplicate_by_hash(self, content_hash: str, exclude_id: str | None = None) -> Document | None:
        query = select(Document).where(Document.content_hash == content_hash, Document.status == "ready")
        if exclude_id:
            query = query.where(Document.document_id != exclude_id)
        return self.session.scalar(query)

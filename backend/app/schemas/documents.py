from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import APIModel


class DocumentResponse(APIModel):
    document_id: str
    title: str
    source_org: str | None
    source_url: str | None
    published_date: str | None
    downloaded_at: datetime
    status: str
    version: int
    crop_tags: list[str]
    knowledge_group: str | None
    geography: str | None
    retrieval_scope: str
    source_metadata: dict
    ingestion_error: str | None = None


class DocumentListResponse(APIModel):
    items: list[DocumentResponse]
    total: int


class DocumentUploadResponse(APIModel):
    document_id: str
    status: str
    message: str

from __future__ import annotations

from hashlib import sha256
import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_admin
from app.models import Document
from app.repositories.documents import DocumentRepository
from app.schemas.documents import DocumentListResponse, DocumentResponse, DocumentUploadResponse
from app.services.object_store import ObjectStore, ObjectStoreError


router = APIRouter(prefix="/documents", tags=["documents"])
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".html", ".htm"}
VALID_CROPS = {"cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"}
VALID_GROUPS = {"ho_so_cay", "sinh_thai", "nuoc_tuoi", "dinh_duong", "sau_benh_ipm", "thuoc_bvtv_phap_ly"}


def _response(document: Document) -> DocumentResponse:
    return DocumentResponse(
        document_id=document.document_id,
        title=document.title,
        source_org=document.source_org,
        source_url=document.source_url,
        published_date=document.published_date,
        downloaded_at=document.downloaded_at,
        status=document.status,
        version=document.version,
        crop_tags=document.crop_tags,
        knowledge_group=document.knowledge_group,
        geography=document.geography,
        retrieval_scope=document.retrieval_scope,
        source_metadata=document.source_metadata,
        ingestion_error=document.ingestion_error,
    )


@router.post("", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_admin)])
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=500),
    source_org: str | None = Form(default=None, max_length=255),
    source_url: str | None = Form(default=None, max_length=2048),
    published_date: str | None = Form(default=None, max_length=32),
    crop_tags: str = Form(default=""),
    knowledge_group: str | None = Form(default=None),
    geography: str | None = Form(default="Vietnam / Binh Dinh cu (Gia Lai hien nay)"),
    replace_document_id: str | None = Form(default=None),
    session: Session = Depends(get_db),
) -> DocumentUploadResponse:
    if not get_settings().rag_v1_writes_enabled:
        raise HTTPException(
            status_code=409,
            detail="Legacy RAG V1 is frozen for preservation. Register new V2 candidates through the V2 review workflow.",
        )
    extension = Path(file.filename or "").suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Only PDF, DOCX, TXT and HTML documents are accepted.")
    tags = [item.strip() for item in crop_tags.split(",") if item.strip()]
    if unknown := set(tags) - VALID_CROPS:
        raise HTTPException(status_code=422, detail=f"Unknown crop tags: {sorted(unknown)}")
    if knowledge_group and knowledge_group not in VALID_GROUPS:
        raise HTTPException(status_code=422, detail="Unknown knowledge group.")
    content = await file.read()
    settings = get_settings()
    if not content:
        raise HTTPException(status_code=422, detail="Document upload is empty.")
    if len(content) > settings.upload_max_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Document upload exceeds configured size limit.")
    content_hash = sha256(content).hexdigest()
    document = DocumentRepository(session).get(replace_document_id) if replace_document_id else None
    if replace_document_id and document is None:
        raise HTTPException(status_code=404, detail="Document selected for replacement was not found.")
    if document is None:
        document = Document(
            title=title.strip(),
            source_org=source_org.strip() if source_org else None,
            source_url=source_url.strip() if source_url else None,
            published_date=published_date.strip() if published_date else None,
            object_path=f"documents/{content_hash}/source{extension}",
            content_hash=content_hash,
            status="queued",
            crop_tags=tags,
            knowledge_group=knowledge_group,
            geography=geography,
        )
    else:
        document.version += 1
        document.title = title.strip()
        document.source_org = source_org.strip() if source_org else None
        document.source_url = source_url.strip() if source_url else None
        document.published_date = published_date.strip() if published_date else None
        document.object_path = f"documents/{document.document_id}/v{document.version}/source{extension}"
        document.content_hash = content_hash
        document.status = "queued"
        document.crop_tags = tags
        document.knowledge_group = knowledge_group
        document.geography = geography
        document.ingestion_error = None
    try:
        ObjectStore().put_bytes(document.object_path, content, file.content_type)
    except ObjectStoreError as error:
        raise HTTPException(status_code=503, detail="Document file storage is unavailable.") from error
    session.add(document)
    session.commit()
    return DocumentUploadResponse(
        document_id=document.document_id,
        status=document.status,
        message="Đã xếp hàng. Chạy knowledge ingestion riêng để parse, embedding và lập chỉ mục.",
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(offset: int = 0, limit: int = 50, session: Session = Depends(get_db)) -> DocumentListResponse:
    if offset < 0 or not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="offset must be non-negative and limit must be 1..100.")
    items, total = DocumentRepository(session).list_advisory_ready(offset, limit)
    return DocumentListResponse(items=[_response(item) for item in items], total=total)


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(document_id: str, session: Session = Depends(get_db)) -> DocumentResponse:
    document = DocumentRepository(session).get_advisory_ready(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return _response(document)


@router.get("/{document_id}/source")
def get_document_source(document_id: str, session: Session = Depends(get_db)) -> Response:
    """Serve one advisory-ready original document through FastAPI, never a storage URL."""
    document = DocumentRepository(session).get_advisory_ready(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        content = ObjectStore().get_bytes(document.object_path)
    except ObjectStoreError as error:
        raise HTTPException(status_code=503, detail="Original document is temporarily unavailable.") from error
    media_type = mimetypes.guess_type(document.object_path)[0] or "application/octet-stream"
    # Original crawl/uploaded HTML is untrusted content. It may be opened from
    # a citation, but must not execute in the application's origin.
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )

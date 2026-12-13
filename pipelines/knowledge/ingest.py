from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.config import get_settings
from app.models import Document
from app.repositories.documents import DocumentRepository
from app.services.object_store import ObjectStore
from app.services.rag.retrieval import KnowledgeRetriever, is_substantive_advisory_text, strip_navigation_chrome


class ExtractionError(ValueError):
    pass


class NeedsOCRError(ExtractionError):
    pass


class LegacyWriteBlockedError(RuntimeError):
    """Raised before a preserved V1 corpus mutation is attempted."""


def require_v1_writes_enabled(operation: str) -> None:
    if not get_settings().rag_v1_writes_enabled:
        raise LegacyWriteBlockedError(
            f"V1 write freeze is active; refusing {operation}. Set RAG_V1_WRITES_ENABLED=true only for an explicitly approved legacy operation."
        )


@dataclass(frozen=True)
class TextPart:
    text: str
    page_or_section: str


def _clean(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def extract_parts(content: bytes, filename: str) -> list[TextPart]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        try:
            import fitz
        except ImportError as error:  # pragma: no cover
            raise ExtractionError("PyMuPDF is not installed.") from error
        try:
            pdf = fitz.open(stream=content, filetype="pdf")
            parts = [TextPart(_clean(page.get_text("text")), f"trang {index + 1}") for index, page in enumerate(pdf)]
        except Exception as error:
            raise ExtractionError("Không thể đọc PDF.") from error
        if not any(part.text for part in parts):
            raise NeedsOCRError("PDF không có text có thể trích xuất; cần OCR trước khi ingest.")
        return [part for part in parts if part.text]
    if suffix == ".docx":
        try:
            from docx import Document as WordDocument
            document = WordDocument(__import__("io").BytesIO(content))
        except Exception as error:
            raise ExtractionError("Không thể đọc DOCX.") from error
        text = _clean("\n".join(paragraph.text for paragraph in document.paragraphs))
        if not text:
            raise NeedsOCRError("DOCX không có nội dung text có thể trích xuất.")
        return [TextPart(text, "nội dung tài liệu")]
    if suffix in {".html", ".htm"}:
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(content, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            text = _clean(soup.get_text("\n"))
        except Exception as error:
            raise ExtractionError("Không thể đọc HTML.") from error
        if not text:
            raise ExtractionError("HTML không có nội dung text.")
        return [TextPart(text, "HTML")]
    if suffix == ".txt":
        text = _clean(content.decode("utf-8", errors="replace"))
        if not text:
            raise ExtractionError("TXT không có nội dung text.")
        return [TextPart(text, "văn bản")]
    if suffix == ".xml":
        # Public JATS full text, e.g. Europe PMC. ElementTree never resolves
        # external DTDs; entity declarations are rejected before parsing.
        from xml.etree import ElementTree
        if len(content) > 25 * 1024 * 1024 or re.search(br"<!ENTITY\b", content, re.IGNORECASE):
            raise ExtractionError("XML entity declarations or oversized documents are not accepted.")
        try:
            root = ElementTree.fromstring(content)
            text = _clean(" ".join(root.itertext()))
        except ElementTree.ParseError as error:
            raise ExtractionError("Không thể đọc XML.") from error
        if not text:
            raise ExtractionError("XML không có nội dung text.")
        return [TextPart(text, "XML/JATS")]
    raise ExtractionError("Định dạng tài liệu chưa được hỗ trợ.")


def chunk_parts(parts: list[TextPart], size: int = 1000, overlap: int = 150) -> list[TextPart]:
    chunks: list[TextPart] = []
    for part in parts:
        sanitized = strip_navigation_chrome(part.text)
        start = 0
        while start < len(sanitized):
            end = min(len(sanitized), start + size)
            if end < len(sanitized):
                boundary = sanitized.rfind(" ", start + size - 200, end)
                if boundary > start:
                    end = boundary
            chunk = sanitized[start:end].strip()
            # Keep the original source artifact, but do not embed page chrome
            # such as a timeout/login panel as agricultural advice.
            if chunk and is_substantive_advisory_text(chunk):
                chunks.append(TextPart(chunk, part.page_or_section))
            if end == len(sanitized):
                break
            start = max(end - overlap, start + 1)
    return chunks


class KnowledgeIngestionPipeline:
    """Explicit ingestion worker. It does not run during query retrieval."""

    def __init__(self) -> None:
        self.store = ObjectStore()
        self.retriever = KnowledgeRetriever()

    def ingest_document(self, session: Session, document_id: str) -> Document:
        require_v1_writes_enabled("legacy document ingest")
        document = session.get(Document, document_id)
        if document is None:
            raise ExtractionError("Document not found.")
        document.status = "processing"
        document.ingestion_error = None
        session.commit()
        try:
            # Imported crawls retain the untouched downloaded file in
            # ``object_path``.  Their locally validated clean text is a
            # separate source artifact and is the only input to chunking.
            ingestion_path = document.ingest_text_path or document.object_path
            content = self.store.get_bytes(ingestion_path)
            content_hash = hashlib.sha256(content).hexdigest()
            duplicate = DocumentRepository(session).duplicate_by_hash(content_hash, exclude_id=document.document_id)
            if duplicate:
                document.status = "duplicate"
                document.ingestion_error = f"Same content is already active as document {duplicate.document_id}."
                session.commit()
                return document
            parts = extract_parts(content, ingestion_path)
            chunks = chunk_parts(parts)
            if not chunks:
                raise ExtractionError("Không tạo được chunk từ tài liệu.")
            document.content_hash = content_hash
            clean_text = "\n\n".join(f"[{part.page_or_section}]\n{part.text}" for part in parts)
            document.clean_text_path = f"documents/{document.document_id}/v{document.version}/clean.txt"
            self.store.put_bytes(document.clean_text_path, clean_text.encode("utf-8"), "text/plain; charset=utf-8")
            vector_count = self._upsert_chunks(document, chunks)
            metadata = dict(document.source_metadata or {})
            # This is an audit marker, not a retrieval filter.  It lets the
            # read-only verifier distinguish a completed vector replacement
            # from a document left processing/failed between external writes.
            metadata["active_vector_version"] = document.version
            metadata["active_vector_count"] = vector_count
            document.source_metadata = metadata
            document.status = "ready"
            document.ingestion_error = None
            session.commit()
            return document
        except NeedsOCRError as error:
            session.rollback()
            document = session.get(Document, document_id)
            assert document is not None
            document.status = "needs_ocr"
            document.ingestion_error = str(error)
            session.commit()
            return document
        except Exception as error:
            session.rollback()
            document = session.get(Document, document_id)
            if document:
                document.status = "failed"
                document.ingestion_error = str(error)[:4000]
                session.commit()
            raise

    def _upsert_chunks(self, document: Document, chunks: list[TextPart]) -> int:
        try:
            from qdrant_client.models import FieldCondition, Filter, MatchValue, PointStruct
        except ImportError as error:  # pragma: no cover
            raise ExtractionError("qdrant-client is not installed.") from error
        self.retriever.ensure_collection()
        # Existing vector points remain queryable until replacement vectors are written.
        vectors = self.retriever.embedder.encode_passages([part.text for part in chunks])
        points = []
        for index, (part, vector) in enumerate(zip(chunks, vectors, strict=True), start=1):
            chunk_id = str(uuid4())
            source_id = f"{document.document_id}:v{document.version}:c{index}"
            payload = {
                "source_id": source_id,
                "document_id": document.document_id,
                "chunk_id": chunk_id,
                "title": document.title,
                "source_org": document.source_org,
                "source_url": document.source_url,
                "published_date": document.published_date,
                "crop_tags": document.crop_tags,
                "knowledge_group": document.knowledge_group,
                "geography": document.geography,
                "retrieval_scope": document.retrieval_scope,
                "source_metadata": document.source_metadata,
                "page_or_section": part.page_or_section,
                "version": document.version,
                "content_hash": document.content_hash,
                "text": part.text,
                # New vectors are invisible until their complete batch has
                # reached Qdrant.  This avoids presenting a partial updated
                # document if embedding/indexing is interrupted.
                "is_active": False,
            }
            points.append(PointStruct(id=chunk_id, vector=vector, payload=payload))
        point_ids = [point.id for point in points]
        try:
            self.retriever.client.upsert(collection_name=self.retriever.collection, points=points, wait=True)
            self.retriever.client.set_payload(
                collection_name=self.retriever.collection,
                payload={"is_active": True},
                points=point_ids,
                wait=True,
            )
            if document.version > 1:
                self.retriever.client.set_payload(
                    collection_name=self.retriever.collection,
                    payload={"is_active": False},
                    points=Filter(
                        must=[
                            FieldCondition(key="document_id", match=MatchValue(value=document.document_id)),
                            FieldCondition(key="version", match=MatchValue(value=document.version - 1)),
                        ]
                    ),
                    wait=True,
                )
        except Exception:
            # Preserve the last known active version whenever possible.  If a
            # compensation call itself fails, the verifier reports the exact
            # document/vector mismatch and the document remains failed.
            try:
                self.retriever.client.set_payload(
                    collection_name=self.retriever.collection,
                    payload={"is_active": False},
                    points=point_ids,
                    wait=True,
                )
            except Exception:
                pass
            raise
        return len(points)


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse, embed and index one uploaded agricultural document.")
    parser.add_argument("--document-id", required=True)
    arguments = parser.parse_args()
    pipeline = KnowledgeIngestionPipeline()
    with SessionLocal() as session:
        document = pipeline.ingest_document(session, arguments.document_id)
    print(json.dumps({"document_id": document.document_id, "status": document.status}))


if __name__ == "__main__":
    main()

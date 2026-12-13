"""Read-only consistency check for the archive-clean PostgreSQL/Qdrant boundary.

It is deliberately separate from synchronization so an operator can verify a
run after a crash without embedding, writing objects, or changing retrieval.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Document
from pipelines.knowledge.sync_archive_clean import ARCHIVE_CLEAN_SCOPE, REMOVED_SCOPE


@dataclass(frozen=True)
class ArchiveDocumentState:
    document_id: str
    status: str
    retrieval_scope: str
    active_vector_version: int | None
    managed: bool


def is_managed(document: Document) -> bool:
    return bool((document.source_metadata or {}).get("archive_clean_sync")) or document.retrieval_scope in {
        ARCHIVE_CLEAN_SCOPE,
        REMOVED_SCOPE,
    }


def find_consistency_issues(
    documents: list[ArchiveDocumentState], vectors: list[dict[str, Any]]
) -> dict[str, list[str]]:
    """Return identifiers only; never place source text in a verification log."""
    by_id = {item.document_id: item for item in documents}
    active_by_document: dict[str, list[dict[str, Any]]] = {}
    for payload in vectors:
        if payload.get("is_active") is not True:
            continue
        document_id = str(payload.get("document_id") or "")
        if document_id:
            active_by_document.setdefault(document_id, []).append(payload)

    issues: dict[str, list[str]] = {
        "ready_without_active_vector": [],
        "active_vector_for_nonready_or_removed_document": [],
        "active_vector_version_mismatch": [],
        "active_vector_scope_mismatch": [],
        "orphan_active_vector": [],
    }
    for item in documents:
        expected = item.managed and item.status == "ready" and item.retrieval_scope == ARCHIVE_CLEAN_SCOPE
        active = active_by_document.get(item.document_id, [])
        if expected and not active:
            issues["ready_without_active_vector"].append(item.document_id)
        if not expected and active:
            issues["active_vector_for_nonready_or_removed_document"].append(item.document_id)
        for payload in active:
            if payload.get("retrieval_scope") != item.retrieval_scope:
                issues["active_vector_scope_mismatch"].append(item.document_id)
            if item.active_vector_version is not None and payload.get("version") != item.active_vector_version:
                issues["active_vector_version_mismatch"].append(item.document_id)
    for document_id in active_by_document:
        if document_id not in by_id:
            issues["orphan_active_vector"].append(document_id)
    return {key: sorted(set(value)) for key, value in issues.items() if value}


def _all_payloads() -> list[dict[str, Any]]:
    from qdrant_client import QdrantClient

    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url)
    offset: Any = None
    payloads: list[dict[str, Any]] = []
    while True:
        points, offset = client.scroll(
            collection_name=settings.qdrant_collection,
            offset=offset,
            limit=256,
            with_payload=True,
            with_vectors=False,
        )
        payloads.extend(dict(point.payload or {}) for point in points)
        if offset is None:
            return payloads


def main() -> None:
    with SessionLocal() as session:
        records = [document for document in session.scalars(select(Document)).all() if is_managed(document)]
    states = [
        ArchiveDocumentState(
            document_id=document.document_id,
            status=document.status,
            retrieval_scope=document.retrieval_scope,
            active_vector_version=(document.source_metadata or {}).get("active_vector_version"),
            managed=True,
        )
        for document in records
    ]
    payloads = _all_payloads()
    issues = find_consistency_issues(states, payloads)
    summary = {
        "status": "consistent" if not issues else "inconsistent",
        "documents_checked": len(states),
        "vectors_checked": len(payloads),
        "ready_archive_clean": sum(
            item.status == "ready" and item.retrieval_scope == ARCHIVE_CLEAN_SCOPE for item in states
        ),
        "issues": issues,
    }
    print(json.dumps(summary, ensure_ascii=False))
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

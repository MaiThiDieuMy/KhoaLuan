"""Synchronize the locally retained ``archive/clean`` corpus for chat retrieval.

This is intentionally an explicit operator command.  It never crawls, changes
the source files, or promotes unrelated database documents.  Files currently
present in the configured directory receive the ``archive_clean`` retrieval
scope, which means enabled for the current local chat configuration—not
expert-approved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Document
from app.services.object_store import ObjectStore
from app.services.rag.retrieval import strip_navigation_chrome
from pipelines.knowledge.ingest import ExtractionError, KnowledgeIngestionPipeline, extract_parts, require_v1_writes_enabled


VALID_CROPS = {"cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"}
ARCHIVE_CLEAN_SCOPE = "archive_clean"
REMOVED_SCOPE = "archive_clean_removed"
SYNC_VERSION = 1


@dataclass(frozen=True)
class CleanFile:
    path: Path
    relative_path: str
    content: bytes
    content_hash: str
    record: dict[str, Any] | None


@dataclass(frozen=True)
class ArchiveCleanScan:
    files: tuple[Path, ...]
    valid: tuple[CleanFile, ...]
    errors: tuple[dict[str, str], ...]


@dataclass(frozen=True)
class ExistingArchiveDocument:
    document_id: str
    content_hash: str
    status: str
    paths: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ArchiveCleanPlan:
    live_ids: frozenset[str]
    reused_ids: frozenset[str]
    new_hashes: frozenset[str]
    retired_ids: frozenset[str]
    queue_ids: frozenset[str]
    changed_hashes: frozenset[str]


class SyncIncompleteError(RuntimeError):
    """The run wrote only part of a requested sync and must exit non-zero."""


def _event(run_id: str, phase: str, **fields: Any) -> None:
    """Emit one terminal-friendly JSON event without secrets or document text."""
    print(json.dumps({"run_id": run_id, "phase": phase, **fields}, ensure_ascii=False), flush=True)


def scan_clean_files(clean_root: Path, manifest: dict[Path, dict[str, Any] | None]) -> ArchiveCleanScan:
    """Read and validate a clean corpus without writing any external state."""
    files = tuple(sorted(path for path in clean_root.rglob("*") if path.is_file()))
    valid: list[CleanFile] = []
    errors: list[dict[str, str]] = []
    for path in files:
        relative = str(path.relative_to(clean_root)).replace("\\", "/")
        try:
            content = path.read_bytes()
        except OSError:
            errors.append({"path": relative, "reason": "read_error"})
            continue
        if not content.strip():
            errors.append({"path": relative, "reason": "empty"})
            continue
        try:
            parts = extract_parts(content, path.name)
            if not any(strip_navigation_chrome(part.text) for part in parts):
                raise ExtractionError("No retrievable content after removing recognizable navigation chrome.")
        except Exception:
            errors.append({"path": relative, "reason": "invalid_or_noncontent"})
            continue
        valid.append(CleanFile(path, relative, content, hashlib.sha256(content).hexdigest(), manifest.get(path)))
    return ArchiveCleanScan(files=files, valid=tuple(valid), errors=tuple(errors))


def plan_archive_clean(
    scan: ArchiveCleanScan,
    existing: list[ExistingArchiveDocument],
    *,
    ingest: bool,
    reindex_existing: bool = False,
    requested_reindex_ids: set[str] | None = None,
) -> ArchiveCleanPlan:
    """Plan lifecycle changes before any database/object/vector write."""
    requested = requested_reindex_ids or set()
    existing_by_hash = {item.content_hash: item for item in existing}
    known_paths = {path for item in existing for path in item.paths}
    live_ids: set[str] = set()
    reused_ids: set[str] = set()
    new_hashes: set[str] = set()
    changed_hashes: set[str] = set()
    queue_ids: set[str] = set()
    for clean_file in scan.valid:
        item = existing_by_hash.get(clean_file.content_hash)
        if item is None:
            new_hashes.add(clean_file.content_hash)
            if clean_file.relative_path in known_paths:
                changed_hashes.add(clean_file.content_hash)
            continue
        live_ids.add(item.document_id)
        reused_ids.add(item.document_id)
        if ingest and (item.status in {"queued", "processing", "failed"} or reindex_existing or item.document_id in requested):
            queue_ids.add(item.document_id)
    managed_ids = {item.document_id for item in existing}
    retired_ids = managed_ids - live_ids
    return ArchiveCleanPlan(
        live_ids=frozenset(live_ids),
        reused_ids=frozenset(reused_ids),
        new_hashes=frozenset(new_hashes),
        retired_ids=frozenset(retired_ids),
        queue_ids=frozenset(queue_ids),
        changed_hashes=frozenset(changed_hashes),
    )


def _records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _repository_root(clean_root: Path) -> Path:
    # data/agri_rag/archive/clean -> repository root
    return clean_root.parents[3]


def _manifest_by_clean_path(clean_root: Path) -> dict[Path, dict[str, Any]]:
    settings = get_settings()
    root = _repository_root(clean_root)
    result: dict[Path, dict[str, Any]] = {}
    for record in _records(settings.rag_archive_manifest):
        stored = str(record.get("clean_path") or "")
        if not stored:
            continue
        candidate = root / Path(stored.replace("\\", "/"))
        try:
            candidate.relative_to(clean_root)
        except ValueError:
            continue
        # The archive manifest can have repeated records.  Prefer a SUCCESS
        # record, but never manufacture a replacement title/URL.
        current = result.get(candidate)
        if current is None or record.get("extraction_status") == "SUCCESS":
            result[candidate] = record
    return result


def _utc(value: Any) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def _metadata(record: dict[str, Any] | None, clean_root: Path, path: Path, content_hash: str) -> dict[str, Any]:
    record = record or {}
    keys = (
        "source_id", "original_url", "final_url", "canonical_url", "raw_path", "clean_path", "metadata_path",
        "content_hash", "extraction_method", "extraction_status", "source_tier", "authority_level",
        "content_fit", "publisher_verified", "retrieved_at", "source_category", "vetting_status",
    )
    provenance = {key: record[key] for key in keys if record.get(key) not in (None, "", [], {})}
    provenance.update(
        {
            "archive_clean_sync": True,
            "archive_clean_sync_version": SYNC_VERSION,
            "archive_clean_paths": [str(path.relative_to(clean_root)).replace("\\", "/")],
            "archive_clean_content_hash": content_hash,
            "chat_enabled_by": "local_archive_clean_configuration",
        }
    )
    return provenance


def _append_path(document: Document, clean_root: Path, path: Path, content_hash: str, record: dict[str, Any] | None) -> None:
    metadata = dict(document.source_metadata or {})
    paths = {str(value) for value in metadata.get("archive_clean_paths", [])}
    paths.add(str(path.relative_to(clean_root)).replace("\\", "/"))
    metadata.update(_metadata(record, clean_root, path, content_hash))
    metadata["archive_clean_paths"] = sorted(paths)
    document.source_metadata = metadata


def _set_current_paths(
    document: Document,
    clean_root: Path,
    entries: list[tuple[Path, dict[str, Any] | None]],
    content_hash: str,
) -> None:
    """Record exactly the currently present files for one deduplicated document."""
    first_path, first_record = entries[0]
    _append_path(document, clean_root, first_path, content_hash, first_record)
    metadata = dict(document.source_metadata or {})
    metadata["archive_clean_paths"] = sorted(
        str(path.relative_to(clean_root)).replace("\\", "/") for path, _ in entries
    )
    source_ids = sorted({str(record["source_id"]) for _, record in entries if record and record.get("source_id")})
    source_urls = sorted(
        {
            str(record[key])
            for _, record in entries
            if record
            for key in ("canonical_url", "final_url", "original_url")
            if record.get(key)
        }
    )
    if source_ids:
        metadata["archive_clean_manifest_source_ids"] = source_ids
    if source_urls:
        metadata["archive_clean_source_urls"] = source_urls
    document.source_metadata = metadata


def _scope_client() -> tuple[Any, str]:
    """Create a lightweight Qdrant client without loading the embedding model."""
    from qdrant_client import QdrantClient

    settings = get_settings()
    return QdrantClient(url=settings.qdrant_url), settings.qdrant_collection


def _set_vector_scope(client: Any, collection: str, document_ids: set[str], scope: str) -> None:
    if not document_ids:
        return
    from qdrant_client.models import FieldCondition, Filter, MatchAny

    client.set_payload(
        collection_name=collection,
        payload={"retrieval_scope": scope},
        points=Filter(must=[FieldCondition(key="document_id", match=MatchAny(any=sorted(document_ids)))]),
        wait=True,
    )


def _archive_paths(document: Document) -> frozenset[str]:
    metadata = document.source_metadata or {}
    return frozenset(str(path) for path in metadata.get("archive_clean_paths", []))


def _is_managed_archive_document(document: Document) -> bool:
    return bool((document.source_metadata or {}).get("archive_clean_sync")) or document.retrieval_scope in {
        ARCHIVE_CLEAN_SCOPE,
        REMOVED_SCOPE,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize existing archive clean files for local chat retrieval.")
    parser.add_argument("--ingest", action="store_true", help="Embed queued or reindexed documents after synchronizing.")
    parser.add_argument("--reindex-existing", action="store_true", help="Rebuild vectors for unchanged matching documents once.")
    parser.add_argument(
        "--reindex-document-id",
        action="append",
        default=[],
        help="Rebuild one named archive-clean document; may be supplied more than once.",
    )
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--limit", type=int, default=0, help="Limit valid files for a small controlled run.")
    args = parser.parse_args()
    if args.progress_every < 1:
        parser.error("--progress-every must be at least 1")
    if args.reindex_document_id and not args.ingest:
        parser.error("--reindex-document-id requires --ingest")

    # This command changes legacy PostgreSQL/MinIO/Qdrant state even without
    # ``--ingest`` (it can create documents and update retrieval scopes).
    require_v1_writes_enabled("legacy archive-clean synchronization")

    settings = get_settings()
    run_id = str(uuid4())
    started = time.monotonic()
    requested_reindex_ids = set(args.reindex_document_id)
    clean_root = settings.rag_archive_clean_root
    if not clean_root.is_dir():
        raise SystemExit(f"archive clean directory does not exist: {clean_root}")
    manifest = _manifest_by_clean_path(clean_root)
    stats = defaultdict(int)
    queued: list[str] = []
    scan = scan_clean_files(clean_root, manifest)
    stats["files_found"] = len(scan.files)
    stats["valid_files"] = len(scan.valid)
    stats["unique_content"] = len({item.content_hash for item in scan.valid})
    stats["empty_files"] = sum(item["reason"] == "empty" for item in scan.errors)
    stats["read_errors"] = sum(item["reason"] == "read_error" for item in scan.errors)
    stats["invalid_or_noncontent_files"] = sum(item["reason"] == "invalid_or_noncontent" for item in scan.errors)
    file_errors = list(scan.errors)
    _event(run_id, "scan_complete", files_found=stats["files_found"], valid_files=stats["valid_files"],
           unique_content=stats["unique_content"], file_errors=file_errors)

    store = ObjectStore()
    qdrant, collection = _scope_client()
    scope_updates: dict[str, set[str]] = defaultdict(set)
    with SessionLocal() as session:
        existing_documents = [
            document for document in session.scalars(select(Document)).all()
            if document.content_hash and _is_managed_archive_document(document)
        ]
        existing_by_hash = {document.content_hash: document for document in existing_documents}
        plan = plan_archive_clean(
            scan,
            [ExistingArchiveDocument(document.document_id, document.content_hash, document.status, _archive_paths(document)) for document in existing_documents],
            ingest=args.ingest,
            reindex_existing=args.reindex_existing,
            requested_reindex_ids=requested_reindex_ids,
        )
        stats["changed_content"] = len(plan.changed_hashes)
        _event(run_id, "metadata_plan", unchanged=len(plan.reused_ids), new_content=len(plan.new_hashes),
               changed_content=len(plan.changed_hashes), retire=len(plan.retired_ids), resume=len(plan.queue_ids))
        live_ids = set(plan.live_ids)
        paths_by_hash: dict[str, list[tuple[Path, dict[str, Any] | None]]] = defaultdict(list)
        for clean_file in scan.valid:
            paths_by_hash[clean_file.content_hash].append((clean_file.path, clean_file.record))
        for content_hash, entries in paths_by_hash.items():
            first_path, first_record = entries[0]
            existing = existing_by_hash.get(content_hash)
            if existing is not None:
                _set_current_paths(existing, clean_root, entries, content_hash)
                existing.retrieval_scope = ARCHIVE_CLEAN_SCOPE
                stats["reused_documents"] += 1
                if existing.document_id in plan.queue_ids and (args.reindex_existing or existing.document_id in requested_reindex_ids):
                    existing.version += 1
                    queued.append(existing.document_id)
                    stats["reindex_queued"] += 1
                elif existing.document_id in plan.queue_ids:
                    queued.append(existing.document_id)
                    stats["resumed_queued"] += 1
                else:
                    scope_updates[ARCHIVE_CLEAN_SCOPE].add(existing.document_id)
                continue
            if args.limit and stats["new_documents"] >= args.limit:
                break
            content = next(item.content for item in scan.valid if item.content_hash == content_hash)
            source_id = str((first_record or {}).get("source_id") or first_path.stem)
            prefix = f"archive-clean/{content_hash[:16]}"
            source_object = f"{prefix}/source{first_path.suffix.lower() or '.txt'}"
            store.put_bytes(source_object, content, "text/plain; charset=utf-8")
            record = first_record or {}
            document = Document(
                title=str(record.get("title") or first_path.stem),
                source_org=record.get("publisher_name") or None,
                source_url=record.get("canonical_url") or record.get("final_url") or record.get("original_url") or None,
                downloaded_at=_utc(record.get("retrieved_at")),
                object_path=source_object,
                ingest_text_path=source_object,
                content_hash=content_hash,
                status="queued",
                crop_tags=[crop for crop in record.get("crop_keys", []) if crop in VALID_CROPS],
                geography="Vietnam" if record.get("geography") == "Vietnam" else None,
                retrieval_scope=ARCHIVE_CLEAN_SCOPE,
                source_metadata=_metadata(first_record, clean_root, first_path, content_hash),
            )
            _set_current_paths(document, clean_root, entries, content_hash)
            session.add(document)
            session.flush()
            live_ids.add(document.document_id)
            queued.append(document.document_id)
            existing_by_hash[content_hash] = document
            stats["new_documents"] += 1

        # A later manual deletion or file replacement must stop the obsolete
        # document from being retrieved, while retaining its database/object
        # record for audit rather than deleting user data.
        if not args.limit:
            managed = list(
                session.scalars(select(Document).where(Document.retrieval_scope == ARCHIVE_CLEAN_SCOPE)).all()
            )
            for document in managed:
                if document.document_id not in plan.retired_ids:
                    continue
                document.retrieval_scope = REMOVED_SCOPE
                scope_updates[REMOVED_SCOPE].add(document.document_id)
                stats["retired_missing_documents"] += 1
        missing_requested_ids = requested_reindex_ids - live_ids
        if missing_requested_ids:
            session.rollback()
            raise SystemExit(
                "Requested document is not represented by a currently present archive-clean file: "
                + ", ".join(sorted(missing_requested_ids))
            )
        session.commit()

    try:
        for scope, document_ids in scope_updates.items():
            _set_vector_scope(qdrant, collection, document_ids, scope)
            stats["vector_scope_updated"] += len(document_ids)
    except Exception as error:
        stats["vector_scope_update_failed"] += 1
        _event(run_id, "vector_scope_failed", error_type=type(error).__name__, error=str(error)[:500],
               pending_scopes={scope: len(ids) for scope, ids in scope_updates.items()})
        _event(run_id, "summary", elapsed_seconds=round(time.monotonic() - started, 3), **stats)
        raise SyncIncompleteError("Metadata changed but Qdrant scope update did not complete; run verification before retrying.") from error

    if args.ingest:
        worker = KnowledgeIngestionPipeline()
        for index, document_id in enumerate(queued, start=1):
            _event(run_id, "document_processing", completed=index - 1, total=len(queued), document_id=document_id)
            try:
                with SessionLocal() as session:
                    result = worker.ingest_document(session, document_id)
                if result.status == "ready":
                    stats["ingested_ready"] += 1
                    _event(run_id, "document_ready", completed=index, total=len(queued), document_id=document_id,
                           vector_count=(result.source_metadata or {}).get("active_vector_count"))
                elif result.status == "duplicate":
                    stats["duplicate_after_ingest"] += 1
                    _event(run_id, "document_duplicate", completed=index, total=len(queued), document_id=document_id)
                else:
                    stats["ingest_failed"] += 1
                    _event(run_id, "document_failed", completed=index, total=len(queued), document_id=document_id,
                           status=result.status, error=(result.ingestion_error or "")[:500])
            except Exception as error:
                stats["ingest_failed"] += 1
                _event(run_id, "document_failed", completed=index, total=len(queued), document_id=document_id,
                       error_type=type(error).__name__, error=str(error)[:500])
            if index % args.progress_every == 0 or index == len(queued):
                _event(run_id, "embedding_progress", completed=index, total=len(queued), **stats)
    _event(run_id, "summary", scope=ARCHIVE_CLEAN_SCOPE, file_errors=file_errors,
           elapsed_seconds=round(time.monotonic() - started, 3), **stats)
    if stats["ingest_failed"] or stats["read_errors"] or stats["invalid_or_noncontent_files"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

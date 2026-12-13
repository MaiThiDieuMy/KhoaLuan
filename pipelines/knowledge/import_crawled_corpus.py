"""Import source-validated crawl artifacts without reviving the old crawler.

The corpus manifest owns discovered/extracted content; the later archive
manifest owns approval state.  Only APPROVED records are eligible for the
advisory scope.  REVIEW records can be retained in a separated scope for
administrative inspection, never for chat retrieval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Document
from app.services.object_store import ObjectStore
from pipelines.knowledge.ingest import KnowledgeIngestionPipeline


VALID_CROPS = {"cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"}


def _records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _local(root: Path, stored_path: str) -> Path:
    return root / Path(stored_path.replace("\\", "/"))


def _downloaded_at(value: Any) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def _provenance(record: dict[str, Any], archive: dict[str, Any] | None) -> dict[str, Any]:
    keys = (
        "source_id", "original_url", "final_url", "canonical_url", "raw_path", "clean_path", "metadata_path",
        "content_hash", "extraction_method", "extraction_status", "source_tier", "authority_level",
        "content_fit", "publisher_verified", "retrieved_at", "source_category", "vetting_status",
    )
    merged = {**record, **(archive or {})}
    return {key: merged[key] for key in keys if merged.get(key) not in (None, "", [], {})}


def _progress(stage: str, completed: int, total: int, stats: dict[str, int]) -> None:
    """Emit line-oriented progress so a foreground Docker run is observable."""
    print(json.dumps({"status": "progress", "stage": stage, "completed": completed, "total": total, **stats}, ensure_ascii=False), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Queue existing crawled corpus files with approval-aware retrieval scope.")
    parser.add_argument("--selection", choices=("approved", "review"), default="approved")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--ingest", action="store_true", help="Parse/chunk/embed queued documents after storing them.")
    parser.add_argument("--progress-every", type=int, default=10, help="Print progress after this many documents (default: 10).")
    arguments = parser.parse_args()
    if arguments.progress_every < 1:
        parser.error("--progress-every must be at least 1")
    settings = get_settings()
    corpus_root = settings.rag_corpus_root
    repository_root = corpus_root.parents[2]
    corpus = _records(corpus_root / "corpus_documents.jsonl")
    archive_records = _records(settings.rag_archive_manifest)
    archive = {record.get("source_id"): record for record in archive_records}
    # The corpus is a curated snapshot of the crawl, while archive is the full
    # retained crawl.  Start with archive so old-but-retained source files are
    # importable, then prefer the corpus paths/metadata when the same source
    # appears in both manifests.
    candidates = {str(record.get("source_id") or ""): record for record in archive_records if record.get("source_id")}
    for record in corpus:
        source_id = str(record.get("source_id") or "")
        if not source_id:
            continue
        candidates[source_id] = {**candidates.get(source_id, {}), **record}
    required_status = "APPROVED" if arguments.selection == "approved" else "REVIEW"
    scope = "advisory" if arguments.selection == "approved" else "review"
    stats = {
        "archive_records": len(archive_records),
        "corpus_records": len(corpus),
        "found": len(candidates),
        "successful_extraction": 0,
        "eligible": 0,
        "queued": 0,
        "resumed": 0,
        "duplicate": 0,
        "missing_files": 0,
        "skipped_validation": 0,
        "ingested_ready": 0,
        "ingest_failed": 0,
    }
    queued_ids: list[str] = []
    queued_id_set: set[str] = set()
    store = ObjectStore()
    with SessionLocal() as session:
        # Seed this set from every prior import state, not only ``ready``.
        # It prevents a second manifest row (or a rerun after an interrupted
        # batch) from creating another Document for identical clean content.
        existing_by_hash = {document.content_hash: document for document in session.scalars(select(Document)).all()}
        known_hashes = set(existing_by_hash)
        for source_id in sorted(candidates):
            record = candidates[source_id]
            if record.get("extraction_status") != "SUCCESS":
                continue
            stats["successful_extraction"] += 1
            reviewed = archive.get(source_id)
            if not reviewed or reviewed.get("vetting_status") != required_status:
                stats["skipped_validation"] += 1
                continue
            raw_path = _local(repository_root, str(record.get("raw_path") or ""))
            clean_path = _local(repository_root, str(record.get("clean_path") or ""))
            if not raw_path.is_file() or not clean_path.is_file():
                stats["missing_files"] += 1
                continue
            stats["eligible"] += 1
            clean = clean_path.read_bytes()
            content_hash = hashlib.sha256(clean).hexdigest()
            existing = existing_by_hash.get(content_hash)
            if existing:
                # A stopped run leaves safe, resumable rows in queued or
                # processing state.  Reuse that row when --ingest is given;
                # never create a second document for unchanged content.
                if arguments.ingest and existing.status in {"queued", "processing"} and existing.document_id not in queued_id_set:
                    queued_ids.append(existing.document_id)
                    queued_id_set.add(existing.document_id)
                    stats["resumed"] += 1
                else:
                    stats["duplicate"] += 1
                continue
            if content_hash in known_hashes:
                stats["duplicate"] += 1
                continue
            raw_suffix = raw_path.suffix.lower() or ".bin"
            prefix = f"crawled-corpus/{source_id}/{content_hash[:16]}"
            raw_object = f"{prefix}/source{raw_suffix}"
            clean_object = f"{prefix}/clean.txt"
            store.put_bytes(raw_object, raw_path.read_bytes(), record.get("content_type") or "application/octet-stream")
            store.put_bytes(clean_object, clean, "text/plain; charset=utf-8")
            document = Document(
                title=str(record.get("title") or source_id),
                source_org=record.get("publisher_name") or None,
                source_url=record.get("canonical_url") or record.get("final_url") or record.get("original_url") or None,
                downloaded_at=_downloaded_at(record.get("retrieved_at")),
                object_path=raw_object,
                ingest_text_path=clean_object,
                content_hash=content_hash,
                status="queued",
                crop_tags=[crop for crop in record.get("crop_keys", []) if crop in VALID_CROPS],
                geography="Vietnam" if record.get("geography") == "Vietnam" else None,
                retrieval_scope=scope,
                source_metadata=_provenance(record, reviewed),
            )
            session.add(document)
            session.flush()
            known_hashes.add(content_hash)
            queued_ids.append(document.document_id)
            queued_id_set.add(document.document_id)
            existing_by_hash[content_hash] = document
            stats["queued"] += 1
            if arguments.limit and stats["queued"] >= arguments.limit:
                break
        session.commit()
    if arguments.ingest:
        worker = KnowledgeIngestionPipeline()
        _progress("ingest", 0, len(queued_ids), stats)
        for index, document_id in enumerate(queued_ids, start=1):
            try:
                with SessionLocal() as session:
                    result = worker.ingest_document(session, document_id)
                    if result.status == "ready":
                        stats["ingested_ready"] += 1
                    elif result.status == "duplicate":
                        stats["duplicate"] += 1
                    else:
                        stats["ingest_failed"] += 1
            except Exception:
                stats["ingest_failed"] += 1
            if index % arguments.progress_every == 0 or index == len(queued_ids):
                _progress("ingest", index, len(queued_ids), stats)
    print(json.dumps({**stats, "selection": arguments.selection, "scope": scope}, ensure_ascii=False))


if __name__ == "__main__":
    main()

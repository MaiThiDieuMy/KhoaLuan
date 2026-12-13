"""Explicit provisioning and publication commands for the isolated RAG V2 store.

Both commands are opt-in.  They never inspect, create, update, or delete the
legacy V1 collection or ``documents`` table.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid5

import yaml
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, PointStruct, VectorParams
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import AgroEvidence, AgroFact, AgroIngestRun, AgroSource, AgroSourceVersion, CropCarePractice
from app.services.object_store import ObjectStore, ObjectStoreError
from app.services.rag.retrieval import get_embedder
from app.services.agro_rag_v2.retrieval import (
    PUBLISHED_REVIEW_STATUSES,
    SUPPORTED_CROP_IDS,
    resolve_fact_scope,
)
from app.services.agro_rag_v2.curated import _load_active, build_curated_release, upload_curated_release
from pipelines.knowledge.ingest import ExtractionError, extract_parts


PAYLOAD_INDEX_FIELDS = (
    "crop_id", "review_status", "release_id", "source_id", "production_system", "age_basis", "is_active", "fact_scope", "stage_code", "fact_ids"
)
V2_POINT_NAMESPACE = UUID("4de38e76-6192-4c4a-9d07-ef36c3f30e7a")


def _settings_guard() -> None:
    settings = get_settings()
    if not settings.rag_v2_collection or settings.rag_v2_collection == settings.qdrant_collection:
        raise RuntimeError("Refusing V2 write: RAG_V2_COLLECTION must be distinct from QDRANT_COLLECTION.")
    if not settings.rag_v2_storage_prefix.strip().strip("/"):
        raise RuntimeError("Refusing V2 write: RAG_V2_STORAGE_PREFIX is required.")


def ensure_payload_indexes() -> dict[str, object]:
    """Create the required indexes on the already-provisioned V2 collection.

    This deliberately does *not* provision a collection, touch MinIO, embed a
    fact, or inspect V1.  It is usable as a narrowly-scoped operational repair
    when a collection predates a new retrieval filter.
    """
    _settings_guard()
    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url)
    if not client.collection_exists(settings.rag_v2_collection):
        raise RuntimeError("Refusing payload-index update: V2 collection has not been provisioned.")
    schemas = {
        field: PayloadSchemaType.BOOL if field == "is_active" else PayloadSchemaType.KEYWORD
        for field in PAYLOAD_INDEX_FIELDS
    }
    for field, schema in schemas.items():
        client.create_payload_index(
            collection_name=settings.rag_v2_collection,
            field_name=field,
            field_schema=schema,
            wait=True,
        )
    return {"collection": settings.rag_v2_collection, "payload_indexes": list(schemas)}


def provision() -> dict[str, object]:
    """Create only the named V2 collection and a V2 object-prefix marker."""
    _settings_guard()
    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url)
    embedder = get_embedder()
    created = False
    if not client.collection_exists(settings.rag_v2_collection):
        client.create_collection(
            collection_name=settings.rag_v2_collection,
            vectors_config=VectorParams(size=embedder.dimension, distance=Distance.COSINE),
        )
        created = True
    # Provisioning also makes the retrieval filter schema explicit.  The
    # narrow helper is kept separate for existing collections so it cannot
    # create a namespace marker or collection as a side effect.
    ensure_payload_indexes()
    prefix = settings.rag_v2_storage_prefix.strip("/")
    marker = f"{prefix}/releases/{settings.rag_v2_release_id}/.keep"
    ObjectStore().put_bytes(marker, b"Agro-RAG V2 namespace marker; not source content.\n", "text/plain; charset=utf-8")
    return {
        "collection": settings.rag_v2_collection,
        "vector_size": embedder.dimension,
        "created": created,
        "payload_indexes": list(PAYLOAD_INDEX_FIELDS),
        "object_marker": marker,
    }


def publish_approved() -> dict[str, object]:
    """Embed only explicitly published V2 facts into the isolated V2 store.

    This does not make a source eligible by itself.  All input rows must have
    completed human review before this command is allowed to write.
    """
    _settings_guard()
    settings = get_settings()
    if not settings.rag_v2_write_enabled:
        raise RuntimeError("Refusing V2 publish: RAG_V2_WRITE_ENABLED is false.")
    client = QdrantClient(url=settings.qdrant_url)
    if not client.collection_exists(settings.rag_v2_collection):
        raise RuntimeError("Refusing V2 publish: collection has not been provisioned.")
    with SessionLocal() as session:
        run = AgroIngestRun(
            release_id=settings.rag_v2_release_id,
            operation="publish_approved",
            status="running",
            requested_by="pipeline",
        )
        session.add(run)
        session.commit()
        try:
            rows = list(
                session.execute(
                    select(AgroFact, AgroEvidence, AgroSourceVersion, AgroSource)
                    .join(AgroEvidence, AgroFact.evidence_id == AgroEvidence.evidence_id)
                    .join(AgroSourceVersion, AgroFact.source_version_id == AgroSourceVersion.source_version_id)
                    .join(AgroSource, AgroSourceVersion.source_id == AgroSource.source_id)
                    .where(AgroFact.release_id == settings.rag_v2_release_id)
                    .where(AgroFact.review_status == "PUBLISHED")
                    .where(AgroEvidence.review_status.in_(PUBLISHED_REVIEW_STATUSES))
                    .where(AgroSourceVersion.lifecycle_status.in_(PUBLISHED_REVIEW_STATUSES))
                    .where(AgroSource.lifecycle_status.in_(PUBLISHED_REVIEW_STATUSES))
                ).all()
            )
            scoped = [row for row in rows if _publishable(*row)]
            embedder = get_embedder()
            points: list[PointStruct] = []
            for fact, evidence, version, source in scoped:
                vectors = embedder.encode_passages([evidence.statement])
                stage_code = str((fact.fact_payload or {}).get("stage_code") or evidence.stage_code or "") or None
                fact_scope = resolve_fact_scope(
                    dict(fact.fact_payload or {}),
                    age_basis=fact.age_basis,
                    age_min_days=fact.age_min_days,
                    age_max_days=fact.age_max_days,
                    stage_code=stage_code,
                )
                point_id = str(uuid5(V2_POINT_NAMESPACE, f"{settings.rag_v2_release_id}:{fact.fact_id}"))
                points.append(
                    PointStruct(
                        id=point_id,
                        vector=vectors[0],
                        payload={
                            "is_active": True,
                            "review_status": fact.review_status,
                            "release_id": settings.rag_v2_release_id,
                            "source_id": source.source_id,
                            "source_version_id": version.source_version_id,
                            "evidence_ids": [evidence.evidence_id],
                            "fact_ids": [fact.fact_id],
                            "chunk_id": fact.fact_id,
                            "text": evidence.statement,
                            "title": source.title,
                            "source_org": source.source_org,
                            "source_url": source.canonical_url,
                            "locator": evidence.locator,
                            "crop_id": evidence.crop_id,
                            "production_system": evidence.production_system,
                            "age_basis": fact.age_basis,
                            "age_min_days": fact.age_min_days,
                            "age_max_days": fact.age_max_days,
                            "fact_scope": fact_scope,
                            "stage_code": stage_code,
                            "asset_hash": version.content_hash,
                        },
                    )
                )
            if points:
                client.upsert(collection_name=settings.rag_v2_collection, points=points, wait=True)
            run.status = "completed"
            run.source_count = len({source.source_id for _, _, _, source in scoped})
            run.evidence_count = len({evidence.evidence_id for _, evidence, _, _ in scoped})
            run.vector_count = len(points)
            run.details = {"collection": settings.rag_v2_collection, "release_id": settings.rag_v2_release_id}
            run.completed_at = datetime.now(timezone.utc)
            session.commit()
            return dict(run.details, source_count=run.source_count, evidence_count=run.evidence_count, vector_count=run.vector_count)
        except Exception as error:
            run.status = "failed"
            run.error_message = str(error)[:4000]
            run.completed_at = datetime.now(timezone.utc)
            session.commit()
            raise


def import_review_candidates(manifest_path: Path, *, asset_cache_dir: Path | None = None) -> dict[str, object]:
    """Acquire validated public source assets for review without publishing.

    A manifest entry must carry an exact, locatable excerpt. The importer
    verifies that excerpt against extracted text before it can create a
    ``REVIEW_REQUIRED`` evidence row. It never marks evidence APPROVED and
    never embeds a source.
    """
    _settings_guard()
    settings = get_settings()
    if not settings.rag_v2_write_enabled:
        raise RuntimeError("Refusing V2 import: RAG_V2_WRITE_ENABLED is false.")
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    candidates = data.get("sources")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("V2 source manifest must contain a non-empty sources list.")
    results: list[dict[str, object]] = []
    with SessionLocal() as session:
        run = AgroIngestRun(
            release_id=settings.rag_v2_release_id,
            operation="import_review_candidates",
            status="running",
            requested_by="pipeline",
        )
        session.add(run)
        session.commit()
        try:
            for candidate in candidates:
                candidate_label = str(candidate.get("canonical_url") if isinstance(candidate, dict) else "invalid-candidate")
                try:
                    # A failed public URL must not suppress independent sources.
                    # The savepoint prevents an incomplete candidate row from
                    # surviving a failed extraction or contract validation.
                    with session.begin_nested():
                        results.append(_import_candidate(session, candidate, settings, asset_cache_dir=asset_cache_dir))
                except Exception as error:
                    results.append({"result": "failed", "canonical_url": candidate_label, "error": str(error)[:600]})
            failures = [item for item in results if item.get("result") == "failed"]
            run.status = "completed" if not failures else "completed_with_errors"
            run.source_count = len({str(item["source_id"]) for item in results if item.get("source_id")})
            run.evidence_count = sum(int(item.get("evidence_created", 0)) for item in results)
            run.vector_count = 0
            run.details = {
                "manifest": str(manifest_path),
                "sources": results,
                "fact_drafts_created": sum(int(item.get("fact_drafts_created", 0)) for item in results),
                "care_drafts_created": sum(int(item.get("care_drafts_created", 0)) for item in results),
            }
            run.completed_at = datetime.now(timezone.utc)
            session.commit()
        except Exception as error:
            run.status = "failed"
            run.error_message = str(error)[:4000]
            run.completed_at = datetime.now(timezone.utc)
            session.commit()
            raise
    return {"release_id": settings.rag_v2_release_id, "imported": results, "vectors_written": 0}


def draft_facts_from_staged_evidence(manifest_path: Path) -> dict[str, object]:
    """Create review-required facts from existing V2 evidence only.

    This path is intentionally separate from acquisition: it reads no URL,
    uploads no object, changes no evidence status and writes no vector.  The
    manifest names an existing evidence UUID and retains the proposed contract
    as a reviewer-visible, source-bounded draft.
    """
    _settings_guard()
    settings = get_settings()
    if not settings.rag_v2_write_enabled:
        raise RuntimeError("Refusing V2 fact drafting: RAG_V2_WRITE_ENABLED is false.")
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    drafts = data.get("facts")
    if not isinstance(drafts, list) or not drafts:
        raise ValueError("Staged fact manifest must contain a non-empty facts list.")
    _validate_staged_fact_drafts(drafts)
    from app.repositories.agro_rag_v2 import AgroRagV2Repository

    created: list[dict[str, str]] = []
    with SessionLocal() as session:
        run = AgroIngestRun(
            release_id=settings.rag_v2_release_id,
            operation="draft_facts_from_staged_evidence",
            status="running",
            requested_by="pipeline",
        )
        session.add(run)
        session.commit()
        try:
            repository = AgroRagV2Repository(session)
            for draft in drafts:
                fact = repository.create_fact(
                    str(draft["evidence_id"]),
                    release_id=settings.rag_v2_release_id,
                    fact_type=str(draft["fact_type"]),
                    fact_payload=dict(draft["fact_payload"]),
                )
                created.append({"fact_id": fact.fact_id, "evidence_id": fact.evidence_id})
            run.status = "completed"
            run.evidence_count = len({item["evidence_id"] for item in created})
            run.vector_count = 0
            run.details = {"manifest": str(manifest_path), "fact_ids": [item["fact_id"] for item in created]}
            run.completed_at = datetime.now(timezone.utc)
            session.commit()
        except Exception as error:
            session.rollback()
            failed_run = session.get(AgroIngestRun, run.run_id)
            if failed_run is not None:
                failed_run.status = "failed"
                failed_run.error_message = str(error)[:4000]
                failed_run.completed_at = datetime.now(timezone.utc)
                session.commit()
            raise
    return {"release_id": settings.rag_v2_release_id, "facts_created": created, "vectors_written": 0}


def _import_candidate(session, candidate: object, settings, *, asset_cache_dir: Path | None = None) -> dict[str, object]:
    if not isinstance(candidate, dict):
        raise ValueError("Every V2 source candidate must be a mapping.")
    required = ("title", "canonical_url", "crop_id", "production_system", "asset_filename", "evidence_seeds")
    missing = [key for key in required if not candidate.get(key)]
    if missing:
        raise ValueError(f"V2 source candidate is missing required fields: {', '.join(missing)}")
    crop_id = str(candidate["crop_id"])
    production_system = str(candidate["production_system"]).strip().lower()
    if crop_id not in SUPPORTED_CROP_IDS:
        raise ValueError(f"Unsupported V2 crop: {crop_id}")
    if crop_id == "rau_muong" and production_system != "upland":
        raise ValueError("Rau muong candidate must explicitly use production_system=upland.")
    existing_source = session.scalar(select(AgroSource).where(
        AgroSource.canonical_url == str(candidate["canonical_url"]), AgroSource.crop_id == crop_id,
        AgroSource.production_system == production_system))
    if existing_source and existing_source.lifecycle_status in {"REJECTED", "SUPERSEDED"}:
        return {"source_id": existing_source.source_id, "result": "skipped_rejected_source",
                "reason": "Importer cannot reopen a rejected or superseded source; an explicit review workflow is required.",
                "evidence_created": 0, "fact_drafts_created": 0, "care_drafts_created": 0}
    if str(candidate.get("validation_status") or "") != "VALIDATED_FOR_REVIEW":
        raise ValueError("Only VALIDATED_FOR_REVIEW candidates may be acquired.")
    snapshot = _verified_existing_snapshot(session, candidate)
    if snapshot is not None:
        source, version, evidence_seeds = snapshot
        _validate_fact_drafts(evidence_seeds)
        _validate_care_drafts(evidence_seeds, crop_id, production_system)
        # Pending excerpts must not replace the reviewed source scope or rights
        # metadata already used by published facts. Their proposed scope remains
        # in the operator manifest and the pending evidence/fact assertions.
        if source.lifecycle_status not in {"APPROVED", "PUBLISHED", "REJECTED", "SUPERSEDED"}:
            metadata = dict(source.source_metadata or {})
            metadata["validation"] = candidate.get("validation") or {}
            metadata["license_notes"] = candidate.get("license_notes") or "Review reuse rights before publishing."
            source.source_metadata = metadata
        result = _repair_existing_candidate(
            session, source=source, version=version, evidence_seeds=evidence_seeds,
            crop_id=crop_id, production_system=production_system, settings=settings,
        )
        result["source_asset"] = "verified_minio_snapshot"
        return result
    content, content_type, final_url = _review_source_asset(candidate, asset_cache_dir)
    filename = str(candidate["asset_filename"])
    if len(content) > 25 * 1024 * 1024:
        raise ValueError("Source asset exceeds the V2 review-import size limit of 25 MiB.")
    content_hash = hashlib.sha256(content).hexdigest()
    try:
        parts = extract_parts(content, filename)
    except ExtractionError as error:
        raise ValueError(f"Source extraction failed for {candidate['canonical_url']}: {error}") from error
    extracted = "\n\n".join(f"[{part.page_or_section}]\n{part.text}" for part in parts).strip()
    if not extracted:
        raise ValueError(f"Source extraction produced no text for {candidate['canonical_url']}.")
    # Validate all evidence excerpts and fact-draft contracts before registering
    # the source or writing either asset to the isolated V2 namespace.
    evidence_seeds = _verified_evidence_seeds(candidate["evidence_seeds"], extracted, "unregistered-source")
    _validate_fact_drafts(evidence_seeds)
    _validate_care_drafts(evidence_seeds, crop_id, production_system)
    from app.repositories.agro_rag_v2 import AgroRagV2Repository

    source = AgroRagV2Repository(session).register_candidate(
        title=str(candidate["title"]),
        canonical_url=str(candidate["canonical_url"]),
        crop_id=crop_id,
        production_system=production_system,
        source_org=str(candidate.get("source_org") or "") or None,
        source_type=str(candidate.get("source_type") or "web"),
        source_metadata={
            "discovery": candidate.get("discovery") or {},
            "validation": candidate.get("validation") or {},
            "license_notes": candidate.get("license_notes") or "Review reuse rights before publishing.",
        },
    )
    extracted_equivalent = _source_version_with_same_extracted_text(session, source.source_id, extracted)
    if extracted_equivalent is not None:
        # Retain the first immutable raw asset when a provider has changed only
        # PDF metadata or HTML chrome.  The new manifest may still add a
        # locatable excerpt to that same reviewed representation, but it must
        # not manufacture a second independent agronomic source.
        return _repair_existing_candidate(
            session, source=source, version=extracted_equivalent, evidence_seeds=evidence_seeds,
            crop_id=crop_id, production_system=production_system, settings=settings,
        )
    evidence_equivalent = _source_version_with_same_evidence(session, source.source_id, evidence_seeds)
    if evidence_equivalent is not None:
        # Some public HTML pages change navigation, counters or timestamps on
        # every download.  If the complete selected evidence set is unchanged,
        # retain the existing immutable source version instead of multiplying
        # review rows merely because raw page chrome changed.
        return _repair_existing_candidate(
            session, source=source, version=evidence_equivalent, evidence_seeds=evidence_seeds,
            crop_id=crop_id, production_system=production_system, settings=settings,
        )
    existing = session.scalar(
        select(AgroSourceVersion).where(
            AgroSourceVersion.source_id == source.source_id,
            AgroSourceVersion.content_hash == content_hash,
        )
    )
    if existing:
        return _repair_existing_candidate(
            session, source=source, version=existing, evidence_seeds=evidence_seeds,
            crop_id=crop_id, production_system=production_system, settings=settings,
        )
    prefix = settings.rag_v2_storage_prefix.strip("/")
    base_path = f"{prefix}/sources/{source.source_id}/sha256/{content_hash}"
    object_path = f"{base_path}/source{Path(filename).suffix.lower() or '.bin'}"
    extracted_path = f"{base_path}/extracted.txt"
    store = ObjectStore()
    store.put_bytes(object_path, content, content_type)
    store.put_bytes(extracted_path, extracted.encode("utf-8"), "text/plain; charset=utf-8")
    version_number = int(
        session.scalar(
            select(func.coalesce(func.max(AgroSourceVersion.version_number), 0)).where(
                AgroSourceVersion.source_id == source.source_id
            )
        )
        or 0
    ) + 1
    version = AgroSourceVersion(
        source_id=source.source_id,
        version_number=version_number,
        content_hash=content_hash,
        object_path=object_path,
        extracted_text_path=extracted_path,
        locator={"canonical_url": source.canonical_url, "final_url": final_url, "asset_filename": filename},
        lifecycle_status="EXTRACTED",
    )
    session.add(version)
    session.flush()
    evidence_created = 0
    evidence_by_seed: list[tuple[dict[str, object], AgroEvidence]] = []
    for seed, statement in evidence_seeds:
        evidence = AgroEvidence(
            source_version_id=version.source_version_id,
            crop_id=crop_id,
            production_system=production_system,
            statement=statement,
            locator=dict(seed["locator"]),
            evidence_kind=str(seed.get("evidence_kind") or "scope"),
            age_basis=seed.get("age_basis"),
            age_min_days=seed.get("age_min_days"),
            age_max_days=seed.get("age_max_days"),
            stage_code=seed.get("stage_code"),
            review_status="REVIEW_REQUIRED",
        )
        session.add(evidence)
        evidence_by_seed.append((seed, evidence))
        evidence_created += 1
    session.flush()
    fact_drafts_created = 0
    repository = AgroRagV2Repository(session)
    for seed, evidence in evidence_by_seed:
        for draft in seed.get("fact_drafts", []) or []:
            repository.create_fact(
                evidence.evidence_id,
                release_id=settings.rag_v2_release_id,
                fact_type=str(draft["fact_type"]),
                fact_payload=dict(draft["fact_payload"]),
            )
            fact_drafts_created += 1
    care_drafts_created = sum(
        _add_care_drafts(session, repository, seed, evidence, crop_id, production_system, settings.rag_v2_release_id)
        for seed, evidence in evidence_by_seed
    )
    version.lifecycle_status = "REVIEW_REQUIRED" if evidence_created else "EXTRACTED"
    if source.lifecycle_status != "PUBLISHED":
        source.lifecycle_status = version.lifecycle_status
    source.updated_at = datetime.now(timezone.utc)
    session.flush()
    return {
        "source_id": source.source_id,
        "source_version_id": version.source_version_id,
        "result": "imported_for_review",
        "evidence_created": evidence_created,
        "fact_drafts_created": fact_drafts_created,
        "care_drafts_created": care_drafts_created,
        "content_hash": content_hash,
    }


def _download_public_asset(url: str) -> tuple[bytes, str, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "AgroRagV2ReviewImporter/1.0 (+local-operator)"})
    with urllib.request.urlopen(request, timeout=30) as response:  # nosec B310: URLs are operator-reviewed manifest data.
        content = response.read(25 * 1024 * 1024 + 1)
        content_type = str(response.headers.get_content_type() or "application/octet-stream")
        return content, content_type, response.geturl()


def _review_source_asset(candidate: dict, cache_dir: Path | None) -> tuple[bytes, str, str]:
    """Reuse an explicitly supplied, checksummed acquisition; MinIO wins first.

    Cache names derive from URL and file suffix, never a manifest filesystem
    path. A changed or unverified cached file fails instead of being uploaded.
    """
    url = str(candidate["canonical_url"])
    if cache_dir is not None:
        key = hashlib.sha256(url.encode()).hexdigest()[:16]
        path = cache_dir / (key + Path(str(candidate["asset_filename"])).suffix)
        if path.is_file():
            content = path.read_bytes()
            expected = candidate.get("verified_sha256") or candidate.get("verified_raw_sha256")
            if not expected or hashlib.sha256(content).hexdigest() != expected:
                raise ValueError("Review acquisition cache SHA-256 is missing or mismatched.")
            return content, mimetypes.guess_type(str(path))[0] or "application/octet-stream", url
    return _download_public_asset(url)


def _fold(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _verified_evidence_seeds(seeds: object, extracted: str, source_id: str) -> list[tuple[dict[str, object], str]]:
    """Validate every seed before the importer writes an object to V2 storage."""
    if not isinstance(seeds, list) or not seeds:
        raise ValueError("Every V2 source candidate requires at least one evidence seed.")
    extracted_folded = _fold(extracted)
    verified: list[tuple[dict[str, object], str]] = []
    for seed in seeds:
        if not isinstance(seed, dict) or not seed.get("statement") or not seed.get("locator"):
            raise ValueError("Every V2 evidence seed requires statement and locator.")
        statement = str(seed["statement"]).strip()
        if _fold(statement) not in extracted_folded:
            raise ValueError(
                f"Manifest evidence excerpt could not be verified in extracted source text for {source_id}."
            )
        verified.append((seed, statement))
    return verified


def _verified_existing_snapshot(session, candidate: dict):
    """Prefer an immutable V2 snapshot only when its bytes and every excerpt verify."""
    source = session.scalar(select(AgroSource).where(
        AgroSource.canonical_url == str(candidate["canonical_url"]),
        AgroSource.crop_id == str(candidate["crop_id"]),
        AgroSource.production_system == str(candidate["production_system"]).strip().lower(),
    ))
    if source is None:
        return None
    store = ObjectStore()
    versions = session.scalars(select(AgroSourceVersion).where(
        AgroSourceVersion.source_id == source.source_id,
    ).order_by(AgroSourceVersion.version_number.desc())).all()
    for version in versions:
        if version.lifecycle_status in {"REJECTED", "SUPERSEDED"}:
            continue
        try:
            raw = store.get_bytes(version.object_path)
            if hashlib.sha256(raw).hexdigest() != version.content_hash:
                continue
            extracted = store.get_bytes(version.extracted_text_path).decode("utf-8")
            seeds = _verified_evidence_seeds(candidate["evidence_seeds"], extracted, source.source_id)
        except (OSError, UnicodeError, ValueError, ObjectStoreError):
            continue
        return source, version, seeds
    return None


def _validate_care_drafts(evidence_seeds, crop_id: str, production_system: str) -> None:
    from app.schemas.admin import AgroPracticeDraft

    for seed, _statement in evidence_seeds:
        drafts = seed.get("care_drafts", []) or []
        if not isinstance(drafts, list):
            raise ValueError("care_drafts must be a list when supplied.")
        if len(drafts) > 1:
            raise ValueError("Use one source-bounded care action per evidence excerpt.")
        for draft in drafts:
            if not isinstance(draft, dict) or draft.get("dosage_if_verified") is not None:
                raise ValueError("Review imports require a care mapping without a dosage.")
            AgroPracticeDraft.model_validate({
                **draft, "crop_id": crop_id, "evidence_id": "pending-evidence-id",
                "cultivation_system": production_system,
            })


def _add_care_drafts(session, repository, seed, evidence, crop_id, production_system, release_id) -> int:
    """Create review-only actions with a matching review-only fact assertion."""
    created = 0
    for draft in seed.get("care_drafts", []) or []:
        existing = session.scalars(select(CropCarePractice).where(
            CropCarePractice.evidence_id == evidence.evidence_id,
            CropCarePractice.release_id == release_id,
            CropCarePractice.practice_type == draft["practice_type"],
        )).all()
        if any(row.trigger_conditions == draft.get("trigger_conditions", {}) and
               row.recommended_action == draft["recommended_action"] for row in existing):
            continue
        data = {**draft, "crop_id": crop_id, "evidence_id": evidence.evidence_id,
                "source_version_id": evidence.source_version_id,
                "cultivation_system": production_system, "release_id": release_id,
                "review_status": "REVIEW_REQUIRED"}
        row = CropCarePractice(**data)
        session.add(row)
        session.flush()
        assertion = {field: getattr(row, field) for field in (
            "practice_type", "trigger_type", "trigger_conditions", "recommended_action",
            "cultivation_system", "variety", "stage_id", "preconditions", "contraindications",
            "dosage_if_verified", "timing", "frequency", "application_method",
        )}
        repository.create_fact(
            evidence.evidence_id, release_id=release_id, fact_type="structured_care_candidate",
            fact_payload={"claim_type": "conditional_care_action",
                          "applicability": f"{crop_id}; {production_system}; source conditions only",
                          "limitations": "Review agronomic transfer and reuse rights before publication; no dosage implied.",
                          "structured_practice": assertion},
        )
        created += 1
    return created


def _validate_fact_drafts(evidence_seeds: list[tuple[dict[str, object], str]]) -> None:
    """Check draft-fact scope and required fields before V2 storage writes."""
    from app.repositories.agro_rag_v2 import _validate_fact_payload

    for seed, _statement in evidence_seeds:
        drafts = seed.get("fact_drafts", [])
        if drafts is None:
            continue
        if not isinstance(drafts, list):
            raise ValueError("fact_drafts must be a list when supplied.")
        for draft in drafts:
            if not isinstance(draft, dict) or not str(draft.get("fact_type") or "").strip():
                raise ValueError("Every fact draft requires fact_type.")
            if len(str(draft["fact_type"])) > 64:
                raise ValueError("fact_type must fit the existing 64-character database field.")
            payload = _validate_fact_payload(draft.get("fact_payload"))
            resolve_fact_scope(
                payload,
                age_basis=str(seed["age_basis"]) if seed.get("age_basis") else None,
                age_min_days=seed.get("age_min_days"),
                age_max_days=seed.get("age_max_days"),
                stage_code=str(seed["stage_code"]) if seed.get("stage_code") else None,
            )


def _validate_staged_fact_drafts(drafts: list[object]) -> None:
    """Validate the review-manifest shape before opening a database write path."""
    from app.repositories.agro_rag_v2 import _validate_fact_payload

    evidence_ids: set[str] = set()
    for draft in drafts:
        if not isinstance(draft, dict):
            raise ValueError("Every staged fact draft must be a mapping.")
        evidence_id = str(draft.get("evidence_id") or "").strip()
        fact_type = str(draft.get("fact_type") or "").strip()
        if not evidence_id or not fact_type:
            raise ValueError("Every staged fact draft requires evidence_id and fact_type.")
        marker = f"{evidence_id}:{fact_type}"
        if marker in evidence_ids:
            raise ValueError("A staged fact manifest must not repeat an evidence_id/fact_type pair.")
        evidence_ids.add(marker)
        payload = _validate_fact_payload(draft.get("fact_payload"))
        if not str(payload.get("fact_scope") or "").strip():
            raise ValueError("Every staged fact draft requires explicit fact_payload.fact_scope.")


def _repair_existing_candidate(
    session,
    *,
    source: AgroSource,
    version: AgroSourceVersion,
    evidence_seeds: list[tuple[dict[str, object], str]],
    crop_id: str,
    production_system: str,
    settings,
) -> dict[str, object]:
    """Idempotently finish an earlier interrupted review-only import.

    An existing content hash must not cause a later manifest revision to leave
    valid, source-verified evidence or its review-required draft fact absent.
    This routine only adds missing V2 rows and normalizes incomplete lifecycle
    states downward to ``REVIEW_REQUIRED``; it never approves, publishes,
    replaces, or deletes a source version.
    """
    from app.repositories.agro_rag_v2 import AgroRagV2Repository

    repository = AgroRagV2Repository(session)
    if source.lifecycle_status in {"REJECTED", "SUPERSEDED"} or version.lifecycle_status in {"REJECTED", "SUPERSEDED"}:
        raise ValueError("A review-only repair cannot reopen rejected or superseded source data.")
    evidence_created = 0
    fact_drafts_created = 0
    care_drafts_created = 0
    for seed, statement in evidence_seeds:
        evidence = session.scalar(
            select(AgroEvidence).where(
                AgroEvidence.source_version_id == version.source_version_id,
                AgroEvidence.statement == statement,
                AgroEvidence.age_basis == seed.get("age_basis"),
                AgroEvidence.age_min_days == seed.get("age_min_days"),
                AgroEvidence.age_max_days == seed.get("age_max_days"),
            )
        )
        if evidence is None:
            # PDF wrapping and HTML spacing do not create independent evidence.
            # Keep source version and age basis/bounds in the identity.
            candidates = session.scalars(select(AgroEvidence).where(
                AgroEvidence.source_version_id == version.source_version_id,
                AgroEvidence.age_basis == seed.get("age_basis"),
                AgroEvidence.age_min_days == seed.get("age_min_days"),
                AgroEvidence.age_max_days == seed.get("age_max_days"),
            )).all()
            evidence = next((row for row in candidates if _fold(row.statement) == _fold(statement)), None)
        if evidence is None:
            evidence = AgroEvidence(
                source_version_id=version.source_version_id,
                crop_id=crop_id,
                production_system=production_system,
                statement=statement,
                locator=dict(seed["locator"]),
                evidence_kind=str(seed.get("evidence_kind") or "scope"),
                age_basis=seed.get("age_basis"),
                age_min_days=seed.get("age_min_days"),
                age_max_days=seed.get("age_max_days"),
                stage_code=seed.get("stage_code"),
                review_status="REVIEW_REQUIRED",
            )
            session.add(evidence)
            session.flush()
            evidence_created += 1
        for draft in seed.get("fact_drafts", []) or []:
            fact_exists = session.scalar(
                select(AgroFact.fact_id).where(
                    AgroFact.evidence_id == evidence.evidence_id,
                    AgroFact.release_id == settings.rag_v2_release_id,
                    AgroFact.fact_type == str(draft["fact_type"]),
                )
            )
            if fact_exists is None:
                repository.create_fact(
                    evidence.evidence_id,
                    release_id=settings.rag_v2_release_id,
                    fact_type=str(draft["fact_type"]),
                    fact_payload=dict(draft["fact_payload"]),
                )
                fact_drafts_created += 1
        care_drafts_created += _add_care_drafts(
            session, repository, seed, evidence, crop_id, production_system, settings.rag_v2_release_id,
        )
    if version.lifecycle_status not in {"APPROVED", "PUBLISHED"}:
        version.lifecycle_status = "REVIEW_REQUIRED"
    if source.lifecycle_status not in {"APPROVED", "PUBLISHED"}:
        source.lifecycle_status = "REVIEW_REQUIRED"
    source.updated_at = datetime.now(timezone.utc)
    session.flush()
    return {
        "source_id": source.source_id,
        "source_version_id": version.source_version_id,
        "result": "repaired_existing_content" if evidence_created or fact_drafts_created or care_drafts_created else "unchanged_content",
        "evidence_created": evidence_created,
        "fact_drafts_created": fact_drafts_created,
        "care_drafts_created": care_drafts_created,
    }


def _source_version_with_same_evidence(
    session, source_id: str, evidence_seeds: list[tuple[dict[str, object], str]]
) -> AgroSourceVersion | None:
    """Find a source version that already contains the full selected evidence set."""
    versions = session.scalars(
        select(AgroSourceVersion)
        .where(AgroSourceVersion.source_id == source_id)
        .order_by(AgroSourceVersion.version_number.desc())
    ).all()
    for version in versions:
        matches_all = True
        for seed, statement in evidence_seeds:
            match = session.scalar(
                select(AgroEvidence.evidence_id).where(
                    AgroEvidence.source_version_id == version.source_version_id,
                    AgroEvidence.statement == statement,
                    AgroEvidence.age_basis == seed.get("age_basis"),
                    AgroEvidence.age_min_days == seed.get("age_min_days"),
                    AgroEvidence.age_max_days == seed.get("age_max_days"),
                )
            )
            if match is None:
                matches_all = False
                break
        if matches_all:
            return version
    return None


def _source_version_with_same_extracted_text(
    session, source_id: str, extracted: str
) -> AgroSourceVersion | None:
    """Reuse a V2 version when its extracted source text is unchanged.

    Some sites change raw HTML/PDF bytes on every request while the readable
    source remains identical.  Comparing normalized *stored* extraction text
    lets a later, stricter manifest add a missing excerpt without making the
    changing wrapper look like a fresh independent study.  A missing object is
    deliberately treated as no match; the importer then follows its ordinary
    immutable-version path rather than guessing.
    """
    wanted = hashlib.sha256(_fold(extracted).encode("utf-8")).hexdigest()
    versions = session.scalars(
        select(AgroSourceVersion)
        .where(AgroSourceVersion.source_id == source_id)
        .order_by(AgroSourceVersion.version_number.desc())
    ).all()
    store = ObjectStore()
    for version in versions:
        if not version.extracted_text_path:
            continue
        try:
            stored = store.get_bytes(version.extracted_text_path).decode("utf-8")
        except Exception:
            continue
        stored_hash = hashlib.sha256(_fold(stored).encode("utf-8")).hexdigest()
        if stored_hash == wanted:
            return version
    return None


def _publishable(fact: AgroFact, evidence: AgroEvidence, version: AgroSourceVersion, source: AgroSource) -> bool:
    if fact.crop_id not in SUPPORTED_CROP_IDS:
        return False
    if fact.crop_id != evidence.crop_id or fact.production_system != evidence.production_system:
        return False
    if not fact.production_system or fact.crop_id == "rau_muong" and fact.production_system != "upland":
        return False
    try:
        resolve_fact_scope(
            dict(fact.fact_payload or {}),
            age_basis=fact.age_basis,
            age_min_days=fact.age_min_days,
            age_max_days=fact.age_max_days,
            stage_code=str((fact.fact_payload or {}).get("stage_code") or evidence.stage_code or "") or None,
        )
    except ValueError:
        return False
    return bool(evidence.statement.strip() and evidence.locator and version.content_hash and source.canonical_url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Operate the isolated Agro-RAG V2 storage only.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    provision_parser = subparsers.add_parser("provision", help="Create the dedicated V2 collection and object-prefix marker.")
    provision_parser.add_argument("--confirm-provision", action="store_true")
    indexes_parser = subparsers.add_parser(
        "ensure-payload-indexes",
        help="Add required payload indexes to an existing V2 collection only.",
    )
    indexes_parser.add_argument("--confirm-indexes", action="store_true")
    publish_parser = subparsers.add_parser("publish-approved", help="Embed approved V2 evidence into the dedicated collection.")
    publish_parser.add_argument("--confirm-publish", action="store_true")
    import_parser = subparsers.add_parser("import-review-candidates", help="Download validated public source assets for manual V2 review.")
    import_parser.add_argument("--manifest", type=Path, required=True)
    import_parser.add_argument("--confirm-import", action="store_true")
    import_parser.add_argument("--asset-cache-dir", type=Path, help="Reuse URL-keyed acquisitions only with manifest verified_sha256.")
    draft_parser = subparsers.add_parser(
        "draft-facts-from-staged-evidence",
        help="Create REVIEW_REQUIRED facts from existing V2 evidence; does not acquire or publish.",
    )
    draft_parser.add_argument("--manifest", type=Path, required=True)
    draft_parser.add_argument("--confirm-draft", action="store_true")
    curate_parser = subparsers.add_parser(
        "curate-release", help="Build a source-verified immutable view of published V2 records."
    )
    curate_parser.add_argument("--release-id", default="agro_curated_v1")
    curate_parser.add_argument("--output-dir", type=Path, default=Path(".runtime/agro_curated"))
    curate_parser.add_argument("--confirm-upload", action="store_true")
    curate_parser.add_argument("--approved-only", action="store_true", help="Seal only source-rights and project-approved facts.")
    curate_parser.add_argument("--backup-path", type=Path)
    normalize_parser = subparsers.add_parser("normalize-agronomy", help="Normalize existing V2 candidates; dry-run unless explicitly confirmed.")
    normalize_parser.add_argument("--confirm-normalize", action="store_true")
    normalize_parser.add_argument("--backup-path", type=Path)
    normalize_parser.add_argument("--actor", default="technical-normalization")
    args = parser.parse_args()
    if args.command == "normalize-agronomy":
        from app.services.agronomy.knowledge import normalize_candidates
        settings = get_settings()
        if settings.environment.lower() not in {"dev", "development", "local"}:
            parser.error("normalize-agronomy is restricted to development.")
        if args.confirm_normalize and (not args.backup_path or not args.backup_path.is_file() or args.backup_path.stat().st_size == 0):
            parser.error("--confirm-normalize requires a nonempty --backup-path; verify its restore before applying.")
        with SessionLocal() as session:
            result = normalize_candidates(session, settings.rag_v2_release_id, args.actor, dry_run=not args.confirm_normalize)
            if args.confirm_normalize:
                session.commit()
                result["rerun_proposal_count"] = normalize_candidates(session, settings.rag_v2_release_id, args.actor)["proposal_count"]
        print(json.dumps(result, ensure_ascii=False, default=str))
        return
    if args.command == "curate-release":
        settings = get_settings()
        if settings.environment.lower() not in {"dev", "development", "local"}:
            parser.error("curate-release is restricted to the development environment in this command.")
        if args.confirm_upload and (not args.backup_path or not args.backup_path.is_file()):
            parser.error("--confirm-upload requires an existing --backup-path.")
        if args.confirm_upload and not args.approved_only:
            parser.error("--confirm-upload requires --approved-only.")
        with SessionLocal() as session:
            files = build_curated_release(session, ObjectStore(), release_id=args.release_id,
                                          source_release_id=settings.rag_v2_release_id,
                                          approved_only=args.approved_only)
        destination = args.output_dir / args.release_id
        destination.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            target = destination / name
            if target.exists() and target.read_bytes() != content:
                parser.error(f"Refusing to overwrite an immutable local artifact: {target}")
            if not target.exists():
                target.write_bytes(content)
        result = {"release_id": args.release_id, "local_path": str(destination),
                  "fact_count": len(json.loads(files["manifest.json"])["fact_ids"]),
                  "uploaded": False}
        if args.confirm_upload:
            result.update(upload_curated_release(ObjectStore(), files, prefix=settings.rag_v2_storage_prefix))
            _load_active.cache_clear()
            _load_active(args.release_id, settings.rag_v2_release_id, settings.rag_v2_storage_prefix)
            result["uploaded"] = True
            result["loader_verified"] = True
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.command == "provision":
        if not args.confirm_provision:
            parser.error("provision requires --confirm-provision")
        print(provision())
        return
    if args.command == "ensure-payload-indexes":
        if not args.confirm_indexes:
            parser.error("ensure-payload-indexes requires --confirm-indexes")
        print(ensure_payload_indexes())
        return
    if args.command == "import-review-candidates":
        if not args.confirm_import:
            parser.error("import-review-candidates requires --confirm-import")
        print(json.dumps(import_review_candidates(args.manifest, asset_cache_dir=args.asset_cache_dir), ensure_ascii=False, default=str))
        return
    if args.command == "draft-facts-from-staged-evidence":
        if not args.confirm_draft:
            parser.error("draft-facts-from-staged-evidence requires --confirm-draft")
        print(json.dumps(draft_facts_from_staged_evidence(args.manifest), ensure_ascii=False, default=str))
        return
    if not args.confirm_publish:
        parser.error("publish-approved requires --confirm-publish")
    print(publish_approved())


if __name__ == "__main__":
    main()

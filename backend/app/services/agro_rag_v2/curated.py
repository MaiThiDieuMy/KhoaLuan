"""Immutable curated projection of the existing V2 release.

PostgreSQL remains the source of truth.  A curated release is only a sealed,
source-checked list of IDs and provenance written under the existing V2 MinIO
prefix.  Admin review and the V2 publisher remain the only way to publish data.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropCarePractice,
    CropEnvironmentRequirement, CropGrowthStage, CropProfile,
)
from app.services.agronomy.editor import fact_supports_row
from app.services.object_store import ObjectStore


CROPS = ("cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc")
ARTIFACTS = (
    "crop_profiles.json", "growth_stages.json", "environmental_requirements.json",
    "care_practices.json", "evidence_references.json", "coverage_report.json",
)
OPTIONAL_ARTIFACTS = ("growth_observations.json", "lifecycle_profiles.json")
RELEASE_SCHEMA = "agro-curated/v1"


class CuratedReleaseError(RuntimeError):
    """Fail closed when the active curated release is absent or inconsistent."""


def _review_index(session: Session, operation_type: str, key: str) -> dict[str, AdminOperation]:
    """Latest append-only Admin Review decision for each source or fact."""
    rows = session.scalars(select(AdminOperation).where(
        AdminOperation.operation_type == operation_type,
        AdminOperation.status == "completed",
    ).order_by(AdminOperation.created_at.desc(), AdminOperation.operation_id.desc())).all()
    result: dict[str, AdminOperation] = {}
    for row in rows:
        identifier = str((row.payload or {}).get(key) or "")
        if identifier and identifier not in result:
            result[identifier] = row
    return result


def _rights_valid(operation: AdminOperation | None, source_id: str, version: AgroSourceVersion) -> bool:
    payload = operation.payload if operation else {}
    return bool(payload.get("source_id") == source_id
                and payload.get("decision") == "RIGHTS_VERIFIED"
                and payload.get("proof_reference")
                and all(payload.get(key) is True for key in (
                    "snapshot_allowed", "quote_allowed", "embedding_allowed", "excerpt_publication_allowed"))
                and (payload.get("source_version_hashes") or {}).get(version.source_version_id) == version.content_hash)


def _fact_review_valid(operation: AdminOperation | None, fact: AgroFact,
                       evidence: AgroEvidence, version: AgroSourceVersion) -> bool:
    payload = operation.payload if operation else {}
    return bool(payload.get("decision") == "ACCEPT_FOR_PROJECT"
                and payload.get("fact_id") == fact.fact_id
                and payload.get("evidence_id") == evidence.evidence_id
                and payload.get("source_version_id") == version.source_version_id
                and payload.get("source_hash") == version.content_hash
                and payload.get("reason") and payload.get("applicability"))


def _json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       default=str) + "\n").encode("utf-8")


def _fold(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value).casefold()).strip()


def _snapshot_valid(version: AgroSourceVersion, evidence: AgroEvidence, store: ObjectStore) -> bool:
    """Check the immutable asset hash and exact statement against its extraction."""
    if not version.object_path or not version.extracted_text_path or not version.content_hash:
        return False
    raw = store.get_bytes(version.object_path)
    if hashlib.sha256(raw).hexdigest() != version.content_hash:
        return False
    extracted = store.get_bytes(version.extracted_text_path).decode("utf-8")
    return bool(evidence.statement.strip() and _fold(evidence.statement) in _fold(extracted))


def _structured_rows(session: Session, model: type, selected: dict[str, AgroFact],
                     source_release_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in session.scalars(select(model).where(
        model.release_id == source_release_id, model.review_status == "PUBLISHED"
    )).all():
        if isinstance(row, CropGrowthStage) and "record_kind:HARVEST_WINDOW" in (row.expected_changes or []):
            continue
        if isinstance(row, CropEnvironmentRequirement) and row.metric.startswith("SOIL"):
            continue
        fact = next((item for item in selected.values()
                     if item.evidence_id == row.evidence_id
                     and item.source_version_id == row.source_version_id
                     and item.crop_id == row.crop_id
                     and item.production_system == row.cultivation_system
                     and fact_supports_row(item, row)), None)
        if fact is None:
            continue
        values = {column.name: getattr(row, column.name) for column in row.__table__.columns}
        values["source_fact_id"] = fact.fact_id
        rows.append(values)
    return sorted(rows, key=lambda item: (item["crop_id"], item.get("stage_id") or "",
                                           item.get("requirement_id") or item.get("practice_id") or ""))


def build_curated_release(session: Session, store: ObjectStore, *, release_id: str,
                          source_release_id: str, approved_only: bool = False) -> dict[str, bytes]:
    """Build artifacts without mutating PostgreSQL, Qdrant or MinIO."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,79}", release_id):
        raise CuratedReleaseError("Curated release ID must be a simple versioned slug.")
    profiles = {row.crop_id: row for row in session.scalars(select(CropProfile)).all()
                if row.crop_id in CROPS}
    if set(profiles) != set(CROPS):
        raise CuratedReleaseError("All five crop identities must exist before building a release.")
    facts = session.scalars(select(AgroFact).where(AgroFact.release_id == source_release_id)
                            .order_by(AgroFact.fact_id)).all()
    audit: list[dict[str, Any]] = []
    selected: dict[str, AgroFact] = {}
    references: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    snapshot_cache: dict[tuple[str, str], bool] = {}
    version_text_cache: dict[str, str | None] = {}
    source_reviews = _review_index(session, "curated_source_rights", "source_id")
    fact_reviews = _review_index(session, "curated_fact_review", "fact_id")
    for fact in facts:
        evidence = session.get(AgroEvidence, fact.evidence_id)
        version = session.get(AgroSourceVersion, fact.source_version_id)
        source = session.get(AgroSource, version.source_id) if version else None
        status = "NEEDS_SOURCE_VERIFICATION"
        reason = "Missing or mismatched source, evidence or snapshot."
        if fact.review_status == "REJECTED":
            status, reason = "REJECTED", "Existing reviewer rejection is immutable for this release."
        elif fact.crop_id not in CROPS or fact.production_system != "upland":
            status, reason = "NOT_APPLICABLE", "Outside the five-crop upland study scope."
        elif (fact.fact_type.startswith("experimental_") or
              (source is not None and any(marker in str(
                  ((source.source_metadata or {}).get("validation") or {}).get("geography") or ""
              ).casefold() for marker in ("pot/nutrient-solution", "not a gia lai field protocol", "hydroponic")))):
            status, reason = "NOT_APPLICABLE", "Container or experimental protocol is not an outdoor field recommendation."
        elif not (evidence and version and source and evidence.locator and source.canonical_url
                  and evidence.crop_id == fact.crop_id
                  and evidence.production_system == fact.production_system
                  and evidence.source_version_id == version.source_version_id
                  and source.crop_id == fact.crop_id
                  and source.production_system == fact.production_system
                  and ((source.source_metadata or {}).get("validation") or {}).get("crop_identity_checked") is True):
            pass
        else:
            cache_key = (version.source_version_id, evidence.evidence_id)
            if cache_key not in snapshot_cache:
                try:
                    if version.source_version_id not in version_text_cache:
                        raw = store.get_bytes(version.object_path)
                        version_text_cache[version.source_version_id] = (
                            _fold(store.get_bytes(version.extracted_text_path).decode("utf-8"))
                            if hashlib.sha256(raw).hexdigest() == version.content_hash else None)
                    text = version_text_cache[version.source_version_id]
                    snapshot_cache[cache_key] = bool(text and evidence.statement.strip() and _fold(evidence.statement) in text)
                except Exception:
                    version_text_cache[version.source_version_id] = None
                    snapshot_cache[cache_key] = False
            if snapshot_cache[cache_key]:
                if fact.review_status != "PUBLISHED" or fact.published_at is None:
                    status, reason = "READY_FOR_REVIEW", "Source verified; fact still requires existing Admin Review."
                elif (evidence.review_status != "PUBLISHED"
                      or version.lifecycle_status != "PUBLISHED"
                      or source.lifecycle_status != "PUBLISHED"):
                    status, reason = "NEEDS_SOURCE_VERIFICATION", "Publication chain is incomplete."
                else:
                    key = (fact.crop_id, fact.production_system, fact.fact_type,
                           fact.age_basis, fact.age_min_days, fact.age_max_days,
                           _fold(evidence.statement),
                           _json_bytes({name: (fact.fact_payload or {}).get(name) for name in (
                               "structured_stage", "structured_requirement", "structured_practice", "normalized_observation")}))
                    source_review = source_reviews.get(source.source_id)
                    fact_review = fact_reviews.get(fact.fact_id)
                    rights_verified = _rights_valid(source_review, source.source_id, version)
                    project_reviewed = _fact_review_valid(fact_review, fact, evidence, version)
                    releasable = rights_verified and project_reviewed
                    if key in seen:
                        status, reason = "NOT_APPLICABLE", "Duplicate of an earlier source-backed release view."
                    else:
                        if not approved_only or releasable:
                            seen.add(key)
                        status = "ELIGIBLE_FOR_RELEASE" if releasable else "READY_FOR_REVIEW"
                        reason = ("Published chain, snapshot, source rights and project scope verified." if status == "ELIGIBLE_FOR_RELEASE"
                                  else "Published chain and snapshot verified; source rights or project scope still need review.")
                        if not approved_only or status == "ELIGIBLE_FOR_RELEASE":
                            selected[fact.fact_id] = fact
                        references.append({
                            "fact_id": fact.fact_id, "evidence_id": evidence.evidence_id,
                            "source_version_id": version.source_version_id, "source_id": source.source_id,
                            "crop_id": fact.crop_id, "production_system": fact.production_system,
                            "fact_type": fact.fact_type, "fact_payload": fact.fact_payload,
                            "age_basis": fact.age_basis, "age_min_days": fact.age_min_days,
                            "age_max_days": fact.age_max_days, "locator": evidence.locator,
                            "source_url": source.canonical_url, "source_title": source.title,
                            "source_sha256": version.content_hash,
                            "review_status": "PUBLISHED", "release_id": release_id,
                            "source_release_id": source_release_id,
                            "source_reuse_rights_verified": rights_verified,
                            "source_rights_review": ({"decision": source_review.payload.get("decision"),
                                                      "reviewer": source_review.actor,
                                                      "timestamp": source_review.completed_at,
                                                      "reason": source_review.payload.get("reason"),
                                                      "proof_reference": source_review.payload.get("proof_reference")}
                                                     if source_review else None),
                            "project_review": ({"decision": fact_review.payload.get("decision"),
                                                "reviewer": fact_review.actor,
                                                "timestamp": fact_review.completed_at,
                                                "reason": fact_review.payload.get("reason"),
                                                "applicability": fact_review.payload.get("applicability")}
                                               if fact_review else None),
                        })
        audit.append({"fact_id": fact.fact_id, "crop_id": fact.crop_id,
                      "review_status": fact.review_status, "classification": status,
                      "reason": reason})
    if approved_only:
        references = [item for item in references if item["fact_id"] in selected]
    if not selected:
        raise CuratedReleaseError("No source-verified published fact is eligible; refusing an empty release.")
    stages = _structured_rows(session, CropGrowthStage, selected, source_release_id)
    requirements = _structured_rows(session, CropEnvironmentRequirement, selected, source_release_id)
    practices = _structured_rows(session, CropCarePractice, selected, source_release_id)
    observations = []
    for fact in selected.values():
        observation = (fact.fact_payload or {}).get("normalized_observation")
        if isinstance(observation, dict) and observation:
            observations.append({"observation_id": fact.fact_id, "crop_id": fact.crop_id,
                "source_fact_id": fact.fact_id, "evidence_id": fact.evidence_id,
                "source_version_id": fact.source_version_id, "production_system": fact.production_system,
                "review_status": fact.review_status, "release_id": release_id,
                "observation": observation, "applicability": (fact.fact_payload or {}).get("applicability"),
                "limitations": (fact.fact_payload or {}).get("limitations")})
    crop_data = []
    for crop_id in CROPS:
        profile = profiles[crop_id]
        crop_data.append({
            "crop_id": crop_id, "name_vi": profile.name_vi,
            "scientific_name": profile.scientific_name,
            "aliases": profile.aliases, "cultivation_systems": profile.cultivation_systems,
            "propagation_methods": profile.propagation_methods, "varieties": profile.varieties,
            "reference_notes": profile.reference_notes, "identity_only": True,
            "source_fact_id": None, "release_id": release_id,
        })
    coverage = {crop_id: {
        "published_facts": sum(item.crop_id == crop_id for item in selected.values()),
        "published_stages": sum(item["crop_id"] == crop_id for item in stages),
        "published_requirements": sum(item["crop_id"] == crop_id for item in requirements),
        "published_practices": sum(item["crop_id"] == crop_id for item in practices),
        "published_observations": sum(item["crop_id"] == crop_id for item in observations),
    } for crop_id in CROPS}
    from app.services.agronomy.knowledge import load_knowledge
    from app.services.agronomy.lifecycle import build_lifecycle_profiles
    lifecycle_knowledge = load_knowledge(session, source_release_id, "published")
    lifecycle_knowledge["records"] = [row for row in lifecycle_knowledge["records"] if row["fact_id"] in selected]
    lifecycle_knowledge["practices"] = [row for row in lifecycle_knowledge["practices"] if row["practice_id"] in {item["practice_id"] for item in practices}]
    lifecycle_profiles = build_lifecycle_profiles(lifecycle_knowledge, crop_data)
    payloads: dict[str, Any] = {
        "crop_profiles.json": crop_data,
        "growth_stages.json": stages,
        "growth_observations.json": observations,
        "lifecycle_profiles.json": lifecycle_profiles,
        "environmental_requirements.json": requirements,
        "care_practices.json": practices,
        "evidence_references.json": sorted(references, key=lambda item: item["fact_id"]),
        "coverage_report.json": {"by_crop": coverage, "fact_dispositions": audit,
                                 "review_level": "PROJECT_REVIEWED" if approved_only else "TECHNICALLY_VERIFIED",
                                 "agronomically_validated": False},
    }
    artifact_names = ARTIFACTS + OPTIONAL_ARTIFACTS
    files = {name: _json_bytes(payloads[name]) for name in artifact_names}
    manifest = {
        "schema_version": RELEASE_SCHEMA, "release_id": release_id,
        "source_release_id": source_release_id, "status": "SEALED" if approved_only else "DRAFT_REVIEW",
        "review_level": "PROJECT_REVIEWED" if approved_only else "TECHNICALLY_VERIFIED", "agronomically_validated": False,
        "source_reuse_rights_verified": all(item["source_reuse_rights_verified"] for item in references),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "fact_ids": sorted(selected),
        "stage_ids": sorted(item["stage_id"] for item in stages),
        "requirement_ids": sorted(item["requirement_id"] for item in requirements),
        "practice_ids": sorted(item["practice_id"] for item in practices),
        "observation_ids": sorted(item["observation_id"] for item in observations),
        "files": {name: hashlib.sha256(files[name]).hexdigest() for name in artifact_names},
    }
    files["manifest.json"] = _json_bytes(manifest)
    return files


def upload_curated_release(store: ObjectStore, files: dict[str, bytes], *, prefix: str) -> dict[str, Any]:
    """Write components immutably and manifest last; activation is separate."""
    manifest = json.loads(files["manifest.json"])
    if (manifest.get("status") != "SEALED"
            or manifest.get("review_level") not in {"PROJECT_REVIEWED", "AGRONOMICALLY_VALIDATED"}
            or manifest.get("source_reuse_rights_verified") is not True):
        raise CuratedReleaseError("Project approval and source reuse rights are required before upload.")
    references = json.loads(files["evidence_references.json"])
    if (sorted(item["fact_id"] for item in references) != manifest.get("fact_ids")
            or not all(item.get("source_reuse_rights_verified") is True
                       and (item.get("project_review") or {}).get("decision") == "ACCEPT_FOR_PROJECT"
                       and (item.get("source_rights_review") or {}).get("decision") == "RIGHTS_VERIFIED"
                       for item in references)):
        raise CuratedReleaseError("Every released fact needs matching source rights and project review.")
    release_id = manifest["release_id"]
    base = f"{prefix.strip('/')}/curated/{release_id}"
    artifact_names = ARTIFACTS + tuple(name for name in OPTIONAL_ARTIFACTS if name in manifest["files"])
    # Preflight the entire immutable bundle before writing its first object.
    for name in artifact_names:
        if hashlib.sha256(files[name]).hexdigest() != manifest["files"][name]:
            raise CuratedReleaseError(f"Artifact hash mismatch: {name}.")
    for name in artifact_names:
        store.put_immutable_bytes(f"{base}/{name}", files[name], "application/json")
    store.put_immutable_bytes(f"{base}/manifest.json", files["manifest.json"], "application/json")
    return {"release_id": release_id, "object_prefix": base,
            "manifest_sha256": hashlib.sha256(files["manifest.json"]).hexdigest(),
            "fact_count": len(manifest["fact_ids"])}


@lru_cache(maxsize=8)
def _load_active(release_id: str, source_release_id: str, prefix: str) -> dict[str, Any]:
    store = ObjectStore()
    base = f"{prefix.strip('/')}/curated/{release_id}"
    try:
        manifest = json.loads(store.get_bytes(f"{base}/manifest.json"))
        if (manifest.get("schema_version") != RELEASE_SCHEMA
                or manifest.get("release_id") != release_id
                or manifest.get("source_release_id") != source_release_id
                or manifest.get("status") != "SEALED"
                or manifest.get("review_level") not in {"PROJECT_REVIEWED", "AGRONOMICALLY_VALIDATED"}
                or manifest.get("source_reuse_rights_verified") is not True):
            raise CuratedReleaseError("Active curated manifest has the wrong identity or state.")
        artifacts = {}
        for name in ARTIFACTS + tuple(name for name in OPTIONAL_ARTIFACTS if name in manifest.get("files", {})):
            content = store.get_bytes(f"{base}/{name}")
            if hashlib.sha256(content).hexdigest() != manifest["files"][name]:
                raise CuratedReleaseError(f"Active curated artifact hash mismatch: {name}.")
            artifacts[name] = json.loads(content)
        if not manifest.get("fact_ids"):
            raise CuratedReleaseError("Active curated release contains no facts.")
        references = artifacts["evidence_references.json"]
        if (sorted(item["fact_id"] for item in references) != manifest["fact_ids"]
                or not all(item.get("source_reuse_rights_verified") is True
                           and (item.get("project_review") or {}).get("decision") == "ACCEPT_FOR_PROJECT"
                           for item in references)):
            raise CuratedReleaseError("Active curated fact approvals are incomplete.")
        manifest["_artifacts"] = artifacts
        return manifest
    except CuratedReleaseError:
        raise
    except Exception as error:
        raise CuratedReleaseError("Active curated release is malformed.") from error


def active_curated_release(settings: Any) -> dict[str, Any] | None:
    """An empty setting retains the current V2 reader until explicit activation."""
    release_id = getattr(settings, "agro_curated_release_id", None)
    if not release_id:
        return None
    return _load_active(release_id, settings.rag_v2_release_id, settings.rag_v2_storage_prefix)

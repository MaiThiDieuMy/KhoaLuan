"""Explicit, auditable admin workflow for source-bound agronomic records."""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropCarePractice,
    CropEnvironmentRequirement, CropGrowthStage, CropProfile,
)


KINDS = {
    "stages": (CropGrowthStage, "stage_id"),
    "requirements": (CropEnvironmentRequirement, "requirement_id"),
    "practices": (CropCarePractice, "practice_id"),
}


def fact_supports_row(fact: AgroFact, row: Any) -> bool:
    """A generic V2 statement is not a numeric threshold or care instruction."""
    if isinstance(row, CropGrowthStage):
        key = "structured_stage"
        fields = ("stage_code", "age_basis", "age_min_day", "age_max_day", "cultivation_system", "variety")
        guarded_fields = ("morphological_indicators", "expected_changes")
    elif isinstance(row, CropEnvironmentRequirement):
        key = "structured_requirement"
        fields = ("metric", "value_min", "value_max", "unit", "statistic", "temporal_basis",
                  "exposure_duration_hours", "measurement_height_m", "reference_kind",
                  "cultivation_system", "variety")
        guarded_fields = ("stage_id", "applicability_conditions")
    elif isinstance(row, CropCarePractice):
        key = "structured_practice"
        fields = ("practice_type", "trigger_type", "trigger_conditions", "recommended_action",
                  "cultivation_system", "variety")
        guarded_fields = ("stage_id", "preconditions", "contraindications", "dosage_if_verified", "timing", "frequency", "application_method")
    else:
        return False
    assertion = (fact.fact_payload or {}).get(key)
    return (isinstance(assertion, dict)
            and all(field in assertion and assertion[field] == getattr(row, field) for field in fields)
            # Older assertions with no extra constraints remain readable. A
            # nonempty constraint or dosage must be explicitly source-bound.
            and all(assertion.get(field) == getattr(row, field) if getattr(row, field) not in (None, [], {})
                    else assertion.get(field) in (None, [], {}) for field in guarded_fields))


def _evidence(session: Session, crop_id: str, evidence_id: str, cultivation_system: str | None) -> AgroEvidence:
    evidence = session.get(AgroEvidence, evidence_id)
    if evidence is None or evidence.crop_id != crop_id:
        raise ValueError("Evidence does not exist for this crop.")
    if cultivation_system and evidence.production_system != cultivation_system:
        raise ValueError("Evidence cultivation system does not match the draft.")
    return evidence


def _validate_scope(session: Session, kind: str, data: dict[str, Any]) -> None:
    if kind == "stages" and (data.get("age_min_day") is None or data.get("age_max_day") is None
                             or data["age_max_day"] < data["age_min_day"]):
        raise ValueError("A stage needs ordered source-backed minimum and maximum ages.")
    if kind == "stages":
        for criterion in data.get("morphological_indicators", []):
            if not isinstance(criterion, dict):
                continue
            minimum, maximum = criterion.get("min"), criterion.get("max")
            if minimum is None and maximum is None or minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError("Morphology criteria require ordered source-backed bounds.")
    if kind == "requirements":
        if str(data.get("metric", "")).upper().startswith("SOIL"):
            raise ValueError("Soil requirements are outside the weather advisory scope.")
        bounds = (data.get("value_min"), data.get("value_max"))
        if any(value is not None and not math.isfinite(value) for value in bounds):
            raise ValueError("Requirement bounds must be finite numbers.")
        if bounds[0] is not None and bounds[1] is not None and bounds[0] > bounds[1]:
            raise ValueError("Requirement minimum must not exceed maximum.")
    stage_id = data.get("stage_id")
    if stage_id:
        stage = session.get(CropGrowthStage, stage_id)
        if stage is None or stage.crop_id != data["crop_id"]:
            raise ValueError("Stage does not exist for this crop.")
        if data.get("cultivation_system") and stage.cultivation_system and stage.cultivation_system != data["cultivation_system"]:
            raise ValueError("Stage cultivation system does not match the draft.")


def create_draft(session: Session, kind: str, data: dict[str, Any], release_id: str, actor: str) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError("Unknown agronomic record type.")
    if session.get(CropProfile, data["crop_id"]) is None:
        raise ValueError("Crop profile is missing; apply the additive migration first.")
    _validate_scope(session, kind, data)
    evidence = _evidence(session, data["crop_id"], data["evidence_id"], data.get("cultivation_system"))
    model, key = KINDS[kind]
    row = model(**data, source_version_id=evidence.source_version_id,
                release_id=release_id, review_status="REVIEW_REQUIRED")
    session.add(row)
    session.flush()
    identifier = getattr(row, key)
    session.add(AdminOperation(operation_type="agronomy_draft", status="completed", actor=actor,
                               payload={"kind": kind, "record_id": identifier, "evidence_id": evidence.evidence_id},
                               progress={}, completed_at=datetime.now(timezone.utc)))
    session.commit()
    return {"kind": kind, "record_id": identifier, "review_status": "REVIEW_REQUIRED", "release_id": release_id}


def review_draft(session: Session, kind: str, record_id: str, decision: str, note: str,
                 release_id: str, actor: str, *, commit: bool = True,
                 applicability: str | None = None) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError("Unknown agronomic record type.")
    model, _ = KINDS[kind]
    row = session.get(model, record_id)
    if row is None:
        raise LookupError("Agronomic record not found.")
    if row.review_status != "REVIEW_REQUIRED":
        raise ValueError("Only pending records can be reviewed.")
    if row.release_id != release_id:
        raise ValueError("Record belongs to another release.")
    if decision == "PUBLISHED":
        if kind == "stages" and "record_kind:HARVEST_WINDOW" in (row.expected_changes or []):
            raise ValueError("A harvest window is not a growth-stage interval.")
        if not row.cultivation_system:
            raise ValueError("A published record must name the evidence cultivation system.")
        evidence = _evidence(session, row.crop_id, row.evidence_id, row.cultivation_system)
        if evidence.review_status not in {"APPROVED", "PUBLISHED"} or evidence.source_version_id != row.source_version_id:
            raise ValueError("Evidence is not approved for this source version.")
        facts = session.scalars(select(AgroFact).where(
            AgroFact.evidence_id == row.evidence_id,
            AgroFact.source_version_id == row.source_version_id,
            AgroFact.crop_id == row.crop_id,
            AgroFact.production_system == row.cultivation_system,
            AgroFact.release_id == release_id,
            AgroFact.review_status == "PUBLISHED",
            AgroFact.published_at.is_not(None),
        )).all()
        if not any(fact_supports_row(fact, row) for fact in facts):
            raise ValueError("Publish a reviewed V2 fact that explicitly supports every structured field first.")
        source_facts = [fact for fact in facts if fact_supports_row(fact, row)]
        context = publication_context(session, source_facts[0], require_published=True)
        if kind != "stages" and row.stage_id:
            stage = session.get(CropGrowthStage, row.stage_id)
            if stage is None or stage.review_status != "PUBLISHED":
                raise ValueError("Referenced growth stage is not published.")
        _validate_scope(session, kind, {column.name: getattr(row, column.name) for column in row.__table__.columns})
        if kind == "requirements":
            reference_only = (row.reference_kind in {"REFERENCE", "QUALITATIVE", "EXPERIMENTAL"}
                              and (row.applicability_conditions or {}).get("forecast_comparison_eligible") is False)
            if row.value_min is None and row.value_max is None and not reference_only:
                raise ValueError("An unbounded requirement must be an explicit reference-only record.")
            unspecified = any(not value or "UNSPECIFIED" in value.upper() for value in (row.statistic, row.temporal_basis))
            if unspecified and not reference_only:
                raise ValueError("A requirement without statistic or time window can only be published as reference-only.")
    elif decision != "REJECTED":
        raise ValueError("Review status must be PUBLISHED or REJECTED.")
    row.review_status = decision
    evidence = session.get(AgroEvidence, row.evidence_id) if row.evidence_id else None
    version = session.get(AgroSourceVersion, row.source_version_id) if row.source_version_id else None
    source = session.get(AgroSource, version.source_id) if version else None
    session.add(AdminOperation(operation_type="agronomy_review", status="completed", actor=actor,
                               payload={"kind": kind, "record_id": record_id, "decision": decision,
                                        "evidence_id": row.evidence_id, "note": note, "reason": note,
                                        "applicability": applicability, "release_id": release_id,
                                        "source_id": source.source_id if source else None,
                                        "source_url": source.canonical_url if source else None,
                                        "source_version_id": row.source_version_id,
                                        "source_hash": version.content_hash if version else None,
                                        "fact_ids": [fact.fact_id for fact in source_facts] if decision == "PUBLISHED" else [],
                                        "locator": evidence.locator if evidence else None},
                               progress={}, completed_at=datetime.now(timezone.utc)))
    if commit:
        session.commit()
    else:
        session.flush()
    return {"kind": kind, "record_id": record_id, "review_status": decision, "release_id": release_id}


def publication_context(session: Session, fact: AgroFact, *, require_published: bool = False) -> dict[str, Any]:
    """Verify source provenance and the latest explicit reuse permission proof.

    Source/evidence approval is performed separately by the existing repository.
    This gate never changes a status or grants a permission.
    """
    from app.services.agro_rag_v2.curated import _review_index, _rights_valid

    evidence = session.get(AgroEvidence, fact.evidence_id)
    version = session.get(AgroSourceVersion, fact.source_version_id)
    source = session.get(AgroSource, version.source_id) if version else None
    if not evidence or not version or not source:
        raise ValueError("Publication requires the complete source/version/evidence/fact chain.")
    statuses = (fact.review_status, evidence.review_status, version.lifecycle_status, source.lifecycle_status)
    if any(value in {"REJECTED", "SUPERSEDED"} for value in statuses):
        raise ValueError("Rejected or superseded knowledge cannot be published.")
    if (fact.source_version_id != evidence.source_version_id or not fact.production_system
            or evidence.crop_id != fact.crop_id or source.crop_id != fact.crop_id
            or evidence.production_system != fact.production_system or source.production_system != fact.production_system):
        raise ValueError("Publication source provenance does not match crop, production system or version.")
    url = urlparse(source.canonical_url or "")
    if (not evidence.statement or not evidence.locator or not version.object_path
            or not re.fullmatch(r"[0-9a-fA-F]{64}", version.content_hash or "")
            or url.scheme not in {"https", "http"} or not url.netloc):
        raise ValueError("Publication needs an exact evidence locator, source URL and immutable snapshot hash/path.")
    if require_published and (any(value != "PUBLISHED" for value in statuses) or fact.published_at is None):
        raise ValueError("Publish every source/version/evidence/fact link before its structured record.")
    if not require_published and (fact.review_status != "APPROVED"
            or any(value not in {"APPROVED", "PUBLISHED"} for value in statuses[1:])):
        raise ValueError("A fact publication requires explicit fact approval and an approved source/version/evidence chain.")
    rights = _review_index(session, "curated_source_rights", "source_id").get(source.source_id)
    if not _rights_valid(rights, source.source_id, version):
        raise ValueError("Publishing requires matching source reuse rights with a proof reference and four explicit permissions.")
    return {"fact_id": fact.fact_id, "evidence_id": evidence.evidence_id,
            "source_version_id": version.source_version_id, "source_id": source.source_id,
            "source_hash": version.content_hash, "source_url": source.canonical_url, "locator": evidence.locator}


def review_records_batch(session: Session, items: list[dict[str, str]], *, release_id: str,
                         actor: str, reason: str, applicability: str) -> dict[str, Any]:
    """Apply explicit review decisions atomically; the caller commits or rolls back.

    PUBLISHED never implies APPROVED. A fact must already be approved, and a
    structured row must already have a matching published structural assertion.
    """
    from app.repositories.agro_rag_v2 import AgroRagV2Repository

    if not actor.strip() or len(reason.strip()) < 8 or len(applicability.strip()) < 8:
        raise ValueError("Review requires an identified actor, reason and applicability statement.")
    if not items or len({(item["kind"], item["record_id"]) for item in items}) != len(items):
        raise ValueError("A review batch requires distinct records.")
    repository = AgroRagV2Repository(session)
    reviewed = []
    for item in items:
        kind, identifier, decision = item["kind"], item["record_id"], item["decision"]
        if kind in KINDS:
            if decision not in {"PUBLISHED", "REJECTED"}:
                raise ValueError("Structured records support PUBLISHED or REJECTED, not APPROVED.")
            reviewed.append(review_draft(session, kind, identifier, decision, reason, release_id, actor,
                                          commit=False, applicability=applicability))
            continue
        if kind not in {"evidence", "facts"}:
            raise ValueError("Unknown agronomic review record type.")
        model = AgroEvidence if kind == "evidence" else AgroFact
        row = session.get(model, identifier)
        if row is None:
            raise LookupError("A review batch record was not found.")
        if row.review_status not in {"REVIEW_REQUIRED", "APPROVED"}:
            raise ValueError("Published, rejected and superseded records cannot be reviewed again.")
        if kind == "facts" and row.release_id != release_id:
            raise ValueError("A review batch fact belongs to another release.")
        if kind == "evidence" and decision not in {"APPROVED", "REJECTED"}:
            raise ValueError("Evidence supports APPROVED or REJECTED; publish its approved fact separately.")
        if kind == "facts" and decision not in {"APPROVED", "PUBLISHED", "REJECTED"}:
            raise ValueError("Unsupported fact review decision.")
        evidence = row if kind == "evidence" else session.get(AgroEvidence, row.evidence_id)
        version = session.get(AgroSourceVersion, row.source_version_id)
        source = session.get(AgroSource, version.source_id) if version else None
        if decision != "REJECTED" and (not evidence or not version or not source
                or version.source_id != source.source_id or evidence.source_version_id != version.source_version_id
                or any(value in {"REJECTED", "SUPERSEDED"} for value in (evidence.review_status, version.lifecycle_status, source.lifecycle_status))
                or evidence.crop_id != row.crop_id or source.crop_id != row.crop_id
                or evidence.production_system != row.production_system or source.production_system != row.production_system):
            raise ValueError("Review approval requires matching, non-rejected source provenance.")
        if kind == "evidence":
            repository.review_evidence(identifier, status=decision, reviewer=actor, notes=reason)
        elif decision == "PUBLISHED":
            publication_context(session, row)
            repository.publish_fact(identifier, release_id=release_id, reviewer=actor)
        else:
            repository.review_fact(identifier, status=decision, reviewer=actor, notes=reason)
        context = {"kind": kind, "record_id": identifier, "decision": decision, "reason": reason,
                   "applicability": applicability, "release_id": release_id,
                   "fact_id": row.fact_id if kind == "facts" else None,
                   "evidence_id": evidence.evidence_id if evidence else None,
                   "source_version_id": row.source_version_id, "source_id": source.source_id if source else None,
                   "source_hash": version.content_hash if version else None, "source_url": source.canonical_url if source else None,
                   "locator": evidence.locator if evidence else None}
        session.add(AdminOperation(operation_type="agronomy_review", status="completed", actor=actor,
                                   payload=context, progress={}, completed_at=datetime.now(timezone.utc)))
        if kind == "facts":
            session.add(AdminOperation(operation_type="curated_fact_review", status="completed", actor=actor,
                payload={**context, "decision": "REJECT_FOR_PROJECT" if decision == "REJECTED" else "ACCEPT_FOR_PROJECT"},
                progress={}, completed_at=datetime.now(timezone.utc)))
        session.flush()
        reviewed.append({"kind": kind, "record_id": identifier, "review_status": row.review_status})
    operation = AdminOperation(operation_type="agronomy_review_batch", status="completed", actor=actor,
        payload={"release_id": release_id, "reason": reason, "applicability": applicability, "items": items},
        progress={}, result={"items": reviewed}, completed_at=datetime.now(timezone.utc))
    session.add(operation)
    session.flush()
    return {"operation_id": operation.operation_id, "release_id": release_id,
            "reviewer": actor, "timestamp": operation.completed_at, "items": reviewed}

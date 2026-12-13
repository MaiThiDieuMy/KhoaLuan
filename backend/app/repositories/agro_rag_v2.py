from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AgroEvidence, AgroFact, AgroIngestRun, AgroSource, AgroSourceVersion
from app.services.agro_rag_v2.retrieval import SUPPORTED_CROP_IDS, resolve_fact_scope


LIFECYCLE_STATUSES = frozenset({
    "DISCOVERED", "EXTRACTED", "REVIEW_REQUIRED", "APPROVED", "PUBLISHED", "REJECTED", "SUPERSEDED",
})
REVIEWABLE_STATUSES = frozenset({"REVIEW_REQUIRED", "APPROVED", "REJECTED", "PUBLISHED"})


@lru_cache(maxsize=1)
def _review_recommendations() -> dict[str, dict[str, str]]:
    """Load audit proposals without changing a fact's human-review state."""
    path = Path(__file__).resolve().parents[3] / "configs" / "rag_sources" / "agro_rag_v2_fact_review_recommendations.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("recommendations", [])
    except (OSError, ValueError, TypeError):
        return {}
    return {
        str(row["fact_id"]): {
            "proposed_decision": str(row["proposed_decision"]),
            "reason": str(row["reason"]),
            "weather_usefulness": str(row["weather_usefulness"]),
        }
        for row in rows
        if isinstance(row, dict)
        and all(isinstance(row.get(key), str) and row[key].strip() for key in ("fact_id", "proposed_decision", "reason", "weather_usefulness"))
    }


class AgroRagV2Repository:
    """Persistence boundary for V2 review state; V1 tables are never queried."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def register_candidate(
        self,
        *,
        title: str,
        canonical_url: str,
        crop_id: str,
        production_system: str,
        source_org: str | None = None,
        source_type: str = "web",
        source_metadata: dict | None = None,
    ) -> AgroSource:
        self._validate_scope(crop_id, production_system)
        existing = self.session.scalar(
            select(AgroSource).where(
                AgroSource.canonical_url == canonical_url,
                AgroSource.crop_id == crop_id,
                AgroSource.production_system == production_system,
            )
        )
        if existing:
            return existing
        item = AgroSource(
            title=title.strip(),
            canonical_url=canonical_url.strip(),
            crop_id=crop_id,
            production_system=production_system.strip().lower(),
            source_org=source_org.strip() if source_org else None,
            source_type=source_type,
            lifecycle_status="DISCOVERED",
            source_metadata=source_metadata or {},
        )
        self.session.add(item)
        self.session.flush()
        return item

    def review_evidence(self, evidence_id: str, *, status: str, reviewer: str, notes: str | None = None) -> AgroEvidence:
        if status not in REVIEWABLE_STATUSES:
            raise ValueError(f"Unsupported V2 review status: {status}")
        evidence = self.session.get(AgroEvidence, evidence_id)
        if evidence is None:
            raise LookupError("V2 evidence was not found.")
        evidence.review_status = status
        evidence.reviewer = reviewer[:120]
        evidence.reviewed_at = datetime.now(timezone.utc)
        evidence.review_notes = notes
        source_version = self.session.get(AgroSourceVersion, evidence.source_version_id)
        if source_version:
            # A new excerpt may need review on a version that already backs
            # published facts. Its review cannot revoke that publication.
            if status == "APPROVED" and source_version.lifecycle_status != "PUBLISHED":
                source_version.lifecycle_status = status
            source = self.session.get(AgroSource, source_version.source_id)
            if source:
                if status == "APPROVED" and source.lifecycle_status != "PUBLISHED":
                    source.lifecycle_status = status
                source.updated_at = datetime.now(timezone.utc)
        return evidence

    def create_fact(
        self,
        evidence_id: str,
        *,
        release_id: str,
        fact_type: str,
        fact_payload: dict[str, Any],
    ) -> AgroFact:
        """Create a review-required fact draft from source-bounded evidence.

        Scope and citation provenance are copied from the evidence rather than
        accepted from the caller. This prevents an admin form from widening a
        source's crop, production-system, or age applicability.
        """
        evidence = self.session.get(AgroEvidence, evidence_id)
        if evidence is None:
            raise LookupError("V2 evidence was not found.")
        if evidence.review_status in {"REJECTED", "SUPERSEDED"}:
            raise ValueError("A fact cannot be drafted from rejected or superseded evidence.")
        source_version = self.session.get(AgroSourceVersion, evidence.source_version_id)
        if source_version is None:
            raise ValueError("The V2 evidence source version is missing.")
        normalized_type = fact_type.strip()
        if not normalized_type:
            raise ValueError("fact_type is required.")
        existing = self.session.scalar(
            select(AgroFact).where(
                AgroFact.evidence_id == evidence.evidence_id,
                AgroFact.release_id == release_id,
                AgroFact.fact_type == normalized_type,
            )
        )
        if existing is not None:
            raise ValueError("A fact of this type already exists for this evidence and release.")
        payload = _validate_fact_payload(fact_payload)
        fact_scope = resolve_fact_scope(
            payload,
            age_basis=evidence.age_basis,
            age_min_days=evidence.age_min_days,
            age_max_days=evidence.age_max_days,
            stage_code=getattr(evidence, "stage_code", None),
        )
        # Citation and statement are immutable provenance, not caller input.
        payload["fact_scope"] = fact_scope
        if getattr(evidence, "stage_code", None):
            payload["stage_code"] = evidence.stage_code
        payload["citation_locator"] = dict(evidence.locator)
        payload["evidence_statement"] = evidence.statement
        fact = AgroFact(
            evidence_id=evidence.evidence_id,
            source_version_id=source_version.source_version_id,
            crop_id=evidence.crop_id,
            production_system=evidence.production_system,
            release_id=release_id,
            fact_type=normalized_type,
            fact_payload=payload,
            age_basis=evidence.age_basis,
            age_min_days=evidence.age_min_days,
            age_max_days=evidence.age_max_days,
            # Importing or drafting a fact is not a review decision.  Evidence
            # and fact approval are intentionally separate human actions.
            review_status="REVIEW_REQUIRED",
        )
        self.session.add(fact)
        self.session.flush()
        return fact

    def review_fact(self, fact_id: str, *, status: str, reviewer: str, notes: str | None = None) -> AgroFact:
        """Apply a human review decision without silently promoting evidence.

        A fact can be approved only after its source evidence has independently
        been approved.  Reviewer audit information lives inside the V2 JSON
        payload so this remains additive to the already-applied V2 schema.
        """
        if status not in {"APPROVED", "REJECTED"}:
            raise ValueError("A fact review status must be APPROVED or REJECTED.")
        fact = self.session.get(AgroFact, fact_id)
        if fact is None:
            raise LookupError("V2 fact was not found.")
        if fact.review_status not in {"REVIEW_REQUIRED", "APPROVED"}:
            raise ValueError("Only a review-required or approved fact can receive this review decision.")
        evidence = self.session.get(AgroEvidence, fact.evidence_id)
        if evidence is None:
            raise ValueError("The V2 fact evidence is missing.")
        if status == "APPROVED" and evidence.review_status not in {"APPROVED", "PUBLISHED"}:
            raise ValueError("Approve the cited evidence before approving its fact draft.")
        payload = dict(fact.fact_payload or {})
        payload["review"] = {
            "status": status,
            "reviewer": reviewer[:120],
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "notes": notes,
        }
        fact.fact_payload = payload
        fact.review_status = status
        return fact

    def review_facts_batch(
        self, fact_ids: list[str], *, status: str, reviewer: str, notes: str | None = None
    ) -> list[AgroFact]:
        """Validate an entire batch before changing any item in it."""
        unique_ids = list(dict.fromkeys(fact_ids))
        if not unique_ids:
            raise ValueError("At least one fact_id is required.")
        facts = [self.session.get(AgroFact, fact_id) for fact_id in unique_ids]
        if any(fact is None for fact in facts):
            raise LookupError("One or more V2 facts were not found.")
        # Run all preconditions first to prevent a partially-reviewed batch.
        for fact in facts:
            assert fact is not None
            if fact.review_status not in {"REVIEW_REQUIRED", "APPROVED"}:
                raise ValueError("All batch facts must be review-required or approved.")
            evidence = self.session.get(AgroEvidence, fact.evidence_id)
            if evidence is None:
                raise ValueError("A batch fact evidence row is missing.")
            if status == "APPROVED" and evidence.review_status not in {"APPROVED", "PUBLISHED"}:
                raise ValueError("Approve every cited evidence item before approving this fact batch.")
        return [self.review_fact(fact.fact_id, status=status, reviewer=reviewer, notes=notes) for fact in facts if fact]

    def publish_fact(self, fact_id: str, *, release_id: str, reviewer: str) -> AgroFact:
        fact = self.session.get(AgroFact, fact_id)
        if fact is None:
            raise LookupError("V2 fact was not found.")
        evidence = self.session.get(AgroEvidence, fact.evidence_id)
        if evidence is None or evidence.review_status not in {"APPROVED", "PUBLISHED"}:
            raise ValueError("A fact can be published only from APPROVED evidence.")
        if fact.review_status != "APPROVED":
            raise ValueError("A fact can be published only after explicit fact approval.")
        if fact.release_id != release_id:
            raise ValueError("A fact may be published only in its own release.")
        fact.review_status = "PUBLISHED"
        fact.published_at = datetime.now(timezone.utc)
        evidence.review_status = "PUBLISHED"
        evidence.reviewer = reviewer[:120]
        evidence.reviewed_at = datetime.now(timezone.utc)
        source_version = self.session.get(AgroSourceVersion, fact.source_version_id)
        if source_version:
            source_version.lifecycle_status = "PUBLISHED"
            source = self.session.get(AgroSource, source_version.source_id)
            if source:
                source.lifecycle_status = "PUBLISHED"
                source.updated_at = datetime.now(timezone.utc)
        return fact

    def dashboard(self, release_id: str) -> dict[str, object]:
        sources_by_status = {
            str(status): int(count)
            for status, count in self.session.execute(
                select(AgroSource.lifecycle_status, func.count()).group_by(AgroSource.lifecycle_status)
            )
        }
        evidence_by_status = {
            str(status): int(count)
            for status, count in self.session.execute(
                select(AgroEvidence.review_status, func.count()).group_by(AgroEvidence.review_status)
            )
        }
        facts_by_status = {
            str(status): int(count)
            for status, count in self.session.execute(
                select(AgroFact.review_status, func.count())
                .where(AgroFact.release_id == release_id)
                .group_by(AgroFact.review_status)
            )
        }
        latest = self.session.scalar(
            select(AgroIngestRun)
            .where(AgroIngestRun.release_id == release_id)
            .order_by(AgroIngestRun.started_at.desc())
            .limit(1)
        )
        candidates = list(
            self.session.scalars(
                select(AgroSource)
                .where(AgroSource.lifecycle_status.in_(("DISCOVERED", "EXTRACTED", "REVIEW_REQUIRED")))
                .order_by(AgroSource.updated_at.desc())
                .limit(50)
            ).all()
        )
        evidence_queue = list(
            self.session.execute(
                select(AgroEvidence, AgroSource)
                .join(AgroSourceVersion, AgroEvidence.source_version_id == AgroSourceVersion.source_version_id)
                .join(AgroSource, AgroSourceVersion.source_id == AgroSource.source_id)
                .where(AgroEvidence.review_status == "REVIEW_REQUIRED")
                .order_by(AgroEvidence.created_at.asc())
                .limit(50)
            ).all()
        )
        fact_draft_queue = list(
            self.session.execute(
                select(AgroEvidence, AgroSource)
                .join(AgroSourceVersion, AgroEvidence.source_version_id == AgroSourceVersion.source_version_id)
                .join(AgroSource, AgroSourceVersion.source_id == AgroSource.source_id)
                .where(AgroEvidence.review_status.in_(("REVIEW_REQUIRED", "APPROVED")))
                .where(
                    ~AgroEvidence.evidence_id.in_(
                        select(AgroFact.evidence_id).where(AgroFact.release_id == release_id)
                    )
                )
                .order_by(AgroEvidence.created_at.asc())
                .limit(50)
            ).all()
        )
        fact_review_queue = list(
            self.session.execute(
                select(AgroFact, AgroEvidence, AgroSource)
                .join(AgroEvidence, AgroFact.evidence_id == AgroEvidence.evidence_id)
                .join(AgroSourceVersion, AgroFact.source_version_id == AgroSourceVersion.source_version_id)
                .join(AgroSource, AgroSourceVersion.source_id == AgroSource.source_id)
                .where(AgroFact.release_id == release_id, AgroFact.review_status == "REVIEW_REQUIRED")
                .order_by(AgroFact.created_at.asc())
                .limit(100)
            ).all()
        )
        publish_queue = list(
            self.session.scalars(
                select(AgroFact)
                .where(AgroFact.release_id == release_id, AgroFact.review_status == "APPROVED")
                .order_by(AgroFact.created_at.asc())
                .limit(50)
            ).all()
        )
        recommendations = _review_recommendations()
        return {
            "release_id": release_id,
            "sources_by_status": sources_by_status,
            "evidence_by_status": evidence_by_status,
            "facts_by_status": facts_by_status,
            "latest_run": _run_payload(latest) if latest else None,
            "review_queue": [
                {
                    "source_id": item.source_id,
                    "title": item.title,
                    "source_org": item.source_org,
                    "canonical_url": item.canonical_url,
                    "crop_id": item.crop_id,
                    "production_system": item.production_system,
                    "status": item.lifecycle_status,
                    "updated_at": item.updated_at,
                }
                for item in candidates
            ],
            "evidence_queue": [
                {
                    "evidence_id": evidence.evidence_id,
                    "source_id": source.source_id,
                    "title": source.title,
                    "source_url": source.canonical_url,
                    "crop_id": evidence.crop_id,
                    "production_system": evidence.production_system,
                    "age_basis": evidence.age_basis,
                    "age_min_days": evidence.age_min_days,
                    "age_max_days": evidence.age_max_days,
                    "stage_code": getattr(evidence, "stage_code", None),
                    "statement": evidence.statement,
                    "locator": evidence.locator,
                }
                for evidence, source in evidence_queue
            ],
            "fact_draft_queue": [
                {
                    "evidence_id": evidence.evidence_id,
                    "source_id": source.source_id,
                    "title": source.title,
                    "source_url": source.canonical_url,
                    "crop_id": evidence.crop_id,
                    "production_system": evidence.production_system,
                    "age_basis": evidence.age_basis,
                    "age_min_days": evidence.age_min_days,
                    "age_max_days": evidence.age_max_days,
                    "stage_code": getattr(evidence, "stage_code", None),
                    "statement": evidence.statement,
                    "locator": evidence.locator,
                }
                for evidence, source in fact_draft_queue
            ],
            "fact_review_queue": [
                {
                    "fact_id": fact.fact_id,
                    "source_id": source.source_id,
                    "title": source.title,
                    "source_url": source.canonical_url,
                    "crop_id": fact.crop_id,
                    "production_system": fact.production_system,
                    "age_basis": fact.age_basis,
                    "age_min_days": fact.age_min_days,
                    "age_max_days": fact.age_max_days,
                    "fact_scope": _fact_scope_for_row(fact),
                    "stage_code": _stage_code_for_row(fact) or evidence.stage_code,
                    "fact_type": fact.fact_type,
                    "fact_payload": fact.fact_payload,
                    "statement": evidence.statement,
                    "locator": evidence.locator,
                    "evidence_review_status": evidence.review_status,
                    # A proposal is display-only; only an explicit reviewer
                    # action may change REVIEW_REQUIRED.
                    "review_recommendation": recommendations.get(fact.fact_id),
                }
                for fact, evidence, source in fact_review_queue
            ],
            "publish_queue": [
                {
                    "fact_id": fact.fact_id,
                    "crop_id": fact.crop_id,
                    "production_system": fact.production_system,
                    "fact_type": fact.fact_type,
                    "age_basis": fact.age_basis,
                    "age_min_days": fact.age_min_days,
                    "age_max_days": fact.age_max_days,
                    "fact_scope": _fact_scope_for_row(fact),
                    "stage_code": _stage_code_for_row(fact),
                }
                for fact in publish_queue
            ],
        }

    @staticmethod
    def _validate_scope(crop_id: str, production_system: str) -> None:
        if crop_id not in SUPPORTED_CROP_IDS:
            raise ValueError("V2 source crop_id must be one of the five study crops.")
        normalized = production_system.strip().lower()
        if not normalized:
            raise ValueError("V2 source production_system is required.")
        if crop_id == "rau_muong" and normalized != "upland":
            raise ValueError("V2 rau_muong sources must be explicitly upland/terrestrial.")


def _run_payload(run: AgroIngestRun) -> dict[str, object]:
    return {
        "run_id": run.run_id,
        "operation": run.operation,
        "status": run.status,
        "source_count": run.source_count,
        "evidence_count": run.evidence_count,
        "vector_count": run.vector_count,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "error_message": run.error_message,
    }


def _validate_fact_payload(value: dict[str, Any]) -> dict[str, Any]:
    """Reject incomplete drafts before they enter the reviewer queue.

    The contract deliberately accepts source-specific measurements, but every
    draft must state what kind of claim it is and make applicability and limits
    visible to the reviewer.  Numeric values remain source-authored manifest
    data, never values synthesized by this repository.
    """
    if not isinstance(value, dict):
        raise ValueError("fact_payload must be an object.")
    payload = dict(value)
    required = ("claim_type", "applicability", "limitations")
    missing = [key for key in required if not str(payload.get(key) or "").strip()]
    if missing:
        raise ValueError(f"fact_payload requires: {', '.join(missing)}.")
    if "weather_dimensions" in payload and not isinstance(payload["weather_dimensions"], list):
        raise ValueError("fact_payload.weather_dimensions must be a list when supplied.")
    for key in ("inference_risk", "weather_advisory_usefulness"):
        if key in payload and not str(payload[key] or "").strip():
            raise ValueError(f"fact_payload.{key} must be a non-empty string when supplied.")
    return payload


def _fact_scope_for_row(fact: AgroFact) -> str:
    return resolve_fact_scope(
        dict(fact.fact_payload or {}),
        age_basis=fact.age_basis,
        age_min_days=fact.age_min_days,
        age_max_days=fact.age_max_days,
        stage_code=_stage_code_for_row(fact),
    )


def _stage_code_for_row(fact: AgroFact) -> str | None:
    payload = dict(fact.fact_payload or {})
    value = payload.get("stage_code")
    return str(value) if value else None

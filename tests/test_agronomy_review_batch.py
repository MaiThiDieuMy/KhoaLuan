"""Atomic authenticated review and publication gates using synthetic fixtures."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routes import admin
from app.core.database import Base, get_db
from app.core.security import require_admin
from app.main import app
from app.models import (
    AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion,
    CropCarePractice, CropEnvironmentRequirement, CropProfile,
)
from app.services.agronomy.editor import review_draft


RELEASE = "review_fixture"
BASE = "/api/admin/rag-v2/agronomy"
NOW = datetime(2026, 11, 15, tzinfo=timezone.utc)


@pytest.fixture
def review_app(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)

    def db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[require_admin] = lambda: "authenticated-reviewer"
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(rag_v2_write_enabled=True, rag_v2_release_id=RELEASE))
    try:
        yield TestClient(app), engine
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def seed(engine, *, approved=False, reference_kind="QUALITATIVE", eligibility=False):
    assertion = {"metric": "LIGHT_REFERENCE", "value_min": None, "value_max": None, "unit": "UNSPECIFIED",
        "statistic": "UNSPECIFIED", "temporal_basis": "UNSPECIFIED", "exposure_duration_hours": None,
        "measurement_height_m": None, "reference_kind": reference_kind, "cultivation_system": "upland", "variety": None,
        "stage_id": None, "applicability_conditions": {"forecast_comparison_eligible": eligibility}}
    status = "APPROVED" if approved else "REVIEW_REQUIRED"
    with Session(engine) as session:
        session.add(CropProfile(crop_id="cai_xanh", name_vi="Synthetic crop", scientific_name="Synthetic species"))
        session.add(AgroSource(source_id="s1", title="Synthetic source", canonical_url="https://fixture.invalid/source",
            crop_id="cai_xanh", production_system="upland", lifecycle_status=status,
            source_metadata={"license_notes": "Synthetic permission context"}))
        session.add(AgroSourceVersion(source_version_id="v1", source_id="s1", content_hash="a" * 64,
            object_path="synthetic/source.pdf", lifecycle_status=status))
        session.add(AgroEvidence(evidence_id="e1", source_version_id="v1", crop_id="cai_xanh", production_system="upland",
            statement="Synthetic source statement", locator={"section": "Synthetic section"}, evidence_kind="environment_reference", review_status=status))
        session.add(AgroFact(fact_id="f1", evidence_id="e1", source_version_id="v1", crop_id="cai_xanh", production_system="upland",
            release_id=RELEASE, fact_type="environment_reference", review_status=status, fact_payload={
                "structured_requirement": assertion, "applicability": "Synthetic upland scope", "limitations": "Synthetic, never validated data."}))
        session.add(CropEnvironmentRequirement(requirement_id="r1", crop_id="cai_xanh", **assertion,
            evidence_id="e1", source_version_id="v1", release_id=RELEASE, review_status="REVIEW_REQUIRED"))
        session.commit()


def batch(*items):
    return {"items": [{"kind": kind, "record_id": identifier, "decision": decision} for kind, identifier, decision in items],
            "reason": "Synthetic source and applicability reviewed", "applicability": "Synthetic upland leaf-production scope"}


def rights(client):
    return client.post("/api/admin/rag-v2/curated-review/sources/s1/rights", json={
        "decision": "RIGHTS_VERIFIED", "reason": "Synthetic explicit permission review", "proof_reference": "Synthetic permission record",
        "snapshot_allowed": True, "quote_allowed": True, "embedding_allowed": True, "excerpt_publication_allowed": True})


@pytest.mark.parametrize("method,path,payload", [
    ("get", BASE, None), ("post", BASE + "/preview", {"question": "Synthetic preview"}),
    ("post", BASE + "/review-batch", batch(("evidence", "e1", "APPROVED"))),
])
def test_admin_inventory_preview_and_batch_require_auth(monkeypatch, method, path, payload):
    monkeypatch.setattr("app.core.security.get_settings", lambda: SimpleNamespace(
        environment="production", admin_api_key="synthetic-key", admin_local_bypass=False))
    app.dependency_overrides.clear()
    response = getattr(TestClient(app), method)(path, **({"json": payload} if payload else {}))
    assert response.status_code == 401


def test_preview_invokes_research_service_and_translates_value_error(review_app, monkeypatch):
    client, _ = review_app
    calls = []

    class PreviewService:
        def __init__(self, session):
            pass

        async def respond_preview(self, request):
            calls.append(request.question)
            if request.question == "invalid":
                raise ValueError("Synthetic missing crop context")
            return {"mode": "RESEARCH_PREVIEW", "labels": ["NOT FOR FIELD APPLICATION"]}

    monkeypatch.setattr("app.services.chat.ChatService", PreviewService)
    response = client.post(BASE + "/preview", json={"question": "Synthetic question"})
    assert response.status_code == 200
    assert response.json()["mode"] == "RESEARCH_PREVIEW"
    denied = client.post(BASE + "/preview", json={"question": "invalid"})
    assert denied.status_code == 422
    assert calls == ["Synthetic question", "invalid"]


def test_batch_rolls_back_earlier_reviews_and_audits_when_later_record_is_missing(review_app):
    client, engine = review_app
    seed(engine)
    response = client.post(BASE + "/review-batch", json=batch(
        ("evidence", "e1", "APPROVED"), ("facts", "f1", "APPROVED"), ("facts", "missing", "APPROVED")))
    assert response.status_code == 404
    with Session(engine) as session:
        assert session.get(AgroEvidence, "e1").review_status == "REVIEW_REQUIRED"
        assert session.get(AgroFact, "f1").review_status == "REVIEW_REQUIRED"
        assert session.get(AgroSource, "s1").lifecycle_status == "REVIEW_REQUIRED"
        assert session.scalars(select(AdminOperation)).all() == []


def test_explicit_batch_approval_uses_authenticated_actor_and_never_publishes(review_app):
    client, engine = review_app
    seed(engine)
    response = client.post(BASE + "/review-batch", headers={"X-Admin-Actor": "spoofed-expert"},
        json=batch(("evidence", "e1", "APPROVED"), ("facts", "f1", "APPROVED")))
    assert response.status_code == 200
    assert response.json()["reviewer"] == "authenticated-reviewer"
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "APPROVED"
        assert session.get(AgroFact, "f1").published_at is None
        assert session.get(CropEnvironmentRequirement, "r1").review_status == "REVIEW_REQUIRED"
        operations = session.scalars(select(AdminOperation)).all()
        assert all(row.actor == "authenticated-reviewer" for row in operations)
        item_audits = [row for row in operations if row.operation_type == "agronomy_review"]
        assert len(item_audits) == 2
        assert all(row.payload["reason"] and row.payload["applicability"] and row.payload["source_hash"] == "a" * 64 for row in item_audits)
        assert session.get(AgroFact, "f1").fact_payload["review"]["reviewer"] == "authenticated-reviewer"


def test_pending_fact_cannot_be_implicitly_approved_by_publish_decision(review_app):
    client, engine = review_app
    seed(engine)
    assert rights(client).status_code == 200
    response = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "PUBLISHED")))
    assert response.status_code == 422
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "REVIEW_REQUIRED"


def test_publishing_requires_rights_in_both_batch_and_existing_single_endpoint(review_app):
    client, engine = review_app
    seed(engine, approved=True)
    batched = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "PUBLISHED")))
    single = client.post("/api/admin/rag-v2/facts/f1/publish", json={"release_id": RELEASE})
    assert batched.status_code == 422
    assert single.status_code == 409
    assert "rights" in batched.json()["detail"]
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "APPROVED"
        assert session.scalars(select(AdminOperation)).all() == []


@pytest.mark.parametrize("model,identifier,field,value", [
    (AgroSource, "s1", "crop_id", "ngo"), (AgroSourceVersion, "v1", "content_hash", "invalid"),
    (AgroSourceVersion, "v1", "object_path", ""), (AgroEvidence, "e1", "locator", {}),
    (AgroEvidence, "e1", "source_version_id", "missing"), (AgroSourceVersion, "v1", "lifecycle_status", "SUPERSEDED"),
])
def test_publication_rejects_broken_source_provenance(review_app, model, identifier, field, value):
    client, engine = review_app
    seed(engine, approved=True)
    assert rights(client).status_code == 200
    with Session(engine) as session:
        setattr(session.get(model, identifier), field, value)
        session.commit()
    response = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "PUBLISHED")))
    assert response.status_code == 422
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "APPROVED"


def test_pending_source_rights_and_atomic_fact_plus_reference_publication(review_app):
    client, engine = review_app
    seed(engine, approved=True)
    with Session(engine) as session:
        session.get(AgroSource, "s1").lifecycle_status = "REVIEW_REQUIRED"
        session.get(AgroSourceVersion, "v1").lifecycle_status = "REVIEW_REQUIRED"
        session.commit()
    saved = rights(client)
    assert saved.status_code == 200
    with Session(engine) as session:
        assert session.get(AgroSource, "s1").lifecycle_status == "REVIEW_REQUIRED"
    assert client.post(BASE + "/review-batch", json=batch(("evidence", "e1", "APPROVED"))).status_code == 200
    response = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "PUBLISHED"), ("requirements", "r1", "PUBLISHED")))
    assert response.status_code == 200, response.text
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "PUBLISHED"
        assert session.get(AgroEvidence, "e1").review_status == "PUBLISHED"
        assert session.get(AgroSourceVersion, "v1").lifecycle_status == "PUBLISHED"
        assert session.get(CropEnvironmentRequirement, "r1").review_status == "PUBLISHED"
        operation = session.scalars(select(AdminOperation).where(AdminOperation.operation_type == "agronomy_review",
            AdminOperation.payload.is_not(None))).all()[-1]
        assert operation.payload["fact_ids"] == ["f1"]


@pytest.mark.parametrize("reference_kind,eligibility", [("STRESS", False), ("QUALITATIVE", True), ("REFERENCE", None)])
def test_unbounded_requirements_need_explicit_reference_only_semantics(review_app, reference_kind, eligibility):
    client, engine = review_app
    seed(engine, approved=True, reference_kind=reference_kind, eligibility=eligibility)
    assert rights(client).status_code == 200
    response = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "PUBLISHED"), ("requirements", "r1", "PUBLISHED")))
    assert response.status_code == 422
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "APPROVED"
        assert session.get(CropEnvironmentRequirement, "r1").review_status == "REVIEW_REQUIRED"


def test_structured_approval_and_rejected_revival_are_not_supported(review_app):
    client, engine = review_app
    seed(engine)
    unsupported = client.post(BASE + "/review-batch", json=batch(("requirements", "r1", "APPROVED")))
    assert unsupported.status_code == 422
    rejected = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "REJECTED")))
    assert rejected.status_code == 200
    revived = client.post(BASE + "/review-batch", json=batch(("facts", "f1", "APPROVED")))
    assert revived.status_code == 422
    with Session(engine) as session:
        assert session.get(AgroFact, "f1").review_status == "REJECTED"


def test_batch_rejects_duplicate_records_and_write_disabled(review_app, monkeypatch):
    client, engine = review_app
    seed(engine)
    duplicate = client.post(BASE + "/review-batch", json=batch(("evidence", "e1", "APPROVED"), ("evidence", "e1", "REJECTED")))
    assert duplicate.status_code == 422
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(rag_v2_write_enabled=False, rag_v2_release_id=RELEASE))
    disabled = client.post(BASE + "/review-batch", json=batch(("evidence", "e1", "APPROVED")))
    assert disabled.status_code == 503


def test_inventory_contains_readable_constraints_assertions_provenance_and_rights(review_app):
    client, engine = review_app
    seed(engine)
    with Session(engine) as session:
        practice = CropCarePractice(practice_id="p1", crop_id="cai_xanh", cultivation_system="upland", practice_type="RAIN_PROTECTION",
            trigger_type="MANUAL", trigger_conditions={"weather_hazard": "synthetic_context_only"},
            recommended_action="Synthetic protective candidate", preconditions=["Synthetic safety check"], contraindications=["Synthetic restriction"],
            evidence_id="e1", source_version_id="v1", release_id=RELEASE, review_status="REVIEW_REQUIRED")
        session.add(practice)
        fact = session.get(AgroFact, "f1")
        fact.fact_type = "leaf_age_reference"
        fact.age_basis, fact.age_min_days, fact.age_max_days = "DAS", 10, 12
        session.commit()
    response = client.get(BASE)
    assert response.status_code == 200, response.text
    data = response.json()
    row = data["crops"][0]["practices"][0]
    assert row["recommended_action"] == "Synthetic protective candidate"
    assert row["preconditions"] == ["Synthetic safety check"]
    assert row["source_title"] == "Synthetic source"
    assert row["source_url"] == "https://fixture.invalid/source"
    assert row["evidence_statement"] == "Synthetic source statement"
    assert row["locator"] == {"section": "Synthetic section"}
    assert row["rights_verified"] is False
    assert row["review_limits"]
    assert data["normalized_observations"][0]["observation"]["stage_interval"] is False
    assert data["facts"][0]["fact_payload"]["structured_requirement"]["metric"] == "LIGHT_REFERENCE"
    assert data["groups"] and data["counts"]


def test_editor_commit_false_leaves_transaction_to_the_batch_caller(review_app):
    client, engine = review_app
    seed(engine, approved=True)
    assert rights(client).status_code == 200
    assert client.post("/api/admin/rag-v2/facts/f1/publish", json={"release_id": RELEASE}).status_code == 200
    with Session(engine) as session:
        result = review_draft(session, "requirements", "r1", "PUBLISHED", "Synthetic source review", RELEASE,
                              "authenticated-reviewer", commit=False, applicability="Synthetic applicability")
        assert result["review_status"] == "PUBLISHED"
        session.rollback()
    with Session(engine) as session:
        assert session.get(CropEnvironmentRequirement, "r1").review_status == "REVIEW_REQUIRED"

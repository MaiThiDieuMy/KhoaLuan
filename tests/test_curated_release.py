"""The curated projection excludes research-only, pending and tampered data."""
import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropProfile
from app.services.agro_rag_v2 import curated


class MemoryStore:
    def __init__(self, objects=None):
        self.objects = dict(objects or {})

    def get_bytes(self, key):
        return self.objects[key]

    def put_immutable_bytes(self, key, content, _type=None):
        if key in self.objects and self.objects[key] != content:
            raise ValueError("immutable conflict")
        self.objects[key] = content
        return hashlib.sha256(content).hexdigest()


def test_curated_release_seals_only_source_verified_published_facts(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    raw = b"original source"
    statement = "Cải xanh có thể che mưa."
    store = MemoryStore({"raw": raw, "extracted": statement.encode("utf-8")})
    with Session(engine) as session:
        for crop_id in curated.CROPS:
            session.add(CropProfile(crop_id=crop_id, name_vi=crop_id,
                                    scientific_name=f"Species {crop_id}"))
        session.add(AgroSource(source_id="s1", title="Public guidance", canonical_url="https://example.org/source",
                               crop_id="cai_xanh", production_system="upland", lifecycle_status="PUBLISHED",
                               source_metadata={"validation": {"crop_identity_checked": True}}))
        session.add(AgroSourceVersion(source_version_id="v1", source_id="s1", version_number=1,
                                      content_hash=hashlib.sha256(raw).hexdigest(), object_path="raw",
                                      extracted_text_path="extracted", lifecycle_status="PUBLISHED"))
        session.add(AgroEvidence(evidence_id="e1", source_version_id="v1", crop_id="cai_xanh",
                                 production_system="upland", statement=statement, locator={"section": "1"},
                                 evidence_kind="weather", review_status="PUBLISHED"))
        for fact_id, fact_type, status in (
            ("safe", "rain_protection", "PUBLISHED"),
            ("experiment", "experimental_pot_protocol", "PUBLISHED"),
            ("pending", "pending_guidance", "REVIEW_REQUIRED"),
        ):
            session.add(AgroFact(fact_id=fact_id, evidence_id="e1", source_version_id="v1",
                                 crop_id="cai_xanh", production_system="upland",
                                 release_id="agro_v2_r1", fact_type=fact_type,
                                 fact_payload={"fact_scope": "CROP_GENERAL"}, review_status=status,
                                 published_at=datetime.now(timezone.utc) if status == "PUBLISHED" else None))
        session.flush()
        files = curated.build_curated_release(session, store, release_id="agro_curated_v1",
                                              source_release_id="agro_v2_r1")
        # A second published source with no rights review must not block the first.
        other_statement = "Lettuce needs shade in heavy rain."
        store.objects["other-raw"] = b"other source"
        store.objects["other-extracted"] = other_statement.encode("utf-8")
        session.add(AgroSource(source_id="s2", title="Other source", canonical_url="https://example.org/other",
                               crop_id="xa_lach", production_system="upland", lifecycle_status="PUBLISHED",
                               source_metadata={"validation": {"crop_identity_checked": True}}))
        session.add(AgroSourceVersion(source_version_id="v2", source_id="s2", version_number=1,
                                      content_hash=hashlib.sha256(b"other source").hexdigest(), object_path="other-raw",
                                      extracted_text_path="other-extracted", lifecycle_status="PUBLISHED"))
        session.add(AgroEvidence(evidence_id="e2", source_version_id="v2", crop_id="xa_lach",
                                 production_system="upland", statement=other_statement, locator={"section": "2"},
                                 evidence_kind="weather", review_status="PUBLISHED"))
        session.add(AgroFact(fact_id="safe-two", evidence_id="e2", source_version_id="v2",
                             crop_id="xa_lach", production_system="upland", release_id="agro_v2_r1",
                             fact_type="rain_protection", fact_payload={"fact_scope": "CROP_GENERAL"},
                             review_status="PUBLISHED", published_at=datetime.now(timezone.utc)))
        session.add(AdminOperation(operation_type="curated_source_rights", status="completed", actor="project-owner",
                                   payload={"source_id": "s1", "decision": "RIGHTS_VERIFIED", "proof_reference": "permission-record",
                                            "snapshot_allowed": True, "quote_allowed": True, "embedding_allowed": True,
                                            "excerpt_publication_allowed": True,
                                            "source_version_hashes": {"v1": hashlib.sha256(raw).hexdigest()}},
                                   completed_at=datetime.now(timezone.utc)))
        session.add(AdminOperation(operation_type="curated_fact_review", status="completed", actor="project-owner",
                                   payload={"fact_id": "safe", "evidence_id": "e1", "source_version_id": "v1",
                                            "source_hash": hashlib.sha256(raw).hexdigest(),
                                            "decision": "ACCEPT_FOR_PROJECT", "reason": "Applicable to the test scope",
                                            "applicability": "Upland crop only"}, completed_at=datetime.now(timezone.utc)))
        session.flush()
        approved_files = curated.build_curated_release(session, store, release_id="agro_curated_v1",
                                                       source_release_id="agro_v2_r1", approved_only=True)
        assert json.loads(approved_files["manifest.json"])["fact_ids"] == ["safe"]
    manifest = json.loads(files["manifest.json"])
    assert manifest["fact_ids"] == ["safe"]
    assert json.loads(files["growth_stages.json"]) == []
    coverage = json.loads(files["coverage_report.json"])
    dispositions = {row["fact_id"]: row["classification"] for row in coverage["fact_dispositions"]}
    assert dispositions == {"safe": "READY_FOR_REVIEW", "experiment": "NOT_APPLICABLE",
                            "pending": "READY_FOR_REVIEW"}
    assert manifest["status"] == "DRAFT_REVIEW"
    assert manifest["source_reuse_rights_verified"] is False
    with pytest.raises(curated.CuratedReleaseError, match="Project approval"):
        curated.upload_curated_release(store, files, prefix="agro-rag/v2")
    assert not any("/curated/" in key for key in store.objects)
    curated.upload_curated_release(store, approved_files, prefix="agro-rag/v2")
    monkeypatch.setattr(curated, "ObjectStore", lambda: store)
    curated._load_active.cache_clear()
    settings = SimpleNamespace(agro_curated_release_id="agro_curated_v1",
                               rag_v2_release_id="agro_v2_r1", rag_v2_storage_prefix="agro-rag/v2")
    assert curated.active_curated_release(settings)["fact_ids"] == ["safe"]
    store.objects["agro-rag/v2/curated/agro_curated_v1/coverage_report.json"] = b"tampered"
    curated._load_active.cache_clear()
    with pytest.raises(curated.CuratedReleaseError, match="hash mismatch"):
        curated.active_curated_release(settings)
    curated._load_active.cache_clear()


def test_canonical_keeps_reviewed_observation_distinct_from_its_original_prose():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    raw = b"Synthetic original source"
    statement = "Synthetic observation for the test only."
    store = MemoryStore({"raw": raw, "text": statement.encode()})
    with Session(engine) as session:
        for crop in curated.CROPS:
            session.add(CropProfile(crop_id=crop, name_vi=crop, scientific_name="Fixture species"))
        session.add(AgroSource(source_id="source", title="Synthetic fixture", canonical_url="https://example.test/fixture",
            crop_id="cai_xanh", production_system="upland", lifecycle_status="PUBLISHED",
            source_metadata={"validation": {"crop_identity_checked": True}}))
        session.add(AgroSourceVersion(source_version_id="version", source_id="source", content_hash=hashlib.sha256(raw).hexdigest(),
            object_path="raw", extracted_text_path="text", lifecycle_status="PUBLISHED"))
        session.add(AgroEvidence(evidence_id="evidence", source_version_id="version", crop_id="cai_xanh", production_system="upland",
            statement=statement, locator={"section": "TEST"}, evidence_kind="TEST", review_status="PUBLISHED"))
        for identifier, status, observation in (("a-original", "PUBLISHED", None),
                ("b-reviewed", "PUBLISHED", {"age_basis": "DAS", "supported_age_anchors_days": [12], "stage_interval": False}),
                ("c-pending", "REVIEW_REQUIRED", {"age_basis": "DAC", "supported_age_anchors_days": [5], "stage_interval": False})):
            session.add(AgroFact(fact_id=identifier, evidence_id="evidence", source_version_id="version", crop_id="cai_xanh",
                production_system="upland", release_id="fixture", fact_type="leaf_age_reference",
                fact_payload={"fact_scope": "CROP_GENERAL", **({"normalized_observation": observation} if observation else {})},
                review_status=status, published_at=datetime.now(timezone.utc) if status == "PUBLISHED" else None))
        session.flush()
        files = curated.build_curated_release(session, store, release_id="test_observations", source_release_id="fixture")
        manifest = json.loads(files["manifest.json"])
        assert manifest["fact_ids"] == ["a-original", "b-reviewed"]
        observations = json.loads(files["growth_observations.json"])
        assert len(observations) == 1 and observations[0]["source_fact_id"] == "b-reviewed"
        assert observations[0]["evidence_id"] == "evidence"
        assert observations[0]["observation"]["stage_interval"] is False
        assert json.loads(files["growth_stages.json"]) == []

"""Candidate structure, source provenance and conservative age-anchor safeguards.

All agronomic-looking values here are synthetic fixtures, never approved data.
"""
from copy import deepcopy
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import (
    AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion,
    CropCarePractice, CropEnvironmentRequirement, CropProfile,
)
from app.schemas.chat import ChatRequest
from app.services.agronomy.knowledge import (
    PREVIEW_LABELS, classify_fact, estimate_stage, load_knowledge,
    normalize_candidates, published_fact_eligible,
)


NOW = datetime(2026, 11, 15, tzinfo=timezone.utc)
RELEASE = "fixture_release"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as value:
        value.add(CropProfile(crop_id="cai_xanh", name_vi="Fixture", scientific_name="Fixture species"))
        value.commit()
        yield value
    engine.dispose()


def fact_chain(session, *, identifier="fixture", status="REVIEW_REQUIRED", kind="environment_reference", payload=None,
               age_basis=None, minimum=None, maximum=None, crop="cai_xanh"):
    source = AgroSource(source_id=f"s-{identifier}", title="Fixture source", canonical_url=f"https://fixture.invalid/{identifier}",
                        crop_id=crop, production_system="upland", lifecycle_status=status, source_metadata={"rights": "unverified fixture"})
    version = AgroSourceVersion(source_version_id=f"v-{identifier}", source_id=source.source_id,
                                content_hash="0" * 64, object_path=f"fixture/{identifier}.pdf", lifecycle_status=status)
    evidence = AgroEvidence(evidence_id=f"e-{identifier}", source_version_id=version.source_version_id,
                            crop_id=crop, production_system="upland", statement="Synthetic fixture statement.",
                            locator={"page": 1}, evidence_kind=kind, review_status=status)
    fact = AgroFact(fact_id=f"f-{identifier}", evidence_id=evidence.evidence_id, source_version_id=version.source_version_id,
                    crop_id=crop, production_system="upland", release_id=RELEASE, fact_type=kind,
                    fact_payload=payload or {"variable": "air_temperature", "min": 19, "max": 24, "unit": "°C",
                        "applicability": "Synthetic source scope", "limitations": "Synthetic fixture, unvalidated."},
                    age_basis=age_basis, age_min_days=minimum, age_max_days=maximum, review_status=status,
                    published_at=NOW if status == "PUBLISHED" else None)
    session.add_all([source, version, evidence, fact])
    session.commit()
    return fact, evidence, version, source


def request(**overrides):
    return ChatRequest(**{"question": "Fixture question", "crop": "cai_xanh", "crop_age_days": 12,
                         "age_basis": "DAS", "production_system": "upland", **overrides})


@pytest.mark.parametrize("kind,payload,expected", [
    ("upland_production_scope", {}, "CROP_PROFILE"),
    ("true_leaf_observation", {}, "PHENOLOGY_OBSERVATION"),
    ("fixture_stage", {"structured_stage": {"stage_code": "SEEDLING"}}, "GROWTH_STAGE"),
    ("transplant_milestone", {}, "MANAGEMENT_MILESTONE"),
    ("structured_stage_harvest_ready", {"record_kind": "HARVEST_WINDOW"}, "HARVEST_WINDOW"),
    ("environment_reference", {"variable": "air_temperature"}, "ENVIRONMENT_REFERENCE"),
    ("structured_care_candidate", {"structured_practice": {"practice_type": "WATERING"}}, "CARE_ACTION"),
    ("structured_care_candidate", {"structured_practice": {"practice_type": "RAIN_PROTECTION"}}, "WEATHER_CARE_GUIDANCE"),
])
def test_canonical_a_to_h_categories(kind, payload, expected):
    assert classify_fact(AgroFact(fact_type=kind, fact_payload=payload)) == expected


@pytest.mark.parametrize("component,field,value", [
    (0, "review_status", "REVIEW_REQUIRED"), (0, "published_at", None),
    (1, "review_status", "APPROVED"), (2, "lifecycle_status", "REVIEW_REQUIRED"),
    (3, "lifecycle_status", "REVIEW_REQUIRED"), (1, "production_system", "aquatic"),
    (3, "crop_id", "ngo"), (1, "source_version_id", "missing"),
    (2, "object_path", ""), (2, "content_hash", ""), (1, "locator", {}),
    (2, "content_hash", "invalid"), (3, "canonical_url", "invalid"),
])
def test_published_chain_requires_each_link(session, component, field, value):
    chain = fact_chain(session, status="PUBLISHED")
    assert published_fact_eligible(session, chain[0], RELEASE)
    setattr(chain[component], field, value)
    session.flush()
    assert not published_fact_eligible(session, chain[0], RELEASE)
    assert load_knowledge(session, RELEASE)["records"] == []


def test_published_loader_rejects_another_release_and_preview_rejects_rejected_sources(session):
    fact, evidence, version, source = fact_chain(session, status="PUBLISHED")
    assert not published_fact_eligible(session, fact, "another_release")
    source.lifecycle_status = "REJECTED"
    session.flush()
    assert load_knowledge(session, RELEASE, "preview")["records"] == []


@pytest.mark.parametrize("component,field", [(0, "review_status"), (1, "review_status"), (2, "lifecycle_status"), (3, "lifecycle_status")])
def test_preview_excludes_superseded_chain_links(session, component, field):
    chain = fact_chain(session)
    setattr(chain[component], field, "SUPERSEDED")
    session.flush()
    assert load_knowledge(session, RELEASE, "preview")["records"] == []
    assert normalize_candidates(session, RELEASE, "fixture-admin")["proposal_count"] == 0


def test_active_canonical_ids_restrict_published_retrieval_and_rows(session, monkeypatch):
    first, *_ = fact_chain(session, identifier="first", status="PUBLISHED")
    second, *_ = fact_chain(session, identifier="second", status="PUBLISHED")
    monkeypatch.setattr("app.services.agronomy.knowledge._active_projection", lambda release: {
        "fact_ids": [first.fact_id], "stage_ids": [], "requirement_ids": [], "practice_ids": []})
    assert published_fact_eligible(session, first, RELEASE)
    assert not published_fact_eligible(session, second, RELEASE)
    assert load_knowledge(session, RELEASE)["eligible_fact_ids"] == [first.fact_id]
    assert len(load_knowledge(session, RELEASE, "preview")["records"]) == 2


def test_published_prose_does_not_approve_a_structured_requirement(session):
    fact, evidence, version, _ = fact_chain(session, status="PUBLISHED")
    assertion = {"metric": "AIR_TEMPERATURE", "value_min": 19.0, "value_max": 24.0, "unit": "°C",
                 "statistic": "MEAN", "temporal_basis": "DAY", "exposure_duration_hours": None,
                 "measurement_height_m": None, "reference_kind": "REFERENCE", "cultivation_system": "upland",
                 "variety": None, "stage_id": None, "applicability_conditions": {"forecast_comparison_eligible": False}}
    row = CropEnvironmentRequirement(requirement_id="fixture-requirement", crop_id="cai_xanh", **assertion,
        evidence_id=evidence.evidence_id, source_version_id=version.source_version_id,
        release_id=RELEASE, review_status="PUBLISHED")
    session.add(row)
    session.commit()
    knowledge = load_knowledge(session, RELEASE)
    assert len(knowledge["records"]) == 1
    assert knowledge["requirements"] == []
    assert knowledge["records"][0]["environment_references"] == []
    fact.fact_payload = {**fact.fact_payload, "structured_requirement": assertion}
    session.commit()
    assert load_knowledge(session, RELEASE)["requirements"] == [row]
    row.value_max = 25
    session.flush()
    assert load_knowledge(session, RELEASE)["requirements"] == []


def test_normalization_dry_run_is_read_only_and_writes_pending_candidates_with_audit(session):
    fact, _, _, _ = fact_chain(session)
    original = deepcopy(fact.fact_payload)
    dry = normalize_candidates(session, RELEASE, "fixture-admin")
    assert dry["before"]["requirements"] == 0
    assert dry["after"]["requirements"] == 1
    assert fact.fact_payload == original
    assert session.scalars(select(AdminOperation)).all() == []
    report = normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    session.commit()
    assert report["approval_performed"] is False
    rows = session.scalars(select(CropEnvironmentRequirement)).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.review_status == "REVIEW_REQUIRED"
    assert row.reference_kind == "REFERENCE"
    assert (row.value_min, row.value_max) == (19, 24)
    assert row.statistic == row.temporal_basis == "UNSPECIFIED"
    assert row.applicability_conditions["forecast_comparison_eligible"] is False
    assert row.applicability_conditions["use"] == "REFERENCE_ONLY"
    assert len(load_knowledge(session, RELEASE, "preview")["requirements"]) == 1
    assert load_knowledge(session, RELEASE)["requirements"] == []
    operations = session.scalars(select(AdminOperation)).all()
    assert len(operations) == 1
    assert operations[0].actor == "fixture-admin"
    second = normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    assert second["proposal_count"] == 0
    assert second["before"] == second["after"] == report["after"]
    assert len(session.scalars(select(AdminOperation)).all()) == 1


def test_normalization_preserves_published_and_rejected_rows(session):
    published, *_ = fact_chain(session, identifier="published", status="PUBLISHED")
    rejected, *_ = fact_chain(session, identifier="rejected", status="REJECTED")
    original = {fact.fact_id: deepcopy(fact.fact_payload) for fact in (published, rejected)}
    report = normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    session.commit()
    assert all(fact.fact_payload == original[fact.fact_id] for fact in (published, rejected))
    assert published.review_status == "PUBLISHED" and rejected.review_status == "REJECTED"
    assert report["after"]["fact_status"]["PUBLISHED"] == report["before"]["fact_status"]["PUBLISHED"] == 1
    assert report["after"]["fact_status"]["REJECTED"] == report["before"]["fact_status"]["REJECTED"] == 1
    assert load_knowledge(session, RELEASE)["requirements"] == []


def test_qualitative_environment_and_ambiguous_measurement_stay_references(session):
    fact_chain(session, payload={"environmental_reference": {"variable": "light", "numeric_value": None,
                        "statistic": None, "time_window": None, "forecast_comparison_eligible": False},
                        "applicability": "Fixture", "limitations": "Fixture"})
    normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    row = session.scalars(select(CropEnvironmentRequirement)).one()
    assert row.metric == "LIGHT_REFERENCE"
    assert row.value_min is row.value_max is None
    assert row.reference_kind == "QUALITATIVE"
    assert row.unit == "UNSPECIFIED"
    assert row.applicability_conditions["forecast_comparison_eligible"] is False


def test_distinct_source_ranges_keep_their_values_and_unresolved_measurement_scope(session):
    fact_chain(session, payload={"variable": "germination_temperature", "possible_range": {"min": 15, "max": 20, "unit": "°C"},
        "favourable_range": {"min": 20, "max": 25, "unit": "°C"}, "statistic": "UNSPECIFIED",
        "time_window": "germination; duration UNSPECIFIED", "air_or_medium_temperature": "UNSPECIFIED"})
    normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    rows = session.scalars(select(CropEnvironmentRequirement)).all()
    assert sorted((row.value_min, row.value_max) for row in rows) == [(15, 20), (20, 25)]
    assert all(row.metric == "TEMPERATURE_UNSPECIFIED" for row in rows)
    assert all(row.applicability_conditions["stage_scope"] == "STAGE_SPECIFIC" for row in rows)
    assert all(row.applicability_conditions["forecast_comparison_eligible"] is False for row in rows)
    assert normalize_candidates(session, RELEASE, "fixture-admin")["proposal_count"] == 0


def test_soil_references_are_retained_as_facts_without_new_weather_requirements(session):
    fact, *_ = fact_chain(session, kind="soil_environment_reference", payload={"metric": "soil_pH", "source_range": {"min": 6, "max": 7}})
    normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    session.commit()
    assert fact.fact_payload["source_range"] == {"min": 6, "max": 7}
    assert session.scalars(select(CropEnvironmentRequirement)).all() == []


def test_preview_care_preserves_explicit_triggers_preconditions_and_citation(session):
    assertion = {"practice_type": "RAIN_PROTECTION", "trigger_type": "MANUAL", "trigger_conditions": {"weather_hazard": "rainy_season_context_only"},
                 "recommended_action": "Synthetic protective candidate", "cultivation_system": "upland", "variety": None,
                 "stage_id": None, "preconditions": ["Synthetic condition"], "contraindications": ["Synthetic limitation"],
                 "dosage_if_verified": None, "timing": None, "frequency": None, "application_method": None}
    fact, evidence, version, source = fact_chain(session, kind="structured_care_candidate", payload={"structured_practice": assertion})
    practice = CropCarePractice(practice_id="fixture-practice", crop_id="cai_xanh", **assertion,
        evidence_id=evidence.evidence_id, source_version_id=version.source_version_id, release_id=RELEASE, review_status="REVIEW_REQUIRED")
    session.add(practice)
    session.commit()
    original = deepcopy(assertion)
    normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    knowledge = load_knowledge(session, RELEASE, "preview")
    assert len(knowledge["practices"]) == 1
    candidate = knowledge["practices"][0]
    assert candidate["trigger_conditions"] == original["trigger_conditions"]
    assert candidate["preconditions"] == original["preconditions"]
    assert candidate["source_url"] == source.canonical_url
    assert candidate["evidence_id"] == evidence.evidence_id
    assert candidate["source_fact_id"] == fact.fact_id
    assert candidate["preview_labels"] == PREVIEW_LABELS
    assert len(knowledge["groups"]["WEATHER_CARE_GUIDANCE"]) == 1
    assert load_knowledge(session, RELEASE)["practices"] == []


def test_preview_stage_estimate_uses_only_supported_anchor_and_never_confirms_morphology(session):
    fact_chain(session, kind="leaf_age_reference", payload={"leaf_count": 3, "leaf_count_kind": "UNSPECIFIED",
                "not_stage_interval": True, "limitations": "Synthetic broad crop-group reference"},
                age_basis="DAS", minimum=10, maximum=12)
    knowledge = load_knowledge(session, RELEASE, "preview")
    result = estimate_stage(request(observed_true_leaves=3), knowledge)
    assert result["resolution_status"] == "STAGE_ESTIMATED"
    assert result["stage_code"] == "SEEDLING"
    assert result["stage"] is result["age_interval"] is None
    assert result["confidence"] == "SOURCE_ANCHOR_ONLY"
    assert result["preview_labels"] == PREVIEW_LABELS
    for unsupported in (9, 11, 13):
        assert estimate_stage(request(crop_age_days=unsupported), knowledge)["resolution_status"] == "STAGE_UNCONFIRMED"
    assert estimate_stage(request(age_basis="DAT"), knowledge)["resolution_status"] == "STAGE_UNCONFIRMED"


def test_generic_published_fact_cannot_supply_new_stage_structure(session):
    original, *_ = fact_chain(session, status="PUBLISHED", kind="leaf_age_reference",
                              payload={"leaf_count": 3, "limitations": "Fixture"}, age_basis="DAS", minimum=10, maximum=12)
    assert estimate_stage(request(), load_knowledge(session, RELEASE))["resolution_status"] == "STAGE_UNCONFIRMED"
    normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    session.commit()
    assert "normalized_observation" not in original.fact_payload
    candidates = [fact for fact in session.scalars(select(AgroFact)).all() if (fact.fact_payload or {}).get("normalization_role") == "observation"]
    assert len(candidates) == 1
    assert candidates[0].review_status == "REVIEW_REQUIRED"
    assert estimate_stage(request(), load_knowledge(session, RELEASE))["resolution_status"] == "STAGE_UNCONFIRMED"
    # Synthetic reviewer transition, confined to an isolated SQLite fixture.
    candidates[0].review_status = "PUBLISHED"
    candidates[0].published_at = NOW
    session.commit()
    assert estimate_stage(request(), load_knowledge(session, RELEASE))["resolution_status"] == "STAGE_ESTIMATED"


@pytest.mark.parametrize("kind,payload,basis,minimum,maximum,age", [
    ("germination_observation", {"growth_observation": {"event": "seed_germination", "source_expression": "within 10 days"}}, "DAS", 0, 10, 5),
    ("regrowth_harvest_observation", {"stage_code": "REGROWTH", "establishes_stage_interval": False}, "DAC", 12, 15, 13),
    ("structured_stage_harvest_ready", {"record_kind": "HARVEST_WINDOW", "stage_code": "HARVEST_READY"}, "DAS", 30, 40, 35),
])
def test_deadline_and_harvest_window_cannot_manufacture_stage(session, kind, payload, basis, minimum, maximum, age):
    fact_chain(session, kind=kind, payload=payload, age_basis=basis, minimum=minimum, maximum=maximum)
    normalize_candidates(session, RELEASE, "fixture-admin", dry_run=False)
    result = estimate_stage(request(age_basis=basis, crop_age_days=age), load_knowledge(session, RELEASE, "preview"))
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"
    assert result["age_interval"] is None


def test_transplant_anchor_requires_matching_planting_method(session):
    fact_chain(session, kind="transplant_milestone", payload={"limitations": "Fixture"}, age_basis="DAS", minimum=20, maximum=25)
    knowledge = load_knowledge(session, RELEASE, "preview")
    assert estimate_stage(request(crop_age_days=20), knowledge)["resolution_status"] == "STAGE_UNCONFIRMED"
    assert estimate_stage(request(crop_age_days=20, planting_method="transplant"), knowledge)["resolution_status"] == "STAGE_ESTIMATED"

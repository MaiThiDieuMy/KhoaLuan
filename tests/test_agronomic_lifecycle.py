"""Lifecycle contract and the review manifest; synthetic requests are not labels."""
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from app.services.agronomy.lifecycle import build_lifecycle_profiles, resolve_lifecycle
from pipelines.knowledge.agro_rag_v2 import _validate_fact_drafts


MANIFEST = Path(__file__).resolve().parents[1] / "configs/rag_sources/agro_rag_v2_lifecycle_review.yaml"


def record(payload, *, crop="cai_xanh", kind="PHENOLOGY_OBSERVATION", status="REVIEW_REQUIRED", **values):
    return {"crop_id": crop, "record_kind": kind, "fact_payload": payload, "fact_id": "fact",
            "evidence_id": "evidence", "source_version_id": "version", "source_id": "source",
            "source_url": "https://fixture.invalid/source", "locator": {"section": "fixture"},
            "review_status": status, "production_system": "upland", "structured_assertion_reviewed": status == "PUBLISHED", **values}


def knowledge(*records, mode="preview"):
    return {"mode": mode, "release_id": "fixture", "records": list(records), "practices": [],
            "labels": ["RESEARCH PREVIEW"] if mode == "preview" else []}


def request(**values):
    return {"crop": "cai_xanh", "crop_age_days": 9, "age_basis": "DAS", "production_system": "upland",
            "production_goal": "leaf", **values}


def test_morphology_resolves_without_age_and_does_not_invent_age_interval():
    data = record({"morphological_stage_definitions": [{"stage_code": "SEEDLING",
        "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 3, "max": 4}]}]})
    result = resolve_lifecycle(request(crop_age_days=None, age_basis=None, observed_true_leaves=3), knowledge(data))
    assert result["resolution_status"] == "STAGE_CONFIRMED"
    assert result["resolution_method"] == "MORPHOLOGY"
    assert result["age_interval"] is None
    assert result["citations"][0]["evidence_id"] == "evidence"


@pytest.mark.parametrize("age,expected", [(6, "STAGE_UNCONFIRMED"), (7, "STAGE_ESTIMATED"),
    (8, "STAGE_ESTIMATED"), (9, "STAGE_ESTIMATED"), (10, "STAGE_ESTIMATED"), (11, "STAGE_UNCONFIRMED")])
def test_observation_window_is_read_without_becoming_stage_duration(age, expected):
    data = record({"lifecycle_observations": [{"stage_estimate_code": "SEEDLING", "age_basis": "DAS",
        "age_min_days": 7, "age_max_days": 10}]})
    result = resolve_lifecycle(request(crop_age_days=age), knowledge(data))
    assert result["resolution_status"] == expected
    assert result["age_interval"] is None
    profile = build_lifecycle_profiles(knowledge(data))["cai_xanh"]
    assert profile["source_supported_stage_intervals"] == []


@pytest.mark.parametrize("kind", ["HARVEST_WINDOW", "CARE_ACTION", "WEATHER_CARE_GUIDANCE"])
def test_calendar_actions_and_harvest_do_not_become_stage(kind):
    data = record({"lifecycle_observations": [{"stage_estimate_code": "VEGETATIVE_GROWTH",
        "age_basis": "DAS", "age_min_days": 7, "age_max_days": 10}]}, kind=kind)
    assert resolve_lifecycle(request(), knowledge(data))["stage_code"] is None


def test_milestone_date_without_explicit_observed_stage_never_resolves_stage():
    data = record({"management_event": "THINNING", "lifecycle_observations": [{"age_basis": "DAS",
        "age_min_days": 7, "age_max_days": 10}]}, kind="MANAGEMENT_MILESTONE")
    assert resolve_lifecycle(request(), knowledge(data))["stage_code"] is None


def test_only_source_asserted_interval_can_populate_biological_interval():
    payload = {"structured_stage": {"stage_code": "SEEDLING", "age_basis": "DAS", "age_min_day": 7, "age_max_day": 10}}
    assert resolve_lifecycle(request(), knowledge(record(payload)))["stage_code"] is None
    payload["stage_interval_supported"] = True
    result = resolve_lifecycle(request(), knowledge(record(payload)))
    assert result["resolution_status"] == "STAGE_ESTIMATED"
    assert result["age_interval"] == {"min": 7, "max": 10, "basis": "DAS"}


@pytest.mark.parametrize("values", [{"age_basis": "DAT"}, {"production_goal": "seed"}, {"production_system": "aquatic"}])
def test_age_goal_and_system_must_match(values):
    data = record({"production_goal": "leaf", "lifecycle_observations": [{"stage_estimate_code": "SEEDLING",
        "age_basis": "DAS", "age_min_days": 7, "age_max_days": 10}]})
    assert resolve_lifecycle(request(**values), knowledge(data))["stage_code"] is None


def test_published_projection_requires_persisted_assertion_review():
    payload = {"morphological_stage_definitions": [{"stage_code": "SEEDLING",
        "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 3, "max": 4}]}]}
    data = record(payload, status="PUBLISHED", structured_assertion_reviewed=False)
    assert resolve_lifecycle(request(observed_true_leaves=3), knowledge(data, mode="published"))["stage_code"] is None
    data["structured_assertion_reviewed"] = True
    assert resolve_lifecycle(request(observed_true_leaves=3), knowledge(data, mode="published"))["stage_code"] == "SEEDLING"


def test_payload_cannot_replace_evidence_identity():
    data = record({"lifecycle_observations": [{"evidence_id": "forged", "fact_id": "forged",
        "stage_estimate_code": "SEEDLING", "age_basis": "DAS", "age_min_days": 7, "age_max_days": 10}]})
    result = resolve_lifecycle(request(), knowledge(data))
    assert result["evidence_ids"] == ["evidence"]
    assert result["fact_ids"] == ["fact"]


def test_water_use_phases_stay_separate_from_morphology_and_graph():
    data = record({"water_use_phases": [{"phase_code": "INITIAL", "Kc": 0.7}], "production_goal": "leaf"}, crop="xa_lach")
    profiles = build_lifecycle_profiles(knowledge(data))
    assert profiles["xa_lach"]["water_use_phases"][0]["phase_code"] == "INITIAL"
    assert profiles["xa_lach"]["morphological_stage_definitions"] == []
    assert resolve_lifecycle(request(crop="xa_lach"), knowledge(data))["stage_code"] is None
    assert all(node["node_id"] != "INITIAL" for node in profiles["xa_lach"]["lifecycle_graph"]["nodes"])


def test_manifest_is_importable_review_data_for_all_five_complete_schematic_profiles():
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    records = []
    for source in manifest["sources"]:
        if source["validation_status"] == "REJECTED":
            assert source["source_disposition"] == "BLOCKED_REJECTED_SOURCE"
            assert source["blocked_source_id"] == "87801b4d-794f-4831-9a87-95a2cea8d67d"
            continue
        assert source["validation_status"] == "VALIDATED_FOR_REVIEW"
        assert source["production_system"] == "upland"
        assert source["evidence_seeds"]
        _validate_fact_drafts([(seed, seed["statement"]) for seed in source["evidence_seeds"]])
        for number, seed in enumerate(source["evidence_seeds"]):
            assert seed["statement"] and seed["locator"]
            for draft in seed["fact_drafts"]:
                payload = deepcopy(draft["fact_payload"])
                assert payload["production_goal"] == "leaf"
                assert payload["stage_interval_supported"] is False
                records.append(record(payload, crop=source["crop_id"],
                    fact_id=f"{source['asset_filename']}:{source['crop_id']}:{number}",
                    kind=payload.get("record_kind", "PHENOLOGY_OBSERVATION")))
    profiles = build_lifecycle_profiles(knowledge(*records))
    assert set(profiles) == {"cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"}
    for profile in profiles.values():
        definitions = {item["stage_code"] for item in profile["morphological_stage_definitions"]}
        assert definitions >= {"GERMINATION", "SEEDLING", "VEGETATIVE_GROWTH"}
        assert profile["harvest_windows"]
        assert profile["source_supported_stage_intervals"] == []
        assert all(edge["age_interval"] is None for edge in profile["lifecycle_graph"]["transitions"])
    assert "REGROWTH" in {item["stage_code"] for item in profiles["rau_muong"]["morphological_stage_definitions"]}
    assert "BOLTING" in {item["stage_code"] for item in profiles["ngo"]["morphological_stage_definitions"]}

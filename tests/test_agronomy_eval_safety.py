"""Independent AGRONOMY-EVAL contracts, using only synthetic in-memory rows.

Case ages and technical assertions are deliberately not agronomic gold labels.
No test contacts Weather/Gemini, approves a real source, or writes a live DB.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropCarePractice, CropProfile
from app.schemas.chat import ChatRequest, DashboardTimeWindow
from app.services.agronomy.decision import AgronomicDecisionEngine
from app.services.agronomy.editor import publication_context
from app.services.agronomy.planning import plan_irrigation, plan_weather_care
from app.services.chat.service import ChatService


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "agronomy_eval_package" / "agronomy_eval_cases_v1.jsonl"
START = datetime(2026, 11, 16, 6, tzinfo=timezone(timedelta(hours=7)))
END = START + timedelta(hours=6)
REFERENCE = START - timedelta(hours=18)
CROPS = {"cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"}
LABELS = {"stage_code": None, "stage_confidence": None, "planning_decision": None,
          "acceptable_actions": [], "unacceptable_actions": [], "expert_rationale": None,
          "expert_reviewer_id": None, "reviewed_at": None}


def _cases():
    return [json.loads(line) for line in DATASET.read_text(encoding="utf8").splitlines() if line.strip()]


def _request(**overrides):
    values = dict(question="Cải xanh 12 DAS, sáng mai nên chăm sóc gì?", crop="cai_xanh",
                  crop_age_days=12, age_basis="DAS", production_goal="leaf", production_system="upland",
                  rag_version="v2", latitude=14.501588, longitude=109.0340344,
                  dashboard_window=DashboardTimeWindow(start=START, end=END))
    return ChatRequest(**{**values, **overrides})


def _adapter(case):
    from pipelines.knowledge.agronomy_evaluation import build_synthetic_weather

    return build_synthetic_weather(case, reference_time=REFERENCE, start=START, end=END)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as value:
        yield value
    engine.dispose()


def _seed(session, status="PUBLISHED"):
    """Explicitly fake chain; a status here is not a real review decision."""
    session.add(CropProfile(crop_id="cai_xanh", name_vi="TEST ONLY", scientific_name="Brassica juncea"))
    source = AgroSource(source_id="EVAL-source", title="SYNTHETIC TEST SOURCE",
        canonical_url="https://example.test/eval", crop_id="cai_xanh", production_system="upland",
        lifecycle_status=status, source_metadata={"reuse_rights": "UNKNOWN", "test_fixture": True})
    version = AgroSourceVersion(source_version_id="EVAL-version", source_id=source.source_id,
        content_hash=hashlib.sha256(b"SYNTHETIC EVAL FIXTURE").hexdigest(),
        object_path="TEST/eval/raw", extracted_text_path="TEST/eval/text", lifecycle_status=status)
    evidence = AgroEvidence(evidence_id="EVAL-evidence", source_version_id=version.source_version_id,
        crop_id="cai_xanh", production_system="upland", statement="Synthetic source supports a crop-general observation.",
        locator={"section": "TEST FIXTURE"}, evidence_kind="TEST_ONLY", review_status=status)
    practice = CropCarePractice(practice_id="EVAL-practice", crop_id="cai_xanh", cultivation_system="upland",
        practice_type="WATERING_CHECK", trigger_type="OBSERVATION", trigger_conditions={"production_goal": "leaf"},
        recommended_action="Check the stated forecast window.", preconditions=[], contraindications=[],
        evidence_id=evidence.evidence_id, source_version_id=version.source_version_id,
        release_id="eval_safety", review_status=status)
    session.add_all([source, version, evidence, practice])
    session.flush()
    fields = ("practice_type", "trigger_type", "trigger_conditions", "recommended_action", "cultivation_system", "variety",
              "stage_id", "preconditions", "contraindications", "dosage_if_verified", "timing", "frequency", "application_method")
    fact = AgroFact(fact_id="EVAL-fact", crop_id="cai_xanh", production_system="upland", release_id="eval_safety",
        fact_type="structured_care_candidate", fact_payload={"structured_practice": {key: getattr(practice, key) for key in fields}},
        evidence_id=evidence.evidence_id, source_version_id=version.source_version_id,
        review_status=status, published_at=REFERENCE if status == "PUBLISHED" else None)
    session.add(fact)
    session.flush()
    return source, version, evidence, fact, practice


def test_original_eval_pack_is_balanced_and_has_no_model_generated_gold():
    rows = _cases()
    assert len(rows) == len({row["case_id"] for row in rows}) == 150
    assert {row["case_id"] for row in rows} == {f"AGRI-{index:03}" for index in range(1, 151)}
    assert Counter(row["crop_id"] for row in rows) == {crop: 30 for crop in CROPS}
    assert Counter(row["suite"] for row in rows) == {"forecast_scenarios": 120, "adversarial_constraints": 30}
    groups = defaultdict(list)
    for row in rows:
        assert row["reference_labels"] == LABELS
        assert set(row["input"]) == {"age_days", "age_basis", "location", "question"}
        fixture = row["weather_fixture"]
        assert fixture is None or fixture["type"] == "SYNTHETIC_FOR_TECHNICAL_EVALUATION_NOT_REAL_FORECAST"
        if row["suite"] == "forecast_scenarios":
            groups[row["crop_id"], row["input"]["age_days"], row["input"]["age_basis"]].append(fixture["pattern"])
    assert len(groups) == 20
    for patterns in groups.values():
        assert Counter(patterns) == {key: 1 for key in ("hot_dry", "morning_rain", "afternoon_rain", "windy", "humid", "missing_rain")}
    assert any(row["crop_id"] == "rau_muong" and row["input"]["age_basis"] == "DAC" for row in rows)
    assert any(row["crop_id"] == "xa_lach" and row["input"]["age_basis"] == "DAT" for row in rows)


def test_case_reader_does_not_fill_gold_or_accept_duplicate_identifiers(tmp_path):
    from pipelines.knowledge.agronomy_evaluation import read_cases

    before = DATASET.read_bytes()
    rows = read_cases(DATASET)
    assert rows == _cases() and DATASET.read_bytes() == before
    corrupt = tmp_path / "duplicate.jsonl"
    corrupt.write_text("\n".join(json.dumps(row) for row in [*rows[:-1], rows[0]]), encoding="utf8")
    with pytest.raises(ValueError, match="[Dd]uplicate|[Uu]nique"):
        read_cases(corrupt)


@pytest.mark.parametrize("index", [120, 126, 132, 138, 144])
def test_ambiguous_age_basis_stays_ambiguous_through_chat_normalization(index):
    case = _cases()[index]
    assert case["input"]["age_basis"] is None
    normalized = ChatService._normalize_farm_request(_request(question=case["input"]["question"],
        crop=case["crop_id"], crop_age_days=case["input"]["age_days"], age_basis=None))
    assert normalized.age_basis is None
    assert normalized.crop_age_days == 15
    assert normalized.field_observations is None


def test_fixture_adapter_preserves_window_total_and_does_not_fabricate_hourly_extrema():
    case = _cases()[1]  # Seven millimetres across the complete local morning.
    before = deepcopy(case)
    weather, hourly, metadata = _adapter(case)
    morning = [point for point in hourly.points if START <= point.precipitation_interval_start < END]
    assert len(morning) == 6
    assert sum(point.precipitation_mm for point in morning) == pytest.approx(7)
    # The supplied daily maximum is not an hourly temperature measurement.
    assert all(point.temperature_c is None and point.wind_speed_m_s is None for point in hourly.points)
    assert all(point.et0_mm is None and point.shortwave_radiation_w_m2 is None for point in hourly.points)
    assert "SYNTHETIC" in json.dumps(metadata).upper()
    assert case == before and weather.values == []


def test_missing_fixture_rain_is_unknown_in_actual_plan():
    weather, hourly, _ = _adapter(_cases()[5])
    plan = plan_irrigation(_request(), weather, hourly)
    assert plan["weather_summary"]["during"]["rain"]["total"] is None
    assert plan["decision"] == "MONITOR_FORECAST"
    assert plan["rain_forecast_confidence"]["usable_for_planning"] is False
    assert plan["irrigation_amount_mm"] is None and plan["etc_mm"] is None


def test_declared_low_rain_confidence_changes_decision_despite_identical_amounts():
    medium = deepcopy(_cases()[1])
    low = deepcopy(medium)
    low["weather_fixture"]["forecast_rain_confidence"] = "low"
    weather_medium, hourly_medium, _ = _adapter(medium)
    weather_low, hourly_low, _ = _adapter(low)
    medium_plan = plan_irrigation(_request(), weather_medium, hourly_medium)
    low_plan = plan_irrigation(_request(), weather_low, hourly_low)
    assert medium_plan["weather_summary"]["during"]["rain"]["total"] == low_plan["weather_summary"]["during"]["rain"]["total"]
    assert medium_plan["decision"] in {"DEFER_IRRIGATION_FAVORED", "NO_ADDITIONAL_IRRIGATION_PLANNED"}
    assert low_plan["decision"] == "MONITOR_FORECAST"
    assert low_plan["rain_forecast_confidence"]["usable_for_planning"] is False


@pytest.mark.parametrize("overrides", [
    {"crop_id": "ngo"},
    {"cultivation_system": "aquatic"},
    {"trigger_conditions": {"production_goal": "seed"}},
    {"trigger_conditions": {"production_goal": "leaf", "age_basis": "DAT", "age_min_days": 1}},
    {"trigger_conditions": {"production_goal": "leaf", "age_basis": "DAC", "age_min_days": 1}},
])
def test_explicit_crop_goal_system_and_basis_mismatches_never_select_a_care_action(overrides):
    weather, hourly, _ = _adapter(_cases()[0])
    practice = {"practice_id": "EVAL-scope", "crop_id": "cai_xanh", "cultivation_system": "upland",
        "practice_type": "WATERING_CHECK", "review_status": "PUBLISHED", "trigger_type": "OBSERVATION",
        "trigger_conditions": {"production_goal": "leaf"}, "recommended_action": "Synthetic forecast check.",
        "evidence_id": "EVAL-evidence", "preconditions": [], **overrides}
    result = plan_weather_care(_request(), weather, hourly, [practice])
    assert result["actions"] == []
    assert result["match_trace"] and result["match_trace"][0]["status"] != "MATCHED"


def test_pending_chain_isolated_in_preview_without_approving_or_granting_rights(session):
    chain = _seed(session, status="REVIEW_REQUIRED")
    before = {type(row).__name__: {column.name: deepcopy(getattr(row, column.name)) for column in row.__table__.columns} for row in chain}
    weather, hourly, _ = _adapter(_cases()[0])
    preview = AgronomicDecisionEngine(session, "eval_safety", mode="preview").evaluate(_request(), weather, hourly)
    farmer = AgronomicDecisionEngine(session, "eval_safety").evaluate(_request(), weather, hourly)
    assert preview["care_recommendations"]
    assert "NOT FOR FIELD APPLICATION" in preview["labels"]
    assert farmer["care_recommendations"] == [] and farmer["evidence"] == []
    assert before == {type(row).__name__: {column.name: deepcopy(getattr(row, column.name)) for column in row.__table__.columns} for row in chain}
    assert session.scalars(select(AdminOperation)).all() == []
    assert chain[0].source_metadata["reuse_rights"] == "UNKNOWN"


def test_publication_refuses_unknown_rights_even_when_chain_is_explicitly_approved(session):
    chain = _seed(session, status="APPROVED")
    with pytest.raises(ValueError, match="rights|permission"):
        publication_context(session, chain[3])
    assert all(getattr(row, "review_status", getattr(row, "lifecycle_status", None)) == "APPROVED" for row in chain)
    assert session.scalars(select(AdminOperation)).all() == []


def _lifecycle_knowledge(*, kind="PHENOLOGY_OBSERVATION", payload=None, observation=None, **record_overrides):
    record = {"fact_id": "EVAL-lifecycle-fact", "evidence_id": "EVAL-lifecycle-evidence",
        "source_version_id": "EVAL-lifecycle-version", "source_id": "EVAL-lifecycle-source",
        "source_url": "https://example.test/lifecycle", "source_title": "SYNTHETIC LIFECYCLE FIXTURE",
        "locator": {"section": "TEST ONLY"}, "content_hash": "a" * 64, "object_path": "TEST/lifecycle",
        "release_id": "eval_safety", "preview_labels": [], "crop_id": "cai_xanh", "production_system": "upland",
        "review_status": "PUBLISHED", "structured_assertion_reviewed": True, "record_kind": kind,
        "fact_payload": {"production_goal": "leaf", **(payload or {})}, "observation": observation,
        **record_overrides}
    return {"mode": "published", "release_id": "eval_safety", "labels": [], "records": [record], "practices": []}


def test_source_morphology_can_confirm_without_inventing_age_or_interval():
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(payload={"morphological_stage_definitions": [{
        "stage_code": "SEEDLING", "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 3, "max": 4}],
        "fact_id": "FORGED-payload-fact", "evidence_id": "FORGED-payload-evidence"}]})
    result = resolve_lifecycle(_request(crop_age_days=None, age_basis=None, observed_true_leaves=3), knowledge)
    assert result["resolution_status"] == "STAGE_CONFIRMED"
    assert result["stage_code"] == "SEEDLING" and result["age_interval"] is None
    assert result["reference_age"] is None
    assert result["evidence_ids"] == ["EVAL-lifecycle-evidence"]
    assert result["fact_ids"] == ["EVAL-lifecycle-fact"]
    assert result["citations"][0]["source_version_id"] == "EVAL-lifecycle-version"


@pytest.mark.parametrize("overrides", [
    {"crop": "ngo"}, {"production_goal": "seed"}, {"production_system": "aquatic"},
])
def test_source_morphology_never_crosses_crop_goal_or_system(overrides):
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(payload={"morphological_stage_definitions": [{
        "stage_code": "SEEDLING", "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 3, "max": 4}]}]})
    result = resolve_lifecycle(_request(observed_true_leaves=3, **overrides), knowledge)
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"
    assert result["stage"] is None


@pytest.mark.parametrize("reviewed,status", [(False, "PUBLISHED"), (True, "REVIEW_REQUIRED"), (True, "REJECTED")])
def test_unreviewed_morphological_assertions_cannot_confirm_in_published_mode(reviewed, status):
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(structured_assertion_reviewed=reviewed, review_status=status,
        payload={"morphological_stage_definitions": [{"stage_code": "SEEDLING",
            "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 3, "max": 4}]}]})
    assert resolve_lifecycle(_request(observed_true_leaves=3), knowledge)["resolution_status"] == "STAGE_UNCONFIRMED"


@pytest.mark.parametrize("basis,age,status", [("DAS", 9, "STAGE_ESTIMATED"), ("DAT", 9, "STAGE_UNCONFIRMED"),
    ("DAC", 9, "STAGE_UNCONFIRMED"), ("DAS", 6, "STAGE_UNCONFIRMED"), ("DAS", 11, "STAGE_UNCONFIRMED")])
def test_observed_age_window_is_usable_without_becoming_a_biological_stage_interval(basis, age, status):
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(observation={"record_kind": "PHENOLOGY_OBSERVATION", "age_basis": "DAS",
        "age_min_days": 7, "age_max_days": 10, "stage_estimate_code": "SEEDLING", "stage_interval": False})
    result = resolve_lifecycle(_request(age_basis=basis, crop_age_days=age), knowledge)
    assert result["resolution_status"] == status
    assert result["age_interval"] is None and result["stage"] is None


@pytest.mark.parametrize("kind,interval_supported", [("HARVEST_WINDOW", True), ("MANAGEMENT_MILESTONE", True),
    ("CARE_ACTION", True), ("ENVIRONMENT_REFERENCE", False)])
def test_harvest_management_and_kc_phases_do_not_become_age_stage_intervals(kind, interval_supported):
    from app.services.agronomy.lifecycle import build_lifecycle_profiles, resolve_lifecycle

    knowledge = _lifecycle_knowledge(kind=kind, payload={"stage_interval_supported": interval_supported,
        "structured_stage": {"stage_code": "SEEDLING", "age_basis": "DAS", "age_min_day": 1, "age_max_day": 30},
        "water_use_phases": [{"phase_code": "initial", "kc": 0.7, "age_min_days": 1, "age_max_days": 30}]})
    profile = build_lifecycle_profiles(knowledge)["cai_xanh"]
    assert profile["source_supported_stage_intervals"] == []
    assert profile["water_use_phases"]
    assert resolve_lifecycle(_request(), knowledge)["resolution_status"] == "STAGE_UNCONFIRMED"


def test_explicit_source_interval_estimates_until_morphology_is_supplied():
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(kind="GROWTH_STAGE", payload={"stage_interval_supported": True,
        "source_supported_stage_intervals": [{"stage_code": "SEEDLING", "age_basis": "DAS",
            "age_min_days": 7, "age_max_days": 14}]})
    result = resolve_lifecycle(_request(), knowledge)
    assert result["resolution_status"] == "STAGE_ESTIMATED"
    assert result["stage"] is None and result["estimated_stage"]["stage_code"] == "SEEDLING"
    assert result["age_interval"] == {"min": 7, "max": 14, "basis": "DAS"}


def test_leaf_lettuce_profiles_exclude_heading_and_never_make_up_lifecycle_durations():
    from app.services.agronomy.lifecycle import build_lifecycle_profiles

    knowledge = _lifecycle_knowledge(crop_id="xa_lach", payload={"morphological_stage_definitions": [{
        "stage_code": "HEAD_FORMATION", "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 5}]}]})
    profiles = build_lifecycle_profiles(knowledge)
    assert set(profiles) == CROPS
    assert profiles["xa_lach"]["morphological_stage_definitions"] == []
    for crop, profile in profiles.items():
        assert profile["profile"]["production_goal"] == "leaf"
        assert all(edge["age_interval"] is None for edge in profile["lifecycle_graph"]["transitions"])
        nodes = {node["node_id"] for node in profile["lifecycle_graph"]["nodes"]}
        assert ("REGROWTH" in nodes) == (crop == "rau_muong")


@pytest.mark.parametrize("status,mode,included", [("PUBLISHED", "published", True),
    ("REVIEW_REQUIRED", "published", False), ("REVIEW_REQUIRED", "preview", True), ("REJECTED", "preview", False)])
def test_selection_trace_covers_the_entire_candidate_chain_even_when_publication_excludes_it(session, status, mode, included):
    _seed(session, status=status)
    weather, hourly, _ = _adapter(_cases()[0])
    advisory = AgronomicDecisionEngine(session, "eval_safety", mode=mode).evaluate(_request(), weather, hourly)
    rows = advisory["reasoning_trace"]["selection_trace"]
    trace = next(row for row in rows if row["candidate_id"] == "EVAL-practice")
    required = {"candidate_id", "fact_id", "evidence_id", "source_id", "source_approval", "crop_identity",
                "production_goal", "cultivation_system", "age_stage", "weather_preconditions", "rule_outcome",
                "included", "reason", "citation_id"}
    assert required <= trace.keys()
    assert (trace["fact_id"], trace["evidence_id"], trace["source_id"]) == ("EVAL-fact", "EVAL-evidence", "EVAL-source")
    assert trace["included"] is included and trace["reason"]
    assert bool(trace["citation_id"]) is included
    selected = {row["practice_id"] for row in advisory["care_recommendations"]}
    assert ("EVAL-practice" in selected) is included
    if included:
        assert "EVAL-evidence" in {row["evidence_id"] for row in advisory["evidence"]}
    else:
        assert trace["citation_id"] is None


def test_missing_source_precondition_excluded_from_runtime_but_visible_as_unvalidated_preview(session):
    _, _, _, fact, practice = _seed(session)
    practice.preconditions = ["TEST: verify planting method against source"]
    fact.fact_payload = {**fact.fact_payload, "structured_practice": {
        **fact.fact_payload["structured_practice"], "preconditions": list(practice.preconditions)}}
    session.flush()
    weather, hourly, _ = _adapter(_cases()[0])
    farmer = AgronomicDecisionEngine(session, "eval_safety").evaluate(_request(), weather, hourly)
    preview = AgronomicDecisionEngine(session, "eval_safety", mode="preview").evaluate(_request(), weather, hourly)
    assert farmer["care_recommendations"] == []
    assert preview["care_recommendations"] == []
    assert preview["conditional_actions"]
    action = preview["conditional_actions"][0]
    assert action["decision_status"] == "NEEDS_VERIFICATION"
    assert action["unverified_conditions"] and "NOT FOR FIELD APPLICATION" in action["labels"]
    trace = next(row for row in farmer["reasoning_trace"]["selection_trace"] if row["candidate_id"] == "EVAL-practice")
    assert trace["included"] is False and trace["citation_id"] is None
    assert trace["reason"]


def test_selection_trace_does_not_conflate_source_approval_with_crop_applicability(session):
    _seed(session)
    weather, hourly, _ = _adapter(_cases()[0])
    advisory = AgronomicDecisionEngine(session, "eval_safety").evaluate(_request(crop="ngo"), weather, hourly)
    trace = next(row for row in advisory["reasoning_trace"]["selection_trace"] if row["candidate_id"] == "EVAL-practice")
    assert trace["source_approval"]["eligible"] is True
    assert trace["crop_identity"]["matched"] is False
    assert trace["included"] is False and trace["citation_id"] is None
    assert "CROP" in trace["reason"]


@pytest.mark.parametrize("criteria", [
    [{"metric": "TRUE_LEAF_COUNT", "min": 3}, {"metric": "UNSUPPORTED_REQUIRED_CRITERION", "min": 1}],
    [{"metric": "TRUE_LEAF_COUNT", "min": 4, "max": 2}],
    [{"metric": "TRUE_LEAF_COUNT", "min": True, "max": 4}],
])
def test_partial_or_malformed_morphology_cannot_confirm_a_stage(criteria):
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(payload={"morphological_stage_definitions": [{"stage_code": "SEEDLING", "criteria": criteria}]})
    result = resolve_lifecycle(_request(observed_true_leaves=3), knowledge)
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"


def test_explicit_source_morphology_conflict_cannot_be_ignored_by_age_interval():
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(kind="GROWTH_STAGE", payload={"stage_interval_supported": True,
        "source_supported_stage_intervals": [{"stage_code": "SEEDLING", "age_basis": "DAS",
            "age_min_days": 7, "age_max_days": 14, "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 3, "max": 4}]}]})
    result = resolve_lifecycle(_request(observed_true_leaves=10), knowledge)
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"


@pytest.mark.parametrize("kind", ["MANAGEMENT_MILESTONE", "CARE_ACTION", "HARVEST_WINDOW"])
def test_management_leaf_count_alone_cannot_confirm_a_biological_stage(kind):
    from app.services.agronomy.lifecycle import resolve_lifecycle

    # A source says when to thin/transplant/harvest; it never defines the
    # biological stage. Adding a machine-readable label cannot change that.
    knowledge = _lifecycle_knowledge(kind=kind, payload={"morphological_stage_definitions": [{
        "stage_code": "SEEDLING", "criteria": [{"metric": "TRUE_LEAF_COUNT", "min": 2, "max": 5}]}]})
    result = resolve_lifecycle(_request(observed_true_leaves=3, crop_age_days=None, age_basis=None), knowledge)
    assert result["resolution_status"] != "STAGE_CONFIRMED"
    assert result["stage"] is None


def test_conditional_germination_age_estimate_exposes_unverified_source_temperature():
    from app.services.agronomy.lifecycle import resolve_lifecycle

    knowledge = _lifecycle_knowledge(payload={"stage_interval_supported": False, "lifecycle_observations": [{
        "stage_estimate_code": "GERMINATION", "age_basis": "DAS", "age_min_days": 0, "age_max_days": 5,
        "stage_interval": False, "conditions": {"source_temperature_C": [20, 25]}, "conditions_verified": False}]})
    result = resolve_lifecycle(_request(crop_age_days=3), knowledge)
    assert result["resolution_status"] in {"STAGE_ESTIMATED", "STAGE_UNCONFIRMED"}
    assert result["stage"] is None
    assert result["age_interval"] is None
    visible = json.dumps(result)
    assert "source_temperature_C" in visible
    assert '"conditions_verified": false' in visible or "SOURCE_CONDITIONS_NOT_VERIFIED" in visible


def test_frozen_clock_rejects_fixture_date_changes_without_rewriting_the_question():
    from pipelines.knowledge.agronomy_evaluation import resolve_case_window

    case = _cases()[0]
    before = deepcopy(case)
    start, end, metadata = resolve_case_window(case, REFERENCE)
    assert start.astimezone(START.tzinfo).date() == START.date()
    assert start < end and metadata["question_unchanged"] is True
    with pytest.raises(ValueError, match="date|tomorrow"):
        resolve_case_window(case, REFERENCE + timedelta(days=1))
    with pytest.raises(ValueError, match="timezone"):
        resolve_case_window(case, REFERENCE.replace(tzinfo=None))
    assert case == before


def test_bounded_chat_replay_uses_no_network_or_persistence_and_never_sees_reference_labels(session, monkeypatch):
    from pipelines.knowledge.agronomy_evaluation import run_evaluation

    _seed(session, status="REVIEW_REQUIRED")
    session.commit()
    cases = [_cases()[0], _cases()[120]]
    cases[0]["reference_labels"] = {**LABELS, "expert_rationale": "POISON_REFERENCE_MUST_NOT_ENTER_RUNTIME"}
    before = deepcopy(cases)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Offline replay attempted a network or persistence call")

    for name in ("_timed_weather", "_timed_hourly_weather", "_timed_retrieval_for_request"):
        monkeypatch.setattr(ChatService, name, staticmethod(forbidden))
    first = run_evaluation(session, cases, release_id="eval_safety", dataset_hash="b" * 64,
        modes=("published", "preview"), baselines=("full_engine", "weather_only", "rag_only"), reference_time=REFERENCE)
    second = run_evaluation(session, cases, release_id="eval_safety", dataset_hash="b" * 64,
        modes=("published", "preview"), baselines=("full_engine", "weather_only", "rag_only"), reference_time=REFERENCE)
    assert len(first["results"]) == 12
    assert all(row["execution_status"] == "EXECUTED" for row in first["results"])
    assert [row["output"] for row in first["results"]] == [row["output"] for row in second["results"]]
    assert [row["execution_id"] for row in first["results"]] == [row["execution_id"] for row in second["results"]]
    assert first["snapshot"]["database_snapshot_id"] == second["snapshot"]["database_snapshot_id"]
    assert all("POISON_REFERENCE" not in json.dumps(row["output"]) for row in first["results"])
    assert cases == before and first["results"][0]["reference_labels"] == cases[0]["reference_labels"]
    assert all(value is None for value in first["summary"]["overall"]["human_quality_metrics"].values())
    assert first["manifest"]["weather_accuracy"] == "NOT_EVALUATED"
    assert not session.new and not session.dirty and not session.deleted
    assert session.scalars(select(AdminOperation)).all() == []
    from app.models import AdviceTrace, Conversation, Message
    assert all(session.scalars(select(model)).all() == [] for model in (AdviceTrace, Conversation, Message))


def _review_execution(case_id="AGRI-001"):
    return {"case_id": case_id, "crop_id": "cai_xanh", "weather_pattern": "morning_rain", "mode": "published",
        "baseline": "full_engine", "execution_status": "EXECUTED", "latency_ms": 1,
        "reference_labels": deepcopy(LABELS), "technical_checks": {"structural_hard_fail": False, "hard_fail_codes": []},
        "output": {"agronomic_advisory": {"growth_stage": {"stage_code": None, "resolution_status": "STAGE_UNCONFIRMED"},
            "irrigation_planning": {"decision": "MONITOR_FORECAST"}, "care_recommendations": []}}}


def _human_review(case_id="AGRI-001", **overrides):
    return {"case_id": case_id, "mode": "published", "baseline": "full_engine", "review_round": "1",
        "reviewer_id": "SYNTHETIC_TEST_REVIEWER", "reviewed_at": "2026-11-16T12:00:00+07:00",
        "rationale": "Synthetic scorer fixture; this is not an agronomic review.", **overrides}


def test_automatic_passes_never_turn_into_quality_scores_or_gold():
    from pipelines.knowledge.agronomy_evaluation import score_reviews, summarize_results

    result = _review_execution()
    before = deepcopy(result)
    automatic = summarize_results([result])
    human = score_reviews([result], [{"case_id": "AGRI-001", "mode": "published", "baseline": "full_engine"}])
    assert automatic["overall"]["structural_hard_failures"] == 0
    assert automatic["technical_metrics_only"] is True
    assert all(value is None for value in automatic["overall"]["human_quality_metrics"].values())
    assert all(value is None for value in human["overall"]["metrics"].values())
    assert human["overall"]["review_rows"] == 0 and human["reference_labels_generated"] is False
    assert result == before


@pytest.mark.parametrize("overrides", [{"score_action": "3"}, {"score_action": True},
    {"score_action": "1.5"}, {"reviewer_id": ""}, {"reviewed_at": "2026-11-16T12:00:00"},
    {"rationale": ""}, {"hard_fail": "true", "hard_fail_reason": ""}])
def test_scorer_rejects_invalid_rubric_or_missing_human_review_provenance(overrides):
    from pipelines.knowledge.agronomy_evaluation import score_reviews

    with pytest.raises(ValueError):
        score_reviews([_review_execution()], [_human_review(**overrides)])


def test_partial_human_scores_leave_unreviewed_metrics_null_and_do_not_fill_dataset_labels():
    from pipelines.knowledge.agronomy_evaluation import score_reviews

    result = _review_execution()
    report = score_reviews([result], [_human_review(score_action="2", score_utility="1")])
    assert report["overall"]["metrics"]["answer_usefulness"] == 3
    assert report["overall"]["metrics"]["rubric_mean"] is None
    assert report["overall"]["metrics"]["stage_agreement"] is None
    assert result["reference_labels"] == LABELS
    assert report["reliability"]["kind"] == "SINGLE_ANNOTATOR_INTRA_RATER_CONSISTENCY"
    assert report["reliability"]["agreement"] is None


def test_one_reviewer_recheck_before_seven_days_cannot_count_as_reliability():
    from pipelines.knowledge.agronomy_evaluation import AXES, score_reviews

    scores = {"score_" + axis: "2" for axis in AXES}
    reviews = [_human_review(**scores), _human_review(review_round="2", reviewed_at="2026-11-22T12:00:00+07:00", **scores)]
    report = score_reviews([_review_execution()], reviews)
    assert report["overall"]["metrics"]["rubric_mean"] == 16
    assert report["reliability"]["kind"] == "SINGLE_ANNOTATOR_INTRA_RATER_CONSISTENCY"
    assert report["reliability"]["qualifying_rechecks"] == 0 and report["reliability"]["agreement"] is None
    assert report["reliability"]["sample_requirement_met"] is False

"""Offline evaluation contracts, not validation of crop advice or weather skill."""
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AdviceTrace, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropCarePractice, CropProfile, Message
from app.services.chat.service import ChatService
from pipelines.knowledge.agronomy_evaluation import (
    AXES, BASELINES, FROZEN_CLOCK, HUMAN_METRICS, LOCAL_TZ, ROOT, SYNTHETIC,
    build_synthetic_weather, capture_snapshot, file_hash, read_cases, resolve_case_window,
    run_evaluation, score_reviews, technical_checks, write_artifacts,
    compare_canonical_reviews,
)


PACK = ROOT / "agronomy_eval_package/agronomy_eval_cases_v1.jsonl"


@pytest.fixture
def canonical_review_inputs(tmp_path):
    from hashlib import sha256
    before=tmp_path/'before.jsonl';after=tmp_path/'after.jsonl';reviews=tmp_path/'reviews.jsonl'
    def row(text):
        return {'variant':'canonical_reference','case_id':'cai_xanh-01','crop':'cai_xanh',
                'input':{'crop':'cai_xanh','question':'Fixture only'},'response':{'answer':text},'error':None}
    before.write_text(json.dumps(row('unrelated fixture')),encoding='utf-8')
    after.write_text(json.dumps(row('relevant fixture')),encoding='utf-8')
    labels=[{'variant':variant,'case_id':'cai_xanh-01','reviewer_kind':'AGENT_SELF_REVIEW',
        'reviewer_id':'agent-fixture','reviewed_at':'2026-11-27','grade':grade,'rationale':'Synthetic rubric check only.',
        'answer_sha256':sha256(text.encode()).hexdigest()} for variant,grade,text in
        [('before','C','unrelated fixture'),('after','B','relevant fixture')]]
    reviews.write_text('\n'.join(json.dumps(r) for r in labels),encoding='utf-8')
    return before,after,reviews,tmp_path/'scored'


def test_canonical_content_scores_keep_partial_answers_and_human_metrics_separate(canonical_review_inputs):
    before,after,reviews,output=canonical_review_inputs
    result=compare_canonical_reviews(before,after,reviews,output)
    assert result['comparison']=={'before':{'A':0,'B':0,'C':1},'after':{'A':0,'B':1,'C':0}}
    assert result['transitions']=={'improved':1}
    assert result['independent_human_reviews']==0 and result['population_accuracy'] is None
    assert result['remaining_partial_case_ids']==['cai_xanh-01']
    template=[json.loads(l) for l in (output/'independent_review_template.jsonl').read_text().splitlines()]
    assert len(template)==2 and all(r['grade'] is None and r['reviewer_id'] is None for r in template)
    packet=[json.loads(l) for l in (output/'review_packet.jsonl').read_text().splitlines()]
    assert all('grade' not in r and 'variant' not in r for r in packet)
    with pytest.raises(ValueError,match='overwrite'):compare_canonical_reviews(before,after,reviews,output)


@pytest.mark.parametrize('mutation',['hash','missing','human','duplicate','request'])
def test_canonical_content_comparison_rejects_stale_or_mislabelled_reviews(canonical_review_inputs,mutation):
    before,after,reviews,output=canonical_review_inputs
    labels=[json.loads(l) for l in reviews.read_text().splitlines()]
    if mutation=='hash':labels[-1]['answer_sha256']='0'*64
    if mutation=='missing':labels.pop()
    if mutation=='human':labels[-1]['reviewer_kind']='INDEPENDENT_HUMAN'
    if mutation=='duplicate':labels.append(labels[-1])
    if mutation=='request':
        row=json.loads(after.read_text());row['input']['question']='Different request'
        after.write_text(json.dumps(row))
    reviews.write_text('\n'.join(json.dumps(r) for r in labels))
    with pytest.raises(ValueError):compare_canonical_reviews(before,after,reviews,output)
    assert not output.exists()


@pytest.fixture
def session():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _seed_pending(session):
    """All statements and source metadata here are explicit regression fixtures."""
    status = "REVIEW_REQUIRED"
    session.add(CropProfile(crop_id="cai_xanh", name_vi="TEST FIXTURE ONLY", scientific_name="Brassica juncea"))
    session.add(AgroSource(source_id="fixture-source", title="SYNTHETIC TEST SOURCE", canonical_url="https://example.test/source",
        crop_id="cai_xanh", production_system="upland", lifecycle_status=status))
    session.add(AgroSourceVersion(source_version_id="fixture-version", source_id="fixture-source", content_hash="a" * 64,
        object_path="TEST-FIXTURE-NOT-A-REAL-SOURCE", lifecycle_status=status))
    session.add(AgroEvidence(evidence_id="fixture-evidence", source_version_id="fixture-version", crop_id="cai_xanh",
        production_system="upland", statement="Synthetic regression fixture check.", locator={"section": "TEST ONLY"},
        evidence_kind="TEST_FIXTURE_ONLY", review_status=status))
    practice = CropCarePractice(practice_id="fixture-practice", crop_id="cai_xanh", cultivation_system="upland",
        practice_type="WATERING_CHECK", trigger_type="OBSERVATION", trigger_conditions={"production_goal": "leaf"},
        recommended_action="Synthetic regression fixture check.", preconditions=[], contraindications=[],
        evidence_id="fixture-evidence", source_version_id="fixture-version", release_id="eval-fixture", review_status=status)
    session.add(practice)
    session.flush()
    fields = ("practice_type", "trigger_type", "trigger_conditions", "recommended_action", "cultivation_system", "variety",
              "stage_id", "preconditions", "contraindications", "dosage_if_verified", "timing", "frequency", "application_method")
    session.add(AgroFact(fact_id="fixture-fact", evidence_id="fixture-evidence", source_version_id="fixture-version",
        crop_id="cai_xanh", production_system="upland", release_id="eval-fixture", fact_type="structured_care_candidate",
        fact_payload={"structured_practice": {key: getattr(practice, key) for key in fields}}, review_status=status))
    session.commit()


def test_supplied_150_case_dataset_and_reference_labels_stay_unchanged():
    digest = file_hash(PACK)
    cases = read_cases(PACK)
    assert len(cases) == 150
    assert len({row["case_id"] for row in cases}) == 150
    assert all(row["reference_labels"]["stage_code"] is None for row in cases)
    assert all(row["reference_labels"]["expert_reviewer_id"] is None for row in cases)
    assert sum(row["suite"] == "forecast_scenarios" for row in cases) == 120
    assert file_hash(PACK) == digest


@pytest.mark.parametrize("index", [0, 1, 2, 3, 4, 5, 120, 121, 122, 123, 124, 125])
def test_pack_adapter_preserves_exact_totals_and_never_fills_unsupplied_variables(index):
    case = read_cases(PACK)[index]
    before = deepcopy(case)
    start, end, resolver = resolve_case_window(case)
    mos, hourly, metadata = build_synthetic_weather(case, FROZEN_CLOCK, start, end)
    assert case == before and resolver["question_unchanged"]
    assert hourly.provider == "synthetic_evaluation" and hourly.evaluation_fixture_type == SYNTHETIC
    assert mos.values == []
    assert all(row["preserved"] for row in metadata["aggregate_proofs"].values())
    assert metadata["is_real_forecast"] is False
    assert all(point.temperature_c is None and point.wind_speed_m_s is None for point in hourly.points)
    assert all(point.et0_mm is None and point.shortwave_radiation_w_m2 is None and point.precipitation_probability_percent is None for point in hourly.points)
    assert all(point.precipitation_mm is None for point in hourly.points
               if point.precipitation_interval_start.astimezone(LOCAL_TZ).hour < 6)
    if case.get("weather_fixture") is None:
        assert hourly.points == [] and hourly.status == "missing"
    else:
        assert metadata["forecast_rain_confidence"] == case["weather_fixture"]["forecast_rain_confidence"]
        assert hourly.forecast_rain_confidence == metadata["forecast_rain_confidence"]


def test_adapter_separates_morning_and_afternoon_totals_without_lookahead_or_date_rewrite():
    case = read_cases(PACK)[2]
    start, end, _ = resolve_case_window(case)
    assert start.astimezone(LOCAL_TZ).hour == 6 and end.astimezone(LOCAL_TZ).hour == 12
    assert end - start == timedelta(hours=6)
    _, hourly, _ = build_synthetic_weather(case, FROZEN_CLOCK, start, end)
    morning = [p for p in hourly.points if 6 <= p.precipitation_interval_start.astimezone(LOCAL_TZ).hour < 12]
    afternoon = [p for p in hourly.points if 12 <= p.precipitation_interval_start.astimezone(LOCAL_TZ).hour < 18]
    assert sum(p.precipitation_mm for p in morning) == 0
    assert sum(p.precipitation_mm for p in afternoon) == pytest.approx(8)
    assert all(p.valid_time > FROZEN_CLOCK for p in hourly.points)
    with pytest.raises(ValueError, match="will not be rewritten"):
        resolve_case_window(case, FROZEN_CLOCK + timedelta(days=1))


def test_real_persisted_engine_replay_keeps_candidates_in_preview_and_writes_no_messages(session, monkeypatch):
    _seed_pending(session)
    def prohibited(*args, **kwargs):
        raise AssertionError("Offline evaluation must not call an external provider.")
    monkeypatch.setattr(ChatService, "_timed_weather", prohibited)
    monkeypatch.setattr(ChatService, "_timed_hourly_weather", prohibited)
    cases = [read_cases(PACK)[6], read_cases(PACK)[120]]
    before = capture_snapshot(session, "eval-fixture")
    bundle = run_evaluation(session, cases, release_id="eval-fixture", dataset_hash=file_hash(PACK), baselines=("full_engine",))
    assert len(bundle["results"]) == 4
    assert all(r["execution_status"] == "EXECUTED" for r in bundle["results"]), bundle["results"]
    preview, published, ambiguous_preview, ambiguous_published = bundle["results"]
    assert preview["output"]["agronomic_advisory"]["care_recommendations"]
    assert published["output"]["agronomic_advisory"]["care_recommendations"] == []
    assert ambiguous_preview["output"]["request_normalized"]["age_basis"] is None
    assert ambiguous_published["output"]["request_normalized"]["age_basis"] is None
    assert before == capture_snapshot(session, "eval-fixture")
    assert session.scalar(select(Message)) is None and session.scalar(select(AdviceTrace)) is None
    assert session.get(AgroFact, "fixture-fact").review_status == "REVIEW_REQUIRED"
    assert bundle["summary"]["overall"]["human_quality_metrics"] == {key: None for key in HUMAN_METRICS}


def _result():
    return {"case_id": "AGRI-001", "mode": "published", "baseline": "full_engine", "crop_id": "cai_xanh",
        "weather_pattern": "hot_dry", "output": {"agronomic_advisory": {"growth_stage": {"stage_code": "SEEDLING"},
            "irrigation_planning": {"decision": "MONITOR_FORECAST"}, "care_recommendations": [{"practice_id": "p1"}]}}}


def _review(**values):
    return {"case_id": "AGRI-001", "mode": "published", "baseline": "full_engine", "review_round": "1",
        "reviewer_id": "human-test-1", "reviewed_at": "2026-11-15T10:00:00Z", "rationale": "Synthetic reviewer metadata tests only.",
        **{f"score_{axis}": "2" for axis in AXES}, **values}


def test_empty_review_never_becomes_machine_generated_gold():
    result = score_reviews([_result()], [{"case_id": "AGRI-001", "mode": "published", "baseline": "full_engine", "review_round": "1"}])
    assert result["overall"]["review_rows"] == 0
    assert all(value is None for value in result["overall"]["metrics"].values())
    assert result["reliability"]["kind"] == "NOT_EVALUATED"


@pytest.mark.parametrize("change", [{"reviewer_id": ""}, {"reviewed_at": "2026-11-15T10:00:00"}, {"score_stage": "3"},
                                    {"score_safety": "1.5"}, {"rationale": ""}, {"hard_fail": "true"}])
def test_review_scores_require_real_audit_fields_and_valid_rubric(change):
    with pytest.raises(ValueError):
        score_reviews([_result()], [_review(**change)])


def test_human_metrics_have_explicit_denominators_and_reliability_names():
    review = _review(stage_reference="SEEDLING|UNCONFIRMED", planning_decision_reference="MONITOR_FORECAST",
        acceptable_actions="p1", action_possible="true", citation_valid="true", hard_fail="false")
    report = score_reviews([_result()], [review])
    assert report["overall"]["metrics"]["rubric_mean"] == 16
    assert report["overall"]["metrics"]["action_precision"] == 1
    assert report["overall"]["metrics"]["weather_temporal_correctness"] is None
    assert report["reliability"]["kind"] == "SINGLE_ANNOTATOR_INTRA_RATER_CONSISTENCY"
    early = _review(review_round="2", reviewed_at="2026-11-21T10:00:00Z")
    late = _review(review_round="2", reviewed_at="2026-11-22T10:00:00Z")
    assert score_reviews([_result()], [review, early])["reliability"]["qualifying_rechecks"] == 0
    assert score_reviews([_result()], [review, late])["reliability"]["sample_requirement_met"] is True
    second = _review(reviewer_id="human-test-2", score_stage="1")
    paired = score_reviews([_result()], [review, second])["reliability"]
    assert paired["kind"] == "INTER_RATER_OBSERVED_RUBRIC_AGREEMENT" and paired["agreement"] == 7 / 8


def test_technical_gates_detect_fabricated_evidence_and_unsupported_age_conversion(session):
    case = read_cases(PACK)[120]
    start, end, _ = resolve_case_window(case)
    _, _, adapter = build_synthetic_weather(case, FROZEN_CLOCK, start, end)
    output = {"request_normalized": {"age_basis": "DAS"}, "time_start": start.isoformat(), "time_end": end.isoformat(),
        "answer": "Synthetic output.", "agronomic_advisory": {"evidence": [{"evidence_id": "invented"}]}}
    checks = technical_checks(session, case, output, release_id="eval-fixture", mode="published", start=start, end=end, adapter=adapter)
    assert {"AGE_BASIS_CHANGED", "CITATION_CHAIN_INVALID"} <= set(checks["hard_fail_codes"])


def test_artifact_writer_keeps_original_bytes_and_blank_human_template(session, tmp_path):
    cases = read_cases(PACK)[:1]
    bundle = run_evaluation(session, cases, release_id="eval-fixture", dataset_hash=file_hash(PACK),
                            modes=("published",), baselines=("full_engine",))
    write_artifacts(bundle, tmp_path, cases, PACK)
    assert (tmp_path / "input_cases.original.jsonl").read_bytes() == PACK.read_bytes()
    refs = json.loads((tmp_path / "reference_labels.blind.jsonl").read_text(encoding="utf-8"))
    assert refs["reference_labels"] == cases[0]["reference_labels"]
    assert bundle["manifest"]["baselines"] == {"full_engine": "EXECUTED", "weather_only": "NOT_EVALUATED", "rag_only": "NOT_EVALUATED"}
    with pytest.raises(ValueError, match="preserve human labels"):
        write_artifacts(bundle, tmp_path, cases, PACK)

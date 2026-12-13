"""Evidence, units, age basis and forecast interval safety gates."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropEnvironmentRequirement, CropGrowthStage, CropProfile
from app.schemas.chat import ChatRequest, FieldObservations
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.schemas.weather import WeatherContextResponse
from app.services.agronomy.decision import (
    AgronomicDecisionEngine, ForecastObservation, compare_requirement,
    complete_interval_total, resolve_stage, weather_observations, match_care_practice,
)
from app.services.agronomy.editor import create_draft, review_draft


T0 = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)


def stage(code="SEEDLING", minimum=10, maximum=20, basis="DAS", status="PUBLISHED", system="upland"):
    return SimpleNamespace(stage_id=code, stage_code=code, stage_name_vi=code, age_min_day=minimum,
                           age_max_day=maximum, age_basis=basis, review_status=status,
                           cultivation_system=system, variety=None, evidence_id=f"e-{code}",
                           morphological_indicators=["lá thật"], uncertainty=None)


def requirement(**overrides):
    fields = dict(requirement_id="r1", evidence_id="e1", review_status="PUBLISHED", stage_id=None,
                  cultivation_system="upland", variety=None, metric="AIR_TEMPERATURE", value_min=20.0,
                  value_max=30.0, unit="°C", statistic="INSTANT", temporal_basis="HOUR",
                  exposure_duration_hours=None, measurement_height_m=2.0, reference_kind="OPTIMAL")
    fields.update(overrides)
    return SimpleNamespace(**fields)


def observation(**overrides):
    fields = dict(metric="AIR_TEMPERATURE", value=35.0, unit="°C", statistic="INSTANT",
                  temporal_basis="HOUR", interval_start=T0, interval_end=T0,
                  source="open_meteo_hourly", measurement_height_m=2.0)
    fields.update(overrides)
    return ForecastObservation(**fields)


def test_das_does_not_equal_dat():
    rows = [stage()]
    assert resolve_stage(rows, age_days=15, age_basis="DAS", cultivation_system="upland")["status"] == "RESOLVED"
    assert resolve_stage(rows, age_days=15, age_basis="DAT", cultivation_system="upland")["status"] == "MISSING_EVIDENCE"


def test_missing_age_and_unpublished_stage_do_not_resolve():
    assert resolve_stage([stage()], age_days=None, age_basis="DAS", cultivation_system="upland")["status"] == "INSUFFICIENT_INFORMATION"
    assert resolve_stage([stage(status="REVIEW_REQUIRED")], age_days=15, age_basis="DAS", cultivation_system="upland")["status"] == "MISSING_EVIDENCE"


def test_stage_boundary_and_morphological_conflict():
    rows = [stage(maximum=15), stage(code="VEGETATIVE", minimum=15, maximum=30)]
    assert resolve_stage(rows, age_days=15, age_basis="DAS", cultivation_system="upland")["status"] == "TRANSITION"
    assert resolve_stage([stage()], age_days=15, age_basis="DAS", cultivation_system="upland", observed_stage="BOLTING")["status"] == "OBSERVATION_CONFLICT"


def test_regrowth_requires_dac_and_right_system():
    rows = [stage(code="REGROWTH", basis="DAC", system="aquatic")]
    assert resolve_stage(rows, age_days=5, age_basis="DAS", cultivation_system="aquatic")["status"] == "MISSING_EVIDENCE"
    assert resolve_stage(rows, age_days=5, age_basis="DAC", cultivation_system="upland")["status"] == "MISSING_EVIDENCE"


def test_stage_estimate_is_not_confirmation_without_numeric_morphology():
    result = resolve_stage([stage()], age_days=15, age_basis="DAS", cultivation_system="upland",
                           observed_stage="SEEDLING", observed_true_leaves=3)
    assert result["resolution_status"] == "STAGE_ESTIMATED"
    assert result["stage"] is None
    assert result["estimated_stage"]["stage_code"] == "SEEDLING"


def test_source_bound_morphology_confirms_or_conflicts_with_age():
    row = stage()
    row.morphological_indicators = [{"metric": "TRUE_LEAF_COUNT", "min": 2, "max": 4}]
    result = resolve_stage([row], age_days=15, age_basis="DAS", cultivation_system="upland", observed_true_leaves=3)
    assert result["resolution_status"] == "STAGE_CONFIRMED"
    assert result["evidence_ids"] == ["e-SEEDLING"]
    conflict = resolve_stage([row], age_days=15, age_basis="DAS", cultivation_system="upland", observed_true_leaves=8)
    assert conflict["status"] == "OBSERVATION_CONFLICT"
    assert conflict["resolution_status"] == "STAGE_UNCONFIRMED"
    assert conflict["stage"] is None


def test_morphology_alone_does_not_manufacture_an_age_interval():
    result = resolve_stage([], age_days=15, age_basis="DAS", cultivation_system="upland", observed_true_leaves=2)
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"
    assert result["age_interval"] is None
    assert result["missing_information"] == ["published_stage_interval"]


def test_harvest_window_annotation_cannot_resolve_a_biological_stage():
    row = stage(code="HARVEST_READY", minimum=30, maximum=40)
    row.expected_changes = ["record_kind:HARVEST_WINDOW"]
    result = resolve_stage([row], age_days=35, age_basis="DAS", cultivation_system="upland")
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"


def test_care_fact_must_bind_preconditions_and_dose():
    from app.models import CropCarePractice
    from app.services.agronomy.editor import fact_supports_row
    row = CropCarePractice(practice_type="FERTILIZATION", trigger_type="OBSERVATION", trigger_conditions={},
                           recommended_action="Fixture", cultivation_system="upland", variety=None,
                           preconditions=["Fixture condition"], contraindications=[], dosage_if_verified=None)
    fields = ("practice_type", "trigger_type", "trigger_conditions", "recommended_action", "cultivation_system", "variety")
    fact = AgroFact(fact_payload={"structured_practice": {key: getattr(row, key) for key in fields}})
    assert not fact_supports_row(fact, row)
    fact.fact_payload["structured_practice"]["preconditions"] = ["Fixture condition"]
    assert fact_supports_row(fact, row)
    row.dosage_if_verified = {"amount": 5}
    assert not fact_supports_row(fact, row)


def test_stage_scope_matches_planting_method_and_variety():
    row = stage()
    row.planting_method, row.variety = "transplant", "leaf"
    result = resolve_stage([row], age_days=15, age_basis="DAS", cultivation_system="upland",
                           planting_method="direct_sowing", variety="leaf")
    assert result["resolution_status"] == "STAGE_UNCONFIRMED"


def practice(**overrides):
    values = dict(practice_id="p1", evidence_id="e1", review_status="PUBLISHED", cultivation_system="upland",
                  variety=None, practice_type="DRAINAGE", dosage_if_verified=None, preconditions=[],
                  trigger_type="OBSERVATION", trigger_conditions={"flood_observed": True})
    values.update(overrides)
    return SimpleNamespace(**values)


def care_request(**overrides):
    return ChatRequest(question="Fixture only", crop="ngo", crop_age_days=15, age_basis="DAS",
                       production_system="upland", **overrides)


def test_forecast_does_not_establish_field_flood_or_disease():
    assert match_care_practice(practice(), care_request(), [])["status"] == "MISSING_INFORMATION"
    field = FieldObservations(observed_at=T0, flood_observed=False)
    assert match_care_practice(practice(), care_request(field_observations=field), [])["status"] == "NOT_APPLICABLE"
    field.flood_observed = True
    matched = match_care_practice(practice(), care_request(field_observations=field), [])
    assert matched["status"] == "MATCHED"
    assert matched["basis"] == "field_observation"
    assert matched["comparison"] is None


@pytest.mark.parametrize("crop,age,basis", [
    ("cai_xanh", 12, "DAS"), ("xa_lach", 20, "DAT"),
    ("rau_muong", 13, "DAC"), ("ngo", 15, "DAS"), ("cai_cuc", 15, "DAS"),
])
@pytest.mark.parametrize("scenario,temperature,rain,wind", [
    ("heavy_rain", 25, 25, 2), ("strong_wind", 25, 0, 25),
    ("prolonged_heat", 40, 0, 2), ("dry_forecast", 25, 0, 2),
])
def test_adverse_forecast_does_not_create_unsourced_crop_actions(crop, age, basis, scenario, temperature, rain, wind):
    """Synthetic weather checks the gate; these numbers are not crop thresholds."""
    database = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(database)
    points = []
    for hour in range(72):
        start, end = T0 + timedelta(hours=hour), T0 + timedelta(hours=hour + 1)
        points.append(HourlyWeatherPoint(
            valid_time=end, precipitation_interval_start=start, precipitation_interval_end=end,
            et0_interval_start=start, et0_interval_end=end, radiation_interval_start=start,
            radiation_interval_end=end, temperature_c=temperature, precipitation_mm=rain,
            wind_speed_m_s=wind, relative_humidity_percent=50,
        ))
    hourly = HourlyWeatherContextResponse(status="available", requested_latitude=14, requested_longitude=109,
                                          hours_requested=72, points=points)
    weather = WeatherContextResponse(status="missing", requested_start=T0,
                                     requested_end=T0 + timedelta(hours=72), limitations=[])
    with Session(database) as session:
        session.add(CropProfile(crop_id=crop, name_vi=crop, scientific_name="Test fixture only"))
        session.commit()
        result = AgronomicDecisionEngine(session, "fixture").evaluate(
            ChatRequest(question=scenario, crop=crop, crop_age_days=age, age_basis=basis,
                        production_system="upland"), weather, hourly)
        assert result["growth_stage"]["resolution_status"] == "STAGE_UNCONFIRMED"
        assert result["weather_summary"]["hourly_status"] == "available"
        assert result["weather_comparisons"] == result["risks"] == result["care_recommendations"] == []
        assert result["water_assessment"]["complete_hourly_rain_mm"] == rain * 72
        assert result["water_assessment"]["irrigation_required"] is None


def test_weather_trigger_retains_forecast_basis_without_asserting_field_damage():
    comparison = {"requirement_id": "fixture-r", "status": "EVIDENCE_BACKED_RISK"}
    row = practice(trigger_type="WEATHER_COMPARISON",
                   trigger_conditions={"requirement_id": "fixture-r", "comparison_status": "EVIDENCE_BACKED_RISK"})
    matched = match_care_practice(row, care_request(), [comparison])
    assert matched["status"] == "MATCHED"
    assert matched["basis"] == "forecast_risk"
    assert matched["observed_at"] is None
    assert "confirmed_damage" not in matched


def test_care_never_reads_pending_or_unsupported_conditions():
    field = FieldObservations(observed_at=T0, flood_observed=True)
    request = care_request(field_observations=field)
    assert match_care_practice(practice(review_status="REVIEW_REQUIRED"), request, [])["status"] == "NOT_PUBLISHED"
    unknown = match_care_practice(practice(trigger_conditions={"invented_condition": True}), request, [])
    assert unknown["status"] == "MISSING_INFORMATION"
    assert "invented_condition" in unknown["missing_information"]


def test_fertilizer_requires_history_and_confirmed_source_preconditions():
    row = practice(practice_type="FERTILIZATION", trigger_conditions={"true_leaf_count": [2, 3]},
                   preconditions=["Check previous applications"])
    field = FieldObservations(observed_at=T0)
    request = care_request(observed_true_leaves=2, field_observations=field)
    blocked = match_care_practice(row, request, [])
    assert blocked["status"] == "MISSING_INFORMATION"
    assert "fertilization_history_known" in blocked["missing_information"]
    field.fertilization_history_known = True
    field.confirmed_preconditions = ["Check previous applications"]
    assert match_care_practice(row, request, [])["status"] == "MATCHED"
    row.dosage_if_verified = {"amount": 1}
    assert match_care_practice(row, request, [])["status"] == "REQUIRES_SEPARATE_ASSESSMENT"


def test_observed_symptoms_are_required_and_no_product_action_is_automatic():
    row = practice(practice_type="IPM", trigger_conditions={"symptoms_observed": True})
    field = FieldObservations(observed_at=T0, symptoms_observed=False)
    assert match_care_practice(row, care_request(field_observations=field), [])["status"] == "NOT_APPLICABLE"
    assert match_care_practice(practice(practice_type="PESTICIDE_APPLICATION"), care_request(), [])["status"] == "UNSUPPORTED_ACTION"


def test_care_age_trigger_keeps_das_dat_dac_and_leaf_observations_separate():
    row = practice(trigger_conditions={"age_basis": "DAC", "age_min": 12, "age_max": 15})
    field = FieldObservations(observed_at=T0)
    assert match_care_practice(row, care_request(field_observations=field), [])["status"] == "NOT_APPLICABLE"


def test_observation_requires_timestamp_timezone():
    from pydantic import ValidationError
    with pytest.raises(ValidationError, match="timezone"):
        FieldObservations(observed_at=datetime(2026, 11, 15))


def test_engine_observation_action_requires_full_published_chain_and_cites_it():
    from app.models import CropCarePractice
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(CropProfile(crop_id="ngo", name_vi="Ngò", scientific_name="Coriandrum sativum"))
        session.add(AgroSource(source_id="s", title="Test fixture only", canonical_url="https://example.test/fixture",
                               crop_id="ngo", production_system="upland", lifecycle_status="PUBLISHED", source_metadata={}))
        session.flush()
        session.add(AgroSourceVersion(source_version_id="v", source_id="s", content_hash="a" * 64,
                                      object_path="test", lifecycle_status="PUBLISHED"))
        session.flush()
        session.add(AgroEvidence(evidence_id="e", source_version_id="v", crop_id="ngo", production_system="upland",
                                 statement="Test fixture", locator={"section": "fixture"}, evidence_kind="TEST", review_status="PUBLISHED"))
        row = CropCarePractice(practice_id="p", crop_id="ngo", practice_type="DRAINAGE", trigger_type="OBSERVATION",
                               trigger_conditions={"flood_observed": True}, recommended_action="Fixture drainage check",
                               cultivation_system="upland", preconditions=[], contraindications=[], evidence_id="e",
                               source_version_id="v", release_id="test", review_status="PUBLISHED")
        session.add(row)
        session.flush()
        fields = ("practice_type", "trigger_type", "trigger_conditions", "recommended_action", "cultivation_system", "variety")
        fact = AgroFact(fact_id="f", evidence_id="e", source_version_id="v", crop_id="ngo", production_system="upland",
                        release_id="test", fact_type="structured_practice", review_status="PUBLISHED", published_at=T0,
                        fact_payload={"structured_practice": {key: getattr(row, key) for key in fields}})
        session.add(fact)
        session.commit()
        request = care_request(field_observations=FieldObservations(observed_at=T0, flood_observed=True)).model_copy(
            update={"question": "Kiểm tra thoát nước khi đã quan sát ngập."})
        weather = WeatherContextResponse(status="missing", limitations=[])
        result = AgronomicDecisionEngine(session, "test").evaluate(request, weather)
        assert result["care_recommendations"][0]["evidence_ids"] == ["e"]
        assert result["care_recommendations"][0]["basis"] == "field_observation"
        assert result["evidence"][0]["locator"] == {"section": "fixture"}
        for model, identifier, field in ((AgroEvidence, "e", "review_status"),
                                         (AgroSourceVersion, "v", "lifecycle_status"),
                                         (AgroSource, "s", "lifecycle_status")):
            target = session.get(model, identifier)
            for pending_status in ("REVIEW_REQUIRED", "APPROVED"):
                setattr(target, field, pending_status)
                session.commit()
                assert AgronomicDecisionEngine(session, "test").evaluate(request, weather)["care_recommendations"] == []
            setattr(target, field, "PUBLISHED")
            session.commit()
        fact.review_status = "REVIEW_REQUIRED"
        session.commit()
        assert AgronomicDecisionEngine(session, "test").evaluate(request, weather)["care_recommendations"] == []


@pytest.mark.parametrize("overrides,expected", [
    ({"unit": "K"}, "INSUFFICIENT_EVIDENCE"),
    ({"statistic": "DAILY_MAX"}, "INSUFFICIENT_EVIDENCE"),
    ({"temporal_basis": "DAY"}, "INSUFFICIENT_EVIDENCE"),
    ({"measurement_height_m": 10.0}, "INSUFFICIENT_EVIDENCE"),
    ({"cultivation_system": "aquatic"}, "NOT_APPLICABLE"),
    ({"variety": "head"}, "NOT_APPLICABLE"),
    ({"review_status": "REVIEW_REQUIRED"}, "INSUFFICIENT_EVIDENCE"),
    ({"reference_kind": "OPTIMAL"}, "ABOVE_REFERENCE"),
    ({"reference_kind": "STRESS"}, "EVIDENCE_BACKED_RISK"),
])
def test_comparison_requires_matching_context(overrides, expected):
    result = compare_requirement(requirement(**overrides), observation(), stage_id=None,
                                 cultivation_system="upland", variety="leaf")
    assert result["status"] == expected


def test_heat_reference_never_orders_irrigation():
    result = compare_requirement(requirement(), observation(), stage_id=None, cultivation_system="upland")
    assert result["status"] == "ABOVE_REFERENCE"
    assert "irrigation_required" not in result


def test_rain_intervals_must_cover_whole_window_without_overlap():
    items = [observation(metric="RAINFALL", value=2.0, unit="mm", statistic="SUM",
                         interval_start=T0 + timedelta(hours=i), interval_end=T0 + timedelta(hours=i + 1))
             for i in range(2)]
    assert complete_interval_total(items, T0, T0 + timedelta(hours=2)) == 4.0
    assert complete_interval_total(items[:1], T0, T0 + timedelta(hours=2)) is None
    assert complete_interval_total(items + items[:1], T0, T0 + timedelta(hours=2)) is None


def test_hourly_and_mos_are_distinct_and_six_hour_rain_remains_interval():
    hourly = HourlyWeatherContextResponse(status="available", requested_latitude=14, requested_longitude=109,
                                          hours_requested=1, points=[HourlyWeatherPoint(
        valid_time=T0 + timedelta(hours=1), precipitation_interval_start=T0,
        precipitation_interval_end=T0 + timedelta(hours=1), et0_interval_start=T0,
        et0_interval_end=T0 + timedelta(hours=1), radiation_interval_start=T0,
        radiation_interval_end=T0 + timedelta(hours=1), precipitation_mm=1.0)])
    from app.schemas.weather import ForecastValueResponse
    mos = WeatherContextResponse(status="available", limitations=[], values=[ForecastValueResponse(
        target="tp", raw_value=0.002, corrected_value=0.002, unit="m",
        valid_time=T0 + timedelta(hours=6), interval_start=T0, interval_end=T0 + timedelta(hours=6),
        lead_time_hours=6, quality_flags={})])
    observations = weather_observations(mos, hourly)
    assert [(item.source, item.interval_end - item.interval_start) for item in observations] == [
        ("open_meteo_hourly", timedelta(hours=1)), ("ecmwf_open_data_mos", timedelta(hours=6))]


def test_mos_wind_components_and_accumulated_shortwave_keep_native_semantics():
    from app.schemas.weather import ForecastValueResponse

    def value(target, corrected, unit, interval_end):
        return ForecastValueResponse(target=target, raw_value=corrected, corrected_value=corrected,
                                     unit=unit, valid_time=interval_end, interval_start=T0,
                                     interval_end=interval_end, lead_time_hours=6, quality_flags={})

    weather = WeatherContextResponse(status="available", limitations=[], values=[
        value("10u", 3, "m s**-1", T0 + timedelta(hours=6)),
        value("10v", 4, "m s**-1", T0 + timedelta(hours=6)),
        value("ssr", 1800000, "J m**-2", T0 + timedelta(hours=6)),
    ])
    result = weather_observations(weather, None)
    assert [(item.metric, item.value, item.unit, item.statistic, item.temporal_basis)
            for item in result] == [
        ("SHORTWAVE_RADIATION", 1800000, "J/m²", "SUM", "MOS_INTERVAL"),
        ("WIND_SPEED", 5, "m/s", "INSTANT", "MOS_STEP"),
    ]


def test_engine_does_not_use_pending_requirement_or_unsupported_action():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(CropProfile(crop_id="ngo", name_vi="Ngò rí", scientific_name="Coriandrum sativum",
                                aliases=[], cultivation_systems=[], propagation_methods=[], varieties=[], reference_notes={}))
        session.add(AgroSource(source_id="s1", title="Fixture", canonical_url="https://example.test/source",
                               crop_id="ngo", production_system="upland", source_metadata={}))
        session.flush()
        session.add(AgroSourceVersion(source_version_id="v1", source_id="s1", content_hash="a" * 64,
                                      object_path="fixture", locator={}))
        session.flush()
        session.add(AgroEvidence(evidence_id="e1", source_version_id="v1", crop_id="ngo",
                                 production_system="upland", statement="Fixture only", locator={},
                                 evidence_kind="TEST", review_status="APPROVED"))
        session.add(CropEnvironmentRequirement(requirement_id="r1", crop_id="ngo", metric="AIR_TEMPERATURE",
                    value_min=20, value_max=30, unit="°C", statistic="INSTANT", temporal_basis="HOUR",
                    reference_kind="OPTIMAL", applicability_conditions={}, evidence_id="e1", source_version_id="v1",
                    release_id="test", review_status="REVIEW_REQUIRED"))
        session.commit()
        result = AgronomicDecisionEngine(session, "test").evaluate(
            ChatRequest(question="Có cần tưới?", crop="ngo", crop_age_days=15, age_basis="DAS",
                        production_system="upland"), WeatherContextResponse(status="missing", limitations=[]))
        assert result["environment_requirements"] == []
        assert result["care_recommendations"] == []
        assert result["water_assessment"]["irrigation_required"] is None


def test_agronomic_migration_is_additive_and_seeds_only_crop_identity():
    """Exercise the new migration in isolation without touching a running DB."""
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text

    migration_path = Path(__file__).resolve().parents[1] / "backend" / "migrations" / "versions" / "20261115_08_agronomic_knowledge.py"
    spec = spec_from_file_location("agronomic_migration", migration_path)
    assert spec and spec.loader
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        names = set(inspect(connection).get_table_names())
        assert {"crop_profiles", "crop_growth_stages", "crop_environment_requirements", "crop_care_practices"} <= names
        assert connection.execute(text("SELECT COUNT(*) FROM crop_profiles")).scalar_one() == 5
        for table in ("crop_growth_stages", "crop_environment_requirements", "crop_care_practices"):
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
        migration.downgrade()
        assert "crop_profiles" not in inspect(connection).get_table_names()


def test_structured_requirement_needs_published_fact_from_same_evidence_and_release():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(CropProfile(crop_id="ngo", name_vi="Ngò rí", scientific_name="Coriandrum sativum",
                                aliases=[], cultivation_systems=[], propagation_methods=[], varieties=[], reference_notes={}))
        session.add(AgroSource(source_id="s1", title="Fixture", canonical_url="https://example.test/source",
                               crop_id="ngo", production_system="upland", source_metadata={}))
        session.flush()
        session.add(AgroSourceVersion(source_version_id="v1", source_id="s1", content_hash="a" * 64,
                                      object_path="fixture", locator={}))
        session.flush()
        session.add(AgroEvidence(evidence_id="e1", source_version_id="v1", crop_id="ngo",
                                 production_system="upland", statement="Fixture only", locator={},
                                 evidence_kind="TEST", review_status="APPROVED"))
        req = CropEnvironmentRequirement(requirement_id="r1", crop_id="ngo", metric="AIR_TEMPERATURE",
                    value_min=20, value_max=30, unit="°C", statistic="INSTANT", temporal_basis="HOUR",
                    reference_kind="OPTIMAL", cultivation_system="upland", applicability_conditions={}, evidence_id="e1", source_version_id="v1",
                    release_id="test", review_status="PUBLISHED")
        session.add(req)
        session.commit()
        decision = AgronomicDecisionEngine(session, "test")
        assert decision._published([req]) == []
        session.add(AgroFact(fact_id="f1", evidence_id="e1", source_version_id="v1", crop_id="ngo",
                             production_system="upland", release_id="test", fact_type="evidence_statement",
                             fact_payload={}, review_status="REVIEW_REQUIRED"))
        session.commit()
        assert decision._published([req]) == []
        fact = session.get(AgroFact, "f1")
        fact.review_status = "PUBLISHED"
        fact.published_at = T0
        session.commit()
        assert decision._published([req]) == []
        fact.fact_payload = {"structured_requirement": {
            "metric": "AIR_TEMPERATURE", "value_min": 20, "value_max": 30, "unit": "°C",
            "statistic": "INSTANT", "temporal_basis": "HOUR", "exposure_duration_hours": None,
            "measurement_height_m": None, "reference_kind": "OPTIMAL",
            "cultivation_system": "upland", "variety": None,
        }}
        session.commit()
        assert decision._published([req]) == []
        session.get(AgroEvidence, "e1").review_status = "PUBLISHED"
        session.get(AgroSourceVersion, "v1").lifecycle_status = "PUBLISHED"
        session.get(AgroSource, "s1").lifecycle_status = "PUBLISHED"
        session.commit()
        assert decision._published([req]) == [req]
        req.cultivation_system = "aquatic"
        session.commit()
        assert decision._published([req]) == []


def test_stage_draft_cannot_publish_before_matching_fact_is_published():
    from app.models import AdminOperation
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(CropProfile(crop_id="ngo", name_vi="Ngò rí", scientific_name="Coriandrum sativum",
                                aliases=[], cultivation_systems=[], propagation_methods=[], varieties=[], reference_notes={}))
        session.add(AgroSource(source_id="s1", title="Fixture", canonical_url="https://example.test/source",
                               crop_id="ngo", production_system="upland", source_metadata={}))
        session.flush()
        session.add(AgroSourceVersion(source_version_id="v1", source_id="s1", content_hash="a" * 64,
                                      object_path="fixture", locator={}))
        session.flush()
        session.add(AgroEvidence(evidence_id="e1", source_version_id="v1", crop_id="ngo",
                                 production_system="upland", statement="Fixture only", locator={"section": "Synthetic fixture"},
                                 evidence_kind="TEST", review_status="APPROVED"))
        session.commit()
        payload = {"crop_id": "ngo", "evidence_id": "e1", "stage_code": "SEEDLING",
                   "stage_name_vi": "Cây con", "age_basis": "DAS", "age_min_day": 10,
                   "age_max_day": 20, "cultivation_system": "upland",
                   "morphological_indicators": [], "expected_changes": []}
        draft = create_draft(session, "stages", payload, "test", "reviewer")
        assert draft["review_status"] == "REVIEW_REQUIRED"
        with pytest.raises(ValueError, match="fact"):
            review_draft(session, "stages", draft["record_id"], "PUBLISHED", "Checked source", "test", "reviewer")
        session.add(AgroFact(fact_id="f1", evidence_id="e1", source_version_id="v1", crop_id="ngo",
                             production_system="upland", release_id="test", fact_type="stage",
                             fact_payload={"structured_stage": {"stage_code": "SEEDLING", "age_basis": "DAS",
                                "age_min_day": 10, "age_max_day": 20, "cultivation_system": "upland", "variety": None}},
                             review_status="PUBLISHED", published_at=T0))
        # Publishing a V2 fact advances its evidence from APPROVED to PUBLISHED.
        # The structured-record gate must accept that same reviewed evidence.
        session.get(AgroEvidence, "e1").review_status = "PUBLISHED"
        session.get(AgroSourceVersion, "v1").lifecycle_status = "PUBLISHED"
        session.get(AgroSource, "s1").lifecycle_status = "PUBLISHED"
        session.add(AdminOperation(operation_type="curated_source_rights", status="completed", actor="fixture-rights-reviewer",
            payload={"source_id": "s1", "decision": "RIGHTS_VERIFIED", "proof_reference": "Synthetic fixture proof",
                     "snapshot_allowed": True, "quote_allowed": True, "embedding_allowed": True,
                     "excerpt_publication_allowed": True, "source_version_hashes": {"v1": "a" * 64}},
            progress={}, completed_at=T0))
        session.commit()
        result = review_draft(session, "stages", draft["record_id"], "PUBLISHED",
                              "Matched reviewed source", "test", "reviewer")
        assert result["review_status"] == "PUBLISHED"
        assert len(AgronomicDecisionEngine(session, "test")._published([
            session.get(CropGrowthStage, draft["record_id"])])) == 1

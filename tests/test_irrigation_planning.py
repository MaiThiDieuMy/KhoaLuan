"""Synthetic forecasts test scheduling logic, never agronomic approval or skill.

All source records below are explicit TEST FIXTURES. Real forecasts and the
database provenance gate are exercised separately by integration checks.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.schemas.chat import ChatRequest, DashboardTimeWindow, FieldObservations
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.schemas.weather import ForecastValueResponse, WeatherContextResponse
from app.services.agronomy.planning import POLICY, irrigation_text_vi, plan_irrigation, plan_weather_care


T0 = datetime(2026, 11, 16, tzinfo=timezone.utc)
T1 = T0 + timedelta(hours=4)


def request(crop="cai_xanh", **kwargs):
    return ChatRequest(question=kwargs.pop("question", "Sáng mai có nên tưới?"), crop=crop, crop_age_days=12,
                       age_basis="DAS", production_system="upland", **kwargs)


def weather(**kwargs):
    return WeatherContextResponse(status="missing", limitations=[], requested_start=T0, requested_end=T1, **kwargs)


def hourly(*, rain=None, probability=None, temperature=27, humidity=60, wind=2, gust=3, **kwargs):
    points = []
    for offset in range(-6, 16):
        left, right = T0 + timedelta(hours=offset), T0 + timedelta(hours=offset + 1)
        value = rain(offset) if rain else 0
        prob = probability(offset) if probability else 80 if value and value > 0 else 10
        points.append(HourlyWeatherPoint(
            valid_time=right, precipitation_interval_start=left, precipitation_interval_end=right,
            et0_interval_start=left, et0_interval_end=right, radiation_interval_start=left, radiation_interval_end=right,
            precipitation_mm=value, precipitation_probability_percent=prob,
            temperature_c=temperature, relative_humidity_percent=humidity, wind_speed_m_s=wind,
            wind_gust_m_s=gust, shortwave_radiation_w_m2=200, et0_mm=0.1))
    return HourlyWeatherContextResponse(status="available", requested_latitude=14, requested_longitude=109,
                                        hours_requested=24, cache_status="fresh", points=points, **kwargs)


def practice(kind="WATERING_CHECK", crop="cai_xanh", **kwargs):
    return {"practice_id": f"TEST-{crop}-{kind}", "crop_id": crop, "evidence_id": f"TEST-{crop}-{kind}-evidence",
            "review_status": "REVIEW_REQUIRED", "cultivation_system": "upland", "variety": None,
            "practice_type": kind, "trigger_type": "OBSERVATION", "trigger_conditions": {"production_goal": "leaf"},
            "recommended_action": "Hành động nguồn TEST FIXTURE; chưa được phê duyệt nông học.",
            "preconditions": [], "contraindications": [], "dosage_if_verified": None, **kwargs}


def knowledge(rows, *, preview=True):
    return {"preview": preview, "practices": rows,
            "evidence": [{"evidence_id": row["evidence_id"], "title": "TEST FIXTURE ONLY",
                          "source_url": "https://example.test/source", "locator": {"section": "test"},
                          "review_status": row["review_status"]} for row in rows]}


@pytest.mark.parametrize("rain,decision,rule", [
    (lambda h: 0, "IRRIGATION_FAVORED", "complete_dry_forecast_reserve_opportunity"),
    (lambda h: 0.5 if 0 <= h < 4 else 0, "DEFER_IRRIGATION_FAVORED", "rain_in_requested_window"),
    (lambda h: 2 if 0 <= h < 4 else 0, "NO_ADDITIONAL_IRRIGATION_PLANNED", "substantial_rain_in_requested_window"),
    (lambda h: None if h == 1 else 0, "MONITOR_FORECAST", "rain_quality_or_coverage_insufficient"),
])
def test_all_four_results_are_transparent_scheduling_only(rain, decision, rule):
    result = plan_irrigation(request(), weather(), hourly(rain=rain))
    assert result["decision"] == decision
    assert result["reasoning_trace"]["selected_rule"] == rule
    assert result["reasoning_trace"]["policy"] == POLICY
    assert result["reasoning_trace"]["uses_crop_physiological_threshold"] is False
    assert result["irrigation_required"] is None
    assert result["irrigation_amount_mm"] is result["irrigation_duration_minutes"] is None
    assert result["kc"] is result["etc_mm"] is None
    assert result["application_status"] == "FORECAST_PLANNING_ONLY"
    assert "nhu cầu nước thực tế" in result["answer_text_vi"]
    assert result["stage_estimate"]["resolution_status"] == "STAGE_UNCONFIRMED"
    assert {"decision", "recommended_window", "crop", "age", "stage_estimate", "weather_summary",
            "rain_forecast_confidence", "crop_relevant_factors", "reasoning_trace", "evidence",
            "uncertainty", "next_action"} <= result.keys()


def test_before_during_after_are_separate_forecast_intervals():
    prior = plan_irrigation(request(), weather(), hourly(rain=lambda h: 1 if h < 0 else 0))
    assert prior["decision"] == "NO_ADDITIONAL_IRRIGATION_PLANNED"
    assert prior["weather_summary"]["before"]["rain"]["total"] == 6
    afternoon = plan_irrigation(request(), weather(), hourly(rain=lambda h: 1 if 8 <= h < 12 else 0))
    assert afternoon["decision"] == "DEFER_IRRIGATION_FAVORED"
    assert afternoon["weather_summary"]["during"]["rain"]["total"] == 0
    assert afternoon["weather_summary"]["after"]["rain"]["total"] == 4
    assert "không kết luận cây đã đủ nước" in prior["next_action"]


def test_missing_rain_never_becomes_zero_or_dry():
    result = plan_irrigation(request(), weather(), hourly(rain=lambda h: None))
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["weather_summary"]["during"]["rain"]["total"] is None
    assert result["weather_summary"]["during"]["rain"]["coverage"] == "partial"
    assert "chưa đủ dữ liệu" in irrigation_text_vi(result)


@pytest.mark.parametrize("kind", ["missing_hour", "duplicate", "negative", "overlap", "partial_boundary"])
def test_rain_total_requires_exact_disjoint_numeric_coverage(kind):
    context = hourly()
    if kind == "missing_hour":
        context.points = [point for point in context.points if point.precipitation_interval_start != T0]
    elif kind == "duplicate":
        context.points.append(context.points[6].model_copy())
    elif kind == "negative":
        context.points[6].precipitation_mm = -1
    elif kind == "overlap":
        context.points[6].precipitation_interval_end += timedelta(minutes=30)
    kwargs = {"start": T0 + timedelta(minutes=30), "end": T1} if kind == "partial_boundary" else {}
    result = plan_irrigation(request(), weather(), context, **kwargs)
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["weather_summary"]["during"]["rain"]["total"] is None


def test_missing_surrounding_context_does_not_manufacture_dry_before_or_after():
    context = hourly()
    context.points = context.points[6:10]
    result = plan_irrigation(request(), weather(), context)
    assert result["decision"] == "IRRIGATION_FAVORED"
    assert result["planning_strength"] == "CONDITIONAL_DIRECTIONAL"
    assert result["availability_classification"]["missing_critical_information"] == []
    assert result["weather_summary"]["during"]["rain"]["total"] == 0
    assert result["weather_summary"]["before"]["rain"]["total"] is None
    assert result["weather_summary"]["after"]["rain"]["total"] is None


def mos_rain(amount=10, hours=4):
    return WeatherContextResponse(status="available", coverage="complete", requested_start=T0,
                                  requested_end=T1, limitations=[], source="ecmwf_open_data_mos", values=[
        ForecastValueResponse(target="tp", raw_value=amount / 1000, corrected_value=amount / 1000,
                              unit="m", valid_time=T0 + timedelta(hours=hours), interval_start=T0,
                              interval_end=T0 + timedelta(hours=hours), lead_time_hours=hours, quality_flags={})])


def test_weak_mos_rain_alone_is_context_never_decisive():
    result = plan_irrigation(request(), mos_rain(), None)
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["weather_summary"]["mos"]["rain"]["total"] == 10
    assert result["rain_forecast_confidence"]["mos_rain_quality"] == "LOW_LOCAL_SKILL_NOT_SUFFICIENT_ALONE"


def test_six_hour_mos_is_not_divided_into_requested_morning():
    result = plan_irrigation(request(), mos_rain(hours=6), None)
    rain = result["weather_summary"]["mos"]["rain"]
    assert rain["total"] is None
    assert rain["intervals"][0]["value"] == 10
    assert rain["intervals"][0]["contained_in_window"] is False


def test_source_disagreement_is_exposed_and_conservative():
    result = plan_irrigation(request(), mos_rain(), hourly())
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["rain_forecast_confidence"]["source_disagreement"] is True


@pytest.mark.parametrize("status,cache", [("stale", "cached"), ("available", "stale"), ("missing", "fresh")])
def test_unusable_hourly_forecast_does_not_become_dry(status, cache):
    context = hourly()
    context.status, context.cache_status = status, cache
    assert plan_irrigation(request(), weather(), context)["decision"] == "MONITOR_FORECAST"


def test_temperature_alone_does_not_select_irrigation_or_create_water_balance():
    result = plan_irrigation(request(), weather(), hourly(rain=lambda h: None, temperature=40))
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["weather_summary"]["during"]["temperature"]["max"] == 40
    assert result["etc_mm"] is None


def test_radiation_mean_integrates_only_complete_provider_intervals_and_et0_is_not_etc():
    result = plan_irrigation(request(), weather(), hourly())
    during = result["weather_summary"]["during"]
    assert during["radiation"]["statistic"] == "PROVIDER_INTERVAL_MEANS"
    assert during["radiation"]["total"] is None
    assert during["radiation"]["energy_j_m2"] == 200 * 3600 * 4
    assert during["et0"]["total"] == 0.4
    assert during["relative_humidity"]["max"] == 60
    assert during["wind"]["max"] == 2
    assert any(item["metric"] == "ET0" for item in result["crop_relevant_factors"] if "metric" in item)


def test_unsupported_or_missing_et0_and_radiation_remain_unknown():
    context = hourly()
    context.points[7].et0_mm = context.points[7].shortwave_radiation_w_m2 = None
    result = plan_irrigation(request(), weather(), context)
    assert result["weather_summary"]["during"]["et0"]["total"] is None
    assert result["weather_summary"]["during"]["radiation"]["energy_j_m2"] is None


def test_probabilities_are_not_confidence_of_forecast_accuracy():
    result = plan_irrigation(request(), weather(), hourly(probability=lambda h: 90))
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["reasoning_trace"]["selected_rule"] == "dry_amount_and_probability_disagree"
    assert result["rain_forecast_confidence"]["calibrated_probability_of_correctness"] is None
    wet = plan_irrigation(request(), weather(), hourly(rain=lambda h: 1, probability=lambda h: 10))
    assert wet["decision"] == "MONITOR_FORECAST"


def test_explicit_and_dashboard_windows_take_priority_without_reparsing_question():
    selected = DashboardTimeWindow(start=T0 + timedelta(hours=8), end=T0 + timedelta(hours=12))
    result = plan_irrigation(request(dashboard_window=selected), weather(), hourly(rain=lambda h: 1 if h >= 8 else 0))
    assert result["recommended_window"]["start"] == selected.start.isoformat()
    assert result["weather_summary"]["during"]["rain"]["total"] == 4
    override = plan_irrigation(request(dashboard_window=selected), weather(), hourly(), start=T0, end=T1)
    assert override["recommended_window"]["start"] == T0.isoformat()


def test_no_explicit_window_returns_actionable_monitor_without_followup_inputs():
    result = plan_irrigation(request(), WeatherContextResponse(status="missing", limitations=[]), hourly())
    assert result["decision"] == "MONITOR_FORECAST"
    assert "soil" not in result["next_action"]
    assert "missing_information" not in result


@pytest.mark.parametrize("crop", ["cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"])
def test_all_five_crops_have_explicit_candidate_care_preview_without_stage(crop):
    rows = [practice(crop=crop), practice("PEST_DISEASE_MONITORING", crop=crop)]
    result = plan_weather_care(request(crop, question="Ngày mai cần chăm sóc cây thế nào?"), weather(), hourly(), rows, knowledge=knowledge(rows), preview=True)
    assert len(result["actions"]) == 2
    assert result["mode"] == "preview"
    assert "NOT FOR FIELD APPLICATION" in result["labels"]
    assert all(action["evidence"][0]["source_url"] == "https://example.test/source" for action in result["actions"])
    assert result["irrigation_planning"]["stage_estimate"]["resolution_status"] == "STAGE_UNCONFIRMED"


@pytest.mark.parametrize("scenario,kwargs,kind,tag", [
    ("A_dry_morning", {}, "WATERING_CHECK", "dry_forecast"),
    ("B_rain_morning", {"rain": lambda h: 0.5 if 0 <= h < 4 else 0}, "RAIN_PROTECTION", "rain_forecast"),
    ("C_rain_afternoon", {"rain": lambda h: 1 if 8 <= h < 12 else 0}, "FERTILIZATION", "rain_after_window"),
    ("D_prolonged_heat", {"temperature": 37}, "SHADING", "persistent_heat_forecast"),
    ("E_strong_wind", {"wind": 12, "gust": 17}, "NET_PROTECTION", "strong_wind_forecast"),
    ("F_heavy_rain", {"rain": lambda h: 6 if 0 <= h < 4 else 0}, "DRAINAGE", "heavy_rain_forecast"),
    ("G_persistent_humidity", {"humidity": 92}, "PEST_DISEASE_MONITORING", "persistent_humidity_forecast"),
    ("H_rain_storm", {"wind": 13, "gust": 20, "rain": lambda h: 6 if 0 <= h < 4 else 0}, "NET_PROTECTION", "storm_forecast"),
    ("I_favorable_care_window", {}, "THINNING", "favorable_weather_window"),
    ("J_degraded_forecast", {"rain": lambda h: None}, "WATERING_CHECK", "forecast_degraded"),
])
def test_ten_weather_scenarios_keep_source_actions_and_forecast_labels(scenario, kwargs, kind, tag):
    row = practice(kind)
    questions = {"WATERING_CHECK": "Sáng mai có nên tưới?", "RAIN_PROTECTION": "Dự báo mưa, cần che mưa thế nào?",
                 "FERTILIZATION": "Lịch bón phân trước mưa cần xem lại thế nào?", "SHADING": "Dự báo nắng nóng, cần che nắng thế nào?",
                 "NET_PROTECTION": "Dự báo gió mạnh, cần kiểm tra lưới che thế nào?", "DRAINAGE": "Dự báo mưa lớn, chuẩn bị thoát nước thế nào?",
                 "PEST_DISEASE_MONITORING": "Dự báo ẩm cao, theo dõi sâu bệnh thế nào?", "THINNING": "Thời tiết thuận lợi, kiểm tra tỉa cây thế nào?"}
    result = plan_weather_care(request(question=questions[kind]), weather(), hourly(**kwargs), [row], knowledge=knowledge([row]), preview=True)
    assert tag in result["weather_scenarios"], scenario
    assert len(result["actions"]) == 1, scenario
    action = result["actions"][0]
    assert action["classification"] in {"FORECAST_PLANNING", "PREVENTIVE_ACTION", "OBSERVATION_DEPENDENT_ACTION"}
    assert action["evidence_ids"] == [row["evidence_id"]]
    assert action["observed_at"] is None
    assert action["review_status"] == "REVIEW_REQUIRED"


def test_preview_never_promotes_candidate_into_published_runtime():
    row = practice()
    result = plan_weather_care(request(), weather(), hourly(), [row], knowledge=knowledge([row], preview=False))
    assert result["actions"] == []
    assert result["match_trace"][0]["status"] == "NOT_PUBLISHED"
    assert result["irrigation_planning"]["evidence"] == []


def test_published_record_uses_source_trace_and_pending_citation_does_not_leak():
    row = practice(review_status="PUBLISHED")
    context = knowledge([row], preview=False)
    context["evidence"].append({"evidence_id": "pending", "review_status": "REVIEW_REQUIRED"})
    result = plan_weather_care(request(), weather(), hourly(), [row], knowledge=context)
    assert result["actions"][0]["review_status"] == "PUBLISHED"
    assert result["actions"][0]["labels"] == []
    assert len(result["irrigation_planning"]["evidence"]) == 1


@pytest.mark.parametrize("observed", [None, False, True])
@pytest.mark.parametrize("conditions", [{"flood_observed": True}, {"condition": "standing_water_observed"}, {"weather_hazard": "observed_flood"}])
def test_forecast_does_not_establish_actual_flood_observation(observed, conditions):
    row = practice("FLOOD_RECOVERY", trigger_conditions=conditions)
    field = FieldObservations(observed_at=T0, flood_observed=observed) if observed is not None else None
    result = plan_weather_care(request(question="Cần kiểm tra ngập và xử lý sau mưa thế nào?", field_observations=field), weather(), hourly(rain=lambda h: 6),
                               [row], knowledge=knowledge([row]), preview=True)
    if observed is False:
        assert result["actions"] == []
        assert result["match_trace"][0]["status"] == "NOT_APPLICABLE"
    else:
        if observed is None:
            assert result["actions"] == []
            action = result["conditional_actions"][0]
            assert action["decision_status"] == "NEEDS_VERIFICATION"
        else:
            action = result["actions"][0]
            assert action["decision_status"] == "RECOMMENDED"
        assert action["classification"] == "OBSERVATION_DEPENDENT_ACTION"
        assert bool(action["unverified_conditions"]) is (observed is None)
        assert action["observed_at"] == (T0.isoformat() if observed else None)


def test_high_rh_without_symptoms_does_not_establish_disease_or_trigger_treatment():
    monitor = practice("PEST_DISEASE_MONITORING")
    diseased = practice("IPM", trigger_conditions={"symptoms_observed": True})
    spray = practice("PESTICIDE_APPLICATION", recommended_action="Phun thuốc do trời ẩm.")
    result = plan_weather_care(request(question="Dự báo ẩm cao, chưa có triệu chứng bệnh thì theo dõi IPM thế nào?", field_observations=FieldObservations(observed_at=T0, symptoms_observed=False)),
                               weather(), hourly(humidity=95), [monitor, diseased, spray], preview=True)
    assert [row["action_code"] for row in result["actions"]] == ["PEST_DISEASE_MONITORING"]
    assert "không phải chẩn đoán bệnh" in result["actions"][0]["title_vi"]


@pytest.mark.parametrize("conditions", [{"soil_moisture_observation_required": True}, {"last_irrigation": True}, {"root_zone_water": True}])
def test_excluded_inputs_are_not_prompts_or_optional_requirements(conditions):
    row = practice(trigger_conditions=conditions)
    result = plan_weather_care(request(), weather(), hourly(), [row], preview=True)
    assert result["actions"] == []
    assert result["match_trace"][0]["status"] == "OUTSIDE_PLANNING_SCOPE"
    assert result["irrigation_planning"]["decision"] == "IRRIGATION_FAVORED"
    assert "missing_information" not in result


def test_care_age_milestones_do_not_require_biological_stage_or_merge_das_dat_dac():
    row = practice("REGROWTH_CARE", trigger_conditions={"age_basis": "DAC", "age_min": 5, "age_max": 7})
    req = request(question="Cần chăm sóc tái sinh sau cắt thế nào?").model_copy(update={"crop_age_days": 5, "age_basis": "DAC"})
    result = plan_weather_care(req, weather(), hourly(temperature=36), [row], preview=True)
    assert len(result["actions"]) == 1
    result = plan_weather_care(request(question="Cần chăm sóc tái sinh sau cắt thế nào?"), weather(), hourly(), [row], preview=True)
    assert result["actions"] == []


def test_unknown_applicability_is_visible_on_conditional_candidate_without_field_claim():
    row = practice("RAIN_PROTECTION", trigger_conditions={"source_scope": "TEST location unverified", "field_observation_required": True})
    result = plan_weather_care(request(question="Dự báo mưa, cần che mưa thế nào?"), weather(), hourly(rain=lambda h: 1), [row], preview=True)
    assert result["actions"] == []
    action = result["conditional_actions"][0]
    assert action["decision_status"] == "NEEDS_VERIFICATION"
    assert action["classification"] == "OBSERVATION_DEPENDENT_ACTION"
    assert {condition["condition"] for condition in action["unverified_conditions"]} == {"source_scope", "field_observation_required"}


def test_real_stage_estimate_and_source_reference_are_preserved_without_numeric_threshold_conversion():
    stage = {"resolution_status": "STAGE_ESTIMATED", "stage_code": "SEEDLING", "evidence_ids": ["test-stage"]}
    context = {"stage_estimate": stage, "requirements": [{"metric": "AIR_TEMPERATURE", "unit": "°C",
               "statistic": "INSTANT", "temporal_basis": "HOUR", "review_status": "PUBLISHED", "evidence_id": "test-range"}]}
    result = plan_irrigation(request(), weather(), hourly(temperature=40), context)
    assert result["stage_estimate"] == stage
    assert all(factor["decision_threshold"] is False for factor in result["crop_relevant_factors"])

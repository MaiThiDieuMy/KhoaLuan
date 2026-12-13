"""Intent/scope gates for technically verified reference advice.

Fixtures exercise policy, never replace agronomic or real-forecast validation.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.schemas.chat import ChatRequest, FieldObservations
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.schemas.weather import ForecastValueResponse, WeatherContextResponse
from app.services.agronomy.planning import POLICY, REFERENCE_LABEL, plan_irrigation, plan_weather_care


T0 = datetime(2026, 11, 17, tzinfo=timezone.utc)
T1 = T0 + timedelta(hours=4)


def tcn_window_fixture(start=None,end=None):
    """TEST ONLY: native 6h totals and endpoint wind, not real predictions."""
    left=T0;right=T0+timedelta(hours=6)
    weather=WeatherContextResponse(status='available',limitations=['SYNTHETIC_TEST_ONLY'],requested_start=start or left,requested_end=end or right,
        forecast_run_id='TEST_ONLY',values=[ForecastValueResponse(target='tp',raw_value=2,corrected_value=2,unit='mm',
        valid_time=right,interval_start=left,interval_end=right,lead_time_hours=6,quality_flags={'qc':0})])
    derived={'values':[{'valid_time':right.isoformat(),'wind_speed_10m_m_s':3.2}]}
    sections=dict(main_answer='Chưa chọn được khoảng có đủ dự báo không mưa và gió để đối chiếu.',
        reasons=['Chỉ khi đã kiểm tra ruộng: giữ đúng hướng dẫn [1].'],steps=[],notes=['Không tự xác nhận sản phẩm được phép dùng.'],
        conditional_references=[],sources=[{'source_id':'TEST_ONLY'}])
    return sections,weather,derived


def test_tcn_preview_keeps_end_wind_instant_and_does_not_claim_mean_or_gust():
    from app.services.agronomy.farmer_answer import preview_tcn_window_sections
    sections,weather,derived=tcn_window_fixture();old=deepcopy(sections)
    after=preview_tcn_window_sections(sections,weather,derived)
    trace=after['tcn_window_preview']
    assert trace['status']=='NATIVE_COMPLETE' and len(trace['wind_instants'])==1
    assert trace['wind_instants'][0]['time']==weather.requested_end.isoformat()
    assert '3,2 m/s' in after['main_answer'] and 'Đã có dự báo gió.' in after['main_answer']
    assert 'không phải gió trung bình' in after['main_answer']
    assert after['sources']==old['sources'] and after['reasons']==old['reasons'] and sections==old
    assert not trace['serving_enabled'] and not trace['action_authorized']


def test_tcn_boundary_overlap_is_resolution_mismatch_without_prorating_rain():
    from app.services.agronomy.farmer_answer import preview_tcn_window_sections
    sections,weather,derived=tcn_window_fixture(T0+timedelta(hours=1),T0+timedelta(hours=5))
    sections['main_answer']='Chưa có đủ các khoảng mưa để tính tổng.'
    after=preview_tcn_window_sections(sections,weather,derived)
    assert after['tcn_window_preview']['status']=='BOUNDARY_RESOLUTION_MISMATCH'
    assert 'Không chia đều mưa' in after['main_answer']
    assert '2 mm cho nguyên khoảng này' in after['main_answer']
    assert 'Chưa có đủ các khoảng mưa' not in after['main_answer']
    assert 'tổng mưa dự báo là' not in after['main_answer']
    assert not after['tcn_window_preview']['wind_instants'], 'Wind outside requested window cannot be carried inward'


@pytest.mark.parametrize('fault',['gap','qc','empty'])
def test_tcn_real_missing_intervals_do_not_get_reclassified_as_only_boundary_overlap(fault):
    from app.services.agronomy.farmer_answer import preview_tcn_window_sections
    sections,weather,derived=tcn_window_fixture()
    if fault=='gap':weather.requested_end+=timedelta(hours=6)
    elif fault=='qc':weather.values[0].quality_flags['qc']=1
    else:weather.values=[]
    after=preview_tcn_window_sections(sections,weather,derived)
    assert after['tcn_window_preview']['status']=='MISSING_NATIVE_INTERVALS'
    assert 'Dữ liệu mưa còn thiếu khoảng gốc' in after['main_answer']


@pytest.mark.parametrize('fault',['unit','negative','overlap'])
def test_tcn_preview_rejects_wrong_units_invalid_rain_or_duplicate_intervals(fault):
    from app.services.agronomy.farmer_answer import preview_tcn_window_sections
    sections,weather,derived=tcn_window_fixture()
    if fault=='unit':weather.values[0].unit='m'
    elif fault=='negative':weather.values[0].corrected_value=-1
    else:weather.values.append(weather.values[0].model_copy(deep=True))
    with pytest.raises(ValueError):preview_tcn_window_sections(sections,weather,derived)


def test_tcn_single_interval_is_not_sold_as_best_irrigation_slot():
    from app.services.agronomy.farmer_answer import preview_tcn_window_sections
    sections,weather,derived=tcn_window_fixture()
    sections['main_answer']='Trong các khoảng có đủ dự báo, 01:00–07:00 có lượng mưa thấp nhất (2 mm). Chỉ cân nhắc tưới khi cần nước.'
    after=preview_tcn_window_sections(sections,weather,derived)
    assert 'lượng mưa thấp nhất' not in after['main_answer']
    assert 'chưa có khoảng khác để so sánh' in after['main_answer']
    assert 'Chỉ cân nhắc tưới khi cần nước.' in after['main_answer']


def farmer_work_fixture():
    from app.services.agronomy.farmer_answer import preview_tcn_window_sections
    sections,weather,derived=tcn_window_fixture()
    sections['main_answer']='Chưa chốt lượng hoặc lịch tưới cho ruộng này vì còn thiếu thông tin canh tác.'
    sections['notes']+=['Thông tin cần bổ sung: cách trồng.', 'Từ khi cây mới gieo, hướng dẫn chưa xác định mốc cố định.']
    return preview_tcn_window_sections(sections,weather,derived)


@pytest.mark.parametrize('question,lead',[
    ('Ngày mai nên tưới nước lúc nào?','Trong khoảng giờ này, bạn hãy kiểm tra đất'),
    ('Ngày mai phun thuốc sâu được không?','Bạn nên chờ lúc trời ráo'),
    ('Ngày mai tưới phân được không?','Nếu cây đã đến lần bón'),
    ('Ngày mai bón phân được không?','Bạn có thể cân nhắc bón')])
def test_farmer_work_preview_answers_work_first_without_scheduling_boilerplate(question,lead):
    from app.services.agronomy.farmer_answer import preview_farmer_work_sections
    before=farmer_work_fixture();old=deepcopy(before)
    after=preview_farmer_work_sections(before,question)
    assert after['main_answer'].startswith(lead)
    public='\n\n'.join([after['main_answer'],*after['reasons'],*after['notes']])
    for phrase in ['Đây là gió tại từng mốc,','Tổng mưa của một khoảng 6 giờ không cho biết',
                   'Chưa chốt lượng hoặc lịch tưới','Thông tin cần bổ sung: cách trồng']:
        assert phrase not in public
    assert 'lúc ' in after['main_answer'] and '3,2 m/s' in after['main_answer']
    assert 'Từ khi cây mới gieo, hướng dẫn chưa xác định mốc cố định.' in public
    assert after['sources']==old['sources'] and after['tcn_window_preview']==old['tcn_window_preview']
    assert after['reasons']==old['reasons'] and before==old
    assert not after['farmer_work_preview']['automatic_work_approval']


@pytest.mark.parametrize('question',[
    'Tưới bao nhiêu lít?', 'Tưới mấy phút?', 'Ngày mai vừa tưới vừa phun thuốc được không?',
    'Ngày mai phun phân bón lá được không?', 'Ngày mai phun nước lên lá được không?',
    'Mai thu hoạch thì có nên phun thuốc?', 'Ruộng đang ngập có nên tưới phân?', 'Ngày mai có nên gieo?'])
def test_farmer_work_preview_does_not_override_unmeasured_or_critical_requests(question):
    from app.services.agronomy.farmer_answer import preview_farmer_work_sections
    before=farmer_work_fixture()
    assert preview_farmer_work_sections(before,question)==before


def test_farmer_work_preview_keeps_reported_field_state_and_missing_forecast_paths():
    from app.services.agronomy.farmer_answer import preview_farmer_work_sections
    before=farmer_work_fixture()
    assert preview_farmer_work_sections(before,'Mai nên tưới không?',field_observations={'flood_observed':True})==before
    before['tcn_window_preview']['status']='MISSING_NATIVE_INTERVALS'
    assert preview_farmer_work_sections(before,'Mai nên tưới không?')==before


def test_farmer_work_dry_spray_option_still_requires_product_label():
    from app.services.agronomy.farmer_answer import preview_farmer_work_sections
    before=farmer_work_fixture()
    before['tcn_window_preview']['native_rain_intervals'][0]['value']=0
    after=preview_farmer_work_sections(before,'Ngày mai phun thuốc sâu được không?')
    assert 'sau khi đối chiếu giới hạn gió và thời gian tránh mưa trên nhãn thuốc' in after['main_answer']
    assert '0 mm' in after['main_answer']
    assert not after['farmer_work_preview']['automatic_work_approval']


@pytest.mark.parametrize('amount',[0,1.5686217546,45])
@pytest.mark.parametrize('question',['Ngày mai tưới phân được không?','Ngày mai bón phân được không?'])
def test_fertilizer_rationale_follows_rain_without_inventing_intensity_or_clear_hours(amount,question):
    from app.services.agronomy.farmer_answer import preview_farmer_work_sections
    before=farmer_work_fixture()
    before['tcn_window_preview']['native_rain_intervals'][0]['value']=amount
    after=preview_farmer_work_sections(before,question)
    first=after['main_answer'].split('\n\n')[0]
    assert 'lít nước/m²' in first
    if amount:
        assert 'Vì khoảng này có dự báo mưa' in first
        assert 'để hạn chế phân bị nước mang đi' in first
        assert 'Nếu đang mưa thì chờ tạnh' in first
    else:
        assert 'Dự báo không mưa giúp bạn cân nhắc' in first
        assert 'Vì khoảng này có dự báo mưa' not in first
    assert not any(t in first for t in ['mưa nhỏ','mưa lớn','mưa phùn','chắc chắn không','07:00 trời ráo'])
    assert after['sources']==before['sources']
    assert after['tcn_window_preview']==before['tcn_window_preview']
    assert not after['farmer_work_preview']['automatic_work_approval']


def req(question="Sáng mai có nên tưới cải xanh 12 ngày sau gieo?", **overrides):
    return ChatRequest(**{"question": question, "crop": "cai_xanh", "crop_age_days": 12,
                          "age_basis": "DAS", "production_system": "upland", **overrides})


def forecast(*, total=0, probability=10, surrounding=False, temperature=27, humidity=60, wind=2):
    points = []
    for hour in range(-6 if surrounding else 0, 16 if surrounding else 4):
        left, right = T0 + timedelta(hours=hour), T0 + timedelta(hours=hour + 1)
        points.append(HourlyWeatherPoint(valid_time=right,
            precipitation_interval_start=left, precipitation_interval_end=right,
            radiation_interval_start=left, radiation_interval_end=right,
            et0_interval_start=left, et0_interval_end=right,
            precipitation_mm=total / 4 if 0 <= hour < 4 and total is not None else None if total is None else 0,
            precipitation_probability_percent=probability, temperature_c=temperature,
            relative_humidity_percent=humidity, wind_speed_m_s=wind, wind_gust_m_s=wind,
            shortwave_radiation_w_m2=100, et0_mm=0.1))
    return HourlyWeatherContextResponse(status="available", cache_status="fresh", hours_requested=24,
                                       requested_latitude=14.49, requested_longitude=109.02, points=points)


def weather():
    return WeatherContextResponse(status="missing", limitations=[], requested_start=T0, requested_end=T1)


def practice(kind="WATERING_CHECK", **overrides):
    return {"practice_id": kind, "practice_type": kind, "crop_id": "cai_xanh", "review_status": "REVIEW_REQUIRED",
            "evidence_id": "test-evidence", "cultivation_system": "upland", "variety": None,
            "trigger_type": "OBSERVATION", "trigger_conditions": {"production_goal": "leaf"},
            "preconditions": [], "contraindications": [], "dosage_if_verified": None,
            "recommended_action": "Kiểm tra và đối chiếu hướng dẫn trong tài liệu thử nghiệm.",
            "reference_eligible": True, **overrides}


def context(**overrides):
    return {"mode": "reference", "evidence": [{"evidence_id": "test-evidence", "review_status": "REVIEW_REQUIRED",
        "reference_eligible": True, "source_url": "https://example.test/source.pdf", "locator": {"printed_page": 17},
        "statement": "TEST FIXTURE ONLY", "title": "Tài liệu kiểm thử"}], **overrides}


def care(rows, question=None, *, request_overrides=None, hourly=None, knowledge=None):
    return plan_weather_care(req(**({"question": question} if question else {}), **(request_overrides or {})),
                             weather(), hourly or forecast(), rows, knowledge=knowledge or context())


def test_explicit_reference_mode_preserves_pending_status_and_labels():
    row = practice()
    before = deepcopy(row)
    result = care([row])
    assert len(result["actions"]) == 1
    assert result["actions"][0]["decision_status"] == "RECOMMENDED"
    assert result["actions"][0]["review_status"] == "REVIEW_REQUIRED"
    assert result["actions"][0]["evidence"][0]["review_status"] == "REVIEW_REQUIRED"
    assert result["labels"] == [REFERENCE_LABEL]
    assert result["irrigation_planning"]["mode"] == "reference"
    assert row == before


def test_approved_practice_has_priority_within_same_relevant_intent():
    pending = practice(practice_id="a-pending", recommended_action="Kiểm tra hướng dẫn tham khảo.")
    approved = practice(practice_id="z-approved", review_status="PUBLISHED", recommended_action="Kiểm tra hướng dẫn đã duyệt.")
    result = care([pending, approved])
    assert result["actions"][0]["practice_id"] == "z-approved"
    assert pending["review_status"] == "REVIEW_REQUIRED"


def test_wind_question_can_read_storm_cover_inspection_only_as_conditional():
    row = practice("RAIN_PROTECTION", trigger_conditions={"weather_hazard":"storm_forecast", "cover_type":"STRUCTURE_INSPECTION"})
    result = care([row], question="Vòm che cải xanh gặp gió mạnh ngày mai cần chú ý gì?")
    assert result["actions"] == []
    assert result["conditional_actions"][0]["decision_status"] == "NEEDS_VERIFICATION"
    assert any(item["condition"] == "forecast_trigger_confirmation" for item in result["conditional_actions"][0]["unverified_conditions"])


def test_forecast_word_is_not_storm_and_hour_word_is_not_wind():
    from app.services.agronomy.planning import _question_intents
    assert _question_intents("Xà lách gặp dự báo nắng nóng cần chăm sóc thế nào?") == {"heat"}
    assert _question_intents("Rau muống sau cắt tái sinh, dự báo nóng.") == {"regrowth", "heat"}
    assert "wind" not in _question_intents("Tưới lúc 6 giờ theo dự báo?")
    assert "wind" in _question_intents("Dự báo có bão và gió mạnh.")


def test_reference_boolean_is_explicit_and_mode_only_does_not_bypass_technical_gate():
    row = practice(reference_eligible=False)
    result = care([row])
    assert result["actions"] == []
    assert result["exclusion_reasons"][row["practice_id"]] == "REFERENCE_TECHNICAL_GATE_NOT_VERIFIED"
    result = plan_weather_care(req(), weather(), forecast(), [practice()], reference=True, knowledge=context(mode="published"))
    assert result["actions"][0]["review_status"] == "REVIEW_REQUIRED"


def test_default_published_mode_keeps_original_publication_guard():
    result = plan_weather_care(req(), weather(), forecast(), [practice()], knowledge={"evidence": context()["evidence"]})
    assert result["actions"] == []
    assert result["irrigation_planning"]["evidence"] == []
    assert result["exclusion_reasons"]["WATERING_CHECK"] == "NOT_PUBLISHED"


@pytest.mark.parametrize("field", ["review_status", "source_status", "version_status", "source_version_status", "evidence_status", "fact_status"])
def test_rejected_chain_can_never_enter_reference_advice(field):
    result = care([practice(**{field: "REJECTED"})])
    assert result["actions"] == result["conditional_actions"] == result["related_references"] == []
    assert result["exclusion_reasons"]["WATERING_CHECK"] == "INELIGIBLE_EVIDENCE"


@pytest.mark.parametrize("trigger", [{"event": "before_planting"}, {"fertilizer_phase": "basal"}, {"stage_scope": "BEFORE_PLANTING"}])
def test_before_planting_and_basal_are_excluded_for_12_das(trigger):
    result = care([practice("FERTILIZATION", trigger_conditions=trigger)], "Cải xanh 12 DAS cần bón phân theo thời tiết thế nào?")
    assert result["actions"] == result["conditional_actions"] == []
    assert result["exclusion_reasons"]["FERTILIZATION"] == "EVENT_BEFORE_PLANTING_CONFLICTS_WITH_CROP_AGE"
    unknown_origin=care([practice("FERTILIZATION",trigger_conditions=trigger)],
        "Mai có bón phân được cho cải 15 ngày tuổi không?",
        request_overrides={'crop_age_days':15,'age_basis':None})
    assert unknown_origin['actions']==unknown_origin['conditional_actions']==unknown_origin['related_references']==[]
    assert unknown_origin['exclusion_reasons']['FERTILIZATION']=='EVENT_BEFORE_PLANTING_CONFLICTS_WITH_CROP_AGE'


def test_watering_question_does_not_dump_fertilizer_ipm_and_all_crop_practices():
    rows = [practice(), practice("FERTILIZATION"), practice("IPM"), practice("THINNING"), practice("HARVEST")]
    result = care(rows)
    assert [row["action_code"] for row in result["actions"]] == ["WATERING_CHECK"]
    assert len(result["excluded_actions"]) == 4
    assert all(reason == "UNRELATED_TO_QUESTION_INTENT" for reason in result["exclusion_reasons"].values())


@pytest.mark.parametrize("condition,value,overrides", [
    ("crop_id", "ngo", {}), ("age_basis", "DAT", {}), ("planting_method", "transplant", {"planting_method": "direct_sowing"}),
    ("cultivar_group", "head_lettuce", {"variety": "leaf_lettuce"}), ("production_goal", "seed", {}),
    ("age_min", 20, {}),
])
def test_known_context_conflict_is_excluded(condition, value, overrides):
    trigger = {condition: value, **({"age_basis": "DAS"} if condition == "age_min" else {})}
    result = care([practice(trigger_conditions=trigger)], request_overrides=overrides)
    assert result["actions"] == result["conditional_actions"] == []
    assert result["excluded_actions"]


def test_known_stage_conflict_excludes_but_missing_stage_is_only_conditional():
    row = practice(stage_id="stage-a")
    bad = care([row], knowledge=context(growth_stage={"resolution_status": "STAGE_ESTIMATED", "stage_id": "stage-b"}))
    assert bad["actions"] == bad["conditional_actions"] == []
    unknown = care([row])
    assert unknown["actions"] == []
    assert len(unknown["conditional_actions"]) == 1


@pytest.mark.parametrize("condition", ["symptoms_observed", "symptoms_required", "symptom_observation_required"])
def test_unknown_symptoms_never_become_recommended_treatment(condition):
    row = practice("IPM", trigger_conditions={condition: True})
    result = care([row], "Ngò ẩm cao, cần IPM và theo dõi sâu bệnh thế nào?")
    assert result["actions"] == []
    assert len(result["conditional_actions"]) == 1
    conditional = result["conditional_actions"][0]
    assert conditional["decision_status"] == "NEEDS_VERIFICATION"
    assert "JSON" not in conditional["condition_text_vi"]
    assert condition not in conditional["condition_text_vi"]


def test_user_denies_symptoms_excludes_symptom_required_action_but_keeps_generic_monitoring():
    generic = practice("PEST_DISEASE_MONITORING")
    dependent = practice("IPM", trigger_conditions={"symptoms_required": True})
    result = care([generic, dependent], "Ngò chưa có triệu chứng bệnh, dự báo ẩm cao thì theo dõi IPM thế nào?")
    assert [row["action_code"] for row in result["actions"]] == ["PEST_DISEASE_MONITORING"]
    assert result["exclusion_reasons"]["IPM"] == "USER_DENIES_REQUIRED_SYMPTOMS"


def test_harvest_action_checks_readiness_without_claiming_crop_ready():
    result = care([practice("HARVEST", trigger_conditions={"age_basis": "DAC", "age_min": 12, "age_max": 15})],
                  "Rau muống 13 DAC kiểm tra khả năng thu hoạch tái sinh?", request_overrides={"crop_age_days": 13, "age_basis": "DAC"})
    assert len(result["actions"]) == 1
    assert "kiểm tra" in result["actions"][0]["title_vi"]
    assert "chưa xác nhận" in result["actions"][0]["title_vi"]


def test_hypothetical_weather_is_related_reference_until_forecast_supports_it():
    row = practice("SHADING")
    result = care([row], "Xà lách ngày mai nếu nắng nóng thì che nắng thế nào?")
    assert result["actions"] == []
    assert result["related_references"][0]["decision_status"] == "RELATED_REFERENCE"
    actual = care([row], "Xà lách ngày mai nắng nóng thì chăm sóc thế nào?", hourly=forecast(temperature=38))
    assert actual["actions"][0]["action_code"] == "SHADING"


@pytest.mark.parametrize("kind,overrides", [
    ("PESTICIDE_APPLICATION", {}), ("IPM", {"recommended_action": "Phun thuốc khi trời ẩm."}),
    ("FERTILIZATION", {"recommended_action": "Bón 5 kg phân cho một luống."}),
    ("WATERING", {"recommended_action": "Tưới 10 phút vào buổi sáng."}),
    ("NET_PROTECTION", {"recommended_action": "Thiết kế vòm chịu gió bão."}),
    ("FERTILIZATION", {"dosage_if_verified": {"amount": 3}}),
])
def test_unsafe_reference_actions_are_excluded(kind, overrides):
    result = care([practice(kind, **overrides)], "Tưới, bón phân, IPM và lưới che khi gió bão cần làm gì?", hourly=forecast(wind=15))
    assert result["actions"] == result["conditional_actions"] == result["related_references"] == []
    assert result["excluded_actions"]


def test_only_three_relevant_main_actions_and_complete_selection_trace():
    rows = [practice("WATERING_CHECK"), practice("SHADING"), practice("DRAINAGE"), practice("RAIN_PROTECTION"), practice("PEST_DISEASE_MONITORING")]
    result = care(rows, "Ngày mai chăm sóc cây thế nào?", hourly=forecast(total=24, probability=90, temperature=38))
    assert 1 <= len(result["actions"]) <= 3
    assert result["selection_trace"]["selected_actions"] == [row["practice_id"] for row in result["actions"]]
    assert len(result["match_trace"]) == len(rows)
    assert result["related_references"]


@pytest.mark.parametrize("probability", [10, 41, 53])
def test_optional_surrounding_context_cannot_veto_complete_requested_window(probability):
    result = plan_irrigation(req(), weather(), forecast(probability=probability), context())
    assert result["decision"] == "IRRIGATION_FAVORED"
    assert result["planning_strength"] == "CONDITIONAL_DIRECTIONAL"
    availability = result["availability_classification"]
    assert availability["missing_critical_information"] == []
    assert set(availability["missing_optional_context"]) == {"before_precipitation", "after_precipitation"}
    assert availability["sufficient_for_conditional_planning"] is True
    assert result["weather_summary"]["before"]["rain"]["total"] is None
    assert result["weather_summary"]["after"]["rain"]["total"] is None
    assert result["irrigation_required"] is None


@pytest.mark.parametrize("total,probability,decision", [(2, 80, "DEFER_IRRIGATION_FAVORED"), (8, 80, "NO_ADDITIONAL_IRRIGATION_PLANNED"), (0, 90, "MONITOR_FORECAST"), (None, None, "MONITOR_FORECAST")])
def test_missing_critical_or_conflicting_forecast_keeps_monitor_and_all_four_decisions_work(total, probability, decision):
    result = plan_irrigation(req(), weather(), forecast(total=total, probability=probability))
    assert result["decision"] == decision
    if total is None:
        assert result["availability_classification"]["missing_critical_information"] == ["requested_window_precipitation"]


def test_stale_or_explicit_low_confidence_rain_remains_non_directional():
    stale = forecast()
    stale.status = "stale"
    assert plan_irrigation(req(), weather(), stale)["decision"] == "MONITOR_FORECAST"


def test_mos_only_is_weak_context_never_directional_rain_planning():
    mos = WeatherContextResponse(status="available", requested_start=T0, requested_end=T1, limitations=[], values=[
        ForecastValueResponse(target="tp", raw_value=0, corrected_value=0, unit="m", valid_time=T1,
                              interval_start=T0, interval_end=T1, lead_time_hours=4, quality_flags={})])
    result = plan_irrigation(req(), mos)
    assert result["decision"] == "MONITOR_FORECAST"
    assert result["weather_summary"]["mos"]["rain"]["total"] == 0


def test_excluded_soil_requirements_never_become_followup_inputs_or_actions():
    result = care([practice(trigger_conditions={"soil_moisture_observation_required": True})])
    assert result["actions"] == result["conditional_actions"] == []
    assert result["exclusion_reasons"]["WATERING_CHECK"] == "OUTSIDE_PLANNING_SCOPE"
    assert "missing_information" not in result
    assert result["irrigation_planning"]["irrigation_amount_mm"] is None
    assert POLICY["agronomic_threshold"] is False


@pytest.mark.parametrize("crop", ["cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"])
def test_reference_care_is_possible_for_all_five_crops_without_stage(crop):
    result = care([practice(crop_id=crop)], request_overrides={"crop": crop})
    assert result["actions"][0]["evidence_ids"] == ["test-evidence"]
    assert result["irrigation_planning"]["stage_estimate"]["resolution_status"] == "STAGE_UNCONFIRMED"

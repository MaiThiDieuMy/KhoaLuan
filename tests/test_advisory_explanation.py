"""The adviser must explain the actual window and source scope, not just status."""
from copy import deepcopy
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.core.database import Base
from app.models import Conversation, Message, AdviceTrace
from app.schemas.chat import ChatResponse
from app.schemas.weather import WeatherContextResponse

from app.schemas.chat import ChatRequest
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.services.agronomy.explanation import explanation_records, build_explanation, explanation_sections, window_label, hourly_intervals, validate_synthesis, question_intent
from app.services.agronomy.planning import plan_irrigation, plan_weather_care
from app.services.agronomy.presentation import advisory_sections, render_sections
from app.services.chat.service import ChatService, LOCAL_TZ

START=datetime(2026,11,17,7,tzinfo=LOCAL_TZ)
END=START+timedelta(hours=5)


def req(**updates):
    return ChatRequest(**{**dict(question="Ngày mai có nên tưới nước sáng không?",crop="cai_xanh",crop_age_days=15,age_basis="DAS",production_system="upland"),**updates})


@pytest.mark.parametrize("question,hour",[("ngày mai có nên tưới nước sáng không",6),
    ("Ngày mai buổi sáng tưới cải được không?",6),("Ngày mai tưới từ 7h sáng tới 12h trưa được không?",7),
    ("2026-11-17 từ 07:00 đến 12:00 có nên tưới?",7)])
def test_user_word_order_and_explicit_hours_keep_the_requested_morning(question,hour):
    parsed=ChatService._local_understanding(question,START-timedelta(days=1),afternoon_start_hour=12,afternoon_end_hour=18)
    assert parsed.time_start==START.replace(hour=hour) and parsed.time_end==END


def test_sunlight_is_not_a_morning_time_request():
    parsed=ChatService._local_understanding("Ngày mai ánh sáng có mạnh không?",START-timedelta(days=1),afternoon_start_hour=12,afternoon_end_hour=18)
    start,end,_=ChatService._normalize_period(parsed,reference_time=START-timedelta(days=1),default_weather_days=3)
    assert end-start==timedelta(days=1)


def test_calendar_date_in_question_wins_over_ambient_dashboard_window():
    from app.schemas.chat import DashboardTimeWindow
    from app.services.chat.context import resolve_followup
    request=req(question="Cải xanh 15 ngày sau gieo, sáng 17/11/2026 có nên tưới không?",
        dashboard_window=DashboardTimeWindow(start=START-timedelta(days=1),end=END-timedelta(days=1)))
    parsed=ChatService._local_understanding(request.question,START-timedelta(days=1),afternoon_start_hour=12,afternoon_end_hour=18)
    assert ChatService._apply_dashboard_window(request,parsed,START-timedelta(days=1)) is None
    assert resolve_followup(request).dashboard_window is None
    start,end,_=ChatService._normalize_period(parsed,reference_time=START-timedelta(days=1),default_weather_days=3)
    assert start==START.replace(hour=6) and end==END


def record(purpose="temperature",**updates):
    row=dict(fact_id="fact-"+purpose,evidence_id=purpose,crop_id="cai_xanh",production_system="upland",review_status="REVIEW_REQUIRED",
        reference_eligible=True,source_org="Đơn vị nguồn kiểm thử",source_title="Quy trình kiểm thử",locator={},
        statement="Rau cải sinh trưởng thuận lợi ở 18–22 °C.",fact_payload={},environment_references=[dict(metric="AIR_TEMPERATURE",stage_scope="CROP_GENERAL",value_min=18,value_max=22)])
    if purpose=="water":row.update(statement="Tưới nước đủ ẩm từ sau trồng đến thu hoạch.",environment_references=[],fact_payload={"structured_practice":{"practice_type":"WATERING_CHECK","trigger_conditions":{"soil_moisture_observation_required":True}}})
    if purpose=="age":row.update(statement="Cây con đem trồng 15–17 ngày sau gieo.",environment_references=[],observation={"age_basis":"DAS","age_min_days":15,"age_max_days":17},fact_payload={"structured_practice":{"practice_type":"TRANSPLANTING","trigger_conditions":{"planting_method":"transplant"}}})
    return {**row,**updates}


@pytest.mark.parametrize("updates",[{"crop_id":"xa_lach"},{"review_status":"REJECTED"},{"version_status":"REJECTED"},
    {"source_status":"SUPERSEDED"},{"reference_eligible":False},{"production_system":"hydroponic"}])
def test_background_explanation_does_not_open_rejected_or_wrong_scope(updates):
    assert explanation_records([record(**updates)],req(),["watering"])==[]


def test_general_temperature_is_not_germination_or_specific_cultivar_scope():
    germination=record(environment_references=[dict(metric="AIR_TEMPERATURE",stage_scope="STAGE_SPECIFIC",value_min=20,value_max=25,source_variable="germination_temperature")])
    cultivar=record(locator={"cultivar_group":"cai_be"})
    assert not explanation_records([germination],req(),["watering"])
    assert not explanation_records([cultivar],req(variety="cai_canh"),["watering"])


def test_reference_water_principle_is_not_an_approved_soil_dependent_action_or_dose():
    row=record("water");before=deepcopy(row)
    selected=explanation_records([row],req(),["watering"])
    assert selected[0]["explanation_purpose"]=="water" and row==before
    assert row["review_status"]=="REVIEW_REQUIRED"
    assert not explanation_records([record("water",statement="Tưới 20 lít nước mỗi cây.")],req(),["watering"])
    assert not explanation_records([row],req(),["fertilization"])


def test_age_milestone_is_conditional_method_context_not_a_biological_stage():
    assert not explanation_records([record("age")],req(planting_method="direct_sowing"),["watering"])
    assert not explanation_records([record("age")],req(),["watering"])
    row=explanation_records([record("age")],req(),["transplanting"])[0]
    assert row["explanation_purpose"]=="age" and row.get("stage_code")is None


def example(decision="IRRIGATION_FAVORED",missing=False):
    points=[]
    for i in range(6):
        instant=START+timedelta(hours=i)
        points.append(HourlyWeatherPoint(valid_time=instant,precipitation_interval_start=instant-timedelta(hours=1),precipitation_interval_end=instant,
            radiation_interval_start=instant-timedelta(hours=1),radiation_interval_end=instant,et0_interval_start=instant-timedelta(hours=1),et0_interval_end=instant,
            temperature_c=27+i*.6,relative_humidity_percent=None if missing else 90-i*6,
            shortwave_radiation_w_m2=None if missing else 100+i*120,wind_speed_m_s=1+i*.2,precipitation_mm=.02,et0_mm=.12))
    hourly=HourlyWeatherContextResponse(status="available",hours_requested=24,requested_latitude=13.79,requested_longitude=109.17,points=points)
    background=explanation_records([record(),record("water"),record("age")],req(),["watering"])
    advisory={"mode":"reference","crop_profile":{"name_vi":"Cải xanh"},"growth_stage":{"resolution_status":"STAGE_UNCONFIRMED"},
        "irrigation_planning":{"decision":decision,"recommended_window":{"start":START.isoformat(),"end":END.isoformat()},"availability_classification":{}},
        "weather_summary":{"during":{"rain":{"total":.1,"probability_max_percent":45},"et0":{"total":.6}}},
        "reasoning_trace":{"care_selection":{"intents":["watering"]}},"evidence":[dict(evidence_id=x["evidence_id"],title=x["source_title"],source_url="https://example.test",locator={})for x in background],
        "explanation_records":background}
    base=advisory_sections(advisory,req().question)
    return advisory,hourly,base


def test_answer_relates_timed_air_radiation_evaporation_and_crop_sources():
    advisory,hourly,base=example();packet=build_explanation(advisory,req(),hourly,base)
    sections=explanation_sections(base,packet);text=render_sections(sections,"reference")
    assert all(value in text for value in ["07:00","12:00","27","30","90%","60%","0,1 mm","45%","[1]"])
    assert 'xác suất mưa theo giờ cao nhất 45%' in text
    assert sections["main_answer"].startswith("Với cải xanh 15 ngày sau gieo")
    assert "vào đầu" in sections["main_answer"] and sections["steps"]==[]
    assert "cửa sổ còn thiếu"not in text and "Tuổi cây chưa đủ"not in text
    assert advisory["growth_stage"]["resolution_status"]=="STAGE_UNCONFIRMED"
    assert all(value not in " ".join(sections["reasons"])for value in ["ET0","W/m²","18–22","15–17","đem trồng"])
    assert len(sections["reasons"])==1 and len(sections["sources"])==1


def test_model_order_is_applied_but_invented_missing_or_duplicate_claim_ids_are_rejected():
    advisory,hourly,base=example();packet=build_explanation(advisory,req(),hourly,base)
    reversed_ids=packet["default_reason_ids"][::-1]
    reordered=explanation_sections(base,packet,reversed_ids)
    assert reordered["reasons"][0]==packet["claims"][-1]["text"]
    for bad in (["invented-stage-15-days"],reversed_ids[:-1],reversed_ids+[reversed_ids[0]]):
        assert explanation_sections(base,packet,bad)["reasons"]==explanation_sections(base,packet)["reasons"]
    assert reordered["main_answer"]==packet["main_answer"]


def test_wet_window_and_missing_variables_cannot_be_rewritten_as_dry_or_zero():
    advisory,hourly,base=example("NO_ADDITIONAL_IRRIGATION_PLANNED",missing=True)
    packet=build_explanation(advisory,req(),hourly,base);sections=explanation_sections(base,packet)
    assert "đối chiếu giờ mưa"in sections["main_answer"] and "đầu khoảng"not in sections["main_answer"]
    assert 'chưa đủ để kết luận phải ngừng tưới cả ngày' in sections['main_answer']
    assert "Độ ẩm không khí"not in " ".join(sections["reasons"])
    assert "Bức xạ trung bình"not in " ".join(sections["reasons"])
    assert "liều"not in " ".join(sections["notes"])


def test_final_trace_preserves_the_enriched_answer_model_order_and_exact_history_snapshot():
    advisory,hourly,base=example()
    advisory.update(status="EVALUATED",care_recommendations=[],limitations=[])
    for item in advisory["evidence"]:
        item.update(source_id="source-"+item["evidence_id"],source_version_id="version-"+item["evidence_id"],
                    fact_ids=["fact-"+item["evidence_id"]],reference_eligible=True,review_status="REVIEW_REQUIRED")
    packet=build_explanation(advisory,req(),hourly,base)
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with Session(engine)as session:
        conversation=Conversation(title="Test");session.add(conversation);session.flush()
        message=Message(conversation_id=conversation.conversation_id,role="assistant",content="Old template",message_metadata={})
        session.add(message);session.flush()
        response=ChatResponse(conversation_id=conversation.conversation_id,status="answered",answer="Old template",
            advisory_mode="reference",weather=WeatherContextResponse(status="missing",limitations=[]),hourly_weather=hourly,agronomic_advisory=advisory)
        trace_id=ChatService(session)._trace(conversation.conversation_id,req(rag_version="v2"),response,[],None,None,
            telemetry={"explanation_claim_ids":packet["default_reason_ids"][::-1]})
        session.commit()
        assert response.advisory_sections["presentation"]=="source_bound_analysis"
        assert response.advisory_sections["claim_ids"]==explanation_sections(base,packet,packet["default_reason_ids"][::-1])["claim_ids"]
        assert response.advisory_analysis["expected_intervals"]==5
        assert "duy trì ẩm"in response.answer and "Old template"not in response.answer
        assert message.content==response.answer
        trace=session.get(AdviceTrace,trace_id)
        assert trace.request_normalized["response_snapshot"]==response.model_dump(mode="json")
        assert "explanation_records"not in response.agronomic_advisory
    engine.dispose()


def test_missing_critical_rain_does_not_offer_a_directional_schedule():
    advisory,hourly,base=example("MONITOR_FORECAST")
    advisory["irrigation_planning"]["availability_classification"]["missing_critical_information"]=["rain"]
    sections=explanation_sections(base,build_explanation(advisory,req(),hourly,base))
    assert "chưa nên chốt"in sections["main_answer"]
    assert "phần đầu"not in " ".join(sections["steps"])


@pytest.mark.parametrize("question",["Sáng mai 7–12 giờ có nên tưới không?","Sáng mai 7-12 giờ có nên tưới không?"])
def test_bare_hour_range_selects_five_intervals_not_the_sixth(question):
    parsed=ChatService._local_understanding(question,START-timedelta(days=1),afternoon_start_hour=12,afternoon_end_hour=18)
    assert parsed.time_start==START and parsed.time_end==END
    advisory,hourly,base=example()
    hourly.points[-1].precipitation_mm=123
    rows=hourly_intervals(hourly,START,END)
    assert len(rows)==5 and rows[0]["start_time"]==START.isoformat()and rows[-1]["end_time"]==END.isoformat()
    assert not any(r["start_time"]==END.isoformat()for r in rows)


@pytest.mark.parametrize("question",["Tưới từ 23:00 hôm nay đến 02:00 sáng mai?", "Từ 23:00 ngày 16/11 đến 02:00 ngày 17/11 có nên tưới?"])
def test_midnight_query_keeps_both_local_dates(question):
    parsed=ChatService._local_understanding(question,START-timedelta(days=1),afternoon_start_hour=12,afternoon_end_hour=18)
    assert parsed.time_start==START.replace(day=16,hour=23)and parsed.time_end==START.replace(hour=2)
    assert "16/11/2026"in parsed.time_label and "17/11/2026"in parsed.time_label


def test_day_and_midnight_labels_never_collapse_to_identical_clock_times():
    left=START.replace(day=16,hour=0)
    assert window_label(left,left+timedelta(days=1))=="ngày 16/11/2026"
    label=window_label(left.replace(hour=23),left+timedelta(days=1,hours=2))
    assert "23:00 ngày 16/11/2026"in label and "02:00 ngày 17/11/2026"in label
    advisory,hourly,base=example()
    left=left+timedelta(days=1)
    advisory["irrigation_planning"]["recommended_window"]={"start":left.isoformat(),"end":(left+timedelta(days=1)).isoformat()}
    packet=build_explanation(advisory,req(),hourly,base)
    text=render_sections(explanation_sections(base,packet),"reference")
    assert "00:00–00:00"not in text and "ngày 17/11/2026"in text


def test_missing_hour_is_preserved_and_blocks_directional_planning():
    advisory,hourly,base=example()
    # Remove the source interval 09–10, including its end-hour air sample.
    hourly.points=[p for p in hourly.points if p.valid_time!=START+timedelta(hours=3)]
    rows=hourly_intervals(hourly,START,END)
    assert rows[2]["precipitation_mm"]is None and "precipitation_mm"in rows[2]["missing_fields"]
    plan=plan_irrigation(req(),WeatherContextResponse(status="missing",limitations=[],requested_start=START,requested_end=END),hourly,start=START,end=END)
    assert plan["decision"]=="MONITOR_FORECAST"and plan["availability_classification"]["missing_critical_information"]


def test_general_range_comparison_is_explicit_and_does_not_infer_stress_or_stage():
    advisory,hourly,base=example()
    request=req(question="Hôm nay nhiệt độ có phù hợp với cải xanh 15 ngày tuổi không?")
    care=plan_weather_care(request,WeatherContextResponse(status="missing",limitations=[],requested_start=START,requested_end=END),hourly,[])
    assert care["intents"]==["temperature"]
    advisory["reasoning_trace"]["care_selection"]["intents"]=care["intents"]
    advisory["explanation_records"]=explanation_records([record()],request,["temperature"])
    advisory["evidence"]=[dict(evidence_id="temperature",title="Nguồn kiểm thử",locator={},source_url="https://example.test")]
    packet=build_explanation(advisory,request,hourly,base)
    assert "cao hơn"in packet["main_answer"]and "chưa phải ngưỡng riêng"in packet["claims"][0]["text"]
    comparison=packet["analysis"]["comparisons"][0]
    assert comparison["scope"]=="CROP_GENERAL"and comparison["stage_specific"]is False
    assert comparison["relation"]=="above_reference"and comparison["risk_inferred"]is False
    assert comparison["statistic_compatible_for_physiological_risk"]is False
    assert packet["steps"]==[]
    assert not any("tưới" in note for note in packet["notes"])


def test_general_care_uses_density_guidance_and_excludes_unasked_storm_candidates():
    advisory,hourly,base=example()
    care=record("care",statement="Khi mật độ mọc quá dày thì tiến hành tỉa bớt cây.",environment_references=[],
        fact_payload={"structured_practice":{"practice_type":"THINNING","trigger_conditions":{}}})
    selected=explanation_records([care],req(),["general_care"])
    assert len(selected)==1
    advisory["explanation_records"].extend(selected)
    advisory["evidence"].append(dict(evidence_id="care",title="Hướng dẫn mật độ",source_url="https://example.test/density",locator={}))
    advisory["reasoning_trace"]["care_selection"]["intents"]=["general_care"]
    base=advisory_sections(advisory,req().question)
    base["conditional_references"]=["Gia cố công trình trước bão [1]"]
    sections=explanation_sections(base,build_explanation(advisory,req(),hourly,base))
    assert "mật độ"in sections["main_answer"]and "bão"not in render_sections(sections)


def test_answer_citations_only_include_sources_used_in_claims_and_remain_numbered():
    advisory,hourly,base=example()
    base["sources"].insert(0,{"title":"Unselected storm source"})
    # Simulate existing evidence enumeration shifted by a source not used here.
    packet=build_explanation(advisory,req(),hourly,advisory_sections(advisory,req().question))
    for claim in packet["claims"]:
        import re
        claim["text"]=re.sub(r"\[(\d+)\]",lambda m:f"[{int(m[1])+1}]",claim["text"])
    sections=explanation_sections(base,packet)
    assert len(sections["sources"])==1
    assert not any(s["title"]=="Unselected storm source"for s in sections["sources"])
    assert "[4]"not in render_sections(sections)


@pytest.mark.parametrize("name,expected",[("watering","IRRIGATION"),("temperature","TEMPERATURE_SUITABILITY"),("rain","RAIN_PROTECTION"),("wind","WIND_PROTECTION"),("fertilization","FERTILIZATION"),("ipm","PEST_MANAGEMENT"),("growth_stage","GROWTH_STAGE"),("harvest","HARVEST"),("general_care","GENERAL_CARE"),("heat","SHADING")])
def test_explicit_intent_taxonomy(name,expected):
    assert question_intent([name])==expected


def test_exact_requested_calendar_date_is_not_silently_today():
    q="Cải xanh 15 ngày sau gieo, sáng 17/11/2026 có nên tưới không?"
    parsed=ChatService._local_understanding(q,START-timedelta(days=1),afternoon_start_hour=12,afternoon_end_hour=18)
    assert parsed.time_start==START.replace(hour=6)and parsed.time_end==END


def test_synthesis_preserves_decision_and_refuses_extra_facts_or_citations():
    advisory,hourly,base=example();packet=build_explanation(advisory,req(),hourly,base)
    plan=packet["advice_plan"]
    generated={"main_answer":plan["direct_answer"],"reasoning":plan["default_reasoning"],"citation_ids":[c["id"]for c in plan["citations"]]}
    assert validate_synthesis(packet,generated)==(True,"ACCEPTED")
    for text in [" Nên đem cấy ở 15–17 ngày."," Cây chắc chắn đang thiếu nước."," Tưới thêm 20 lít."," Tài liệu Hưng Yên nêu hướng dẫn này."," Cây đang ở giai đoạn cây non."," Nên lắp che nắng ngay."]:
        assert not validate_synthesis(packet,{**generated,"reasoning":generated["reasoning"]+text})[0]
    assert not validate_synthesis(packet,{**generated,"main_answer":"Phải tưới ngay."})[0]
    assert not validate_synthesis(packet,{**generated,"citation_ids":[99]})[0]
    result=explanation_sections(base,packet,synthesis={**generated,"reasoning":generated["reasoning"]+" Tưới 20 lít."})
    assert result["reasons"]==[plan["default_reasoning"]]


def test_rain_answer_does_not_turn_drainage_evidence_into_cover_guidance():
    advisory,hourly,base=example()
    advisory['reasoning_trace']['care_selection']['intents']=['rain']
    evidence_id=advisory['evidence'][0]['evidence_id']
    advisory['explanation_records']=[dict(evidence_id=evidence_id,explanation_purpose='care')]
    advisory['conditional_actions']=[dict(action_code='DRAINAGE',evidence_ids=[evidence_id])]
    packet=build_explanation(advisory,req(question='Ngày mai có cần che mưa không?'),hourly,base)
    assert 'chưa có căn cứ' in packet['main_answer']
    assert 'đọng nước nếu quan sát thấy' in packet['main_answer']
    assert 'tiêu nước khi ngập úng' in packet['advice_plan']['default_reasoning']
    assert 'không phải hướng dẫn làm lớp che' in packet['advice_plan']['default_reasoning']


def test_profile_source_metadata_and_repeated_action_do_not_reach_reasoning():
    advisory,hourly,base=example();packet=build_explanation(advisory,req(),hourly,base)
    sections=explanation_sections(base,packet)
    body=" ".join([sections["main_answer"],*sections["reasons"],*sections["notes"]])
    assert body.count("15 ngày")==1
    assert not any(value in body for value in ["Đơn vị nguồn","Quy trình kiểm thử","15–17","DAS","DAT","ET0"])
    assert sections["steps"]==[]
    assert 100<=len(body.split())<=180

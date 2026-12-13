"""Conversation resolution uses saved intent, never saved forecast as new truth."""
from datetime import datetime, timedelta, timezone
import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import Conversation
from app.schemas.chat import ChatRequest, DashboardTimeWindow
from app.services.chat.context import resolve_followup,care_dialogue,care_context_questions
from app.services.chat.service import ChatService


REPORT_CLOCK=datetime(2026,12,5,12,tzinfo=timezone.utc)


@pytest.mark.parametrize('phrase',['hai ngày nữa thu hoạch','2 ngày nữa thu hoạch','còn 2 ngày nữa thu hoạch'])
def test_current_harvest_plan_supersedes_older_relative_report_without_reanchoring_field_state(phrase):
    from app.services.chat.context import current_harvest_context
    from app.schemas.chat import FieldObservations
    clock=datetime.fromisoformat('2026-12-06T09:00:00+07:00')
    req=request('Ngày mai phun thuốc cho xà lách, '+phrase+' thì sao?',
        field_observations=FieldObservations(observed_at=REPORT_CLOCK,days_to_harvest=2,symptoms_observed=True))
    original=req.model_dump(mode='json');result=current_harvest_context(req,reference_time=clock)
    assert result['selected_date']=='2026-12-08'
    assert result['status']=='CURRENT_QUESTION_SUPERSEDES_OLDER_RELATIVE_PLAN'
    assert result['superseded_reports'][0]['date']=='2026-12-07'
    assert req.model_dump(mode='json')==original and not result['field_state_rejuvenated']


@pytest.mark.parametrize('phrase,expected',[
    ('Nếu hai ngày nữa thu hoạch thì sao?',None),
    ('Hai ngày nữa có nên thu hoạch không?',None),
    ('Theo tài liệu thu hoạch sau 2 ngày',None),
    ('Ngày mai phun, hai ngày nữa thu hoạch thì sao?','2026-12-08'),
    ('Ngày mai phun rồi vườn tôi hai ngày nữa thu hoạch thì sao?','2026-12-08'),
    ('Thu hoạch ngày kia','2026-12-08'),
    ('Phun ngày 07/12/2026, thu hoạch ngày 09/12/2026','2026-12-09'),
    ('Còn 2–3 ngày nữa thu hoạch',None),
    ('Thu hoạch ngày 31/11/2026',None),
])
def test_current_harvest_date_grammar_respects_clause_and_assertion(phrase,expected):
    from app.services.chat.context import current_harvest_context
    result=current_harvest_context(request(phrase),reference_time=datetime.fromisoformat('2026-12-06T09:00:00+07:00'))
    assert result['selected_date']==expected


@pytest.mark.parametrize('absolute,same_clock',[(True,False),(False,True)])
def test_current_harvest_does_not_silently_overwrite_absolute_or_same_clock_conflicts(absolute,same_clock):
    from app.services.chat.context import current_harvest_context
    from app.schemas.chat import FieldObservations
    clock=datetime.fromisoformat('2026-12-06T09:00:00+07:00')
    req=request('Hai ngày nữa thu hoạch',field_observations=FieldObservations(
        observed_at=clock if same_clock else REPORT_CLOCK,
        planned_harvest_date='2026-12-07' if absolute else None,
        days_to_harvest=1 if same_clock else None))
    result=current_harvest_context(req,reference_time=clock)
    assert result['selected_date'] is None and result['status']=='CONFLICTING_REPORTED_HARVEST_DATES'


@pytest.mark.parametrize('text',['Tôi không nhớ ngày thu hoạch','Tôi đã thu hoạch hôm qua'])
def test_current_unknown_or_completed_harvest_does_not_leave_an_old_future_plan_active(text):
    from app.services.chat.context import current_harvest_context
    from app.schemas.chat import FieldObservations
    req=request(text,field_observations=FieldObservations(observed_at=REPORT_CLOCK,days_to_harvest=3))
    r=current_harvest_context(req,reference_time=REPORT_CLOCK+timedelta(days=1))
    assert r['selected_date'] is None and r['context_issues']


def calendar_state(text, *, at=REPORT_CLOCK, previous=None, **fields):
    from app.services.chat.context import dialogue_work_context
    req=request('Ngày mai có bón phân được không?',**fields)
    state=care_dialogue(req,previous,user_question=text,reference_time=at)
    return req,state,dialogue_work_context(req,state,reference_time=at)


def test_dialogue_calendar_extracts_source_bound_first_date_and_harvest_without_field_authority():
    req,state,result=calendar_state('Tôi đã bón thúc đầu ngày 25/11/2026; còn 3 ngày nữa thu hoạch')
    obs=result['calendar_observations']
    assert str(obs.work_history[0].occurred_on)=='2026-11-25'
    assert obs.work_history[0].fertilizer_phase=='topdress_1'
    assert str(obs.planned_harvest_date)=='2026-12-08'
    assert obs.flood_observed is None and obs.symptoms_observed is None
    assert not obs.confirmed_preconditions and req.field_observations is None
    assert state['calendar_reports'][0]['text']=='Tôi đã bón thúc đầu ngày 25/11/2026'
    assert result['trace']['reports'][0]['reported_at']==REPORT_CLOCK.isoformat()
    assert not result['trace']['action_authorized']


def test_relative_work_day_stays_anchored_to_original_turn_on_followup():
    from app.services.chat.context import dialogue_work_context
    req,state,_=calendar_state('Tôi đã bón thúc đầu hôm qua')
    old={**req.model_dump(mode='json'),'execution':{'care_dialogue':state}}
    later=REPORT_CLOCK+timedelta(days=2)
    state2=care_dialogue(req,old,user_question='Vậy ngày mai thì sao?',reference_time=later)
    result=dialogue_work_context(req,state2,reference_time=later)
    assert str(result['calendar_observations'].work_history[0].occurred_on)=='2026-12-04'
    assert result['trace']['reports'][0]['reported_at']==REPORT_CLOCK.isoformat()


@pytest.mark.parametrize('text,status',[
    ('Nếu tôi bón thúc đầu ngày 25/11/2026','NOT_AN_ASSERTED_REPORT'),
    ('Tôi chưa bón thúc đầu ngày 25/11/2026','NEGATED_OR_PLANNED_WORK_NOT_COMPLETED'),
    ('Tôi dự định bón ngày 06/12/2026','NEGATED_OR_PLANNED_WORK_NOT_COMPLETED'),
    ('Tôi không nhớ ngày bón thúc đầu','ACKNOWLEDGED_UNKNOWN'),
    ('Tôi đã bón ngày 31/11/2026','INVALID_CALENDAR_DATE'),
    ('Tôi đã bón ngày 25/11','YEAR_NOT_STATED'),
    ('Tôi đã bón ngày 25/11/2026 hay 26/11/2026','MULTIPLE_TIME_ANCHORS'),
    ('Tôi đã bón ngày 06/12/2026','WORK_DATE_AFTER_REPORT'),
    ('Còn 3–5 ngày nữa thu hoạch','AMBIGUOUS_TIME_RANGE'),
    ('Tôi đã thu hoạch hôm qua','HISTORICAL_HARVEST_NOT_A_FUTURE_PLAN'),
])
def test_ambiguous_negative_hypothetical_and_invalid_reports_do_not_become_actual_dates(text,status):
    _,_,result=calendar_state(text)
    assert result['trace']['reports'][0]['status']==status
    assert not result['calendar_observations'].work_history
    assert result['calendar_observations'].planned_harvest_date is None


@pytest.mark.parametrize('fields',[dict(crop='ngo'),dict(latitude=15.0),dict(location_label='Ruộng khác'),
                                  dict(crop_start_date='2026-11-21',crop_age_days=None)])
def test_calendar_bridge_does_not_reuse_dates_across_crop_site_or_crop_start(fields):
    from app.services.chat.context import dialogue_work_context
    req,state,_=calendar_state('Tôi đã bón thúc đầu ngày 25/11/2026')
    changed=req.model_copy(update=fields)
    result=dialogue_work_context(changed,state,reference_time=REPORT_CLOCK)
    assert result['trace']['reports'][0]['status']=='SCOPE_MISMATCH'
    assert not result['calendar_observations'].work_history


def test_retracted_unknown_history_does_not_leave_an_old_asserted_date_active():
    req,state,_=calendar_state('Tôi đã bón thúc đầu ngày 25/11/2026')
    old={**req.model_dump(mode='json'),'execution':{'care_dialogue':state}}
    _,_,result=calendar_state('Tôi không nhớ ngày bón thúc đầu',at=REPORT_CLOCK+timedelta(hours=1),previous=old)
    assert not result['calendar_observations'].work_history
    assert 'FERTILIZATION' in result['trace']['acknowledged_unknown']


def test_legacy_undated_report_is_not_reanchored_to_current_clock():
    from app.services.chat.context import dialogue_work_context
    result=dialogue_work_context(request(),{'reports':{'fertilization_history':{'text':'Đã bón hôm qua'}}},reference_time=REPORT_CLOCK)
    assert result['trace']['reports'][0]['status']=='LEGACY_REPORT_HAS_NO_BOUND_CLOCK_OR_SCOPE'
    assert not result['calendar_observations'].work_history


def test_conflicting_harvest_dates_remain_a_conflict_and_do_not_pick_latest():
    _,_,result=calendar_state('Dự kiến thu hoạch ngày 08/12/2026; dự kiến thu hoạch ngày 10/12/2026')
    assert result['calendar_observations'].planned_harvest_date is None
    assert result['trace']['reports'][-1]['status']=='CONFLICTING_REPORTED_HARVEST_DATES'


@pytest.mark.parametrize('text,kind',[('Tôi đã tưới hôm qua','WATERING'),('Tôi đã phun hôm qua','SPRAYING'),
                                   ('Tôi đã gieo hôm qua','SOWING'),('Tôi đã cấy cây con hôm qua','TRANSPLANTING'),
                                   ('Tôi đã tiêu nước hôm qua','DRAINAGE')])
def test_work_calendar_uses_shared_date_grammar_across_work_types(text,kind):
    _,_,result=calendar_state(text)
    event=result['calendar_observations'].work_history[0]
    assert event.work_type==kind and event.fertilizer_phase is None
    assert str(event.occurred_on)=='2026-12-04'


def test_combined_work_clause_is_not_silently_reduced_to_fertilization():
    _,_,result=calendar_state('Tôi đã bón và tưới hôm qua')
    assert not result['calendar_observations'].work_history
    assert result['trace']['reports'][0]['status']=='MULTIPLE_OR_UNSUPPORTED_WORK_TYPES'


def test_fertigation_is_one_work_type_and_not_mistaken_for_independent_watering():
    _,_,result=calendar_state('Tôi đã tưới phân hôm qua')
    assert result['calendar_observations'].work_history[0].work_type=='FERTILIZATION'


def test_declared_new_site_without_binding_does_not_use_dashboard_site_for_calendar():
    _,_,result=calendar_state('Đổi sang ruộng khác; tôi đã bón thúc đầu ngày 25/11/2026')
    assert not result['calendar_observations'].work_history
    assert any(r['status']=='NEW_SITE_NOT_BOUND' for r in result['trace']['reports'])


def test_explicit_denial_of_first_application_retracts_old_reported_first_date():
    req,state,_=calendar_state('Tôi đã bón thúc đầu ngày 25/11/2026')
    old={**req.model_dump(mode='json'),'execution':{'care_dialogue':state}}
    _,_,result=calendar_state('Tôi chưa bón thúc lần đầu',at=REPORT_CLOCK+timedelta(hours=1),previous=old)
    assert not result['calendar_observations'].work_history
    assert 'FIRST_TOPDRESS_DATE' in result['trace']['acknowledged_absent_anchors']


def test_after_this_rain_keeps_the_selected_window_but_explicit_date_overrides():
    from app.services.chat.context import question_has_explicit_time
    assert not question_has_explicit_time('Sau đợt mưa này cần lưu ý gì?',selected_window=True)
    assert question_has_explicit_time('Sau đợt mưa này, ngày mai cần lưu ý gì?',selected_window=True)


def request(question="Còn chiều mai thì sao?", **updates):
    return ChatRequest(**{**dict(question=question, crop="cai_xanh", crop_age_days=15, age_basis="DAS",
        latitude=14.49, longitude=109.02, production_system="upland", rag_version="v2"), **updates})


def previous(**updates):
    return {**request("Sáng mai có nên tưới cải xanh không?").model_dump(mode="json"), **updates}


def test_followup_keeps_watering_intent_and_uses_explicit_afternoon_not_chart():
    start=datetime.now(timezone.utc)+timedelta(days=2)
    result=resolve_followup(request(dashboard_window=DashboardTimeWindow(start=start,end=start+timedelta(hours=1))),previous())
    assert "tưới" in result.question and "chiều mai" in result.question
    assert result.dashboard_window is None
    assert result.crop_age_days==15 and result.age_basis=="DAS"


def test_rain_followup_keeps_subject_and_owned_window_without_copying_weather_or_symptoms():
    window={"start":"2026-11-17T06:00:00Z","end":"2026-11-17T11:00:00Z","label":"Chiều mai"}
    old=previous(resolved_time_window=window,field_observations={"symptoms_observed":True},response_snapshot={"sources":["old-citation"],"weather":{"rain":99}})
    result=resolve_followup(request("Nếu trời mưa thì sao?"),old)
    assert "tưới" in result.question and result.dashboard_window.label=="Chiều mai"
    assert result.field_observations is None and "old-citation" not in str(result.model_dump())


def test_new_topic_does_not_inherit_watering():
    assert "tưới" not in resolve_followup(request("Ngày mai có cần bón phân không?"),previous()).question


def test_changed_chart_window_wins_over_previous_followup_window():
    start=datetime.now(timezone.utc)+timedelta(days=2)
    chart=DashboardTimeWindow(start=start,end=start+timedelta(hours=1))
    old=previous(resolved_time_window={"start":"2026-11-17T06:00:00Z","end":"2026-11-17T11:00:00Z"},
        execution={"input_profile":{"dashboard_window":None}})
    result=resolve_followup(request("Nếu trời mưa thì sao?",dashboard_window=chart),old)
    assert result.dashboard_window==chart


def test_past_dashboard_window_is_a_recoverable_answer_not_server_error():
    start=datetime.now(timezone.utc)-timedelta(days=2)
    engine=create_engine("sqlite://")
    with Session(engine)as session:
        result=asyncio.run(ChatService(session)._respond_structured(request("Khoảng đang xem có nên tưới không?",conversation_id="same",
            dashboard_window=DashboardTimeWindow(start=start,end=start+timedelta(hours=1))),mode="reference"))
        assert result.status=="needs_clarification" and result.conversation_id=="same"
        assert "đã qua" in result.answer
    engine.dispose()


def test_changed_crop_and_location_win_without_overwriting_history():
    old=previous();snapshot=old.copy()
    result=resolve_followup(request("Còn chiều mai thì sao?",crop="xa_lach",latitude=13.77,longitude=109.2),old)
    assert result.crop=="xa_lach" and result.latitude==13.77
    assert result.question=="Còn chiều mai thì sao?" and old==snapshot


@pytest.mark.parametrize("question,basis,age",[("Rau muống 5 ngày sau cắt cần chăm sóc thế nào?","DAC",5),
    ("Xà lách 3 ngày sau cấy cần chú ý gì?","DAT",3),("Cải xanh 12 DAS tưới sao?","DAS",12)])
def test_question_age_event_overrides_profile_default_without_conversion(question,basis,age):
    result=resolve_followup(request(question),previous())
    assert (result.crop_age_days,result.age_basis)==(age,basis)


def test_dac_persists_only_while_same_profile_is_used():
    profile=dict(crop="rau_muong",crop_age_days=15,age_basis="DAS")
    old=previous(crop="rau_muong",crop_age_days=5,age_basis="DAC",execution={"input_profile":profile,"resolved_question":"Rau muống 5 DAC chăm sóc tái sinh?"})
    result=resolve_followup(request("Còn ngày mai thì sao?",crop="rau_muong"),old)
    assert (result.crop_age_days,result.age_basis)==(5,"DAC")
    changed=resolve_followup(request("Còn ngày mai thì sao?",crop="rau_muong",crop_age_days=20),old)
    assert (changed.crop_age_days,changed.age_basis)==(20,"DAS")


def test_omitted_context_can_inherit_owned_previous_turn():
    result=resolve_followup(ChatRequest(question="Còn chiều mai thì sao?",rag_version="v2"),previous())
    assert result.crop=="cai_xanh" and result.age_basis=="DAS" and "tưới" in result.question


def test_conversation_is_authorized_before_engine_or_provider(monkeypatch):
    engine=create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine)as session:
        session.add(Conversation(conversation_id="private",user_id="owner"));session.commit()
        service=ChatService(session)
        async def forbidden(*args,**kwargs):raise AssertionError("Provider must not run")
        monkeypatch.setattr(service,"_respond_structured",forbidden)
        with pytest.raises(LookupError):asyncio.run(service.respond(request(conversation_id="private"),user_id="other"))
    engine.dispose()


def pending_previous(question='Ngày mai tưới bao nhiêu lít?', **updates):
    req=request(question,**{'planting_method':None,**updates})
    state=care_dialogue(req);care_context_questions(req,state)
    return {**req.model_dump(mode='json'),'execution':{'care_dialogue':state},
        'resolved_time_window':{'start':'2026-11-28T00:00:00Z','end':'2026-11-28T06:00:00Z'}}


def test_plain_context_reply_keeps_goal_window_and_does_not_treat_crop_age_as_watering():
    old=pending_previous(crop_age_days=None,age_basis=None,latitude=None,longitude=None)
    raw=ChatRequest(question='Tọa độ: 14.25,109.0; tôi gieo trực tiếp 12 ngày',rag_version='v2')
    result=resolve_followup(raw,old)
    assert (result.crop_age_days,result.age_basis,result.planting_method)==(12,'DAS','direct_sowing')
    assert (result.latitude,result.longitude)==(14.25,109.0)
    assert result.dashboard_window and 'bao nhiêu nước' in result.question
    state=care_dialogue(result,old,user_question=raw.question)
    missing,prompt=care_context_questions(result,state)
    assert state['goal']['amount'] and state['pending_fields']==['irrigation_method','irrigated_area']
    assert 'vị trí' not in prompt.casefold() and 'sau gieo' not in prompt
    assert result.field_observations is None


def test_fertilizer_note_and_harvest_date_do_not_move_forecast_to_the_past_or_harvest_date():
    old=pending_previous('Ngày mai bón phân lúc mấy giờ, hoãn 6 giờ không?')
    raw=ChatRequest(question='Tôi gieo trực tiếp; lần bón trước dùng NPK 3 ngày trước; còn 10 ngày nữa thu hoạch',rag_version='v2')
    result=resolve_followup(raw,old);state=care_dialogue(result,old,user_question=raw.question)
    missing,prompt=care_context_questions(result,state)
    assert result.dashboard_window.start.isoformat()==old['resolved_time_window']['start'].replace('Z','+00:00')
    assert '3 ngày trước' not in result.question and '10 ngày' not in result.question
    assert state['goal']['timing'] and 'FERTILIZATION' in state['intents']
    assert state['reports']['fertilization_history']['text'].endswith('3 ngày trước')
    assert state['reports']['harvest_plan']['text']=='còn 10 ngày nữa thu hoạch'
    assert not state['pending_fields'] and not prompt and not result.field_observations


def test_unknown_fertilizer_history_is_not_asked_again_or_promoted_to_verified_observation():
    old=pending_previous('Ngày mai bón phân lúc mấy giờ?')
    raw=ChatRequest(question='Không nhớ lần bón trước; chưa rõ ngày thu hoạch; tôi gieo trực tiếp',rag_version='v2')
    result=resolve_followup(raw,old);state=care_dialogue(result,old,user_question=raw.question)
    missing,prompt=care_context_questions(result,state)
    assert state['reports']['fertilization_history']['status']=='unknown'
    assert state['reports']['harvest_plan']['status']=='unknown'
    assert len(missing)==2 and not prompt and not state['pending_fields']
    assert result.field_observations is None and not state['runtime_eligible']


def test_new_crop_and_site_do_not_inherit_previous_fertilizer_notes_or_cultivar():
    old=pending_previous('Ngày mai bón phân lúc mấy giờ?',planting_method='direct_sowing',variety='old-variety')
    old['execution']['care_dialogue']['reports']={'fertilization_history':{'text':'old note','status':'reported'}}
    for raw in [ChatRequest(question='Ngày mai bón phân cho xà lách?',rag_version='v2'),
                ChatRequest(question='Đổi ruộng khác; ngày mai bón phân?',rag_version='v2',crop='cai_xanh')]:
        result=resolve_followup(raw,old);state=care_dialogue(result,old,user_question=raw.question)
        assert not state['reports'] and result.variety is None


def test_explicit_new_topic_and_changed_location_do_not_reuse_previous_care_subject_or_coordinates():
    old=pending_previous(location_label='Old farm')
    req=ChatRequest(question='Còn nhiệt độ thích hợp thì sao?',rag_version='v2')
    assert 'tưới' not in resolve_followup(req,old).question
    result=resolve_followup(ChatRequest(question='Tôi ở vườn mới',location_label='New farm',rag_version='v2'),old)
    assert result.latitude is None and result.longitude is None
    partial=resolve_followup(ChatRequest(question='Vị trí mới',latitude=14.7,rag_version='v2'),old)
    assert partial.latitude==14.7 and partial.longitude is None


def test_irrigation_method_and_area_are_collected_separately_without_calculating_litres():
    old=pending_previous()
    raw=ChatRequest(question='Diện tích 20 m2',rag_version='v2')
    result=resolve_followup(raw,old);state=care_dialogue(result,old,user_question=raw.question)
    care_context_questions(result,state)
    assert 'irrigation_method' in state['pending_fields'] and 'irrigated_area' not in state['pending_fields']
    old={**result.model_dump(mode='json'),'execution':{'care_dialogue':state}}
    raw=ChatRequest(question='Nhỏ giọt',rag_version='v2');result=resolve_followup(raw,old)
    state=care_dialogue(result,old,user_question=raw.question);care_context_questions(result,state)
    assert state['reports']['irrigation_method']['text']=='Nhỏ giọt'
    assert state['reports']['irrigated_area']['text']=='Diện tích 20 m2'
    assert all(not r['runtime_eligible'] for r in state['reports'].values())


def test_changed_coordinates_clear_omitted_plot_details_and_previous_care_reports():
    old=pending_previous(planting_method='direct_sowing',variety='old-variety')
    old['execution']['care_dialogue']['reports']={'irrigated_area':{'text':'old area','status':'reported'}}
    raw=ChatRequest(question='Tọa độ: 14.7,109.1',rag_version='v2')
    result=resolve_followup(raw,old)
    assert (result.latitude,result.longitude)==(14.7,109.1)
    assert result.crop_age_days is None and result.age_basis is None and result.variety is None and result.planting_method is None
    assert not care_dialogue(result,old,user_question=raw.question)['reports']


def test_ai_source_switch_or_new_run_cannot_inherit_another_forecast_window():
    old=previous(weather_mode='ai_retrospective',weather_run_id='old-run',
        resolved_time_window={'start':'2024-01-01T00:00:00Z','end':'2024-01-02T00:00:00Z'})
    current=resolve_followup(request(weather_mode='current'),old)
    assert current.weather_mode=='current' and current.weather_run_id is None and current.dashboard_window is None
    changed=resolve_followup(request(weather_mode='ai_retrospective',weather_run_id='new-run'),old)
    assert changed.weather_run_id=='new-run' and changed.dashboard_window is None

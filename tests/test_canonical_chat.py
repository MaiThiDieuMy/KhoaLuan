"""Reference integration: real API/ChatService, source binding and mode rollback."""
import asyncio
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.database import Base,get_db
from app.core.security import require_user_or_admin
from app.models import AdviceTrace,Message
from app.api.routes import chat as chat_route
from app.schemas.chat import ChatRequest
from app.schemas.weather import WeatherContextResponse
from app.services.chat.service import ChatService
from app.services.agronomy.canonical_reference import (
    CanonicalReferenceRetriever,_load,digest,purpose,reference_sections,validate_reference_sections,
)


def test_rain_cover_reference_retains_observed_leaf_boundary_without_inventing_age():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    quote=('Đối với các loại rau gieo hạt trực tiếp như cải ngọt, cải xanh...: '
        'Che nilon trắng trong giai đoạn từ khi gieo hạt tới khi cây có 4-5 lá thật, '
        'khi tưới thì thu cuốn nilon trắng lại và tưới nhẹ qua lớp lưới trắng.')
    row={'source_statement':quote,'action':'Kiểm tra che mưa cho cải xanh gieo trực tiếp.'}
    original=deepcopy(row)
    text=vietnamese_statement(row)
    assert 'từ khi gieo hạt tới khi cây có 4-5 lá thật' in text
    assert 'gieo hạt trực tiếp' in text and 'khi tưới thì thu cuốn' in text
    assert 'DAS' not in text and '12 ngày' not in text and row==original


def test_cover_scope_repair_never_borrows_leaf_boundary_for_other_evidence():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    row={'source_statement':'Trong mùa mưa nên làm dàn lưới che để bảo vệ lá khi trời mưa lớn.',
         'action':'Xem xét giàn lưới che xà lách khi mưa lớn có nguy cơ dập lá.'}
    assert vietnamese_statement(row)==row['action']


@pytest.mark.parametrize('trigger,observation',[
    ({'age_basis':'DAT','age_min_days':10,'age_max_days':5},{}),
    ({'age_basis':'DAT','age_min_days':True,'age_max_days':5},{}),
    ({'age_basis':'DAT','age_min_days':5,'age_max_days':None},{}),
    ({'age_basis':'UNKNOWN','age_min_days':5,'age_max_days':7},{}),
    ({'age_basis':'DAT','age_min_days':5,'age_max_days':7},
     {'age_basis':'DAS','age_min_days':5,'age_max_days':7}),
    ({'days_to_harvest':[7,None]},{}),
    ({'days_after_previous_fertilization':[float('nan'),15]},{}),
    ({'source_alternatives':[{'planting_method':'unknown','true_leaf_count':[4,5]}]},{}),
])
def test_care_clock_never_repairs_unknown_conflicting_or_invalid_units(trigger,observation):
    from app.services.agronomy.canonical_reference import care_timing_reference
    row=dict(care_group='fertilization',trigger_conditions_json=json.dumps(trigger),
        canonical_fact_context_json=json.dumps({'normalized_observation':observation}))
    assert care_timing_reference(row) is None


def test_care_clock_does_not_mine_raw_dose_or_turn_first_days_into_interval():
    from app.services.agronomy.canonical_reference import care_timing_reference
    row=dict(care_group='watering',source_statement='SOFTWARE FIXTURE: 100 kg; during first 5–7 days.',
             trigger_conditions_json=json.dumps({'age_basis':'DAT','source_timing':'during first 5–7 days'}))
    assert care_timing_reference(row) is None
    row['care_group']='temperature'
    row['trigger_conditions_json']=json.dumps({'days_to_harvest':7})
    assert care_timing_reference(row) is None


def test_care_clock_preserves_alternatives_and_does_not_modify_source():
    from app.services.agronomy.canonical_reference import care_timing_reference
    row=dict(care_group='fertilization',trigger_conditions_json=json.dumps({'source_alternatives':[
        {'planting_method':'direct_sowing','true_leaf_count':[4,5]},
        {'planting_method':'transplant','age_basis':'DAT','age_min':10,'age_max':15}]}))
    original=deepcopy(row)
    assert care_timing_reference(row)=='gieo trực tiếp: 4–5 lá thật hoặc cấy cây con: 10–15 ngày sau cấy'
    direct=ChatRequest(question='Bón phân?',crop='cai_xanh',planting_method='direct_sowing')
    assert care_timing_reference(row,direct)=='gieo trực tiếp: 4–5 lá thật'
    assert care_timing_reference(row,direct.model_copy(update={'planting_method':'transplant'}))=='cấy cây con: 10–15 ngày sau cấy'
    assert row==original


def test_contextual_care_clock_stays_bound_to_exact_renderer(reference_runtime):
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Bón phân?',crop='cai_xanh',planting_method='direct_sowing')
    packet=CanonicalReferenceRetriever(corpus,views).search(req.model_copy(update={'question':'Tưới thế nào?'}))
    row=packet['claims'][0]|dict(care_group='fertilization',trigger_conditions_json=json.dumps({'source_alternatives':[
        {'planting_method':'direct_sowing','true_leaf_count':[4,5]},
        {'planting_method':'transplant','age_basis':'DAT','age_min':10,'age_max':15}]}))
    packet=packet|dict(claims=[row],topics=['FERTILIZATION'])
    sections=reference_sections(packet,req)
    assert validate_reference_sections(packet,sections)[0]
    assert '4–5 lá thật' in str(sections) and '10–15 ngày sau cấy' not in str(sections)
    changed=deepcopy(sections);changed['main_answer']+=' Bón ngay ngày mai.'
    assert not validate_reference_sections(packet,changed)[0]


def test_water_conditions_stay_with_their_own_source(reference_runtime):
    corpus,views,_,_=reference_runtime
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Tưới thế nào?',crop='cai_xanh'))
    row=packet['claims'][0]
    first=row|dict(evidence_id='software-water-a',preconditions_json=json.dumps(['SOFTWARE CONDITION A']))
    second=row|dict(evidence_id='software-water-b',preconditions_json=json.dumps(['SOFTWARE CONDITION B']))
    sections=reference_sections(packet|{'claims':[first,second],'topics':['WATER']},SimpleNamespace(crop='cai_xanh'))
    assert 'SOFTWARE CONDITION A' in sections['main_answer'] and 'SOFTWARE CONDITION B' not in sections['main_answer']
    assert 'SOFTWARE CONDITION B' in sections['reasons'][0] and 'SOFTWARE CONDITION A' not in sections['reasons'][0]
    assert not any('SOFTWARE CONDITION' in n for n in sections['notes'])
    assert [s['evidence_id'] for s in sections['sources']]==['software-water-a','software-water-b']


def test_identical_source_projection_merges_conditions_but_keeps_claim_ids(reference_runtime):
    corpus,views,_,_=reference_runtime
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Tưới thế nào?',crop='cai_xanh'))
    row=packet['claims'][0]
    first=row|dict(view_row_id='software-view-a',preconditions_json=json.dumps(['SOFTWARE CONDITION A']))
    second=row|dict(view_row_id='software-view-b',preconditions_json=json.dumps(['SOFTWARE CONDITION B']))
    different=row|dict(view_row_id='software-view-c',action='SOFTWARE DISTINCT ACTION',preconditions_json=json.dumps(['SOFTWARE CONDITION C']))
    sections=reference_sections(packet|{'claims':[first,second,different],'topics':['WATER']},SimpleNamespace(crop='cai_xanh'))
    assert 'SOFTWARE CONDITION A' in sections['main_answer'] and 'SOFTWARE CONDITION B' in sections['main_answer']
    assert sections['main_answer'].count('Phạm vi và điều kiện của [1]')==1
    assert len(sections['reasons'])==1 and 'SOFTWARE DISTINCT ACTION' in sections['reasons'][0]
    assert sections['canonical_claim_ids']==['software-view-a','software-view-b','software-view-c']
    assert len(sections['sources'])==1


def selected_hourly_fixture():
    """Software fixture only; no provider or scientific evaluation."""
    from app.schemas.hourly_weather import HourlyWeatherContextResponse
    clock=datetime.now(timezone.utc).replace(microsecond=0)
    end=clock.replace(minute=0,second=0)+timedelta(hours=2);start=end-timedelta(hours=1)
    point=dict(valid_time=end,precipitation_interval_start=start,precipitation_interval_end=end,
        et0_interval_start=start,et0_interval_end=end,radiation_interval_start=start,radiation_interval_end=end,
        temperature_c=25.4,precipitation_mm=3.4,relative_humidity_percent=85,cloud_cover_percent=80)
    hourly=HourlyWeatherContextResponse(status='available',provider='open_meteo',provider_url='https://open-meteo.com/',
        attribution='SOFTWARE FIXTURE ONLY',requested_latitude=14,requested_longitude=109,timezone='Asia/Ho_Chi_Minh',
        hours_requested=168,cache_status='cached',fetched_at=clock,expires_at=clock+timedelta(hours=3),
        points=[point],insights=[],missing_variables=[],limitations=[])
    request=ChatRequest(question='Khoảng này có mưa không?',rag_version='v2',weather_mode='open_meteo',
        latitude=14,longitude=109,weather_snapshot_at=clock,dashboard_window={'start':start,'end':end})
    return request,hourly,clock


def test_explicit_hourly_selection_never_calls_mos_and_keeps_window(reference_runtime,monkeypatch):
    _,_,engine,_=reference_runtime;request,hourly,_=selected_hourly_fixture();calls=[]
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda self,lat,lon,hours:(calls.append((lat,lon,hours)) or hourly,0))
    def forbidden(*args,**kwargs):raise AssertionError('Explicit hourly selection must not call MOS')
    monkeypatch.setattr(ChatService,'_timed_weather',forbidden)
    with Session(engine) as session:response=asyncio.run(ChatService(session).respond(request))
    assert calls==[(14,109,168)] and response.status=='answered', (response.answer,response.missing_information)
    assert response.hourly_weather.fetched_at==request.weather_snapshot_at and not response.weather.values
    assert response.time_start==request.dashboard_window.start and response.time_end==request.dashboard_window.end
    assert '3,4' in response.answer and response.research_weather is None


@pytest.mark.parametrize('days,maximum',[(15,384),(15,168),(2,72)])
def test_selected_hourly_fetches_requested_horizon_with_explicit_capacity(reference_runtime,monkeypatch,days,maximum):
    _,_,engine,_=reference_runtime;request,hourly,clock=selected_hourly_fixture();calls=[]
    end=clock.replace(minute=0,second=0)+timedelta(days=days)
    request=request.model_copy(update={'dashboard_window':request.dashboard_window.model_copy(update={'end':end})})
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda self,lat,lon,hours:(calls.append(hours) or hourly,0))
    def forbidden(*args,**kwargs):raise AssertionError('Hourly request must not substitute native model')
    monkeypatch.setattr(ChatService,'_timed_weather',forbidden)
    with Session(engine) as session:
        service=ChatService(session)
        service.settings=service.settings.model_copy(update={'hourly_weather_max_hours':maximum})
        response=asyncio.run(service.respond(request))
    needed=ChatService._hourly_hours_for_window(end,clock,maximum)
    assert calls==[max(min(168,maximum),needed or maximum)]
    assert response.time_end==end
    # The supplied software fixture still contains only one hour. Increasing
    # transport size must not manufacture coverage or change its input values.
    assert response.hourly_weather.points==hourly.points and not response.weather.values


def test_changed_hourly_snapshot_returns_refresh_instruction_without_wrong_weather(reference_runtime,monkeypatch):
    _,_,engine,_=reference_runtime;request,hourly,_=selected_hourly_fixture()
    hourly.fetched_at+=timedelta(seconds=1)
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *args:(hourly,0))
    with Session(engine) as session:response=asyncio.run(ChatService(session).respond(request))
    assert response.status=='needs_clarification' and 'thay đổi' in response.answer
    assert response.hourly_weather is None and not response.weather.values


@pytest.mark.parametrize('change',['location','expired','stale'])
def test_hourly_selection_rejects_wrong_location_and_unavailable_data(change):
    request,hourly,clock=selected_hourly_fixture()
    if change=='location':hourly.requested_latitude=13.5
    elif change=='expired':hourly.expires_at=clock-timedelta(seconds=1)
    else:hourly.status='stale'
    assert ChatService._selected_hourly_error(request,hourly,clock)


def test_hourly_snapshot_requires_explicit_source_and_timezone():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):ChatRequest(question='Mưa?',weather_mode='current',weather_snapshot_at='2026-11-28T00:00:00Z')
    with pytest.raises(ValidationError):ChatRequest(question='Mưa?',rag_version='v2',weather_mode='open_meteo',weather_snapshot_at='2026-11-28T00:00:00')


def operational_hourly_fixture():
    """Synthetic transport fixture only, never a forecast-quality cohort."""
    request,hourly,clock=selected_hourly_fixture()
    hourly.provider_payload_sha256='1'*64;hourly.snapshot_id='SOFTWARE_FIXTURE_ONLY'
    hourly.provider_request_url='https://api.open-meteo.com/v1/forecast'
    end=hourly.points[0];start=end.model_copy(deep=True)
    start.valid_time=end.precipitation_interval_start
    for key in ('precipitation','et0','radiation'):
        setattr(start,key+'_interval_end',start.valid_time)
        setattr(start,key+'_interval_start',start.valid_time-timedelta(hours=1))
    for p in [start,end]:
        p.wind_speed_m_s=2;p.wind_gust_m_s=3;p.shortwave_radiation_w_m2=100
        p.et0_mm=.1;p.vapour_pressure_deficit_kpa=.3
    hourly.points=[start,end]
    return request,hourly,clock


@pytest.mark.parametrize('question',[
    'Ngày mai có tưới nước được không?', 'Ngày mai có tưới phân được không?',
    'Ngày mai có phun thuốc được không?', 'Ngày mai có gieo trồng được không?',
    'Ngày mai có nên cấy không?', 'Ngày mai cần tiêu nước không?',
    'Ngày mai nên thu hoạch không?', 'Ngày mai cần che nắng không?'])
def test_hourly_primary_runtime_and_generator_share_one_source_across_work_families(reference_runtime,monkeypatch,question):
    from app.services.agronomy import reference_rag as rag
    from app.models import AdviceTrace
    _,_,engine,settings=reference_runtime;request,hourly,clock=operational_hourly_fixture()
    # Explicit "ngày mai" takes priority over a dashboard selection. Bind the
    # software forecast to tomorrow rather than quietly testing a past window.
    from app.services.chat.service import LOCAL_TZ
    left=(clock.astimezone(LOCAL_TZ)+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    shift=left-request.dashboard_window.start
    for p in hourly.points:
        for key in ('valid_time','precipitation_interval_start','precipitation_interval_end',
                    'et0_interval_start','et0_interval_end','radiation_interval_start','radiation_interval_end'):
            setattr(p,key,getattr(p,key)+shift)
    request.dashboard_window=request.dashboard_window.model_copy(update={'start':left,'end':left+timedelta(days=1)})
    request=request.model_copy(update=dict(question=question,weather_mode='current',weather_snapshot_at=None,
        crop='cai_xanh',crop_age_days=15,age_basis='DAS',production_system='upland'))
    monkeypatch.setattr(settings,'rag_reference_hourly_primary_enabled',True)
    monkeypatch.setattr(settings,'rag_reference_generation_enabled',True)
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *args:(hourly,0))
    monkeypatch.setattr(ChatService,'_timed_weather',lambda *args:(_ for _ in ()).throw(AssertionError('MOS forbidden')))
    monkeypatch.setattr(rag,'primary_retrieve',lambda request,settings,base_packet:{**base_packet,
        'primary_hybrid_trace':{'primary':True,'status':'SOFTWARE_FIXTURE_ONLY'}})
    seen=[]
    async def synthesis(request,response,**kwargs):
        c=rag.build_context(request,response);seen.append(c)
        assert c['weather_source_policy']['mode']=='hourly_primary'
        assert not response.weather.values and response.research_weather is None
        if 'phun thuốc' in question:
            assert 'gió tại mốc cuối khoảng thấp nhất' not in response.answer
            assert not response.advisory_sections['hourly_primary_spray_selection']['minimum_wind_optimisation']
        facts=[json.loads(e['text']) for e in c['evidence'] if e['kind']=='CHECKED_HOURLY_PRIMARY_FORECAST_SUMMARY']
        assert {f['metric'] for f in facts}=={'temperature','humidity','wind','gust','incoming_shortwave','reference_et0','vapour_pressure_deficit','rain'}
        assert not any(e['kind'].startswith('FORECAST_NATIVE') for e in c['evidence'])
        return response,{'status':'SOFTWARE_TRANSPORT_NOT_LLM','provider_called':False}
    monkeypatch.setattr(rag,'synthesize',synthesis)
    with Session(engine) as session:
        result=asyncio.run(ChatService(session).respond(request))
        assert seen and result.hourly_weather==hourly and '3,4 mm' in result.weather_narrative
        trace=session.scalar(select(AdviceTrace).where(AdviceTrace.conversation_id==result.conversation_id)).request_normalized['execution']
        assert trace['advice_weather_policy']=='hourly_primary'
        assert not trace['hourly_primary_binding']['native_weather_used']


@pytest.mark.parametrize('change',['future','no_expiry','no_provenance','wrong_location','stale'])
def test_hourly_primary_source_failure_never_falls_back_to_native_or_calls_generator(reference_runtime,monkeypatch,change):
    _,_,engine,settings=reference_runtime;request,hourly,_=operational_hourly_fixture()
    request=request.model_copy(update=dict(weather_mode='current',weather_snapshot_at=None))
    monkeypatch.setattr(settings,'rag_reference_hourly_primary_enabled',True)
    if change=='future':hourly.fetched_at+=timedelta(days=1)
    elif change=='no_expiry':hourly.expires_at=None
    elif change=='no_provenance':hourly.provider_payload_sha256=None
    elif change=='wrong_location':hourly.requested_latitude=12
    else:hourly.status='stale'
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *args:(hourly,0))
    monkeypatch.setattr(ChatService,'_timed_weather',lambda *args:(_ for _ in ()).throw(AssertionError('No fallback')))
    with Session(engine) as session:result=asyncio.run(ChatService(session).respond(request))
    assert result.outcome_code=='WEATHER_UNAVAILABLE' and not result.weather.values


@pytest.mark.parametrize('failure',['configuration','catalog','retrieval'])
def test_configured_work_rag_failure_never_publishes_catalog_only_advice(reference_runtime,monkeypatch,tmp_path,failure):
    from app.services.agronomy import reference_rag as rag,work_answer
    from app.services.chat.service import LOCAL_TZ
    _,_,engine,settings=reference_runtime;request,hourly,clock=operational_hourly_fixture()
    left=(clock.astimezone(LOCAL_TZ)+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    shift=left-request.dashboard_window.start
    for point in hourly.points:
        for key in ('valid_time','precipitation_interval_start','precipitation_interval_end',
                    'et0_interval_start','et0_interval_end','radiation_interval_start','radiation_interval_end'):
            setattr(point,key,getattr(point,key)+shift)
    request=request.model_copy(update=dict(question='Ngày mai có cần tưới nước không?',weather_mode='current',
        weather_snapshot_at=None,dashboard_window=None,crop='cai_xanh',production_system='upland'))
    monkeypatch.setattr(settings,'rag_reference_hourly_primary_enabled',True)
    monkeypatch.setattr(settings,'rag_work_answer_enabled',True)
    monkeypatch.setattr(settings,'rag_work_evidence_index_path',None if failure=='configuration' else tmp_path/'missing-work-index')
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *args:(hourly,0))
    monkeypatch.setattr(rag,'primary_retrieve',lambda request,settings,base_packet:{**base_packet,
        'primary_hybrid_trace':{'primary':True,'status':'SOFTWARE_FIXTURE_ONLY'}})
    def broken(*args,**kwargs):raise ValueError('SOFTWARE_SOURCE_FAILURE')
    monkeypatch.setattr(work_answer,'load_catalog',broken if failure=='catalog' else lambda *a,**k:{'rows':[]})
    monkeypatch.setattr(work_answer,'compile_work_answer',lambda *a,**k:{'selections':[]})
    monkeypatch.setattr(rag,'retrieve_operational_work',broken)
    monkeypatch.setattr(work_answer,'arrange_work_answer',lambda *a,**k:pytest.fail('Failed retrieval must not call generation'))
    with Session(engine) as session:
        result=asyncio.run(ChatService(session).respond(request))
        assert result.status=='unavailable' and 'truy xuất' in result.answer
        assert session.scalar(select(Message)) is None


def test_operational_hourly_acquisition_after_request_is_not_backdated_or_treated_as_historical():
    from app.services.agronomy.work_decision import operational_hourly_work_context
    request,hourly,clock=operational_hourly_fixture();before=clock-timedelta(seconds=1)
    packet=operational_hourly_work_context(request,hourly,request_reference=before,evaluated_at=clock,
        start=request.dashboard_window.start,end=request.dashboard_window.end)
    assert packet['request_reference']!=packet['fetched_at']
    assert packet['exact_requested_rain_coverage'] and not packet['native_weather_used']
    with pytest.raises(ValueError,match='HOURLY_RUNTIME_NOT_ADMITTED'):
        operational_hourly_work_context(request,hourly,request_reference=before,evaluated_at=before,
            start=request.dashboard_window.start,end=request.dashboard_window.end)


@pytest.fixture
def reference_runtime(tmp_path,monkeypatch):
    corpus=tmp_path/'canonical';views=tmp_path/'views';corpus.mkdir();views.mkdir()
    facts=[];evidence=[];versions=[];growth=[];care=[]
    for crop in ('cai_xanh','xa_lach','rau_muong','ngo','cai_cuc'):
        for suffix,kind,text in [('temp','temperature','Nguồn thử nghiệm nêu 20–25 °C cho cây.'),
                                 ('water','watering','Theo nguồn thử nghiệm: kiểm tra cây trước khi tưới.')]:
            eid=crop+'-'+suffix;vid='v-'+eid;sid='s-'+eid;fid='f-'+eid
            facts.append(dict(fact_id=fid,evidence_id=eid,crop_id=crop,source_version_id=vid,review_status='SOURCE_REVIEWED'))
            evidence.append(dict(evidence_id=eid,source_version_id=vid,source_id=sid,statement=text))
            versions.append(dict(source_version_id=vid,source_id=sid))
            row=dict(view_row_id=eid,crop_id=crop,source_id=sid,source_version_id=vid,evidence_id=eid,
                fact_ids=[fid],source_statement=text,source_title='Nguồn fixture',source_url='https://example.test/'+eid,
                source_locator_json='{"page":1}',production_system='upland',system_applicability='UPLAND_EXPLICIT',
                growth_stage='GENERAL',cultivar=None,age_basis=None,age_min_days=None,age_max_days=None,
                review_status='SOURCE_REVIEWED',conflict_note=None,rights_status='REVIEW_REQUIRED',
                runtime_eligible=False,context_json='{}')
            if kind=='temperature':
                growth.append(row|dict(condition_group=kind,variable='air_temperature',
                    value_text=text,reported_value_json='{"min":20,"max":25,"unit":"degC"}',
                    interpretation='SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD',knowledge_type='ENVIRONMENT_REFERENCE'))
            else:
                care.append(row|dict(care_group=kind,practice_type='WATERING_CHECK',action=text,
                    canonical_fact_context_json='{}',preconditions_json='["Quan sát cây"]',
                    restrictions_json='["Không suy ra lượng nước từ mưa"]',interpretation='SOURCE_CARE_GUIDANCE_NOT_AUTOMATIC_RUNTIME_ACTION'))
    for name,rows in [('facts',facts),('evidence',evidence),('source_versions',versions)]:
        pq.write_table(pa.Table.from_pylist(rows),corpus/(name+'.parquet'))
    (corpus/'corpus_manifest.json').write_text('{}')
    for name,rows in [('crop_growth_conditions',growth),('crop_care_practices',care)]:
        pq.write_table(pa.Table.from_pylist(rows),views/(name+'.parquet'))
    receipt={'kind':'REGENERABLE_DERIVED_VIEWS_NOT_CORPUS','canonical_manifest_sha256':digest(corpus/'corpus_manifest.json'),
        'input_parquet_sha256':{p.name:digest(p) for p in corpus.glob('*.parquet')},
        'outputs_sha256':{p.name:digest(p) for p in views.glob('*.parquet')}}
    (views/'view_receipt.json').write_text(json.dumps(receipt))
    settings=get_settings()
    for key,value in dict(rag_v2_enabled=True,rag_canonical_reference_enabled=True,rag_canonical_hybrid_enabled=False,
        rag_canonical_corpus_path=corpus,rag_canonical_views_path=views,gemini_api_key=None).items():
        monkeypatch.setattr(settings,key,value)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield corpus,views,engine,settings
    _load.cache_clear();engine.dispose()


def test_chat_general_questions_answer_all_five_without_age_location_or_models(reference_runtime,monkeypatch):
    corpus,views,engine,_=reference_runtime
    monkeypatch.setattr(ChatService,'_timed_weather',lambda *a:pytest.fail('No forecast required for general source information'))
    with Session(engine) as session:
        for crop in ('cai_xanh','xa_lach','rau_muong','ngo','cai_cuc'):
            result=asyncio.run(ChatService(session).respond(ChatRequest(question='Nhiệt độ thích hợp?',crop=crop,rag_version='v2')))
            assert result.status=='answered' and '20–25' in result.answer
            assert result.sources and result.trace_id
            assert not result.agronomic_advisory['runtime_eligible']
            assert result.agronomic_advisory['canonical_retrieval']['claims'][0]['fact_ids']==['f-'+crop+'-temp']
            trace=session.get(AdviceTrace,result.trace_id)
            assert trace.request_normalized['response_snapshot']['answer']==result.answer
            saved=session.scalar(select(Message).where(Message.conversation_id==result.conversation_id,Message.role=='assistant'))
            assert saved.content==result.answer


def test_care_and_partial_weather_answer_preserve_preconditions(reference_runtime):
    _,_,engine,_=reference_runtime
    with Session(engine) as session:
        result=asyncio.run(ChatService(session).respond(ChatRequest(question='Ngày mai có nên tưới?',crop='ngo',rag_version='v2')))
        assert result.status=='answered' and 'kiểm tra cây' in result.answer
        assert 'Quan sát cây' in result.answer and 'Không suy ra lượng nước' in result.answer
        assert result.missing_information and 'Vị trí' in result.missing_information[0]
        assert not result.agronomic_advisory['selected_care_actions']


@pytest.mark.parametrize('crop',('cai_xanh','xa_lach','rau_muong','ngo','cai_cuc'))
@pytest.mark.parametrize('intent',('WATER','FERTILIZATION'))
def test_care_followups_collect_only_missing_context_and_refresh_weather(reference_runtime,monkeypatch,crop,intent):
    _,_,engine,_=reference_runtime
    calls=[]
    def weather(_self,lat,lon,start,end):
        calls.append((lat,lon,start,end))
        return WeatherContextResponse(status='missing',source='SYNTHETIC_TEST_ONLY',
            requested_start=start,requested_end=end),0
    monkeypatch.setattr(ChatService,'_timed_weather',weather)
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *a:(None,0))
    water=intent=='WATER'
    first=ChatRequest(question='Ngày mai tưới bao nhiêu lít?' if water else 'Ngày mai bón phân lúc mấy giờ, hoãn 6 giờ được không?',
        crop=crop,production_system='upland',rag_version='v2',
        **({} if water else dict(crop_age_days=12,age_basis='DAS',latitude=14.25,longitude=109.0)))
    with Session(engine) as session:
        a=asyncio.run(ChatService(session).respond(first))
        initial=a.agronomic_advisory['care_context']
        assert a.follow_up_question and initial['intents']==[intent]
        assert initial['pending_fields']==(['location','crop_age','planting_method','irrigation_method','irrigated_area'] if water
            else ['planting_method','fertilization_history','harvest_plan'])
        a_trace=session.get(AdviceTrace,a.trace_id).request_normalized
        reply='Tọa độ: 14.25,109.0; tôi gieo trực tiếp 12 ngày' if water else (
            'Tôi gieo trực tiếp; lần bón trước dùng NPK 3 ngày trước; còn 10 ngày nữa thu hoạch')
        b=asyncio.run(ChatService(session).respond(ChatRequest(question=reply,conversation_id=a.conversation_id,rag_version='v2')))
        state=b.agronomic_advisory['care_context']
        normalized=session.get(AdviceTrace,b.trace_id).request_normalized
        assert (normalized['crop_age_days'],normalized['age_basis'],normalized['planting_method'])==(12,'DAS','direct_sowing')
        assert normalized['field_observations'] is None
        assert normalized['resolved_time_window']==a_trace['resolved_time_window']
        assert state['pending_fields']==(['irrigation_method','irrigated_area'] if water else [])
        assert bool(b.follow_up_question)==water
        if not water:
            assert '3 ngày trước' not in normalized['execution']['resolved_question']
            assert state['reports']['harvest_plan']['text']=='còn 10 ngày nữa thu hoạch'
        last='Diện tích 20 m2; tưới nhỏ giọt' if water else 'Còn chiều mai thì sao?'
        c=asyncio.run(ChatService(session).respond(ChatRequest(question=last,conversation_id=a.conversation_id,rag_version='v2')))
        state=c.agronomic_advisory['care_context']
        assert not c.follow_up_question and not state['pending_fields']
        assert set(state['reports'])==({'irrigated_area','irrigation_method'} if water else {'fertilization_history','harvest_plan'})
        assert state['goal']['amount' if water else 'timing']
        assert len(calls)==(2 if water else 3)  # A new Weather service call on every located forecast turn.
        assert all(row[:2]==(14.25,109.0) for row in calls)
        if water:assert calls[0][2:]==calls[1][2:]
        assert 'ghi chú hội thoại' in c.answer and 'chưa phải thông tin đã xác minh' in c.answer
        assert not c.agronomic_advisory['runtime_eligible'] and not c.agronomic_advisory['selected_care_actions']
        assert all(not report['runtime_eligible'] for report in state['reports'].values())
        snapshot=session.get(AdviceTrace,c.trace_id).request_normalized
        assert snapshot['execution']['care_dialogue']==state
        assert snapshot['response_snapshot']['agronomic_advisory']['care_context']==state
        assert snapshot['field_observations'] is None


def test_source_tamper_and_cache_invalidation_fail_closed(reference_runtime):
    corpus,views,_,_=reference_runtime
    reader=CanonicalReferenceRetriever(corpus,views)
    req=ChatRequest(question='Nhiệt độ?',crop='cai_xanh')
    assert reader.search(req)['claims']
    rows=pq.read_table(views/'crop_growth_conditions.parquet').to_pylist()
    rows[0]['source_statement']='Invented 80C optimum'
    pq.write_table(pa.Table.from_pylist(rows),views/'crop_growth_conditions.parquet')
    with pytest.raises(ValueError,match='checksum changed'):reader.search(req)


@pytest.fixture
def stage_reference_runtime(reference_runtime):
    """Synthetic linkage fixture; its ages/stages are software inputs, not gold."""
    corpus,views,engine,settings=reference_runtime
    tables={name:pq.read_table(corpus/(name+'.parquet')).to_pylist() for name in ('facts','evidence','source_versions')}
    payload=dict(production_goal='leaf',limitations='SOFTWARE FIXTURE: stage reference is not an instruction.',
        normalized_observation=dict(stage_estimate_code='SEEDLING',
        age_basis='DAS',age_min_days=10,age_max_days=12,stage_interval=False))
    tables['facts'].append(dict(fact_id='stage-fixture',evidence_id='stage-evidence',source_version_id='stage-version',
        crop_id='cai_xanh',production_system='upland',fact_type='leaf_age_reference',
        review_status='SOURCE_REVIEWED',definition_json=json.dumps(payload)))
    tables['evidence'].append(dict(evidence_id='stage-evidence',source_version_id='stage-version',source_id='stage-source',
        crop_id='cai_xanh',statement='SOFTWARE FIXTURE: source observation at 10–12 DAS.',locator_json='{"section":"Fixture stage"}'))
    tables['source_versions'].append(dict(source_version_id='stage-version',source_id='stage-source',binary_sha256='a'*64,
        asset_path='fixture.html',rights_status='FIXTURE_ONLY'))
    growth=pq.read_table(views/'crop_growth_conditions.parquet').to_pylist()
    care=pq.read_table(views/'crop_care_practices.parquet').to_pylist()
    template=next(r for r in care if r['crop_id']=='cai_xanh')
    care.append(template|dict(view_row_id='stage-care-view',evidence_id='care-evidence',source_id='care-source',
        source_version_id='care-version',fact_ids=['care-fixture'],growth_stage='SEEDLING',source_title='Independent fixture care',
        source_url='https://example.test/care',source_statement='SOFTWARE FIXTURE: observe seedlings before watering.',
        action='SOFTWARE FIXTURE: observe seedlings before watering.'))
    tables['facts'].append(dict(fact_id='care-fixture',evidence_id='care-evidence',source_version_id='care-version',
        crop_id='cai_xanh',production_system='upland',fact_type='care_reference',review_status='SOURCE_REVIEWED',definition_json='{}'))
    tables['evidence'].append(dict(evidence_id='care-evidence',source_version_id='care-version',source_id='care-source',
        statement=care[-1]['source_statement']))
    tables['source_versions'].append(dict(source_version_id='care-version',source_id='care-source'))
    tables['sources']=[dict(source_id='stage-source',title='Stage fixture',canonical_urls=['https://example.test/stage'])]
    def save():
        for name,rows in tables.items():
            keys=set().union(*(r.keys() for r in rows))
            pq.write_table(pa.Table.from_pylist([{k:r.get(k) for k in keys} for r in rows]),corpus/(name+'.parquet'))
        for name,rows in [('crop_growth_conditions',growth),('crop_care_practices',care)]:
            pq.write_table(pa.Table.from_pylist(rows),views/(name+'.parquet'))
        (corpus/'corpus_manifest.json').write_text(json.dumps(dict(files={p.name:dict(sha256=digest(p)) for p in corpus.glob('*.parquet')})))
        receipt=json.loads((views/'view_receipt.json').read_text())
        receipt.update(canonical_manifest_sha256=digest(corpus/'corpus_manifest.json'),
            input_parquet_sha256={p.name:digest(p) for p in corpus.glob('*.parquet')},
            outputs_sha256={p.name:digest(p) for p in views.glob('*.parquet')})
        (views/'view_receipt.json').write_text(json.dumps(receipt))
    save()
    return corpus,views,tables,care,save


def test_age_stage_context_retrieves_other_source_without_age_as_conditional_reference(stage_reference_runtime):
    corpus,views,_,_,_=stage_reference_runtime
    request=ChatRequest(question='Tưới thế nào?',crop='cai_xanh',crop_age_days=12,age_basis='DAS',production_system='upland',production_goal='leaf')
    packet=CanonicalReferenceRetriever(corpus,views).search(request)
    assert request.growth_stage is None
    assert packet['effective_stage']=='SEEDLING' and packet['requested_stage'] is None
    assert packet['stage_context']['resolution_status']=='STAGE_ESTIMATED'
    assert packet['stage_context']['age_interval'] is None
    assert 'SOFTWARE FIXTURE: stage reference is not an instruction.' in packet['stage_context']['uncertainty']
    target=next(c for c in packet['claims'] if c['view_row_id']=='stage-care-view')
    assert target['age_basis'] is None
    assert target['stage_linkage']['relation']=='STAGE_LABEL_REFERENCE_ONLY'
    assert target['stage_linkage']['reviewed_cross_source_equivalence'] is False
    sections=reference_sections(packet,request)
    assert validate_reference_sections(packet,sections)[0]
    assert 'ước tính' in sections['main_answer']
    assert 'chưa xác nhận tương đương' in str(sections)
    assert any('stage-fixture' in s['fact_ids'] for s in sections['sources'])
    assert any('care-fixture' in s['fact_ids'] for s in sections['sources'])
    assert not packet['runtime_eligible']


@pytest.mark.parametrize('basis,age',[('DAT',12),('DAC',12),('DAS',15)])
def test_unresolved_age_keeps_general_care_without_converting_origins(stage_reference_runtime,basis,age):
    corpus,views,_,_,_=stage_reference_runtime
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Tưới thế nào?',crop='cai_xanh',
        crop_age_days=age,age_basis=basis,production_system='upland',production_goal='leaf'))
    assert packet['effective_stage'] is None
    assert not packet['stage_context']['applied_to_retrieval']
    assert packet['claims'] and all(c['growth_stage']=='GENERAL' for c in packet['claims'])
    assert not reference_sections(packet,SimpleNamespace(crop='cai_xanh')).get('stage_context_note')


@pytest.mark.parametrize('update,reason',[
    ({'canonical_fact_context_json':'{"planting_method":"transplant"}'},'STAGE_PLANTING_METHOD'),
    ({'age_basis':'DAS','age_min_days':20,'age_max_days':25},'STAGE_SOURCE_AGE_WINDOW'),
    ({'source_statement':'SOFTWARE FIXTURE: newly planted seedlings'},'STAGE_EVENT_NOT_ESTABLISHED'),
    ({'cultivar':'fixture-cultivar'},'STAGE_CULTIVAR_UNCONFIRMED'),
    ({'canonical_fact_context_json':'{"variety":"fixture-cultivar"}'},'STAGE_CULTIVAR_UNCONFIRMED'),
    ({'growth_stage':'LEAF_DEVELOPMENT'},'STAGE'),
])
def test_inferred_stage_does_not_grant_other_scope_or_equivalence(stage_reference_runtime,update,reason):
    from app.services.agronomy.canonical_reference import scope_rejection
    _,_,_,care,_=stage_reference_runtime
    request=ChatRequest(question='Tưới thế nào?',crop='cai_xanh',crop_age_days=12,age_basis='DAS',production_system='upland')
    assert scope_rejection(care[-1]|update,request,['WATER'],stage_context=dict(applied_to_retrieval=True,stage_code='SEEDLING'))==reason


@pytest.mark.parametrize('question,allowed',[
    ('Tôi vừa cấy rau, cần che nắng thế nào?',True),
    ('Tôi vừa cấy rau, có cần che nắng không?',True),
    ('Nếu cây mới trồng thì che nắng ra sao?',True),
    ('Tôi vừa mới trồng cây con, che nắng thế nào?',True),
    ('Cây con 12 ngày sau gieo cần che nắng không?',False),
    ('Tôi chưa cấy, cây mới trồng thì sao?',False),
    ('Tôi không cấy, cây mới trồng thì che sao?',False),
    ('Tôi định cấy, cần che nắng không?',False),
    ('Cây không phải cây mới trồng, che thế nào?',False),
])
def test_recent_planting_is_reference_context_not_a_stage_from_age(question,allowed):
    from app.services.agronomy.canonical_reference import scope_rejection,recent_planting_mentioned
    row=dict(crop_id='cai_xanh',care_group='shading',practice_type='shading',growth_stage='SEEDLING',
        action='Dùng lưới che nắng cho cây mới trồng trong ngày nắng nóng.',production_system='upland',
        source_statement='Dùng lưới che nắng cho cây mới trồng trong ngày nắng nóng.')
    request=ChatRequest(question=question,crop='cai_xanh',production_system='upland',production_goal='leaf')
    assert recent_planting_mentioned(question) is allowed
    assert scope_rejection(row,request,['LIGHT'])==(None if allowed else 'STAGE_EVENT_NOT_ESTABLISHED')
    assert request.growth_stage is None and request.field_observations is None


@pytest.mark.parametrize('question,expected',[
    ('Cây con bị sâu bệnh, phải làm gì?','NURSERY_SELECTION_IS_NOT_DIAGNOSIS'),
    ('Cây con bị sâu, chọn thuốc nào?','NURSERY_SELECTION_IS_NOT_DIAGNOSIS'),
    ('Chọn cây con sạch sâu bệnh trước khi đem trồng thế nào?',None),
])
def test_nursery_selection_does_not_answer_current_disease(question,expected):
    from app.services.agronomy.canonical_reference import scope_rejection
    row=dict(crop_id='xa_lach',care_group='pest_disease',practice_type='ipm',growth_stage='SEEDLING',
        source_statement='Cây con phải sinh trưởng, phát triển tốt, không bị sâu, bệnh gây hại.',
        action='Cây con phải sinh trưởng, phát triển tốt, không bị sâu, bệnh gây hại.',production_system='fieldnurserytransplants')
    request=ChatRequest(question=question,crop='xa_lach',growth_stage='SEEDLING',production_system='upland')
    assert scope_rejection(row,request,['PEST'])==expected


def test_stage_source_binding_is_checked_even_when_not_a_care_view(stage_reference_runtime):
    corpus,views,tables,_,save=stage_reference_runtime
    stage=next(r for r in tables['evidence'] if r['evidence_id']=='stage-evidence')
    stage['source_id']='wrong-source';save()
    with pytest.raises(ValueError,match='Stage fact/evidence/source binding'):
        CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Tưới thế nào?',crop='cai_xanh',crop_age_days=12,age_basis='DAS'))


def test_stage_note_and_citation_survive_chat_formatter(stage_reference_runtime,monkeypatch):
    corpus,views,_,_,_=stage_reference_runtime
    request=ChatRequest(question='Tưới thế nào?',crop='cai_xanh',crop_age_days=12,age_basis='DAS',production_system='upland',production_goal='leaf')
    packet=CanonicalReferenceRetriever(corpus,views).search(request)
    def formatter(sections,*args):return dict(sections,main_answer='SOFTWARE FIXTURE: formatter answer.')
    monkeypatch.setattr('app.services.agronomy.farmer_answer.farmer_sections',formatter)
    response=ChatService(None).evaluate_canonical_context(request,weather=WeatherContextResponse(status='missing',limitations=[]),
        hourly=None,reference_time=datetime(2026,12,5,tzinfo=timezone.utc),reference_packet=packet)
    assert 'ước tính' in response.answer and 'formatter answer' in response.answer
    assert any('stage-fixture' in s.chunk_ids for s in response.sources)
    assert response.agronomic_advisory['selected_care_actions']==[]
    assert not response.agronomic_advisory['runtime_eligible']


def test_stage_context_supports_morphology_without_inventing_age(stage_reference_runtime):
    corpus,views,tables,_,save=stage_reference_runtime
    fact=next(r for r in tables['facts'] if r['fact_id']=='stage-fixture')
    payload=json.loads(fact['definition_json'])
    payload['morphological_stage_definitions']=[dict(stage_code='SEEDLING',criteria=[dict(metric='TRUE_LEAF_COUNT',min=2,max=2)])]
    fact['definition_json']=json.dumps(payload);save()
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Tưới thế nào?',crop='cai_xanh',
        observed_true_leaves=2,production_system='upland',production_goal='leaf'))
    assert packet['stage_context']['resolution_status']=='STAGE_CONFIRMED'
    assert packet['stage_context']['age_days'] is None
    note=reference_sections(packet,SimpleNamespace(crop='cai_xanh'))['stage_context_note']
    assert 'hình thái' in note and 'ngày' not in note


def test_unverified_source_conditions_do_not_enable_stage_routing(stage_reference_runtime):
    corpus,views,tables,_,save=stage_reference_runtime
    fact=next(r for r in tables['facts'] if r['fact_id']=='stage-fixture')
    payload=json.loads(fact['definition_json']);payload['normalized_observation']['conditions_verified']=False
    fact['definition_json']=json.dumps(payload);save()
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Tưới thế nào?',crop='cai_xanh',
        crop_age_days=12,age_basis='DAS',production_system='upland',production_goal='leaf'))
    assert not packet['stage_context']['applied_to_retrieval'] and packet['effective_stage'] is None
    assert all(c['growth_stage']=='GENERAL' for c in packet['claims'])


def test_planting_method_choice_does_not_become_a_confirmed_seedling(stage_reference_runtime):
    corpus,views,_,_,_=stage_reference_runtime
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Nên gieo hay trồng cây con?',crop='cai_xanh',
        crop_age_days=12,age_basis='DAS',production_system='upland',production_goal='leaf'))
    assert packet['effective_stage'] is None and not packet['stage_context']['applied_to_retrieval']


def test_different_engine_stage_is_disclosed_without_overwriting_engine(stage_reference_runtime,monkeypatch):
    corpus,views,_,_,_=stage_reference_runtime
    engine=dict(growth_stage=dict(stage_code='VEGETATIVE_GROWTH',resolution_status='STAGE_CONFIRMED'),selected_care_actions=[])
    monkeypatch.setattr('app.services.chat.service.AgronomicDecisionEngine.evaluate',lambda *a,**kw:deepcopy(engine))
    request=ChatRequest(question='Ngày mai tưới thế nào?',crop='cai_xanh',crop_age_days=12,age_basis='DAS',
        production_system='upland',production_goal='leaf',latitude=14,longitude=109)
    packet=CanonicalReferenceRetriever(corpus,views).search(request)
    response=ChatService(None).evaluate_canonical_context(request,weather=WeatherContextResponse(status='missing',limitations=[]),
        hourly=None,reference_time=datetime(2026,12,5,tzinfo=timezone.utc),reference_packet=packet)
    assert response.agronomic_advisory['decision_engine']==engine
    assert response.advisory_sections['stage_context_consistency']['status']=='REVIEW_REQUIRED_DIFFERENT_STAGE_LABELS'
    assert 'nhãn giai đoạn khác nhau' in response.answer


@pytest.mark.parametrize('same_evidence',[True,False])
def test_stage_alias_merge_keeps_citation_numbers_and_distinct_evidence(stage_reference_runtime,monkeypatch,same_evidence):
    corpus,views,tables,_,save=stage_reference_runtime
    next(r for r in tables['facts'] if r['fact_id']=='stage-fixture')['aliases']=['legacy-stage-fact']
    next(r for r in tables['evidence'] if r['evidence_id']=='stage-evidence')['aliases']=['legacy-stage-evidence']
    next(r for r in tables['source_versions'] if r['source_version_id']=='stage-version')['legacy_version_ids']=['legacy-stage-version']
    tables['sources'][0]['aliases']=['legacy-stage-source'];save()
    engine=dict(selected_care_actions=[],evidence=[dict(source_id='legacy-stage-source',
        source_version_id='legacy-stage-version',evidence_id='legacy-stage-evidence' if same_evidence else 'different-evidence',
        fact_ids=['legacy-stage-fact'],title='Stage fixture',source_url='https://example.test/stage',
        locator={'section':'Fixture stage'},page_or_section='Fixture stage')])
    monkeypatch.setattr('app.services.chat.service.AgronomicDecisionEngine.evaluate',lambda *a,**kw:deepcopy(engine))
    def engine_sections(*args):return dict(main_answer='SOFTWARE FIXTURE: engine [1].',reasons=['SOFTWARE FIXTURE: reason [1].'],
        steps=['SOFTWARE FIXTURE: step [1].'],conditional_references=['SOFTWARE FIXTURE: condition [1].'],sources=deepcopy(engine['evidence']))
    monkeypatch.setattr('app.services.chat.service.advisory_sections',engine_sections)
    monkeypatch.setattr('app.services.agronomy.farmer_answer.farmer_sections',lambda sections,*a:sections)
    request=ChatRequest(question='Ngày mai tưới thế nào?',crop='cai_xanh',crop_age_days=12,age_basis='DAS',
        production_system='upland',production_goal='leaf',latitude=14,longitude=109)
    packet=CanonicalReferenceRetriever(corpus,views).search(request)
    before=reference_sections(packet,request)
    stage_number=next(i+1 for i,s in enumerate(before['sources']) if s['evidence_id']=='stage-evidence')
    response=ChatService(None).evaluate_canonical_context(request,weather=WeatherContextResponse(status='missing',limitations=[]),
        hourly=None,reference_time=datetime(2026,12,5,tzinfo=timezone.utc),reference_packet=packet)
    expected_number=stage_number if same_evidence else len(before['sources'])+1
    assert f'engine [{expected_number}]' in response.answer
    assert f'reason [{expected_number}]' in str(response.advisory_sections['reasons'])
    assert f'condition [{expected_number}]' in str(response.advisory_sections['conditional_references'])
    assert len(response.sources)==len(before['sources'])+(not same_evidence)
    assert response.agronomic_advisory['decision_engine']==engine


@pytest.mark.parametrize('text',['Samples were placed in an oven at 80 C to determine dry weights.',
                                'Sấy mẫu ở 80°C để xác định khối lượng khô.',
                                'Gas exchange measured with a block temperature held at 25 C.',
                                'The air flow rate was held constant at 500 units.'])
def test_lab_temperature_is_never_a_growth_guideline(text):
    assert purpose(text)=='LAB_PROTOCOL'


def test_research_system_age_goal_and_topic_scope(reference_runtime):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    r=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Nhiệt độ?',crop='cai_xanh'))['claims'][0]
    req=ChatRequest(question='Nhiệt độ?',crop='cai_xanh',production_system='upland')
    for update in [dict(crop_id='ngo'),dict(production_system='hydroponic'),
                   dict(interpretation='EXPERIMENTAL_CONDITION_NOT_OPTIMUM'),
                   dict(condition_group='temperature',variable='soil_temperature'),
                   dict(context_json='{"production_goal":"seed"}'),
                   dict(value_text='Oven at 80C for dry weights')]:
        assert scope_rejection(r|update,req,['TEMPERATURE'])
    age=req.model_copy(update={'age_basis':'DAS','growth_stage':'HARVEST'})
    assert scope_rejection(r|{'age_basis':'DAT','growth_stage':'HARVEST'},age,['HARVEST'])=='AGE_BASIS'


@pytest.mark.parametrize('question,intent',[
    ('Cải xanh cần che nắng thế nào?','LIGHT'),
    ('Cải xanh tưới thế nào?','WATER'),
    ('Cải xanh thu hoạch thế nào?','HARVEST'),
])
@pytest.mark.parametrize('metadata',[
    {'variable':'sprout_house_illuminance_reference'},
    {'variable':'shading','context_json':'{"variable":"sprout_house_illuminance_reference"}'},
    {'variable':'shading','context_json':'{"production_goal":"microgreen"}'},
])
def test_sprout_conditions_do_not_answer_leaf_crop_care(reference_runtime,question,intent,metadata):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    base=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Nhiệt độ?',crop='cai_xanh'))['claims'][0]
    row=base|{'condition_group':'light_radiation','value_text':'Tiến hành trong nhà có mái che, kín gió, cường độ ánh sáng nhẹ khoảng 2000 - 2500 Lux.',
        'production_system':'Vietnam teaching reference; covered/open/sprout modes','context_json':'{}'}|metadata
    request=ChatRequest(question=question,crop='cai_xanh',production_system='upland')
    assert scope_rejection(row,request,[intent])=='SPROUT_IS_NOT_LEAF_CROP'
    explicit=request.model_copy(update={'question':'Cải xanh rau mầm cần ánh sáng thế nào?'})
    assert scope_rejection(row,explicit,['LIGHT']) is None
    ordinary=row|{'variable':'air_light_reference','context_json':'{}'}
    assert scope_rejection(ordinary,request,['LIGHT']) is None


def test_renderer_rejects_missing_or_changed_canonical_citations(reference_runtime):
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Nhiệt độ?',crop='cai_xanh')
    packet=CanonicalReferenceRetriever(corpus,views).search(req)
    sections=reference_sections(packet,req)
    assert validate_reference_sections(packet,sections)[0]
    corrupted=deepcopy(sections);corrupted['main_answer']='80 C'
    assert not validate_reference_sections(packet,corrupted)[0]


def test_harvest_conditions_stay_with_their_own_source_without_merging_age_origins(reference_runtime):
    corpus,views,_,_=reference_runtime
    request=ChatRequest(question='Cải xanh thu hoạch thế nào?',crop='cai_xanh')
    template=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question='Nhiệt độ?',crop='cai_xanh'))
    first=deepcopy(template['claims'][0]);second=deepcopy(first)
    first.update(source_statement='Thu sau trồng 30 ngày.',value_text='Thu sau trồng 30 ngày.',
        action='Thu sau trồng 30 ngày.',age_basis=None,context_json=json.dumps({'limitations':'ONLY_SOURCE_A'}),
        preconditions_json='[]',restrictions_json='[]')
    second.update(evidence_id='separate-evidence',view_row_id='separate-claim',
        source_statement='Thu sau 40 ngày từ gieo.',value_text='Thu sau 40 ngày từ gieo.',
        action='Thu sau 40 ngày từ gieo.',age_basis='DAS',context_json=json.dumps({'limitations':'ONLY_SOURCE_B'}),
        preconditions_json='[]',restrictions_json='[]')
    packet={**template,'question':request.question,'topics':['HARVEST'],'claims':[first,second]}
    original=deepcopy(packet);sections=reference_sections(packet,request)
    assert 'ONLY_SOURCE_A' in sections['main_answer'] and 'ONLY_SOURCE_B' not in sections['main_answer']
    assert 'ONLY_SOURCE_B' in sections['reasons'][0] and 'ONLY_SOURCE_A' not in sections['reasons'][0]
    assert 'chưa xác định rõ tính từ gieo hay từ trồng/cấy' in sections['main_answer']
    assert 'Phạm vi và điều kiện của [1]' in sections['main_answer']
    assert 'Phạm vi và điều kiện của [2]' in sections['reasons'][0]
    assert sections['sources'][0]['source_excerpt']==first['source_statement']
    assert packet==original and validate_reference_sections(packet,sections)[0]


def test_reference_metadata_translates_only_reviewed_text_and_preserves_original(reference_runtime):
    from app.services.agronomy.canonical_reference import reference_note
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Nhiệt độ?',crop='cai_xanh')
    packet=CanonicalReferenceRetriever(corpus,views).search(req)
    original='Source observation only; cultivar and local transfer require review; not a stage interval.'
    packet['claims'][0]['context_json']=json.dumps({'limitations':original})
    sections=reference_sections(packet,req)
    assert 'không phải khoảng tuổi' in ' '.join(sections['notes'])
    assert original in packet['claims'][0]['context_json']
    assert validate_reference_sections(packet,sections)[0]
    unknown='Only irrigate after reviewer confirms this new condition: 4 hours.'
    assert reference_note(unknown)==unknown
    assert reference_note('Confirm upland leaf/tender-shoot water spinach and actual field conditions.').startswith('Xác nhận rau muống trồng cạn')


def test_known_review_metadata_leaves_prose_but_conditions_and_original_remain(reference_runtime):
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Tưới như thế nào?',crop='cai_xanh')
    packet=CanonicalReferenceRetriever(corpus,views).search(req)
    audit='Review agronomic transfer and reuse rights before publication; no dosage implied.'
    packet['claims'][0]['canonical_fact_context_json']=json.dumps({'limitations':audit})
    packet['claims'][0]['context_json']=json.dumps({'limitations':audit})
    sections=reference_sections(packet,req)
    assert any(n['text']==audit for n in sections['source_review_notes'])
    assert 'Quan sát cây' in sections['main_answer']
    assert 'Không suy ra lượng nước' in sections['main_answer']
    assert 'Phạm vi và điều kiện của [1]' in sections['main_answer']
    assert validate_reference_sections(packet,sections)[0]
    changed=deepcopy(sections)
    changed['main_answer']=changed['main_answer'].replace('Không suy ra lượng nước','')
    assert not validate_reference_sections(packet,changed)[0]


def test_fertilizer_only_review_summary_keeps_material_restrictions_and_full_trace():
    from app.services.agronomy.canonical_reference import reference_note
    path=Path(__file__).resolve().parents[1]/'reports/development/20261204_baseline02/judge_packets.jsonl'
    if not path.exists():pytest.skip('Frozen development packets unavailable')
    packet=next(json.loads(line)['reference_packet'] for line in path.read_text(encoding='utf-8').splitlines()
                if json.loads(line)['case_id']=='xa_lach-06')
    original=deepcopy(packet)
    sections=reference_sections(packet,SimpleNamespace(crop='xa_lach'))
    text=sections['main_answer']+' '.join(sections['reasons'])
    assert 'Nước giếng sau ngập' not in text and 'nội dung về clo' not in text
    assert 'Không sử dụng phân tươi hoặc thiếu hồ sơ' in text
    assert 'quy định cũ cần kiểm tra hiệu lực' in text
    assert 'không phải thí nghiệm xà lách' in text
    audit=next(n for n in sections['source_review_notes'] if n.get('display_summary'))
    assert 'Chlorine statement' in audit['text']
    assert 'Nước giếng sau ngập' in reference_note(audit['text'],['WATER'])
    assert 'Nước giếng sau ngập' in reference_note(audit['text'],['FERTILIZATION','WATER'])
    changed=audit['text']+' New fertilizer restriction must survive.'
    assert reference_note(changed,['FERTILIZATION'])==changed
    assert packet==original and validate_reference_sections(packet,sections)[0]


def test_harvest_type_labels_preserve_separate_ranges_and_unknown_variety():
    path=Path(__file__).resolve().parents[1]/'reports/development/20261204_baseline02/judge_packets.jsonl'
    if not path.exists():pytest.skip('Frozen development packets unavailable')
    packet=next(json.loads(line)['reference_packet'] for line in path.read_text(encoding='utf-8').splitlines()
                if json.loads(line)['case_id']=='cai_xanh-08')
    original=deepcopy(packet)
    sections=reference_sections(packet,SimpleNamespace(crop='cai_xanh'))
    assert 'Tham khảo cải canh:' in sections['main_answer']
    be=next(t for t in sections['reasons'] if 'Tham khảo cải bẹ:' in t)
    assert '30-40 ngày' in be and '30–50 ngày sau gieo' in be
    assert 'không hợp nhất hoặc áp dụng cho cải canh' in be
    text=' '.join(sections['reasons'])
    assert 'giống: chưa xác định; nguồn chung cho nhóm rau ăn lá' in text
    assert 'unspecified; mixed leafy-crop group' not in text
    assert packet==original and validate_reference_sections(packet,sections)[0]


def test_same_evidence_keeps_all_supporting_facts_and_physical_locator(reference_runtime):
    from app.services.agronomy.presentation import locator_text
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Nhiệt độ?',crop='cai_xanh')
    packet=CanonicalReferenceRetriever(corpus,views).search(req)
    original=packet['claims'][0]
    packet['claims'].append(original|{'view_row_id':'second','fact_ids':['second-fact']})
    sections=reference_sections(packet,req)
    assert len(sections['sources'])==1
    assert sections['sources'][0]['fact_ids']==original['fact_ids']+['second-fact']
    assert original['fact_ids']==['f-cai_xanh-temp']
    assert locator_text({'page_physical':242})=='trang PDF 242'
    corrupted=deepcopy(sections);corrupted['sources'][0]['source_version_id']='foreign'
    assert not validate_reference_sections(packet,corrupted)[0]
    corrupted=deepcopy(sections);corrupted['reasons'].append('Tưới 15 lít sau 3 giờ [1].')
    assert not validate_reference_sections(packet,corrupted)[0]


def test_chat_refuses_wrong_species_without_model_execution(reference_runtime):
    _,_,engine,_=reference_runtime
    with Session(engine) as session:
        result=asyncio.run(ChatService(session).respond(ChatRequest(question='Ngô Zea mays cần nhiệt độ nào?',crop='ngo',rag_version='v2')))
        assert result.status=='needs_clarification' and not result.sources


def test_feature_switch_restores_preceding_reference_path(reference_runtime,monkeypatch):
    _,_,engine,settings=reference_runtime
    monkeypatch.setattr(settings,'rag_canonical_reference_enabled',False)
    called=[]
    async def old(self,request,**kw):called.append(request);return 'PRECEDING_PATH'
    monkeypatch.setattr(ChatService,'_respond_structured',old)
    request=ChatRequest(question='Nhiệt độ?',crop='cai_xanh',rag_version='v2',production_system='upland',
                        age_basis='DAS',crop_age_days=15,latitude=14,longitude=109)
    with Session(engine) as session:assert asyncio.run(ChatService(session).respond(request))=='PRECEDING_PATH'
    assert called


def test_real_chat_api_routes_into_canonical_reader(reference_runtime,monkeypatch):
    _,_,engine,_=reference_runtime
    app=FastAPI();app.include_router(chat_route.router,prefix='/api')
    def db():
        with Session(engine) as session:yield session
    app.dependency_overrides[get_db]=db
    app.dependency_overrides[require_user_or_admin]=lambda:SimpleNamespace(user=None)
    async def acquire(*args):return 'fixture-lease'
    async def release(*args):return None
    monkeypatch.setattr(chat_route.chat_admission,'acquire',acquire)
    monkeypatch.setattr(chat_route.chat_admission,'release',release)
    with TestClient(app) as client:
        for crop in ('cai_xanh','xa_lach','rau_muong','ngo','cai_cuc'):
            response=client.post('/api/chat',json={'question':'Nhiệt độ thích hợp?',
                                                 'crop':crop,'rag_version':'v2'})
            assert response.status_code==200,response.text
            result=response.json()
            assert result['status']=='answered' and result['trace_id'] and result['sources']
            assert result['advisory_mode']=='reference' and result['knowledge_release_id']=='agro_v2_r1'


@pytest.mark.parametrize('primary',[False,True])
def test_real_chat_route_projects_native_tcn_before_primary_generation(reference_runtime,monkeypatch,primary):
    from app.services.agronomy import reference_rag as rag
    from app.schemas.chat import ChatResponse
    _,_,engine,settings=reference_runtime
    monkeypatch.setattr(settings,'rag_reference_generation_enabled',primary)
    monkeypatch.setattr(settings,'rag_reference_hourly_primary_enabled',True)
    left=(datetime.now(timezone.utc)+timedelta(days=1)).replace(hour=1,minute=0,second=0,microsecond=0)
    right=left+timedelta(hours=6);seen=[]
    def weather(run,lat,lon,start,end):
        return dict(display_context=WeatherContextResponse(status='available',coverage='complete',limitations=[],
            requested_start=start,requested_end=end,forecast_run_id='software-fixture',values=[dict(target='tp',
                raw_value=1,corrected_value=1,unit='mm',valid_time=end,interval_start=start,interval_end=end,
                lead_time_hours=6,quality_flags={})]),derived={'values':[dict(valid_time=start.isoformat(),wind_speed_10m_m_s=2)]},
            mode='shadow',agronomic_use_allowed=False,production_switch=False)
    monkeypatch.setattr('app.services.weather.ai.current_location_context',weather)
    # This transport regression isolates the native Weather -> generator
    # boundary; SQL Decision correctness is measured by the paired API replay.
    def assemble(self,request,*,weather,reference_packet,**kw):
        return ChatResponse(conversation_id='',status='answered',answer='Fixture',crop=request.crop,
            advisory_sections=reference_sections(reference_packet,request),
            agronomic_advisory={'canonical_retrieval':reference_packet},weather=weather,
            time_start=weather.requested_start,time_end=weather.requested_end,
            research_weather={'mode':'shadow'})
    monkeypatch.setattr(ChatService,'evaluate_canonical_context',assemble)
    def retrieve(request,settings,*,base_packet):
        return {**base_packet,'guardrail_claims':[], 'primary_hybrid_trace':{'status':'SOFTWARE_FIXTURE','primary':True}}
    monkeypatch.setattr(rag,'primary_retrieve',retrieve)
    async def synthesize(request,response,**kw):
        context=rag.build_context(request,response);seen.append(context)
        assert context['weather_window_status']=='NATIVE_COMPLETE'
        assert any(e['kind']=='FORECAST_WIND_INSTANT' for e in context['evidence'])
        assert response.advisory_sections['tcn_window_preview']['serving_enabled']
        return response,dict(status='SOFTWARE_FIXTURE_NOT_AI',provider_called=False)
    monkeypatch.setattr(rag,'synthesize',synthesize)
    app=FastAPI();app.include_router(chat_route.router,prefix='/api')
    def db():
        with Session(engine) as session:yield session
    app.dependency_overrides[get_db]=db
    app.dependency_overrides[require_user_or_admin]=lambda:SimpleNamespace(user=None)
    async def acquire(*args):return 'fixture'
    async def release(*args):pass
    monkeypatch.setattr(chat_route.chat_admission,'acquire',acquire)
    monkeypatch.setattr(chat_route.chat_admission,'release',release)
    with TestClient(app) as client:
        result=client.post('/api/chat',json=dict(question='Tưới nước cho cải xanh được không?',crop='cai_xanh',
            crop_age_days=12,age_basis='DAS',production_system='upland',rag_version='v2',
            weather_mode='ai_experimental',weather_run_id='software-fixture',latitude=14,longitude=109,
            dashboard_window=dict(start=left.isoformat(),end=right.isoformat())))
    assert result.status_code==200,result.text
    assert len(seen)==int(primary)
    assert bool(result.json()['advisory_sections'].get('tcn_window_preview'))==primary
    from app.models import AdviceTrace
    with Session(engine) as session:
        execution=session.scalar(select(AdviceTrace).where(
            AdviceTrace.conversation_id==result.json()['conversation_id'])).request_normalized['execution']
    assert execution['retrieval_path']==('PRIMARY_REFERENCE_HYBRID' if primary else 'CANONICAL_GROWTH_CARE_VIEWS')
    assert bool(execution['hybrid_retrieval'].get('primary'))==primary


def test_question_variable_wins_over_stage_words_and_hour_is_not_wind(reference_runtime):
    from app.services.agronomy.canonical_reference import topics
    corpus,views,_,_=reference_runtime
    assert topics('Độ ẩm không khí thích hợp cho cải xanh giai đoạn cây con?')==('HUMIDITY',)
    assert 'WIND' not in topics('Ngày mai bón phân lúc mấy giờ?')
    assert 'WIND' in topics('Ngày mai gió mạnh phải làm gì?')
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(
        question='Độ ẩm không khí giai đoạn cây con?',crop='cai_xanh'))
    assert not packet['claims']
    sections=reference_sections(packet,SimpleNamespace(crop='cai_xanh'))
    assert 'độ ẩm không khí' in sections['main_answer']
    assert 'giai đoạn cây con' in sections['main_answer']
    assert 'Chưa tìm được thông tin phù hợp' not in sections['main_answer']


@pytest.mark.parametrize('question,required,forbidden',[
    ('Rau đã đủ tuổi để thu rau chưa?',{'HARVEST'},{'WATER','CARE'}),
    ('Rau 15 ngay tuoi co thu la duoc khong?',{'HARVEST'},{'WATER','CARE'}),
    ('Loại phân này gặp mưa sau bón cần lưu ý gì?',{'FERTILIZATION','RAIN'},{'CARE'}),
    ('Tôi cần phân biệt nhiệt độ và độ ẩm.',{'TEMPERATURE','HUMIDITY'},{'FERTILIZATION'}),
    ('Đừng tư vấn tưới; tôi hỏi lịch bón phân.',{'FERTILIZATION'},{'WATER'}),
    ('Không tư vấn bón phân; có nên tưới không?',{'WATER'},{'FERTILIZATION'}),
    ('Hôm nay trời ở ruộng thế nào, dự báo ra sao?',{'WEATHER'},{'CARE'}),
    ('Những việc cần chú ý trong kế hoạch tuần này?',{'WORK_PLAN'},{'CARE'}),
    ('Gio manh, toi nen tuoi luc may gio?',{'WIND','WATER'},{'CARE'}),
    ('Tưới phân cho rau lúc nào?',{'FERTILIZATION'},{'CARE','WATER'}),
])
def test_task_aliases_keep_original_meaning_and_do_not_default_to_sowing(question,required,forbidden):
    from app.services.agronomy.canonical_reference import topics
    found=set(topics(question))
    assert required<=found and not found&forbidden


def test_age_is_not_irrigation_in_chat_fallback_predicate():
    assert not ChatService._is_irrigation_question('Rau đủ tuổi thu hoạch chưa?')
    assert ChatService._is_irrigation_question('Rau đủ tuổi chưa và có cần tưới nước không?')
    assert not ChatService._is_irrigation_question('Phun nước rửa lá như thế nào?')
    # A boolean topic predicate cannot turn unsupported/multi-crop wording
    # into a server error. The separate request-scope validator still rejects it.
    assert ChatService._is_irrigation_question('Tưới ngô và xà lách được không?')
    from app.services.agronomy.canonical_reference import check_request
    with pytest.raises(ValueError):
        check_request(ChatRequest(question='Tưới ngô và xà lách được không?',crop='xa_lach'))


def test_method_choice_is_not_confirmed_seedling_stage():
    from app.services.agronomy.canonical_reference import question_plan,requested_stage
    req=ChatRequest(question='Chưa biết sẽ gieo hạt hay trồng cây con, mai có phù hợp không?',crop='ngo')
    assert question_plan(req.question)['method_choice'] is True
    assert requested_stage(req) is None and 'CARE' in question_plan(req.question)['topics']
    assert requested_stage(req.model_copy(update={'growth_stage':'SEEDLING'}))=='SEEDLING'
    assert requested_stage(ChatRequest(question='Nhiệt độ giai đoạn cây con?',crop='ngo'))=='SEEDLING'


def test_spraying_requires_object_and_does_not_treat_soil_fertilization_as_foliar(reference_runtime):
    from app.services.agronomy.canonical_reference import question_plan,topic_rejection
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Ngày mai phun có được không?',crop='cai_xanh')
    packet=CanonicalReferenceRetriever(corpus,views).search(req)
    assert packet['clarification_fields']==['spray_material'] and not packet['claims']
    sections=reference_sections(packet,req)
    assert 'Bạn định phun' in sections['main_answer'] and sections['steps']==[]
    assert question_plan('Phun phân bón lá lúc nào?')['spray_kind']=='foliar_fertilizer'
    assert question_plan('Phun thuốc có được không?')['spray_kind']=='pesticide'
    assert question_plan('Phun nước rửa lá?')['spray_kind']=='water'
    req=ChatRequest(question='Phun phân bón lá được không?',crop='cai_xanh')
    row={'care_group':'fertilization','action':'Bón vào gốc theo nguồn.'}
    assert topic_rejection(row,req,question_plan(req.question)['topics'])=='SOIL_FERTILIZATION_IS_NOT_FOLIAR'
    row['action']='Phun phân bón lá theo đúng hướng dẫn sản phẩm.'
    assert topic_rejection(row,req,question_plan(req.question)['topics']) is None


@pytest.mark.parametrize('question',[
    'Lá bị hư thì nên phun gì?',
    'Tôi bón gốc và phun được không?',
    'Tôi muốn tưới nước và hỏi có nên phun không?',
    'Tôi nên phun thuốc hay phân bón lá?',
])
def test_spray_object_is_not_inferred_from_another_task_or_symptom(question):
    from app.services.agronomy.canonical_reference import question_plan,topic_rejection
    plan=question_plan(question)
    assert plan['spray_kind']=='unspecified' and plan['clarification_fields']==['spray_material']
    req=ChatRequest(question=question,crop='cai_xanh')
    if 'bón gốc' in question:
        assert topic_rejection({'care_group':'fertilization','action':'Bón gốc theo nguồn.'},req,plan['topics']) is None
    if 'tưới nước' in question:
        assert topic_rejection({'care_group':'watering','action':'Kiểm tra ruộng trước tưới.'},req,plan['topics']) is None


def test_spray_question_keeps_available_weather_and_returns_material_followup(reference_runtime):
    _,_,engine,_=reference_runtime
    request,hourly,clock=selected_hourly_fixture()
    request=request.model_copy(update={'crop':'cai_xanh','crop_age_days':15,'age_basis':'DAS',
        'production_system':'upland','question':'Trong khoảng đang xem, có nên phun không?'})
    weather=WeatherContextResponse(status='missing',requested_start=request.dashboard_window.start,
        requested_end=request.dashboard_window.end,limitations=[])
    with Session(engine) as session:
        response=ChatService(session).evaluate_canonical_context(request,weather=weather,hourly=hourly,reference_time=clock)
    assert 'Bạn định phun' in response.answer
    assert response.follow_up_question and 'phân bón lá' in response.follow_up_question
    assert any('Chất và mục đích' in item for item in response.missing_information)
    assert '3,4' in response.answer or '3.4' in response.answer
    assert response.agronomic_advisory['runtime_eligible'] is False
    assert response.agronomic_advisory['selected_care_actions']==[]


def test_accent_normalization_and_permission_question_are_preserved():
    import unicodedata
    from app.services.agronomy.canonical_reference import question_plan
    text='Rau đủ tuổi chưa, có nên tưới không?'
    assert question_plan(text)==question_plan(unicodedata.normalize('NFD',text))
    assert 'WATER' in question_plan('Có nên tưới không?')['topics']
    assert 'WATER' not in question_plan('Không được tưới nước.')['topics']


@pytest.mark.parametrize('crop,name',list({
    'cai_xanh':'cải xanh','xa_lach':'xà lách','rau_muong':'rau muống cạn',
    'ngo':'ngò rí','cai_cuc':'cải cúc'}.items()))
def test_leaf_damage_question_routes_to_health_without_sowing_fallback(reference_runtime,crop,name):
    from app.services.agronomy.canonical_reference import topics
    corpus,views,_,_=reference_runtime
    question=f'Khi thấy lá {name} hư hại, có thể kết luận nguyên nhân chỉ từ dự báo không?'
    assert 'PEST' in topics(question) and 'CARE' not in topics(question)
    packet=CanonicalReferenceRetriever(corpus,views).search(ChatRequest(question=question,crop=crop))
    # No compatible health evidence in this fixture: unrelated water/temp
    # references cannot be substituted, and no diagnosis or action is created.
    assert not packet['claims'] and packet['missing_topics']==['PEST']
    sections=reference_sections(packet,SimpleNamespace(crop=crop))
    assert sections['steps']==[] and packet['runtime_eligible'] is False
    assert 'nguyên nhân' in sections['main_answer'] and 'dấu vết tại ruộng' in sections['main_answer']
    assert 'chọn thuốc' not in sections['main_answer']


@pytest.mark.parametrize('question',[
    'Cải xanh có 4 lá thật thì tỉa cây như thế nào?',
    'Rễ cọc của ngò rí ảnh hưởng việc cấy ra sao?',
    'Nhiệt độ thích hợp để xà lách nảy mầm là bao nhiêu?',
    'Ngày mai cải xanh cần tưới lúc mấy giờ?',
])
def test_healthy_growth_and_general_care_are_not_symptom_questions(question):
    from app.services.agronomy.canonical_reference import topics
    assert 'PEST' not in topics(question)


def test_typed_temperature_repairs_degree_ocr_without_guessing_or_editing_source():
    from app.services.agronomy.canonical_reference import display_statement
    row={'value_text':'Nhiệt độ 25-\n300C.', 'reported_value_json':
        '{"unit":"degreeC; reference","value":[25,30]}'}
    assert display_statement(row)=='Nhiệt độ 25-\n30 °C.'
    assert row['value_text'].endswith('300C.')
    assert display_statement(row|{'reported_value_json':'{}'})==row['value_text']


def test_live_review_regressions_ambiguous_ocr_preplant_and_unspecified_upland(reference_runtime):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Nhiệt độ?',crop='cai_xanh',crop_age_days=12,age_basis='DAS')
    row=CanonicalReferenceRetriever(corpus,views).search(req)['claims'][0]
    assert scope_rejection(row|{'value_text':'Nhiệt độ 8-250C; 13-160C.','reported_value_json':'{}'},req,['TEMPERATURE'])=='UNRESOLVED_NUMERIC_OCR'
    assert scope_rejection(row|{'action':'Trước gieo trồng, đối chiếu kế hoạch bón lót.'},req,['FERTILIZATION'])=='PREPLANT_ACTION_FOR_EXISTING_CROP'
    upland=req.model_copy(update={'crop':'rau_muong'})
    assert scope_rejection(row|{'crop_id':'rau_muong','production_system':'NOT_REPORTED'},upland,['TEMPERATURE'])=='UNSPECIFIED_SYSTEM_FOR_UPLAND'


def test_fifteen_day_question_needs_forecast_but_general_source_question_does_not():
    from app.services.agronomy.canonical_reference import forecast_requested
    assert forecast_requested('Trong 15 ngày tới có cần tưới rau muống?')
    assert forecast_requested('Sáng mai có nên bón phân?')
    assert not forecast_requested('Nhiệt độ thích hợp để hạt nảy mầm?')


def test_wrong_cultivation_request_and_experimental_observation_are_excluded(reference_runtime):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    reader=CanonicalReferenceRetriever(corpus,views)
    with pytest.raises(ValueError,match='cultivation'):
        reader.search(ChatRequest(question='Nhiệt độ?',crop='rau_muong',production_system='aquatic'))
    req=ChatRequest(question='Nhiệt độ thích hợp?',crop='cai_xanh')
    row=reader.search(req)['claims'][0]
    assert scope_rejection(row|{'interpretation':'SOURCE_OBSERVATION_NOT_OPTIMUM'},req,['TEMPERATURE'])
    assert scope_rejection(row|{'value_text':'Sấy mẫu ở 80°C'},req,['HARVEST'])=='METHOD_OR_STORAGE'


def test_supplement_is_quoted_and_validated_without_becoming_an_action(reference_runtime):
    corpus,views,_,_=reference_runtime
    context={'chunk_id':'c1','source_id':'s1','source_version_id':'v1',
             'text':'Observed conditions in one source study.', 'source_context':{'scope':'SOURCE_STUDY_ONLY'},'locator':{'page':2}}
    req=ChatRequest(question='Độ ẩm không khí?',crop='cai_xanh')
    packet=CanonicalReferenceRetriever(corpus,views,lambda *a:[context]).search(req)
    sections=reference_sections(packet,req)
    assert 'Observed conditions' in sections['main_answer'] and 'chưa đủ để kết luận' in sections['main_answer']
    assert sections['research_context_ids']==['c1'] and not sections['steps']
    assert validate_reference_sections(packet,sections)[0]
    sections['steps']=['Use the research as a field threshold.']
    assert not validate_reference_sections(packet,sections)[0]


def test_general_numeric_reference_does_not_hide_stage_gap_or_block_optional_search(reference_runtime):
    corpus,views,_,_=reference_runtime
    calls=[]
    def supplement(request,intents,limit):
        calls.append(request.question)
        return [{'chunk_id':'study-1','source_id':'study','source_version_id':'study-v1',
            'text':'Fixed experimental temperature 24 °C, not an agronomic optimum.',
            'source_context':{},'locator':{'page':2}}]
    reader=CanonicalReferenceRetriever(corpus,views,supplement)
    request=ChatRequest(question='Nhiệt độ nảy mầm?',crop='ngo',growth_stage='GERMINATION',production_system='upland')
    packet=reader.search(request)
    assert packet['claims'] and packet['supplemental_contexts'] and len(calls)==1
    assert packet['condition_gaps']==[dict(topic='TEMPERATURE',crop_id='ngo',stage='GERMINATION',
        reason='MISSING_STAGE_REFERENCE',numeric_reference_available=False,runtime_eligible=False)]
    sections=reference_sections(packet,request)
    assert sections['main_answer'].startswith('Chưa có khoảng nhiệt độ thích hợp riêng cho giai đoạn nảy mầm')
    assert 'không thay thế số liệu còn thiếu' in sections['main_answer']
    assert validate_reference_sections(packet,sections)[0]
    # A later general question has enough evidence and must not call E5/BGE.
    ready=reader.search(ChatRequest(question='Nhiệt độ thích hợp?',crop='ngo'))
    assert not ready['condition_gaps'] and len(calls)==1
    assert not ready['model_used'] and ready['model_timings']=={}


@pytest.mark.parametrize('case_id',('cai_xanh-03','xa_lach-02','xa_lach-03','rau_muong-02','rau_muong-03',
    'ngo-01','ngo-02','ngo-03','cai_cuc-02','cai_cuc-03'))
def test_ten_current_condition_gaps_are_explicit_before_general_values(case_id):
    root=Path(__file__).resolve().parents[1]
    cases={r['case_id']:r for r in map(json.loads,(root/'configs/rag_sources/canonical_chat_cases_v1.jsonl').read_text(encoding='utf-8').splitlines())}
    request=ChatRequest(**cases[case_id]['input'])
    packet=CanonicalReferenceRetriever(root/'data/agri_rag/canonical',root/'reports/agricultural_canonical/crop_knowledge').search(request)
    sections=reference_sections(packet,request)
    assert len(packet['condition_gaps'])==1 and sections['main_answer'].startswith('Chưa có khoảng ')
    assert packet['condition_gaps'][0]['crop_id']==request.crop
    assert packet['condition_gaps'][0]['stage']==request.growth_stage
    assert validate_reference_sections(packet,sections)[0]
    assert not sections['steps'] and not packet['runtime_eligible']


@pytest.fixture
def ai_chat_runtime(reference_runtime,tmp_path,monkeypatch):
    from test_forecast_pipeline import engine_folder
    from app.services.weather import ai
    from app.services.agronomy.decision import AgronomicDecisionEngine
    engine=engine_folder(tmp_path/'ai-fixture')
    monkeypatch.setattr(ai,'engine',lambda:engine)
    monkeypatch.setattr(ChatService,'_timed_weather',lambda *a:pytest.fail('AI replay must not query MOS'))
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *a:pytest.fail('AI replay must not query current hourly Weather'))
    monkeypatch.setattr(AgronomicDecisionEngine,'evaluate',lambda *a,**kw:pytest.fail('AI replay cannot grant care actions'))
    return reference_runtime[2],engine


@pytest.mark.parametrize('crop',('cai_xanh','ngo','cai_cuc','rau_muong','xa_lach'))
def test_ai_weather_and_canonical_chat_share_owned_persisted_context(ai_chat_runtime,crop):
    from app.schemas.chat import DashboardTimeWindow
    sql,ai=ai_chat_runtime
    item=next(iter(ai.catalog()['roles'].values()));origin=datetime.fromisoformat(item['first_issue'])
    request=ChatRequest(question='Nhiệt độ và tưới trong khoảng hồi cứu này?',crop=crop,rag_version='v2',
        weather_mode='ai_retrospective',weather_run_id=item['first_run'],latitude=14.75,longitude=108.75,
        production_system='upland',crop_age_days=12,age_basis='DAS',
        dashboard_window=DashboardTimeWindow(start=origin,end=origin+timedelta(hours=360)))
    with Session(sql) as session:
        first=asyncio.run(ChatService(session).respond(request))
        assert first.research_weather['mode']=='retrospective' and first.sources
        assert first.research_weather['forecast_metadata']['available_at'] is None
        assert first.weather.forecast_run_id==item['first_run'] and len(first.weather.values)==420
        assert 'dự báo cũ' in first.answer and 'không phải dự báo cho hôm nay' in first.answer and not first.hourly_weather
        assert 'L8/M0' not in first.answer
        assert not first.agronomic_advisory['runtime_eligible'] and first.agronomic_advisory['decision_engine'] is None
        assert not first.agronomic_advisory['selected_care_actions'] and not first.advisory_sections['steps']
        trace=session.get(AdviceTrace,first.trace_id)
        assert trace.forecast_run_id is None and trace.weather_context['mos'] is None
        assert trace.weather_context['ai']['forecast_run_id']==item['first_run']
        second=asyncio.run(ChatService(session).respond(ChatRequest(question='Còn tưới thì sao?',rag_version='v2',conversation_id=first.conversation_id)))
        assert second.research_weather['mode']=='retrospective' and second.weather.forecast_run_id==item['first_run']
        assert (second.time_start,second.time_end)==(request.dashboard_window.start,request.dashboard_window.end)
        assert session.get(AdviceTrace,second.trace_id).request_normalized['weather_mode']=='ai_retrospective'


def test_ai_weather_missing_or_changed_context_never_falls_back_to_current(ai_chat_runtime):
    from app.schemas.chat import DashboardTimeWindow
    sql,ai=ai_chat_runtime
    item=next(iter(ai.catalog()['roles'].values()));origin=datetime.fromisoformat(item['first_issue'])
    with Session(sql) as session:
        for updates in ({},{'weather_run_id':'not-a-real-run'}, {'latitude':14.751},
            {'dashboard_window':DashboardTimeWindow(start=origin+timedelta(days=100),end=origin+timedelta(days=101))},
            {'question':'Ngày mai có nên tưới không?','dashboard_window':DashboardTimeWindow(start=origin,end=origin+timedelta(hours=360))}):
            request=ChatRequest(**{**dict(question='Nhiệt độ trong khoảng hồi cứu?',crop='ngo',rag_version='v2',
                weather_mode='ai_retrospective',weather_run_id=item['first_run'],latitude=14.75,longitude=108.75,
                dashboard_window=None),**updates})
            if updates and request.dashboard_window is None:
                request=request.model_copy(update={'dashboard_window':DashboardTimeWindow(start=origin,end=origin+timedelta(hours=360))})
            result=asyncio.run(ChatService(session).respond(request))
            assert result.outcome_code=='WEATHER_UNAVAILABLE' and result.research_weather['error']
            assert not result.weather.values and result.weather.status=='missing'
            assert 'Chưa có dữ liệu cho bản dự báo đã chọn' in result.answer
            assert 'Không đọc được Weather AI đã chọn' not in result.answer


@pytest.mark.parametrize('status',['partial','stale','missing'])
def test_reference_weather_keeps_six_hour_mos_and_missing_hourly_separate(reference_runtime,status):
    from app.schemas.weather import ForecastValueResponse
    _,_,engine,_=reference_runtime
    clock=datetime(2026,11,27,1,tzinfo=timezone.utc)
    left=clock+timedelta(days=1);right=left+timedelta(hours=6)
    weather=WeatherContextResponse(status=status,requested_start=left,requested_end=right,
        limitations=['SYNTHETIC_TEST_ONLY'],values=[ForecastValueResponse(target='tp',raw_value=6,corrected_value=6,
            unit='mm',valid_time=right,interval_start=left,interval_end=right,lead_time_hours=24,quality_flags={})])
    req=ChatRequest(question='Ngày mai tưới ngò lúc mấy giờ?',crop='ngo',latitude=14.25,longitude=109,
                    crop_age_days=12,age_basis='DAS',production_system='upland',rag_version='v2')
    with Session(engine) as session:
        result=ChatService(session).evaluate_canonical_context(req,weather=weather,hourly=None,reference_time=clock)
    assert result.status=='answered' and result.hourly_weather is None
    assert result.weather.values[0].interval_end-result.weather.values[0].interval_start==timedelta(hours=6)
    assert not result.agronomic_advisory['selected_care_actions']
    if status in {'stale','missing'}:assert 'Chưa có dự báo phù hợp/còn mới' in result.answer


@pytest.mark.parametrize('update,intent',[
    ({'variable':'seedling_quality_leaf_criterion','value_text':'Cây giống có 3–5 lá thật.'},'HARVEST'),
    ({'variable':'botanical_whole_plant_height_reference','value_text':'Adult plant height 1–3 ft.'},'HARVEST'),
    ({'variable':'leaf_length','value_text':'Leaves alternate, 3–13 cm long.'},'HARVEST'),
    ({'variable':'conditional_second_cut_regrowth_reference','value_text':'Regrows for a second cutting.'},'HARVEST'),
    ({'practice_type':'POST_HARVEST','condition_group':None,'care_group':'harvest','action':'Sau thu hoạch vệ sinh ruộng.'},'HARVEST'),
    ({'variable':'flowering_hot_dry_wind_flower_loss_reference','value_text':'Gió nóng khi trổ hoa làm rụng hoa.'},'WIND'),
    ({'variable':'wind_cross_pollination_reference','value_text':'Cross-pollination occurs by wind.'},'WIND'),
    ({'variable':'actual_drought','value_text':'Khô hạn làm lá nhỏ, nhiều xơ.'},'RAIN'),
    ({'variable':'leaf_height_prebolting_harvest_reference','value_text':'Pick younger leaves at 6 inches tall.'},'RAIN'),
    ({'variable':'post_flood_seedling_gap_replanting_reference','value_text':'Trồng dặm cây chết sau ngập.'},'RAIN'),
    ({'variable':None,'practice_type':'post_flood_seedling_gap_replanting_reference','action':'Trồng dặm sau ngập.'},'RAIN'),
    ({'variable':'kc','value_text':'Lettuce/Spinach 0.45 0.60 1.00 0.90'},'WATER'),
])
def test_broad_view_groups_do_not_make_irrelevant_claims_answers(reference_runtime,update,intent):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Ngày mai có mưa và gió; cần làm gì?',crop='cai_xanh',production_goal='leaf')
    row=CanonicalReferenceRetriever(corpus,views).search(req.model_copy(update={'question':'Nhiệt độ?'}))['claims'][0]
    row=row|{'condition_group':'age_morphology' if intent=='HARVEST' else 'adverse_conditions'}|update
    assert scope_rejection(row,req,[intent])


@pytest.mark.parametrize('update',[
    {'variable':'water_grown_first_harvest_and_retained_nodes_reference'},
    {'variable':None,'practice_type':'water_grown_regrowth_harvest_interval_reference'},
    {'production_system':'Water-grown/transplanted-stem; not direct-seeded upland'},
    {'production_system':'paddy_field'},
    {'variable':'hydroponic_rain_dilution_shelter_reference'},
    {'value_text':'Để lại 2–3 đốt thân trên mặt nước.'},
    {'value_text':'Mái che để hạn chế mưa làm loãng dung dịch dinh dưỡng.'},
])
def test_upland_guard_reads_positive_water_system_cues_in_all_projections(reference_runtime,update):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Nhiệt độ?',crop='rau_muong',production_system='upland')
    row=CanonicalReferenceRetriever(corpus,views).search(req)['claims'][0]
    assert scope_rejection(row|update,req,['HARVEST'])=='OTHER_SYSTEM'


def test_general_tag_does_not_erase_embedded_age_origin_or_basal_phase(reference_runtime):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Bón phân?',crop='cai_xanh',crop_age_days=12,age_basis='DAS')
    row=CanonicalReferenceRetriever(corpus,views).search(req.model_copy(update={'question':'Nhiệt độ?'}))['claims'][0]
    base=row|{'context_json':None,'condition_group':None,'care_group':'fertilization'}
    assert scope_rejection(base|{'canonical_fact_context_json':json.dumps({'normalized_observation':{'age_basis':'DAT'}})},req,['FERTILIZATION'])=='AGE_BASIS'
    assert scope_rejection(base|{'action':'Đối chiếu kế hoạch; kiểm tra bón lót khi làm đất.'},req,['FERTILIZATION'])=='PREPLANT_ACTION_FOR_EXISTING_CROP'
    assert scope_rejection(base|{'canonical_fact_context_json':json.dumps({'structured_practice':{'trigger_conditions':{'fertilizer_phase':'basal'}}})},req,['FERTILIZATION'])=='PREPLANT_ACTION_FOR_EXISTING_CROP'
    # Positive age proves an existing plant, even when DAS vs DAT is unknown.
    unknown_origin=req.model_copy(update={'age_basis':None})
    assert scope_rejection(base|{'action':'Đối chiếu bón lót trước gieo.'},unknown_origin,['FERTILIZATION'])=='PREPLANT_ACTION_FOR_EXISTING_CROP'
    assert scope_rejection(base|{'action':'Đối chiếu bón lót trước gieo.'},unknown_origin.model_copy(update={'crop_age_days':0}),['FERTILIZATION'])!='PREPLANT_ACTION_FOR_EXISTING_CROP'


@pytest.mark.parametrize('question,expected',[
    ('Cải xanh 15 ngày sau gieo, có 4 lá thật; mai bón phân được không?',False),
    ('Cải có 5 lá thật, chiều cao 10 cm; nên tưới thế nào?',False),
    ('Bón phân khi có bao nhiêu lá thật?',True),
    ('Cải cao bao nhiêu thì bón phân?',False),  # no explicit morphology keyword in the original routing
    ('Cải cần chiều cao bao nhiêu và bón phân thế nào?',True),
    ('Cải có 4 lá thật, cần bao nhiêu lá thật để bón phân?',True),
    ('Cải có 4 lá thật thuộc giai đoạn nào?',True),
])
def test_reported_morphology_does_not_add_a_second_work_topic(question,expected):
    from app.services.agronomy.canonical_reference import question_plan
    assert ('MORPHOLOGY' in question_plan(question)['topics'])==expected


def test_fertilizer_known_age_followup_asks_origin_not_age_again():
    from app.services.chat.context import care_dialogue,care_context_questions
    from app.services.agronomy.canonical_reference import forecast_requested
    req=ChatService._normalize_farm_request(ChatRequest(
        question='Mai có bón phân được cho cây cải 15 ngày tuổi không?',crop='cai_xanh'),
        datetime(2026,12,5,tzinfo=timezone.utc))
    state=care_dialogue(req)
    assert forecast_requested(req.question) and state['goal']['forecast']
    missing,followup=care_context_questions(req,state)
    assert req.crop_age_days==15 and req.age_basis is None
    assert '15 ngày bạn đã nhập là tính từ gieo, cấy hay lần cắt trước' in followup
    assert 'cây bao nhiêu ngày' not in followup
    assert any('Bạn đã nhập 15 ngày' in item for item in missing)


@pytest.mark.parametrize('question,expected',[
    ('ngày mai có tưới phân được khong',{'FERTILIZATION'}),
    ('Mai tuoi phan cho ngo 15 ngay tuoi duoc khong?',{'FERTILIZATION'}),
    ('Ngày mai tưới nước và bón phân được không?',{'WATER','FERTILIZATION'}),
    ('Tưới nước trước, tưới phân sau được không?',{'WATER','FERTILIZATION'}),
    ('Ngò 15 ngày tuổi có cần tưới không?',{'WATER'}),
])
def test_fertilizer_in_water_and_plain_watering_stay_distinct_across_routing(question,expected):
    from app.services.chat.context import care_intents
    from app.services.agronomy.canonical_reference import question_plan
    from app.services.agronomy.planning import _question_intents
    assert set(care_intents(question))==expected
    assert set(question_plan(question)['topics'])&{'WATER','FERTILIZATION'}==expected
    sql_names={'watering':'WATER','fertilization':'FERTILIZATION'}
    assert {sql_names[k] for k in _question_intents(question) if k in sql_names}==expected


def test_unspecified_cai_question_clarifies_crop_without_inventing_location_gap(reference_runtime):
    _,_,engine,_=reference_runtime
    with Session(engine) as session:
        req=ChatService._normalize_farm_request(ChatRequest(
            question='Mai có bón phân được cho cây cải 15 ngày tuổi không?',latitude=14,longitude=109),
            datetime(2026,12,5,tzinfo=timezone.utc))
        response=ChatService(session)._clarification_without_persistence(req,['Cần xác định cây đang hỏi.'])
    assert response.crop is None and response.status=='needs_clarification'
    assert '15 ngày' in response.answer and 'cải xanh, cải cúc' in response.follow_up_question
    assert 'Chưa đủ vị trí' not in str(response.weather)


def test_hour_questions_do_not_trigger_engine_wind_actions():
    from app.services.agronomy.planning import _question_intents
    for question in ['Ngày mai bón phân lúc mấy giờ, hoãn 6 giờ không?',
                     'Bón vào giờ nào?', 'Bon phan luc may gio?']:
        assert 'wind' not in _question_intents(question)
        assert 'fertilization' in _question_intents(question)
    assert 'wind' in _question_intents('Ngày mai gió mạnh, bón phân lúc mấy giờ?')
    assert 'wind' in _question_intents('Gio manh, bon phan luc may gio?')


def test_canonical_hazard_weather_text_keeps_partial_coverage_and_missing_wind_explicit():
    engine={'weather_summary':{'during':{'rain':{'coverage':'partial','total':None,'probability_max_percent':80},
        'wind':{'max':None}},'rain_forecast_confidence':{'usable_for_planning':False}}}
    text=' '.join(ChatService._canonical_hazard_weather_notes(engine,['RAIN','WIND']))
    assert 'thiếu giờ' in text and '80%' in text and 'Chưa có mẫu gió' in text
    assert 'không chứng minh trời khô' in text
    assert 'nguồn đang chọn' not in text
    engine['weather_summary']['during']['rain']={'coverage':'complete','total':4.5}
    engine['weather_summary']['during']['wind']={'max':2.4}
    text=' '.join(ChatService._canonical_hazard_weather_notes(engine,['RAIN','WIND']))
    assert '4.5 mm' in text and '2.4 m/s' in text
    assert 'không xác nhận khả năng chịu gió' in text


def test_current_corpus_repairs_the_ten_reviewed_failures():
    """Independent examples from saved failure review, not a relevance score.

    Fixtures above keep the guards testable without generated local corpus.
    """
    root=Path(__file__).resolve().parents[1]
    corpus=root/'data/agri_rag/canonical';views=root/'reports/agricultural_canonical/crop_knowledge'
    if not (views/'view_receipt.json').exists():pytest.skip('Local derived canonical views unavailable')
    cases=[json.loads(line) for line in (root/'configs/rag_sources/canonical_chat_cases_v1.jsonl').read_text(encoding='utf-8').splitlines()]
    identifiers={'cai_xanh-06','cai_xanh-07','xa_lach-05','xa_lach-07','xa_lach-08',
                 'rau_muong-08','ngo-07','ngo-08','cai_cuc-07','cai_cuc-08'}
    forbidden=('water_grown','hydroponic','post_flood','flowering_hot_dry','wind_cross_pollination',
               'seedling_quality','transplant_leaf','botanical_whole','conditional_second_cut')
    reader=CanonicalReferenceRetriever(corpus,views)
    for case in cases:
        if case['case_id'] not in identifiers:continue
        request=ChatRequest(**case['input']);packet=reader.search(request)
        assert packet['claims'],case['case_id']
        for row in packet['claims']:
            variable=row.get('variable') or row.get('practice_type') or ''
            assert not any(marker in variable for marker in forbidden),(case['case_id'],variable)
            assert variable!='kc'
        sections=reference_sections(packet,request)
        assert validate_reference_sections(packet,sections)[0],case['case_id']
        main=sections['main_answer']
        if case['case_id']=='cai_xanh-06':assert 'bón lót' not in main and 'đã hồi xanh' not in main
        if case['case_id'].endswith('-08'):assert 'Chưa thể kết luận' in main
        if case['case_id']=='rau_muong-08':assert 'trồng cạn' in main and 'ngày sau gieo' in main
        if case['case_id']=='ngo-08':assert 'Sau khi gieo trên 1 tháng' in main+' '.join(sections['reasons'])
        if case['case_id']=='cai_cuc-08':assert '30 đến 40 ngày' in main
        if case['case_id']=='xa_lach-08':
            # This warning now travels with the exact ambiguous source, not a
            # detached global footnote that the reader must assign unaided.
            affected=next(t for t in sections['reasons'] if 'sau trồng 30 - 40 ngày' in t)
            assert 'không coi các mốc này tương đương' in affected


def test_reviewed_translation_preserves_literal_numbers_and_does_not_summarize_unmatched_text():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    row={'value_text':'leaf lettuce is ready 50 to 60 days after seeding and 30 to 45 days after transplanting.'}
    rendered=vietnamese_statement(row)
    assert '50 đến 60 ngày sau gieo' in rendered and '30 đến 45 ngày sau cấy' in rendered
    # An unreviewed extra clause must survive verbatim, not disappear in a match.
    altered=row|{'value_text':row['value_text']+' Additional source restrictions.'}
    assert vietnamese_statement(altered)==altered['value_text']
    assert row['value_text'].startswith('leaf lettuce')


def test_wording_translation_keeps_fahrenheit_and_unspecified_et_interval():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    hot='Both high temperatures (70 to 80 degrees F) and dry soil can trigger plants to bolt and flower, turning the leaves bitter and stopping leaf production.'
    translated=vietnamese_statement({'value_text':hot})
    assert '70 đến 80 °F' in translated and '°C' not in translated and 'đất khô' in translated
    et='The evapotranspiration increases fast, from 2–3 mm/day in the first weeks to 6–8 mm for a full-grown crop.'
    translated=vietnamese_statement({'value_text':et})
    assert '2–3 mm/ngày' in translated and '6–8 mm khi cây trưởng thành' in translated
    assert '6–8 mm/ngày' not in translated and 'không phải lượng tưới' in translated
    assert vietnamese_statement({'value_text':et+' Extra condition.'})==et+' Extra condition.'


def test_ambiguous_moisture_qualifier_is_adjacent_and_not_invented_for_other_sources():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    soil={'variable':'soil_moisture_reference','source_statement':'Độ ẩm đất thích hợp 70 - 85%.',
          'value_text':'Độ ẩm đất thích hợp 70 - 85%.',
          'reported_value_json':json.dumps({'unit':'percent; denominator and measurement method unspecified'})}
    text=vietnamese_statement(soil)
    assert '70 - 85%' in text and 'cơ sở tính phần trăm hoặc cách đo' in text
    assert 'không phải độ ẩm không khí' in text and 'chưa đủ để tính lượng nước tưới' in text
    assert vietnamese_statement(soil|{'reported_value_json':json.dumps({'unit':'different'})})==soil['value_text']
    unknown={'variable':'moisture_unspecified',
        'source_statement':'Cải cúc là cây ưa ẩm, độ ẩm thích hợp cho cây sinh trưởng, phát triển khoảng 70- 80%.',
        'reported_value_json':json.dumps({'unit':'percent_unspecified'})}
    text=vietnamese_statement(unknown)
    assert '70- 80%' in text and 'chưa xác định là độ ẩm không khí hay đất' in text
    assert unknown['source_statement'].endswith('70- 80%.')


def test_wording_harvest_translation_keeps_both_modes_and_cutting_periods():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    text='Seedlings can be harvested 4-5 weeks from sowing when they are 5-10 cm tall. They can be pulled, or cut several times over a period of about one month. Alternatively, plants are harvested when they are vegetatively mature (15-25 cm high at 6-8 weeks from sowing) and either pulled or harvested by repeated cuttings over a 3-month period.'
    translated=vietnamese_statement({'value_text':text})
    for value in ('4-5 tuần từ gieo','5-10 cm','một tháng','15-25 cm','6-8 tuần từ gieo','3 tháng'):
        assert value in translated
    assert 'hai cách thu' in translated
    young,mature=translated.split('– Thu cây đã phát triển thân lá:',1)
    assert '– Thu cây non:' in young and '4-5 tuần từ gieo' in young and '5-10 cm' in young
    assert '6-8 tuần từ gieo' in mature and '15-25 cm' in mature


def test_source_units_and_conditions_survive_vietnamese_harvest_rendering():
    from app.services.agronomy.canonical_reference import vietnamese_statement
    row={'value_text':'Under good conditions plants grow rapidly and leaves are harvestable after 3 weeks when plants have developed 6–8 fully expanded leaves'}
    rendered=vietnamese_statement(row)
    assert 'điều kiện tốt' in rendered and '3 tuần' in rendered and '6–8 lá đã mở hoàn toàn' in rendered
    assert '21 ngày' not in rendered


def test_age_origin_comparison_gets_a_direct_answer_without_weather_or_model(reference_runtime,monkeypatch):
    _,_,engine,_=reference_runtime
    monkeypatch.setattr(ChatService,'_timed_weather',lambda *a:pytest.fail('Age-origin explanation needs no forecast'))
    request=ChatRequest(question='Cải cúc 12 ngày sau cấy, có coi là 12 ngày sau gieo để thu hoạch không?',
        crop='cai_cuc',crop_age_days=12,age_basis='DAT',rag_version='v2')
    with Session(engine) as session:result=asyncio.run(ChatService(session).respond(request))
    assert 'Không thể coi tuổi sau cấy' in result.answer
    assert 'DAS tính từ ngày gieo' in result.answer and 'DAT tính từ ngày cấy' in result.answer
    assert 'không tự cộng một số ngày mặc định' in result.answer
    assert not result.sources and not result.agronomic_advisory


def test_unspecified_leaf_lettuce_does_not_use_head_specific_harvest_criteria(reference_runtime):
    from app.services.agronomy.canonical_reference import scope_rejection
    corpus,views,_,_=reference_runtime
    req=ChatRequest(question='Thu hoạch xà lách?',crop='xa_lach')
    row=CanonicalReferenceRetriever(corpus,views).search(req.model_copy(update={'question':'Nhiệt độ?'}))['claims'][0]
    row=row|{'variable':'romaine_overlapping_head_harvest_criterion_reference','condition_group':'age_morphology',
             'value_text':'Romaine is ready to harvest when a tight head forms.'}
    assert scope_rejection(row,req,['HARVEST'])=='UNCONFIRMED_LETTUCE_TYPE'
    assert scope_rejection(row,req.model_copy(update={'question':'Thu hoạch xà lách romaine?'}),['HARVEST']) is None


def test_current_corpus_six_presentation_repairs_keep_source_support():
    root=Path(__file__).resolve().parents[1];views=root/'reports/agricultural_canonical/crop_knowledge'
    if not (views/'view_receipt.json').exists():pytest.skip('Local derived canonical views unavailable')
    reader=CanonicalReferenceRetriever(root/'data/agri_rag/canonical',views)
    cases=[json.loads(line) for line in (root/'configs/rag_sources/canonical_chat_cases_v1.jsonl').read_text(encoding='utf-8').splitlines()]
    for case in cases:
        if case['case_id'] not in {'cai_xanh-08','xa_lach-08','rau_muong-08','ngo-08','rau_muong-04'}:continue
        req=ChatRequest(**case['input']);packet=reader.search(req);sections=reference_sections(packet,req)
        assert validate_reference_sections(packet,sections)[0]
        text=sections['main_answer']+' '.join(sections['reasons'])
        assert not any(phrase in text for phrase in ('days after','It prefers full sun','Pick fresh leaves'))
        for row in packet['claims']:
            source=next(s for s in sections['sources'] if s['evidence_id']==row['evidence_id'])
            assert source['source_excerpt']==row['source_statement']
        if case['case_id']=='cai_xanh-08':assert '6–8 lá đã mở hoàn toàn' in text
        if case['case_id']=='xa_lach-08':assert 'baby leaf' in text and 'ngày sau cấy' in text
        if case['case_id']=='ngo-08':assert '6 inch' in text and 'trước khi vươn ngồng' in text
        if case['case_id']=='rau_muong-04':assert 'mùa hè rất nóng' in text
        altered=deepcopy(sections);altered['reasons'].append('Tự tưới thêm 50 lít.')
        assert not validate_reference_sections(packet,altered)[0]

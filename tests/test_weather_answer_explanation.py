"""Forecast arithmetic, time resolution and excessive-refusal regressions.

These are synthetic development contracts, not independent agronomic gold.
"""
from copy import deepcopy
from datetime import datetime,timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.schemas.chat import ChatRequest
from app.schemas.weather import WeatherContextResponse
from app.schemas.hourly_weather import HourlyWeatherContextResponse
from app.services.chat.service import ChatService,LOCAL_TZ
from app.services.weather.explanation import explain_forecast
from pipelines.knowledge.weather_answer_evaluation import cohort,checks,CLOCK

CASES=cohort()


def test_day_rain_uses_all_disjoint_intervals_instead_of_first_four_hours():
    from copy import deepcopy
    case=next(c for c in CASES if c['hourly'])
    hourly=HourlyWeatherContextResponse(**case['hourly'])
    base=deepcopy(hourly.points[0]);start=base.valid_time.replace(hour=0)
    hourly.points=[]
    for i in range(1,25):
        point=deepcopy(base);point.valid_time=start+timedelta(hours=i)
        point.precipitation_interval_start=point.valid_time-timedelta(hours=1);point.precipitation_interval_end=point.valid_time
        point.precipitation_mm=float(i);hourly.points.append(point)
    weather=WeatherContextResponse(status='missing',requested_start=start,requested_end=start+timedelta(hours=24),values=[],limitations=[])
    result=explain_forecast('Ngày mai có mưa không?',weather,hourly)
    assert '300 mm' in result['main_answer'] and len([f for f in result['facts'] if f['metric']=='rain'])==24
    assert '24 mm' in ' '.join(result['reasons'])
    hourly.points=hourly.points[:4]
    result=explain_forecast('Ngày mai có mưa không?',weather,hourly)
    assert '10 mm' in result['main_answer'] and '4 trên 24 giờ' in result['main_answer']


def test_overlapping_rain_intervals_are_never_added_as_a_daily_total():
    from copy import deepcopy
    case=next(c for c in CASES if c['hourly']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    base=deepcopy(hourly.points[0]);base.precipitation_mm=8
    hourly.points=[base,deepcopy(base)]
    weather=WeatherContextResponse(status='missing',requested_start=base.precipitation_interval_start,requested_end=base.precipitation_interval_end,values=[],limitations=[])
    result=explain_forecast('Khoảng này có mưa không?',weather,hourly)
    assert '16 mm' not in result['main_answer']


@pytest.fixture(scope='module')
def database():
    engine=create_engine('sqlite://');Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.mark.parametrize('case',CASES,ids=[c['case_id'] for c in CASES])
def test_varied_weather_questions_use_data_without_granting_new_actions(database,case):
    request=ChatRequest(**case['input'])
    packet=dict(claims=[],topics=[],question=request.question,crop_id=request.crop,missing_topics=[])
    with Session(database) as session:
        response=ChatService(session).evaluate_canonical_context(request,reference_time=CLOCK,
            weather=WeatherContextResponse(**case['weather']),
            hourly=HourlyWeatherContextResponse(**case['hourly']) if case['hourly'] else None,
            reference_packet=packet).model_dump(mode='json')
    result=checks(case,response)
    assert all(result.values()),result
    facts=response['advisory_sections']['weather_explanation']['facts']
    assert all(f['source'] for f in facts)
    if case['scenario']=='ssr_night_mos':
        fact=next(f for f in facts if f['metric']=='solar')
        assert fact['value']==60 and fact['derived_mean_w_m2']==pytest.approx(60/21600)
        assert all(t in response['answer'] for t in ('19:00','01:00','J/m²','giờ kết thúc'))
    if case['scenario']=='solar_hour_night':
        assert 'đang là ban đêm nên không có nắng' in response['answer']
        assert 'không có năng lượng nắng' not in response['answer']
    if case['scenario']=='missing_solar':
        assert '30 °C' in response['answer'] and 'Riêng bức xạ' in response['answer']


@pytest.mark.parametrize('question,hour,instant',[
    ('SSR lúc 1 giờ sáng mai bằng bao nhiêu?',1,True),
    ('Nhiệt độ lúc 1h sáng mai thế nào?',1,True),
    ('Bức xạ lúc 13 giờ mai là gì?',13,True),
    ('Gió lúc 1 giờ chiều mai thế nào?',13,True),
    ('Ngày mai lúc 1 giờ sáng có nên tưới không?',1,False),
])
def test_single_clock_is_not_replaced_by_a_generic_morning(question,hour,instant):
    parsed=ChatService._local_understanding(question,CLOCK,afternoon_start_hour=12,afternoon_end_hour=18)
    target=datetime(2026,11,29,hour,tzinfo=LOCAL_TZ)
    assert parsed.time_start==(target-timedelta(hours=1) if instant else target)
    assert parsed.time_end==(target if instant else target+timedelta(hours=1))


@pytest.mark.parametrize('minute',[0,15,30,59])
def test_requested_provider_count_actually_contains_the_last_hour(minute):
    reference=CLOCK.replace(hour=11,minute=minute)
    end=CLOCK.replace(day=29,hour=1,minute=0)
    count=ChatService._hourly_hours_for_window(end,reference,168)
    provider_start=reference.replace(minute=0,second=0,microsecond=0)
    provider_points=[provider_start+timedelta(hours=i) for i in range(count)]
    assert end in provider_points
    assert provider_points[-1]==end  # exact-hour query: no arbitrary padding


def test_net_and_incoming_radiation_are_not_exchanged_or_summed():
    net=deepcopy(CASES[0]);incoming=next(c for c in CASES if c['case_id']=='cai_xanh-solar_hour_night')
    hourly=HourlyWeatherContextResponse(**incoming['hourly'])
    hourly.points[0].shortwave_radiation_w_m2=999
    result=explain_forecast(net['input']['question'],WeatherContextResponse(**net['weather']),hourly)
    text=result['main_answer']+' '.join(result['reasons'])
    assert '60 J/m²' in text and '999' not in text
    assert {f['variable'] for f in result['facts'] if f['metric']=='solar'}=={'incoming_shortwave','net_solar'}


def test_forecast_number_changes_change_the_explanation_not_the_user_assertion():
    case=CASES[0];weather=WeatherContextResponse(**case['weather'])
    first=explain_forecast('SSR 999 lúc 1 giờ sáng mai?',weather,None)
    weather.values[0].corrected_value=600
    second=explain_forecast('SSR 999 lúc 1 giờ sáng mai?',weather,None)
    assert '60 J/m²' in first['main_answer'] and '600 J/m²' in second['main_answer']
    assert '999' not in first['main_answer']+second['main_answer']
    assert second['facts'][0]['derived_mean_w_m2']==pytest.approx(10*first['facts'][0]['derived_mean_w_m2'])


def test_explicit_one_am_uses_one_am_temperature_not_the_first_provider_point():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-temperature')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    previous=deepcopy(hourly.points[0]);previous.valid_time-=timedelta(hours=1);previous.temperature_c=19
    hourly.points.insert(0,previous)
    result=explain_forecast(case['input']['question'],weather,hourly)
    assert '30 °C' in result['main_answer'] and '19 °C' not in result['main_answer']
    assert len(result['facts'])==1


def test_day_temperature_range_uses_all_points_not_only_the_first_hour():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-temperature')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    earlier=deepcopy(hourly.points[0]);earlier.valid_time-=timedelta(hours=1);earlier.temperature_c=19
    hourly.points.insert(0,earlier)
    result=explain_forecast('Nhiệt độ ngày mai thế nào?',weather,hourly)
    assert '19–30 °C' in result['main_answer']


def test_stale_mos_does_not_mislabel_fresh_hourly_companion_data_as_stale():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-missing_solar')
    weather=WeatherContextResponse(**case['weather']);weather.status='stale'
    hourly=HourlyWeatherContextResponse(**case['hourly'])
    result=explain_forecast(case['input']['question'],weather,hourly)
    assert '30 °C' in result['main_answer']
    assert all('đã cũ' not in n for n in result['notes'])


def test_out_of_window_and_nonfinite_points_do_not_become_explanations():
    case=deepcopy(next(c for c in CASES if c['case_id']=='cai_xanh-temperature'))
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    hourly.points[0].valid_time+=timedelta(days=1)
    assert not explain_forecast(case['input']['question'],weather,hourly)['facts']
    hourly.points[0].valid_time-=timedelta(days=1);hourly.points[0].temperature_c=float('nan')
    assert not explain_forecast(case['input']['question'],weather,hourly)['facts']


def test_weather_value_query_without_crop_needs_neither_corpus_nor_decision_engine(database,monkeypatch):
    import asyncio
    from app.core.config import get_settings
    from app.services.agronomy.canonical_reference import CanonicalReferenceRetriever
    from app.services.agronomy.decision import AgronomicDecisionEngine
    from app.schemas.weather import ForecastValueResponse
    def forbidden(*a,**kw):pytest.fail('A Weather value query does not need crop knowledge')
    monkeypatch.setattr(CanonicalReferenceRetriever,'search',forbidden)
    monkeypatch.setattr(AgronomicDecisionEngine,'evaluate',forbidden)
    settings=get_settings()
    monkeypatch.setattr(settings,'rag_v2_enabled',True)
    monkeypatch.setattr(settings,'rag_canonical_reference_enabled',True)
    def forecast(_self,lat,lon,start,end):
        return WeatherContextResponse(status='available',limitations=[],requested_start=start,requested_end=end,
            source='synthetic_evaluation_mos',values=[ForecastValueResponse(target='ssr',raw_value=60,corrected_value=60,
                unit='J m**-2',valid_time=end,interval_start=end-timedelta(hours=6),interval_end=end,
                lead_time_hours=24,quality_flags={})]),0
    monkeypatch.setattr(ChatService,'_timed_weather',forecast)
    monkeypatch.setattr(ChatService,'_timed_hourly_weather',lambda *a:(None,0))
    request=ChatRequest(question='SSR lúc 1 giờ sáng mai giải thích sao?',latitude=14.25,longitude=109.,rag_version='v2')
    with Session(database) as session:
        response=asyncio.run(ChatService(session).respond(request))
        assert response.status=='answered' and response.crop is None and response.trace_id
        assert '60 J/m²' in response.answer and '01:00' in response.answer
        assert 'Cần xác định cây' not in response.answer


def test_shading_question_keeps_radiation_even_when_engine_already_explains_temperature(database,monkeypatch):
    import app.services.chat.service as chat_module
    case=next(c for c in CASES if c['case_id']=='cai_cuc-solar_hour_day')
    request=ChatRequest(**{**case['input'],'question':'Chiều mai có cần che nắng cải cúc không?'})
    packet=dict(claims=[],topics=['LIGHT'],question=request.question,crop_id=request.crop,missing_topics=[])
    monkeypatch.setattr(chat_module.AgronomicDecisionEngine,'evaluate',lambda *a,**kw:{'status':'reference'})
    monkeypatch.setattr(chat_module,'advisory_sections',lambda *a,**kw:dict(
        main_answer='Kiểm tra điều kiện cây.',reasons=[],sources=[],steps=[],conditional_references=[]))
    monkeypatch.setattr(chat_module,'build_explanation',lambda *a,**kw:{'existing_temperature':True})
    monkeypatch.setattr(chat_module,'explanation_sections',lambda sections,*a:sections)
    with Session(database) as session:
        response=ChatService(session).evaluate_canonical_context(request,reference_time=CLOCK,
            weather=WeatherContextResponse(**case['weather']),hourly=HourlyWeatherContextResponse(**case['hourly']),
            reference_packet=packet)
    assert '60 W/m²' in response.answer
    assert '12:00–13:00' in response.answer
    assert response.advisory_sections['weather_explanation']['metric_reasons']['solar']


@pytest.mark.parametrize('code,words',[(0,'trời quang'),(1,'trời ít mây'),(2,'trời có mây'),(3,'trời nhiều mây'),
    (45,'sương mù'),(61,'mưa nhẹ'),(63,'mưa vừa'),(65,'mưa to'),(80,'mưa rào nhẹ'),(81,'mưa rào vừa'),(95,'dông')])
def test_solar_answer_describes_provider_weather_and_same_hour_companions(code,words):
    case=next(c for c in CASES if c['case_id']=='cai_xanh-solar_hour_night')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    p=hourly.points[0];p.weather_code=code;p.cloud_cover_percent={0:0,1:10,2:50}.get(code,100);p.temperature_c=22.9
    p.relative_humidity_percent=99;p.precipitation_mm=2.9
    result=explain_forecast(case['input']['question'],weather,hourly)
    text=result['main_answer']
    assert words in text and all(v in text for v in ('22,9 °C','99%','2,9 mm','Mây','00:00–01:00'))
    assert 'đang là ban đêm' in text and 'năng lượng nắng' not in text
    assert any(f['metric']=='condition' and f['value']==code for f in result['facts'])


def test_zero_radiation_alone_does_not_invent_clouds_coolness_or_rain():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-solar_hour_night')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    hourly.points[0].temperature_c=38
    result=explain_forecast(case['input']['question'],weather,hourly)
    text=result['main_answer']
    assert '38 °C' in text and 'không mưa' in text
    assert not any(v in text for v in ('nhiều mây','mát mẻ','che nắng','âm u'))


def test_companion_weather_never_comes_from_a_different_clock_or_stale_context():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-solar_hour_night')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    earlier=deepcopy(hourly.points[0]);earlier.valid_time-=timedelta(hours=1)
    earlier.temperature_c=19;earlier.weather_code=65;earlier.cloud_cover_percent=100
    hourly.points.insert(0,earlier)
    result=explain_forecast(case['input']['question'],weather,hourly)
    assert '19 °C' not in result['main_answer'] and 'mưa to' not in result['main_answer']
    hourly.status='stale'
    assert not explain_forecast(case['input']['question'],weather,hourly)['facts']


def test_cloud_question_uses_actual_cloud_cover_without_turning_it_into_shade_advice():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-solar_hour_day')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    hourly.points[0].cloud_cover_percent=100;hourly.points[0].weather_code=3
    result=explain_forecast('Mây lúc 13 giờ mai thế nào?',weather,hourly)
    assert 'trời nhiều mây' in result['main_answer'] and 'Mây phủ kín' in result['main_answer']
    assert 'che nắng' not in result['main_answer']


def test_night_opening_is_weather_first_and_incoming_is_still_not_net_ssr():
    case=next(c for c in CASES if c['case_id']=='cai_xanh-solar_hour_night')
    weather=WeatherContextResponse(**case['weather']);hourly=HourlyWeatherContextResponse(**case['hourly'])
    hourly.points[0].weather_code=81
    result=explain_forecast('SSR lúc 1 giờ sáng mai là gì?',weather,hourly)
    assert result['main_answer'].startswith('Lúc này đang là ban đêm')
    assert 'mưa rào vừa' in result['main_answer']
    assert 'năng lượng' not in result['main_answer'] and 'SSR' not in result['main_answer']
    assert '0 W/m²' in ' '.join(result['reasons'])
    assert any('khác với SSR thuần' in n for n in result['notes'])

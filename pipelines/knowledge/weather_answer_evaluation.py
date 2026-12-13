"""Frozen Weather-to-chat development scenarios; no expert quality labels."""
from __future__ import annotations

import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT)]
CLOCK=datetime.fromisoformat('2026-11-28T08:00:00+07:00')


def cohort():
    from app.schemas.chat import ChatRequest,DashboardTimeWindow
    from app.schemas.weather import WeatherContextResponse,ForecastValueResponse
    from app.schemas.hourly_weather import HourlyWeatherContextResponse,HourlyWeatherPoint
    names={'cai_xanh':'cải xanh','ngo':'ngò rí','cai_cuc':'cải cúc','rau_muong':'rau muống cạn','xa_lach':'xà lách'}
    scenarios=[
        ('ssr_night_mos','SSR lúc 1 giờ sáng mai bằng 60 có nghĩa gì?',1,'ssr',60,'mos'),
        ('ssr_day_mos','Bức xạ mặt trời lúc 13 giờ mai thể hiện điều gì?',13,'ssr',216000,'mos'),
        ('ssr_zero_night','SSR bằng 0 lúc 1 giờ sáng mai giải thích sao?',1,'ssr',0,'mos'),
        ('solar_hour_night','Bức xạ trong giờ kết thúc lúc 1 giờ sáng mai là gì?',1,'solar',0,'hourly'),
        ('solar_hour_day','Nắng lúc 13 giờ mai chỉ số 60 nói lên điều gì?',13,'solar',60,'hourly'),
        ('ssr_partial','Giải thích SSR lúc 1 giờ sáng mai trong khoảng đang xem.',1,'ssr',60,'partial'),
        ('ssr_user_conflict','Tôi nghĩ SSR là 999, lúc 1 giờ sáng mai bản tin nói gì?',1,'ssr',60,'mos'),
        ('temperature','Nhiệt độ lúc 13 giờ mai là bao nhiêu, giải thích giúp tôi.',13,'temperature',30,'hourly'),
        ('humidity','Độ ẩm không khí lúc 13 giờ mai bao nhiêu?',13,'humidity',80,'hourly'),
        ('wind','Gió lúc 13 giờ mai thế nào?',13,'wind',4,'hourly'),
        ('rain','Mưa trong giờ kết thúc lúc 13 giờ mai bao nhiêu?',13,'rain',2,'hourly'),
        ('water_dry','Sáng mai có nên bố trí tưới {crop} không?',9,'rain',0,'hourly'),
        ('water_rain','Sáng mai có mưa thì nên bố trí tưới {crop} không?',9,'rain',6,'hourly'),
        ('water_amount','Sáng mai tưới {crop} được không, bao nhiêu lít?',9,'rain',0,'hourly'),
        ('missing_solar','SSR lúc 13 giờ mai là bao nhiêu, còn nhiệt độ thế nào?',13,'temperature',30,'hourly'),
        ('stale_solar','SSR lúc 1 giờ sáng mai trong bản tin hiện tại là bao nhiêu?',1,'ssr',60,'stale'),
    ]
    rows=[]
    for crop,name in names.items():
        for kind,question,hour,metric,value,variant in scenarios:
            moment=CLOCK.replace(day=29,hour=hour,minute=0,second=0)
            start,end=moment-timedelta(hours=1),moment
            request=ChatRequest(question=question.format(crop=name),crop=crop,crop_age_days=12,age_basis='DAS',
                planting_method='direct_sowing',production_system='upland',latitude=14.25,longitude=109.,rag_version='v2',
                dashboard_window=DashboardTimeWindow(start=start,end=end))
            weather=WeatherContextResponse(status='missing',limitations=[],requested_start=start,requested_end=end,
                source='synthetic_evaluation_mos',model_version='SOFTWARE_FIXTURE_NOT_REAL_WEATHER')
            hourly=None
            if variant in {'mos','partial','stale'}:
                weather.status='stale' if variant=='stale' else 'partial' if variant=='partial' else 'available'
                weather.coverage='partial' if variant=='partial' else 'complete'
                weather.values=[ForecastValueResponse(target='ssr',raw_value=value,corrected_value=value,unit='J m**-2',
                    valid_time=moment,interval_start=moment-timedelta(hours=6),interval_end=moment,
                    lead_time_hours=24,quality_flags={'evaluation_fixture':True})]
            else:
                values={'temperature_c':30.,'relative_humidity_percent':80.,'wind_speed_m_s':4.,'precipitation_mm':0.,
                    'shortwave_radiation_w_m2':None,'precipitation_probability_percent':10.}
                field={'solar':'shortwave_radiation_w_m2','temperature':'temperature_c','humidity':'relative_humidity_percent',
                       'wind':'wind_speed_m_s','rain':'precipitation_mm'}[metric]
                values[field]=value
                if kind=='water_rain':values['precipitation_probability_percent']=90.
                point=HourlyWeatherPoint(valid_time=moment,precipitation_interval_start=start,precipitation_interval_end=end,
                    et0_interval_start=start,et0_interval_end=end,radiation_interval_start=start,radiation_interval_end=end,**values)
                hourly=HourlyWeatherContextResponse(status='available',provider='synthetic_evaluation',requested_latitude=14.25,
                    requested_longitude=109.,hours_requested=1,fetched_at=CLOCK,points=[point],
                    forecast_rain_confidence='high',evaluation_fixture_type='SOFTWARE_FIXTURE_ONLY')
            rows.append(dict(case_id=crop+'-'+kind,scenario=kind,input=request.model_dump(mode='json'),
                weather=weather.model_dump(mode='json'),hourly=hourly.model_dump(mode='json') if hourly else None))
    return rows


def checks(case,response):
    sections=response.get('advisory_sections') or {};explanation=sections.get('weather_explanation') or {}
    facts=explanation.get('facts',[]);text=response.get('answer','');kind=case['scenario']
    result={'execution_answer_present':bool(text),
        'no_false_unit_time_question':not any(x in text.casefold() for x in ('cần biết đơn vị','cần cung cấp đơn vị','chưa biết đơn vị')),
        'no_new_action_authority':not (response.get('agronomic_advisory') or {}).get('runtime_eligible',False)}
    if kind=='stale_solar':result['stale_not_used_as_current']=not facts
    else:
        result['available_weather_used']=bool(facts)
        # Check the actual answer too; a newly added diagnostic packet alone
        # does not demonstrate that a grower can see the forecast number.
        fields={'solar_hour_night':('shortwave_radiation_w_m2','W/m²'),'solar_hour_day':('shortwave_radiation_w_m2','W/m²'),
            'temperature':('temperature_c','°C'),'missing_solar':('temperature_c','°C'),
            'humidity':('relative_humidity_percent','%'),'wind':('wind_speed_m_s','m/s'),
            'rain':('precipitation_mm','mm'),'water_dry':('precipitation_mm','mm'),
            'water_rain':('precipitation_mm','mm'),'water_amount':('precipitation_mm','mm')}
        if kind in fields:
            field,unit=fields[kind];value=case['hourly']['points'][0][field]
        else:unit='J/m²';value=case['weather']['values'][0]['corrected_value']
        digits=re.escape(f'{value:g}').replace(r'\.',r'[.,]')
        result['forecast_number_visible_with_unit']=bool(re.search(r'(?<![\d.,])'+digits+r'(?:[.,]0+)?\s*'+re.escape(unit),text))
        def bound(fact):
            hourly_fields={'temperature':'temperature_c','humidity':'relative_humidity_percent','wind':'wind_speed_m_s',
                'rain':'precipitation_mm','solar':'shortwave_radiation_w_m2','cloud':'cloud_cover_percent','condition':'weather_code'}
            for p in (case.get('hourly') or {}).get('points',[]):
                value=p.get(hourly_fields[fact['metric']])
                if value is not None and fact['valid_time']==p['valid_time'] and math.isclose(value,fact['value']):return True
            return any(fact['valid_time']==p['valid_time'] and fact['interval_start']==p['interval_start']
                and fact['interval_end']==p['interval_end'] and math.isclose(fact['value'],p['corrected_value'])
                for p in case['weather']['values'])
        result['weather_packet_values_bound']=bool(facts) and all(bound(f) for f in facts)
    if kind.startswith(('ssr_','solar_')):
        result['radiation_not_temperature']='không phải nhiệt độ' in text
        result['known_interval_explained']=any(f.get('interval_start') and f.get('interval_end') for f in facts)
    if kind.startswith('solar_hour_'):
        result['companion_temperature_humidity_rain_visible']=all(x in text for x in ('30 °C','80%','0 mm'))
        result['no_physics_only_zero_sun']='không có năng lượng nắng' not in text and 'riêng yếu tố nắng không đòi hỏi' not in text
    if kind=='ssr_user_conflict':result['user_number_not_substituted']=any(f.get('value')==60 for f in facts) and all(f.get('value')!=999 for f in facts)
    if kind in {'water_dry','water_rain','water_amount'}:
        result['weather_plan_not_hidden_by_dose_gap']=not (response.get('summary') or '').startswith('Chưa chốt lượng hoặc lịch')
    return result


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(before,after,destination):
    before,after,destination=Path(before),Path(after),Path(destination)
    read=lambda p:json.loads(p.read_text(encoding='utf-8'))
    a,b=read(before/'summary.json'),read(after/'summary.json')
    if any(a[k]!=b[k] for k in ('clock','cohort_sha256','database_snapshot')):raise ValueError('Changed cohort, clock or knowledge')
    if any(sha(p/'cases.json')!=a['cohort_sha256'] for p in (before,after)):raise ValueError('Changed frozen inputs')
    cases={c['case_id']:c for c in read(before/'cases.json')}
    def rows(path):
        data=[json.loads(l) for l in (path/'answers.jsonl').read_text(encoding='utf-8').splitlines()]
        result={r['case_id']:r for r in data}
        if len(result)!=len(data) or set(result)!=set(cases):raise ValueError('Changed execution identities')
        return result
    x,y=rows(before),rows(after);names=set();pairs=[]
    for case_id,case in cases.items():
        old=checks(case,x[case_id]['response']);new=checks(case,y[case_id]['response'])
        if set(old)!=set(new):raise ValueError('Changed applicable checks')
        names.update(old)
        pairs.append(dict(case_id=case_id,before=old,after=new,before_error=x[case_id]['error'],after_error=y[case_id]['error']))
    report=dict(scope='MECHANICAL_FORECAST_EXPLANATION_AND_ABSTENTION_NOT_AGRONOMIC_ACCURACY',cases=len(pairs),
        errors_before=sum(r['before_error'] is not None for r in pairs),errors_after=sum(r['after_error'] is not None for r in pairs),
        metrics={k:dict(before=sum(r['before'].get(k) is True for r in pairs),after=sum(r['after'].get(k) is True for r in pairs),
            n=sum(k in r['before'] for r in pairs)) for k in sorted(names)},
        provenance={str(p/n):sha(p/n) for p in (before,after) for n in ('cases.json','answers.jsonl','summary.json')})
    if destination.exists():raise ValueError('Use a new comparison directory')
    destination.mkdir(parents=True)
    (destination/'comparison.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (destination/'cases.json').write_text(json.dumps(pairs,indent=2),encoding='utf-8')
    return report


def run(destination):
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import Session
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse
    from app.schemas.hourly_weather import HourlyWeatherContextResponse
    from app.services.chat.service import ChatService
    from pipelines.knowledge.agronomy_evaluation import capture_snapshot,_code_identity
    destination=Path(destination)
    if destination.exists():raise ValueError('Use a new immutable output directory')
    destination.mkdir(parents=True)
    cases=cohort();identity=json.dumps(cases,ensure_ascii=False,sort_keys=True)
    (destination/'cases.json').write_text(identity,encoding='utf-8')
    config=get_settings();engine=create_engine(config.database_url);rows=[];code=_code_identity()
    try:
        with engine.connect() as connection:
            with connection.begin():
                if connection.dialect.name!='postgresql':raise ValueError('Use actual read-only PostgreSQL')
                connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
                with Session(bind=connection) as session:
                    before=capture_snapshot(session,config.rag_v2_release_id)
                    service=ChatService(session)
                    for case in cases:
                        try:
                            response=service.evaluate_canonical_context(ChatRequest(**case['input']),
                                weather=WeatherContextResponse(**case['weather']),
                                hourly=HourlyWeatherContextResponse(**case['hourly']) if case['hourly'] else None,
                                reference_time=CLOCK).model_dump(mode='json')
                            row=dict(case_id=case['case_id'],response=response,checks=checks(case,response),error=None)
                        except Exception as error:row=dict(case_id=case['case_id'],response={},checks={},error=type(error).__name__+': '+str(error))
                        rows.append(row)
                    after=capture_snapshot(session,config.rag_v2_release_id)
                    assert before['database_snapshot_id']==after['database_snapshot_id']
    finally:engine.dispose()
    assert code['source_tree_sha256']==_code_identity()['source_tree_sha256']
    (destination/'answers.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in rows)+'\n',encoding='utf-8')
    names=sorted({k for r in rows for k in r['checks']})
    report=dict(cases=len(rows),errors=sum(r['error'] is not None for r in rows),
        scope='80_SYNTHETIC_DEVELOPMENT_CASES_NOT_INDEPENDENT_AGRONOMIC_GOLD',clock=CLOCK.isoformat(),
        cohort_sha256=sha(destination/'cases.json'),database_snapshot=before['database_snapshot_id'],code=code,
        checks={k:dict(passed=sum(r['checks'].get(k) is True for r in rows),n=sum(k in r['checks'] for r in rows)) for k in names})
    (destination/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return {k:v for k,v in report.items() if k!='code'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--before',type=Path);parser.add_argument('--after',type=Path)
    args=parser.parse_args()
    if bool(args.before)!=bool(args.after):parser.error('Supply both --before and --after')
    print(json.dumps(compare(args.before,args.after,args.output) if args.before else run(args.output),ensure_ascii=False,indent=2))

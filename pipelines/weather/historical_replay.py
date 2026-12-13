"""Real cached HTTP/RAG/Decision acceptance, distinct from fixture unit tests.

No data acquisition, weather-model forward/training, evaluation/bootstrap or DB writes.
The opt-in serving container reuses existing images/config and offline E5 cache.
"""
from pathlib import Path
from datetime import datetime,timedelta
import argparse
import csv
import hashlib
import json
import subprocess
import time
from urllib.request import Request,urlopen
from urllib.error import HTTPError

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
PREFIX='/api/research/weather/surface15d'
COMMON=ROOT/'reports/weather_ai/probability_common_runs/phase7_probability_common_v1_20261124_run01'


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for b in iter(lambda:stream.read(2**20),b''):h.update(b)
    return h.hexdigest()


def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False,default=str)+'\n',encoding='utf-8')


def serve(name):
    if not name.startswith('agro-historical-replay-'):raise ValueError('Dedicated research container name required')
    backend=json.loads(subprocess.check_output(['docker','inspect','agro-weather-backend-1']))[0]
    command=['docker','run','-d','--name',name,'--pull','never','--network',backend['HostConfig']['NetworkMode'],
        '-p','127.0.0.1:8011:8011','-v',str(ROOT)+':/workspace:ro',
        '-v','agro-weather_hf_cache:/home/app/.cache/huggingface:ro','--workdir','/workspace']
    overrides=dict(PYTHONPATH='/workspace/backend:/workspace',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
        WEATHER_AI_SHADOW_API_ENABLED='true',WEATHER_AI_FORECAST_ENGINE='accepted_frozen_l8',
        WEATHER_AI_RESEARCH_RAG='published_readonly',TOKENIZERS_PARALLELISM='false',OMP_NUM_THREADS='4')
    # Do not print or persist inherited credentials. Override image entrypoint
    # so no production migrations, seeds or scheduler can run in this process.
    for item in backend['Config']['Env']:
        if item.split('=',1)[0] not in overrides:command+=['-e',item]
    for key,value in overrides.items():command+=['-e',key+'='+value]
    command+=['--entrypoint','python','agro-weather-pipeline:latest','-m','uvicorn',
        'app.services.weather.surface_shadow:dev_app_factory','--factory','--host','0.0.0.0','--port','8011']
    result=subprocess.run(command,capture_output=True,text=True)
    if result.returncode:raise RuntimeError('Research container start failed; inspect Docker status without logging credentials')
    print(json.dumps(dict(container=name,id=result.stdout.strip(),url='http://127.0.0.1:8011',production_changed=False)))


def verify(base,out):
    from urllib.parse import urlencode
    from pipelines.weather import surface_forecast as f
    out=Path(out);out.mkdir(parents=True,exist_ok=True);checks=[];timings=[]
    def check(name,ok):
        checks.append(dict(check=name,status='PASS' if bool(ok) else 'FAIL'))
        if not ok:raise AssertionError(name)
    def request(path,body=None,expected=200):
        started=time.perf_counter()
        req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
        try:
            with urlopen(req,timeout=180) as response:status=response.status;data=json.load(response)
        except HTTPError as error:status=error.code;data=json.loads(error.read())
        timings.append(dict(path=path.split('?')[0],method=req.get_method(),status=status,seconds=time.perf_counter()-started,scope='actual cached HTTP chain;not base-model inference'))
        if status!=expected:write(out/'unexpected_http_response.json',dict(path=path,status=status,body=data))
        check('HTTP '+str(expected)+' '+path.split('?')[0],status==expected)
        return data
    try:
        catalog=request(PREFIX+'/runs');write(out/'catalog.json',catalog)
        scope=request(PREFIX+'/knowledge-scope');write(out/'knowledge_scope.json',scope)
        check('real release scope available',scope.get('release_id')=='agro_v2_r1' and len(scope.get('crops',[]))==5)
        check('real readonly PostgreSQL and Qdrant',scope['dependency_evidence']['postgres_read_only'] and scope['dependency_evidence']['qdrant_collection_exists'])
        cases=[]
        for role,info in catalog['roles'].items():
            # First/last 00Z origins, chosen by identity, never by errors.
            hours=np.load(COMMON/'data'/role/'origin_hour.npy',allow_pickle=False)
            for tag,hour in [('first',int(hours[0])),('last',int(hours[-1]))]:
                issue=datetime.fromtimestamp(hour*3600,__import__('datetime').timezone.utc)
                params=dict(run_id='surface_l8_'+role+'_'+str(hour),latitude=14.75 if tag=='first' else 13.5,
                    longitude=108.75 if tag=='first' else 109.25,start=issue.isoformat(),end=(issue+timedelta(hours=360)).isoformat())
                path=PREFIX+'?'+urlencode(params);doc=request(path);full=request(PREFIX+'/contract?'+urlencode({'run_id':params['run_id']}))
                stem=role+'_'+tag;write(out/'responses'/(stem+'.json'),doc);write(out/'responses'/(stem+'_contract.json'),full)
                check(stem+' retrospective only',doc['mode']=='retrospective' and doc['forecast_metadata']['available_at'] is None and not doc['agronomic_use_allowed'])
                check(stem+' point420/seven targets',len(doc['display_context']['values'])==420 and set(r['target'] for r in doc['display_context']['values'])==set(f.TARGETS))
                bank=doc['uncertainty']['values'];check(stem+' quantile60',len(bank)==60)
                for row in doc['display_context']['values']:
                    lead=row['lead_time_hours'];target=row['target'];lo,hi=f.interval(issue,lead,target)
                    utc=lambda value:datetime.fromisoformat(value.replace('Z','+00:00'))
                    check(stem+' time/unit '+target+' '+str(lead),utc(row['valid_time'])==hi and utc(row['interval_start'])==lo and utc(row['interval_end'])==hi and row['unit']==f.UNITS[f.TARGETS.index(target)])
                check(stem+' ge10null50',all(r['rain_exceedance'][3] is None for r in bank[:50]) and all(r['rain_exceedance'][3] is not None for r in bank[50:]))
                ix=int(np.flatnonzero(hours==hour)[0]);folder=COMMON/'data'/role
                for key,name,shape in [('values','point',(60,7,6,3)),('quantiles','Q_selected',(60,7,6,3,3))]:
                    cached=np.load(folder/(name+'.npy'),mmap_mode='r',allow_pickle=False)
                    actual=full['point']['values'] if key=='values' else full[key]
                    check(stem+' exact accepted '+name,np.array_equal(np.asarray(actual),cached[ix].reshape(shape)))
                    del cached
                check(stem+' common authority',full['benchmark_support']['origin_hour']==hour)
                derived=doc['derived']['values'];check(stem+' RH/wind60',len(derived)==60 and all(r['relative_humidity_percent'] is not None and 0<=r['relative_humidity_percent']<=100 and r['wind_speed_10m_m_s']>=0 for r in derived))
                rows={(r['target'],r['lead_time_hours']):r['corrected_value'] for r in doc['display_context']['values']}
                for r in derived:
                    lead=r['lead_hours'];temp=rows['2t',lead]-273.15;dew=rows['2d',lead]-273.15
                    rh=100*np.exp(17.27*dew/(dew+237.3)-17.27*temp/(temp+237.3))
                    check(stem+' derived '+str(lead),np.isclose(r['relative_humidity_percent'],rh,atol=1e-8) and np.isclose(r['wind_speed_10m_m_s'],np.hypot(rows['10u',lead],rows['10v',lead])))
                check(stem+' rain complete intervals',np.isclose(doc['derived']['rain_total_mm'],sum(v for (target,_),v in rows.items() if target=='tp')))
                check(stem+' ET0ETc abstain',doc['derived']['ET0']['value'] is None and doc['derived']['ETc']['value'] is None)
                cases.append(dict(role=role,tag=tag,params=params,stem=stem))
        request(PREFIX+'?'+urlencode({**cases[0]['params'],'run_id':'missing_origin'}),expected=404)
        request(PREFIX+'?'+urlencode({**cases[0]['params'],'latitude':14.6}),expected=422)
        request(PREFIX+'?'+urlencode({**cases[0]['params'],'end':(datetime.fromisoformat(cases[0]['params']['start'])+timedelta(hours=366)).isoformat()}),expected=422)
        partial=request(PREFIX+'?'+urlencode({**cases[0]['params'],'start':(datetime.fromisoformat(cases[0]['params']['start'])+timedelta(hours=1)).isoformat()}))
        check('partial6h rain not apportioned',partial['derived']['rain_total_mm'] is None and partial['forecast_metadata']['partial_intervals']>0)
        historical='historical_exploratory_2025_2026';folder=COMMON/'data'/historical
        h=np.load(folder/'origin_hour.npy',allow_pickle=False);m=np.load(folder/'common_mask.npy',allow_pickle=False)
        zero_hours=h[~m.any(axis=(1,2,3))]
        check('two zero-support origins retained',len(zero_hours)==2)
        for hour in zero_hours:
            run='surface_l8_'+historical+'_'+str(int(hour));zero=request(PREFIX+'/contract?'+urlencode({'run_id':run}))
            check('zero comparison mask not zero AI forecasts',zero['benchmark_support']['common_target_values']==0 and np.any(np.asarray(zero['point']['values'])!=0))
            write(out/'responses'/('zero_common_'+str(hour)+'.json'),zero)
        agricultural=[]
        for crop in scope['crops']:
            observations=[r for r in crop['records'] if (r.get('observation') or {}).get('age_basis') in ['DAS','DAT','DAC'] and (r.get('observation') or {}).get('age_min_days') is not None]
            record=observations[0] if observations else None;observation=record['observation'] if record else {}
            body=dict(question='Nhiet do, do am, gio, buc xa va mua trong du bao nay co gioi han gi doi voi cay trong?',
                crop=crop['crop'],production_system='upland',rag_version='v2',advisory_usage_mode='reference',
                age_basis=observation.get('age_basis'),crop_age_days=observation.get('age_min_days'))
            for case in [cases[0],cases[2]]:
                advice=request(PREFIX+'/advisory?'+urlencode(case['params']),body)
                write(out/'responses'/(case['role']+'_'+crop['crop']+'_advisory.json'),advice)
                check('actual Decision '+crop['crop'],not advice['decision_engine_status'].startswith('NOT_AVAILABLE'))
                check('all weather diagnostics enter Decision '+crop['crop'],len(advice['research_observation_counts'])==9 and all(n==60 for n in advice['research_observation_counts'].values()))
                check('no invented actions '+crop['crop'],not advice['selected_care_actions'] and not advice['rain_warnings'] and advice['irrigation_amount'] is None)
                agricultural.append(dict(crop=crop['crop'],role=case['role'],age_basis=body['age_basis'],age_days=body['crop_age_days'],
                    age_source_fact_id=record['fact_id'] if record else None,age_source_review=record['review_status'] if record else None,
                    stage_knowledge_available=bool(crop['stages']),retrieval_status=advice['retrieval_status'],retrieval_failure_type=advice['retrieval_failure_type'],
                    references=len(advice['references']),decision_status=advice['decision_engine_status'],growth_stage=advice['decision_trace'].get('growth_stage'),
                    software_status='REAL_DEPENDENCIES_CALLED',agronomic_approval=False))
        write(out/'agricultural_cases.json',agricultural);write(out/'cases.json',cases)
        # Invalid scope must fail/abstain, not fall back to V1 or invented ages.
        invalid=request(PREFIX+'/advisory?'+urlencode(cases[0]['params']),dict(question='rain',crop='rau_muong',production_system='aquatic',age_basis='DAS',crop_age_days=10))
        check('unsupported system abstains',invalid['retrieval_status']=='NOT_AVAILABLE_RETRIEVAL_FAILED' and not invalid['selected_care_actions'])
        write(out/'responses/unsupported_system.json',invalid)
        request(PREFIX+'/advisory?'+urlencode(cases[0]['params']),dict(question='rain',crop='banana'),expected=422)
        result=dict(status='HISTORICAL_REPLAY_SOFTWARE_PASS',operational_GO=False,agronomic_GO=False,training=False,model_inference=False,
            model_inference_scope='weather forecasting models only',weather_model_inference=False,rag_embedding_inference=True,
            scientific_evaluation=False,mocked_RAG=False,roles_separate=True,live_RAG_successes=sum(r['retrieval_status']=='REFERENCES_RETURNED' for r in agricultural),
            agricultural_cases=len(agricultural),missing_stage_crops=[r['crop'] for r in scope['crops'] if not r['stages']])
        write(out/'receipt.json',result)
    except Exception as error:
        write(out/'receipt.json',dict(status='INCOMPLETE',error_type=type(error).__name__,error=str(error)[:250],operational_GO=False,mocked_RAG=False));raise
    finally:
        write(out/'checks.json',checks);write(out/'timings.json',timings)
    print(json.dumps(result))


def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('serve');p.add_argument('--name',default='agro-historical-replay-20261125')
    p=sub.add_parser('verify');p.add_argument('--base-url',default='http://127.0.0.1:8011');p.add_argument('--destination',type=Path,required=True)
    p=sub.add_parser('ui');p.add_argument('--destination',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='serve':serve(args.name)
    elif args.command=='verify':verify(args.base_url,args.destination)
    else:verify_ui(args.destination)


def verify_ui(destination):
    """One private headless Chrome, actual API; no route mocks or fixtures."""
    from playwright.sync_api import sync_playwright
    out=Path(destination).resolve();out.mkdir(parents=True,exist_ok=True)
    accepted=json.loads((out/'cases.json').read_text(encoding='utf-8'))
    ag=json.loads((out/'agricultural_cases.json').read_text(encoding='utf-8'))
    case=accepted[2];params=case['params'];checks=[];errors=[];requests=[]
    def check(name,ok):
        checks.append(dict(check=name,status='PASS' if ok else 'FAIL'))
        if not ok:raise AssertionError(name)
    profile=ROOT/'.runtime/weather_ai_forecast_engine'/('chrome_live_'+str(time.time_ns()))
    receipt=dict(status='RUNNING',mode='REAL_CACHED_API_AND_LIVE_RAG_NO_INTERCEPTION',screenshots=[])
    with sync_playwright() as p:
        browser=p.chromium.launch_persistent_context(str(profile),executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',
            headless=True,args=['--disable-gpu','--no-first-run'],viewport=dict(width=1440,height=900),timeout=30000)
        page=browser.pages[0];page.set_default_timeout(30000)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('request',lambda req:requests.append(dict(url=req.url,method=req.method)) if '/api/research/' in req.url else None)
        def shot(name):
            page.screenshot(path=str(out/(name+'.png')),full_page=True);receipt['screenshots'].append(name+'.png')
        def load(run=params['run_id']):
            page.locator('[name=run_id]').fill(run);page.locator('[name=origin]').fill(params['start'])
            page.get_by_role('button',name='Đọc forecast',exact=True).click()
        try:
            page.goto('http://127.0.0.1:5175/research-surface.html',wait_until='networkidle')
            check('empty state honest',page.get_by_text('Chưa chọn forecast',exact=True).is_visible());shot('ui_empty')
            load();page.locator('#result-heading').wait_for(timeout=60000)
            for target in ['2t','2d','10u','10v','tp','ssr','str']:
                page.get_by_role('button',name=target,exact=True).click()
                check('actual chart '+target,page.locator('[data-series=point]').count()>0 and page.locator('[data-band]').count()>0)
            for width,height in [(1440,900),(768,1024),(390,844)]:
                page.set_viewport_size(dict(width=width,height=height));page.wait_for_timeout(200)
                check('no horizontal overflow '+str(width),page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                shot('ui_actual_'+str(width))
            page.set_viewport_size(dict(width=1440,height=900))
            page.locator('details').filter(has=page.get_by_text('Xem bảng đủ 60 bước',exact=False)).count() # table may remain collapsed
            probability=page.get_by_text('Xem xác suất mưa 60 bước',exact=True);probability.click()
            rain_table=page.get_by_role('table').filter(has=page.get_by_text('P(Y≥10 mm)',exact=True))
            check('rain table60',rain_table.locator('tbody tr').count()==60)
            check('ge10 unavailable not zero',rain_table.locator('tbody tr').nth(0).locator('td').nth(4).inner_text()=='Không có')
            shot('ui_probability_abstention')
            for row in [r for r in ag if r['role']==case['role']]:
                page.locator('[name=crop]').select_option(row['crop'])
                page.locator('[name=crop_age_days]').fill('' if row['age_days'] is None else str(row['age_days']))
                if row['age_basis']:page.locator('[name=age_basis]').select_option(row['age_basis'])
                page.locator('[name=question]').fill('Nhiet do, do am, gio, buc xa va mua co gioi han gi?')
                with page.expect_response(lambda response:'/advisory?' in response.url,timeout=180000) as response:
                    page.get_by_role('button',name='Đọc tham khảo',exact=True).click()
                check('real advisory200 '+row['crop'],response.value.status==200)
                page.locator('[data-testid=research-advice]').wait_for()
                check('no field advice '+row['crop'],'Không phát hành khuyến nghị' in page.locator('[data-testid=research-advice]').inner_text())
            shot('ui_live_rag_decision')
            page.emulate_media(reduced_motion='reduce');page.wait_for_timeout(200)
            check('reduced motion',page.evaluate("getComputedStyle(document.querySelector('button')).transitionDuration==='0s'"));shot('ui_reduced_motion')
            load('missing_origin');page.locator('[role=alert]').wait_for()
            check('404 hides stale forecast',page.locator('#result-heading').count()==0);shot('ui_not_found')
            check('no browser runtime errors',not errors)
            receipt['status']='PASS'
        except Exception as error:
            receipt.update(status='FAIL',error_type=type(error).__name__,error=str(error)[:500]);raise
        finally:
            browser.close();receipt.update(checks=checks,errors=errors,requests=requests)
            write(out/'browser_receipt.json',receipt)
    print(json.dumps(dict(status=receipt['status'],checks=len(checks),screenshots=len(receipt['screenshots']))))


if __name__=='__main__':main()

"""Finite native-window planning contracts on the exposed, fixed development cohort."""
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
import gzip
import json

import pytest

from app.schemas.chat import ChatRequest
from app.services.agronomy.work_dossier import plan_native_work_candidates, compile_work_components

ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/'reports/development/20261207_native_work_candidates01'


def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def rows(p):return [json.loads(line) for line in Path(p).read_text(encoding='utf8').splitlines()]
def at(s):return datetime.fromisoformat(s.replace('Z','+00:00'))


@lru_cache
def frozen():
    cfg=read(REPORT/'protocol.json');ctx={r['case_id']:r['context'] for r in rows(ROOT/cfg['profile_run']/'paired_contexts.jsonl')}
    profiles=rows(ROOT/cfg['profile_run']/'profiles.jsonl');snaps={};args={}
    for cohort,part in cfg['answer_parts'].items():
        folder=ROOT/cfg['answer_results']/part
        for r in rows(folder/'answers.jsonl'):
            raw=json.loads(gzip.decompress((folder/r['raw_http_path']).read_bytes()));key=r['case_id']
            if r['variant']=='current_canonical':
                snaps[key]=dict(snapshot_id=cohort+':'+key,raw_http_sha256=r['raw_http_sha256'],weather=raw['weather'],research_weather=raw['research_weather'])
                args.setdefault(key,{})['request']=ChatRequest.model_validate(r['input'])
            else:
                rt=raw['agronomic_advisory']['canonical_retrieval']
                args.setdefault(key,{}).update(sources=raw['sources'],source_claims=rt.get('claims',[])+rt.get('guardrail_claims',[]))
    common=dict(profiles=profiles,source_reviews=read(ROOT/cfg['source_reviews'])['records'],
        components=compile_work_components(read(ROOT/cfg['source_texts']),read(ROOT/cfg['component_reviews'])['records']))
    return ctx,snaps,args,common


def run(key, *, own=None, donors=None, context=None, **kwargs):
    ctx,snaps,args,common=frozen()
    return plan_native_work_candidates(context=context or ctx[key],original_snapshot=own or snaps[key],
        donors=list(snaps.values()) if donors is None else donors,**args[key],**common,**kwargs)


@lru_cache
def measured():return rows(REPORT/'run01/candidates.jsonl')


def test_all_24_cases_original_inputs_and_requested_windows_preserved():
    ctx,_,_,_=frozen();assert len(measured())==24
    for row in measured():
        p=row['plan'];assert not p['action_authorized'] and p['chosen_candidate'] is None and not p['serving_changed']
        if row['case_id'].startswith('CONF-15'):
            assert p['source_only_unchanged'] and p['options']==[];continue
        first=p['options'][0]
        assert at(first['start'])==at(ctx[row['case_id']]['requested_start'])
        assert at(first['end'])==at(ctx[row['case_id']]['requested_end'])
        assert len(p['options'])<=32 and all(not o['application_conditions_verified'] for o in p['options'])
    assert sum(len(r['plan']['options']) for r in measured())==196


@pytest.mark.parametrize('field',['grid','model','run','hash','cutoff','future','physical','derived','duplicate'])
def test_wrong_donor_is_rejected_and_original_remains_available(field):
    _,snaps,_,_=frozen();key='actual5-1/native_6h';donor=deepcopy(snaps['sowing_outlook/parsed_request']);donor['snapshot_id']='tampered'
    if field=='grid':donor['weather']['grid_latitude']+=0.25
    if field=='model':donor['weather']['model_version']+='other'
    if field=='run':donor['weather']['forecast_run_id']+='other'
    if field=='hash':donor['research_weather']['forecast_metadata']['forecast_sha256']='wrong'
    if field=='cutoff':donor['research_weather']['forecast_metadata']['served_cutoff']='2026-12-06T01:59:00Z'
    if field=='future':donor['research_weather']['forecast_metadata']['available_at']='2026-12-07T00:00:00Z'
    if field=='physical':
        target=snaps[key]['weather']['values'][0]
        next(r for r in donor['weather']['values'] if r['valid_time']==target['valid_time'] and r['target']==target['target'])['corrected_value']+=1
    if field=='derived':
        t=snaps[key]['research_weather']['derived']['values'][0]['valid_time']
        next(r for r in donor['research_weather']['derived']['values'] if r['valid_time']==t)['unexpected']='conflict'
    if field=='duplicate':donor['weather']['values'].append(deepcopy(donor['weather']['values'][0]))
    p=run(key,donors=[donor]);assert p['donor_snapshot_id']==snaps[key]['snapshot_id']
    assert any(r['snapshot_id']=='tampered' for r in p['rejected_donors'])


def test_verified_superset_is_order_independent_and_extends_only_real_coverage():
    _,snaps,_,_=frozen();key='actual5-1/native_6h'
    a=run(key);b=run(key,donors=list(reversed(list(snaps.values()))))
    assert a==b or {k:v for k,v in a.items() if k!='rejected_donors'}=={k:v for k,v in b.items() if k!='rejected_donors'}
    assert a['donor_snapshot_id']=='core14:sowing_outlook/parsed_request'
    assert all(at(o['end'])<=at(a['horizon_end']) for o in a['options'])


def test_age_recomputed_in_local_dates_and_exclusive_end():
    p=run('actual5-1/native_6h');by={o['start']:o for o in p['options']}
    a=by['2026-12-07T01:00:00+07:00'];b=by['2026-12-08T01:00:00+07:00']
    assert (a['age_start_days'],a['age_end_days'],a['timing_statuses']['K5'])==(16,16,'BEFORE_SOURCE_WINDOW')
    assert (b['age_start_days'],b['age_end_days'],b['timing_statuses']['K5'])==(17,17,'WITHIN_SOURCE_WINDOW')
    assert p['options'][0]['age_end_days']==16
    overnight=run('CONF-01-cai_xanh')['options'][0]
    assert (overnight['age_start_days'],overnight['age_end_days'])==(16,17)


def test_all_equal_duration_rain_comparisons_recomputed_without_zero_filling():
    pairs=0
    for row in measured():
        p=row['plan'];opts={o['candidate_id']:o for o in p['options']}
        for comp in p['rainfall_comparisons']:
            a,b=(opts[comp[k]] for k in ('a','b'))
            assert a['duration_hours']==b['duration_hours']
            av,bv=(Decimal(o['weather_summary']['rain']['exact_requested_total_mm']) for o in (a,b))
            assert Decimal(comp['difference_mm'])==av-bv;pairs+=1
            assert not comp['action_authorized']
        for o in p['options']:
            rain=o['weather_summary']['rain'];value=rain['exact_requested_total_mm']
            if value is None:continue
            native=sorted(rain['periods'],key=lambda r:at(r['interval_start']))
            assert at(native[0]['interval_start'])==at(o['start']) and at(native[-1]['interval_end'])==at(o['end'])
            assert all(at(a['interval_end'])==at(b['interval_start']) for a,b in zip(native,native[1:]))
            assert sum((Decimal(str(r['value'])) for r in native),Decimal(0))==Decimal(value)
    assert pairs==836


def test_sources_conditions_and_weather_are_not_reused_as_shifted_text():
    ctx,_,_,_=frozen();p=run('actual5-1/native_6h')
    baseline=p['options'][0]['source_conditions']
    for o in p['options']:
        assert o['source_conditions']==baseline
        assert o['candidate_context_has_no_inherited_weather_text']
        assert o['status']=='EXPLORATORY_SOURCE_CONDITIONAL_OPTION'
    assert ctx['actual5-1/native_6h']['evidence'] # Original remains intact; no new W text at another date.


def test_harvest_anchor_flags_spray_without_reinterpreting_as_product_phi():
    p=run('spray_near_harvest/parsed_request')
    assert any('ON_OR_AFTER_REPORTED_HARVEST_PLAN' in o['calendar_flags'] for o in p['options'])
    assert all(not o['product_label_established'] for o in p['options'])
    assert all(not o['calendar_flags'] for o in run('harvest_work/parsed_request')['options'])


def test_sowing_alternatives_have_distinct_hypothetical_origins_and_linked_followup():
    p=run('sowing_outlook/parsed_request');catalog={f['fact_id'] for f in p['native_facts']}
    assert len(p['options'])==15
    origins=[]
    for o in p['options'][1:]:
        origins.append(o['hypothetical_sowing_origin']);assert o['age_start_days'] is None and o['hypothetical_age_at_sowing']==0
        origin=datetime.fromisoformat(o['hypothetical_sowing_origin']).date()
        assert o['duration_hours']==24
        for f in o['hypothetical_sowing_followup']:
            assert f['fact_id'] in catalog
            assert f['age_start_days']==(at(f['start']).astimezone(at(o['start']).tzinfo).date()-origin).days
    assert len(set(origins))==14


@pytest.mark.parametrize('budget',[-1,3,True,1.5])
def test_candidate_budget_is_explicit_and_finite(budget):
    with pytest.raises(ValueError):run('water_work/native_6h',following_days=budget)


def test_duplicate_original_cannot_be_a_valid_projection():
    _,snaps,_,_=frozen();bad=deepcopy(snaps['water_work/native_6h']);bad['weather']['values'].append(deepcopy(bad['weather']['values'][0]))
    with pytest.raises(ValueError,match='No consistent'):run('water_work/native_6h',own=bad,donors=[])


def test_material_specific_overlay_is_retained_across_candidates():
    for key in ['spray_pesticide/native_6h','spray_foliar/parsed_request']:
        p=run(key);assert all(len(o['overlay_components'])==2 for o in p['options'])
    assert all(not o['overlay_components'] for o in run('spray_water/parsed_request')['options'])


def test_qc_rejected_rain_is_missing_not_zero_or_an_alternative():
    _,snaps,_,_=frozen();bad=deepcopy(snaps['water_work/native_6h'])
    for row in bad['weather']['values']:
        if row['target']=='tp':row['quality_flags']['qc']=1
    p=run('water_work/native_6h',own=bad,donors=[])
    assert len(p['options'])==1 and p['rainfall_comparisons']==[]
    assert p['options'][0]['weather_summary']['rain']['exact_requested_total_mm'] is None
    assert not any(f['metric']=='RAINFALL' for f in p['native_facts'])


def test_planning_does_not_mutate_context_weather_sources_or_reviews():
    data=deepcopy(frozen());run('spray_and_water/parsed_request')
    assert frozen()==data

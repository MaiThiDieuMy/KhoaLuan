"""Native-period contracts and exposed development regressions, not expert gold."""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import gzip
import json

import pytest

from app.schemas.chat import ChatRequest
from app.services.agronomy.work_dossier import link_weather_work
from app.services.agronomy.weather_reference import work_weather_facts, summarize_work_weather, digest


LEFT='2026-12-07T00:00:00Z'
RIGHT='2026-12-07T06:00:00Z'


def native(target='tp',value=1.57,unit='mm',start=LEFT,end=RIGHT):
    return dict(target=target,corrected_value=value,unit=unit,valid_time=end,
        interval_start=start,interval_end=end,quality_flags={'qc':0,'forecast_sha256':'frozen'})


def adapt(rows,derived=(),start=LEFT,end=RIGHT):
    return work_weather_facts(dict(forecast_run_id='run',values=rows),
        dict(forecast_metadata={'forecast_sha256':'frozen'},derived={'values':list(derived)}),start,end)


def test_rain_keeps_native_period_not_hourly_intensity_or_soil_state():
    facts,excluded=adapt([native()]);assert not excluded
    rain=summarize_work_weather(facts,LEFT,RIGHT)['rain']
    assert rain['exact_requested_total_mm']=='1.57'
    assert rain['classification'] is None and rain['intensity'] is None and not rain['soil_state_inferred']
    assert facts[0]['interval_start']==LEFT and facts[0]['interval_end']==RIGHT


def test_edge_period_is_not_prorated_or_counted_as_total_for_requested_window():
    start='2026-12-07T01:00:00Z';facts,_=adapt([native()],start=start)
    assert facts[0]['interval_relation']=='OVERLAPS_REQUEST_NOT_PRORATED'
    assert facts[0]['value']==1.57
    assert summarize_work_weather(facts,start,RIGHT)['rain']['exact_requested_total_mm'] is None


def test_contiguous_intervals_sum_but_gap_overlap_and_duplicate_do_not():
    end='2026-12-07T12:00:00Z'
    facts,_=adapt([native(),native(value=2.12,start=RIGHT,end=end)],end=end)
    assert summarize_work_weather(facts,LEFT,end)['rain']['exact_requested_total_mm']=='3.69'
    assert summarize_work_weather(facts[:1],LEFT,end)['rain']['exact_requested_total_mm'] is None
    assert summarize_work_weather(facts+facts[:1],LEFT,end)['rain']['exact_requested_total_mm'] is None


@pytest.mark.parametrize('change',['duplicate','qc','negative','unit','forecast','valid_time'])
def test_invalid_rain_is_excluded_without_retaining_first_duplicate(change):
    row=native();rows=[row]
    if change=='duplicate':rows.append(deepcopy(row))
    if change=='qc':row['quality_flags']['qc']=1
    if change=='negative':row['corrected_value']=-1
    if change=='unit':row['unit']='%'
    if change=='forecast':row['quality_flags']['forecast_sha256']='different'
    if change=='valid_time':row['valid_time']=LEFT
    facts,excluded=adapt(rows)
    assert not facts and len(excluded)==len(rows)


def test_rain_metres_convert_and_net_solar_stays_energy_not_leaf_light():
    facts,ex=adapt([native(value=.002,unit='m'),native('ssr',1200000,'J m-2')])
    assert not ex and facts[0]['value']==2
    assert facts[1]['metric']=='NET_SHORTWAVE_RADIATION' and facts[1]['unit']=='J/m²'
    assert summarize_work_weather(facts,LEFT,RIGHT)['no_water_dose_or_agronomic_threshold_inferred']


def wind():
    rows=[native(t,v,'m s-1',LEFT,LEFT) for t,v in [('10u',3),('10v',4)]]
    derived=[dict(valid_time=LEFT,wind_speed_10m_m_s=5)]
    return rows,derived


def test_wind_is_sample_not_gust_or_period_average():
    rows,d=wind();facts,ex=adapt(rows,d)
    assert not ex and facts[0]['value']==5 and facts[0]['statistic']=='INSTANT'
    point=summarize_work_weather(facts,LEFT,RIGHT)['points']['WIND_SPEED']
    assert point['count']==1 and 'NOT_DAILY_EXTREMA_OR_AVERAGE' in point['meaning']


@pytest.mark.parametrize('change',['duplicate_derived','duplicate_component','qc','interval','forecast'])
def test_invalid_wind_never_retains_first_duplicate_or_uses_bad_component(change):
    rows,d=wind()
    if change=='duplicate_derived':d.append(deepcopy(d[0]))
    if change=='duplicate_component':rows.append(deepcopy(rows[0]))
    if change=='qc':rows[0]['quality_flags']['qc']=1
    if change=='interval':rows[0]['interval_start']='2026-12-06T18:00:00Z'
    if change=='forecast':rows[0]['quality_flags']['forecast_sha256']='different'
    facts,ex=adapt(rows,d);assert not facts and ex


def test_tampered_weather_fact_or_mixed_runs_cannot_be_summarized():
    facts,_=adapt([native()]);facts[0]['value']=0
    with pytest.raises(ValueError,match='hash'):summarize_work_weather(facts,LEFT,RIGHT)
    facts,_=adapt([native()]);other=deepcopy(facts[0]);other['forecast_run_id']='different'
    other['fact_id']=digest({k:v for k,v in other.items() if k!='fact_id'})
    with pytest.raises(ValueError,match='different Weather'):summarize_work_weather(facts+[other],LEFT,RIGHT)


@lru_cache
def cohort():
    root=Path(__file__).resolve().parents[1]/'reports/development'
    profile_run=root/'20261207_growth_source_binding01/run02'
    contexts=[json.loads(s) for s in (profile_run/'paired_contexts.jsonl').read_text(encoding='utf8').splitlines()]
    profiles=[json.loads(s) for s in (profile_run/'profiles.jsonl').read_text(encoding='utf8').splitlines()]
    comps={(r['cohort'],r['case_id']):r for r in map(json.loads,(root/'20261207_weather_reference_comparison01/run02/comparisons.jsonl').read_text(encoding='utf8').splitlines())}
    reviews=json.loads((root/'20261207_weather_work_links01/source_reviews.json').read_text(encoding='utf8'))['records']
    cases={}
    for tag,part in [('core14','core_after01'),('secondary10','secondary_after01')]:
        folder=root/'20261206_work_answer_results01'/part
        for row in map(json.loads,(folder/'answers.jsonl').read_text(encoding='utf8').splitlines()):
            if row['variant']!='primary_hybrid_generation':continue
            ctx=next(c['context'] for c in contexts if c['cohort']==tag and c['case_id']==row['case_id'])
            raw=json.loads(gzip.decompress((folder/row['raw_http_path']).read_bytes()))
            # Same snapshot; evaluator additionally binds the canonical raw hash.
            info=ctx['request_focus']=='AGRONOMIC_INFORMATION'
            facts=[] if info else work_weather_facts(raw['weather'],raw['research_weather'],ctx['requested_start'],ctx['requested_end'])[0]
            retrieval=raw['agronomic_advisory']['canonical_retrieval']
            args=dict(comparisons=comps[(tag,row['case_id'])]['comparisons'],profiles=profiles,source_reviews=reviews,sources=raw['sources'],
                source_claims=retrieval.get('claims',[])+retrieval.get('guardrail_claims',[]))
            request=ChatRequest.model_validate(row['input'])
            plan=link_weather_work(request,ctx,facts,**args)
            cases[row['case_id']]=(request,ctx,facts,args,plan)
    return cases


def plan(case):return cohort()[case][-1]


def test_frozen_24_contexts_all_original_sources_and_constraints_preserved():
    assert len(cohort())==24
    for request,ctx,facts,args,p in cohort().values():
        if p['source_only_unchanged']:
            assert not p['links'] and not facts;continue
        entries={e['id']:e for e in ctx['evidence'] if e['kind']=='CONDITIONAL_SOURCE_REFERENCE'}
        assert set(entries)=={e['evidence_id'] for e in p['links']}
        for edge in p['links']:
            body=json.loads(entries[edge['evidence_id']]['text'])
            assert body==edge['source_body'] and entries[edge['evidence_id']]==edge['original_evidence']
            assert edge['source_conditions']==(json.loads(body.get('preconditions_json') or '[]') or [])
            assert edge['restrictions']==(json.loads(body.get('restrictions_json') or '[]') or [])
            assert not edge['action_authorized']
            assert edge['canonical_claim_bindings']
        assert not p['soil_measurement_inputs_requested'] and not p['conditions_verified_by_weather']


def test_fertilizer_clocks_leaf_criteria_and_nitrogen_cutoff_stay_distinct():
    p=plan('actual5-1/native_6h');edges={r['evidence_id']:r for r in p['links']}
    assert edges['K1']['role']=='EVENT_CONDITIONAL_INFORMATION'
    assert edges['K2']['role']=='OBSERVATION_CONDITIONAL_INFORMATION'
    assert edges['K4']['role']=='PREHARVEST_RESTRICTION'
    assert edges['K5']['timing']['status']=='BEFORE_SOURCE_WINDOW'
    assert edges['K5']['timing']['days_to_source_start']==1
    assert edges['K5']['role']=='SOURCE_WINDOW_COMPARISON_ONLY'
    assert p['event_context']['comparisons'][0]['event_comparison']['status']=='MISSING_EVENT_DATE'


def test_rain_does_not_trigger_flood_rescue_but_drainage_preparation_available():
    p=plan('drainage_work/parsed_request');edges={e['evidence_id']:e for e in p['links']}
    assert edges['K1']['role']==edges['K2']['role']=='CONTINGENCY_REQUIRES_OBSERVED_EVENT'
    assert edges['K3']['operation']=='DRAINAGE' and edges['K3']['role']=='CORE_REFERENCE'
    assert edges['K3']['weather_fact_ids']


def test_harvest_age_and_handling_are_separate_and_age_recomputed():
    p=plan('harvest_work/parsed_request');edges={e['evidence_id']:e for e in p['links']}
    assert edges['K3']['operation']=='HARVEST_WINDOW' and edges['K3']['timing']['status']=='WITHIN_SOURCE_WINDOW'
    assert edges['K6']['operation']=='HARVEST' and edges['K6']['weather_fact_ids']
    assert edges['K1']['role']=='WEATHER_CONDITIONAL_NOT_TRIGGERED_BY_ANY_RAIN'


@pytest.mark.parametrize('case',['spray_pesticide/native_6h','spray_and_water/parsed_request','spray_near_harvest/parsed_request'])
def test_ipm_is_not_application_permission_even_with_weather_and_harvest_facts(case):
    p=plan(case)
    assert 'MATERIAL_SPECIFIC_APPLICATION_GUIDANCE' in p['missing_dependencies']
    assert not any(e['operation']=='SPRAY_APPLICATION' for e in p['links'])
    assert p['groups']['MONITORING_NOT_APPLICATION']


@pytest.mark.parametrize('case',['spray_foliar/parsed_request','spray_water/parsed_request','spray_unspecified/parsed_request'])
def test_empty_retrieval_keeps_weather_without_inventing_spray_guidance(case):
    request,ctx,facts,args,p=cohort()[case]
    assert not p['links'] and facts and 'MATERIAL_SPECIFIC_APPLICATION_GUIDANCE' in p['missing_dependencies']
    if case.startswith('spray_foliar'):assert 'FERTILIZATION' not in p['requested_operations']


def test_transplanting_does_not_promote_nursery_sowing_or_direct_sowing_thinning():
    p=plan('transplant_work/parsed_request');edges={e['evidence_id']:e for e in p['links']}
    assert edges['K1']['operation']=='TRANSPLANTING' and edges['K1']['timing']['status']=='WITHIN_SOURCE_WINDOW'
    assert edges['K4']['operation']=='SOWING' and edges['K4']['role']=='OTHER_OPERATION'
    assert edges['K5']['role']=='OTHER_PLANTING_METHOD'


def test_heat_uses_qualitative_shading_without_invented_age_temperature_threshold():
    p=plan('heat_work/parsed_request');shade=next(e for e in p['links'] if e['evidence_id']=='K7')
    assert shade['operation']=='SHADING' and shade['weather_fact_ids']
    assert not shade['comparison_packet_ids'] and p['groups']['PHASE_CONDITIONAL_INFORMATION']


def test_overnight_source_window_uses_both_dates_and_comparison_still_reverified():
    request,ctx,facts,args,p=deepcopy(cohort()['CONF-01-cai_xanh'])
    assert p['comparison_packet_ids']
    args['comparisons'][0]['packet']['result']['delta']='999'
    with pytest.raises(ValueError,match='differs'):link_weather_work(request,ctx,facts,**args)


def test_changed_source_review_or_weather_fact_is_rejected():
    request,ctx,facts,args,p=deepcopy(cohort()['water_work/native_6h'])
    review=next(r for r in args['source_reviews'] if r['review_id']=='compound_irrigation');review['quote']='invented source quote'
    with pytest.raises(ValueError,match='quote'):link_weather_work(request,ctx,facts,**args)
    args=deepcopy(cohort()['water_work/native_6h'][3]);facts[0]['value']=0
    with pytest.raises(ValueError,match='fact changed'):link_weather_work(request,ctx,facts,**args)


def test_citation_number_cannot_be_rebound_to_different_source_or_drop_claim_holds():
    request,ctx,facts,args,p=deepcopy(cohort()['actual5-1/native_6h'])
    args['sources'][0]['chunk_id']='unrelated-fact'
    with pytest.raises(ValueError,match='canonical claim'):link_weather_work(request,ctx,facts,**args)
    assert any(c.get('rights_status')=='RIGHTS_REVIEW_REQUIRED' for e in p['links'] for c in e['canonical_claim_bindings'])

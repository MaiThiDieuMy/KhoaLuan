"""Frozen G6.5 planning boundaries, not semantic/agronomic gold."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import tempfile

import pytest

from app.services.agronomy.reference_rag import digest
from app.services.agronomy.work_decision import build_work_decision


@lru_cache
def three_layer_inputs(case='transplant_work/parsed_request'):
    root=Path(__file__).resolve().parents[1]
    def rows(path):return [json.loads(s) for s in (root/path).read_text(encoding='utf8').splitlines()]
    req=next(r for r in rows('reports/development/20261208_work_recommendations01/payloads/requests.jsonl') if r['case_id']==case)
    native=next(r for r in rows('reports/development/20261207_native_work_candidates01/run01/candidates.jsonl') if r['case_id']==case)
    parent=next(r for r in rows('reports/development/20261208_weather_interpretation01/replay_final04/interpretations.jsonl') if r['case_id']==case)
    option=next(o for o in parent['options'] if o['kind']=='REQUESTED_WINDOW')
    facts={f['fact_id']:f for f in rows('reports/development/20261208_weather_interpretation01/replay_final04/reference_facts.jsonl')}
    profiles=rows('reports/development/20261207_growth_source_binding01/run02/profiles.jsonl')
    catalog=json.loads((root/'configs/rag_sources/weather_reference_v1.json').read_text(encoding='utf8'))
    return (req['prepared'],req['plan'],native['plan'],option['interpretation'],
        [facts[id] for id in option['reference_fact_ids']],catalog,profiles,native['tasks'])


def test_three_layers_keep_general_rh_difference_separate_from_stage_and_care_permission():
    from app.services.agronomy.work_decision import compile_three_layer_evidence,render_three_layer_context
    bound=three_layer_inputs();saved=deepcopy(bound);p=compile_three_layer_evidence(*bound)
    assert bound==saved and not p['three_layers_complete'] and not p['action_authorized']
    assert p['layer2']['age_start_days']==23
    assert p['layer2']['stage_window_estimate']['status']=='SOURCE_AGE_WINDOW_ESTIMATE_NOT_CONFIRMED_MORPHOLOGY'
    assert p['layer2']['stage_window_estimate']['age_start_days']==23
    assert not p['layer2']['stage_reference_link_complete']
    assert {c['age_binding']['relation'] for c in p['layer2']['comparisons']}=={'CROP_GENERAL_NOT_AGE_SPECIFIC'}
    assert not p['layer3']['weather_reference_differences_used_as_action_limits']
    visible=render_three_layer_context(p)
    assert any('5,68 đến 17,43 điểm phần trăm' in s and '#page=259' in s for s in visible['crop'])
    assert any('ước tính theo tuổi' in s and '23 ngày' in s for s in visible['crop'])
    rain=p['layer1']['rain_reference_window']
    assert rain['duration_hours']=='12.0' and rain['classification']['label']=='Mưa'
    assert not rain['intensity_inferred'] and not rain['soil_state_inferred']


@pytest.mark.parametrize('case',['drainage_work/parsed_request','spray_unspecified/parsed_request'])
def test_three_layer_reference_presence_does_not_force_off_topic_environment_paragraph(case):
    from app.services.agronomy.work_decision import compile_three_layer_evidence,render_three_layer_context
    p=compile_three_layer_evidence(*three_layer_inputs(case))
    assert p['layer2']['comparisons']  # Retained in audit, not erased to pass.
    assert not render_three_layer_context(p)['crop']


@pytest.mark.parametrize('change',['native','profile','clock','source_context'])
def test_three_layer_join_rejects_changed_sources_or_forecast_or_clock(change):
    from app.services.agronomy.work_decision import compile_three_layer_evidence
    bound=list(deepcopy(three_layer_inputs()))
    if change=='native':bound[2]['forecast_run_id']='OTHER'
    elif change=='profile':
        id=bound[2]['comparison_packets'][0]['packet']['reference_profile_id']
        next(p for p in bound[6] if p['profile_id']==id)['numeric']['upper']=99
    elif change=='clock':bound[3]['requested_start']='2026-12-08T00:00:00+07:00'
    else:bound[0]['context']['stage_context']['stage_code']='HARVEST'
    with pytest.raises(ValueError):compile_three_layer_evidence(*bound)


def test_three_layer_reseal_does_not_license_an_invented_stage_or_recommendation():
    from app.services.agronomy.work_decision import compile_three_layer_evidence,verify_three_layer_evidence
    bound=three_layer_inputs();p=compile_three_layer_evidence(*bound)
    p['layer2']['stage_reference_link_complete']=True;p['action_authorized']=True
    p.pop('packet_sha256');p['packet_sha256']=digest(p)
    with pytest.raises(ValueError,match='THREE_LAYER_RESULT_DIFFERS'):
        verify_three_layer_evidence(p,*bound)


def test_three_layer_evaluator_preserves_frozen_cases_and_does_not_claim_full_chain_or_quality():
    from pipelines.development_evaluation import three_layer_replay
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=root/'reports') as folder:
        args=(Path(folder)/'run',root/'reports/development/20261208_work_recommendations01/payloads',
            root/'reports/development/20261208_farmer_advice_finish01/publication_final03',
            root/'reports/development/20261207_native_work_candidates01/run01',
            root/'reports/development/20261208_weather_interpretation01/replay_final04',
            root/'reports/development/20261207_growth_source_binding01/run02',
            root/'configs/rag_sources/weather_reference_v1.json')
        s=three_layer_replay(*args)
        assert (s['work_cases'],s['controls'],s['rain_source_descriptions'])==(19,5,14)
        assert (s['checked_crop_reference_cases'],s['crop_reference_cases'],s['requested_crop_comparison_packets'])==(8,6,23)
        assert s['age_stage_estimate_cases']==1 and s['all_three_complete_cases']==s['stage_specific_environment_cases']==0
        assert s['source_cards_preserved']==s['raw_generation_preserved']==19
        assert s['provider_calls']==s['independent_agronomic_labels']==0 and not s['serving_changed']
        with pytest.raises(ValueError,match='immutable'):three_layer_replay(*args)


def reference_enrichment():
    root=Path(__file__).resolve().parents[1]
    return json.loads((root/'configs/rag_sources/work_advice_reference_enrichment_v1.json').read_text(encoding='utf8'))


def environment_enrichment():
    root=Path(__file__).resolve().parents[1]
    return json.loads((root/'configs/rag_sources/work_advice_reference_enrichment_v2.json').read_text(encoding='utf8'))


@lru_cache
def native_case(case='spray_near_harvest/parsed_request'):
    root=Path(__file__).resolve().parents[1]
    return next(r for r in map(json.loads,(root/'reports/development/20261207_native_work_candidates01/run01/candidates.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)


def test_candidate_plan_recomputes_current_harvest_for_every_option_without_changing_parent():
    from app.services.agronomy.work_decision import compile_candidate_work_plan
    b=three_layer_inputs('spray_near_harvest/parsed_request');n=native_case();old=deepcopy(n)
    p=compile_candidate_work_plan(b[0],b[1],n)
    requested=next(o for o in p['options'] if o['kind']=='REQUESTED_WINDOW')
    assert n==old and n['plan']['options'][0]['event_context']['reported_harvest_date']=='2026-12-07'
    assert all(o['context']['reported_harvest_date']=='2026-12-08' for o in p['options'])
    assert requested['context']['days_to_reported_harvest_start']==1
    assert p['superseded_calendar_claims'][0]['claim_id']=='L1'
    assert p['hourly_timing']['status']=='NO_ARCHIVED_HOURLY_SNAPSHOT'
    assert p['chosen_action_candidate'] is None and not p['action_authorized']


@pytest.mark.parametrize('mutation',['question','age','weather'])
def test_candidate_plan_rejects_mutated_request_or_native_plan(mutation):
    from app.services.agronomy.work_decision import compile_candidate_work_plan
    b=three_layer_inputs('spray_near_harvest/parsed_request');n=deepcopy(native_case())
    if mutation=='question':n['original_request']['question']='Ngày mai chỉ tưới'
    elif mutation=='age':n['original_request']['crop_age_days']=19
    else:n['plan']['forecast_sha256']='other'
    with pytest.raises(ValueError,match='CANDIDATE_'):compile_candidate_work_plan(b[0],b[1],n)


def hourly_candidate_fixture(rain=(0,0,1,0), *, start='2026-12-07T00:00:00+07:00'):
    """Synthetic interface tests only; never inserted into the24-case cohort."""
    from datetime import datetime,timedelta
    from app.schemas.hourly_weather import HourlyWeatherContextResponse,HourlyWeatherPoint
    a=datetime.fromisoformat(start);points=[]
    for i,value in enumerate(rain):
        left=a+timedelta(hours=i);right=left+timedelta(hours=1)
        points.append(HourlyWeatherPoint(valid_time=right,
            precipitation_interval_start=left,precipitation_interval_end=right,
            et0_interval_start=left,et0_interval_end=right,radiation_interval_start=left,radiation_interval_end=right,
            temperature_c=26,relative_humidity_percent=85,precipitation_mm=value,
            wind_speed_m_s=2,wind_gust_m_s=3,shortwave_radiation_w_m2=100))
    h=HourlyWeatherContextResponse(status='partial',requested_latitude=14,requested_longitude=109,
        fetched_at='2026-12-06T08:00:00+07:00',expires_at='2026-12-06T12:00:00+07:00',hours_requested=24,points=points)
    context=h.model_dump(mode='json')
    return dict(origin='ARCHIVED_PROVIDER_FORECAST',snapshot_id='SYNTHETIC_UNIT_FIXTURE_NOT_REAL_ARCHIVE',
        raw_sha256='0'*64,context=context,context_sha256=digest(context))


def test_hourly_candidates_keep_gaps_and_positive_rain_without_inventing_rainfast_or_action():
    from datetime import datetime
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.work_decision import checked_hourly_work_windows
    n=native_case();req=ChatRequest.model_validate(n['original_request']);h=hourly_candidate_fixture((0,0,.01,0,None,0))
    r=checked_hourly_work_windows(h,req,reference_time=datetime.fromisoformat('2026-12-06T09:00:00+07:00'),
        start='2026-12-07T00:00:00+07:00',end='2026-12-08T00:00:00+07:00')
    assert r['status']=='ARCHIVED_HOURLY_TIMING_AVAILABLE' and len(r['zero_rain_windows'])==3
    assert r['zero_rain_windows'][0]['end'].startswith('2026-12-07T02:00')
    assert len(r['exclusions'])==1 and not r['action_authorized'] and not r['native_6h_disaggregated']


@pytest.mark.parametrize('mutation,status',[
    ('future','HOURLY_NOT_AVAILABLE_AT_REFERENCE_CLOCK'),('expired','HOURLY_NOT_AVAILABLE_AT_REFERENCE_CLOCK'),
    ('site','HOURLY_PROVIDER_OR_LOCATION_MISMATCH'),('synthetic','HOURLY_ORIGIN_NOT_ADMITTED')])
def test_incompatible_hourly_snapshots_are_not_borrowed_to_repair_historical_weather(mutation,status):
    from datetime import datetime
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.work_decision import checked_hourly_work_windows
    h=hourly_candidate_fixture()
    if mutation=='future':h['context']['fetched_at']='2026-12-09T08:00:00+07:00'
    elif mutation=='expired':h['context']['expires_at']='2026-12-06T08:30:00+07:00'
    elif mutation=='site':h['context']['requested_latitude']=15
    else:h['origin']='SYNTHETIC_EVALUATION'
    h['context_sha256']=digest(h['context'])
    r=checked_hourly_work_windows(h,ChatRequest.model_validate(native_case()['original_request']),
        reference_time=datetime.fromisoformat('2026-12-06T09:00:00+07:00'),
        start='2026-12-07T00:00:00+07:00',end='2026-12-08T00:00:00+07:00')
    assert r['status']==status and not r['zero_rain_windows']


def test_hourly_window_rechecks_age_and_new_harvest_context_across_midnight_without_authorizing_spray():
    from app.services.agronomy.work_decision import compile_candidate_work_plan
    b=three_layer_inputs('spray_near_harvest/parsed_request');h=hourly_candidate_fixture((0,0,0),start='2026-12-07T21:00:00+07:00')
    r=compile_candidate_work_plan(b[0],b[1],native_case(),hourly_snapshot=h)
    w=r['hourly_timing']['zero_rain_windows'][0]
    assert w['age_start_days']==w['age_end_days']==31 and w['context']['reported_harvest_date']=='2026-12-08'
    assert w['operation_age_checks'] and not w['product_weather_limits_checked']
    assert r['chosen_action_candidate'] is None


def test_context_publication_corrects_fact_and_prioritizes_phi_without_erasing_sources_or_constraints():
    from app.services.agronomy.work_decision import compile_candidate_work_plan,publish_candidate_work_plan
    root=Path(__file__).resolve().parents[1];case='spray_near_harvest/parsed_request'
    old=next(r['rendered'] for r in map(json.loads,(root/'reports/development/20261209_weather_work_relations01/replay_final04/answers.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)
    b=three_layer_inputs(case);checked=compile_candidate_work_plan(b[0],b[1],native_case())
    out=publish_candidate_work_plan(old,checked)
    assert '08/12' in out['main_answer'].split('\n\n')[0] and '1 ngày theo lịch' in out['main_answer']
    assert '[12]' in out['main_answer'].split('\n\n')[0]
    assert 'đã ghi nhận là 07/12/2026' not in out['main_answer']
    assert out['generated']==old['generated'] and out['source_cards']==old['source_cards']
    assert all(s in out['answer'] for s in old['server_published_constraints'])
    assert '5,23 mm' in out['main_answer'] and out['candidate_deferred_general_context']
    assert 'Bức xạ' not in out['main_answer']
    assert out['main_answer'].split('\n\n')[0].count('[12]')==1
    assert '[1]' not in out['main_answer'].split('\n\n')[0]


def test_actual_archived_model_run_requires_explicit_research_mode_and_never_backdates_fetch_clock():
    from app.services.agronomy.work_decision import compile_candidate_work_plan
    root=Path(__file__).resolve().parents[1];case='spray_foliar/parsed_request'
    h=next(r['snapshot'] for r in map(json.loads,(root/'reports/development/20261209_candidate_context_finish01/hourly_bundle/snapshots.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)
    b=three_layer_inputs(case);n=native_case(case)
    rejected=compile_candidate_work_plan(b[0],b[1],n,hourly_snapshot=h)
    assert rejected['hourly_timing']['status']=='HOURLY_ORIGIN_NOT_ADMITTED'
    p=compile_candidate_work_plan(b[0],b[1],n,hourly_snapshot=h,retrospective_hourly=True)
    assert p['hourly_timing']['status']=='RETROSPECTIVE_ARCHIVED_RUN_TIMING_AVAILABLE'
    assert not p['hourly_timing']['operational_available_at_reference_verified']
    assert p['hourly_timing']['source']['fetched_at']!=p['reference_time']
    assert p['hourly_timing']['source']['expires_at'] is None
    #00–01 and19–24 are cut edges of native6h periods, so only3 overlaps.
    assert len(p['forecast_source_comparisons'])==3
    assert p['forecast_source_comparisons'][0]['hourly_mm']=='0.0'
    assert p['forecast_source_comparisons'][0]['zero_nonzero_disagreement']
    front=p['hourly_comparison_candidates'][0]
    assert front['all_comparable_hours']==8 and len(front['nondominated_hours'])==2
    assert not front['wind_optimised'] and not front['action_authorized']
    assert p['preferred_weather_window'] is p['chosen_action_candidate'] is None


def test_archived_hourly_preview_keeps_material_conditions_and_does_not_erase_native_model():
    from app.services.agronomy.work_decision import compile_candidate_work_plan,publish_candidate_work_plan
    root=Path(__file__).resolve().parents[1];case='spray_foliar/parsed_request'
    h=next(r['snapshot'] for r in map(json.loads,(root/'reports/development/20261209_candidate_context_finish01/hourly_bundle/snapshots.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)
    b=three_layer_inputs(case);p=compile_candidate_work_plan(b[0],b[1],native_case(case),hourly_snapshot=h,retrospective_hourly=True)
    old=next(r['rendered'] for r in map(json.loads,(root/'reports/development/20261209_weather_work_relations01/replay_final04/answers.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)
    out=publish_candidate_work_plan(old,p)
    assert '13:00–17:00 (1,4 mm)' in out['main_answer'] and '06:00–07:00' in out['main_answer']
    assert '17:00–18:00' in out['main_answer'] and 'không thống nhất' in out['main_answer']
    assert '5,23 mm' in out['main_answer'] and 'Model 6 giờ' in out['main_answer']
    assert all(s in out['answer'] for s in old['server_published_constraints'])
    assert out['source_cards']==old['source_cards'] and out['generated']==old['generated']


def test_candidate_evaluator_retains_all24_cases_and_source_controls_in_both_evidence_modes():
    from pipelines.development_evaluation import candidate_plan_replay
    root=Path(__file__).resolve().parents[1]
    args=(root/'reports/development/20261208_work_recommendations01/payloads',
        root/'reports/development/20261209_weather_work_relations01/replay_final04',
        root/'reports/development/20261207_native_work_candidates01/run01')
    before={r['case_id']:r for r in map(json.loads,(args[1]/'answers.jsonl').read_text(encoding='utf8').splitlines())}
    with tempfile.TemporaryDirectory(dir=root/'reports') as temp:
        paired=Path(temp)/'paired';intervention=Path(temp)/'intervention'
        a=candidate_plan_replay(paired,*args)
        b=candidate_plan_replay(intervention,*args,root/'reports/development/20261209_candidate_context_finish01/hourly_bundle',True)
        assert a['main_changed']==a['calendar_changes']==1 and a['candidate_options_recomputed']==196
        assert b['main_changed']==17 and b['calendar_changes']==1 and b['candidate_options_recomputed']==196
        for folder in [paired,intervention]:
            rows=[json.loads(s) for s in (folder/'answers.jsonl').read_text(encoding='utf8').splitlines()]
            assert len(rows)==24
            controls=[r for r in rows if 'rendered' not in r]
            assert len(controls)==5 and all(r==before[r['case_id']] for r in controls)
        assert a['chosen_actions']==b['chosen_actions']==0 and not b['serving_changed']


def test_hourly_primary_refuses_silent_native_fallback_and_unknown_policy():
    from app.services.agronomy.work_decision import compile_candidate_work_plan
    b=three_layer_inputs('spray_near_harvest/parsed_request')
    with pytest.raises(ValueError,match='HOURLY_PRIMARY_REQUIRES_ADMITTED'):
        compile_candidate_work_plan(b[0],b[1],native_case(),weather_policy='hourly_primary')
    with pytest.raises(ValueError,match='UNKNOWN_WORK_WEATHER_POLICY'):
        compile_candidate_work_plan(b[0],b[1],native_case(),weather_policy='whichever_is_drier')


def test_hourly_primary_recomputes_crop_deltas_and_removes_native_values_from_farmer_answer():
    from app.services.agronomy.work_decision import compile_candidate_work_plan,publish_candidate_work_plan
    root=Path(__file__).resolve().parents[1];case='transplant_work/parsed_request'
    old=next(r['rendered'] for r in map(json.loads,(root/'reports/development/20261209_weather_work_relations01/replay_final04/answers.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)
    h=next(r['snapshot'] for r in map(json.loads,(root/'reports/development/20261209_candidate_context_finish01/hourly_bundle/snapshots.jsonl').read_text(encoding='utf8').splitlines()) if r['case_id']==case)
    b=three_layer_inputs(case);before=deepcopy(old)
    checked=compile_candidate_work_plan(b[0],b[1],native_case(case),hourly_snapshot=h,
        retrospective_hourly=True,weather_policy='hourly_primary')
    out=publish_candidate_work_plan(old,checked)
    assert old==before and out['generated']==old['generated'] and out['source_cards']==old['source_cards']
    assert out['weather_source_policy']['exact_requested_rain_coverage']
    assert out['weather_source_policy']['known_rain_total_mm']=='1.4'
    assert not out['weather_source_policy']['native_weather_used_for_advice']
    assert '5,23 mm' not in out['answer'] and '27,19' not in out['answer']
    assert 'không thống nhất' not in out['main_answer'] and 'Model 6 giờ' not in out['main_answer']
    assert '32,2' in out['main_answer'] and '7,2°C' in out['main_answer']
    assert all(x in out['answer'] for x in old['server_published_constraints'])
    assert out['hourly_primary_audit']['forecast_source_comparisons']
    assert all(not c['action_authorized'] for c in out['hourly_primary_reference_comparisons'])
    assert all(c['observation']['provider']=='open_meteo' for c in out['hourly_primary_reference_comparisons'])
    assert all(o['weather_basis']=='NOT_ASSESSED_OUTSIDE_REQUEST_HOURLY_SCOPE'
               for o in checked['options'] if o['kind']!='REQUESTED_WINDOW')


def test_hourly_point_window_is_separate_from_preceding_hour_rain_and_accepts_negative_temperature():
    from datetime import datetime
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.work_decision import checked_hourly_work_windows
    h=hourly_candidate_fixture((0,0,0));h['context']['points'][0]['temperature_c']=-2
    h['context_sha256']=digest(h['context'])
    r=checked_hourly_work_windows(h,ChatRequest.model_validate(native_case()['original_request']),
        reference_time=datetime.fromisoformat('2026-12-06T09:00:00+07:00'),
        start='2026-12-07T01:00:00+07:00',end='2026-12-07T03:00:00+07:00')
    assert len(r['intervals'])==2 and len(r['point_samples'])==2
    assert r['point_samples'][0]['temperature_c']==-2
    assert all(p['valid_time']!='2026-12-07T03:00:00+07:00' for p in r['point_samples'])


def test_hourly_primary_same24_evaluator_preserves_sources_clocks_controls_and_horizon_gaps():
    from pipelines.development_evaluation import candidate_plan_replay
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=root/'reports') as folder:
        s=candidate_plan_replay(Path(folder)/'hourly',
            root/'reports/development/20261208_work_recommendations01/payloads',
            root/'reports/development/20261209_weather_work_relations01/replay_final04',
            root/'reports/development/20261207_native_work_candidates01/run01',
            root/'reports/development/20261209_candidate_context_finish01/hourly_bundle',True,'hourly_primary')
        assert s['hourly_primary_cases']==19 and s['candidate_options_recomputed']==196
        assert s['source_cards_retained']==s['raw_generation_retained']==s['required_constraints_retained']==19
        assert s['source_only_controls']==5 and not s['serving_changed']
        rows=[json.loads(l) for l in (Path(folder)/'hourly/answers.jsonl').read_text(encoding='utf8').splitlines()]
        r=next(r['rendered'] for r in rows if r['case_id']=='sowing_outlook/parsed_request')
        assert not r['weather_source_policy']['exact_requested_rain_coverage']
        assert '110,38' not in r['answer'] and '8,35 mm' not in r['answer']


def test_environment_join_normalizes_equivalent_timestamps_and_never_treats_absent_hotdry_as_permission():
    from app.services.agronomy.work_decision import compile_three_layer_evidence
    p=compile_three_layer_evidence(*three_layer_inputs('spray_pesticide/native_6h'),environment_enrichment())
    rel=p['layer3']['environment_relations']
    assert len(rel['paired_temperature_rh'])==4  # native Z and derived +00:00
    assert rel['spray_hot_dry_status']=='ABSENT_AT_SAMPLED_POINTS'
    assert not rel['action_authorized'] and not rel['all_conditions_for_spray_checked']
    assert {w['numerical_reference_code'] for w in rel['wind_magnitude_analogies']}=={2,3}
    assert all(w['formal_wind_class'] is None and not w['product_limit_checked'] for w in rel['wind_magnitude_analogies'])


@pytest.mark.parametrize('change',['rh_clock','rh_low_only','temperature_high_only','both'])
def test_environment_conjunction_requires_same_instant_and_both_conditions(change):
    from datetime import timedelta
    from app.services.agronomy.weather_reference import interpret_weather_window,work_environment_relations,_time
    b=three_layer_inputs('spray_pesticide/native_6h');facts=deepcopy(b[4])
    for f in facts:
        if f['metric']=='AIR_TEMPERATURE':f['value']=310 if change in {'both','temperature_high_only','rh_clock'} else 290
        if f['metric']=='AIR_RH':
            f['value']=30 if change in {'both','rh_low_only','rh_clock'} else 80
            if change=='rh_clock':
                for k in ('valid_time','interval_start','interval_end'):f[k]=(_time(f[k])+timedelta(minutes=10)).isoformat()
        f.pop('fact_id');f['fact_id']=digest(f)
    i=interpret_weather_window(facts,b[5],b[0]['context']['requested_start'],b[0]['context']['requested_end'])
    r=work_environment_relations(facts,i,environment_enrichment()['environment_relations'],{'SPRAY'},{'pesticide'})
    assert (r['spray_hot_dry_status']=='PRESENT_AT_SAMPLED_POINTS')==(change=='both')
    if change=='rh_clock':assert not r['paired_temperature_rh']


@pytest.mark.parametrize('material_case',['spray_water/parsed_request','spray_foliar/parsed_request','spray_unspecified/parsed_request'])
def test_pesticide_numeric_rule_is_not_applied_to_other_spray_materials(material_case):
    from app.services.agronomy.work_decision import compile_three_layer_evidence
    p=compile_three_layer_evidence(*three_layer_inputs(material_case),environment_enrichment())
    assert not p['layer3']['environment_relations']['pesticide_rule_applicable']


@pytest.mark.parametrize('table',['spray_evaporation','wind_analogy'])
def test_environment_bounds_cannot_be_changed_without_matching_source_quote(table):
    from app.services.agronomy.work_decision import compile_three_layer_evidence
    e=environment_enrichment()
    if table=='spray_evaporation':e['environment_relations'][table]['temperature_above_c']=34
    else:e['environment_relations'][table]['bands'][0]['upper']=9
    with pytest.raises(ValueError,match='DIFFERS_FROM_SOURCE'):
        compile_three_layer_evidence(*three_layer_inputs(),e)


def test_environment_rain_equivalence_keeps_native_duration_and_no_hourly_intensity_or_dose():
    from app.services.agronomy.work_decision import compile_three_layer_evidence
    p=compile_three_layer_evidence(*three_layer_inputs(),environment_enrichment())
    rel=p['layer3']['environment_relations']
    assert len(rel['native_rain_periods'])==3
    assert all(r['duration_hours']=='6.0' and r['mm']==r['litres_per_m2'] and
        r['intensity_class'] is r['dry_hour'] is r['soil_water_received'] is None for r in rel['native_rain_periods'])
    assert not rel['irrigation_dose_established']
    assert all(r['sunshine_class'] is None for r in rel['radiation'])


def test_environment_publication_does_not_dump_pesticide_advice_into_water_or_night_irrigation():
    from app.services.agronomy.work_decision import compile_three_layer_evidence,render_work_environment_relations
    e=environment_enrichment()
    for case in ['spray_water/parsed_request','spray_unspecified/parsed_request','CONF-01-ngo']:
        p=compile_three_layer_evidence(*three_layer_inputs(case),e)
        main,trace=render_work_environment_relations('Original work answer',p,e['environment_relations'])
        assert main=='Original work answer' and not trace['applied']


def test_local_fertigation_aftercare_is_added_only_to_its_crop_work_without_changing_calendar():
    from app.services.agronomy.work_decision import compile_three_layer_evidence,practical_work_publication
    root=Path(__file__).resolve().parents[1];e=environment_enrichment()
    saved={r['case_id']:r for r in map(json.loads,(root/'reports/development/20261208_farmer_advice_finish01/publication_final03/answers.jsonl').read_text(encoding='utf8').splitlines())}
    for case in ['actual5-1/native_6h','spray_foliar/parsed_request']:
        p=compile_three_layer_evidence(*three_layer_inputs(case),e)
        x=practical_work_publication(saved[case]['rendered'],p,e)
        assert ('sau khi tưới phân, tưới lại nước sạch để rửa' in x['main_answer'])==case.startswith('actual5-1')
        assert all(s in x['answer'] for s in saved[case]['rendered']['server_published_constraints'])
        assert not x['action_authorized']


def test_reviewed_component_views_resolve_only_reviewed_ambient_quantities_and_keep_day_night_separate():
    from app.services.agronomy.growth_reference import component_reference_profiles
    enrichment=reference_enrichment();profiles=three_layer_inputs()[6]
    children=component_reference_profiles(profiles,enrichment['component_reviews'],enrichment['quantity_reviews'])
    x=next(p for p in children if p['profile_id'].endswith(':growth_range'))
    assert x['quantity']=='AIR_TEMPERATURE' and x['numeric']['lower']==8 and x['numeric']['upper']==25
    assert x['source_record']==next(p['source_record'] for p in profiles if p['profile_id']=='020355996dc83744ebe9784c')
    assert not x['runtime_eligible'] and x['scope']=='CROP_GENERAL_REFERENCE'
    assert {p['measurement']['temporal_basis'] for p in children if p['profile_id'].endswith((':day',':night'))}=={'DAY','NIGHT'}
    bad=deepcopy(enrichment['quantity_reviews']);bad[0]['source_record_sha256']='changed'
    with pytest.raises(ValueError,match='quantity review binding'):
        component_reference_profiles(profiles,enrichment['component_reviews'],bad)


def test_enriched_three_layers_explain_temperature_deviation_without_promoting_general_reference_to_stage():
    from app.services.agronomy.work_decision import compile_three_layer_evidence,render_three_layer_context
    e=reference_enrichment();p=compile_three_layer_evidence(*three_layer_inputs(),e)
    text='\n'.join(render_three_layer_context(p)['crop'])
    assert '27,19°C' in text and '2,19°C' in text and '8–25°C' in text
    assert '17,43 điểm phần trăm' in text and not p['layer2']['stage_reference_link_complete']
    assert p['layer2']['additional_comparison_packets'] and not p['three_layers_complete']
    assert 'chưa tới mưa vừa (trên 8 mm/12 giờ)' in p['layer1']['rain_amount_explanation']
    assert 'mưa to (trên 25 mm/12 giờ)' in p['layer1']['rain_amount_explanation']
    assert '/CongBaoCP/' in p['layer1']['rain_amount_explanation']


def test_enriched_publication_answers_transplant_and_water_spray_with_source_supported_method_not_fake_dry_hour():
    from app.services.agronomy.work_decision import compile_three_layer_evidence,practical_work_publication
    root=Path(__file__).resolve().parents[1];e=reference_enrichment()
    saved={r['case_id']:r for r in map(json.loads,(root/'reports/development/20261208_farmer_advice_finish01/publication_final03/answers.jsonl').read_text(encoding='utf8').splitlines())}
    for case in ['transplant_work/parsed_request','spray_water/parsed_request']:
        p=compile_three_layer_evidence(*three_layer_inputs(case),e)
        old=saved[case]['rendered'];before=deepcopy(old);answer=practical_work_publication(old,p,e)
        assert old==before and answer['generated']==old['generated'] and answer['source_cards']==old['source_cards']
        assert not answer['action_authorized'] and not answer['practical_publication']['exact_dry_hour_selected']
        assert all(t in answer['answer'] for t in old['server_published_constraints'])
        if case.startswith('transplant'):
            assert answer['main_answer'].startswith('**Về tuổi cây, có thể cân nhắc cấy.')
            assert 'chỉ chọn cây có 4–6 lá thật' in answer['main_answer']
            assert 'trồng xong tưới đủ ẩm' in answer['main_answer']
        else:
            assert 'ưu tiên tưới rãnh hoặc nhỏ giọt' in answer['main_answer']
            assert 'Chưa có tài liệu hướng dẫn cụ thể' not in answer['main_answer']
            assert answer['additional_reference_sources']


def test_enrichment_replay_preserves_19work5controls_and_records_knowledge_intervention_without_accuracy_claim():
    from pipelines.development_evaluation import three_layer_replay
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=root/'reports') as folder:
        s=three_layer_replay(Path(folder)/'run',root/'reports/development/20261208_work_recommendations01/payloads',
            root/'reports/development/20261208_farmer_advice_finish01/publication_final03',
            root/'reports/development/20261207_native_work_candidates01/run01',
            root/'reports/development/20261208_weather_interpretation01/replay_final04',
            root/'reports/development/20261207_growth_source_binding01/run02',
            root/'configs/rag_sources/weather_reference_v1.json',
            root/'configs/rag_sources/work_advice_reference_enrichment_v1.json')
        assert (s['work_cases'],s['controls'],s['source_cards_preserved'],s['raw_generation_preserved'])==(19,5,19,19)
        assert s['additional_environment_comparisons']==102 and s['checked_crop_reference_cases']==19
        assert s['stage_specific_environment_cases']==s['all_three_complete_cases']==0
        assert not s['serving_changed'] and s['provider_calls']==0


def test_recommendation_join_uses_reviewed_source_effects_and_keeps_real_phi_dependency():
    from app.services.agronomy.work_decision import compile_work_recommendations
    cases=inputs()
    for case,predicate in [('drainage_work/parsed_request','PREPARE_DRAINAGE'),
                           ('water_work/native_6h','AVOID_EXCESS_IRRIGATION'),
                           ('spray_foliar/parsed_request','AVOID_RAIN_NEAR_APPLICATION')]:
        row=cases[case];rec=compile_work_recommendations(row['prepared'],row['plan'])[0]
        assert predicate in rec['predicates'] and not rec['action_authorized']
        assert not rec['alternative_selected'] and rec['source_ids']
        assert rec['recommendation_sha256']==digest({k:v for k,v in rec.items() if k!='recommendation_sha256'})
    row=cases['spray_near_harvest/parsed_request'];rec=compile_work_recommendations(row['prepared'],row['plan'])[0]
    assert rec['predicates'][0]=='PRODUCT_PHI_REQUIRED' and rec['follow_up_needed']
    assert rec['unresolved_dependencies'][0]['key']=='product_label_and_harvest_interval'
    assert 'ngày thu hoạch đã ghi nhận' in rec['proposal']
    row=cases['spray_water/parsed_request']
    assert not compile_work_recommendations(row['prepared'],row['plan'])


@pytest.mark.parametrize('change',['source_hash','spray_material'])
def test_recommendation_join_rejects_source_or_material_substitution_even_with_resealed_plan(change):
    from app.services.agronomy.work_decision import compile_work_recommendations
    row=inputs()['spray_foliar/parsed_request'];plan=deepcopy(row['plan'])
    if change=='source_hash':
        a=plan['work_weather_assessments'][0];a['source_rules'][0]['source_statement_sha256']='0'*64
        a['assessment_sha256']=digest({k:v for k,v in a.items() if k!='assessment_sha256'})
    else:plan['operations'][0]['material']='water'
    plan['plan_sha256']=digest({k:v for k,v in plan.items() if k!='plan_sha256'})
    with pytest.raises(ValueError,match='WORK_RECOMMENDATION_'):
        compile_work_recommendations(row['prepared'],plan)


def test_recommendation_does_not_turn_unknown_weather_or_individual_advice_into_joint_permission():
    from app.services.agronomy.work_decision import compile_work_recommendations
    row=inputs()['CONF-01-xa_lach']
    assert not compile_work_recommendations(row['prepared'],row['plan'])
    row=inputs()['spray_and_water/parsed_request']
    for rec in compile_work_recommendations(row['prepared'],row['plan']):
        assert rec['relation_permission']=='INDIVIDUAL_CONDITIONAL_ADVICE_NOT_JOINT_SEQUENCE_OR_BEST_DATE'
        assert not rec['alternative_selected'] and not rec['action_authorized']


def test_recommendation_publication_preserves_spray_weather_conditions_and_suppresses_checklist_question():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    answers={r['case_id']:r for r in map(json.loads,(ROOT/'reports/development/20261208_compact_weather01/publication/answers.jsonl').read_text(encoding='utf8').splitlines())}
    for id in ['drainage_work/parsed_request','water_work/native_6h','spray_foliar/parsed_request','spray_near_harvest/parsed_request']:
        r=inputs()[id];raw=answers[id]['output']
        old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v6')
        new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v7')
        assert new['generated']==raw and new['source_cards']==old['source_cards']
        assert new['published_fact_ids']==old['published_fact_ids']
        assert all(x in new['main_answer'] for x in old['server_published_constraints'])
        assert all(x in new['answer'] for x in old['detailed_fact_statements'])
        assert new['checked_work_recommendations'] and not new['action_authorized']
        if id.startswith('spray_foliar'):
            assert 'sáng sớm hoặc chiều mát' in new['main_answer'] and 'cháy lá' in new['main_answer']
            assert 'đã đọc kỹ' not in new['main_answer']
            assert 'đã đọc kỹ' in new['answer']
        if id.startswith('spray_near'):
            assert 'gió quá mạnh' in new['main_answer'] and 'nắng gắt' in new['main_answer']
            assert 'nhãn là bao nhiêu ngày' in new['main_answer']
        if id.startswith('drainage'):
            assert 'khi có hệ thống' not in new['main_answer']

def test_exact_claims_keep_governing_conditions_and_exclude_incomplete_recipe():
    from app.services.agronomy.work_decision import compile_source_bound_claims
    for case in ['CONF-01-xa_lach','transplant_work/parsed_request','actual5-2/native_6h']:
        r=inputs()[case];claims=compile_source_bound_claims(r['prepared'],r['plan'])
        assert claims and all(not c['action_authorized'] for c in claims)
        for c in claims:
            for span in c['spans']:
                source=r['plan']['claims'][span['source_id']]['source_statement']
                assert span['text']==source[span['start']:span['end']]
        text=' '.join(s['text'] for c in claims for s in c['spans'])
        if case.startswith('transplant'):
            assert '4-6 lá thật, cây phát triển cân đối, không bị nhiễm sâu bệnh hại, bộ rễ phát triển mạnh' in text
        if case.startswith('actual5-2'):
            assert '1-2 lá thật' in text and 'pha loãng' not in text and 'bảng' not in text


def test_dependency_followup_uses_source_event_and_product_identity_not_yes_no_checklist():
    from app.services.agronomy.work_decision import compile_decision_followup
    for case,key,term in [('actual5-1/native_6h','first_topdress_date','lần thứ nhất'),
                         ('spray_near_harvest/parsed_request','product_label_and_harvest_interval','thuốc tên gì'),
                         ('transplant_work/parsed_request','observed_true_leaves','bao nhiêu lá thật')]:
        r=inputs()[case];f=compile_decision_followup(r['prepared'],r['plan'])
        assert f['dependency_key']==key and term in f['question']
        assert f['source_ids'] and not f['other_dependencies_resolved']
    for case in ['spray_foliar/parsed_request','CONF-01-ngo','CONF-01-xa_lach']:
        r=inputs()[case];assert compile_decision_followup(r['prepared'],r['plan']) is None


def test_bound_claim_checks_canonical_quote_even_when_outer_plan_resealed():
    from app.services.agronomy.work_decision import compile_source_bound_claims
    r=inputs()['CONF-01-xa_lach'];plan=deepcopy(r['plan'])
    plan['claims']['K3']['source_statement']+=' Tưới thế nào cũng không bị bệnh.'
    plan['plan_sha256']=digest({k:v for k,v in plan.items() if k!='plan_sha256'})
    with pytest.raises(ValueError,match='SOURCE_BOUND_CLAIM_QUOTE_CHANGED'):
        compile_source_bound_claims(r['prepared'],plan)


def test_v8_does_not_publish_model_only_assertions_even_when_a_clock_citation_is_added():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    r=inputs()['CONF-01-xa_lach']
    raw=dict(sections=[dict(operation_id='work-1',proposal=dict(text=
        'Bạn có thể cân nhắc tưới nhẹ; cần lưu ý tình trạng lá ướt và bệnh tại ruộng.',evidence_ids=['K3','N1']),
        source_explanation=None,soil_note=None)],follow_up_question='Bạn có muốn tưới vào buổi sáng không?')
    old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v7')
    new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v8')
    assert 'lá ướt và bệnh' in old['main_answer']
    assert 'lá ướt và bệnh' not in new['main_answer'] and 'có muốn tưới' not in new['answer']
    # This caution exists in canonical restrictions, not in the quoted source.
    # Preserve that metadata, but label its provenance separately from quotes.
    assert 'Giới hạn sử dụng trong kho tri thức (không phải trích nguyên văn)' in new['answer']
    assert raw['sections'][0]['proposal']['text'] not in new['answer']
    assert 'ô doa hay phun sương' in new['main_answer']
    assert new['generated']==raw and new['source_cards']==old['source_cards']
    assert new['published_fact_ids']==old['published_fact_ids']
    assert new['source_bound_claims'] and new['dependency_followup'] is None


def test_v8_sowing_preparation_does_not_claim_high_field_risk_or_sowing_permission():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    from app.services.agronomy.work_decision import compile_work_recommendations
    r=inputs()['sowing_outlook/parsed_request']
    assert not compile_work_recommendations(r['prepared'],r['plan'])
    rec=compile_work_recommendations(r['prepared'],r['plan'],sowing_preparation=True)[0]
    assert rec['predicates']==['WATERLOGGING_SUSCEPTIBILITY'] and not rec['action_authorized']
    raw=dict(sections=[dict(operation_id='work-1',proposal=dict(text=
        'Khi gieo ngò rí, nguy cơ gây úng rất cao, cần chuẩn bị thoát nước.',evidence_ids=['K1']),
        source_explanation=None,soil_note=None)],follow_up_question=None)
    new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v8')
    assert 'nguy cơ gây úng rất cao' not in new['answer']
    assert rec['proposal'] in new['main_answer'] and new['generated']==raw


def test_v8_joint_advice_cannot_omit_the_unresolved_relationship():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    source=ROOT/'reports/development/20261208_work_recommendations01/execution_backend/answers.jsonl'
    raw=next(r['output'] for r in map(json.loads,source.read_text(encoding='utf8').splitlines())
             if r['case_id']=='spray_and_water/parsed_request')
    r=inputs()['spray_and_water/parsed_request']
    n=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v8')
    assert n['source_bound_relationship_note'] in n['main_answer']
    assert 'chưa chỉ dẫn thứ tự hoặc khoảng chờ' in n['main_answer']
    assert n['dependency_followup']['operation_id']=='work-2'
    assert not n['checked_work_decision']['cross_work']['verified_joint_instruction_ids']


ROOT=Path(__file__).resolve().parents[1]
PARENT=ROOT/'reports/development/20261208_answer_ownership01/repair_payloads'


@lru_cache(maxsize=1)
def inputs():
    return {r['case_id']:r for r in map(json.loads,(PARENT/'requests.jsonl').read_text(encoding='utf8').splitlines())}


def test_all_frozen_task_families_have_bound_decisions_before_generation():
    operations=[]
    for row in inputs().values():
        before=deepcopy(row)
        d=build_work_decision(row['prepared'],row['plan'])
        assert row==before and not d['serving_changed']
        if d.get('source_only_unchanged'):continue
        assert d['decision_sha256']==digest({k:v for k,v in d.items() if k!='decision_sha256'})
        assert not d['action_authorized']
        for s in d['sections']:
            operations.append(s['operation']['work'])
            assert not s['required_answer']['soil_input_required']
            assert s['recommended_alternative_id'] is None
            assert all(not x['can_authorize_work'] for x in s['candidate_checks'])
            assert all(p['source_statement']==row['plan']['claims'][p['source_id']]['source_statement'] for p in s['source_paths'])
    assert len(operations)==21
    assert set(operations)=={'IRRIGATION','FERTILIZATION','SPRAY','DRAINAGE','HARVEST','SHADING','SOWING','TRANSPLANTING'}


def test_event_age_and_future_age_match_are_separate_from_action_permission():
    row=inputs()['actual5-1/native_6h'];s=build_work_decision(row['prepared'],row['plan'])['sections'][0]
    paths={p['source_id']:p for p in s['source_paths']}
    assert paths['K1']['unknowns'][0]['key']=='first_topdress_date'
    assert paths['K1']['age_relation']=='NO_COMPARABLE_AGE_WINDOW'
    assert paths['K5']['role']=='INDEPENDENT_INFORMATION_ONLY'
    assert paths['K5']['age_relation']=='BEFORE_SOURCE_WINDOW'
    future=next(c for c in s['candidate_checks'] if c['candidate_id']=='option-6')
    assert future['age_start_days']==17 and future['age_relations']['K5']=='WITHIN_SOURCE_WINDOW'
    assert not future['conditions_verified'] and not future['can_authorize_work']
    assert s['stance']=='CHECK_ACTION_CHANGING_CONDITION_THEN_CONSIDER'


@pytest.mark.parametrize('case,kind',[('spray_and_water/parsed_request','JOINT'),('heat_work/parsed_request','ALTERNATIVES')])
def test_two_independent_sources_do_not_prove_joint_sequence_or_priority(case,kind):
    row=inputs()[case];d=build_work_decision(row['prepared'],row['plan'])
    assert d['cross_work']['kind']==kind and d['cross_work']['must_answer_relationship']
    assert not d['cross_work']['separate_instructions_prove_joint_compatibility']
    assert not d['cross_work']['verified_joint_instruction_ids']
    assert d['cross_work']['preferred_operation_id'] is None


@pytest.mark.parametrize('change,error',[('candidate_age','CANDIDATE_AGE_CHANGED'),('weather','WEATHER_CHANGED')])
def test_valid_outer_hash_cannot_hide_changed_candidate_age_or_assessment(change,error):
    row=inputs()['actual5-1/native_6h'];plan=deepcopy(row['plan'])
    if change=='candidate_age':plan['options'][1]['age_start_days']=99
    else:plan['work_weather_assessments'][0]['rain']['positive_periods']=0
    plan['plan_sha256']=digest({k:v for k,v in plan.items() if k!='plan_sha256'})
    with pytest.raises(ValueError,match=error):build_work_decision(row['prepared'],plan)


def test_opt_in_model_view_gets_decision_not_unbound_candidate_numbers():
    from app.services.agronomy.work_conclusion import conclusion_expression_view
    row=inputs()['actual5-1/native_6h']
    old=conclusion_expression_view(row['packet'],row['plan'])
    new=conclusion_expression_view(row['packet'],row['plan'],prepared=row['prepared'],decision_first=True)
    assert 'checked_work_decision' not in old
    d=new['checked_work_decision'];s=d['sections'][0]
    assert s['stance']=='CHECK_ACTION_CHANGING_CONDITION_THEN_CONSIDER'
    assert 'candidate_checks' not in s and s['weather_relation']['positive_rain_in_known_periods']
    assert not s['weather_relation']['exact_dry_hours_verified']
    assert all('source_statement' not in p and 'conditions' not in p for p in s['source_paths'])
    assert new['selected_operations']==old['selected_operations']


def test_prepare_same24_scope_no_provider_call_and_snapshot_new_compiler():
    from pipelines import development_evaluation as e
    with tempfile.TemporaryDirectory(dir=ROOT/'reports') as folder:
        r=Path(folder);consent=r/'consent.json'
        e.write(consent,dict(provider='Google Gemini',model='gemini-3.5-flash-lite',max_http_requests=23,
            payloads_manifest_sha256=e.sha(PARENT/'manifest.json'),user_confirmation='TEST_ONLY',serving_changed=False))
        summary=e.work_decision_prepare(r/'payloads',PARENT,consent)
        assert summary==dict(cases=24,ready=19,controls=5,new_http_requests=0,serving_changed=False)
        rows=e.json_rows(r/'payloads/requests.jsonl')
        assert all(row['prepared']==inputs()[row['case_id']]['prepared'] for row in rows)
        assert len(e.json_rows(r/'payloads/decisions.jsonl'))==19
        assert e.sha(r/'payloads/source/backend/app/services/agronomy/work_decision.py')==e.sha(ROOT/'backend/app/services/agronomy/work_decision.py')


@pytest.mark.parametrize('count',[[4,6],[4,5,6]])
def test_source_leaf_observation_question_is_not_a_new_dose_or_age_assertion(count):
    from app.services.agronomy.reference_rag import _unbound_followup_numbers
    selected={'op':dict(claims={'K':dict(kind='SOURCE_CONDITIONAL_REFERENCE',
        source_statement='Cây có 4-6 lá thật và rễ khỏe.',trigger={'true_leaf_count':count})})}
    assert not _unbound_followup_numbers('Cây đã có 4–6 lá thật chưa?',selected)
    assert _unbound_followup_numbers('Cây đã có 5–7 lá thật chưa?',selected)
    assert _unbound_followup_numbers('Có 4–6 lá thật thì pha 4 lít được không?',selected)
    assert _unbound_followup_numbers('Có 4–6 lá thật chưa?',{})


def test_negative_inference_limit_is_not_a_forecast_but_positive_clause_still_is():
    from app.services.agronomy.reference_rag import _source_prose_asserts_forecast
    text='Không tự động xác nhận thu sớm chỉ dựa vào dự báo mưa ngày tới.'
    assert not _source_prose_asserts_forecast(text)
    assert _source_prose_asserts_forecast(text+' Ngày mai có mưa lớn.')
    assert _source_prose_asserts_forecast('Dự báo mưa ngày tới nên thu sớm.')


@pytest.mark.parametrize('presentation',['answer-first-v4','weather-first-v5'])
def test_decision_render_rejects_incomplete_table_recipe_in_primary_prose(presentation):
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    row=inputs()['actual5-2/native_6h']
    raw=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Khi cây có 1-2 lá thật, bạn có thể cân nhắc bón thúc lần một.',evidence_ids=['K1']),
        source_explanation=dict(text='Pha loãng phân đạm và lân để tưới.',evidence_ids=['K1']),soil_note=None)],follow_up_question=None)
    with pytest.raises(ValueError,match='INCOMPLETE_TABLE_RECIPE'):
        render_conclusion_expression(row['prepared'],row['plan'],row['packet'],raw,presentation=presentation)


@pytest.mark.parametrize('presentation',['answer-first-v4','weather-first-v5'])
def test_consider_word_does_not_authorize_numeric_clock_from_drought_information(presentation):
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    row=inputs()['CONF-01-cai_cuc']
    raw=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Bạn có thể cân nhắc tưới cho cải cúc trong khoảng từ 22:00 ngày 03/12/2026 đến 02:00 ngày 04/12/2026 khi có điều kiện khô hạn theo tài liệu.',
        evidence_ids=['K1']),source_explanation=None,soil_note=None)],follow_up_question=None)
    with pytest.raises(ValueError,match='CLOCK_NOT_ACTION_PERMISSION'):
        render_conclusion_expression(row['prepared'],row['plan'],row['packet'],raw,presentation=presentation)


@pytest.mark.parametrize('cloud,expected',[(0,0),(100,100),(-1,None),(101,None),(float('nan'),None)])
def test_checked_sky_values_keep_instant_and_reject_invalid_cloud_cover(cloud,expected):
    from app.services.agronomy.work_decision import checked_hourly_work_windows
    from app.schemas.chat import ChatRequest
    from datetime import datetime
    h=hourly_candidate_fixture((0,0))
    h['context']['points'][0].update(cloud_cover_percent=cloud,weather_code=0)
    h['context_sha256']=digest(h['context'])
    result=checked_hourly_work_windows(h,ChatRequest.model_validate(native_case()['original_request']),
        reference_time=datetime.fromisoformat('2026-12-06T09:00:00+07:00'),
        start='2026-12-07T00:00:00+07:00',end='2026-12-07T02:00:00+07:00')
    sample=result['point_samples'][0]
    assert sample['cloud_cover_percent']==expected and sample['weather_code']==0
    assert sample['valid_time']==h['context']['points'][0]['valid_time']
    assert result['zero_rain_windows'][0]['end']=='2026-12-07T02:00:00+07:00'

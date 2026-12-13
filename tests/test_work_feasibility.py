"""Frozen development replay and counterexamples, not agronomic expert gold."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path

import pytest

from app.services.agronomy.reference_rag import digest
from app.services.agronomy.work_feasibility import assess_work_weather,render_work_weather

ROOT=Path(__file__).resolve().parents[1]


@lru_cache
def inputs():
    def rows(path):return {r['case_id']:r for r in map(json.loads,(ROOT/path).read_text(encoding='utf8').splitlines())}
    return (rows('reports/development/20261207_task_benchmark01/payloads/requests.jsonl'),
            rows('reports/development/20261207_native_work_candidates01/run01/candidates.jsonl'),
            json.loads((ROOT/'configs/rag_sources/work_weather_predicates_v1.json').read_text(encoding='utf8')))


@lru_cache
def completion_components():
    from app.services.agronomy.work_dossier import compile_work_components
    folder=ROOT/'reports/development/20261208_source_work_completion01'
    return compile_work_components(json.loads((folder/'source_texts.json').read_text(encoding='utf8')),
        json.loads((folder/'component_reviews.json').read_text(encoding='utf8'))['records'])


def complete(case):
    from app.services.agronomy.work_feasibility import assess_source_completion
    requests,natives,_=inputs();r=requests[case]
    return assess_source_completion(r['prepared'],r['plan'],natives[case]['plan'],completion_components())


@pytest.mark.parametrize('case',list(inputs()[0]))
def test_completion_frozen24_preserves_sources_weather_constraints_and_controls(case):
    from app.services.agronomy.work_feasibility import assess_source_completion,render_source_completion
    requests,natives,_=inputs();r=deepcopy(requests[case]);n=deepcopy(natives[case]['plan'])
    components=deepcopy(completion_components());before=deepcopy((r,n,components))
    result=assess_source_completion(r['prepared'],r['plan'],n,components)
    assert (r,n,components)==before
    if result['source_only_unchanged']:
        assert not result['assessments'] and result['overlay'] is None
        return
    overlay=result['overlay']
    original=r['prepared']['context']['evidence']
    assert overlay['context']['evidence'][:len(original)]==original
    assert len({e['id'] for e in overlay['context']['evidence']})==len(overlay['context']['evidence'])
    for a in result['assessments']:
        c=next(x for x in r['plan']['work_conclusions'] if x['operation_id']==a['operation_id'])
        assert a['mandatory_constraint_ids']==c['mandatory_constraint_ids']
        assert a['candidate_id']==c['candidate_id'] and a['age_relation']==c['age_relation']
        assert not a['action_authorized'] and not a['model_answer_revalidated'] and not a['soil_input_required']
        entry=next(e for e in overlay['context']['evidence'] if e['id']==a['evidence_id'])
        assert json.loads(entry['text'])['source_statement']==a['quote']
        source=overlay['sources'][a['citation']-1]
        assert source['source_url']==a['source']['source_url']
        brief=render_source_completion(a)
        assert brief['source_quote']==a['quote'] and brief['owner']=='SERVER_SOURCE_COMPLETION_BRIEF'


def test_completion_does_not_apply_root_fertilizer_to_foliar_or_pesticide():
    for case in ['spray_foliar/parsed_request','spray_pesticide/native_6h',
                 'spray_unspecified/parsed_request','spray_water/parsed_request',
                 'sowing_outlook/parsed_request','transplant_work/parsed_request']:
        assert not complete(case)['assessments']
    assert complete('actual5-1/native_6h')['assessments'][0]['predicate']=='FERTILIZER_RAIN_LOSS_INFORMATION'


def test_new_coriander_time_reference_does_not_create_a_dry_night_or_seed_harvest_rule():
    from app.services.agronomy.work_feasibility import render_source_completion
    a=complete('CONF-01-ngo')['assessments'][0];text=render_source_completion(a)['text']
    assert '22:00 ngày 03/12–02:00 ngày 04/12' in text
    assert 'không phải giờ tưới đã được chọn' in text
    assert not a['rain']['periods'] and not a['action_authorized']
    assert '90 ngày' not in text and 'Ngưng tưới' not in text
    assert not complete('CONF-01-cai_xanh')['assessments']


def test_completed_brief_keeps_native_sum_not_hourly_rain_intensity_or_soil():
    from app.services.agronomy.work_feasibility import render_source_completion
    a=complete('actual5-1/native_6h')['assessments'][0];brief=render_source_completion(a)
    # The source proof retains unrounded model values; only the farmer text
    # rounds to two decimals. Rounding the carrier would lose reproducibility.
    assert float(a['rain']['total_of_known_periods_mm'])==pytest.approx(5.22848653793335)
    assert a['rain']['covered_hours']=='18.0'
    assert '5,23 mm' in brief['text'] and 'chưa bao phủ trọn' in brief['text']
    assert a['rain']['soil_moisture'] is None and a['rain']['intensity'] is None
    assert 'mưa lớn' not in brief['text'] and 'mưa ít' not in brief['text']


def test_completion_refuses_source_native_and_assessment_mutation():
    from app.services.agronomy.work_feasibility import assess_source_completion,render_source_completion
    requests,natives,_=inputs();case='water_work/native_6h';r=requests[case]
    bad=deepcopy(r['prepared']);bad['context']['requested_end']='2026-12-09T00:00:00+07:00'
    with pytest.raises(ValueError,match='PREPARED_BINDING'):
        assess_source_completion(bad,r['plan'],natives[case]['plan'],completion_components())
    bad_plan=deepcopy(r['plan']);bad_plan['work_conclusions'][0]['candidate_id']='made-up'
    with pytest.raises(ValueError,match='PLAN_CHANGED'):
        assess_source_completion(r['prepared'],bad_plan,natives[case]['plan'],completion_components())
    cs=deepcopy(completion_components());cs[0]['review']['quote']+=' changed'
    with pytest.raises(ValueError,match='binding'):
        assess_source_completion(r['prepared'],r['plan'],natives[case]['plan'],cs)
    n=deepcopy(natives[case]['plan']);n['forecast_sha256']='changed'
    with pytest.raises(ValueError,match='NATIVE_PARENT'):
        assess_source_completion(r['prepared'],r['plan'],n,completion_components())
    a=deepcopy(complete(case)['assessments'][0]);a['quote']='made up'
    with pytest.raises(ValueError,match='ASSESSMENT_CHANGED'):render_source_completion(a)


def assess(case):
    requests,native,catalog=inputs();r=requests[case]
    return assess_work_weather(r['prepared'],r['plan'],native[case]['plan'],catalog)


@pytest.mark.parametrize('case',list(inputs()[0]))
def test_frozen24_source_weather_assessments_preserve_inputs(case):
    requests,natives,catalog=inputs();r=deepcopy(requests[case]);n=deepcopy(natives[case]['plan']);c=deepcopy(catalog)
    before=deepcopy((r,n,c));result=assess_work_weather(r['prepared'],r['plan'],n,c)
    assert (r,n,c)==before
    for item in result:
        assert not item['action_authorized'] and not item['soil_input_required']
        assert item['rain']['soil_moisture'] is None and item['rain']['intensity'] is None
        for rule in item['source_rules']:assert rule['source_id'] in r['plan']['claims']
        for line in render_work_weather(item):
            assert line['owner']=='SERVER_CHECKED_SOURCE_WEATHER_REASONING'
            assert line['weather_fact_ids']


def test_sowing_uses_future_native_periods_not_a_fabricated_full_horizon():
    a=assess('sowing_outlook/parsed_request')[0];rain=a['rain']
    assert len(rain['periods'])==57 and rain['positive_periods']==57
    assert rain['periods_starting_before_question_excluded']==2
    assert rain['covered_hours']=='342.0' and rain['requested_hours']=='360.0'
    assert not rain['complete_requested_window']
    text=render_work_weather(a)[0]['text']
    assert '110,38 mm' in text and 'chưa phải tổng toàn bộ' in text
    assert 'chưa chứng minh mưa lớn' in text


def test_fertilizer_and_unrelated_spray_do_not_borrow_a_rain_rule():
    for case in ['actual5-1/native_6h','actual5-2/native_6h','spray_water/parsed_request','spray_unspecified/parsed_request']:
        assert all(not r['source_rules'] and not render_work_weather(r) for r in assess(case))


def test_product_phi_precedes_weather_without_inventing_days():
    text=render_work_weather(assess('spray_near_harvest/parsed_request')[0])
    assert text[0]['source_rule_id']=='source-weather-6'
    assert 'Nếu không bảo đảm thời gian cách ly thì không phun' in text[0]['text']
    assert text[1]['source_rule_id']=='source-weather-2'


def test_unreviewed_source_and_forecast_mutations_are_not_silent():
    reqs,ns,cat=inputs();case='spray_foliar/parsed_request';r=deepcopy(reqs[case]);n=deepcopy(ns[case]['plan'])
    n['forecast_sha256']='DIFFERENT'
    with pytest.raises(ValueError,match='NATIVE_PARENT_CHANGED'):assess_work_weather(r['prepared'],r['plan'],n,cat)
    c=deepcopy(cat);c['rules'][0]['premise_quote']='A fabricated agronomic rule'
    with pytest.raises(ValueError,match='SOURCE_PREMISE_CHANGED'):assess_work_weather(r['prepared'],r['plan'],ns[case]['plan'],c)
    a=assess(case)[0];a['rain']['total_of_known_periods_mm']='0'
    with pytest.raises(ValueError,match='ASSESSMENT_CHANGED'):render_work_weather(a)

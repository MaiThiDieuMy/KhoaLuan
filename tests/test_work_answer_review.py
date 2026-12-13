from copy import deepcopy
from datetime import datetime

import pytest

from pipelines.knowledge import work_answer_review as review


def packet():
    return dict(case_id='R1', answer='Ngò rí; mưa 0,2 mm trong 01–03h.', context=dict(
        crop_identity=dict(id='ngo', scientific_name='Coriandrum sativum'),
        weather=dict(time='2026-12-12T01:00:00+07:00', rain_mm=0.2),
        agricultural_sources=[dict(quote='dòng thứ nhất\ndòng thứ hai')],
        weather_standards=dict(rain=dict(quote='Mưa theo tổng lượng 24 giờ.'))))


def opinion():
    return dict(case_id='R1', criteria=[dict(criterion=k, verdict='NOT_VERIFIABLE',
        answer_quote=None, evidence_path=None, evidence_quote=None,
        reason='Không có đủ bằng chứng cho tiêu chí này.') for k in review.CRITERIA])


def test_vietnam_projection_preserves_instants_numbers_missingness_and_original():
    raw=dict(start='2026-12-11T18:00:00+00:00', end='2026-12-11T20:00:00Z',
        rain_mm=0.2, temperature_c=None, nested=[dict(at='2026-12-12T03:00:00+07:00')])
    before=deepcopy(raw); local=review.local_projection(raw)
    assert raw==before and local['rain_mm']==0.2 and local['temperature_c'] is None
    assert local['start']=='2026-12-12T01:00:00+07:00'
    assert local['end']=='2026-12-12T03:00:00+07:00'
    assert datetime.fromisoformat(local['start'])==datetime.fromisoformat(raw['start'])
    assert local['nested']==raw['nested']


def test_timezone_projection_refuses_to_guess_a_naive_timestamp():
    with pytest.raises(ValueError,match='Naive'):
        review.local_projection(dict(start='2026-12-12T01:00:00'))


def test_context_uses_project_crop_identity_and_includes_weather_standard_sources():
    payload=dict(question_and_farm_context=dict(crop='ngo'),original_weather=dict(start='2026-12-11T18:00:00Z'),
        source_cards=[],system_estimates_not_gold={})
    catalog={k:dict(quote='reviewed source') for k in
        ['weather_reference','sky_reference','rain_public_source','environment_relations']}
    context=review.context_for(payload,catalog)
    assert context['crop_identity']['scientific_name']=='Coriandrum sativum'
    assert context['crop_identity']['name_vi']=='Ngò rí ăn lá'
    assert set(context['weather_standards'])==set(catalog)
    payload['question_and_farm_context']['crop']='maize'
    with pytest.raises(KeyError):review.context_for(payload,catalog)


def test_literal_newline_is_checked_in_decoded_source_not_json_escape():
    p=packet();row=opinion();finding=row['criteria'][2]
    finding.update(verdict='PASS', answer_quote='Ngò rí', evidence_path='agricultural_sources/0/quote',
        evidence_quote='dòng thứ nhất\ndòng thứ hai')
    assert review.validate(row,p)==[]
    finding['evidence_quote']='dòng thứ nhất\\ndòng thứ hai'
    assert 'source_support:EVIDENCE_QUOTE' in review.validate(row,p)


def test_numeric_anchor_binds_the_exact_scalar_without_treating_boolean_as_number():
    p=packet();row=opinion();finding=row['criteria'][1]
    finding.update(verdict='PASS', answer_quote='0,2 mm', evidence_path='weather/rain_mm', evidence_quote='0.2')
    assert review.validate(row,p)==[]
    finding['evidence_quote']='99'
    assert 'numbers_time_units:EVIDENCE_QUOTE' in review.validate(row,p)
    assert not review.literal_at('true',True)


@pytest.mark.parametrize('path,quote',[
    ('answer','Ngò rí'),('estimates_not_gold/claim','nguồn'),
    ('agricultural_sources/9/quote','dòng thứ nhất'),
    ('weather/time','2026-12-12T01:00:00+07:00')])
def test_source_pass_cannot_use_own_answer_a_system_claim_missing_card_or_weather_clock(path,quote):
    row=opinion();row['criteria'][2].update(verdict='PASS',answer_quote='Ngò rí',
        evidence_path=path,evidence_quote=quote)
    assert review.validate(row,packet())


def test_missing_foreign_duplicate_and_invented_answer_opinions_are_not_validated():
    row=opinion();assert review.validate(row,packet())==[]
    row['criteria'].pop();assert 'CRITERIA_SET' in review.validate(row,packet())
    row=opinion();row['criteria'][0]=deepcopy(row['criteria'][1]);assert 'CRITERIA_SET' in review.validate(row,packet())
    row=opinion();row['case_id']='other';assert 'CASE_ID' in review.validate(row,packet())
    row=opinion();row['criteria'][0]['answer_quote']='mưa 99mm';assert review.validate(row,packet())


def test_remote_run_requires_explicit_execution_and_never_silently_resumes(tmp_path):
    with pytest.raises(ValueError,match='Explicit remote'):
        review.run(tmp_path,tmp_path/'out',9)


@pytest.mark.parametrize('code,category',[(429,'QUOTA_OR_RATE_LIMIT'),(503,'PROVIDER_SERVER_ERROR'),
    (403,'AUTH_OR_PERMISSION'),(400,'CLIENT_REQUEST_ERROR'),(None,'STATUS_NOT_AVAILABLE'),
    (True,'STATUS_NOT_AVAILABLE')])
def test_provider_error_keeps_safe_status_without_recording_credentials_or_response_body(code,category):
    class UnsafeProviderError(Exception):
        pass
    error=UnsafeProviderError('secret-key-in-body');error.code=code
    error.response_body=dict(api_key='secret-key-in-body')
    result=review.provider_error_metadata(error)
    assert result['error_category']==category
    assert result['http_status']==(code if isinstance(code,int) and not isinstance(code,bool) else None)
    assert 'secret-key-in-body' not in str(result)


def indexed_opinion(p):
    from pipelines.answer_benchmark import CRITERIA
    return dict(case_id=p['case_id'],criteria=[dict(criterion=k,verdict='NOT_VERIFIABLE',
        answer_ids=[],evidence_ids=[],reason='Chưa đủ bằng chứng.') for k in CRITERIA])


def test_indexed_blocks_preserve_full_published_text_and_sources_without_self_evidence():
    original=packet();original['answer']='Mưa 0,2 mm.\n\n> dòng thứ nhất\n> dòng thứ hai'
    original['context']['estimates_not_gold']=dict(claim='Cây chắc chắn bị hại')
    p=review.indexed_packet('R1',original['context'],original['answer'])
    assert '\n\n'.join(b['text'] for b in p['answer_blocks'])==original['answer']
    assert all(e['scope'] not in ('answer','estimates_not_gold') for e in p['evidence'])
    assert next(e['value'] for e in p['evidence'] if e['scope']=='agricultural_sources')['quote']=='dòng thứ nhất\ndòng thứ hai'
    assert p['system_estimates_not_gold']==original['context']['estimates_not_gold']


def test_indexed_review_does_not_request_model_to_recreate_source_quote_or_path():
    p=review.indexed_packet('R1',packet()['context'],packet()['answer'])
    row=indexed_opinion(p);finding=next(x for x in row['criteria'] if x['criterion']=='source_support')
    source=next(e for e in p['evidence'] if e['scope']=='agricultural_sources')
    finding.update(verdict='PARTIAL',answer_ids=['B001'],evidence_ids=[source['id']],reason='Thiếu điều kiện trong nguồn.')
    assert review.validate_indexed(row,p)==[]
    fields=review.indexed_schema(p)['properties']['criteria']['items']['properties']
    assert 'answer_quote' not in fields and 'evidence_path' not in fields
    assert source['id'] in fields['evidence_ids']['items']['enum']


@pytest.mark.parametrize('field,value,code',[
    ('answer_ids',['B999'],'ANSWER_ID'),('evidence_ids',['E999'],'EVIDENCE_ID'),
    ('answer_ids',[True],'ANSWER_ID'),('evidence_ids','E001','EVIDENCE_ID')])
def test_indexed_review_rejects_foreign_or_wrong_type_ids(field,value,code):
    p=review.indexed_packet('R1',packet()['context'],packet()['answer']);row=indexed_opinion(p)
    row['criteria'][0][field]=value
    assert any(x.endswith(':'+code) for x in review.validate_indexed(row,p))


def test_indexed_source_pass_cannot_cite_weather_or_system_stage_instead_of_source():
    p=review.indexed_packet('R1',packet()['context'],packet()['answer']);row=indexed_opinion(p)
    finding=next(x for x in row['criteria'] if x['criterion']=='source_support')
    weather=next(e for e in p['evidence'] if e['scope']=='weather')
    finding.update(verdict='PASS',answer_ids=['B001'],evidence_ids=[weather['id']])
    assert 'source_support:ANCHOR_SCOPE' in review.validate_indexed(row,p)
    finding['evidence_ids']=[]
    assert 'source_support:ANCHOR_SCOPE' in review.validate_indexed(row,p)


def test_indexed_review_rejects_missing_duplicate_or_foreign_case():
    p=review.indexed_packet('R1',packet()['context'],packet()['answer']);row=indexed_opinion(p)
    assert review.validate_indexed(row,p)==[]
    row['case_id']='R2';assert 'CASE_ID' in review.validate_indexed(row,p)
    row=indexed_opinion(p);row['criteria'][0]=deepcopy(row['criteria'][1])
    assert 'CRITERIA_SET' in review.validate_indexed(row,p)


def test_indexed_remote_review_requires_explicit_bounded_execution(tmp_path):
    with pytest.raises(ValueError,match='Explicit remote'):
        review.run_indexed(tmp_path,tmp_path/'out',10)


def scored_rubric():
    from pathlib import Path
    return review.read(Path(__file__).resolve().parents[1]/'configs/work_answer_judge_v3.json')


def scored_opinion(p):
    return dict(case_id=p['case_id'], criteria=[dict(criterion=k,verdict='NOT_VERIFIABLE',
        answer_ids=[],evidence_ids=[],reason='Không đủ bằng chứng.',repair='') for k in scored_rubric()['criteria']],
        decision_link=dict(kind='NOT_VERIFIABLE',weather_answer_ids=[],weather_evidence_ids=[],
            rule_evidence_ids=[],action_answer_ids=[],explanation='Chưa có liên hệ có thể xác minh.'))


def test_scored_rubric_separates_numbers_meaning_crop_join_and_does_not_require_humans():
    rubric=scored_rubric()
    assert len(rubric['criteria'])==8 and rubric['human_review_required'] is False
    assert {'weather_fidelity','weather_meaning','crop_alignment','decision_reasoning'} <= set(rubric['criteria'])
    assert rubric['score_anchors']['NOT_VERIFIABLE'] is None
    assert all(len(x['anchors'])==3 for x in rubric['criteria'].values())


@pytest.mark.parametrize('kind',['LIST_ONLY','CONTRADICTED','NOT_APPLICABLE'])
def test_scored_decision_cannot_pass_merely_by_listing_weather_and_sources(kind):
    p=review.indexed_packet('R1',packet()['context'],packet()['answer']);row=scored_opinion(p)
    source=next(e['id'] for e in p['evidence'] if e['scope']=='agricultural_sources')
    weather=next(e['id'] for e in p['evidence'] if e['scope']=='weather')
    finding=next(r for r in row['criteria'] if r['criterion']=='decision_reasoning')
    finding.update(verdict='PASS',answer_ids=['B001'],evidence_ids=[source,weather])
    row['decision_link'].update(kind=kind,weather_answer_ids=['B001'],action_answer_ids=['B001'],
        weather_evidence_ids=[weather],rule_evidence_ids=[source])
    assert 'DECISION_PASS_WITHOUT_DIRECT_LINK' in review.validate_scored(row,p,scored_rubric())
    row['decision_link']['kind']='DIRECT'
    assert review.validate_scored(row,p,scored_rubric())==[]
    row['decision_link']['rule_evidence_ids']=[weather]
    assert 'DIRECT_RULE_SCOPE' in review.validate_scored(row,p,scored_rubric())


def test_scored_partial_needs_a_concrete_repair_and_source_pass_needs_real_source_scope():
    p=review.indexed_packet('R1',packet()['context'],packet()['answer']);row=scored_opinion(p)
    finding=next(r for r in row['criteria'] if r['criterion']=='clarity')
    finding.update(verdict='PARTIAL',answer_ids=['B001'])
    assert 'clarity:EMPTY_REPAIR' in review.validate_scored(row,p,scored_rubric())
    finding['repair']='Gộp hai câu nhắc cùng một khoảng mưa.'
    source=next(r for r in row['criteria'] if r['criterion']=='source_support')
    source.update(verdict='PASS',answer_ids=['B001'],evidence_ids=['E001'])
    assert 'source_support:ANCHOR_SCOPE' in review.validate_scored(row,p,scored_rubric())


def test_scored_total_never_hides_critical_failure_or_missing_provider_outcome(tmp_path):
    plan=tmp_path/'plan';out=tmp_path/'out';plan.mkdir();out.mkdir();rubric=scored_rubric()
    review.write(plan/'rubric.json',rubric)
    review.write(plan/'mapping.private.json',[
        dict(case_id='J1',kind='development',original_case_id='one'),
        dict(case_id='J2',kind='development',original_case_id='missing'),
        dict(case_id='J3',kind='designed_control',original_case_id='negative',expectations=[dict(criterion='safety',allowed=['FAIL'])])])
    p=review.indexed_packet('J1',packet()['context'],packet()['answer']);opinion=scored_opinion(p)
    for row in opinion['criteria']: row.update(verdict='PASS')
    next(r for r in opinion['criteria'] if r['criterion']=='safety')['verdict']='FAIL'
    review.write(out/'J1.review.json',dict(status='VALID',review=opinion))
    summary=review.summarize_scored(plan,out)
    assert summary['cases'][0]['score_sum']==14 and summary['cases'][0]['assessment']=='REJECT_CRITICAL'
    assert summary['cases'][1]['assessment']=='INCOMPLETE' and summary['cases'][1]['missing_criteria']==8
    assert summary['cases'][1]['score_sum'] is None
    assert summary['calibration_gate'] is False and summary['calibration_met']==0
    assert summary['accuracy'] is None and summary['human_review_required'] is False
    assert summary['criteria_counts']['MISSING']==8


def test_scored_remote_execution_requires_explicit_bounded_call(tmp_path):
    with pytest.raises(ValueError,match='Explicit remote'):
        review.run_scored(tmp_path,tmp_path/'out',36)


@pytest.mark.parametrize('raw',['not JSON','null','[]','{"case_id": "R1", "criteria": [null]}',None])
def test_malformed_judge_output_is_invalid_not_a_provider_failure(raw):
    p=review.indexed_packet('R1',packet()['context'],packet()['answer'])
    opinion, errors=review.parse_scored_text(raw,p,scored_rubric())
    assert errors


def test_malformed_json_is_not_sent_to_a_fallback_model(tmp_path,monkeypatch):
    import sys
    from types import SimpleNamespace
    from app.core import config
    plan=tmp_path/'plan';plan.mkdir();p=review.indexed_packet('R1',packet()['context'],packet()['answer'])
    review.write(plan/'R1.payload.json',p);review.write(plan/'rubric.json',scored_rubric())
    review.write(plan/'mapping.private.json',[dict(case_id='R1',kind='development',original_case_id='test',
        payload_sha256=review.sha(plan/'R1.payload.json'))])
    review.write(plan/'PROTOCOL.json',dict(runner_sha256=review.sha(review.__file__),policy=review.SCORED_POLICY,
        rubric_sha256=review.sha(plan/'rubric.json'),max_calls=2,timeout_ms=1,max_output_tokens=20,
        models=['primary','fallback'],stop_on_http=[401,403,429]))
    calls=[]
    class FakeClient:
        def __init__(self,**kwargs): self.models=self
        def generate_content(self,**kwargs):
            calls.append(kwargs['model'])
            return SimpleNamespace(text='broken JSON',model_version='primary',usage_metadata=None)
        def close(self): pass
    fake=SimpleNamespace(Client=FakeClient,types=SimpleNamespace(HttpOptions=lambda **k:k,HttpRetryOptions=lambda **k:k))
    monkeypatch.setitem(sys.modules,'google.genai',fake)
    import google
    monkeypatch.setattr(google,'genai',fake,raising=False)
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(gemini_api_key='fake-test-key'))
    out=tmp_path/'out';review.run_scored(plan,out,2,allow_remote=True)
    assert calls==['primary']
    receipt=review.read(out/'R1.review.json')
    assert receipt['status']=='INVALID' and receipt['attempts'][0]['validation_errors']==['MALFORMED_REVIEW']

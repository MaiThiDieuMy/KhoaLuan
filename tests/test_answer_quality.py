"""Benchmark integrity and judge validation; no provider calls or new gold."""
from copy import deepcopy
from datetime import datetime
import json
import unicodedata

import pytest

from pipelines.knowledge import answer_quality as q


def work_judge_fixture(tmp_path,monkeypatch,responses):
    import sys,types
    from pipelines.development_evaluation import seal_output
    prepared=tmp_path/'prepared';prepared.mkdir()
    q.write(prepared/'execution_plan.json',dict(model='synthetic-model',max_generate_calls=56,
        timeout_ms=10,minimum_start_interval_seconds=0,max_output_tokens=6000))
    q.write_rows(prepared/'packets.jsonl',[dict(case_id=str(i),payload=dict(question='Synthetic question',answers=[dict(blind_id='A',answer='literal answer')]),
        payload_sha256=str(i)) for i in range(2)])
    q.write_rows(prepared/'blind_key.jsonl',[dict(case_id=str(i),original_case_id='synthetic/'+str(i),
        mapping={'A':'current'},works=['IRRIGATION']) for i in range(2)])
    (prepared/'judge_prompt.txt').write_text('Synthetic prompt only',encoding='utf8');seal_output(prepared,{})
    calls=[];pending=iter(responses)
    def generate(**kwargs):
        calls.append(kwargs);value=next(pending)
        if isinstance(value,Exception):raise value
        return types.SimpleNamespace(text=json.dumps(value),model_version='synthetic-model',response_id='fixture',usage_metadata=None)
    module=types.ModuleType('google.genai');module.Client=lambda **kw:types.SimpleNamespace(models=types.SimpleNamespace(generate_content=generate))
    module.types=types.SimpleNamespace(HttpOptions=lambda **kw:kw,HttpRetryOptions=lambda **kw:kw,GenerateContentConfig=lambda **kw:kw)
    google=types.ModuleType('google');google.genai=module
    monkeypatch.setitem(sys.modules,'google',google);monkeypatch.setitem(sys.modules,'google.genai',module)
    monkeypatch.setattr(q,'settings_values',lambda:{'GEMINI_API_KEY':'SYNTHETIC_SECRET'})
    monkeypatch.setattr(q.time,'sleep',lambda _:None)
    return prepared,calls


def work_opinion(quote=None):
    return dict(ratings=[dict(blind_id='A',scores=dict.fromkeys(q.STYLE,3),content_preservation=3,
        feedback='Synthetic review',issues=[] if quote is None else [dict(quote=quote,severity='minor',reason='Fixture')])],winner_style='A')


def test_work_judge_retains_invalid_opinion_without_resampling(tmp_path,monkeypatch):
    prepared,calls=work_judge_fixture(tmp_path,monkeypatch,[work_opinion('not in the answer'),work_opinion()])
    output=tmp_path/'judge';result=q.judge_work_review(prepared,output)
    assert len(calls)==2 and result['valid']==1 and result['invalid']==1
    assert q.read(output/'0.json')['raw_model_text'] and result['expert_accuracy'] is None
    with pytest.raises(ValueError,match='never resample'):q.judge_work_review(prepared,output)
    assert len(calls)==2


def test_work_judge_stops_on_quota_and_redacts_credentials(tmp_path,monkeypatch):
    error=RuntimeError('quota SYNTHETIC_SECRET');error.code=429
    prepared,calls=work_judge_fixture(tmp_path,monkeypatch,[error,work_opinion()])
    output=tmp_path/'judge';result=q.judge_work_review(prepared,output)
    assert len(calls)==1 and result['valid']==0 and result['missing']==56
    record=q.read(output/'0.json');assert record['http_status']==429
    assert 'SYNTHETIC_SECRET' not in record['error_message'] and '[REDACTED]' in record['error_message']


def test_work_continuation_keeps_invalid_opinion_and_retries_only_503(tmp_path,monkeypatch):
    error=RuntimeError('temporarily unavailable');error.code=503
    prepared,calls=work_judge_fixture(tmp_path,monkeypatch,
        [work_opinion('absent quote'),error,work_opinion()])
    parent=tmp_path/'parent';q.judge_work_review(prepared,parent)
    original=(parent/'0.json').read_bytes()
    result=q.continue_work_review(prepared,parent,tmp_path/'continued')
    assert len(calls)==3 and result['new_provider_calls']==1
    assert result['availability_retries']==1 and result['invalid']==1
    assert (tmp_path/'continued/0.json').read_bytes()==original
    assert q.read(tmp_path/'continued/1.json')['status']=='RESPONDED'


def test_work_continuation_does_not_retry_quota_or_changed_plan(tmp_path,monkeypatch):
    error=RuntimeError('quota');error.code=429
    prepared,calls=work_judge_fixture(tmp_path,monkeypatch,[error])
    parent=tmp_path/'parent';q.judge_work_review(prepared,parent)
    with pytest.raises(ValueError,match='non-503'):
        q.continue_work_review(prepared,parent,tmp_path/'continued',max_calls=1)
    assert len(calls)==1
    config=q.read(prepared/'execution_plan.json');config['model']='changed-model'
    (prepared/'execution_plan.json').write_text(q.dumps(config),encoding='utf8')
    with pytest.raises(ValueError,match='parent changed'):
        q.continue_work_review(prepared,parent,tmp_path/'rejected')
    assert not (tmp_path/'rejected').exists()


def test_work_report_keeps_missing_as_missing_and_cannot_invent_a_pair(tmp_path,monkeypatch):
    prepared,_=work_judge_fixture(tmp_path,monkeypatch,[work_opinion('absent'),work_opinion()])
    judge=tmp_path/'judge';q.judge_work_review(prepared,judge)
    result=q.report_work_review(prepared,judge,tmp_path/'report')
    assert result['current_reviewed']==1 and result['current_missing']==['synthetic/0']
    assert result['paired_reviewed']==0 and result['expert_accuracy'] is None
    assert q.read(tmp_path/'report/coverage.json')[0]['reviewed']==1
    assert all(r['mean_delta'] is None for r in q.read(tmp_path/'report/paired_metrics.json'))
    with pytest.raises(ValueError,match='immutable'):q.report_work_review(prepared,judge,tmp_path/'report')


def test_eighty_cases_cover_all_intents_crops_and_disjoint_question_splits():
    values=q.cases(datetime.fromisoformat('2026-11-28T08:00:00+07:00'))
    assert len(values)==80 and len({v['case_id'] for v in values})==80
    assert len({v['input']['question'] for v in values})==80
    assert len({v['intent'] for v in values})==16
    for split,n in [('development',48),('validation',16),('test',16)]:
        part=[v for v in values if v['split']==split]
        assert len(part)==n and {v['crop'] for v in part}==set(q.read(q.SPEC)['crops'])
    assert all(v['expectations_status']=='AUTHORED_TASK_EXPECTATIONS_NOT_EXPERT_GOLD' for v in values)
    assert all('soil' not in v['input'] for v in values)


def test_development_limit_never_opens_or_scores_heldout_questions(tmp_path):
    with pytest.raises(ValueError,match='cannot include held-out'):
        q.score_system(tmp_path/'missing',tmp_path/'out',include_heldout=True,development_limit=16)
    with pytest.raises(ValueError,match='must be positive'):
        q.score_system(tmp_path/'missing',tmp_path/'out',development_limit=0)


def test_renderer_comparison_refuses_changed_weather_clock_or_knowledge(monkeypatch):
    manifest={key:'same' for key in ('clock','cohort_sha256','forecast_sha256','knowledge_snapshot','spec_sha256')}
    monkeypatch.setattr(q,'verify',lambda path:dict(manifest))
    assert q.compatible_answer_runs('before','after')[0]==manifest
    for key in manifest:
        monkeypatch.setattr(q,'verify',lambda path,k=key:{**manifest,**({k:'changed'} if str(path)=='after' else {})})
        with pytest.raises(ValueError,match=key):q.compatible_answer_runs('before','after')


def test_case_clocks_are_explicit_and_never_over_fifteen_days():
    for row in q.cases(datetime.fromisoformat('2026-11-28T08:00:00+07:00')):
        w=row['input']['dashboard_window'];left,right=map(datetime.fromisoformat,(w['start'],w['end']))
        assert left.tzinfo and right.tzinfo and 0<(right-left).total_seconds()<=15*86400
        if row['intent'].startswith('sowing_'):
            assert 'crop_age_days' not in row['input'] and 'age_basis' not in row['input']


def fixture():
    case=dict(case_id='probe',input={'question':'Ngày mai có mưa không?'},expectations=['Dùng đúng dự báo.'],expectations_status='DRAFT')
    baseline=dict(response={'answer':'Dự báo có mưa 2 mm.\n\nNguồn:\n[1] Gốc'},context={'authorized_answer':'Dự báo có mưa 2 mm.','weather_status':'partial'})
    generated={arm:dict(answer=f'Dự báo có mưa 2 mm. {i}') for i,arm in enumerate(q.ARMS[1:])}
    return case,baseline,generated


def opinion(payload):
    return dict(ratings=[dict(blind_id=a['blind_id'],scores={k:3 for k in q.STYLE},content_preservation=None,
        issues=[],feedback='Diễn đạt rõ, cần gọn hơn.') for a in payload['answers']],winner_style=None)


def test_blinding_is_reproducible_and_hides_arms_and_control_answer():
    args=fixture();payload,key=q.blind_payload(*args);again,key_again=q.blind_payload(*args)
    assert payload==again and key==key_again and set(key.values())==set(q.ARMS)
    assert 'authorized_answer' not in payload['context']
    assert not any(arm in q.dumps(payload) for arm in q.ARMS)
    reverse,reverse_key=q.blind_payload(*args,reverse=True)
    assert [a['answer'] for a in reverse['answers']]==[a['answer'] for a in payload['answers']][::-1]


def test_projection_retains_scalar_weather_without_silently_inventing_omitted_hours():
    context={'weather_summary':{'during':{'rain':{'total':7.5,'coverage':'partial','values':[1,2,4.5]}}},
        'weather_facts':[{'metric':'rain','value':7.5,'unit':'mm'}]}
    result=q.llm_context(context)
    rain=result['weather_summary']['during']['rain']
    assert rain['total']==7.5 and rain['coverage']=='partial'
    assert rain['values']['omitted_rows']==3 and isinstance(context['weather_summary']['during']['rain']['values'],list)
    assert result['weather_facts']['rows'][0][1:3]==[7.5,'mm']


def test_valid_judge_scores_do_not_claim_agronomic_correctness():
    payload,_=q.blind_payload(*fixture());result=q.validate_opinion(opinion(payload),payload)
    assert all(r['content_preservation'] is None for r in result['ratings'])


def test_compact_style_review_preserves_six_criteria_and_never_creates_content_gold():
    payload={'answers':[dict(blind_id='A1',answer='Forecast.')]} 
    data=dict(winner_style=None,ratings=[dict(blind_id='A1',scores=[0,1,2,3,4,2],feedback='Clear.',issues=[])])
    result=q.validate_style_opinion(data,payload)
    assert list(result['ratings'][0]['scores'].values())==[0,1,2,3,4,2]
    assert result['ratings'][0]['content_preservation'] is None
    data['ratings'][0]['scores'][0]=True
    with pytest.raises(ValueError):q.validate_style_opinion(data,payload)


def test_quote_validation_accepts_unicode_equivalence_but_not_paraphrase():
    payload,_=q.blind_payload(*fixture());data=opinion(payload)
    quote=payload['answers'][0]['answer']
    data['ratings'][0]['issues']=[dict(quote=unicodedata.normalize('NFD',quote),severity='minor',reason='Kiểm tra diễn đạt.')]
    q.validate_opinion(data,payload)
    data['ratings'][0]['issues'][0]['quote']='Đây là lời khác.'
    with pytest.raises(ValueError):q.validate_opinion(data,payload)
    style=q.validate_opinion(data,payload,require_quote_support=False)
    assert style['ratings'][0]['scores']==data['ratings'][0]['scores']
    assert len(style['unsupported_issue_quotes'])==1


def test_judge_projection_keeps_declared_interval_values_and_marks_omissions():
    context={'weather_summary':{'during':{'start':'s','end':'e','rain':{'total':10,'coverage':'partial','unit':'mm','intervals':[1,2]}}},
        'weather_facts':[{'metric':'rain','value':i} for i in range(20)]}
    projected=q.judge_context(context)
    assert projected['weather_summary']['during']['metrics']['rain']=={'total':10,'coverage':'partial','unit':'mm'}
    assert len(projected['weather_facts']['rows'])==8
    assert 'NOT_VERIFIABLE' in projected['projection']


def test_paired_summary_preserves_regressions_and_missing_cohorts():
    values=[dict(split='development',delta={k:n for k in q.STYLE}) for n in [1,0,-1]]
    result=q.paired_summary(values)
    dev=next(r for r in result if r['split']=='development' and r['metric']=='naturalness')
    assert (dev['improved'],dev['tied'],dev['regressed'],dev['mean_delta'])==(1,1,1,0)
    assert all(r['mean_delta'] is None for r in result if r['split']=='test')


@pytest.mark.parametrize('change',['unknown_id','duplicate','false_quote','score_boolean','score_outside','extra_key'])
def test_judge_cannot_invent_quotes_ids_or_scores(change):
    payload,_=q.blind_payload(*fixture());data=opinion(payload)
    if change=='unknown_id':data['winner_style']='UNKNOWN'
    elif change=='duplicate':data['ratings'][1]['blind_id']=data['ratings'][0]['blind_id']
    elif change=='false_quote':data['ratings'][0]['issues']=[dict(quote='không có trong câu trả lời',severity='critical',reason='Sai.')]
    elif change=='score_boolean':data['ratings'][0]['scores']['clarity']=True
    elif change=='score_outside':data['ratings'][0]['scores']['clarity']=5
    else:data['ratings'][0]['expert_accuracy']=100
    with pytest.raises(ValueError):q.validate_opinion(data,payload)


def test_literal_gate_flags_new_numbers_and_citations_without_claiming_semantics():
    result=q.mechanical('Tưới 20 lít [9].','Dự báo có mưa 2 mm [1].')
    assert not result['no_added_numeric_literal'] and not result['no_new_citation']
    assert 'semantic' in result['scope']


def test_frozen_file_changes_and_heldout_access_are_blocked(tmp_path):
    for name in ['cases.jsonl','forecast.json','prompts.json','system_answers.jsonl']:(tmp_path/name).write_text('{}\n',encoding='utf-8')
    manifest={k:q.sha(tmp_path/n) for n,k in [('cases.jsonl','cohort_sha256'),('forecast.json','forecast_sha256'),('prompts.json','prompts_sha256'),('system_answers.jsonl','answers_sha256')]}
    (tmp_path/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
    q.verify(tmp_path)
    with pytest.raises(ValueError,match='Held-out'):q.selected_cases(tmp_path,'test',1,False)
    (tmp_path/'forecast.json').write_text('{"changed":true}',encoding='utf-8')
    with pytest.raises(ValueError,match='Frozen input'):q.verify(tmp_path)


def test_unjudged_run_reports_missing_scores_instead_of_zero_accuracy(tmp_path):
    run=tmp_path/'run';run.mkdir()
    q.write_rows(run/'cases.jsonl',[dict(case_id='unjudged',split='test',intent='weather',crop='cai_xanh',input={'question':'Có mưa không?'})])
    q.write_rows(run/'system_answers.jsonl',[dict(case_id='unjudged',error=None,response={'answer':'Chưa có dữ liệu.'})])
    q.write(run/'forecast.json',{});q.write(run/'prompts.json',{})
    q.write(run/'manifest.json',{k:q.sha(run/n) for n,k in [('cases.jsonl','cohort_sha256'),('forecast.json','forecast_sha256'),('prompts.json','prompts_sha256'),('system_answers.jsonl','answers_sha256')]})
    q.report(run,tmp_path/'report');result=q.read(tmp_path/'report/summary.json')
    assert result['judged_cases']==0 and result['independent_agronomic_correctness'] is None
    assert result['excluded_or_unjudged_cases']==['unjudged']
    assert all(v is None for r in result['aggregates'] for v in r['means'].values())


def test_system_judge_can_verify_a_late_peak_omitted_from_first_eight_facts():
    case,baseline,_=fixture()
    case['input']['dashboard_window']=dict(start='2026-11-29T00:00:00Z',end='2026-11-30T00:00:00Z')
    forecast=dict(hourly=dict(points=[dict(precipitation_interval_start='2026-11-29T18:00:00Z',precipitation_interval_end='2026-11-29T19:00:00Z',precipitation_mm=3.6)]))
    baseline['response']['advisory_sections']=dict(forecast_comparison={'source':'selected_hourly_forecast'})
    context=q.system_judge_context(baseline,case,forecast)
    assert context['raw_hourly_peak']['precipitation_mm']==3.6
    assert context['forecast_comparison']['source']=='selected_hourly_forecast'
    assert 'authorized_answer' not in context


def test_output_pacing_reserves_a_separate_minute_budget(tmp_path,monkeypatch):
    folder=tmp_path/q.JUDGE_DIR;folder.mkdir()
    target=folder/'previous.json'
    q.write(target,dict(headers={'x-ratelimit-remaining-tokens':'8000'},usage={'completion_tokens':600}))
    clock=[target.stat().st_mtime];pauses=[]
    monkeypatch.setattr(q.time,'time',lambda:clock[0])
    def sleep(seconds):
        pauses.append(seconds);clock[0]+=seconds
    monkeypatch.setattr(q.time,'sleep',sleep)
    q.pace_judge(tmp_path,100,output_budget=550)
    assert sum(pauses)>=62 and max(pauses)<=15


def test_recovery_requires_finished_cohort_and_never_reselects_scored_answers(tmp_path):
    folder=tmp_path/q.JUDGE_DIR;folder.mkdir();q.write(tmp_path/'configuration.json',{})
    cases=[{'case_id':cid} for cid in ('valid','invalid')]
    q.write(folder/'valid.json',dict(status='JUDGED_STYLE_ONLY'))
    with pytest.raises(ValueError,match='not completed'):q.recovery_cases(tmp_path,cases)
    q.write(folder/'invalid.json',dict(status='JUDGE_FAILED'))
    selected,_=q.recovery_cases(tmp_path,cases)
    assert selected==[{'case_id':'invalid'}]
    schema=q.review_format(['A1'])['json_schema']['schema']
    assert schema['properties']['ratings']['minItems']==schema['properties']['ratings']['maxItems']==1
    assert schema['$defs']['Rating']['properties']['blind_id']['enum']==['A1']
    (tmp_path/'configuration.json').write_text(q.dumps({'recovery_parent':'older'}),encoding='utf-8')
    with pytest.raises(ValueError,match='recursively'):q.recovery_cases(tmp_path,cases)


def test_incomplete_judge_opinion_retains_raw_and_does_not_skip_remaining_cases(tmp_path,monkeypatch):
    import io
    case,baseline,_=fixture();run=tmp_path/'run';run.mkdir()
    cases=[];answers=[]
    for cid in ('truncated','valid'):
        item={**case,'case_id':cid,'split':'development','intent':'weather'};cases.append(item)
        answers.append({**baseline,'case_id':cid,'error':None})
    q.write_rows(run/'cases.jsonl',cases);q.write_rows(run/'system_answers.jsonl',answers)
    q.write(run/'manifest.json',{});q.write(run/'forecast.json',{})
    monkeypatch.setattr(q,'verify',lambda _: {})
    monkeypatch.setattr(q,'settings_values',lambda:dict(GROQ_API_KEY='test-key',GROQ_JUDGE_MODEL='qwen/test'))
    monkeypatch.setattr(q,'pace_judge',lambda *args,**kwargs:None)
    good=opinion({'answers':[{'blind_id':'A1'}]})
    responses=iter([dict(choices=[dict(finish_reason='length',message={'content':'partial'})]),
        dict(model='qwen/test',choices=[dict(finish_reason='stop',message={'content':q.dumps(good)})],usage={})])
    class Response(io.StringIO):
        headers={}
    monkeypatch.setattr(q.urllib.request,'urlopen',lambda *args,**kwargs:Response(q.dumps(next(responses))))
    output=tmp_path/'judge';result=q.score_system(run,output)
    failed=q.read(output/q.JUDGE_DIR/'truncated.json')
    assert failed['status']=='JUDGE_FAILED' and failed['raw_response']['choices'][0]['finish_reason']=='length'
    assert result['statuses']=={'JUDGE_FAILED':1,'JUDGED':1}


def test_renderer_comparison_resume_preserves_original_summary_and_locks_judge(tmp_path,monkeypatch):
    before=tmp_path/'before';after=tmp_path/'after';output=tmp_path/'comparison'
    for folder in (before,after):
        folder.mkdir();q.write(folder/'manifest.json',{})
        q.write_rows(folder/'system_answers.jsonl',[dict(case_id='probe',error=None,response=dict(answer='Forecast.',sources=[]))])
    monkeypatch.setattr(q,'compatible_answer_runs',lambda *_: ({},{}))
    monkeypatch.setattr(q,'selected_cases',lambda *_: [dict(case_id='probe',input=dict(question='Rain?'))])
    monkeypatch.setattr(q,'settings_values',lambda: {})
    q.compare_renderers(before,after,output)
    original=(output/'summary.json').read_bytes()
    q.compare_renderers(before,after,output)
    q.compare_renderers(before,after,output)
    assert (output/'summary.json').read_bytes()==original
    assert q.read(output/'summary_revision_0.json')['statuses']=={'NOT_AVAILABLE':1}
    monkeypatch.setattr(q,'settings_values',lambda: {'GROQ_JUDGE_MODEL':'different'})
    with pytest.raises(ValueError,match='configuration changed'):q.compare_renderers(before,after,output)


def test_style_only_report_keeps_raw_content_score_but_does_not_score_it(tmp_path):
    run=tmp_path/'run';run.mkdir();case,baseline,generated=fixture()
    case.update(split='development',intent='weather',crop='cai_xanh')
    baseline.update(case_id=case['case_id'],error=None)
    q.write_rows(run/'cases.jsonl',[case]);q.write_rows(run/'system_answers.jsonl',[baseline])
    q.write(run/'forecast.json',{});q.write(run/'prompts.json',{})
    q.write(run/'manifest.json',{k:q.sha(run/n) for n,k in [('cases.jsonl','cohort_sha256'),('forecast.json','forecast_sha256'),('prompts.json','prompts_sha256'),('system_answers.jsonl','answers_sha256')]})
    (run/q.GENERATION_DIR).mkdir();(run/q.JUDGE_DIR).mkdir()
    for arm in q.ARMS[1:]:q.write(run/q.GENERATION_DIR/f'probe__{arm}.json',dict(case_id='probe',arm=arm,status='RESPONDED',answer=generated[arm]['answer']))
    payload,key=q.blind_payload(case,baseline,generated);data=opinion(payload)
    for r in data['ratings']:r['content_preservation']=4
    q.write(run/q.JUDGE_DIR/'probe.json',dict(case_id='probe',status='JUDGED_STYLE_ONLY',opinion=q.validate_opinion(data,payload),blind_key=key))
    q.report(run,tmp_path/'report');scored=q.rows(tmp_path/'report/ratings.jsonl')
    assert all(r['content_preservation'] is None and r['content_preservation_raw']==4 for r in scored)
    assert q.read(tmp_path/'report/summary.json')['strict_quote_checked_cases']==0

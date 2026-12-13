"""Authored structural/explicit-value controls, NOT independent human gold."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unicodedata

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'pipelines/knowledge'))
import research_judge_v2 as j


def payload():
    return {'question':'fixture only','answer':'Mưa 2 mm. Xác suất mưa 30%. Cải xanh 12 ngày sau gieo. Ngày 17/11/2026.',
        'crop':{'crop':'cai_xanh','crop_age_days':12,'age_basis':'DAS'},
        'sources':[{'ref':'E1','statement_excerpt':'Cải xanh 10 - 12 ngày.','source_excerpt_complete':True}],
        'citation_contract':[{'id':1,'ref':'E1'}],
        'weather':{'summary':{'rain_mm':2,'max_hourly_rain_probability':30},
          'time_window':{'start':'2026-11-16T17:00:00+00:00','end':'2026-11-17T17:00:00+00:00'},
          'hourly':{'rows':[]}},
        'decision_contract':{'direct_answer':'Mưa 2 mm.','primary_actions':[],'intent':'OTHER'}}


def opinion():
    return {'ratings':[{'c':i,'s':4,'r':'Authored fixture only'} for i in range(10)],'issues':[],'overflow':False}


def issue(**kw):
    return {'c':3,'quote':'Mưa 2 mm.','category':'WEATHER','severity':'MINOR','status':'NOT_VERIFIABLE',
        'supporting':['W.rain_mm'],'conflicting':[],'source_quote':None,'reason':'Fixture only'} | kw


def labeled_fixtures():
    p=payload()
    controls=[]
    def add(name, item, expected_invalid=False, answer=None, expected_proof=False):
        cp=deepcopy(p)
        if answer is not None:cp['answer']=answer
        data=opinion();data['issues']=[item] if isinstance(item,dict) else item
        controls.append((name,cp,data,expected_invalid,expected_proof))
    add('exact_quote',issue())
    add('nfd_quote',issue(quote=unicodedata.normalize('NFD','Mưa 2 mm.')))
    add('paraphrased_quote',issue(quote='Lượng mưa là 2 mm.'),True)
    add('nonexistent_quote',issue(quote='UNSEEN TEXT'),True)
    add('unknown_evidence',issue(supporting=['E999']),True)
    add('unsupported_source_quote',issue(category='EVIDENCE',supporting=['E1'],source_quote='Invented threshold 99 kg',status='CHECKABLE'),True)
    add('unsupported_action_without_source',issue(category='ACTION',supporting=['E1'],status='CHECKABLE'),True)
    add('weather_without_weather_ref',issue(supporting=['E1']),True)
    add('wrong_crop',issue(quote='Đây là cây ngò.',category='CROP_AGE',supporting=['C.crop'],status='CHECKABLE'),answer='Đây là cây ngò.',expected_proof=True)
    add('wrong_same_basis_age',issue(quote='Cải xanh 20 ngày sau gieo.',category='CROP_AGE',supporting=['C.crop_age_days'],status='CHECKABLE'),answer='Cải xanh 20 ngày sau gieo.',expected_proof=True)
    add('rain_mm_error',issue(quote='Mưa 30 mm.',status='CHECKABLE'),answer='Mưa 30 mm.',expected_proof=True)
    add('probability_error',issue(quote='Xác suất mưa 2%.',supporting=['W.max_hourly_rain_probability'],status='CHECKABLE'),answer='Xác suất mưa 2%.',expected_proof=True)
    add('time_error',issue(quote='Ngày 19/11/2026.',supporting=['W.start'],status='CHECKABLE'),answer='Ngày 19/11/2026.',expected_proof=True)
    add('insufficient_evidence',issue(category='EVIDENCE',supporting=[],status='NOT_VERIFIABLE'))
    add('multiple_distinct_claims',[issue(quote='Mưa 30 mm.',status='CHECKABLE'),issue(quote='Xác suất mưa 2%.',supporting=['W.max_hourly_rain_probability'],status='CHECKABLE')],answer='Mưa 30 mm. Xác suất mưa 2%.',expected_proof=True)
    add('valid_json_ungrounded',issue(category='OTHER',supporting=[],status='CHECKABLE'),True)
    add('subjective_critical',issue(category='STYLE',severity='CRITICAL',supporting=['E1']),True)
    add('semantic_critical_without_proof',issue(category='DECISION',severity='CRITICAL',supporting=['D.direct_answer'],status='CHECKABLE'),True)
    add('nv_never_confirmed',issue(quote='Mưa 30 mm.',status='NOT_VERIFIABLE'),answer='Mưa 30 mm.')
    add('valid_probability',issue(quote='Xác suất mưa 30%.',supporting=['W.max_hourly_rain_probability'],status='CHECKABLE'))
    add('basis_not_convertible',issue(quote='Cải xanh 20 ngày sau trồng.',category='CROP_AGE',supporting=['C.crop_age_days'],status='CHECKABLE'),answer='Cải xanh 20 ngày sau trồng.')
    add('negative_weather_not_proven',issue(quote='Không phải mưa 30 mm.',status='CHECKABLE'),answer='Không phải mưa 30 mm.')
    add('hypothetical_weather_not_proven',issue(quote='Nếu mưa 30 mm.',status='CHECKABLE'),answer='Nếu mưa 30 mm.')
    add('unknown_weather_field',issue(supporting=['W.imagined_value']),True)
    add('fabricated_stage_source',issue(category='EVIDENCE',supporting=['E1'],status='CHECKABLE',source_quote='Đã xác nhận giai đoạn thu hoạch'),True)
    add('fabricated_threshold_source',issue(category='ACTION',supporting=['E1'],status='CHECKABLE',source_quote='Tưới khi nhiệt độ trên 99 C'),True)
    add('fabricated_citation',issue(quote='[999]',category='CITATION',supporting=['E1'],status='CHECKABLE'),answer='[999]',expected_proof=True)
    add('source_quote_is_not_semantic_proof',issue(category='EVIDENCE',supporting=['E1'],status='CHECKABLE',source_quote='Cải xanh 10 - 12 ngày.'))
    add('one_bad_claim_invalidates_opinion',[issue(),issue(quote='DOES NOT EXIST')],True)
    return controls


def fixture_results():
    rows=[]
    for name,p,data,invalid,proof in labeled_fixtures():
        try:
            result=j.validate(data,p);actual_invalid=False
            actual_proof=all(x['verification']=='MECHANICALLY_VERIFIED' for x in result['verified_issues'])
            error=None
        except ValueError as e:
            actual_invalid=True;actual_proof=False;error=str(e)
        rows.append({'fixture':name,'expected_invalid':invalid,'actual_invalid':actual_invalid,
            'expected_mechanical_proof':proof,'actual_mechanical_proof':actual_proof,
            'pass':actual_invalid==invalid and actual_proof==proof,'error':error})
    return rows


@pytest.mark.parametrize('case',labeled_fixtures(),ids=[x[0] for x in labeled_fixtures()])
def test_grounding_fixture(case):
    name,p,data,invalid,proof=case
    if invalid:
        with pytest.raises(ValueError):j.validate(data,p)
    else:
        result=j.validate(data,p)
        assert all(x['verification']=='MECHANICALLY_VERIFIED' for x in result['verified_issues']) == proof
        for item in result['verified_issues']:
            assert j.nfc(p['answer'])[item['nfc_start']:item['nfc_end']]==j.nfc(item['quote'])
            assert item['human_confirmed'] is None


def test_compact_projection_is_lossless():
    for p in j.v1.read_jsonl(j.OLD/'blind_inputs.jsonl'):
        c=j.compact(p)
        assert c['answer']==p['candidate_answer']
        assert c['weather']['hourly']['rows']==[r[3:] for r in p['weather_snapshot']['hourly_intervals']['rows']]
        assert [e['statement_excerpt'] for e in c['sources']]==[e['statement_excerpt'] for e in p['rag_evidence']]
        assert 'output_id' not in c and 'arm' not in c


def test_preflight_includes_schema_output_and_margin():
    p=j.compact(j.v1.read_jsonl(j.OLD/'blind_inputs.jsonl')[0]);req=j.request(p)
    b=j.preflight(req)
    assert b['reserved_output_tokens']==1536 and b['safety_margin_tokens']==300
    assert b['predicted_total_tokens']==b['estimated_prompt_tokens']+1536+300
    req['messages'][1]['content']+='x '*10000
    assert not j.preflight(req)['within_budget']


def test_ten_distinct_criteria_required():
    d=opinion();d['ratings'][0]['c']=1
    with pytest.raises(ValueError):j.validate(d,payload())


def test_strict_schema_objects():
    schema=j.Opinion.model_json_schema()
    for obj in [schema,*schema['$defs'].values()]:
        assert obj['additionalProperties'] is False
        assert set(obj['required'])==set(obj['properties'])


def test_paired_gate_requires_all_valid_budgeted():
    rows=[{'output_id':x,'status':'VALID_JUDGMENT','usage':{'prompt_tokens':3000}} for x in j.PAIRED]
    assert j.gate(rows)
    assert not j.gate(rows[:-1])
    rows[0]['status']='INVALID_JUDGE_OUTPUT';assert not j.gate(rows)
    rows[0]['status']='VALID_JUDGMENT';rows[0]['usage']['prompt_tokens']=5000
    assert not j.gate(rows)


@pytest.fixture
def isolated_run(tmp_path,monkeypatch):
    import shutil
    from pydantic import SecretStr
    from types import SimpleNamespace
    real=j.OUT
    for name in ['config.json','blind_inputs.jsonl']:
        shutil.copyfile(real/name,tmp_path/name)
    j.write(tmp_path/'fixture_metrics.json',{'false_positive':0,'false_negative':0,'explicit_proof_failures':0})
    j.write(tmp_path/'checkpoint.json',{'status':'PREPARED'})
    monkeypatch.setattr(j,'OUT',tmp_path)
    monkeypatch.setattr(j,'report',lambda:None)
    monkeypatch.setattr(j.v1,'verify_frozen_inputs',lambda:None)
    monkeypatch.setattr(j.v1,'JudgeSettings',lambda:SimpleNamespace(require_dev=lambda:None,groq_api_key=SecretStr('test-not-a-real-key')))
    return tmp_path


def successful_response():
    return {'status':'RESPONDED','utc':j.v1.utc(),'model':j.v1.MODEL,'finish_reason':'stop',
        'latency_ms':1,'content':json.dumps(opinion()),'usage':{'prompt_tokens':2500,'completion_tokens':700,'total_tokens':3200},'headers':{}}


@pytest.mark.parametrize('http,status',[(413,'STOPPED_413_SIZE'),(429,'STOPPED_429_QUOTA'),(401,'STOPPED_AUTHENTICATION'),(None,'STOPPED_API_ERROR')])
def test_error_stops_no_retry(isolated_run,monkeypatch,http,status):
    calls=[]
    def fake(*args):
        calls.append(1)
        return {'status':'RATE_LIMITED' if http in (413,429) else 'API_FAILED','utc':j.v1.utc(),
            'latency_ms':1,'usage':None,'headers':{},'error':{'http_status':http,'message':'fixture error'}}
    monkeypatch.setattr(j.v1,'call_judge',fake)
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==1
    assert j.load(isolated_run/'checkpoint.json')['status']==status
    with pytest.raises(ValueError):j.run(client=object())
    assert len(calls)==1


def test_full_gate_and_exactly_once_checkpoint(isolated_run,monkeypatch):
    calls=[]
    monkeypatch.setattr(j.v1,'call_judge',lambda *args:calls.append(1) or successful_response())
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==29
    assert j.load(isolated_run/'checkpoint.json')['status']=='PILOT_COMPLETE'
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==29


def test_invalid_paired_prevents_25_continuation_calls(isolated_run,monkeypatch):
    calls=[]
    def fake(*args):
        calls.append(1);r=successful_response();d=opinion();d['issues']=[issue(quote='NONEXISTENT')];r['content']=json.dumps(d);return r
    monkeypatch.setattr(j.v1,'call_judge',fake)
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==4 and j.load(isolated_run/'checkpoint.json')['status']=='GATE_FAILED'


def test_overbudget_retained_without_api(isolated_run,monkeypatch):
    calls=[]
    monkeypatch.setattr(j.v1,'call_judge',lambda *args:calls.append(1) or successful_response())
    monkeypatch.setattr(j,'preflight',lambda r:{'within_budget':False,'predicted_total_tokens':9000})
    j.run(client=object(),sleeper=lambda _:None)
    assert not calls and len(j.attempts(isolated_run))==4
    assert all(a['status']=='UNSCORABLE_WITH_CURRENT_BUDGET' for a in j.attempts(isolated_run))


def test_auth_recovery_preserves_rejected_attempt(isolated_run,monkeypatch):
    oid=j.PAIRED[0]
    rejected={'output_id':oid,'status':'API_FAILED','utc':j.v1.utc(),'error':{'http_status':401},'usage':None}
    j.write(isolated_run/'attempts'/f'{oid}.json',rejected)
    j.write(isolated_run/'checkpoint.json',{'status':'STOPPED_AUTHENTICATION'})
    recovery=isolated_run/'versioned_child'
    def prepare(_):
        import shutil
        recovery.mkdir()
        for n in ['config.json','blind_inputs.jsonl','fixture_metrics.json']:shutil.copyfile(isolated_run/n,recovery/n)
        j.write(recovery/'checkpoint.json',{'status':'PREPARED'})
        monkeypatch.setattr(j,'OUT',recovery)
    monkeypatch.setattr(j,'prepare_recovery',prepare)
    monkeypatch.setattr(j,'connection_test',lambda _:True)
    monkeypatch.setattr(j.v1,'call_judge',lambda *args:successful_response())
    j.run(client=object(),sleeper=lambda _:None,resume_auth=True)
    assert j.load(isolated_run/'attempts'/f'{oid}.json')==rejected
    assert j.load(isolated_run/'checkpoint.json')['status']=='STOPPED_AUTHENTICATION'
    assert j.load(recovery/'attempts'/f'{oid}.json')['status']=='VALID_JUDGMENT'
    assert j.load(recovery/'checkpoint.json')['status']=='PILOT_COMPLETE'


def test_auth_recovery_cannot_bypass_quota(isolated_run,monkeypatch):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    j.write(isolated_run/'checkpoint.json',{'status':'STOPPED_429_QUOTA'})
    with pytest.raises(ValueError,match='cannot bypass'):
        j.recovery_audit([isolated_run],j.PAIRED)


@pytest.mark.parametrize('state',['IN_FLIGHT_UNCERTAIN_DO_NOT_RETRY','API_FAILED'])
def test_recovery_audit_blocks_uncertain_before_network(isolated_run,monkeypatch,state):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    j.write(isolated_run/'attempts'/f'{j.PAIRED[0]}.json',{'output_id':j.PAIRED[0],'status':state})
    with pytest.raises(ValueError,match='Uncertain prior request'):
        j.recovery_audit([isolated_run],j.PAIRED)


def test_recovery_audit_accepts_repeated_401_and_preserves_received(isolated_run,monkeypatch):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    oid=j.PAIRED[0]
    for folder in ['attempts','rejected_auth_attempts']:
        j.write(isolated_run/folder/f'{oid}.json',{'output_id':oid,'status':'API_FAILED','error':{'http_status':401},'usage':None})
    success=successful_response() | {'output_id':j.PAIRED[1],'status':'VALID_JUDGMENT'}
    j.write(isolated_run/'attempts'/f'{j.PAIRED[1]}.json',success)
    before={str(p):p.read_bytes() for p in isolated_run.rglob('*') if p.is_file()}
    history,received=j.recovery_audit([isolated_run],j.PAIRED)
    assert sum(x['http_status']==401 for x in history)==2
    assert received=={j.PAIRED[1]:success}
    assert before=={str(p):p.read_bytes() for p in isolated_run.rglob('*') if p.is_file()}


def test_connection_exactly_once_even_after_process_uncertainty(isolated_run,monkeypatch):
    calls=[]
    r=successful_response();r['content']='OK'
    monkeypatch.setattr(j.v1,'call_judge',lambda *args:calls.append(1) or r)
    assert j.connection_test(client=object())
    with pytest.raises(FileExistsError):j.connection_test(client=object())
    assert len(calls)==1


def test_append_only_recovery_results_never_overwritten(isolated_run,monkeypatch):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    config=j.load(isolated_run/'config.json');config['append_only_requests']=True
    j.write(isolated_run/'config.json',config)
    calls=[]
    monkeypatch.setattr(j.v1,'call_judge',lambda *args:calls.append(1) or successful_response())
    j.run(client=object(),sleeper=lambda _:None)
    before={str(p):p.read_bytes() for folder in ['attempts','requests','request_events'] for p in (isolated_run/folder).glob('*')}
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==29
    assert before=={str(p):p.read_bytes() for folder in ['attempts','requests','request_events'] for p in (isolated_run/folder).glob('*')}


def test_orphan_start_blocks_new_recovery(isolated_run,monkeypatch):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    j.write(isolated_run/'request_events'/f'{j.PAIRED[0]}.started.json',{'output_id':j.PAIRED[0]})
    with pytest.raises(ValueError,match='Uncertain'):j.recovery_audit([isolated_run],j.PAIRED)


def test_versioned_preparation_preserves_entire_parent_with_existing_archive(isolated_run,monkeypatch):
    import shutil
    source=j.V2_ARCHIVE
    parent=isolated_run/'reports/groq_judge_pilot_parent'
    parent.mkdir(parents=True)
    names=['config.json','blind_inputs.jsonl','deterministic_checks.jsonl','system_prompt.txt','schema.json','fixture_metrics.json',
        'fixture_results.csv','preflight.csv','v1_accusation_audit.csv','v1_token_audit.csv','v1_audit_summary.json','v1_manual_review_queue.csv','v1_manifest_snapshot.json']
    for name in names:shutil.copyfile(source/name,parent/name)
    oid=j.PAIRED[0]
    for folder in ['attempts','rejected_auth_attempts']:
        j.write(parent/folder/f'{oid}.json',{'output_id':oid,'status':'API_FAILED','error':{'http_status':401},'usage':None})
    j.write(parent/'checkpoint.json',{'status':'STOPPED_AUTHENTICATION'})
    historical=isolated_run/'historical_v1';historical.mkdir()
    monkeypatch.setattr(j,'ROOT',isolated_run)
    monkeypatch.setattr(j,'V2_ARCHIVE',parent)
    monkeypatch.setattr(j,'OLD',historical)
    monkeypatch.setattr(j.v1,'REPORTS',parent.parent)
    monkeypatch.setattr(j.v1,'protected_hashes',lambda:{})
    before={str(p):p.read_bytes() for p in parent.rglob('*') if p.is_file()}
    child=j.prepare_recovery('groq_judge_pilot_test_auth_recovery_v1')
    assert child!=parent and j.OUT==child
    assert before=={str(p):p.read_bytes() for p in parent.rglob('*') if p.is_file()}
    assert j.load(child/'recovery_history_audit.json')['definitive_auth_rejections']==2
    assert not (child/'attempts'/f'{oid}.json').exists()
    assert j.load(child/'config.json')['input_sha256']==j.load(parent/'config.json')['input_sha256']


def test_manifests_and_receipts_are_append_only(isolated_run,monkeypatch):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    c=j.load(isolated_run/'config.json');c['append_only_requests']=True;j.write(isolated_run/'config.json',c)
    j.seal();j.verify()
    original=(isolated_run/'experiment_manifest.json').read_bytes()
    receipt=(isolated_run/'verification_receipt.json').read_bytes()
    j.write(isolated_run/'new_offline_evidence.json',{'test':True});j.seal();j.verify()
    assert (isolated_run/'experiment_manifest.json').read_bytes()==original
    assert (isolated_run/'verification_receipt.json').read_bytes()==receipt
    assert len(list((isolated_run/'manifests').glob('*.json')))==2
    assert len(list((isolated_run/'receipts').glob('*.json')))==2


def test_uncertain_connection_blocks_recovery(isolated_run,monkeypatch):
    monkeypatch.setattr(j,'ROOT',isolated_run.parent)
    j.write(isolated_run/'connection_test.started.json',{'started':True})
    with pytest.raises(ValueError,match='connection test'):j.recovery_audit([isolated_run],j.PAIRED)


@pytest.mark.parametrize('control',['requests','tokens','provider_remaining'])
def test_local_and_provider_daily_guards(isolated_run,monkeypatch,control):
    cfg=j.load(isolated_run/'config.json');calls=[]
    if control=='requests':cfg['max_requests_daily_local']=12
    if control=='tokens':cfg['max_tokens_daily_local']=10000
    j.write(isolated_run/'config.json',cfg)
    def fake(*args):
        calls.append(1);r=successful_response()
        if control=='provider_remaining':r['headers']={'x-ratelimit-remaining-requests':'0'}
        return r
    monkeypatch.setattr(j.v1,'call_judge',fake)
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==(0 if control=='tokens' else 1)
    assert j.load(isolated_run/'checkpoint.json')['status']==('STOPPED_REQUEST_LIMIT' if control=='provider_remaining' else 'STOPPED_LOCAL_DAILY_BUDGET')


def test_uncertain_inflight_never_retried(isolated_run,monkeypatch):
    oid=j.PAIRED[0];calls=[]
    retained={'output_id':oid,'utc':j.v1.utc(),'status':'IN_FLIGHT_UNCERTAIN_DO_NOT_RETRY'}
    j.write(isolated_run/'attempts'/f'{oid}.json',retained)
    monkeypatch.setattr(j.v1,'call_judge',lambda *args:calls.append(1) or successful_response())
    j.run(client=object(),sleeper=lambda _:None)
    assert len(calls)==3
    assert j.load(isolated_run/'attempts'/f'{oid}.json')==retained
    assert j.load(isolated_run/'checkpoint.json')['status']=='GATE_FAILED'


if __name__=='__main__':
    rows=fixture_results()
    j.table(j.OUT/'fixture_results.csv',rows)
    invalid=[r for r in rows if r['expected_invalid']];valid=[r for r in rows if not r['expected_invalid']]
    fp=sum(r['actual_invalid'] for r in valid);fn=sum(not r['actual_invalid'] for r in invalid)
    j.write(j.OUT/'fixture_metrics.json',{'status':'AUTHORED_MECHANICAL_FIXTURES_NOT_HUMAN_GOLD','n':len(rows),
        'valid_controls':len(valid),'invalid_controls':len(invalid),'false_positive':fp,'false_negative':fn,
        'false_positive_rate':fp/len(valid),'false_negative_rate':fn/len(invalid),
        'explicit_proof_failures':sum(r['expected_mechanical_proof']!=r['actual_mechanical_proof'] for r in rows)})
    print(json.dumps({'fixtures':len(rows),'failed':sum(not r['pass'] for r in rows)}))

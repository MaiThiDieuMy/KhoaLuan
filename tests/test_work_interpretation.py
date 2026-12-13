import json

import pytest

from app.schemas.chat import ChatRequest
from app.services.agronomy import work_interpretation as parser


def request_input():
    return ChatRequest(question='Ngày mai phun nước hay tưới nước cho ngò?',
        crop='ngo', crop_age_days=15).model_dump(mode='json')


def output():
    return dict(status='WORK_REQUEST', evidence_quotes=['Ngày mai', 'phun nước hay tưới nước'],
        intent=dict(requested_work=['SPRAY', 'IRRIGATION'], contextual_work=[],
        decision_goal='COMPARE_ACTIONS', work_relation='ALTERNATIVES', material='water',
        time_target='TOMORROW', outlook_days=None))


def roles_output(question, work='SPRAY', hazards=None, material='pesticide', needs=None):
    return dict(status='WORK_REQUEST',relation='SINGLE',works=[dict(work=work,quote=question,
        hazards=hazards or [],needs=needs or ['FEASIBILITY'],material=material,
        time=dict(target='TOMORROW',days=None,quote='Ngày mai'))],dependencies=[],evidence_quotes=[question])


def test_roles_keep_application_and_harvest_clocks_separate():
    req=dict(request_input(),question='Ngày mai phun thuốc, hai ngày nữa thu hoạch?')
    value=roles_output(req['question'])
    value['dependencies']=[dict(work='HARVEST',quote='hai ngày nữa thu hoạch',
        time=dict(target='OUTLOOK',days=2,quote='hai ngày nữa'))]
    got=parser.validate_output(req,value,'roles_v2')
    assert got['intent']['time_target']=='TOMORROW' and got['intent']['outlook_days'] is None
    assert got['dependencies'][0]['time']['days']==2
    assert got['intent']['contextual_work']==['HARVEST']


def test_roles_rain_protection_is_not_heat_shading_and_retains_both_hazards():
    req=dict(request_input(),question='Ngày mai mưa gió, cần che chắn thế nào?')
    value=roles_output(req['question'],'WEATHER_PROTECTION',['RAIN','WIND'],None,['METHOD'])
    got=parser.validate_output(req,value,'roles_v2')
    assert got['intent']['requested_work']==['WEATHER_PROTECTION']
    value['works'][0]['work']='SHADING'
    with pytest.raises(ValueError,match='Sun shade'):parser.validate_output(req,value,'roles_v2')


def test_roles_diagnostic_only_request_does_not_establish_spray_application():
    req=dict(request_input(),question='Ngày mai lá vàng thì chọn thuốc gì?')
    value=roles_output(req['question'],needs=['DIAGNOSIS','TREATMENT_SELECTION'])
    with pytest.raises(ValueError,match='Diagnostic-only'):parser.validate_output(req,value,'roles_v2')
    value['works'][0].update(work='PEST_MANAGEMENT',material=None)
    assert parser.validate_output(req,value,'roles_v2')['intent']['requested_work']==['PEST_MANAGEMENT']


def test_roles_non_work_has_no_dummy_action_and_distinct_action_clocks_not_flattened():
    req=request_input();value=dict(status='REFERENCE_QUERY',relation=None,works=[],dependencies=[],
        evidence_quotes=['nước'])
    assert parser.validate_output(req,value,'roles_v2')['intent'] is None
    value['works']=[{}]
    with pytest.raises(ValueError,match='Non-work'):parser.validate_output(req,value,'roles_v2')
    value=roles_output(req['question']);value['relation']='JOINT'
    value['works'].append(dict(work='IRRIGATION',quote='tưới nước',hazards=[],needs=['FEASIBILITY'],
        material=None,time=dict(target='UNSPECIFIED',days=None,quote=None)))
    with pytest.raises(ValueError,match='Different action clocks'):parser.validate_output(req,value,'roles_v2')


def test_roles_reject_material_on_root_work_and_unbound_time_quote():
    req=request_input();value=roles_output(req['question'],'IRRIGATION',material='water')
    with pytest.raises(ValueError,match='Non-spray material'):parser.validate_output(req,value,'roles_v2')
    value['works'][0]['material']=None;value['works'][0]['time']['quote']='invented date'
    with pytest.raises(ValueError,match='Unbound'):parser.validate_output(req,value,'roles_v2')


def test_saved_role_decode_collects_only_existing_atomic_quotes_without_semantic_repair():
    from copy import deepcopy
    req=request_input();value=roles_output(req['question']);value['evidence_quotes']=[]
    original=deepcopy(value)
    envelope,receipt=parser.decode_saved_roles(req,value)
    assert value==original and receipt['aggregate_collected']
    assert envelope['evidence_quotes']==[req['question']] and not receipt['semantic_fields_changed']
    value['works'][0]['time']['quote']=None
    with pytest.raises(ValueError):parser.decode_saved_roles(req,value)
    value=original;value['relation']='ALTERNATIVES'
    with pytest.raises(ValueError):parser.decode_saved_roles(req,value)


def test_update_guard_retains_specific_material_without_treating_previous_as_gold():
    old=dict(intent=dict(requested_work=['IRRIGATION','SPRAY'],material='pesticide'))
    new=dict(intent=dict(requested_work=['IRRIGATION','SPRAY'],material='unspecified'))
    check=parser.interpretation_update_guard(old,new)
    assert not check['adopt'] and not check['prior_semantically_verified'] and not check['action_authorized']
    assert parser.interpretation_update_guard(old,old)['adopt']
    assert parser.interpretation_update_guard(dict(intent=dict(requested_work=['SPRAY'],material='unspecified')),old)['adopt']
    # A corrected treatment-selection route is not locked to a previous spray label.
    assert parser.interpretation_update_guard(old,dict(intent=dict(requested_work=['PEST_MANAGEMENT'],material=None)))['adopt']


def success(payload, credential, timeout):
    return 200, json.dumps(dict(choices=[dict(message=dict(content=json.dumps(output())),
        finish_reason='stop')], model=payload['model']))


def test_cached_success_never_repeats_and_revalidates(tmp_path):
    calls = []
    def transport(*args):
        calls.append(args); return success(*args)
    a = parser.cached_interpret(request_input(), 'clock', tmp_path, credential='secret', transport=transport)
    b = parser.cached_interpret(request_input(), 'clock', tmp_path, credential='secret', transport=transport)
    assert a['status'] == 'ACCEPTED' and b['cache_hit'] and len(calls) == 1
    assert a['interpretation']['intent']['work_relation'] == 'ALTERNATIVES'
    for path in tmp_path.rglob('*'):
        if path.is_file(): assert 'secret' not in path.read_text(encoding='utf8')
    raw = tmp_path/a['cache_key']/'raw_response.txt'; raw.write_text('tampered', encoding='utf8')
    with pytest.raises(ValueError, match='response changed'):
        parser.cached_interpret(request_input(), 'clock', tmp_path, credential='secret', transport=transport)


def test_clock_or_model_changes_cache(tmp_path):
    calls = []
    def transport(*args): calls.append(args); return success(*args)
    for clock, model in [('a','m1'), ('b','m1'), ('b','m2')]:
        parser.cached_interpret(request_input(), clock, tmp_path, credential='key', model=model, transport=transport)
    assert len(calls) == 3


@pytest.mark.parametrize('code,body,status', [(429,'quota key','PROVIDER_ERROR'),
    (200,'{}','INVALID_OUTPUT'), (200,'not JSON','INVALID_OUTPUT'),
    (400,'{"error":{"code":"json_validate_failed"}}','INVALID_OUTPUT')])
def test_terminal_failures_saved_without_retry(tmp_path, code, body, status):
    calls = []
    def transport(*args): calls.append(args); return code, body
    a = parser.cached_interpret(request_input(), 'clock', tmp_path, credential='key', transport=transport)
    b = parser.cached_interpret(request_input(), 'clock', tmp_path, credential='key', transport=transport)
    assert a['status'] == status and b['cache_hit'] and len(calls) == 1
    assert 'key' not in (tmp_path/a['cache_key']/'raw_response.txt').read_text()


def test_interrupted_attempt_not_retried(tmp_path):
    def interrupted(*args): raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        parser.cached_interpret(request_input(), 'clock', tmp_path, credential='key', transport=interrupted)
    with pytest.raises(FileExistsError):
        parser.cached_interpret(request_input(), 'clock', tmp_path, credential='key', transport=success)


@pytest.mark.parametrize('field,value', [('work_relation', []), ('material', {}),
    ('decision_goal', []), ('time_target', {}), ('outlook_days', True),
    ('requested_work', ['SPRAY', 'SPRAY']), ('contextual_work', [{}])])
def test_untrusted_nested_types_rejected(field, value):
    item = output(); item['intent'][field] = value
    with pytest.raises(ValueError): parser.validate_output(request_input(), item)


def test_reference_queries_cannot_trigger_action():
    item = dict(status='REFERENCE_QUERY', intent=None, evidence_quotes=['nước'])
    assert parser.validate_output(request_input(), item)['intent'] is None
    item['intent'] = output()['intent']
    with pytest.raises(ValueError): parser.validate_output(request_input(), item)
    item = output(); item['evidence_quotes'] = ['invented quote']
    with pytest.raises(ValueError): parser.validate_output(request_input(), item)


def test_provider_sees_neither_case_id_labels_nor_saved_answers():
    req = dict(request_input(), case_id='secret-case-id', expected='secret-label',
        current_answer='secret-answer')
    body = json.dumps(parser.provider_request(req, 'clock'), ensure_ascii=False)
    assert not any(x in body for x in ['secret-case-id', 'secret-label', 'secret-answer'])


def test_valid_but_altered_cached_interpretation_rejected(tmp_path):
    result = parser.cached_interpret(request_input(), 'clock', tmp_path, credential='key', transport=success)
    path = tmp_path/result['cache_key']/'result.json'
    stored = json.loads(path.read_text(encoding='utf8'))
    stored['output']['intent']['decision_goal'] = 'SELECT_TIME'
    stored['interpretation']['intent']['decision_goal'] = 'SELECT_TIME'
    path.write_text(json.dumps(stored), encoding='utf8')
    with pytest.raises(ValueError, match='differs from raw'):
        parser.cached_interpret(request_input(), 'clock', tmp_path, credential='key', transport=success)


def test_transport_exception_is_terminal_and_does_not_leak_key(tmp_path):
    def broken(*args): raise OSError('connection secret-key')
    result = parser.cached_interpret(request_input(), 'clock', tmp_path, credential='secret-key', transport=broken)
    assert result['status'] == 'PROVIDER_ERROR' and result['http_status'] == 0
    raw = (tmp_path/result['cache_key']/'raw_response.txt').read_text()
    assert 'OSError' in raw and 'secret-key' not in raw


def test_finite_runner_stops_new_error_then_resumes_only_unattempted(tmp_path, monkeypatch):
    from pipelines import development_evaluation as ev
    monkeypatch.setattr(ev, 'ROOT', tmp_path)
    monkeypatch.setenv('TEST_INTENT_KEY', 'credential')
    baseline = tmp_path/'baseline'; baseline.mkdir()
    packets = [dict(case_id=str(i), cohort='dev', input=dict(request_input(), crop_age_days=i+10))
        for i in range(2)]
    dossiers = [dict(case_id=str(i), dossier=dict(reference_time='clock')) for i in range(2)]
    for name, rows in [('baseline_current_packets.jsonl', packets), ('dossiers.jsonl', dossiers)]:
        (baseline/name).write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf8')
    ev.write(baseline/'manifest.json', dict(files={n:ev.sha(baseline/n) for n in (
        'baseline_current_packets.jsonl', 'dossiers.jsonl')}))
    cfg = dict(inputs={}, max_new_calls=2, credential_env='TEST_INTENT_KEY', model='m',
        max_completion_tokens=1400, timeout_seconds=45, cohorts=[dict(baseline='baseline')])
    ev.write(tmp_path/'protocol.json', cfg)
    for name in ('pipelines/development_evaluation.py', 'backend/app/services/agronomy/work_interpretation.py',
                 'backend/app/services/agronomy/work_dossier.py'):
        path = tmp_path/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text('# snapshot')
    calls = []
    original = parser.cached_interpret
    def transport(*args):
        calls.append(args)
        return (429, 'quota') if len(calls) == 1 else success(*args)
    def cached(*args, **kwargs): return original(*args, **kwargs, transport=transport)
    monkeypatch.setattr(parser, 'cached_interpret', cached)
    first = ev.dynamic_work_intents('run1', 'protocol.json', 'cache', 2)
    assert first['processed'] == 1 and first['new_calls'] == 1 and not first['complete']
    second = ev.dynamic_work_intents('run2', 'protocol.json', 'cache', 2)
    assert second['processed'] == 2 and second['new_calls'] == 1 and second['complete']
    assert second['statuses'] == {'PROVIDER_ERROR': 1, 'ACCEPTED': 1} and len(calls) == 2
    third = ev.dynamic_work_intents('run3', 'protocol.json', 'cache', 0)
    assert third['new_calls'] == 0 and len(calls) == 2


def test_comparison_keeps_missing_intents_and_detects_source_weather_losses(tmp_path, monkeypatch):
    from pipelines import development_evaluation as ev
    monkeypatch.setattr(ev, 'ROOT', tmp_path)
    req = request_input()
    row = dict(case_id='one', cohort='dev', input=req, before_sha256='serving',
        after_sha256='old', after_answer='old answer',
        trace=dict(selected_references=[dict(fact_id='needed')], weather_facts=[1]))
    changed = dict(row, after_sha256='new', after_answer='new answer',
        trace=dict(selected_references=[], weather_facts=[2]))
    for folder, item in [('before', row), ('after', changed)]:
        path = tmp_path/folder; path.mkdir()
        (path/'answers.completed.jsonl').write_text(json.dumps(item)+'\n', encoding='utf8')
        ev.seal_output(path, {})
    authored = dict(case_id='one', input_sha256=ev.digest(req), intent=output()['intent'],
        evidence_quotes=output()['evidence_quotes'])
    for name, rows in [('authored.jsonl', [authored]), ('candidate.jsonl', []),
                       ('outcomes.jsonl', [dict(case_id='one', status='INVALID_OUTPUT', output=None)])]:
        (tmp_path/name).write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf8')
    cfg = dict(interpretations='candidate.jsonl', authored_interpretations='authored.jsonl',
        outcomes='outcomes.jsonl', runs=[dict(name='dev', before='before', after='after')])
    ev.write(tmp_path/'protocol.json', cfg)
    source = tmp_path/'pipelines/development_evaluation.py'; source.parent.mkdir(); source.write_text('# snapshot')
    summary = ev.work_interpretation_report('report', 'protocol.json')
    assert summary['authored_intent_cases'] == 1 and summary['authored_exact_matches'] == 0
    audit = ev.read(tmp_path/'report/paired_audit.json')['cohorts']['dev']
    assert audit['lost_reference_cases'] == ['one'] and not audit['numeric_weather_all_preserved']
    assert summary['changed_answers'] == 1 and summary['expert_gold'] is False


def minimal_output():
    return dict(status='WORK_REQUEST',relation='ALTERNATIVES',quote='nước',works=[
        dict(work='IRRIGATION',quote='nước',hazards=[],material='NOT_APPLICABLE',
            time=dict(target='TOMORROW',days=0,quote='Ngày mai')),
        dict(work='SPRAY',quote='nước',hazards=[],material='water',
            time=dict(target='TOMORROW',days=0,quote='Ngày mai'))],dependencies=[])


def test_minimal_contract_keeps_separate_roles_without_invented_information_needs():
    req=request_input(); req['question']='Ngày mai tưới nước hay phun nước?'
    result=parser.validate_output(req,minimal_output(),'roles_minimal_v3')
    assert result['intent']['requested_work']==['IRRIGATION','SPRAY']
    assert result['intent']['material']=='water' and result['intent']['work_relation']=='ALTERNATIVES'
    assert result['provider_contract']=='roles_minimal_v3'
    assert all(r['needs']==['FEASIBILITY'] for r in result['work_details'])
    # The constant is an adapter compatibility slot; the provider never selects it.
    payload=parser.provider_request(req,'clock',contract_version='roles_minimal_v3')
    schema=payload['response_format']['json_schema']['schema']
    assert 'needs' not in json.dumps(schema) and 'evidence_quotes' not in schema['properties']
    assert payload!=parser.provider_request(req,'clock',contract_version='roles_v2_1')


@pytest.mark.parametrize('failure',['crop_age_horizon','invented_time_quote','non_spray_material',
    'missing_material','mixed_clocks','rain_as_shade','extra_needs'])
def test_minimal_contract_rejects_semantic_binding_and_role_errors(failure):
    req=request_input(); req['question']='Ngày mai tưới nước hay phun nước?'
    value=minimal_output();work=value['works'][0]
    if failure=='crop_age_horizon':work['time']['days']=15
    elif failure=='invented_time_quote':work['time']['quote']='invented'
    elif failure=='non_spray_material':work['material']='pesticide'
    elif failure=='missing_material':value['works'][1]['material']='NOT_APPLICABLE'
    elif failure=='mixed_clocks':work['time']=dict(target='OUTLOOK',days=2,quote='Ngày mai')
    elif failure=='rain_as_shade':work.update(work='SHADING',hazards=['RAIN'])
    elif failure=='extra_needs':work['needs']=['METHOD']
    with pytest.raises(ValueError):parser.validate_output(req,value,'roles_minimal_v3')


def test_minimal_non_work_and_dependency_clock_are_not_fabricated():
    req=request_input();req['question']='Ngày mai phun nước, hai ngày nữa thu hoạch?'
    value=minimal_output();value.update(relation='SINGLE',works=value['works'][1:])
    value['dependencies']=[dict(work='HARVEST',quote='thu hoạch',
        time=dict(target='OUTLOOK',days=2,quote='hai ngày nữa'))]
    result=parser.validate_output(req,value,'roles_minimal_v3')
    assert result['intent']['time_target']=='TOMORROW' and result['intent']['outlook_days'] is None
    assert result['dependencies'][0]['time']['days']==2
    value.update(status='REFERENCE_QUERY',relation='NONE',works=[],dependencies=[])
    assert parser.validate_output(req,value,'roles_minimal_v3')['intent'] is None
    value['works']=minimal_output()['works']
    with pytest.raises(ValueError):parser.validate_output(req,value,'roles_minimal_v3')


def test_saved_minimal_ignores_only_inapplicable_slot_and_preserves_raw_and_spray_material():
    from copy import deepcopy
    req=request_input();req['question']='Ngày mai tưới nước hay phun nước?'
    value=minimal_output();value['works'][0]['material']='water';before=deepcopy(value)
    with pytest.raises(ValueError):parser.validate_output(req,value,'roles_minimal_v3')
    packet,receipt=parser.decode_saved_minimal(req,value)
    assert value==before and packet['intent']['material']=='water'
    assert receipt['discarded_non_spray_material']==[dict(index=0,work='IRRIGATION',value='water')]
    assert not receipt['retrieval_fields_changed'] and not receipt['provider_output_changed']
    value['works'][1]['material']='NOT_APPLICABLE'
    with pytest.raises(ValueError):parser.decode_saved_minimal(req,value)
    value=deepcopy(before);value['works'][0]['time']['quote']='not in question'
    with pytest.raises(ValueError):parser.decode_saved_minimal(req,value)
    value=deepcopy(before);value['works'][0]['material']='invented product'
    with pytest.raises(ValueError):parser.decode_saved_minimal(req,value)


def test_role_checks_do_not_count_schema_only_or_fallback_as_semantic_success():
    from pipelines.development_evaluation import work_role_contract_checks
    req=request_input();req['question']='Ngày mai tưới nước hay phun nước?'
    packet=parser.validate_output(req,minimal_output(),'roles_minimal_v3')
    label=dict(case_id='a',input_sha256=parser.digest(req),status='WORK_REQUEST',
        requested_work=['IRRIGATION','SPRAY'],relation='ALTERNATIVES',material='water',
        time_target='TOMORROW',outlook_days=None,required_hazards=[],harvest_dependency=False,
        label_origin='AUTHOR_NOT_GOLD')
    args=([dict(case_id='a',input=req)],[label],[dict(case_id='a',**packet)],
        [dict(case_id='a',status='ACCEPTED',output=minimal_output())])
    assert work_role_contract_checks(*args)[0]['all_required_fields_match']
    # A previous valid interpretation must not inflate a rejected new decode.
    result=work_role_contract_checks(*args,accepted_ids=set())
    assert not result[0]['available'] and not result[0]['all_required_fields_match']
    invalid=[dict(case_id='a',status='INVALID_OUTPUT',output=None)]
    projected=work_role_contract_checks(args[0],args[1],args[2],invalid,
        accepted_ids={'a'},accepted_statuses={'a':'WORK_REQUEST'})
    assert projected[0]['all_required_fields_match'] and projected[0]['raw_status']=='INVALID_OUTPUT'
    bad=dict(label,requested_work=['SOWING'])
    assert not work_role_contract_checks(args[0],[bad],args[2],args[3])[0]['all_required_fields_match']
    with pytest.raises(ValueError):work_role_contract_checks(args[0],[dict(label,input_sha256='changed')],args[2],args[3])


def test_prompt_revision_preserves_validation_and_does_not_retry_previous_failure(tmp_path):
    req=request_input();req['question']='Ngày mai tưới nước hay phun nước?'
    calls=[]
    def transport(payload,*unused):
        calls.append(payload)
        if len(calls)==1:return 400,'{"error":{"code":"json_validate_failed"}}'
        return 200,json.dumps(dict(choices=[dict(message=dict(content=json.dumps(minimal_output())),finish_reason='stop')]))
    old=parser.cached_interpret(req,'clock',tmp_path,credential='test-key',
        contract_version='roles_minimal_v3',transport=transport)
    new=parser.cached_interpret(req,'clock',tmp_path,credential='test-key',
        contract_version='roles_minimal_v3_1',transport=transport)
    replay=parser.cached_interpret(req,'clock',tmp_path,credential='test-key',
        contract_version='roles_minimal_v3',transport=transport)
    assert old['status']=='INVALID_OUTPUT' and replay['cache_hit'] and len(calls)==2
    assert new['status']=='ACCEPTED' and new['cache_key']!=old['cache_key']
    assert calls[0]['response_format']==calls[1]['response_format']
    assert calls[0]['messages'][1]==calls[1]['messages'][1]
    assert parser.validate_output(req,minimal_output(),'roles_minimal_v3')==parser.validate_output(
        req,minimal_output(),'roles_minimal_v3_1')


def pointer_output():
    value=minimal_output();value.pop('quote')
    for work in value['works']:
        work.pop('quote');work['quote_id']='Q0'
        work['time'].pop('quote');work['time']['quote_id']='Q0'
    return value


def test_span_binding_preserves_input_bytes_roles_and_has_no_generated_quote_slot():
    req=request_input();req['question']='Ngày mai tưới nước, hay phun nước?'
    registry=parser.question_evidence_registry(req,'clock')
    for item in registry['spans']:
        assert item['text']==req['question'][item['start']:item['end']]
    result=parser.project_span_roles(req,'clock',registry,pointer_output())
    assert result['intent']['requested_work']==['IRRIGATION','SPRAY']
    assert result['intent']['material']=='water'
    assert result['intent']['time_target']=='TOMORROW'
    assert result['work_details'][0]['quote']==req['question']
    original=json.dumps(parser.MINIMAL_SCHEMA,sort_keys=True)
    schema=parser.span_role_schema(registry)
    assert json.dumps(parser.MINIMAL_SCHEMA,sort_keys=True)==original
    assert 'quote_id' in schema['properties']['dependencies']['items']['properties']['time']['properties']
    assert 'quote' not in schema['properties']
    assert schema['properties']['works']['items']['properties']['quote_id']['enum']==[
        x['id'] for x in registry['spans']]


@pytest.mark.parametrize('failure',['clock','input','tampered_span','unknown_id','generated_quote',
    'none_for_specified_time','reference_for_unspecified_time','unknown_work','invalid_material'])
def test_span_binding_rejects_cross_input_clock_and_role_errors(failure):
    req=request_input();req['question']='Ngày mai tưới nước hay phun nước?'
    registry=parser.question_evidence_registry(req,'clock');value=pointer_output();clock='clock'
    if failure=='clock':clock='other'
    elif failure=='input':req['crop_age_days']=99
    elif failure=='tampered_span':registry['spans'][0]['text']='invented'
    elif failure=='unknown_id':value['works'][0]['quote_id']='Q999'
    elif failure=='generated_quote':value['works'][0]['quote']='invented'
    elif failure=='none_for_specified_time':value['works'][0]['time']['quote_id']='NONE'
    elif failure=='reference_for_unspecified_time':value['works'][0]['time']['target']='UNSPECIFIED'
    elif failure=='unknown_work':value['works'][0]['work']='HARVEST'
    elif failure=='invalid_material':value['works'][1]['material']='NOT_APPLICABLE'
    with pytest.raises(ValueError):parser.project_span_roles(req,clock,registry,value)


def test_span_provider_cache_binds_clock_and_uses_exact_input_registry(tmp_path):
    req=request_input();req['question']='Ngày mai tưới nước, hay phun nước?'
    calls=[]
    def transport(payload,*unused):
        calls.append(payload)
        body=json.loads(payload['messages'][1]['content'])
        assert body['question_spans']==parser.question_evidence_registry(req,body['reference_time'])['spans']
        return 200,json.dumps(dict(choices=[dict(message=dict(content=json.dumps(pointer_output())),finish_reason='stop')]))
    a=parser.cached_interpret(req,'clock-a',tmp_path,credential='secret',transport=transport,contract_version='roles_spans_v4')
    b=parser.cached_interpret(req,'clock-a',tmp_path,credential='secret',transport=transport,contract_version='roles_spans_v4')
    c=parser.cached_interpret(req,'clock-b',tmp_path,credential='secret',transport=transport,contract_version='roles_spans_v4')
    assert a['status']=='ACCEPTED' and b['cache_hit'] and len(calls)==2
    assert a['cache_key']!=c['cache_key']
    assert a['interpretation']['evidence_registry_sha256']!=c['interpretation']['evidence_registry_sha256']
    assert a['interpretation']['work_details'][0]['quote']==req['question']
    with pytest.raises(ValueError,match='clock'):
        parser.validate_output(req,pointer_output(),'roles_spans_v4')


def test_span_decode_does_not_repair_unknown_ids_or_specific_spray_material():
    req=request_input();req['question']='Ngày mai tưới nước hay phun nước?'
    value=pointer_output();value['works'][0]['material']='water'
    result,receipt=parser.decode_saved_spans(req,'clock',value)
    assert result['intent']['material']=='water' and receipt['discarded_non_spray_material']
    value['works'][1]['quote_id']='invented'
    with pytest.raises(ValueError):parser.decode_saved_spans(req,'clock',value)
    value=pointer_output();value['works'][1]['material']='NOT_APPLICABLE'
    with pytest.raises(ValueError):parser.decode_saved_spans(req,'clock',value)


def context_packet(question,work='SOWING',**request_fields):
    req=dict(request_input(),question=question,**request_fields)
    value=roles_output(question,work=work,material=None)
    value['works'][0]['time']=dict(target='INPUT_AGE',days=None,quote=question)
    return ChatRequest.model_validate(req),parser.project_roles(req,value)


def test_context_compiler_preserves_raw_and_binds_literal_horizon_for_any_single_work():
    from datetime import datetime,timezone
    from copy import deepcopy
    from app.services.agronomy.work_dossier import bind_explicit_work_context
    for work,question in [('SOWING','Tôi định gieo, 15 ngày tới có úng không?'),
        ('IRRIGATION','Nên tưới thế nào trong 9 ngày tới?')]:
        req,packet=context_packet(question,work);before=deepcopy(packet)
        effective,receipt=bind_explicit_work_context(req,packet,reference_time=datetime(2026,12,5,tzinfo=timezone.utc))
        assert packet==before and effective['intent']['requested_work']==[work]
        assert effective['intent']['time_target']=='OUTLOOK'
        assert effective['intent']['outlook_days']==(15 if work=='SOWING' else 9)
        assert receipt['literal_horizon_compiled'] and not receipt['action_authorized']


@pytest.mark.parametrize('question',[
    'Cây 15 ngày tuổi có nên gieo?',
    'Ngày mai gieo, 15 ngày tới mưa ra sao?',
    'Nên gieo trong 7 ngày tới hay 15 ngày tới?',
    'Ngày 06/12 gieo, 15 ngày tới có mưa?',
])
def test_context_compiler_does_not_guess_for_missing_or_competing_clocks(question):
    from datetime import datetime,timezone
    from app.services.agronomy.work_dossier import bind_explicit_work_context
    req,packet=context_packet(question)
    effective,receipt=bind_explicit_work_context(req,packet,reference_time=datetime(2026,12,5,tzinfo=timezone.utc))
    assert effective['intent']==packet['intent'] and not receipt['literal_horizon_compiled']


def test_context_compiler_harvest_authority_requires_nonfuture_confirmed_observation():
    from datetime import datetime,timezone
    from app.services.agronomy.work_dossier import bind_explicit_work_context
    question='Ngày mai phun thuốc, hai ngày nữa thu hoạch?'
    clock=datetime(2026,12,5,12,tzinfo=timezone.utc)
    for at,expected in [('2026-12-05T10:00:00Z',True),('2026-12-06T10:00:00Z',False)]:
        model=ChatRequest.model_validate(dict(request_input(),question=question,
            field_observations=dict(observed_at=at,days_to_harvest=2)))
        req=model.model_dump(mode='json')
        value=roles_output(question)
        packet=parser.project_roles(req,value)
        effective,receipt=bind_explicit_work_context(model,packet,reference_time=clock)
        assert bool(receipt['context_dependencies'])==expected
        assert effective['intent']==packet['intent']
        assert not effective['dependencies']  # User data is not a fake model dependency.

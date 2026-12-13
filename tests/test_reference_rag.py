"""Primary retrieval/generation integration contracts, not agronomic gold."""
import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app.schemas.chat import ChatRequest
from app.schemas.weather import WeatherContextResponse
from app.services.agronomy.reference_rag import (
    GroundedReferenceAnswer,apply_generation,build_context,digest,primary_retrieve,synthesize,validate_generation)


def fixture():
    from app.schemas.chat import ChatResponse
    request=ChatRequest(question='Ngày mai tưới ngò rí được không?',crop='ngo',crop_age_days=15,age_basis='DAS')
    sections=dict(main_answer='Quan sát đất trước khi tưới. [1]',reasons=['Tránh đọng nước. [1]'],steps=[],
        conditional_references=['Điều kiện: xác nhận cây và nước tại ruộng. [1]'],notes=['Không định lượng chỉ từ mưa.'],
        sources=[dict(source_id='s',source_version_id='v',evidence_id='e',source_excerpt='Quan sát đất trước khi tưới.',title='Nguồn',page_or_section='p1')])
    packet=dict(claims=[dict(evidence_id='e',crop_id='ngo',action='Quan sát đất trước khi tưới.',preconditions_json='["Kiểm tra nước tại ruộng"]')],
                topics=['WATER'],supplemental_contexts=[])
    response=ChatResponse(conversation_id='',status='answered',answer='Bản cũ',summary='Bản cũ',weather=WeatherContextResponse(status='missing',limitations=[]),
        advisory_sections=sections,agronomic_advisory={'canonical_retrieval':packet})
    return request,response


def output(text='Hãy quan sát đất trước khi tưới.'):
    return dict(paragraphs=[dict(text=text,supports=[dict(evidence_id='K1',quote='Quan sát đất trước khi tưới.')])],follow_up_question=None)


def test_primary_search_runs_even_when_structured_claims_answer_question():
    req,response=fixture();base=response.agronomic_advisory['canonical_retrieval'];old=deepcopy(base)
    calls=[]
    class Search:
        model_used=True
        last_trace={'qdrant_query_executed':True,'bge_executed':True}
        def search(self,request,topics,limit,*,primary):
            calls.append((topics,limit,primary));return [{'chunk_id':'chunk'}]
    result=primary_retrieve(req,None,base_packet=base,searcher=Search())
    assert calls==[(['WATER'],6,True)] and base==old
    assert result['supplemental_contexts']==[{'chunk_id':'chunk'}]
    assert result['primary_hybrid_trace']['primary']


@pytest.mark.parametrize('corruption',['id','quote','number','citation','guarantee'])
def test_generation_rejects_unbound_claims(corruption):
    req,response=fixture();context=build_context(req,response);bad=output()
    p=bad['paragraphs'][0]
    if corruption=='id':p['supports'][0]['evidence_id']='NOT_RETRIEVED'
    if corruption=='quote':p['supports'][0]['quote']='Đây là câu không hề có trong nguồn.'
    if corruption=='number':p['text']='Tưới 700 lít mỗi ngày.'
    if corruption=='citation':p['text']='Quan sát đất. [99]'
    if corruption=='guarantee':p['text']='Chắc chắn không bị rửa trôi.'
    with pytest.raises(ValueError):validate_generation(context,bad)


def test_generation_really_changes_main_answer_but_preserves_source_conditions():
    req,response=fixture();before=response.model_dump(mode='json');context=build_context(req,response)
    changed=apply_generation(response,context,output(),model='fixture',trace={})
    assert changed.advisory_sections['main_answer']=='Hãy quan sát đất trước khi tưới. [1]'
    assert 'Điều kiện: xác nhận cây và nước tại ruộng. [1]' in changed.advisory_sections['conditional_references']
    assert changed.advisory_sections['sources']==response.advisory_sections['sources']
    assert changed.advisory_sections['notes']==response.advisory_sections['notes']
    assert response.model_dump(mode='json')==before


def test_requested_clock_is_not_a_whitelist_for_dose_duration_or_wrong_dates():
    from datetime import datetime,timezone
    req,response=fixture()
    response.time_start=datetime(2026,12,3,15,tzinfo=timezone.utc)
    response.time_end=datetime(2026,12,3,19,tzinfo=timezone.utc)
    context=build_context(req,response)
    for text in ['Quan sát đất trước khi tưới từ 22 giờ ngày 03/12/2026 đến 2 giờ ngày 04/12/2026.',
                 'Trong khoảng từ 22:00 ngày 3/12 đến 02:00 ngày 4/12, quan sát đất trước khi tưới.']:
        validate_generation(context,output(text))
    for text in ['Tưới 22 lít nước.', 'Tưới trong 22 giờ.', 'Tưới từ 23 giờ ngày 03/12.',
                 'Tưới lúc 22:30 ngày 03/12.', 'Tưới từ 22 giờ ngày 09/12.',
                 'Nhiệt độ thích hợp là 22 độ.']:
        with pytest.raises(ValueError,match='UNSUPPORTED_NUMBER'):
            validate_generation(context,output(text))


def test_requested_time_does_not_excuse_invented_rain_distribution():
    req,response=fixture();context=build_context(req,response)
    context.update(requested_start='2026-12-03T22:00:00+07:00',requested_end='2026-12-04T02:00:00+07:00')
    context['evidence'].append(dict(id='W1',kind='FORECAST_NATIVE_RAIN_SUM',text='Tổng mưa của cả khoảng dự báo.',citation=None))
    with pytest.raises(ValueError,match='UNSUPPORTED_RAIN_DISTRIBUTION'):
        validate_generation(context,output('Từ 22 giờ ngày 03/12, dự báo mưa rải rác.'))


def test_provider_attempt_is_cached_and_not_repeated(tmp_path):
    req,response=fixture();calls=[]
    class Client:
        model_used='fixture-model'
        async def generate_reference(self,prompt):
            calls.append(prompt);return GroundedReferenceAnswer.model_validate(output())
    first,trace=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    second,reused=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    assert len(calls)==1 and reused['cache_hit'] and not reused['provider_called']
    assert trace['status']=='GENERATED_AND_STRUCTURALLY_VALIDATED'
    assert first.answer==second.answer
    result=next(tmp_path.glob('*/result.json'));raw=json.loads(result.read_text());raw['output']['paragraphs'][0]['text']='Tampered'
    result.write_text(json.dumps(raw))
    with pytest.raises(ValueError,match='CACHE_OUTPUT_CHANGED'):
        asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))


def test_provider_failure_keeps_baseline_and_is_not_hidden_or_retried(tmp_path):
    req,response=fixture();calls=[]
    class Client:
        async def generate_reference(self,prompt):calls.append(1);raise RuntimeError('quota')
    unchanged,trace=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    _,second=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    assert unchanged is response and len(calls)==1
    assert trace['status']=='PROVIDER_FAILED' and second['cache_hit']


def test_citation_number_only_rebind_uses_saved_id_bound_answer(tmp_path):
    req,response=fixture();calls=[]
    class Client:
        model_used='fixture-model'
        async def generate_reference(self,prompt):
            calls.append(prompt);return GroundedReferenceAnswer.model_validate(output())
    _,first=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    saved={str(p):p.read_bytes() for p in tmp_path.glob('*/*.json')}
    changed=response.model_copy(deep=True)
    changed.advisory_sections['sources'].insert(0,{**deepcopy(changed.advisory_sections['sources'][0]),'source_id':'unselected','evidence_id':'unselected','source_excerpt':''})
    answer,trace=asyncio.run(synthesize(req,changed,client=Client(),cache=tmp_path,call_budget=0))
    assert len(calls)==1 and trace['citation_numbering_rebound'] and trace['cache_hit']
    assert not trace['provider_called'] and trace['new_provider_payloads']==0
    assert trace['source_context_sha256']==first['context_sha256']!=trace['context_sha256']
    assert answer.advisory_sections['main_answer'].endswith('[2]')
    assert all(__import__('pathlib').Path(p).read_bytes()==b for p,b in saved.items())


@pytest.mark.parametrize('difference',['question','age','weather','condition'])
def test_citation_rebind_never_ignores_changed_facts(tmp_path,difference):
    req,response=fixture()
    class Client:
        model_used='fixture-model'
        async def generate_reference(self,prompt):return GroundedReferenceAnswer.model_validate(output())
    asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    req=req.model_copy(deep=True);response=response.model_copy(deep=True)
    response.advisory_sections['sources'].insert(0,{**deepcopy(response.advisory_sections['sources'][0]),'source_id':'unselected','evidence_id':'unselected','source_excerpt':''})
    if difference=='question':req.question='Chiều mai tưới ngò rí được không?'
    if difference=='age':req.crop_age_days=16
    if difference=='weather':response.weather.limitations.append('Changed forecast coverage')
    if difference=='condition':response.agronomic_advisory['canonical_retrieval']['claims'][0]['preconditions_json']='["Đất khô"]'
    _,trace=asyncio.run(synthesize(req,response,cache=tmp_path,call_budget=0))
    assert trace['status']=='NO_PROVIDER_BUDGET' and not trace['provider_called']


def test_farm_drainage_is_not_routed_as_weather_only():
    from app.services.weather.explanation import direct_weather_question
    assert not direct_weather_question('Ngày mai mưa, rau muống cạn cần chuẩn bị rãnh thoát nước ra sao?')
    assert not direct_weather_question('Cần tiêu nước qua mương thế nào khi mưa?')
    assert direct_weather_question('Ngày mai có mưa không?')


@pytest.mark.parametrize('crop',['cải xanh','xà lách','rau muống cạn','ngò rí','cải cúc'])
def test_crop_names_do_not_turn_weather_queries_into_drainage(crop):
    from app.services.weather.explanation import direct_weather_question
    assert direct_weather_question(f'Ngày mai nhiệt độ ở vườn {crop} bao nhiêu?')
    assert direct_weather_question(f'Vườn {crop} ngày mai có mưa không?')
    assert not direct_weather_question(f'Vườn {crop} cần khơi mương khi mưa không?')
    assert not direct_weather_question(f'Ngày mai mưa, có nên phun cho {crop} không?')
    assert not direct_weather_question(f'Mưa ngày mai có nên tưới hoặc bón cho {crop} không?')


def test_context_recomputes_age_and_does_not_turn_prospective_sowing_into_existing_crop():
    from datetime import datetime,timezone
    req,response=fixture()
    response.advisory_sections['rag_reference_clock']='2026-12-06T09:00:00+07:00'
    response.time_start=datetime(2026,12,7,tzinfo=timezone.utc)
    response.time_end=datetime(2026,12,8,tzinfo=timezone.utc)
    farm=json.loads(build_context(req,response)['evidence'][0]['text'])
    assert farm['age_at_requested_start']==16 and farm['age_at_requested_end']==17
    pending=req.model_copy(update={'question':'Tôi định gieo ngò rí trong15ngày tới'})
    farm=json.loads(build_context(pending,response)['evidence'][0]['text'])
    assert farm['prospective_sowing_not_completed'] and farm['age_at_requested_start'] is None


def test_material_clarification_cannot_be_discarded_by_generated_answer():
    req,response=fixture();context=build_context(req,response)
    context['clarification_fields']=['spray_material']
    with pytest.raises(ValueError,match='CLARIFICATION_DROPPED'):validate_generation(context,output())


def test_id_contract_binds_original_evidence_without_asking_model_to_recopy_json():
    req,response=fixture();context=build_context(req,response)
    value=output('Ngò rí 15 ngày sau gieo cần quan sát đất trước khi tưới.')
    value['paragraphs'][0]['supports']=[{'evidence_id':'K1'}]
    checked=validate_generation(context,value)
    assert checked.paragraphs[0].supports[0].quote is None
    value['paragraphs'][0]['text']='Tưới 700 lít cho ngò rí.'
    with pytest.raises(ValueError,match='UNSUPPORTED_NUMBER'):validate_generation(context,value)


def test_generator_profile_does_not_include_account_location_or_internal_run_identifiers():
    req,response=fixture()
    req=req.model_copy(update={'latitude':14.12345,'longitude':109.6789,'location_label':'PRIVATE PLOT',
        'conversation_id':'PRIVATE CONVERSATION','weather_run_id':'PRIVATE RUN'})
    context=build_context(req,response);text=json.dumps(context,ensure_ascii=False)
    assert not any(s in text for s in ['14.12345','109.6789','PRIVATE PLOT','PRIVATE CONVERSATION','PRIVATE RUN'])


def test_repair_reuses_first_response_and_is_bounded_to_one_new_draft(tmp_path):
    req,response=fixture();calls=[]
    class Client:
        model_used='fixture'
        async def generate_reference(self,prompt):
            calls.append(prompt)
            return GroundedReferenceAnswer.model_validate(output('Tưới 700 lít.' if len(calls)==1 else 'Hãy quan sát đất trước khi tưới.'))
    client=Client()
    answer,trace=asyncio.run(synthesize(req,response,client=client,cache=tmp_path))
    assert len(calls)==2 and trace['status']=='GENERATED_AND_STRUCTURALLY_VALIDATED_AFTER_REPAIR'
    assert trace['new_provider_payloads']==2 and 'REPAIR THE PREVIOUS DRAFT' in calls[1]
    again,reused=asyncio.run(synthesize(req,response,client=client,cache=tmp_path,call_budget=0))
    assert len(calls)==2 and reused['new_provider_payloads']==0 and answer.answer==again.answer


def test_native_rain_sums_do_not_support_continuous_or_scattered_showers():
    req,response=fixture();context=build_context(req,response)
    context['evidence'].append(dict(id='W',kind='FORECAST_NATIVE_RAIN_SUM',citation=None,text='Mưa dự báo 1.57 mm trong khoảng gốc.',allowed_numbers=['6']))
    bad=dict(paragraphs=[dict(text='Dự báo có các đợt mưa rải rác.',supports=[dict(evidence_id='W')])])
    with pytest.raises(ValueError,match='RAIN_DISTRIBUTION'):validate_generation(context,bad)
    bad['paragraphs'][0]['text']='Chưa thể xác định mưa rải rác từ tổng mưa dự báo.'
    validate_generation(context,bad)
    bad['paragraphs'][0]['text']='Bạn có thể phun nếu trời khô ráo, vì dự báo có mưa rải rác trong suốt cả ngày.'
    with pytest.raises(ValueError,match='RAIN_DISTRIBUTION'):validate_generation(context,bad)
    bad['paragraphs'][0]['text']='Nếu trời ráo thì có thể làm vì dự báo có mưa rải rác.'
    with pytest.raises(ValueError,match='RAIN_DISTRIBUTION'):validate_generation(context,bad)


def test_harvest_warning_and_work_history_survive_context_without_event_identity():
    from app.schemas.chat import FieldObservations
    req,response=fixture()
    req=req.model_copy(update={'field_observations':FieldObservations(observed_at='2026-12-06T09:00:00+07:00',
        days_to_harvest=2,flood_observed=True,work_history=[dict(event_id='PRIVATE EVENT',work_type='FERTILIZATION',
            occurred_on='2026-12-02',fertilizer_phase='topdress_1')])})
    context=build_context(req,response);profile=json.loads(context['evidence'][0]['text'])
    report=profile['reported_field_observations_not_independently_verified']
    assert report['days_to_harvest']==2 and report['flood_observed'] is True
    assert report['work_history'][0]['fertilizer_phase']=='topdress_1'
    assert 'PRIVATE EVENT' not in json.dumps(context)


def test_reported_harvest_for_pesticide_keeps_preharvest_label_dependency():
    from app.schemas.chat import FieldObservations
    req,response=fixture();req=req.model_copy(update={'question':'Mai phun thuốc, hai ngày nữa thu hoạch thì sao?',
        'field_observations':FieldObservations(observed_at='2026-12-06T09:00:00+07:00',days_to_harvest=2)})
    context=build_context(req,response)
    with pytest.raises(ValueError,match='PREHARVEST_PRODUCT_LABEL'):validate_generation(context,output())
    valid=output('Cần đối chiếu thời gian cách ly trên nhãn trước khi cân nhắc phun.')
    validate_generation(context,valid)


def test_failed_harvest_generator_returns_label_guard_with_no_additional_calls(tmp_path):
    from app.schemas.chat import FieldObservations
    req,response=fixture();req=req.model_copy(update={'question':'Mai phun thuốc, hai ngày nữa thu hoạch?',
        'field_observations':FieldObservations(observed_at='2026-12-06T09:00:00+07:00',days_to_harvest=2)})
    calls=[]
    class Client:
        model_used='fixture'
        async def generate_reference(self,prompt):calls.append(1);return GroundedReferenceAnswer.model_validate(output())
    answer,trace=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    assert len(calls)==2 and trace['status']=='GENERATION_REJECTED'
    assert 'thời gian cách ly' in answer.summary and 'chưa nên chốt phun' in answer.summary
    assert 'sản phẩm nào' in answer.follow_up_question
    assert 'Điều kiện: xác nhận cây và nước tại ruộng. [1]' in answer.answer
    assert not answer.advisory_sections['hybrid_rag_fallback']['model_text_accepted']


def test_generator_request_window_is_local_with_explicit_timezone():
    from datetime import datetime,timezone
    req,response=fixture();response.time_start=datetime(2026,12,6,18,tzinfo=timezone.utc)
    response.time_end=datetime(2026,12,7,0,tzinfo=timezone.utc)
    context=build_context(req,response)
    assert context['requested_start']=='2026-12-07T01:00:00+07:00'
    assert context['requested_end']=='2026-12-07T07:00:00+07:00'
    assert 'UTC+07:00' in context['display_timezone']
    assert json.loads(context['evidence'][0]['text'])['crop_name']=='ngò rí'


def test_work_context_keeps_measurement_limits_and_source_conditions():
    req,response=fixture()
    row=response.agronomic_advisory['canonical_retrieval']['claims'][0]
    row.update(variable='soil_moisture_reference',source_statement='Độ ẩm đất thích hợp 70 - 85%.',
        reported_value_json=json.dumps({'value':[70,85],'unit':'percent; denominator and measurement method unspecified'}))
    original=deepcopy(row);context=build_context(req,response)
    evidence=next(e for e in context['evidence'] if e['id']=='K1');body=json.loads(evidence['text'])
    assert body['reported_value_json']==row['reported_value_json']
    assert body['preconditions_json']==row['preconditions_json']
    assert evidence['answer_use']['measurement_use']=='DESCRIPTION_ONLY_BASIS_UNSPECIFIED'
    assert row==original and context['work_answer_contract']['background_retained']


@pytest.mark.parametrize('question,practice,group,task',[
    ('Ngày mai tưới nước được không?','WATERING_CHECK','watering','WATER'),
    ('Ngày mai bón phân được không?','FERTILIZATION','fertilization','FERTILIZATION'),
    ('Ngày mai phun thuốc được không?','IPM','pest_disease','SPRAY'),
    ('Ngày mai có nên gieo hạt không?','SOURCE_CARE_GUIDANCE','sowing_planting','CARE'),
    ('Ngày mai có nên thu hoạch không?','HARVEST','harvest','HARVEST'),
    ('Ngày mai cần khơi rãnh thoát nước không?','DRAINAGE','rain_wind_protection','RAIN')])
def test_work_evidence_priority_covers_each_farm_family(question,practice,group,task):
    req,response=fixture();req.question=question
    response.agronomic_advisory['canonical_retrieval']['claims'][0].update(practice_type=practice,care_group=group)
    context=build_context(req,response);contract=context['work_answer_contract']
    assert task in contract['requested_tasks'] and 'K1' in contract['primary_evidence_ids']
    assert contract['no_automatic_action_authorization']


def test_harvest_dependency_is_not_primary_support_for_spraying_and_aftercare_is_retained():
    req,response=fixture();req.question='Ngày mai phun thuốc được không?'
    response.agronomic_advisory['canonical_retrieval']['claims'][0].update(practice_type='HARVEST',care_group='harvest')
    context=build_context(req,response)
    assert context['work_answer_contract']['dependency_evidence_ids']==['K1']
    assert context['work_answer_contract']['primary_evidence_ids']==[]
    req.question='Ngày mai bón phân được không?'
    response.agronomic_advisory['canonical_retrieval']['claims'][0].update(practice_type='WATERING_CHECK',care_group='watering',
        trigger_conditions_json=json.dumps({'event':'after_fertilization'}))
    context=build_context(req,response)
    assert context['evidence'][1]['answer_use']['role']=='AFTERCARE_REFERENCE'
    assert context['work_answer_contract']['primary_evidence_ids']==['K1']


def test_each_work_has_its_own_evidence_even_when_harvest_is_also_mentioned():
    req,response=fixture();req.question='Ngày mai phun thuốc và thu hoạch được không?'
    response.agronomic_advisory['canonical_retrieval']['claims'][0].update(practice_type='HARVEST',care_group='harvest')
    contract=build_context(req,response)['work_answer_contract']['task_evidence']
    assert contract['HARVEST']['primary_evidence_ids']==['K1']
    assert contract['SPRAY']['primary_evidence_ids']==[]
    assert contract['SPRAY']['dependency_evidence_ids']==['K1']


def test_watering_or_shading_question_keeps_both_requested_alternatives():
    req,response=fixture();req.question='Ngày mai nắng nóng, nên tưới hay che nắng?'
    response.agronomic_advisory['canonical_retrieval']['claims'][0].update(practice_type='SHADING',care_group='shading')
    contract=build_context(req,response)['work_answer_contract']
    assert {'WATER','LIGHT'}<=set(contract['requested_tasks'])
    assert contract['task_evidence']['LIGHT']['primary_evidence_ids']==['K1']


def test_source_only_answer_does_not_receive_unasked_forecast_scope_note():
    req,response=fixture();req.question='Nhiệt độ trong thí nghiệm có phải nhiệt độ tối ưu không?'
    context=build_context(req,response);context['weather_window_status']='MISSING_NATIVE_INTERVALS'
    assert context['request_focus']=='AGRONOMIC_INFORMATION' and 'work_answer_contract' not in context
    checked=apply_generation(response,context,output('Cần giữ đúng phạm vi của nguồn.'),model='fixture',trace={})
    assert not checked.advisory_sections['hybrid_rag_generation']['server_owned_scope_notes']
    assert 'Phạm vi dự báo' not in checked.summary
    assert checked.advisory_sections['sources']==response.advisory_sections['sources']


def test_work_prompt_policy_change_cannot_reuse_old_cached_output(tmp_path,monkeypatch):
    from app.services.agronomy import reference_rag as rag
    req,response=fixture();calls=[]
    class Client:
        model_used='fixture'
        async def generate_reference(self,prompt):
            calls.append(prompt);return GroundedReferenceAnswer.model_validate(output())
    asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path))
    monkeypatch.setattr(rag,'WORK_ANSWER_POLICY',rag.WORK_ANSWER_POLICY+'\nDifferent server policy.')
    _,trace=asyncio.run(synthesize(req,response,client=Client(),cache=tmp_path,call_budget=0))
    assert len(calls)==1 and trace['status']=='NO_PROVIDER_BUDGET'


def test_crop_entity_does_not_create_a_drainage_task_in_answer_contract():
    req,response=fixture();req.question='Nhiệt độ thí nghiệm rau muống cạn có phải tối ưu không?'
    assert 'work_answer_contract' not in build_context(req,response)
    req.question='Vừa tưới nước vừa bón phân ngày mai có được không?'
    tasks=build_context(req,response)['work_answer_contract']['requested_tasks']
    assert {'WATER','FERTILIZATION'}<=set(tasks)


def test_unspecified_spray_never_calls_model_or_assumes_pesticide(tmp_path):
    req,response=fixture();req=req.model_copy(update={'question':'Ngày mai phun được không?'})
    response.agronomic_advisory['canonical_retrieval']['clarification_fields']=['spray_material']
    class Never:
        async def generate_reference(self,prompt):raise AssertionError('Unknown material must clarify first')
    answer,trace=asyncio.run(synthesize(req,response,client=Never(),cache=tmp_path))
    assert trace['status']=='NEEDS_MATERIAL_CLARIFICATION_NOT_GENERATED' and not trace['provider_called']
    assert answer.summary.startswith('Bạn định phun nước, phân bón lá hay thuốc bảo vệ thực vật?')


def test_partial_forecast_requires_scope_limit_but_still_allows_useful_options():
    req,response=fixture();context=build_context(req,response)
    context['weather_window_status']='MISSING_NATIVE_INTERVALS'
    with pytest.raises(ValueError,match='INCOMPLETE_FORECAST_SCOPE'):
        validate_generation(context,output('Có mưa trong toàn khoảng hỏi, cần kiểm tra rãnh.'))
    validate_generation(context,output('Bạn có thể kiểm tra rãnh trước khi gieo; dự báo còn thiếu khoảng nên chưa kết luận cho toàn thời gian hỏi.'))
    checked=apply_generation(response,context,output('Nên giữ thông rãnh trước khi gieo.'),model='fixture',trace={})
    assert 'dữ liệu mưa chưa đủ toàn khoảng' in checked.summary
    assert checked.advisory_sections['hybrid_rag_generation']['server_owned_scope_notes']


def test_routine_preparation_does_not_inherit_observed_flood_requirement():
    req,response=fixture();context=build_context(req,response)
    for n,flood in [(2,False),(3,True)]:
        context['evidence'].append(dict(id='K'+str(n),kind='CONDITIONAL_SOURCE_REFERENCE',citation=1,
            text=json.dumps(dict(practice_type='DRAINAGE',trigger_conditions_json=json.dumps({'flood_observed':flood})))))
    with pytest.raises(ValueError,match='RECOVERY_CONDITION'):
        validate_generation(context,output('Việc khơi thông mương rãnh chỉ được thực hiện khi đã thấy ngập tại ruộng.'))
    with pytest.raises(ValueError,match='RECOVERY_CONDITION'):
        validate_generation(context,output('Bạn chỉ nên khơi thông rãnh nếu đã thấy ngập tại ruộng.'))
    validate_generation(context,output('Kiểm tra, giữ thông rãnh trước mưa; nếu đã ngập thì xem xét phương án phục hồi riêng.'))
    good=dict(paragraphs=[dict(text='Kiểm tra, giữ thông mương rãnh trước mưa.',supports=[dict(evidence_id='K2')]),
        dict(text='Chỉ bơm hoặc khơi thông khẩn cấp nếu đã ngập; đây là phục hồi sau ngập.',supports=[dict(evidence_id='K3')])])
    validate_generation(context,good)
    validate_generation(context,output('Bạn chỉ nên kiểm tra rãnh khi an toàn và cần xác nhận đúng hiện trạng cây.'))
    with pytest.raises(ValueError,match='UNSUPPORTED_GUARANTEE'):
        validate_generation(context,output('Khơi rãnh đảm bảo ruộng không bị úng.'))


def test_accumulated_rain_cannot_support_unconditional_calendar_day_deferral():
    req,response=fixture();context=build_context(req,response)
    context['evidence'].append(dict(id='W',kind='FORECAST_NATIVE_RAIN_SUM',citation=None,text='Mưa dự báo trong khoảng gốc.'))
    with pytest.raises(ValueError,match='WHOLE_PERIOD_DEFERRAL'):
        validate_generation(context,output('Bạn nên cân nhắc hoãn việc bón phân vào ngày mai vì các khoảng đều có dự báo mưa.'))
    validate_generation(context,output('Nếu đất đọng nước, nên hoãn cả ngày; nếu trời ráo và cây cần, cân nhắc theo nhãn.'))


def test_preview_includes_clickable_citations_and_full_source_identity():
    from app.services.agronomy.reference_rag import reference_preview
    req,response=fixture();response.advisory_sections['sources'][0]['source_url']='https://example.org/guide'
    preview=reference_preview(response)
    assert '[1](https://example.org/guide)' in preview
    assert '[Nguồn](https://example.org/guide)' in preview and 'p1' in preview
    response.advisory_sections['main_answer']='Sai nguồn [2]'
    with pytest.raises(ValueError,match='CITATION_OUT_OF_RANGE'):reference_preview(response)


def test_routine_drainage_source_does_not_need_rain_word_to_answer_drainage_question():
    from app.services.agronomy.canonical_reference import topic_rejection
    req,_=fixture();req=req.model_copy(update={'question':'Ngày mai mưa, cần chuẩn bị rãnh thoát nước ra sao?'})
    row=dict(practice_type='DRAINAGE',care_group='rain_wind_protection',
        action='Kiểm tra, giữ thông mương rãnh cấp và thoát nước.')
    assert topic_rejection(row,req,['WATER','RAIN']) is None
    cover=dict(practice_type='RAIN_PROTECTION',care_group='rain_wind_protection',action='Che phủ khi mưa.')
    assert topic_rejection(cover,req,['WATER','RAIN'])=='COVER_IS_NOT_DRAINAGE_GUIDANCE'
    req=req.model_copy(update={'question':'Ngày mai có mưa đá không?'})
    assert topic_rejection(row,req,['RAIN'])=='OTHER_WEATHER_HAZARD'


@pytest.fixture
def reviewed_material_projection(tmp_path,monkeypatch):
    from app.services.agronomy import work_answer,reference_rag
    catalog_dir=tmp_path/'catalog';catalog_dir.mkdir()
    (catalog_dir/'catalog.json').write_text('pinned reviewed catalog',encoding='utf8')
    scope=dict(scope_kind='GENERAL_MATERIAL_GUIDANCE',operation_tasks=['SPRAY'],
               source_crop_scope=['cai_xanh','ngo','cai_cuc','rau_muong','xa_lach'],
               not_age_specific=True,not_product_label=True)
    rows=[]
    for crop in scope['source_crop_scope']:
        rows.append(dict(row=dict(view_row_id='review:'+crop,crop_id=crop,growth_stage='GENERAL',
            source_id='source',source_version_id='version',evidence_id='evidence',
            source_title='Reviewed foliar instructions',source_url='https://source.invalid/foliar',
            source_statement='Phun phân bón lá vào sáng sớm hoặc chiều mát.',
            action='Chọn sáng sớm hoặc chiều mát.',care_group='work_guidance',
            practice_type='SPRAY_WEATHER_GUIDANCE',source_locator_json={},rights_status='RIGHTS_REVIEW_REQUIRED',
            preconditions_json='["Theo đúng nhãn sản phẩm"]',restrictions_json='["Không tự đặt liều"]',
            source_scope_json=json.dumps(scope),trigger_conditions_json=json.dumps(dict(material='foliar_fertilizer')),
            supplemental_reviewed=True,review_scope='SOURCE_REFERENCE_NOT_EXECUTABLE_RULE')))
    catalog=dict(rows=rows,canonical_manifest_sha256='parent')
    monkeypatch.setattr(work_answer,'load_catalog',lambda *args:deepcopy(catalog))
    settings=SimpleNamespace(rag_work_answer_catalog_path=catalog_dir,rag_canonical_corpus_path=tmp_path)
    return settings,catalog,reference_rag


@pytest.mark.parametrize('crop',['cai_xanh','ngo','cai_cuc','rau_muong','xa_lach'])
def test_reviewed_foliar_projection_keeps_scope_conditions_and_reference_status(reviewed_material_projection,crop):
    settings,catalog,rag=reviewed_material_projection
    rows,manifest=rag.reviewed_work_reference_rows(settings)
    req=ChatRequest(question='Ngày mai có phun phân bón lá được không?',crop=crop,production_system='upland')
    result=rag._reviewed_work_eligible(rows,req,['SPRAY','FERTILIZATION'])
    assert list(result)==['review:'+crop]
    row=next(iter(result.values()))
    assert row['fact_ids']==[] and row['reference_projection']=='REVIEWED_WORK_NOT_CANONICAL_FACT'
    assert row['preconditions_json']=='["Theo đúng nhãn sản phẩm"]'
    assert row['restrictions_json']=='["Không tự đặt liều"]'
    assert row['source_statement']==catalog['rows'][0]['row']['source_statement']
    assert manifest['canonical_manifest_sha256']=='parent'


@pytest.mark.parametrize('question',[
    'Ngày mai phun thuốc trừ sâu được không?',
    'Ngày mai phun nước được không?',
    'Ngày mai phun được không?',
    'Ngày mai có nên tưới phân vào gốc không?'])
def test_reviewed_foliar_does_not_cross_into_other_materials(reviewed_material_projection,question):
    settings,_,rag=reviewed_material_projection
    rows,_=rag.reviewed_work_reference_rows(settings)
    req=ChatRequest(question=question,crop='ngo')
    assert rag._reviewed_work_eligible(rows,req,['SPRAY','FERTILIZATION'])=={}


@pytest.mark.parametrize('field',['not_age_specific','not_product_label'])
def test_projection_rejects_missing_general_scope_contract(reviewed_material_projection,field):
    settings,catalog,rag=reviewed_material_projection
    for entry in catalog['rows']:
        scope=json.loads(entry['row']['source_scope_json']);scope.pop(field)
        entry['row']['source_scope_json']=json.dumps(scope)
    with pytest.raises(ValueError,match='NO_REVIEWED_MATERIAL_REFERENCES'):
        rag.reviewed_work_reference_rows(settings)


def test_work_reference_receipt_rejects_changed_rows_and_binding(reviewed_material_projection,tmp_path):
    settings,_,rag=reviewed_material_projection
    rows,manifest=rag.reviewed_work_reference_rows(settings)
    binding=dict(rows=[dict(id=r['view_row_id'],sha256=rag.digest(r)) for r in rows])
    receipt=dict(source_manifest=manifest,binding=binding,snapshot=rag.digest(binding))
    settings.rag_work_reference_index_path=tmp_path/'index';settings.rag_work_reference_index_path.mkdir()
    p=settings.rag_work_reference_index_path/'receipt.json';p.write_text(json.dumps(receipt),encoding='utf8')
    assert len(rag._load_work_reference_index(settings)[0])==5
    receipt['binding']['rows'][0]['sha256']='changed'
    p.write_text(json.dumps(receipt),encoding='utf8')
    with pytest.raises(ValueError,match='snapshot changed'):rag._load_work_reference_index(settings)
    receipt['snapshot']=rag.digest(receipt['binding'])
    p.write_text(json.dumps(receipt),encoding='utf8')
    with pytest.raises(ValueError,match='row changed'):rag._load_work_reference_index(settings)


def test_reviewed_work_is_not_rendered_as_canonical_fact(reviewed_material_projection):
    from app.services.agronomy.canonical_reference import reference_sections
    settings,_,rag=reviewed_material_projection
    rows,_=rag.reviewed_work_reference_rows(settings)
    req=ChatRequest(question='Phun phân bón lá cho ngò?',crop='ngo')
    packet=dict(topics=['SPRAY'],claims=[next(r for r in rows if r['crop_id']=='ngo')],
                missing_topics=[],scope_rejections={},stage_context=None)
    sections=reference_sections(packet,req)
    assert sections['sources'][0]['verification_status']=='EXACT_SPAN_REVIEWED_WORK_REFERENCE'
    assert sections['sources'][0]['fact_ids']==[]
    assert 'nhãn sản phẩm' in str(sections) and 'Không tự đặt liều' in str(sections)


def test_work_index_needs_explicit_write_authorization():
    from app.services.agronomy.reference_rag import build_work_reference_index
    with pytest.raises(ValueError,match='EXPLICIT_NEW_REFERENCE_INDEX_PERMISSION_REQUIRED'):
        build_work_reference_index(None,None)


def test_work_projection_accepts_catalog_object_and_serialized_metadata(reviewed_material_projection):
    settings,catalog,rag=reviewed_material_projection
    first=catalog['rows'][0]['row']
    first['source_scope_json']=json.loads(first['source_scope_json'])
    first['trigger_conditions_json']=json.loads(first['trigger_conditions_json'])
    rows,_=rag.reviewed_work_reference_rows(settings)
    assert len(rows)==5
    assert json.loads(rows[0]['context_json'])['structured_practice']['trigger_conditions']['material']=='foliar_fertilizer'


def test_existing_primary_lane_preserves_equal_score_dense_order(tmp_path,monkeypatch):
    from app.services.agronomy import reference_rag as rag,canonical_reference as canonical
    import qdrant_client
    rows=[dict(view_row_id=id,crop_id='ngo',action='Source passage '+id) for id in ['z-source','a-source']]
    receipt=dict(canonical_manifest='parent',snapshot='equal-score-order-test',collection='existing',
                 binding=dict(rows=[dict(id=r['view_row_id'],sha256=rag.digest(r)) for r in rows]))
    (tmp_path/'receipt.json').write_text(json.dumps(receipt),encoding='utf8')
    settings=SimpleNamespace(rag_reference_index_path=tmp_path,rag_canonical_corpus_path=tmp_path,
        rag_canonical_views_path=tmp_path,rag_work_reference_index_path=None,qdrant_url='unused')
    monkeypatch.setattr(rag,'_view_rows',lambda settings:(deepcopy(rows),'parent'))
    monkeypatch.setattr(canonical.CanonicalReferenceRetriever,'search',lambda *a,**k:dict(eligible_candidates=deepcopy(rows)))
    class Vector:
        def tolist(self):return [0.0]*768
    class Embedder:
        tokenizer=SimpleNamespace(encode=lambda *a,**k:[1])
        def encode(self,*a,**k):return [Vector()]
    monkeypatch.setattr(rag,'_local_models',lambda settings:(Embedder(),lambda q,pool:[dict(r,score=1.0) for r in pool]))
    class Client:
        def __init__(self,**kwargs):pass
        def query_points(self,**kwargs):
            return SimpleNamespace(points=[SimpleNamespace(score=1.0,payload=dict(view_row_id=r['view_row_id'],
                snapshot=receipt['snapshot'],row_sha256=rag.digest(r))) for r in rows])
        def close(self):pass
    monkeypatch.setattr(qdrant_client,'QdrantClient',Client)
    search=rag.ReferenceViewSearch(settings)
    result=search.search(ChatRequest(question='zzqxy',crop='ngo'),[],6)
    assert search.last_trace['dense_ids']==['z-source','a-source']
    assert [r['view_row_id'] for r in result]==['z-source','a-source']
    assert search.last_trace['reviewed_work_eligible_rows']==0
    assert search.last_trace['collection']=='existing'
    assert search.last_trace['snapshot']==receipt['snapshot']


def test_work_delta_trace_names_the_collection_actually_queried(reviewed_material_projection,tmp_path,monkeypatch):
    settings,_,rag=reviewed_material_projection
    from app.services.agronomy import canonical_reference as canonical
    import qdrant_client
    rows,manifest=rag.reviewed_work_reference_rows(settings)
    settings.rag_reference_index_path=tmp_path/'canonical';settings.rag_reference_index_path.mkdir()
    settings.rag_canonical_views_path=tmp_path;settings.qdrant_url='unused'
    receipt=dict(collection='unused-canonical',snapshot='canonical-snapshot',canonical_manifest='parent',binding=dict(rows=[]))
    (settings.rag_reference_index_path/'receipt.json').write_text(json.dumps(receipt),encoding='utf8')
    settings.rag_work_reference_index_path=tmp_path/'work'
    monkeypatch.setattr(rag,'_load_work_reference_index',lambda settings:(deepcopy(rows),dict(collection='queried-work',snapshot='work-snapshot')))
    monkeypatch.setattr(rag,'_view_rows',lambda settings:([],'parent'))
    monkeypatch.setattr(canonical.CanonicalReferenceRetriever,'search',lambda *a,**k:dict(eligible_candidates=[]))
    class Vector:
        def tolist(self):return [0.0]*768
    class Embedder:
        tokenizer=SimpleNamespace(encode=lambda *a,**k:[1])
        def encode(self,*a,**k):return [Vector()]
    monkeypatch.setattr(rag,'_local_models',lambda settings:(Embedder(),lambda q,pool:[dict(r,score=1.0) for r in pool]))
    queried=[]
    class Client:
        def __init__(self,**kwargs):pass
        def query_points(self,**kwargs):
            queried.append(kwargs['collection_name'])
            return SimpleNamespace(points=[SimpleNamespace(payload=dict(view_row_id=r['view_row_id'],snapshot='work-snapshot',row_sha256=rag.digest(r))) for r in rows if r['crop_id']=='ngo'])
        def close(self):pass
    monkeypatch.setattr(qdrant_client,'QdrantClient',Client)
    search=rag.ReferenceViewSearch(settings)
    result=search.search(ChatRequest(question='Ngày mai phun phân bón lá cho ngò?',crop='ngo'),['SPRAY'],6)
    assert len(result)==1 and result[0]['reference_projection']=='REVIEWED_WORK_NOT_CANONICAL_FACT'
    assert queried==['queried-work']
    assert search.last_trace['collection']=='queried-work' and search.last_trace['snapshot']=='work-snapshot'


@pytest.mark.parametrize('corruption',['manifest','row'])
def test_operational_work_rejects_changed_source_before_model_or_database(reviewed_material_projection,tmp_path,monkeypatch,corruption):
    settings,_,rag=reviewed_material_projection
    rows,manifest=rag.operational_work_rows(settings)
    binding=dict(rows=[dict(id=r['view_row_id'],sha256=rag.digest(r)) for r in rows])
    receipt=dict(source_manifest=manifest,binding=binding,snapshot=rag.digest(binding))
    if corruption=='manifest':receipt['source_manifest']={'changed':True}
    else:
        binding['rows'][0]['sha256']='changed'
        receipt['snapshot']=rag.digest(binding)
    settings.rag_work_evidence_index_path=tmp_path/'operational';settings.rag_work_evidence_index_path.mkdir()
    (settings.rag_work_evidence_index_path/'receipt.json').write_text(json.dumps(receipt),encoding='utf8')
    monkeypatch.setattr(rag,'_local_models',lambda *_:pytest.fail('Changed source must not reach model'))
    with pytest.raises(ValueError,match='WORK_INDEX_'):
        rag.retrieve_operational_work(ChatRequest(question='Phun phân bón lá?',crop='ngo'),{'selections':[]},settings)


def test_operational_work_projection_includes_harvest_age_without_practice_type(reviewed_material_projection):
    settings,catalog,rag=reviewed_material_projection
    harvest=dict(view_row_id='harvest-age',variable='harvest_age',age_basis='DAS',
        source_statement='SOFTWARE source harvest age',source_url='https://source.invalid/harvest')
    environment=dict(view_row_id='environment',variable='air_temperature',age_basis='DAS',
        source_statement='SOFTWARE environment reference')
    catalog['rows'].extend([dict(row=harvest),dict(row=environment)])
    rows,_=rag.operational_work_rows(settings)
    assert harvest in rows and environment not in rows


@pytest.mark.parametrize('bad_payload',[False,True])
def test_operational_work_queries_only_compatible_local_band_and_checks_dense_binding(reviewed_material_projection,tmp_path,monkeypatch,bad_payload):
    settings,catalog,rag=reviewed_material_projection
    from app.services.agronomy import canonical_reference as canonical
    import qdrant_client
    # Software sources only: no agronomic label or measured model score.
    first=catalog['rows'][0]['row'];first['source_url']='https://extension.example.vn/guide'
    foreign=deepcopy(first);foreign.update(view_row_id='foreign',source_url='https://extension.example.edu/guide')
    incompatible=deepcopy(first);incompatible.update(view_row_id='incompatible')
    catalog['rows'].extend([dict(row=foreign),dict(row=incompatible)])
    rows,manifest=rag.operational_work_rows(settings)
    binding=dict(rows=[dict(id=r['view_row_id'],sha256=rag.digest(r)) for r in rows])
    receipt=dict(source_manifest=manifest,binding=binding,snapshot=rag.digest(binding),collection='software-work')
    settings.rag_work_evidence_index_path=tmp_path/'operational';settings.rag_work_evidence_index_path.mkdir()
    settings.qdrant_url='unused'
    (settings.rag_work_evidence_index_path/'receipt.json').write_text(json.dumps(receipt),encoding='utf8')
    calls=[]
    class Vector:
        def tolist(self):return [0.0]*768
    class Tokenizer:
        def encode(self,*a,**k):return [1]
        def decode(self,*a,**k):return 'software'
    class Embedder:
        tokenizer=Tokenizer()
        def encode(self,*a,**k):return [Vector()]
    monkeypatch.setattr(rag,'_local_models',lambda *_:(Embedder(),lambda q,pool:[dict(r,score=1.0) for r in pool]))
    class Client:
        def __init__(self,**kwargs):pass
        def query_points(self,**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(points=[SimpleNamespace(payload=dict(view_row_id=first['view_row_id'],
                snapshot=receipt['snapshot'],row_sha256='changed' if bad_payload else rag.digest(first)))])
        def close(self):pass
    monkeypatch.setattr(qdrant_client,'QdrantClient',Client)
    plan=dict(selections=[dict(work='SPRAY',candidates=[
        dict(row_id=first['view_row_id'],rank=[1]*9),dict(row_id='foreign',rank=[1]*9),
        dict(row_id='incompatible',rank=[0]*9)])])
    request=ChatRequest(question='software unique operational band '+str(bad_payload),crop='cai_xanh')
    if bad_payload:
        with pytest.raises(ValueError,match='WORK_DENSE_BINDING_CHANGED'):
            rag.retrieve_operational_work(request,plan,settings)
    else:
        result=rag.retrieve_operational_work(request,plan,settings)
        assert result['lanes'][0]['eligible_ids']==[first['view_row_id']]
        assert result['lanes'][0]['ranked_ids']==[first['view_row_id']]
        assert result['claims'][0]['row']['source_statement']==first['source_statement']
        assert not result['action_authorized']
    assert calls[0]['query_filter'].must[1].match.any==[first['view_row_id']]

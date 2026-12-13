"""G6.5 numeric publication/integration checks, not answer-quality labels."""
import asyncio
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
import gzip
import json

import pytest

from app.schemas.chat import ChatRequest, ChatResponse, SourceCitation
from app.services.agronomy.reference_rag import (assemble_checked_work_context,digest,
    validate_generation,apply_prepared_work_generation,synthesize,GroundedReferenceAnswer,reference_preview,
    build_work_answer_packet,render_planned_work_answer,work_source_cards,source_cards_markdown)
from app.services.agronomy.reference_rag import PlannedWorkAnswer,synthesize_work_answer_plan
from app.services.agronomy.reference_rag import _planned_provider_error_diagnostic
from app.services.agronomy.reference_rag import planned_work_provider_schema

ROOT=Path(__file__).resolve().parents[1]

# Author-specified development expectations from the questions, never supplied
# to the parser/generator or presented as independent agronomic gold.
OPERATION_CASES={
    'actual5-1/native_6h': [('FERTILIZATION','tưới phân','NOT_APPLICABLE')],
    'actual5-2/native_6h': [('FERTILIZATION','bón phân','NOT_APPLICABLE')],
    'spray_pesticide/native_6h': [('SPRAY','phun thuốc sâu','pesticide')],
    'water_work/native_6h': [('IRRIGATION','tưới nước','NOT_APPLICABLE')],
    'drainage_work/parsed_request': [('DRAINAGE','rãnh thoát nước','NOT_APPLICABLE')],
    'harvest_work/parsed_request': [('HARVEST','thu hoạch','NOT_APPLICABLE')],
    'heat_work/parsed_request': [('IRRIGATION','tưới','NOT_APPLICABLE'),('SHADING','che nắng','NOT_APPLICABLE')],
    'sowing_outlook/parsed_request': [('SOWING','gieo','NOT_APPLICABLE')],
    'spray_and_water/parsed_request': [('IRRIGATION','tưới nước','NOT_APPLICABLE'),('SPRAY','phun thuốc sâu','pesticide')],
    'spray_foliar/parsed_request': [('SPRAY','phun phân bón lá','foliar_fertilizer')],
    'spray_near_harvest/parsed_request': [('SPRAY','phun thuốc','pesticide')],
    'spray_unspecified/parsed_request': [('SPRAY','phun','unspecified')],
    'spray_water/parsed_request': [('SPRAY','phun nước','water')],
    'transplant_work/parsed_request': [('TRANSPLANTING','cấy','NOT_APPLICABLE')],
    **{'CONF-01-'+crop:[('IRRIGATION','tưới','NOT_APPLICABLE')] for crop in ['cai_xanh','ngo','cai_cuc','rau_muong','xa_lach']},
}


def operation_fixture(case):
    works=OPERATION_CASES[case]
    return dict(status='WORK_REQUEST',relation=('SINGLE' if len(works)==1 else
        'ALTERNATIVES' if case.startswith('heat_work') else 'JOINT'),
        works=[dict(work=w,quote=q,material=m) for w,q,m in works],
        dependencies=[dict(work='HARVEST',quote='hai ngày nữa thu hoạch')] if case.startswith('spray_near_harvest') else [])


@pytest.mark.parametrize('case',list(OPERATION_CASES))
def test_operation_projection_preserves_ledger_facts_and_only_requested_work(case):
    from app.services.agronomy.reference_rag import build_operation_answer_packet
    p=prepared(case);before=deepcopy(p);old=build_work_answer_packet(p)
    new=build_operation_answer_packet(p,operation_fixture(case));ctx=new['context']
    assert [o['work'] for o in ctx['operations']]==[w[0] for w in OPERATION_CASES[case]]
    assert all(len(o['operation_evidence'])==len(ctx['operations']) for o in ctx['options'])
    assert [(f['id'],f['text']) for f in ctx['fact_blocks']]==[(f['id'],f['text']) for f in old['context']['fact_blocks']]
    assert new['ledger_sha256']==p['context_sha256'] and new['sources_sha256']==p['sources_sha256']
    assert not new['serving_changed'] and p==before


def operation_draft():
    return dict(work=[dict(operation_id='work-1',candidate_id='option-1',
        proposal=dict(text='Có thể cân nhắc phun phân lá vào sáng sớm hoặc chiều mát khi đã đến lịch, tránh lúc sắp mưa theo hướng dẫn của sản phẩm.',evidence_ids=['G1','G2']),
        reason=dict(text='Nguồn khuyên tránh phun khi sắp mưa vì có thể giảm hiệu lực; tổng mưa dự báo chưa xác định giờ ráo để chọn một giờ cụ thể.',evidence_ids=['G1','R1']),
        fact_ids=['R1','T1'])],follow_up_question=None)


def test_operation_render_publishes_exact_excerpts_without_model_quote_and_retains_constraints():
    from app.services.agronomy.reference_rag import build_operation_answer_packet,render_operation_answer,OperationAnswer
    p=prepared('spray_foliar/parsed_request');packet=build_operation_answer_packet(p,operation_fixture('spray_foliar/parsed_request'))
    result=render_operation_answer(p,packet,operation_draft())
    assert 'work-2' not in str(packet['context']['operations'])
    assert '1,57 mm' in result['answer'] and '14 ngày' in result['answer']
    assert '> Chọn thời điểm phun phù hợp' in result['answer'] and 'lienhiephoi.gialai.gov.vn' in result['answer']
    assert result['server_added_source_constraints']==['G2'] and not result['action_authorized']
    assert 'quote' not in json.dumps(OperationAnswer.model_json_schema())


@pytest.mark.parametrize('failure', ['soil','distribution','unknown_work','wrong_candidate','number','guarantee'])
def test_operation_answer_keeps_material_weather_number_and_scope_guards(failure):
    from app.services.agronomy.reference_rag import build_operation_answer_packet,render_operation_answer
    p=prepared('spray_foliar/parsed_request');packet=build_operation_answer_packet(p,operation_fixture('spray_foliar/parsed_request'));d=operation_draft()
    if failure=='soil':d['work'][0]['proposal']['text']='Kiểm tra độ ẩm đất trước khi phun.'
    if failure=='distribution':d['work'][0]['reason']['text']='Dự báo mưa rải rác nên hãy hoãn phun.'
    if failure=='unknown_work':d['work'][0]['operation_id']='work-2'
    if failure=='wrong_candidate':d['work'][0]['fact_ids']=['N2']
    if failure=='number':d['work'][0]['proposal']['text']='Nên phun 98765 lít.'
    if failure=='guarantee':d['work'][0]['proposal']['text']='Phun lúc này chắc chắn không rửa trôi.'
    with pytest.raises(ValueError):render_operation_answer(p,packet,d)


def test_operation_intent_refuses_unbound_quotes_and_material_leakage():
    from app.services.agronomy.reference_rag import validate_operation_intent
    q='Mai phun nước được không?';value=dict(status='WORK_REQUEST',relation='SINGLE',works=[dict(work='SPRAY',quote='phun nước',material='water')],dependencies=[])
    validate_operation_intent(q,value)
    value['works'][0]['material']='NOT_APPLICABLE'
    with pytest.raises(ValueError,match='MATERIAL_SCOPE'):validate_operation_intent(q,value)
    value['works'][0].update(material='water',quote='bón phân')
    with pytest.raises(ValueError,match='QUOTE_NOT_QUESTION'):validate_operation_intent(q,value)


def test_operation_round_two_pass_transport_without_network(monkeypatch):
    import tempfile
    from pipelines import development_evaluation as evaluator
    from app.services.llm import gemini
    from app.core.config import Settings
    from app.services.agronomy.reference_rag import OperationIntent,OperationAnswer
    requests=[]
    by_question={prepared(case)['context']['question']:operation_fixture(case) for case in OPERATION_CASES}
    class Fake:
        def __init__(self):
            self.settings=Settings(_env_file=None,gemini_api_key='synthetic-test',database_url='sqlite://')
            self.attempt_log=[];self.model_used='gemini-3.1-flash-lite'
        async def generate_operation_intent(self,prompt):
            requests.append('intent');self.attempt_log.append(dict(model=self.model_used,attempt=0,status='RESPONDED'))
            question=json.loads(prompt.split('USER JSON:\n',1)[1])['question']
            return OperationIntent.model_validate(by_question[question])
        async def generate_operation_answer(self,prompt):
            requests.append('answers');self.attempt_log.append(dict(model=self.model_used,attempt=0,status='RESPONDED'))
            ctx=json.loads(prompt.split('INPUT:\n',1)[1]);option=ctx['options'][0];fact=option['fact_ids'][0]
            return OperationAnswer.model_validate(dict(work=[dict(operation_id=op['operation_id'],candidate_id=option['candidate_id'],
                proposal=dict(text='Có thể đối chiếu dữ kiện để cân nhắc công việc.',evidence_ids=[fact]),
                reason=dict(text='Phần thông tin đã có chỉ mô tả khoảng hỏi.',evidence_ids=[fact]),fact_ids=[fact]) for op in ctx['operations']],follow_up_question=None))
    monkeypatch.setattr(gemini,'GeminiClient',Fake)
    temporary=ROOT/'.runtime';temporary.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='operation-test-',dir=temporary) as folder:
        folder=Path(folder);frozen=ROOT/'reports/development/20261207_checked_work_generation01/run02';consent=folder/'consent.json'
        consent.write_text(json.dumps(dict(provider='Google Gemini',model='gemini-3.1-flash-lite',max_http_requests=38,
            contexts_manifest_sha256=evaluator.sha(frozen/'manifest.json'),user_confirmation='Synthetic test only',serving_changed=False)),encoding='utf8')
        a=evaluator.operation_answer_round(folder/'intent',frozen,consent,'intent',max_new_calls=19)
        b=evaluator.operation_answer_round(folder/'answers',frozen,consent,'answers',intents=folder/'intent',max_new_calls=19)
        assert a['statuses']=={'INTENT_VALID':19,'UNCHANGED_SOURCE_ONLY_CONTROL':5}
        assert a['new_http_requests']==19 and b['new_http_requests']==19 and b['cumulative_http_requests']==38
        assert b['statuses'].get('UNCHANGED_SOURCE_ONLY_CONTROL')==5
        assert requests==['intent']*19+['answers']*19


def test_unused_slot_decode_does_not_repair_meaningful_spray_material_quotes_or_work():
    from app.services.agronomy.reference_rag import decode_operation_intent
    raw=operation_fixture('spray_and_water/parsed_request');raw['works'][0]['material']='water';before=deepcopy(raw)
    q=prepared('spray_and_water/parsed_request')['context']['question']
    result,proof=decode_operation_intent(q,raw)
    assert result.works[0].material=='NOT_APPLICABLE' and result.works[1].material=='pesticide'
    assert raw==before and proof['discarded']==[dict(index=0,unused_value='water')]
    raw['works'][1]['quote']='phun phân lá'
    with pytest.raises(ValueError,match='QUOTE_NOT_QUESTION'):decode_operation_intent(q,raw)


def test_hypothetical_weather_context_not_added_as_requested_work_or_confirmed_forecast():
    from app.services.agronomy.reference_rag import decode_operation_intent,build_operation_answer_packet
    case='harvest_work/parsed_request';raw=operation_fixture(case)
    raw['dependencies']=[dict(work='WEATHER_PROTECTION',quote='Ngày mai có mưa')];snapshot=deepcopy(raw)
    value,proof=decode_operation_intent(prepared(case)['context']['question'],raw)
    packet=build_operation_answer_packet(prepared(case),value.model_dump(mode='json'))
    assert [o['work'] for o in packet['context']['operations']]==['HARVEST']
    assert proof['context_mentions']==raw['dependencies'] and raw==snapshot
    assert 'Ngày mai có mưa' in packet['context']['question']
    raw['dependencies'][0]['quote']='Có bão lớn'
    with pytest.raises(ValueError,match='CONTEXT_NOT_BOUND'):decode_operation_intent(prepared(case)['context']['question'],raw)


@pytest.mark.parametrize('text,invalid',[
    ('Khơi thông rãnh để thoát nước khi có mưa lớn.',False),
    ('Tránh phun khi gió mạnh hoặc trời sắp mưa.',False),
    ('Tổng mưa chưa thể cho biết mưa lớn hay nhỏ.',False),
    ('Dự báo ngày mai có mưa lớn nên cần hoãn.',True),
    ('Nếu đến lịch bón, vì dự báo mưa rải rác nên hoãn.',True),
    ('Khi cây đủ tuổi, dự báo mưa lớn nên không gieo.',True),
])
def test_weather_category_guard_is_clause_local_not_paragraph_keyword(text,invalid):
    from app.services.agronomy.reference_rag import _unproved_weather_category
    assert _unproved_weather_category(text)==invalid


def test_operation_wire_schema_keeps_single_literal_as_supported_enum():
    from app.services.agronomy.reference_rag import OperationIntent,operation_provider_schema
    full=OperationIntent.model_json_schema();wire=operation_provider_schema(OperationIntent)
    assert full['$defs']['OperationDependency']['properties']['work']['const']=='HARVEST'
    assert wire['$defs']['OperationDependency']['properties']['work']['enum']==['HARVEST']
    assert '"const"' not in json.dumps(wire)
    assert 'maxItems' not in json.dumps(wire) and 'maxItems' in json.dumps(full)


def test_existing_request_bound_interpretation_needs_no_new_parser_or_clock_reuse():
    from app.services.agronomy.reference_rag import operation_intent_from_interpretation
    from app.services.agronomy.canonical_reference import json_digest
    request=ChatRequest(question='Ngày mai tưới hay che nắng cho ngò?',crop='ngo',crop_age_days=13)
    envelope=dict(input_sha256=json_digest(request.model_dump(mode='json')),evidence_quotes=[request.question],
        intent=dict(requested_work=['IRRIGATION','SHADING'],contextual_work=[],decision_goal='COMPARE_ACTIONS',
            work_relation='ALTERNATIVES',material=None,time_target='TOMORROW',outlook_days=None))
    value,proof=operation_intent_from_interpretation(request,envelope)
    assert [w['work'] for w in value['works']]==['IRRIGATION','SHADING'] and value['relation']=='ALTERNATIVES'
    assert proof['extra_provider_calls']==0 and not proof['clocks_or_weather_reused']
    changed=request.model_copy(update={'question':'Ngày mai phun thuốc được không?'})
    with pytest.raises(ValueError,match='different request'):operation_intent_from_interpretation(changed,envelope)


def checked_claims(case):
    from app.services.agronomy.reference_rag import build_operation_claim_plan
    return build_operation_claim_plan(prepared(case),operation_fixture(case),inputs()[0][case]['plan'])


def test_checked_relation_does_not_turn_age_or_rain_comparison_into_action_permission():
    from app.services.agronomy.reference_rag import validate_operation_choice
    plan=checked_claims('actual5-1/native_6h');requested=plan['options'][0]['relations']['work-1']
    assert 'K5' in requested['source_window_information_ids'] and 'K5' not in requested['conditional_guidance_ids']
    choice=dict(operation_id='work-1',candidate_id='option-1',mode='INFORMATION_ONLY',source_ids=['K5'],fact_ids=['N1','A5','R1'])
    result=validate_operation_choice(plan,[choice]);assert not result['action_authorized']
    choice['mode']='CONDITIONAL_GUIDANCE'
    with pytest.raises(ValueError,match='SOURCE_ROLE'):validate_operation_choice(plan,[choice])
    assert all(not c['can_authorize_work'] for c in plan['claims'].values())
    assert all(not c['can_authorize_work'] for c in plan['rainfall_amount_comparisons'])


def test_future_age_guidance_requires_that_candidates_clock_not_requested_age():
    from app.services.agronomy.reference_rag import validate_operation_choice
    plan=checked_claims('actual5-1/native_6h')
    candidate=next(o for o in plan['options'] if 'K5' in o['relations']['work-1']['conditional_guidance_ids'])
    assert candidate['age_start_days']>=17
    choice=dict(operation_id='work-1',candidate_id=candidate['candidate_id'],mode='CONDITIONAL_GUIDANCE',source_ids=['K5'],fact_ids=[candidate['clock_id']])
    assert not validate_operation_choice(plan,[choice])['conditions_verified']
    choice['fact_ids']=['N1']
    with pytest.raises(ValueError,match='FACT_CANDIDATE'):validate_operation_choice(plan,[choice])


def test_checked_choices_retain_label_constraints_and_refuse_free_forecast_claims():
    from app.services.agronomy.reference_rag import validate_operation_choice
    plan=checked_claims('spray_foliar/parsed_request')
    assert plan['claims']['G1']['trigger']['phase']=='WEATHER_SELECTION'
    assert plan['claims']['G2']['trigger']['phase']=='LABEL_DEPENDENCY'
    choice=dict(operation_id='work-1',candidate_id='option-1',mode='CONDITIONAL_GUIDANCE',source_ids=['G1'],fact_ids=['N1','R1'])
    result=validate_operation_choice(plan,[choice]);assert 'G2' in result['retained_source_condition_ids']['work-1']
    choice['text']='Dự báo mưa rải rác nên có thể phun.'
    with pytest.raises(ValueError):validate_operation_choice(plan,[choice])


def test_rain_and_general_reference_facts_cannot_be_a_guidance_source():
    from app.services.agronomy.reference_rag import validate_operation_choice
    plan=checked_claims('CONF-01-rau_muong')
    for id in ['X1','T1']:
        choice=dict(operation_id='work-1',candidate_id='option-1',mode='CONDITIONAL_GUIDANCE',source_ids=[id],fact_ids=['N1',id])
        with pytest.raises(ValueError):validate_operation_choice(plan,[choice])


def test_checked_plan_binds_original_native_plan_and_unknown_spray_cannot_claim_material():
    from app.services.agronomy.reference_rag import build_operation_claim_plan,validate_operation_choice
    case='spray_unspecified/parsed_request';plan=checked_claims(case)
    choice=dict(operation_id='work-1',candidate_id='option-1',mode='INFORMATION_ONLY',source_ids=[],fact_ids=['N1','R1'])
    with pytest.raises(ValueError,match='MATERIAL_REQUIRED'):validate_operation_choice(plan,[choice])
    choice.update(mode='CLARIFY_MATERIAL',fact_ids=['N1','R1']);validate_operation_choice(plan,[choice])
    native=deepcopy(inputs()[0][case]['plan']);native['options'][0]['age_start_days']=999
    with pytest.raises(ValueError,match='NATIVE_PLAN_CHANGED'):build_operation_claim_plan(prepared(case),operation_fixture(case),native)


def test_checked_choice_cannot_drop_available_weather_and_answer_only_age():
    from app.services.agronomy.reference_rag import validate_operation_choice
    plan=checked_claims('actual5-1/native_6h')
    choice=dict(operation_id='work-1',candidate_id='option-1',mode='INFORMATION_ONLY',source_ids=['K5'],fact_ids=['N1','A5'])
    with pytest.raises(ValueError,match='AVAILABLE_WEATHER_DROPPED'):validate_operation_choice(plan,[choice])
    choice['fact_ids'].append('R1');validate_operation_choice(plan,[choice])


def checked_expression_fixture():
    from app.services.agronomy.reference_rag import build_checked_expression_packet
    case='spray_foliar/parsed_request';p=prepared(case);plan=checked_claims(case)
    selection=dict(choices=[dict(operation_id='work-1',candidate_id='option-1',mode='CONDITIONAL_GUIDANCE',
        source_ids=['G1'],fact_ids=['N1','R1','T1','U1'])])
    packet=build_checked_expression_packet(p,plan,selection)
    draft=dict(sections=[dict(operation_id='work-1',
        proposal=dict(text='Nếu đã đến lần phun phân lá, chọn sáng sớm hoặc chiều mát, tránh lúc sắp mưa theo hướng dẫn của sản phẩm.',evidence_ids=['G1']),
        reason=dict(text='Mưa dự báo có thể ảnh hưởng hiệu lực phun; lượng tích lũy chưa cho biết giờ tạnh để chốt giờ phun.',evidence_ids=['G1','R1']))],follow_up_question=None)
    return p,plan,packet,draft


def test_guidance_can_retain_its_label_constraint_but_constraint_alone_is_not_action_source():
    from app.services.agronomy.reference_rag import validate_operation_choice
    plan=checked_claims('spray_foliar/parsed_request')
    choice=dict(operation_id='work-1',candidate_id='option-1',mode='CONDITIONAL_GUIDANCE',
        source_ids=['G1','G2'],fact_ids=['N1','R1'])
    assert validate_operation_choice(plan,[choice])['retained_source_condition_ids']['work-1']==['G1','G2']
    choice['source_ids']=['G2']
    with pytest.raises(ValueError,match='GUIDANCE_SOURCE_REQUIRED'):validate_operation_choice(plan,[choice])


def test_expression_receives_only_validated_selected_claims_not_the_whole_ledger():
    from app.services.agronomy.reference_rag import build_checked_expression_packet
    p,plan,packet,_=checked_expression_fixture();item=packet['selected_operations'][0]
    assert set(item['claims'])=={'G1','G2','N1','R1','T1','U1'}
    assert 'N2' not in item['claims'] and 'H1' not in item['claims']
    assert item['claims']['G2']['source_statement']==plan['claims']['G2']['source_statement']
    selection=dict(choices=deepcopy(packet['checked_selection']['choices']))
    selection['choices'][0]['source_ids']=['T1']
    with pytest.raises(ValueError):build_checked_expression_packet(p,plan,selection)


def test_checked_expression_publishes_selected_weather_source_constraints_and_quotes():
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,draft=checked_expression_fixture()
    result=render_checked_work_expression(p,plan,packet,draft)
    assert '1,57 mm' in result['answer'] and '14 ngày' in result['answer']
    assert result['published_fact_ids']==['N1','R1','T1','U1']
    assert 'G2' in result['checked_selection']['retained_source_condition_ids']['work-1']
    assert '> Chọn thời điểm phun phù hợp' in result['answer'] and 'lienhiephoi.gialai.gov.vn' in result['answer']
    assert not result['action_authorized'] and not result['serving_changed']


def test_expression_allows_supported_numeric_restatement_and_retained_label_constraint():
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,draft=checked_expression_fixture()
    draft['sections'][0]['proposal']['evidence_ids']=['G1','G2']
    draft['sections'][0]['reason']=dict(text='Tổng lượng mưa trong khoảng này là 1,57 mm, chưa xác định giờ tạnh.',evidence_ids=['R1'])
    assert '1,57 mm' in render_checked_work_expression(p,plan,packet,draft)['answer']
    draft['sections'][0]['reason']['text']='Tổng lượng mưa là 98765 mm.'
    with pytest.raises(ValueError,match='UNSUPPORTED_NUMBER'):render_checked_work_expression(p,plan,packet,draft)


def test_proposal_can_explain_selected_weather_but_cannot_replace_guidance_with_numbers():
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,draft=checked_expression_fixture();proposal=draft['sections'][0]['proposal']
    proposal['evidence_ids']=['G1','G2','R1']
    proposal['text']='Nếu đã đến lần phun, tránh lúc sắp mưa theo hướng dẫn; tổng dự báo là 1,57 mm.'
    assert render_checked_work_expression(p,plan,packet,draft)['source_cards']
    proposal['evidence_ids']=['R1']
    with pytest.raises(ValueError,match='ACTION_SOURCE_MISSING'):render_checked_work_expression(p,plan,packet,draft)


def test_label_check_purpose_is_not_a_safety_guarantee_but_application_guarantee_still_fails():
    from app.services.agronomy.reference_rag import build_checked_expression_packet,render_checked_work_expression
    p=prepared('spray_near_harvest/parsed_request');plan=checked_claims('spray_near_harvest/parsed_request')
    selection=dict(choices=[dict(operation_id='work-1',candidate_id='option-1',mode='CONDITIONAL_GUIDANCE',
        source_ids=['G1','G2'],fact_ids=['N1','R1','L1'])])
    packet=build_checked_expression_packet(p,plan,selection)
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Đối chiếu thời gian cách ly trên nhãn với ngày thu hoạch để đảm bảo an toàn; tránh phun khi sắp mưa, gió mạnh hoặc nắng gắt.',evidence_ids=['G1','G2']),
        reason=dict(text='Dự báo có mưa trong khoảng đang xét, nhưng không xác định giờ tạnh.',evidence_ids=['R1']))],follow_up_question=None)
    assert render_checked_work_expression(p,plan,packet,draft)['source_cards']
    draft['sections'][0]['proposal']['text']='Đối chiếu thời gian cách ly. Phun thuốc này đảm bảo an toàn.'
    with pytest.raises(ValueError,match='GUARANTEE'):render_checked_work_expression(p,plan,packet,draft)
    draft['sections'][0]['proposal']['text']='Đối chiếu thời gian cách ly. Làm như vậy để chắc chắn không rửa trôi.'
    with pytest.raises(ValueError,match='GUARANTEE'):render_checked_work_expression(p,plan,packet,draft)


def test_expression_expanded_support_list_still_checks_each_selected_identity():
    from app.services.agronomy.reference_rag import build_checked_expression_packet,render_checked_work_expression
    p=prepared('transplant_work/parsed_request');plan=checked_claims('transplant_work/parsed_request');o=plan['options'][0]
    selection=dict(choices=[dict(operation_id='work-1',candidate_id=o['candidate_id'],mode='CONDITIONAL_GUIDANCE',
        source_ids=['K1'],fact_ids=o['numeric_ids'])])
    packet=build_checked_expression_packet(p,plan,selection)
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(text='Có thể đối chiếu cây con với điều kiện của quy trình trước khi cấy.',evidence_ids=['K1']),
        reason=dict(text='Tuổi và Weather chỉ là những dữ kiện cần đối chiếu, không tự xác nhận cây con đã đủ điều kiện.',evidence_ids=['K1',*o['numeric_ids']]))],follow_up_question=None)
    assert render_checked_work_expression(p,plan,packet,draft)['published_fact_ids']==o['numeric_ids']
    draft['sections'][0]['reason']['evidence_ids'].append('N2')
    with pytest.raises(ValueError,match='UNSELECTED_EVIDENCE'):render_checked_work_expression(p,plan,packet,draft)


def optional_soil_note_fixture():
    from app.services.agronomy.reference_rag import build_checked_expression_packet
    p=prepared('water_work/native_6h');plan=checked_claims('water_work/native_6h')
    packet=build_checked_expression_packet(p,plan,dict(choices=[dict(operation_id='work-1',candidate_id='option-1',
        mode='CONDITIONAL_GUIDANCE',source_ids=['K5'],fact_ids=['N1','R1'])]))
    value=dict(sections=[dict(operation_id='work-1',
        proposal=dict(text='Tránh tưới quá mức hoặc để ruộng đọng nước theo hướng dẫn chăm sóc ngò.',evidence_ids=['K5']),
        reason=dict(text='Có lượng mưa dự báo trong khoảng đang xét; tổng này chưa chỉ ra một giờ tạnh để chọn giờ tưới.',evidence_ids=['R1']),
        soil_note=dict(text='Lưu ý độ ẩm đất khi sử dụng nước tưới; nguồn khuyên tránh tưới quá mức và để ruộng đọng nước.',evidence_ids=['K5']))],follow_up_question=None)
    return p,plan,packet,value


def test_soil_reminder_is_sourced_supplement_not_an_input_or_a_gate():
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,value=optional_soil_note_fixture();before=deepcopy(packet)
    with_note=render_checked_work_expression(p,plan,packet,value)
    value['sections'][0]['soil_note']=None
    plain=render_checked_work_expression(p,plan,packet,value)
    assert with_note['main_answer'].startswith(plain['main_answer'])
    assert '**Lưu ý thêm:**' in with_note['answer'] and with_note['supplementary_soil_notes_published']==1
    assert with_note['checked_selection']==plain['checked_selection']
    assert with_note['published_fact_ids']==plain['published_fact_ids']
    assert with_note['source_cards']==plain['source_cards'] and packet==before
    assert not with_note['omitted_optional_notes'] and not with_note['action_authorized']


@pytest.mark.parametrize('failure',['measurement','blocking','observed_state','forecast_source','unselected_source','new_threshold','guarantee'])
def test_bad_optional_soil_note_is_traced_and_omitted_without_losing_valid_main_answer(failure):
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,value=optional_soil_note_fixture();base=deepcopy(value);base['sections'][0]['soil_note']=None
    plain=render_checked_work_expression(p,plan,packet,base);note=value['sections'][0]['soil_note']
    if failure=='measurement':note['text']='Bạn đo độ ẩm đất rồi gửi kết quả cho tôi được không?'
    if failure=='blocking':note['text']='Chỉ khi xác nhận đất đủ khô mới được tưới.'
    if failure=='observed_state':note['text']='Ngày mai đất sẽ khô nên tưới thêm.'
    if failure=='forecast_source':note['evidence_ids']=['R1']
    if failure=='unselected_source':note['evidence_ids']=['K1']
    if failure=='new_threshold':note['text']='Cần giữ độ ẩm đất ở 62%.'
    if failure=='guarantee':note['text']='Lưu ý đất, tưới cách này chắc chắn không rửa trôi.'
    out=render_checked_work_expression(p,plan,packet,value)
    assert out['main_answer']==plain['main_answer']
    assert out['supplementary_soil_notes_published']==0 and len(out['omitted_optional_notes'])==1
    assert out['generated']['sections'][0]['soil_note']==note  # original remains auditable


def test_spray_weather_guidance_does_not_justify_an_unrelated_soil_reminder():
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,value=checked_expression_fixture()
    value['sections'][0]['soil_note']=dict(text='Lưu ý độ ẩm đất để cân nhắc nước tưới.',evidence_ids=['G1'])
    out=render_checked_work_expression(p,plan,packet,value)
    assert out['supplementary_soil_notes_published']==0
    assert out['omitted_optional_notes'][0]['reason']=='SOIL_NOTE_SOURCE_TOPIC_MISSING'


@pytest.mark.parametrize('failure',['unselected_source','other_candidate','weather_dropped','new_number','distribution','soil','changed_selection'])
def test_checked_expression_rejects_changed_relations_before_publication(failure):
    from app.services.agronomy.reference_rag import render_checked_work_expression
    p,plan,packet,draft=checked_expression_fixture();section=draft['sections'][0]
    if failure=='unselected_source':section['proposal']['evidence_ids']=['T1']
    if failure=='other_candidate':section['reason']['evidence_ids']=['N2']
    if failure=='weather_dropped':section['reason']['evidence_ids']=['G1']
    if failure=='new_number':section['proposal']['text']='Bạn có thể phun lúc 8 giờ.'
    if failure=='distribution':section['reason']['text']='Ngày mai mưa rải rác nên phun được.'
    if failure=='soil':section['proposal']['text']='Nếu đất khô thì phun.'
    if failure=='changed_selection':packet['checked_selection']['choices'][0]['candidate_id']='option-2'
    with pytest.raises(ValueError):render_checked_work_expression(p,plan,packet,draft)


def test_information_mode_cannot_publish_permission_and_source_age_is_not_all_work_ban():
    from app.services.agronomy.reference_rag import build_checked_expression_packet,render_checked_work_expression
    case='actual5-1/native_6h';p=prepared(case);plan=checked_claims(case)
    selection=dict(choices=[dict(operation_id='work-1',candidate_id='option-1',mode='INFORMATION_ONLY',
        source_ids=['K5'],fact_ids=['N1','R1','A5'])])
    packet=build_checked_expression_packet(p,plan,selection)
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(text='Bạn nên hoãn mọi lần bón.',evidence_ids=['K5']),
        reason=dict(text='Dự báo có tổng mưa trong khoảng này.',evidence_ids=['R1']))],follow_up_question=None)
    with pytest.raises(ValueError,match='INFORMATION_NOT_ACTION'):render_checked_work_expression(p,plan,packet,draft)
    draft['sections'][0]['proposal']['text']='Mốc của nguồn là lần bón cụ thể, không phải kết luận cho mọi lần bón.'
    assert '17–20' in render_checked_work_expression(p,plan,packet,draft)['answer']


@pytest.mark.parametrize('text,blocked',[
    ('Bạn hãy kiểm tra thực tế cây con.',False),
    ('Bạn có thể đối chiếu ngày gieo với mốc trong nguồn.',False),
    ('Bạn nên xem lại nhật ký chăm sóc.',False),
    ('Bạn hãy cấy xà lách vào ngày mai.',True),
    ('Bạn có thể phun nước lên lá.',True),
    ('Bạn nên hoãn mọi lần bón.',True),
    ('Hãy kiểm tra cây rồi cấy.',True),
    ('Bạn có thể kiểm tra nhãn và tiến hành phun.',True),
    ('Bạn hãy đối chiếu lịch, sau đó thực hiện bón phân.',True),
    ('Hãy kiểm tra cây. Bạn có thể tưới ngay.',True),
])
def test_information_observation_is_distinct_from_application_permission(text,blocked):
    from app.services.agronomy.reference_rag import _information_action_permission
    assert _information_action_permission(text) is blocked


def test_information_transplant_observation_keeps_source_clock_without_authorizing_transplant():
    from app.services.agronomy.reference_rag import build_checked_expression_packet,render_checked_work_expression
    case='transplant_work/parsed_request';p=prepared(case);plan=checked_claims(case)
    packet=build_checked_expression_packet(p,plan,dict(choices=[dict(operation_id='work-1',candidate_id='option-1',
        mode='INFORMATION_ONLY',source_ids=['K1'],fact_ids=['N1','R1','A1'])]))
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(text='Bạn hãy kiểm tra thực tế cây con.',evidence_ids=['K1']),
        reason=dict(text='Mốc tuổi trong tài liệu cần đối chiếu với tình trạng cây, dự báo là tổng mưa trong khoảng.',evidence_ids=['A1','R1']))],follow_up_question=None)
    result=render_checked_work_expression(p,plan,packet,draft)
    assert result['action_authorized'] is False and result['generated']==draft|{'sections':[draft['sections'][0]|{'soil_note':None}]}
    draft['sections'][0]['proposal']['text']='Bạn hãy kiểm tra cây rồi cấy.'
    with pytest.raises(ValueError,match='INFORMATION_NOT_ACTION'):render_checked_work_expression(p,plan,packet,draft)


@pytest.mark.parametrize('case',[c for c in OPERATION_CASES if c not in {
    'actual5-1/native_6h','drainage_work/parsed_request','sowing_outlook/parsed_request'}])
@pytest.mark.parametrize('revision',['v1','v2'])
def test_role_projection_preserves_source_and_statistic_scope_without_input_imperatives(case,revision):
    from app.services.agronomy.reference_rag import build_checked_expression_packet,role_checked_expression_view
    selections={r['case_id']:r['output'] for r in rows(ROOT/'reports/development/20261207_checked_expression01/selection_admission01/answers.jsonl') if r['status']=='SELECTION_VALID'}
    p=prepared(case);plan=checked_claims(case);packet=build_checked_expression_packet(p,plan,selections[case]);before=deepcopy(packet)
    view=role_checked_expression_view(packet,plan,revision=revision)
    assert packet==before and view['canonical_packet_sha256']==packet['packet_sha256']
    for old,new in zip(packet['selected_operations'],view['selected_operations']):
        assert old['choice']==new['choice'] and new['soil_input_required'] is False and new['observed_soil_state'] is None
        assert set(new['proposal_guidance_ids'])<=set(new['source_prose_ids'])
        for source in new['source_references']:
            original=old['claims'][source['id']]
            assert source['source_statement']==original['source_statement']
            if revision=='v1':assert source['unobserved_source_conditions']==original['conditions']
            else:
                assert 'unobserved_source_conditions' not in source
                assert source['unobserved_condition_count']==len(original['conditions'])
                assert source['condition_publication_owner']=='SERVER_EXACT_SOURCE_CARD'
            assert source['not_user_input_requirements'] and not source['conditions_verified']
            assert 'action' not in source and 'source_card' not in source
        for fact in new['weather_and_comparisons']:
            assert fact['text']==old['claims'][fact['id']]['text']
            assert fact['statistic_scope']==old['claims'][fact['id']]['kind']
            assert fact['prose_owner']=='SERVER_VERBATIM' and not fact['can_authorize_work']


def role_draft(value):
    return dict(sections=[dict(operation_id=s['operation_id'],proposal=deepcopy(s['proposal']),
        source_explanation=None,soil_note=deepcopy(s.get('soil_note'))) for s in value['sections']],
        follow_up_question=value.get('follow_up_question'))


def test_role_publication_keeps_exact_weather_and_optional_source_note_after_primary():
    from app.services.agronomy.reference_rag import render_role_checked_expression
    p,plan,packet,value=optional_soil_note_fixture();raw=role_draft(value);before=deepcopy(raw)
    result=render_role_checked_expression(p,plan,packet,raw)
    assert raw==before and result['generated']==raw
    assert result['main_answer'].startswith(raw['sections'][0]['proposal']['text'])
    assert result['supplementary_soil_notes_published']==1
    assert result['main_answer'].index('**Lưu ý thêm:**')>result['main_answer'].index('1,57 mm')
    entries={e['id']:e for e in p['context']['evidence']}
    assert all(entries[id]['text'] in result['main_answer'] for id in result['published_fact_ids'])
    assert result['weather_prose_owner']=='SERVER_VERBATIM' and not result['action_authorized']
    assert result['source_cards'] and all(c['read_url'] for c in result['source_cards'])


@pytest.mark.parametrize('failure',['free_weather_field','numeric_weather_as_source','forecast_paraphrase','soil_gate','other_work','unselected_source','guarantee'])
def test_role_prose_cannot_reintroduce_weather_inference_or_soil_gate(failure):
    from app.services.agronomy.reference_rag import render_role_checked_expression
    p,plan,packet,value=checked_expression_fixture();raw=role_draft(value);s=raw['sections'][0]
    if failure=='free_weather_field':s['reason']=dict(text='Mưa rải rác.',evidence_ids=['R1'])
    if failure=='numeric_weather_as_source':s['proposal']['evidence_ids']=['R1']
    if failure=='forecast_paraphrase':s['source_explanation']=dict(text='Dự báo mưa trong ngày nên phun được.',evidence_ids=['G1'])
    if failure=='soil_gate':s['proposal']['text']='Bạn kiểm tra độ ẩm đất trước khi phun.'
    if failure=='other_work':s['operation_id']='work-2'
    if failure=='unselected_source':s['proposal']['evidence_ids']=['K999']
    if failure=='guarantee':s['proposal']['text']='Phun như vậy chắc chắn không rửa trôi.'
    with pytest.raises(ValueError):render_role_checked_expression(p,plan,packet,raw)


def test_role_material_clarification_without_action_source_is_not_fabricated_guidance():
    from app.services.agronomy.reference_rag import build_checked_expression_packet,render_role_checked_expression
    case='spray_unspecified/parsed_request';p=prepared(case);plan=checked_claims(case)
    packet=build_checked_expression_packet(p,plan,dict(choices=[dict(operation_id='work-1',candidate_id='option-1',
        mode='CLARIFY_MATERIAL',source_ids=[],fact_ids=['N1','R1'])]))
    raw=dict(sections=[dict(operation_id='work-1',proposal=dict(text='Cần phân biệt vật tư phun để đối chiếu hướng dẫn phù hợp.',evidence_ids=['N1']),
        source_explanation=None,soil_note=None)],follow_up_question='Bạn định phun nước, phân lá hay thuốc?')
    result=render_role_checked_expression(p,plan,packet,raw)
    assert result['source_cards']==[] and '1,57 mm' in result['answer']
    raw['sections'][0]['proposal']['text']='Dự báo có mưa nên phun được.'
    with pytest.raises(ValueError,match='WEATHER_PROSE_FORBIDDEN'):render_role_checked_expression(p,plan,packet,raw)
    raw['sections'][0]['proposal']['text']='Bạn định dùng thuốc hay bón phân cho cây?'
    raw['follow_up_question']='Bạn định dùng thuốc gì?'
    original=deepcopy(raw)
    published=render_role_checked_expression(p,plan,packet,raw,view_revision='v2')
    assert published['server_material_clarification_operations']==['work-1']
    assert all(option in published['main_answer'] for option in ['phun nước','phân bón lá','thuốc bảo vệ thực vật'])
    assert raw['sections'][0]['proposal']['text'] not in published['main_answer']
    assert raw['follow_up_question'] not in published['main_answer']
    assert published['generated']==original and raw==original
    assert '1,57 mm' in published['main_answer'] and published['action_authorized'] is False


@pytest.mark.parametrize('text,assertion',[
    ('Điều kiện thời tiết như mưa hoặc nắng gắt ảnh hưởng đến hiệu quả phun thuốc.',False),
    ('Hướng dẫn chọn điều kiện thời tiết phù hợp và giữ thời gian cách ly.',False),
    ('Tránh phun khi có dự báo sắp mưa.',False),
    ('Dự báo có mưa nên phun được.',True),
    ('Thời tiết có mưa trong khoảng hỏi.',True),
    ('Ngày mai nắng nên phải tăng tưới.',True),
    ('Độ ẩm không khí duy trì cao nên đất đã ướt.',True),
    ('Tránh phun khi sắp mưa, dự báo có mưa nên hoãn cả ngày.',True),
    ('Việc tưới không chỉ dựa vào dự báo thời tiết.',False),
    ('Không chỉ dựa vào quan sát; dự báo có mưa nên hoãn cả ngày.',True),
])
def test_role_guard_distinguishes_source_weather_mention_from_actual_forecast(text,assertion):
    from app.services.agronomy.reference_rag import _source_prose_asserts_forecast
    assert _source_prose_asserts_forecast(text) is assertion


@pytest.mark.parametrize('text,is_soil',[
    ('Bạn đã kiểm tra độ ẩm đất chưa?',True),
    ('Bạn có muốn điều chỉnh lịch theo độ ẩm thực tế tại ruộng không?',True),
    ('Xác nhận ẩm độ trên luống.',True),
    ('Lưu ý độ ẩm không khí ở ruộng.',False),
    ('Đối chiếu ngày bón và nhãn sản phẩm.',False),
])
def test_implicit_soil_request_is_not_confused_with_air_rh(text,is_soil):
    from app.services.agronomy.reference_rag import _mentions_soil_input
    assert _mentions_soil_input(text) is is_soil


def test_role_v2_publishes_mandatory_constraint_and_keeps_observation_annotations_server_side():
    from app.services.agronomy.reference_rag import build_checked_expression_packet,render_role_checked_expression,role_checked_expression_view
    case='actual5-2/native_6h';p=prepared(case);plan=checked_claims(case)
    choices=next(r['output'] for r in rows(ROOT/'reports/development/20261207_checked_expression01/selection_admission01/answers.jsonl') if r['case_id']==case)
    packet=build_checked_expression_packet(p,plan,choices)
    raw=dict(sections=[dict(operation_id='work-1',proposal=dict(text='Mốc bón trong nguồn gắn với số lá thật và lần bón trước.',evidence_ids=['K1','K2','K3']),source_explanation=None,soil_note=None)],follow_up_question=None)
    result=render_role_checked_expression(p,plan,packet,raw,view_revision='v2')
    constraint=packet['selected_operations'][0]['claims']['K4']['source_statement']
    assert constraint in result['main_answer'] and any(s.startswith(constraint) for s in result['server_published_constraints'])
    assert result['generated']==raw and not result['action_authorized']
    assert any(c['quote']==constraint for c in result['source_cards'])
    assert role_checked_expression_view(packet,plan,revision='v2')['selected_operations'][0]['question_context_prose_ids']==['N1']


def test_role_v2_rejects_implicit_soil_followup_while_preserving_nonblocking_note():
    from app.services.agronomy.reference_rag import render_role_checked_expression
    p,plan,packet,old=optional_soil_note_fixture();raw=role_draft(old)
    assert render_role_checked_expression(p,plan,packet,raw,view_revision='v2')['supplementary_soil_notes_published']==1
    raw['follow_up_question']='Bạn có muốn điều chỉnh lịch theo độ ẩm thực tế tại ruộng không?'
    with pytest.raises(ValueError,match='INVALID_FOLLOW_UP'):render_role_checked_expression(p,plan,packet,raw,view_revision='v2')


@pytest.mark.parametrize('question,unbound',[
    ('Bạn đã bón thúc 1 chưa?',False),
    ('Bạn đã bón thúc 999 chưa?',True),
    ('Bạn tưới 1 lít được không?',True),
])
def test_followup_feeding_ordinal_needs_source_and_does_not_allow_dose(question,unbound):
    from app.services.agronomy.reference_rag import build_checked_expression_packet,_unbound_followup_numbers
    case='actual5-2/native_6h';p=prepared(case);plan=checked_claims(case)
    choices=next(r['output'] for r in rows(ROOT/'reports/development/20261207_checked_expression01/selection_admission01/answers.jsonl') if r['case_id']==case)
    packet=build_checked_expression_packet(p,plan,choices)
    assert _unbound_followup_numbers(question,{x['operation']['operation_id']:x for x in packet['selected_operations']}) is unbound


def test_label_safety_obligation_is_not_a_claim_that_application_guarantees_safety():
    from app.services.agronomy.reference_rag import render_role_checked_expression
    p,plan,packet,value=checked_expression_fixture();raw=role_draft(value)
    raw['sections'][0]['source_explanation']=dict(text='Cần đảm bảo an toàn thực phẩm theo thời gian cách ly trên nhãn.',evidence_ids=['G2'])
    assert render_role_checked_expression(p,plan,packet,raw)['source_cards']
    raw['sections'][0]['source_explanation']['text']='Đã đối chiếu thời gian cách ly trên nhãn. Phun thuốc này đảm bảo an toàn.'
    with pytest.raises(ValueError,match='UNSUPPORTED_GUARANTEE'):render_role_checked_expression(p,plan,packet,raw)


@pytest.mark.parametrize('role_view',['role-separated','role-separated-v2'])
def test_checked_two_phase_executor_never_expresses_a_rejected_selection(monkeypatch,role_view):
    import tempfile
    from pipelines import development_evaluation as evaluator
    from app.services.llm import gemini
    from app.core.config import Settings
    from app.services.agronomy.reference_rag import CheckedOperationSelection,CheckedWorkExpression
    calls=[]
    class Fake:
        def __init__(self):
            self.settings=Settings(_env_file=None,gemini_api_key='synthetic-test',database_url='sqlite://')
            self.attempt_log=[];self.model_used='gemini-3.1-flash-lite'
        async def select_checked_operations(self,prompt,*,provider_schema=None):
            calls.append('selection');self.attempt_log.append(dict(model=self.model_used,attempt=0,status='RESPONDED'))
            if len(calls)==1:
                # Provider returned schema-invalid JSON: persist it even when
                # local Pydantic validation raises in the transport wrapper.
                self.raw_work_plan_output=json.dumps(dict(choices=[]))
                raise ValueError('synthetic local schema rejection')
            plan=json.loads(prompt.split('INPUT:\n',1)[1])['plan'];option=plan['options'][0];choices=[]
            for op in plan['operations']:
                relation=option['relations'][op['operation_id']];ids=relation['conditional_guidance_ids'][:1]
                mode=relation['required_mode'] or ('CONDITIONAL_GUIDANCE' if ids else 'INFORMATION_ONLY')
                facts=list(dict.fromkeys([option['clock_id'],*option['weather_fact_ids'][:1]]))
                choices.append(dict(operation_id=op['operation_id'],candidate_id=option['candidate_id'],mode=mode,source_ids=ids,fact_ids=facts))
            return CheckedOperationSelection(choices=choices)
        async def express_checked_operations(self,prompt):
            calls.append('expression');self.attempt_log.append(dict(model=self.model_used,attempt=0,status='RESPONDED'))
            packet=json.loads(prompt.split('INPUT:\n',1)[1]);sections=[]
            for item in packet['selected_operations']:
                reason='Các dữ kiện thời tiết chỉ mô tả khoảng được hỏi.'
                reason_ids=(item['weather_fact_ids'] or item['reason_evidence_ids'])[:1]
                if any('cách ly' in str(c.get('action','')) for c in item['claims'].values()):
                    reason+=' Trước khi phun cần đối chiếu thời gian cách ly trên nhãn.'
                    reason_ids+=['G2']
                sections.append(dict(operation_id=item['operation']['operation_id'],
                    proposal=dict(text='Thông tin nguồn cần được đối chiếu đúng công việc.',evidence_ids=item['proposal_source_ids'][:1]),
                    reason=dict(text=reason,evidence_ids=reason_ids)))
            follow='Bạn định phun nước, phân lá hay thuốc?' if any(x['choice']['mode']=='CLARIFY_MATERIAL' for x in packet['selected_operations']) else None
            return CheckedWorkExpression(sections=sections,follow_up_question=follow)
        async def express_role_checked_operations(self,prompt):
            from app.services.agronomy.reference_rag import RoleCheckedWorkExpression
            calls.append('role-expression');self.attempt_log.append(dict(model=self.model_used,attempt=0,status='RESPONDED'))
            view=json.loads(prompt.split('INPUT:\n',1)[1]);sections=[]
            for item in view['selected_operations']:
                ids=(item['choice']['source_ids'] or item['source_prose_ids'] or item['question_context_prose_ids'])[:1]
                text='Thông tin nguồn cần được đối chiếu đúng công việc.'
                if any(s['id']=='G2' and 'cách ly' in s['source_statement'] for s in item['source_references']):
                    text+=' Đối chiếu thời gian cách ly trên nhãn.';ids=list(dict.fromkeys([*ids,'G2']))
                sections.append(dict(operation_id=item['operation']['operation_id'],proposal=dict(text=text,evidence_ids=ids),
                    source_explanation=None,soil_note=None))
            follow='Bạn định phun nước, phân lá hay thuốc?' if any(x['choice']['mode']=='CLARIFY_MATERIAL' for x in view['selected_operations']) else None
            return RoleCheckedWorkExpression(sections=sections,follow_up_question=follow)
    monkeypatch.setattr(gemini,'GeminiClient',Fake)
    temporary=ROOT/'.runtime';temporary.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='checked-expression-test-',dir=temporary) as folder:
        folder=Path(folder);contexts=ROOT/'reports/development/20261207_checked_work_generation01/run02'
        plans=ROOT/'reports/development/20261207_checked_propositions01/run03';consent=folder/'consent.json'
        evaluator.write(consent,dict(provider='Google Gemini',model='gemini-3.1-flash-lite',max_http_requests=38,
            contexts_manifest_sha256=evaluator.sha(contexts/'manifest.json'),plans_manifest_sha256=evaluator.sha(plans/'manifest.json'),
            user_confirmation='Synthetic test only',serving_changed=False))
        evaluator.checked_expression_prepare(folder/'prepare1',contexts,plans,consent,part='selection')
        a=evaluator.checked_expression_run(folder/'select',folder/'prepare1',consent)
        first=evaluator.json_rows(folder/'select/answers.jsonl')[0]
        assert first['status']=='LOCAL_SCHEMA_REJECTED' and first['output']==dict(choices=[])
        evaluator.checked_expression_prepare(folder/'resume_payloads',contexts,plans,consent,part='selection',selection=folder/'select')
        resume=evaluator.checked_expression_run(folder/'resume',folder/'resume_payloads',consent)
        assert resume['http_requests']==0 and resume['cumulative_http_requests']==19
        evaluator.checked_expression_prepare(folder/'prepare2',contexts,plans,consent,part='expression',selection=folder/'select')
        b=evaluator.checked_expression_run(folder/'express',folder/'prepare2',consent)
        assert a['http_requests']==19 and a['statuses']['SELECTION_VALID']==18
        assert b['http_requests']==18 and b['cumulative_http_requests']==37
        assert b['statuses']=={'NO_VALID_SELECTION':1,'ADMITTED':18,'UNCHANGED_SOURCE_ONLY_CONTROL':5}
        assert calls==['selection']*19+['expression']*18
        # A new expression experiment reuses sealed choices, never the closed
        # experiment's request budget or its selection dispatches.
        fresh=folder/'fresh_consent.json';approval=evaluator.read(consent)
        approval.update(max_http_requests=18,previous_consent_sha256=evaluator.sha(consent),
            reuse_selection_for_new_expression_round=True,reused_selection_manifest_sha256=evaluator.sha(folder/'select/manifest.json'))
        evaluator.write(fresh,approval)
        prepared=evaluator.checked_expression_prepare(folder/'fresh_payloads',contexts,plans,fresh,
            part='expression',selection=folder/'select')
        protocol=evaluator.read(folder/'fresh_payloads/protocol.json')
        assert prepared['ready']==18 and protocol['prior_calls']==0 and protocol['historical_reused_selection_calls']==19
        approval['reused_selection_manifest_sha256']='mismatch';evaluator.write(folder/'bad_consent.json',approval)
        with pytest.raises(ValueError,match='scope mismatch'):
            evaluator.checked_expression_prepare(folder/'bad_payloads',contexts,plans,folder/'bad_consent.json',
                part='expression',selection=folder/'select')
        # A later round can use sections-schema drafts as its baseline. Keep
        # their actual provenance rather than labelling every baseline as the
        # oldest experiment, and do not lose their prose in the preview.
        baseline=folder/'prior_audit';baseline.mkdir()
        previous=evaluator.json_rows(folder/'express/answers.jsonl')
        (baseline/'paired_drafts.jsonl').write_text('\n'.join(json.dumps(dict(
            case_id=r['case_id'],after_raw_output=r.get('output'),model=r.get('model')),ensure_ascii=False) for r in previous)+'\n',encoding='utf8')
        evaluator.seal_output(baseline,{})
        audit=evaluator.checked_expression_audit(folder/'audit',folder/'express',folder/'prepare2',baseline)
        pairs=evaluator.json_rows(folder/'audit/paired_drafts.jsonl')
        assert audit['same_model_raw_pairs']==18
        assert all(p['before_origin'].endswith('/prior_audit/paired_drafts.jsonl#after_raw_output') for p in pairs)
        assert [p['before_raw_output'] for p in pairs]==[r.get('output') for r in previous]
        assert 'Thông tin nguồn cần được đối chiếu đúng công việc.' in (folder/'audit/ACTUAL_ANSWERS.md').read_text(encoding='utf8')
        role_approval=evaluator.read(fresh);role_approval['expression_view']=role_view
        evaluator.write(folder/'role_consent.json',role_approval)
        evaluator.checked_expression_prepare(folder/'role_payloads',contexts,plans,folder/'role_consent.json',
            part='expression',selection=folder/'select',expression_view=role_view)
        result=evaluator.checked_expression_run(folder/'role_run',folder/'role_payloads',folder/'role_consent.json')
        assert result['http_requests']==18 and result['statuses']==b['statuses']
        admitted=[r for r in evaluator.json_rows(folder/'role_run/answers.jsonl') if r['status']=='ADMITTED']
        assert all(r['rendered']['weather_prose_owner']=='SERVER_VERBATIM' for r in admitted)
        cached=evaluator.checked_expression_revalidate(folder/'role_cache',folder/'role_run',folder/'role_payloads')
        assert cached['new_http_requests']==0 and cached['status_changes']==[]


def test_compact_selection_keeps_content_and_relations_without_competing_database_ids():
    from app.services.agronomy.reference_rag import checked_selection_view,checked_selection_provider_schema
    plan=checked_claims('spray_pesticide/native_6h');before=deepcopy(plan)
    view=checked_selection_view('Ngày mai phun thuốc được không?',plan)
    assert view['options']==plan['options'] and view['operations']==plan['operations']
    for id,c in plan['claims'].items():
        if 'source_statement' in c:
            assert view['claims'][id]['source_statement']==c['source_statement']
            assert view['claims'][id]['conditions']==c['conditions']
        else:assert view['claims'][id]['text']==c['text']
    assert 'reviewed-source-' not in json.dumps(view) and 'source_card' not in json.dumps(view)
    props=checked_selection_provider_schema(plan)['$defs']['CheckedOperationChoice']['properties']
    assert 'G1' in props['source_ids']['items']['enum'] and 'R1' not in props['source_ids']['items']['enum']
    assert 'N1' in props['fact_ids']['items']['enum'] and 'G1' not in props['fact_ids']['items']['enum']
    assert plan==before


@pytest.mark.parametrize('case',list(OPERATION_CASES))
def test_compact_view_accepts_all_frozen_source_scope_types(case):
    from app.services.agronomy.reference_rag import checked_selection_view,checked_selection_provider_schema
    plan=checked_claims(case);view=checked_selection_view(prepared(case)['context']['question'],plan)
    assert set(view['claims'])==set(plan['claims'])
    assert checked_selection_provider_schema(plan)['type']=='object'
def rows(p):return [json.loads(l) for l in Path(p).read_text(encoding='utf8').splitlines()]


@lru_cache
def inputs():
    plans={r['case_id']:r for r in rows(ROOT/'reports/development/20261207_native_work_candidates01/run01/candidates.jsonl')}
    contexts={r['case_id']:r['context'] for r in rows(ROOT/'reports/development/20261207_growth_source_binding01/run02/paired_contexts.jsonl')}
    overlays={r['case_id']:r['overlay'] for r in rows(ROOT/'reports/development/20261207_work_evidence_completion01/run01/enriched_contexts.jsonl')}
    profiles=rows(ROOT/'reports/development/20261207_growth_source_binding01/run02/profiles.jsonl')
    raw={}
    for part in ['core_after01','secondary_after01']:
        folder=ROOT/'reports/development/20261206_work_answer_results01'/part
        for r in rows(folder/'answers.jsonl'):
            if r['variant']=='primary_hybrid_generation':raw[r['case_id']]=json.loads(gzip.decompress((folder/r['raw_http_path']).read_bytes()))
    return plans,contexts,overlays,profiles,raw


def prepared(key):
    plans,ctx,overlays,profiles,_=inputs();p=plans[key]['plan']
    return assemble_checked_work_context(ctx[key],overlays[key],p,plan_sha256=digest(p),profiles=profiles)


def response(key):return ChatResponse.model_validate(inputs()[-1][key])
def draft(text='{{R1}}',ids=('R1',),follow=None):
    return dict(paragraphs=[dict(text=text,supports=[dict(evidence_id=id) for id in ids])],follow_up_question=follow)


def planned_foliar():
    return dict(work=[dict(task=task,candidate_id='option-1',status=status,
        proposal=dict(text='Nếu đã đến lịch bón, có thể chọn buổi sáng sớm hoặc chiều mát để phun phân lá.' if task=='SPRAY' else
            'Có thể đối chiếu dự báo để cân nhắc thời điểm bón; phần dự báo này chưa xác nhận đã đến lịch bón.',
            supports=[dict(evidence_id=id)]),
        reasons=[dict(text='Nguồn khuyên tránh nắng to và lúc sắp mưa vì có thể cháy lá hoặc giảm hiệu lực.' if task=='SPRAY' else
            'Các khoảng đang xét có mưa dự báo nên thời tiết cần được tính đến khi bố trí công việc.',
            supports=[dict(evidence_id=id)])],fact_ids=['R1'])
        for task,status,id in [('FERTILIZATION','WEATHER_DISCUSSION','R1'),('SPRAY','SOURCE_CONDITIONAL','G1')]],follow_up_question=None)


def test_role_projection_preserves_24_ledgers_and_all_fact_blocks_without_old_contract():
    before=deepcopy(inputs());work=0
    for key in inputs()[0]:
        p=prepared(key);snapshot=deepcopy(p);packet=build_work_answer_packet(p)
        if p['source_only_unchanged']:
            assert packet['context']==p['context'];continue
        work+=1;ctx=packet['context']
        assert 'work_answer_contract' not in ctx and 'checked_work_contract' not in ctx
        assert {f['id'] for f in ctx['fact_blocks']}==set(p['context']['checked_work_contract']['token_ids'])
        assert all(f['text']==next(e['text'] for e in p['context']['evidence'] if e['id']==f['id']) for f in ctx['fact_blocks'])
        assert packet['ledger_sha256']==digest(p['context']) and packet['sources_sha256']==digest(p['sources'])
        assert not packet['serving_changed'] and p==snapshot
    assert work==19 and inputs()==before


def test_fertilizer_mismatch_is_comparison_not_proposal_and_unknown_conditions_still_inform():
    ctx=build_work_answer_packet(prepared('actual5-1/native_6h'))['context']
    lanes=ctx['options'][0]['evidence_use']['FERTILIZATION']
    assert 'K5' in lanes['comparison'] and 'K5' not in lanes['guidance']+lanes['conditional']
    assert set(lanes['conditional'])=={'K1','K2','K3'} and 'K4' in lanes['constraint']
    assert any('K5' in o['evidence_use']['FERTILIZATION']['conditional']+o['evidence_use']['FERTILIZATION']['guidance'] for o in ctx['options'][1:])


def test_material_and_task_projection_do_not_cross_foliar_pesticide_or_water():
    foliar=build_work_answer_packet(prepared('spray_foliar/parsed_request'))['context']
    lanes=foliar['options'][0]['evidence_use']
    assert lanes['SPRAY']['guidance']==['G1'] and lanes['SPRAY']['constraint']==['G2']
    assert not lanes['FERTILIZATION']['guidance'] and not lanes['FERTILIZATION']['conditional']
    water=build_work_answer_packet(prepared('spray_water/parsed_request'))['context']
    assert not water['evidence']
    pesticides=build_work_answer_packet(prepared('spray_pesticide/native_6h'))
    assert all(a['allowed_use'] in {'context','audit_only'} for a in pesticides['selection_audit'] if a['source_role']=='MONITORING_NOT_APPLICATION')
    assert pesticides['context']['options'][0]['evidence_use']['PEST']['context']


def test_exact_source_excerpt_with_physical_page_and_read_more_link():
    p=prepared('actual5-1/native_6h');entry=next(e for e in p['context']['evidence'] if e['id']=='K5')
    card=work_source_cards(p['context'],p['sources'],['K5'])[0]
    assert card['quote']==json.loads(entry['text'])['source_statement']
    assert card['quote']=='Lần 2: Từ 17 – 20 ngày sau gieo.' and card['fact_id']==p['sources'][entry['citation']-1]['chunk_id']
    md=source_cards_markdown([card]);assert '> '+card['quote'] in md and 'hungyen.gov.vn' not in md # K5 is another document
    assert card['source_url'] in md and card['page_or_section'] in md
    pdf=work_source_cards(p['context'],p['sources'],['K1'])[0]
    assert pdf['read_url'].endswith('#page=420') and '420' in source_cards_markdown([pdf])


def test_numeric_reference_excerpt_uses_exact_bound_page_and_never_other_page_in_pdf():
    for case in ['CONF-01-cai_xanh','CONF-01-xa_lach']:
        p=prepared(case);x=next(e for e in p['context']['evidence'] if e['id']=='X1')
        card=work_source_cards(p['context'],p['sources'],['X1'])[0]
        assert card['fact_id']==p['sources'][x['citation']-1]['chunk_id']
        assert card['quote'] and card['source_url']
        if case.endswith('cai_xanh'):assert '210' in card['page_or_section'] and '420' not in card['page_or_section']


def test_all_23_comparison_quotes_match_original_packet_not_just_document_title():
    n=0
    for case,planrow in inputs()[0].items():
        p=prepared(case)
        packets={i['packet']['packet_sha256']:i['packet'] for i in planrow['plan'].get('comparison_packets',[])}
        for e in p['context']['evidence']:
            if not e['id'].startswith('X'):continue
            card=work_source_cards(p['context'],p['sources'],[e['id']])[0]
            original=packets[e['checked_proof']['packet_sha256']]['source']
            assert card['quote']==original['quote'] and card['document_id']==original['source_version_id']
            assert card['page_or_section']==original['locator'];n+=1
    assert n==23


def test_planned_answer_separates_prose_numbers_and_publishes_exact_source_excerpt():
    p=prepared('spray_foliar/parsed_request');before=deepcopy(p);packet=build_work_answer_packet(p)
    result=render_planned_work_answer(p,packet,planned_foliar(),weather_href='saved-weather.json')
    assert 'buổi sáng sớm' in result['main_answer'] and '1,57 mm' in result['main_answer']
    assert 'Trích tài liệu' in result['answer'] and '> Chọn thời điểm phun phù hợp' in result['answer']
    assert 'lienhiephoi.gialai.gov.vn' in result['answer'] and 'Điều kiện của nguồn' in result['answer']
    assert 'saved-weather.json' in result['answer'] and '{{' not in result['answer']
    assert result['server_added_source_constraints']==['G2'] and 'Khi mua cần phải đọc kỹ' in result['answer']
    assert not result['serving_changed'] and not result['action_authorized'] and p==before


@pytest.mark.parametrize('change,error',[
    ('wrong_task','TASKS_CHANGED'),('proposal_constraint','PROPOSAL_NOT_GUIDANCE'),
    ('proposal_other_work','PROPOSAL_ROLE_MISMATCH'),('scalar','PROSE_CONTAINS_FACT_OR_TOKEN'),
    ('digits','PROSE_CONTAINS_FACT_OR_TOKEN'),('wrong_candidate_fact','FACT_WRONG_CANDIDATE'),
    ('soil','EXCLUDED_SOIL'),('wrong_quote','QUOTE_NOT_SOURCE_STATEMENT'),
    ('guarantee','GUARANTEE'),('distribution','RAIN_DISTRIBUTION'),
])
def test_structured_answer_rejects_observed_failure_classes(change,error):
    p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p);value=planned_foliar();s=value['work'][1]
    if change=='wrong_task':value['work'][0]['task']='HARVEST'
    if change=='proposal_constraint':s['proposal']['supports']=[dict(evidence_id='G2')]
    if change=='proposal_other_work':s['status']='WEATHER_DISCUSSION';s['proposal']['supports']=[dict(evidence_id='C')]
    if change=='scalar':s['proposal']['text']='Cây đang ở tuổi {{N1}}.'
    if change=='digits':s['proposal']['text']='Ngày mai cây 14 ngày nên phun phân.'
    if change=='wrong_candidate_fact':s['fact_ids']=['N2']
    if change=='soil':value['follow_up_question']='Độ ẩm đất là bao nhiêu?'
    if change=='wrong_quote':s['proposal']['supports'][0]['quote']='Phun bất cứ khi nào cũng được.'
    if change=='guarantee':s['proposal']['text']='Có thể phun, chắc chắn không rửa trôi.'
    if change=='distribution':s['proposal']['text']='Nếu đã tới lịch bón, nên phun vì dự báo mưa rải rác.'
    with pytest.raises(ValueError,match=error):render_planned_work_answer(p,packet,value)


@pytest.mark.parametrize('what',['packet','ledger','sources'])
def test_plan_binding_tamper_rejected_even_if_unrelated_to_chosen_quote(what):
    p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p)
    if what=='packet':packet['context']['options'][0]['evidence_use']['SPRAY']['guidance'].append('G2')
    if what=='ledger':p['context']['evidence'][0]['text']='changed'
    if what=='sources':p['sources'][0]['source_url']='https://other.invalid'
    with pytest.raises(ValueError,match='CHANGED'):render_planned_work_answer(p,packet,planned_foliar())


def test_offline_plan_publication_probe_all_19_work_cases_not_model_quality():
    # Deliberately generic synthetic prose exercises wiring only. Never saved
    # as a farmer answer, semantic label or purported model improvement.
    for key in inputs()[0]:
        p=prepared(key)
        if p['source_only_unchanged']:continue
        packet=build_work_answer_packet(p);ctx=packet['context'];option=ctx['options'][0];work=[]
        for task in ctx['tasks']:
            lanes=option['evidence_use'][task];guidance=lanes['guidance']+lanes['conditional']
            ids=guidance[:1] or ['N1']
            status='SOURCE_CONDITIONAL' if guidance else 'WEATHER_DISCUSSION'
            if ctx['spray_kind']=='unspecified' and task=='SPRAY':status='CLARIFY_MATERIAL'
            reasons=lanes['constraint'][:1] or lanes['context'][:1] or ids
            work.append(dict(task=task,candidate_id='option-1',status=status,
                proposal=dict(text='Có thể đối chiếu các điều kiện của nguồn với công việc đang hỏi.',supports=[dict(evidence_id=id) for id in ids]),
                reasons=[dict(text='Đây là phần giải thích kiểm thử; đối chiếu cả thời gian cách ly trên nhãn khi xét phun hoặc thu hoạch.',
                    supports=[dict(evidence_id=id) for id in reasons])],fact_ids=['N1']))
        value=dict(work=work,follow_up_question='Bạn xác nhận thêm thông tin cần làm rõ cho công việc đang hỏi?' if ctx['clarification_fields'] else None)
        rendered=render_planned_work_answer(p,packet,value)
        assert rendered['validation_scope'].endswith('NOT_ENTAILMENT_OR_AGRONOMIC_GOLD')
        assert rendered['ledger_sha256']==p['context_sha256']


def test_plan_synthesis_durable_single_attempt_and_exact_cache_replay(tmp_path):
    calls=[]
    class Client:
        settings=SimpleNamespace(gemini_models=['TEST_CLIENT_NOT_PROVIDER'],gemini_max_retries=0)
        model_used='TEST_CLIENT_NOT_PROVIDER'
        def __init__(self):self.attempt_log=[]
        async def generate_work_answer_plan(self,prompt):
            calls.append(prompt);self.attempt_log.append(dict(status='RESPONDED',model=self.model_used))
            return PlannedWorkAnswer.model_validate(planned_foliar())
    p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p)
    no=asyncio.run(synthesize_work_answer_plan(p,packet,client=Client(),cache=tmp_path,call_budget=0))
    assert no['trace']['status']=='NO_PROVIDER_BUDGET' and not calls
    first=asyncio.run(synthesize_work_answer_plan(p,packet,client=Client(),cache=tmp_path,call_budget=1))
    second=asyncio.run(synthesize_work_answer_plan(p,packet,client=Client(),cache=tmp_path,call_budget=0))
    assert len(calls)==1 and first['trace']['new_http_requests']==1 and second['trace']['cache_hit']
    assert first['rendered']==second['rendered'] and 'task_evidence' not in calls[0] and '{{N1}}' not in calls[0]
    folder=tmp_path/first['trace']['cache_key'];value=json.loads((folder/'result.json').read_text(encoding='utf8'))
    value['output']['work'][0]['proposal']['text']='mutated'
    (folder/'result.json').write_text(json.dumps(value),encoding='utf8')
    with pytest.raises(ValueError,match='CACHE_CHANGED'):
        asyncio.run(synthesize_work_answer_plan(p,packet,client=Client(),cache=tmp_path,call_budget=1))


def test_plan_synthesis_interruption_is_not_retried(tmp_path):
    class Client:
        settings=SimpleNamespace(gemini_models=['TEST_CLIENT_NOT_PROVIDER'],gemini_max_retries=0)
        attempt_log=[]
        async def generate_work_answer_plan(self,prompt):raise KeyboardInterrupt('TEST interruption')
    p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p)
    with pytest.raises(KeyboardInterrupt):asyncio.run(synthesize_work_answer_plan(p,packet,client=Client(),cache=tmp_path,call_budget=1))
    result=asyncio.run(synthesize_work_answer_plan(p,packet,client=Client(),cache=tmp_path,call_budget=1))
    assert result['trace']['status']=='INTERRUPTED_ATTEMPT_NOT_RETRIED'


def test_plan_synthesis_rejects_multi_model_settings_before_attempt(tmp_path):
    client=SimpleNamespace(settings=SimpleNamespace(gemini_models=['one','two'],gemini_max_retries=0))
    p=prepared('spray_foliar/parsed_request')
    with pytest.raises(ValueError,match='ONE_MODEL_NO_RETRIES'):
        asyncio.run(synthesize_work_answer_plan(p,build_work_answer_packet(p),client=client,cache=tmp_path,call_budget=1))
    assert not list(tmp_path.rglob('attempt.json'))


def test_multiple_work_answer_is_not_truncated_by_old_six_paragraph_display_limit():
    p=prepared('spray_foliar/parsed_request');value=planned_foliar()
    for section in value['work']:section['reasons']*=4
    result=render_planned_work_answer(p,build_work_answer_packet(p),value)
    assert result['main_answer'].count('Nguồn khuyên tránh nắng to')==4


def test_request_age_and_weather_facts_cannot_move_to_an_alternative_candidate():
    p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p);value=planned_foliar()
    value['work'][1]['candidate_id']='option-2'
    with pytest.raises(ValueError,match='FACT_WRONG_CANDIDATE'):
        render_planned_work_answer(p,packet,value)


def test_new_plan_provider_runner_rejects_old_scope_before_creating_client(tmp_path,monkeypatch):
    from pipelines import development_evaluation as evaluator
    from app.services.llm import gemini
    monkeypatch.setattr(evaluator,'local',lambda value:Path(value).resolve())
    class NoClient:
        def __init__(self):raise AssertionError('No provider client before exact new consent')
    monkeypatch.setattr(gemini,'GeminiClient',NoClient)
    plans=tmp_path/'plans';plans.mkdir();(plans/'manifest.json').write_text('{}',encoding='utf8')
    consent=tmp_path/'old-consent.json';consent.write_text(json.dumps(dict(
        package_manifest_sha256=evaluator.sha(plans/'manifest.json'),provider='Google Gemini',
        max_http_requests=24,serving_changed=False,model='gemini-3.1-flash-lite',user_confirmation='TEST_ONLY_OLD_SCOPE')),encoding='utf8')
    output=tmp_path/'not-created'
    with pytest.raises(ValueError,match='Exact new package consent required'):
        evaluator.work_answer_plan_generate(output,plans,consent)
    assert not output.exists()


def test_plan_provider_diagnostic_retains_http_reason_without_credentials_or_request():
    class ProviderError(Exception):pass
    cause=ProviderError('Never store this raw exception dump')
    cause.status_code=400
    cause.body=dict(error=dict(code=400,status='INVALID_ARGUMENT',message='Schema too complex. key=TEST_ONLY_SECRET api_key=OTHER_SECRET'))
    cause.request=SimpleNamespace(headers={'Authorization':'NEVER_SAVE'},body='NEVER_SAVE_PROMPT')
    wrapper=RuntimeError('generic provider error');wrapper.__cause__=cause
    result=_planned_provider_error_diagnostic(wrapper,SimpleNamespace(gemini_api_key='TEST_ONLY_SECRET'))
    dumped=json.dumps(result)
    assert 'Schema too complex' in dumped and 'INVALID_ARGUMENT' in dumped and result['chain'][1]['http_status']==400
    assert all(v not in dumped for v in ['TEST_ONLY_SECRET','OTHER_SECRET','NEVER_SAVE','Never store'])
    assert not result['request_headers_saved'] and not result['request_body_saved']


def test_plan_failure_diagnostic_does_not_change_payload_or_retry(tmp_path):
    class ProviderError(Exception):pass
    class Client:
        settings=SimpleNamespace(gemini_models=['TEST_NOT_PROVIDER'],gemini_max_retries=0,gemini_api_key='TEST_ONLY_SECRET')
        model_used=None
        def __init__(self):self.attempt_log=[]
        async def generate_work_answer_plan(self,prompt):
            self.attempt_log.append(dict(status='FAILED',category='provider'))
            cause=ProviderError('opaque');cause.status_code=400
            cause.body={'error':{'message':'Invalid schema'}}
            raise RuntimeError('wrapped') from cause
    client=Client();p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p)
    first=asyncio.run(synthesize_work_answer_plan(p,packet,client=client,cache=tmp_path,call_budget=1))
    second=asyncio.run(synthesize_work_answer_plan(p,packet,client=client,cache=tmp_path,call_budget=1))
    assert first['trace']['status']=='PROVIDER_FAILED' and first['trace']['new_http_requests']==1
    assert second['trace']['new_http_requests']==0 and len(client.attempt_log)==1
    assert first['trace']['provider_error_diagnostic']['chain'][1]['message']=='Invalid schema'


def test_provider_grammar_reduction_keeps_complete_local_schema_and_field_types():
    full=PlannedWorkAnswer.model_json_schema();wire=planned_work_provider_schema()
    def compare(a,b):
        if isinstance(a,dict):
            assert set(b)==set(a)-{'minItems','maxItems','minLength','maxLength','title','default'}
            for k in b:compare(a[k],b[k])
        elif isinstance(a,list):
            assert len(a)==len(b)
            for x,y in zip(a,b):compare(x,y)
        else:assert a==b
    compare(full,wire)
    assert full['properties']['work']['maxItems']==8 and 'maxItems' not in json.dumps(wire)
    assert PlannedWorkAnswer.model_json_schema()==full
    value=planned_foliar();value['work'][0]['fact_ids']=['R1']*9
    with pytest.raises(ValueError):PlannedWorkAnswer.model_validate(value)


def test_real_gemini_method_sends_reduced_grammar_but_validates_full_model_without_network(tmp_path):
    from app.services.llm.gemini import GeminiClient
    calls=[];bad=planned_foliar();bad['work'][0]['fact_ids']=['R1']*9
    class Interactions:
        async def create(self,**kwargs):
            calls.append(kwargs);return SimpleNamespace(output_text=json.dumps(bad,ensure_ascii=False))
    c=GeminiClient.__new__(GeminiClient)
    c.settings=SimpleNamespace(gemini_models=['TEST_NOT_PROVIDER'],gemini_max_retries=0,
        gemini_attempt_timeout_seconds=60,gemini_api_key='TEST_ONLY_NOT_REAL')
    c.client=SimpleNamespace(aio=SimpleNamespace(interactions=Interactions()));c.model_used=None;c.attempt_log=[]
    p=prepared('spray_foliar/parsed_request');packet=build_work_answer_packet(p)
    result=asyncio.run(synthesize_work_answer_plan(p,packet,client=c,cache=tmp_path,call_budget=1))
    assert result['trace']['status']=='GENERATION_REJECTED' and len(calls)==1
    assert calls[0]['response_format']['schema']==planned_work_provider_schema()
    saved=json.loads((tmp_path/result['trace']['cache_key']/'result.json').read_text(encoding='utf8'))
    assert saved['status']=='PROVIDER_RESPONSE_REJECTED_BY_LOCAL_SCHEMA' and saved['output']==bad


def test_opt_in_generate_content_keeps_schema_raw_and_single_attempt_without_network():
    from pydantic import BaseModel
    from app.services.llm.gemini import GeminiClient
    class Result(BaseModel):
        text: str
    calls=[]
    class Models:
        async def generate_content(self,**kwargs):
            calls.append(kwargs);return SimpleNamespace(text='{"text":"kept"}')
    c=GeminiClient.__new__(GeminiClient)
    c.settings=SimpleNamespace(gemini_models=['TEST_ONLY'],gemini_max_retries=0)
    c.client=SimpleNamespace(aio=SimpleNamespace(models=Models()))
    c.attempt_log=[];c.model_used=None;c.structured_transport='generate_content'
    schema=Result.model_json_schema()
    result=asyncio.run(c._structured('data',Result,provider_schema=schema,capture_raw_output=True))
    assert result.text=='kept' and len(calls)==1
    assert calls[0]['config']['response_json_schema']==schema
    assert c.raw_work_plan_output=='{"text":"kept"}'
    assert c.attempt_log[0]['transport']=='generate_content'
    c.structured_transport='unknown'
    with pytest.raises(ValueError,match='transport'):asyncio.run(c._structured('data',Result))
    assert len(calls)==1


def test_changed_transport_cannot_use_original_consent_or_probe_to_send(monkeypatch):
    from pipelines import development_evaluation as evaluator
    from app.services.llm import gemini
    class NoClient:
        def __init__(self):raise AssertionError('No client before changed-schema approval')
    monkeypatch.setattr(gemini,'GeminiClient',NoClient)
    run=ROOT/'reports/development/20261207_work_answer_plan_generation01'
    out=ROOT/'.tmp/changed-transport-must-not-send'
    assert not out.exists()
    with pytest.raises(ValueError,match='changed-provider-schema package consent'):
        evaluator.work_answer_plan_continue(out,run/'package',run/'provider_consent.json')
    with pytest.raises(ValueError,match='explicit changed-schema approval'):
        evaluator.work_answer_plan_probe(out,run/'package',run/'provider_consent.json','spray_pesticide/native_6h')
    assert not out.exists()


def test_frozen_relative_windows_paths_resolve_to_same_file_and_cannot_escape_workspace():
    from pipelines.development_evaluation import local
    name='reports/development/20261207_work_answer_plan_generation01/package/manifest.json'
    assert local(name.replace('/','\\'))==local(name) and local(name).is_file()
    with pytest.raises(ValueError):local('..\\outside-this-workspace.txt')


def test_all_24_inputs_and_controls_preserved_and_old_weather_is_explicitly_retired():
    before=deepcopy(inputs());count=0
    for key in inputs()[0]:
        p=prepared(key);old=inputs()[1][key]
        if key.startswith('CONF-15'):
            assert p['source_only_unchanged'] and p['context']==old;continue
        count+=1;ctx=p['context'];contract=ctx['checked_work_contract']
        assert len(ctx['evidence'])<=96 and not contract['action_authorized'] and not contract['serving_enabled']
        assert contract['retired_weather_ids']
        for e in old['evidence']:
            if e['kind']=='CONDITIONAL_SOURCE_REFERENCE':assert e==next(x for x in ctx['evidence'] if x['id']==e['id'])
        assert not set(contract['retired_weather_ids']) & {e['id'] for e in ctx['evidence']}
    assert count==19 and inputs()==before


def test_exclusive_end_age_corrected_in_new_context_only():
    key='actual5-1/native_6h';p=prepared(key)
    before=json.loads(next(e['text'] for e in inputs()[1][key]['evidence'] if e['id']=='C'))
    after=json.loads(next(e['text'] for e in p['context']['evidence'] if e['id']=='C'))
    assert before['age_at_requested_end']==17 and after['age_at_requested_end']==16
    assert after['age_at_requested_start']==16


@pytest.mark.parametrize('corruption',['plan','overlay','source_condition','fact'])
def test_bad_saved_plan_or_context_cannot_enter_generation(corruption):
    plans,contexts,overlays,profiles,_=inputs();key='actual5-1/native_6h'
    plan=deepcopy(plans[key]['plan']);overlay=deepcopy(overlays[key]);expected=digest(plan)
    if corruption=='plan':plan['options'][0]['age_start_days']=999
    if corruption=='overlay':overlay['context']['evidence'][1]['text']='changed'
    if corruption=='source_condition':
        plan['options'][0]['source_conditions'][0]['conditions']=[];expected=digest(plan)
    if corruption=='fact':
        plan['native_facts'][0]['value']=999;expected=digest(plan)
    with pytest.raises(ValueError):assemble_checked_work_context(contexts[key],overlay,plan,plan_sha256=expected,profiles=profiles)


@pytest.mark.parametrize('text,ids,error',[
    ('Dự báo 36 độ.',('N1',),'LITERAL_NUMBER'),
    ('{{N999}}',('N1',),'TOKEN_SUPPORT'),
    ('{{N1}}',('R1',),'TOKEN_SUPPORT'),
    ('{{unknown}}',('N1',),'UNKNOWN_CHECKED_TOKEN'),
    ('{{A5}}',('A5',),'SOURCE_DEPENDENCY'),
])
def test_numeric_tokens_are_bound_to_supported_statements(text,ids,error):
    with pytest.raises(ValueError,match=error):validate_generation(prepared('actual5-1/native_6h')['context'],draft(text,ids))


def test_supported_atoms_materialize_exactly_and_do_not_allow_guarantees():
    ctx=prepared('actual5-1/native_6h')['context'];entry=next(e for e in ctx['evidence'] if e['id']=='R1')
    result=validate_generation(ctx,draft())
    assert result.paragraphs[0].text==entry['text'] and '1,57 mm' in result.paragraphs[0].text
    with pytest.raises(ValueError,match='GUARANTEE'):
        validate_generation(ctx,draft('{{R1}} Chắc chắn không rửa trôi.'))


def test_atom_body_mutation_and_unchecked_followup_are_rejected():
    ctx=prepared('actual5-1/native_6h')['context'];next(e for e in ctx['evidence'] if e['id']=='R1')['text']='changed'
    with pytest.raises(ValueError,match='STATEMENT_BINDING'):validate_generation(ctx,draft())
    with pytest.raises(ValueError,match='FOLLOWUP_NUMBER'):
        validate_generation(prepared('actual5-1/native_6h')['context'],draft(follow='Bạn định tưới 5 lít không?'))


def test_native_rain_distribution_still_rejected_after_atom_expansion():
    with pytest.raises(ValueError,match='RAIN_DISTRIBUTION'):
        validate_generation(prepared('actual5-1/native_6h')['context'],draft('{{R1}} Vì vậy dự báo mưa liên tục.'))


def test_rendered_delta_has_weather_and_exact_source_locator_not_same_pdf_wrong_page():
    key='CONF-01-cai_xanh';p=prepared(key);x=next(e for e in p['context']['evidence'] if e['id'].startswith('X'))
    old=response(key);before=old.model_dump(mode='json')
    out=apply_prepared_work_generation(old,p,draft('{{'+x['id']+'}}',(x['id'],)),model='TEST_CLIENT_NOT_PROVIDER',trace={})
    assert '0,57°C' in out.summary and '[Thời tiết]' in out.summary and '['+str(x['citation'])+']' in out.summary
    src=out.sources[x['citation']-1]
    assert '210' in src.page_or_section and 'hungyen.gov.vn' in src.source_url
    assert 'hungyen.gov.vn' in reference_preview(out)
    assert old.model_dump(mode='json')==before


def test_material_overlay_sources_reach_rendered_citations():
    key='spray_foliar/parsed_request';p=prepared(key)
    out=apply_prepared_work_generation(response(key),p,draft('{{R1}} Nên tránh phun khi trời đang mưa.',('R1','G1')),
        model='TEST_CLIENT_NOT_PROVIDER',trace={})
    assert 'gialai.gov.vn' in reference_preview(out)
    assert len(out.sources)==len(p['sources'])
    assert out.advisory_sections['checked_work_evidence']['evidence']==p['context']['evidence']
    g=next(e for e in p['context']['evidence'] if e['id']=='G1');body=json.loads(g['text'])
    assert any(body['source_statement'] in block for block in out.advisory_sections['conditional_references'])


def test_prepared_sources_cannot_change_after_assembly():
    key='actual5-1/native_6h';p=prepared(key);p['sources'][0]['source_url']='https://wrong.invalid'
    with pytest.raises(ValueError,match='SOURCES_CHANGED'):
        apply_prepared_work_generation(response(key),p,draft(),model='TEST_CLIENT_NOT_PROVIDER',trace={})


def test_calendar_and_material_roles_are_in_generator_context():
    p=prepared('spray_near_harvest/parsed_request');ctx=p['context']
    assert '07/12/2026' in next(e['text'] for e in ctx['evidence'] if e['id']=='L1')
    roles=ctx['checked_work_contract']['checked_options'][0]['source_roles']
    assert roles['HARVEST_DEPENDENCY'] and roles['MONITORING_NOT_APPLICATION']
    assert ctx['work_answer_contract']['spray_kind']=='pesticide'
    assert prepared('spray_foliar/parsed_request')['context']['work_answer_contract']['spray_kind']=='foliar_fertilizer'


def test_actual_synthesis_path_uses_prepared_prompt_and_preserves_preview_only(tmp_path):
    key='actual5-1/native_6h';p=prepared(key);calls=[]
    class Client:
        model_used='TEST_CLIENT_NOT_PROVIDER';attempt_log=[]
        async def generate_reference(self,prompt):
            calls.append(prompt);return GroundedReferenceAnswer.model_validate(draft())
    request=ChatRequest.model_validate(inputs()[0][key]['original_request'])
    out,trace=asyncio.run(synthesize(request,response(key),client=Client(),cache=tmp_path,prepared_work=p,max_repairs=0))
    assert trace['status']=='GENERATED_AND_STRUCTURALLY_VALIDATED' and '1,57 mm' in out.summary
    assert 'checked-work-generation-v1' in calls[0] and 'Mọi số' in calls[0]
    assert not out.advisory_sections['hybrid_rag_generation']['serving_enabled']
    # Exact prepared binding uses the same cache without any second invocation.
    _,second=asyncio.run(synthesize(request,response(key),client=Client(),cache=tmp_path,prepared_work=p,max_repairs=0))
    assert len(calls)==1 and second['cache_hit']
    with pytest.raises(ValueError,match='PREVIEW_ONLY'):
        asyncio.run(synthesize(request,response(key),client=Client(),prepared_work=p,serving_enabled=True))


def test_reviewed_sources_do_not_get_a_fabricated_retrieval_score():
    p=prepared('spray_foliar/parsed_request');source=next(s for s in p['sources'] if s.get('verification_status')=='AUTHOR_REVIEWED_SOURCE_SPAN_NOT_CANONICAL_PUBLICATION')
    citation=SourceCitation.model_validate({'source_org':None,'published_date':None,**source})
    assert citation.score is None
    assert response('spray_foliar/parsed_request').sources==[] # Only reviewed overlay sources were added.


def test_prepared_repair_keeps_the_same_context_and_counts_two_test_calls(tmp_path):
    key='actual5-1/native_6h';p=prepared(key);calls=[]
    class Client:
        model_used='TEST_CLIENT_NOT_PROVIDER';attempt_log=[]
        async def generate_reference(self,prompt):
            calls.append(prompt)
            return GroundedReferenceAnswer.model_validate(draft('Mưa 99 mm.') if len(calls)==1 else draft())
    request=ChatRequest.model_validate(inputs()[0][key]['original_request'])
    out,trace=asyncio.run(synthesize(request,response(key),client=Client(),cache=tmp_path,prepared_work=p,max_repairs=1))
    assert len(calls)==2 and 'REPAIR THE PREVIOUS DRAFT' in calls[1]
    assert trace['status']=='GENERATED_AND_STRUCTURALLY_VALIDATED_AFTER_REPAIR'
    assert '1,57 mm' in out.summary and trace['new_provider_payloads']==2


def test_unknown_spray_can_keep_weather_information_while_asking_material():
    key='spray_unspecified/parsed_request';p=prepared(key)
    q='Bạn định phun thuốc, phân bón lá hay nước?'
    value=validate_generation(p['context'],draft(follow=q))
    assert value.follow_up_question==q and 'mm' in value.paragraphs[0].text


@pytest.mark.parametrize('text',['Cây ở tuổi {{N1}}.','Nhiệt độ là {{T1}}.'])
def test_complete_statements_cannot_be_inserted_as_scalar_values(text):
    with pytest.raises(ValueError,match='INSERTED_AS_SCALAR'):
        validate_generation(prepared('actual5-1/native_6h')['context'],draft(text,('N1','T1')))


def test_existing_soil_request_policy_is_checked_not_only_prompted():
    with pytest.raises(ValueError,match='EXCLUDED_SOIL_INPUT'):
        validate_generation(prepared('actual5-1/native_6h')['context'],draft(follow='Bạn kiểm tra độ ẩm đất chưa?'))


def test_single_model_configuration_uses_real_settings_fields():
    from app.core.config import Settings
    settings=Settings(_env_file=None,gemini_model='gemini-3.1-flash-lite',gemini_fallback_models='gemini-3.5-flash-lite')
    single=settings.model_copy(update={'gemini_model':'gemini-3.1-flash-lite','gemini_fallback_models':'','gemini_max_retries':0})
    assert single.gemini_models==['gemini-3.1-flash-lite'] and single.gemini_max_retries==0


def test_exact_supported_checked_sentence_is_also_accepted_without_copying_arbitrary_numbers():
    ctx=prepared('actual5-1/native_6h')['context'];text=next(e['text'] for e in ctx['evidence'] if e['id']=='R1')
    assert validate_generation(ctx,draft(text)).paragraphs[0].text==text
    with pytest.raises(ValueError,match='LITERAL_NUMBER'):
        validate_generation(ctx,draft(text.replace('1,57','1,75')))
    with pytest.raises(ValueError,match='LITERAL_NUMBER'):
        validate_generation(ctx,draft(text,('R2',)))


def test_exhausted_approved_package_blocks_repair_before_client_creation(monkeypatch):
    from app.services.llm import gemini
    from pipelines.development_evaluation import checked_work_repair
    class NoClient:
        def __init__(self):raise AssertionError('No client may be created after the approved cap')
    monkeypatch.setattr(gemini,'GeminiClient',NoClient)
    report=ROOT/'reports/development/20261207_checked_work_generation01'
    output=ROOT/'.tmp/checked-work-expired-budget-test'
    assert not output.exists()
    with pytest.raises(ValueError,match='remaining approved HTTP budget'):
        checked_work_repair(output,report/'run02',report/'repair01',['spray_water/parsed_request'])
    assert not output.exists()
@pytest.mark.parametrize('outer_cancel',[False,True])
def test_gemini_hard_attempt_deadline_and_cancellation_are_logged(outer_cancel):
    import asyncio
    from types import SimpleNamespace
    from app.services.llm.gemini import GeminiClient,GeneratedAdvisoryPlan,LLMUnavailableError
    client=GeminiClient.__new__(GeminiClient)
    client.settings=SimpleNamespace(gemini_models=['first','fallback'],gemini_max_retries=0,gemini_attempt_timeout_seconds=.01)
    client.model_used=None;client.attempt_log=[];cancelled=[]
    async def create(**kwargs):
        if kwargs['model']=='fallback':return SimpleNamespace(output_text='{"reason_ids":["A1"]}')
        try:
            if outer_cancel:raise asyncio.CancelledError()
            await asyncio.sleep(2)
        finally:cancelled.append(kwargs['model'])
    client.client=SimpleNamespace(aio=SimpleNamespace(interactions=SimpleNamespace(create=create)))
    if outer_cancel:
        with pytest.raises(asyncio.CancelledError):asyncio.run(client._structured('data',GeneratedAdvisoryPlan))
        assert len(client.attempt_log)==1 and client.attempt_log[0]['status']=='CANCELLED'
    else:
        result=asyncio.run(client._structured('data',GeneratedAdvisoryPlan))
        assert result.reason_ids==['A1'] and [r['status'] for r in client.attempt_log]==['FAILED','RESPONDED']
        assert client.attempt_log[0]['category']=='timeout'
    assert cancelled==['first'] and all('elapsed_seconds' in r for r in client.attempt_log)


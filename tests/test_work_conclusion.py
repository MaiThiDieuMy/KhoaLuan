"""G6.5 frozen development and adversarial relation checks; not expert gold."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import tempfile

import pytest

from app.services.agronomy.reference_rag import digest, build_checked_expression_packet
from app.services.agronomy.work_conclusion import (compile_work_conclusions,
    conclusion_expression_view, _age_check)

ROOT = Path(__file__).resolve().parents[1]


def test_concise_availability_keeps_real_forecast_sources_and_decisions_without_missing_rain_scaffold():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    root=ROOT/'reports/development/20261208_work_recommendations01/payloads'
    requests={r['case_id']:r for r in map(json.loads,(root/'requests.jsonl').read_text(encoding='utf8').splitlines())}
    rows=map(json.loads,(ROOT/'reports/development/20261208_source_bound_advice01/publication_final02/answers.jsonl').read_text(encoding='utf8').splitlines())
    passed=0
    for before in rows:
        if before['status']!='ADMITTED':continue
        r=requests[before['case_id']]
        old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],before['output'],presentation='weather-first-v8')
        new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],before['output'],presentation='weather-first-v9')
        assert all(card in new['source_cards'] for card in old['source_cards'])
        assert new['published_fact_ids']==old['published_fact_ids'] and new['generated']==old['generated']
        assert new['checked_work_decision']==old['checked_work_decision']
        assert new['server_published_constraints']==old['server_published_constraints']
        assert 'Dự báo mưa chưa bao phủ trọn khung giờ bạn hỏi' not in new['main_answer']
        assert not new['action_authorized'] and not new['serving_changed']
        passed+=1
    assert passed==13


def test_source_reference_fallback_validates_selected_sources_and_does_not_claim_provider_success():
    from app.services.agronomy.work_conclusion import render_source_reference_fallback
    rows={r['case_id']:r for r in map(json.loads,(ROOT/'reports/development/20261208_work_recommendations01/payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    for case in ('water_work/native_6h','drainage_work/parsed_request','CONF-01-cai_xanh',
                 'CONF-01-cai_cuc','harvest_work/parsed_request','heat_work/parsed_request'):
        r=rows[case];saved=deepcopy(r)
        answer=render_source_reference_fallback(r['prepared'],r['plan'],r['packet'],reason='TEST_PROVIDER_UNAVAILABLE')
        assert answer['generation_origin']=='SERVER_SELECTED_SOURCE_REFERENCE_FALLBACK'
        assert answer['provider_generation_succeeded'] is False and not answer['action_authorized']
        assert answer['source_cards'] and all(text in answer['answer'] for text in answer['server_published_constraints'])
        assert answer['diagnostic_detail_location']=='STRUCTURED_TRACE_NOT_FARMER_ANSWER'
        assert 'Các tổng mưa gốc không khớp' not in answer['answer']
        assert r==saved


def test_reviewed_translation_preserves_original_source_and_scope_without_english_in_main():
    from app.services.agronomy.work_conclusion import render_source_reference_fallback
    rows=map(json.loads,(ROOT/'reports/development/20261208_work_recommendations01/payloads/requests.jsonl').read_text(encoding='utf8').splitlines())
    r=next(r for r in rows if r['case_id']=='heat_work/parsed_request')
    answer=render_source_reference_fallback(r['prepared'],r['plan'],r['packet'],reason='TEST')
    assert 'Nếu trồng ngò rí để thu lá, trong mùa ấm' in answer['main_answer']
    assert 'If leafy harvest' not in answer['main_answer']
    assert 'If leafy harvest' in answer['answer']  # Original quotation stays readable below.
    assert any(span.get('translation_id') for claim in answer['source_bound_claims'] for span in claim['spans'])


@pytest.mark.parametrize('mutation',['source_url','source_text','review','duplicate'])
def test_source_translation_rejects_mismatched_origin_or_unreviewed_or_ambiguous_text(mutation):
    from app.services.agronomy.work_decision import compile_source_bound_claims
    rows=map(json.loads,(ROOT/'reports/development/20261208_work_recommendations01/payloads/requests.jsonl').read_text(encoding='utf8').splitlines())
    r=next(r for r in rows if r['case_id']=='heat_work/parsed_request')
    config=json.loads((ROOT/'configs/rag_sources/source_display_translations_v1.json').read_text(encoding='utf8'))
    record=config['records'][0]
    if mutation=='review':record['review']['status']='UNREVIEWED'
    elif mutation=='duplicate':config['records'].append(deepcopy(record))
    else:record[mutation]='Changed origin or text'
    with pytest.raises(ValueError,match='SOURCE_DISPLAY_TRANSLATION'):
        compile_source_bound_claims(r['prepared'],r['plan'],display_translations=config)


def test_farmer_advice_finish_keeps_frozen_controls_and_separates_fallback_from_generation_success():
    from pipelines.development_evaluation import farmer_advice_finish
    with tempfile.TemporaryDirectory(dir=ROOT/'reports') as folder:
        output=Path(folder)/'publication'
        args=(output,ROOT/'reports/development/20261208_work_recommendations01/payloads',
            ROOT/'reports/development/20261208_source_bound_advice01/publication_final02',
            ROOT/'reports/development/20261208_source_role_completion01/replay_final02')
        s=farmer_advice_finish(*args,
            interpretations=ROOT/'reports/development/20261208_weather_interpretation01/replay_final04',
            catalog=ROOT/'configs/rag_sources/weather_reference_v1.json')
        assert (s['work_cases'],s['controls'],s['available_work_responses'])==(19,5,19)
        assert (s['provider_prose'],s['source_reference_fallbacks'])==(13,6)
        assert (s['legacy_changed'],s['legacy_removed_diagnostics'],s['protected_legacy_cases'])==(5,15,50)
        checks=[json.loads(line) for line in (output/'checks.jsonl').read_text(encoding='utf8').splitlines()]
        assert all(r['all_selected_sources_retained'] and r['constraints_retained'] and r['action_permission_unchanged']
                   and not r['missing_scaffolds_visible'] for r in checks)
        assert s['independent_semantic_labels']==0 and not s['serving_changed']
        answers=[json.loads(line) for line in (output/'answers.jsonl').read_text(encoding='utf8').splitlines()]
        sowing=next(r for r in answers if r['case_id']=='sowing_outlook/parsed_request')['rendered']
        assert sowing['server_outlook_rain_summary']['peak_window']['classification']['label']=='Mưa'
        assert '8,35 mm' in sowing['main_answer'] and '24 giờ' in sowing['main_answer']
        with pytest.raises(ValueError,match='immutable'):farmer_advice_finish(*args)


@lru_cache
def _last_work_decision_generation():
    root=ROOT/'reports/development/20261208_work_decision_generation01'
    requests={r['case_id']:r for r in map(json.loads,(root/'payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    answers={r['case_id']:r for r in map(json.loads,(root/'publication_final/answers.jsonl').read_text(encoding='utf8').splitlines())}
    return requests,answers


def test_weather_first_fertigation_links_rain_before_event_clock_and_preserves_sources():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_work_decision_generation();r=requests['actual5-1/native_6h'];raw=answers[r['case_id']]['output']
    before=deepcopy(r)
    old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v4')
    new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v5')
    main=new['main_answer']
    assert main.index('nhiệt độ không khí 24,36–27,19°C')<main.index('5,23 mm')<main.index('**Khuyến cáo**')
    assert main.index('độ ẩm không khí 80,68–92,43%')<main.index('**Khuyến cáo**')
    assert main.index('tránh tưới khi đang mưa')<main.index('10–15 ngày')
    assert main.index('10–15 ngày')<main.index('17 – 20 ngày sau gieo')
    assert '16 ngày sau gieo còn trước mốc này' in main and 'cây đã đến lần bón' in main
    assert main.count('ngừng bón đạm')==1
    assert 'Các số trên là tổng mưa theo khoảng' not in main
    assert 'Các số trên là tổng mưa theo khoảng' in new['answer']
    assert all(x not in main for x in ['hanh khô','đất ít ẩm','không bị rửa trôi','giai đoạn bón tốt'])
    assert new['generated']==raw==old['generated'] and r==before
    assert new['source_cards']==old['source_cards'] and new['published_fact_ids']==old['published_fact_ids']
    assert new['source_constrained_leads'][0]['owner']=='SERVER_WEATHER_BOUND_CONDITIONAL_OPTION'
    assert new['explanation_ownership'] and all(x in new['answer'] for x in old['server_published_constraints'])


def test_weather_first_keeps_all_admitted_families_and_preserves_material_clarification_priority():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_work_decision_generation();works=set();count=0
    for id,out in answers.items():
        if out['status']!='ADMITTED':continue
        r=requests[id];raw=out['output'];old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v4')
        new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='weather-first-v5')
        assert new['generated']==raw and new['source_cards']==old['source_cards']
        assert set(new['published_fact_ids'])==set(old['published_fact_ids'])
        assert not new['action_authorized'] and not new['serving_changed']
        works.update(o['work'] for o in r['plan']['operations']);count+=1
        if new['server_material_clarification_operations']:
            assert new['main_answer'].startswith('Bạn định phun nước, phân bón lá hay thuốc bảo vệ thực vật?')
        else:assert new['main_answer'].startswith('**Thời tiết ')
        if r['plan']['operations'][0]['work']!='FERTILIZATION':assert not new['source_constrained_leads']
    assert count==10
    assert works=={'FERTILIZATION','IRRIGATION','SPRAY','DRAINAGE','TRANSPLANTING','HARVEST','SOWING'}


def test_cache_republication_records_presentation_override_without_rewriting_raw_or_missing_cases():
    from pipelines import development_evaluation as e
    parent=ROOT/'reports/development/20261208_work_decision_generation01'
    _,before=_last_work_decision_generation()
    with tempfile.TemporaryDirectory(dir=ROOT/'reports') as folder:
        out=Path(folder)/'publication'
        summary=e.checked_expression_revalidate(out,parent/'publication_final',parent/'recovery_payloads',presentation='weather-first-v5')
        assert summary['new_http_requests']==0 and summary['statuses']==dict(
            ADMITTED=10,CONTENT_REJECTED=5,PROVIDER_FAILED=4,UNCHANGED_SOURCE_ONLY_CONTROL=5)
        protocol=e.read(out/'protocol.json')
        assert protocol['source_presentation']=='answer-first-v4' and protocol['presentation_override_cache_only']
        assert protocol['presentation']=='weather-first-v5'
        for row in e.json_rows(out/'answers.jsonl'):
            assert row.get('output')==before[row['case_id']].get('output')
        assert 'backend/app/services/agronomy/work_conclusion.py' in e.read(out/'manifest.json')['inputs']


@lru_cache
def _last_full_generation():
    root=ROOT/'reports/development/20261208_full_work_generation01'
    requests={r['case_id']:r for r in map(json.loads,(root/'repair_payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    answers={r['case_id']:r for r in map(json.loads,(root/'publication_acceptance/answers.jsonl').read_text(encoding='utf8').splitlines())}
    return requests,answers


def test_answer_first_keeps_crop_clock_full_facts_sources_and_default_unchanged():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['water_work/native_6h'];raw=answers[r['case_id']]['output']
    legacy=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)
    new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    assert new['main_answer'].startswith(raw['sections'][0]['proposal']['text'])
    assert 'ngò rí, 16 ngày sau gieo' in new['main_answer']
    assert '5,23 mm mưa trong 18 giờ có dữ liệu' in new['main_answer']
    assert 'ngò rí, 15 ngày' not in new['main_answer']
    assert new['source_cards']==legacy['source_cards'] and new['published_fact_ids']==legacy['published_fact_ids']
    entries={e['id']:e for e in r['prepared']['context']['evidence']}
    assert all(entries[id]['text'] in new['answer'] for id in legacy['published_fact_ids'])
    assert new['generated']==legacy['generated']==raw
    assert new['action_authorized'] is False and new['serving_changed'] is False
    assert render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)==legacy


def test_answer_first_does_not_waive_phi_or_misreport_harvest_calendar():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['spray_near_harvest/parsed_request'];raw=answers[r['case_id']]['output']
    result=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    assert '07/12/2026' in result['main_answer'] and 'thời gian cách ly' in result['main_answer']
    assert all(s in result['main_answer'] for s in result['server_published_constraints'])
    changed=deepcopy(raw)
    changed['sections'][0]['proposal']['text']=changed['sections'][0]['proposal']['text'].replace('07/12/2026','08/12/2026')
    with pytest.raises(ValueError,match='DATE_CHANGED'):
        render_conclusion_expression(r['prepared'],r['plan'],r['packet'],changed,presentation='answer-first-v1')


def test_answer_first_rejects_source_preamble_and_tampered_rain_not_new_permission():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['actual5-1/native_6h'];raw=answers[r['case_id']]['output']
    with pytest.raises(ValueError,match='ANSWER_FIRST_SOURCE_PREAMBLE'):
        render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    r=requests['water_work/native_6h'];raw=answers[r['case_id']]['output'];plan=deepcopy(r['plan'])
    plan['work_weather_assessments'][0]['rain']['total_of_known_periods_mm']='0'
    with pytest.raises(ValueError):
        render_conclusion_expression(r['prepared'],plan,r['packet'],raw,presentation='answer-first-v1')


def test_answer_first_keeps_source_weather_reason_without_dry_or_stage_inference():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['actual5-1/native_6h'];raw=deepcopy(answers[r['case_id']]['output'])
    raw['sections'][0]['proposal']['text']='Bạn có thể cân nhắc tưới phân nếu đã đến lần bón theo quy trình.'
    result=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    assert 'phân bị nước mưa cuốn trôi' in result['main_answer']
    assert '5,23 mm mưa trong 18 giờ' in result['main_answer']
    assert 'Thúc 2: Sau thúc 1: 10-15 ngày' in result['answer']
    assert all(word not in result['main_answer'] for word in ['hanh khô','đất ít ẩm','Cây đã đến lần bón.'])


def test_tomorrow_conditional_work_is_not_a_weather_assertion():
    from app.services.agronomy.reference_rag import _source_prose_asserts_forecast
    assert not _source_prose_asserts_forecast('Việc bón phân ngày mai có thể tiến hành khi đến lần bón.')
    assert _source_prose_asserts_forecast('Ngày mai có mưa lớn nên bón được.')
    assert _source_prose_asserts_forecast('Ngày mai có thể có mưa.')


def test_attributed_negative_source_list_is_not_a_wind_forecast():
    from app.services.agronomy.reference_rag import _unproved_weather_category
    assert not _unproved_weather_category('Tài liệu lưu ý không tiến hành phun thuốc trong điều kiện bất lợi như gió mạnh, sắp mưa.')
    assert _unproved_weather_category('Tài liệu lưu ý không tiến hành phun thuốc; dự báo ngày mai gió mạnh.')
    assert _unproved_weather_category('Dự báo gió mạnh nên không tiến hành phun.')


def test_actual_soil_status_cannot_be_a_required_main_answer_dependency():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['CONF-01-cai_cuc'];raw=deepcopy(answers[r['case_id']]['output'])
    raw['sections'][0]['proposal']['text']='Việc tưới cần dựa trên tình trạng thực tế của cây và đất.'
    with pytest.raises(ValueError,match='SOIL_ONLY_SUPPLEMENTARY'):
        render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v2')


def test_archiving_optional_reason_keeps_unique_source_day_period_guidance():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['spray_foliar/parsed_request']
    raw=deepcopy(answers[r['case_id']]['output'])
    raw['sections'][0]['proposal']['text']='Khi phun phân bón lá, cần tránh nắng to và sắp mưa, dùng theo hướng dẫn trên bao bì.'
    raw['sections'][0]['proposal']['evidence_ids']=['G1','G2']
    result=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v2')
    exact='Tốt nhất là phun vào buổi sáng sớm hoặc chiều mát.'
    assert exact in result['main_answer']
    assert result['generated']==raw and not result['action_authorized']
    assert 'Chưa có dữ liệu để chọn chính xác giờ tạnh' in result['main_answer']
    assert any(x['reason']=='EXACT_SOURCE_DAY_PERIOD_RETAINED_NOT_FORECAST_HOUR_PERMISSION'
               and x['text']==exact for x in result['explanation_ownership'])


@pytest.mark.parametrize('case',['actual5-1/native_6h','actual5-2/native_6h'])
def test_work_decision_preview_restores_retrieved_age_window_without_adopting_protocol(case):
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    root=ROOT/'reports/development/20261208_answer_ownership01'
    requests={r['case_id']:r for r in map(json.loads,(root/'repair_payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    answers={r['case_id']:r for r in map(json.loads,(root/'publication_complete/answers.jsonl').read_text(encoding='utf8').splitlines())}
    r=requests[case];raw=answers[case]['output']
    old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v2')
    new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v3')
    assert new['generated']==old['generated']==raw
    assert new['checked_work_conclusions']==old['checked_work_conclusions']
    assert new['source_window_context'][0]['relation']=='BEFORE_SOURCE_WINDOW'
    assert not new['source_window_context'][0]['can_authorize_work']
    assert '16 ngày sau gieo còn trước mốc này' in new['main_answer']
    assert '17 – 20 ngày sau gieo' in new['main_answer']
    assert any(c['evidence_id']=='K5' for c in new['source_cards'])
    assert 'A5' in new['published_fact_ids'] and set(old['published_fact_ids'])<=set(new['published_fact_ids'])
    assert 'Phần còn lại của khoảng hỏi chưa đủ dữ liệu mưa' not in new['main_answer']
    assert '01:00 07/12–07:00 07/12: 1,57 mm' in new['main_answer']
    assert all(c in new['main_answer'] for c in new['server_published_constraints'])
    assert not new['action_authorized'] and not new['serving_changed']


def test_clock_written_with_gio_cannot_authorize_work_from_a_drought_source():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['CONF-01-cai_cuc'];raw=deepcopy(answers[r['case_id']]['output'])
    raw['sections'][0]['proposal']['text']='Việc bố trí tưới trong khoảng từ 22 giờ đến 2 giờ áp dụng khi khô hạn.'
    with pytest.raises(ValueError,match='CLOCK_NOT_ACTION_PERMISSION'):
        render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')


def test_answer_first_retains_reported_calendar_and_multiday_rain_outlook_in_main():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation()
    r=requests['spray_near_harvest/parsed_request'];raw=deepcopy(answers[r['case_id']]['output'])
    raw['sections'][0]['proposal']=dict(text='Bạn cần đối chiếu thời gian cách ly trước khi phun.',evidence_ids=['G1','G2'])
    out=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    assert 'Ngày thu hoạch dự kiến đã ghi nhận là 07/12/2026' in out['main_answer']
    assert '50–60 ngày' not in out['main_answer'] and '50–60 ngày' in out['answer']
    r=requests['sowing_outlook/parsed_request'];out=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],answers[r['case_id']]['output'],presentation='answer-first-v1')
    assert '57 khoảng có mưa dự báo' in out['main_answer'] and '342 giờ' in out['main_answer']
    assert 'cường độ mưa' in out['main_answer']


def test_fertilizer_lead_preserves_topdress_event_instead_of_model_paraphrase():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    requests,answers=_last_full_generation();r=requests['actual5-1/native_6h'];raw=deepcopy(answers[r['case_id']]['output'])
    raw['sections'][0]['proposal']['text']='Bạn có thể bón sau lần bón phân đầu từ 10 đến 15 ngày.'
    out=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    assert out['main_answer'].startswith('**Bón / tưới phân** Nếu cây đã đến lần bón')
    assert 'Thúc 2: Sau thúc 1: 10-15 ngày' in out['main_answer']
    assert 'bón phân đầu' not in out['main_answer'] and out['generated']==raw
    assert out['main_answer'].count('ngừng bón đạm')==1
    assert out['source_constrained_leads'][0]['owner']=='SERVER_EXISTING_CHECKED_CONDITIONAL_OPTION'


@pytest.mark.parametrize('case',['drainage_work/parsed_request','spray_and_water/parsed_request',
    'actual5-1/native_6h','actual5-2/native_6h','transplant_work/parsed_request','CONF-01-ngo'])
def test_single_owner_presentation_preserves_full_details_and_source_conditions(case):
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    root=ROOT/'reports/development/20261208_answer_first01'
    requests={r['case_id']:r for r in map(json.loads,(root/'final_payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    answers={r['case_id']:r for r in map(json.loads,(root/'publication_final/answers.jsonl').read_text(encoding='utf8').splitlines())}
    r=requests[case];raw=answers[case]['output'];old=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v1')
    new=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw,presentation='answer-first-v2')
    assert new['source_cards']==old['source_cards'] and new['published_fact_ids']==old['published_fact_ids']
    assert new['generated']==old['generated']==raw and not new['action_authorized']
    for paragraph in new['explanation_ownership']:
        assert paragraph['text'] in new['answer'] and paragraph['text'] not in new['main_answer']
    assert all(text in new['answer'] for text in old['detailed_fact_statements'])
    assert all(s in new['main_answer'] for s in new['server_published_constraints'])
    if case=='actual5-1/native_6h':
        assert '10–15 ngày sau lần đó' in new['main_answer'] and 'không phải số ngày sau gieo' in new['main_answer']
    if case in {'actual5-2/native_6h','transplant_work/parsed_request'}:
        assert 'không tính lá mầm' in new['main_answer']
        assert new['plain_language_terms'][-1]['scope']=='BOTANICAL_TERM_ONLY_NOT_LEAF_COUNT_FROM_CROP_AGE_OR_WORK_PERMISSION'


def test_completed_generation_retains_new_information_and_all_old_constraints():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    root=ROOT/'reports/development/20261208_full_work_generation01'
    requests=[json.loads(x) for x in (root/'payloads02/requests.jsonl').read_text(encoding='utf8').splitlines()]
    old={r['case_id']:r for r in map(json.loads,(ROOT/'reports/development/20261207_weather_work_reasoning01/run02/payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    assert len(requests)==24
    added=0
    for r in requests:
        if r['prepared']['source_only_unchanged']:
            assert r['prepared']==old[r['case_id']]['prepared']
            continue
        before={c['operation_id']:c for c in old[r['case_id']]['plan']['work_conclusions']}
        for c in r['plan']['work_conclusions']:
            assert set(before[c['operation_id']]['mandatory_constraint_ids'])<=set(c['mandatory_constraint_ids'])
        for a in r['plan']['source_completion_assessments']:
            selected=next(x for x in r['packet']['selected_operations'] if x['operation']['operation_id']==a['operation_id'])
            assert a['evidence_id'] in selected['claims']
            assert selected['claims'][a['evidence_id']]['source_statement']==a['quote']
            added+=1
        if r.get('prior_record'):
            result=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],r['prior_record']['output'])
            for text in result['deferred_weather_details']:
                assert text in result['answer'] and text not in result['main_answer']
            if r['case_id']=='water_work/native_6h':
                assert 'buổi sáng' in result['main_answer']
                assert 'Nguồn đang dùng chưa chỉ ra một giờ tưới' not in result['main_answer']
    assert added==5


def test_conditional_source_list_keeps_its_governing_clause():
    from app.services.agronomy.work_conclusion import _source_fragments
    quote='không phun thuốc khi gió quá mạnh, trời sắp mưa, trời nắng gắt'
    parts=_source_fragments(quote)
    assert len(parts)==1 and parts[0]['text']==quote


def test_phi_disjunction_is_rejected_and_mandatory_card_does_not_depend_on_model_citation():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    root=ROOT/'reports/development/20261208_full_work_generation01'
    requests={r['case_id']:r for r in map(json.loads,(root/'recovery_payloads/requests.jsonl').read_text(encoding='utf8').splitlines())}
    answers={r['case_id']:r for r in map(json.loads,(root/'recovery_execution/answers.jsonl').read_text(encoding='utf8').splitlines())}
    case='spray_and_water/parsed_request';r=requests[case];raw=deepcopy(answers[case]['output'])
    with pytest.raises(ValueError,match='PHI_DISJUNCTION'):
        render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)
    raw['sections'][1]['proposal']['text']=raw['sections'][1]['proposal']['text'].replace(
        'sắp đến ngày thu hoạch hoặc không đảm bảo','sắp đến ngày thu hoạch và không đảm bảo')
    assert render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)['action_authorized'] is False
    case='spray_near_harvest/parsed_request';r=requests[case];raw=deepcopy(answers[case]['output'])
    raw['sections'][0].update(proposal=dict(text='Tài liệu lưu ý tránh phun khi gió quá mạnh.',evidence_ids=['G1']),
                              source_explanation=None,soil_note=None)
    raw['follow_up_question']='Cần đối chiếu thời gian cách ly của đúng thuốc với ngày thu hoạch.'
    result=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)
    phi=r['plan']['claims']['G2']['source_statement']
    assert any(c['quote']==phi for c in result['source_cards'])
    assert phi in result['answer']


def test_reported_harvest_date_is_context_not_phi_or_an_interchangeable_forecast_date():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    root=ROOT/'reports/development/20261208_full_work_generation01';case='spray_near_harvest/parsed_request'
    r=next(x for x in map(json.loads,(root/'repair_payloads/requests.jsonl').read_text(encoding='utf8').splitlines()) if x['case_id']==case)
    raw=next(x for x in map(json.loads,(root/'repair_execution/answers.jsonl').read_text(encoding='utf8').splitlines()) if x['case_id']==case)['output']
    assert '07/12/2026' in render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)['main_answer']
    rendered=render_conclusion_expression(r['prepared'],r['plan'],r['packet'],raw)
    assert rendered['calendar_background_in_source_cards']
    assert 'leaf lettuce is ready' not in rendered['main_answer']
    assert 'leaf lettuce is ready' in rendered['answer']
    assert 'thời gian cách ly' in rendered['main_answer']
    changed=deepcopy(raw)
    changed['sections'][0]['proposal']['text']=changed['sections'][0]['proposal']['text'].replace('07/12/2026','08/12/2026')
    with pytest.raises(ValueError,match='CALENDAR_DATE_CHANGED'):
        render_conclusion_expression(r['prepared'],r['plan'],r['packet'],changed)


@lru_cache
def inputs():
    def rows(path):
        return {r['case_id']:r for r in (json.loads(l) for l in (ROOT/path).read_text(encoding='utf8').splitlines())}
    return (rows('reports/development/20261207_checked_work_generation01/run02/contexts.jsonl'),
            rows('reports/development/20261207_checked_propositions01/run03/plans.jsonl'))


def compile_case(case):
    contexts, plans = inputs()
    return compile_work_conclusions(contexts[case]['prepared'], plans[case]['plan'])


@pytest.mark.parametrize('case', list(inputs()[0]))
def test_entire_frozen24_preserves_input_and_compiles_without_provider(case):
    contexts, plans = inputs();p=deepcopy(contexts[case]['prepared']);parent=deepcopy(plans[case]['plan'])
    oldp, oldplan = deepcopy(p), deepcopy(parent)
    result=compile_work_conclusions(p,parent)
    assert p==oldp and parent==oldplan and not result['serving_changed']
    if result['source_only_unchanged']:
        assert result['plan']==parent and result['selection'] is None
        return
    new=result['plan'];assert new['parent_plan_sha256']==parent['plan_sha256']
    assert new['claims']==parent['claims'] and new['rainfall_amount_comparisons']==parent['rainfall_amount_comparisons']
    packet=build_checked_expression_packet(p,new,result['selection'])
    view=conclusion_expression_view(packet,new)
    assert len(view['selected_operations'])==len(parent['operations'])
    for op in view['selected_operations']:
        conclusion=op['checked_work_conclusion']
        assert not conclusion['action_authorized'] and not conclusion['soil_input_required']
        assert conclusion['candidate_id']==parent['requested_option_id']
        assert len(conclusion['primary_source_ids'])<=1
        assert set(conclusion['primary_source_ids'])<=set(op['source_prose_ids'])
        assert conclusion['weather_fact_ids']


def test_transplant_age_matches_but_no_leaf_observation_or_protocol_merge():
    r=compile_case('transplant_work/parsed_request');c=r['conclusions'][0]
    assert c['age_relation']=='WITHIN_SOURCE_WINDOW' and c['age_start_days']==23
    assert c['primary_source_ids']==['K1']
    assert c['unverified_application_predicates']['K1']['true_leaf_count']==[4,5,6]
    assert any(x['id']=='K6' and x['reason']=='ALTERNATIVE_PROTOCOL_NOT_MERGED' for x in c['excluded_action_sources'])
    assert 'K6' not in r['selection']['choices'][0]['source_ids']
    assert c['weather_fit']=='NOT_PROVEN_BY_AMOUNT_OR_POINT_VALUES'


def test_drainage_routine_not_recovery_and_sowing_risk_not_permission():
    drainage=compile_case('drainage_work/parsed_request')
    assert drainage['conclusions'][0]['primary_source_ids']==['K3']
    assert set(drainage['selection']['choices'][0]['source_ids']).isdisjoint({'K1','K2'})
    sowing=compile_case('sowing_outlook/parsed_request')
    c=sowing['conclusions'][0]
    assert c['verdict']=='RISK_INFORMATION_NOT_WORK_PERMISSION'
    assert c['information_source_ids'] and not c['primary_source_ids']
    assert sowing['selection']['choices'][0]['mode']=='INFORMATION_ONLY'
    assert sowing['plan']['conclusion_lane_changes']
    assert c['age_start_days'] is None


def test_lost_selection_is_not_retried_new_deterministic_boundary_is_explicit():
    r=compile_case('actual5-1/native_6h')
    assert r['selection']['choices'][0]['mode']=='CONDITIONAL_GUIDANCE'
    assert r['conclusions'][0]['age_relation']=='NO_COMPARABLE_AGE_WINDOW'
    # Days since previous feeding must never become days since sowing.
    assert r['conclusions'][0]['age_is_not_observed_stage']


def test_harvest_calendar_is_not_primary_action_and_research_is_not_practice():
    c=compile_case('harvest_work/parsed_request')['conclusions'][0]
    assert c['primary_source_ids']==['K6']
    assert c['calendar_relations'][0]['relation']=='WITHIN_SOURCE_WINDOW'
    assert c['calendar_relations'][0]['age_start_days']==31
    assert c['calendar_relations'][0]['age_min_days']==30
    assert c['calendar_relations'][0]['age_max_days']==40
    assert not c['calendar_relations'][0]['can_authorize_work']
    assert c['supplementary_information_ids']==['K3']
    assert any(x['id']=='K3' and x['reason']=='DESCRIPTIVE_SOURCE_NOT_WORK_ACTION' for x in c['excluded_action_sources'])
    mustard=compile_case('CONF-01-cai_xanh')['conclusions'][0]
    assert mustard['primary_source_ids']==['K2']
    assert any(x['id']=='K1' and x['reason']=='RESEARCH_PROTOCOL_NOT_GENERAL_ACTION_GUIDANCE' for x in mustard['excluded_action_sources'])


@pytest.mark.parametrize('age,basis,expected', [(23,'DAS','WITHIN_SOURCE_WINDOW'),
    (13,'DAS','BEFORE_SOURCE_WINDOW'),(30,'DAS','AFTER_SOURCE_WINDOW'),
    (23,'DAT','AGE_ORIGIN_UNKNOWN_OR_DIFFERENT'),(None,'DAS','AGE_UNKNOWN')])
def test_age_predicates_have_matching_origin_and_do_not_change_reference(age,basis,expected):
    claim=dict(trigger=dict(age_min_days=20,age_max_days=25,age_basis='DAS'))
    assert _age_check(claim,dict(age_start_days=age,age_end_days=age),dict(age_basis=basis))==expected


def test_tampered_parent_or_context_cannot_authorize_choice():
    contexts, plans=inputs();case='transplant_work/parsed_request'
    p=deepcopy(contexts[case]['prepared']);parent=deepcopy(plans[case]['plan'])
    parent['claims']['K1']['trigger']['true_leaf_count']=[3,4]
    with pytest.raises(ValueError,match='PARENT_PLAN_CHANGED'):compile_work_conclusions(p,parent)
    parent=deepcopy(plans[case]['plan']);p['context']['question']='other'
    with pytest.raises(ValueError,match='CONTEXT_CHANGED'):compile_work_conclusions(p,parent)


def test_cross_crop_and_unobserved_flood_are_excluded_even_if_lane_corrupted():
    contexts,plans=inputs();case='drainage_work/parsed_request'
    parent=deepcopy(plans[case]['plan']);op=parent['options'][0]['relations']['work-1']
    op['conditional_guidance_ids']+=['K1','K2']
    parent['claims']['K3']['crop_id']='xa_lach'
    parent.pop('plan_sha256');parent['plan_sha256']=digest(parent)
    r=compile_work_conclusions(contexts[case]['prepared'],parent);c=r['conclusions'][0]
    assert not c['primary_source_ids']
    assert {x['reason'] for x in c['excluded_action_sources']}=={'SOURCE_CONTEXT_MISMATCH','OBSERVED_EVENT_NOT_ESTABLISHED'}


@pytest.mark.parametrize('kind', ['mixed_protocol','soil_gate','cutoff_phi','invented_observation','source_dropped'])
def test_conclusion_renderer_blocks_actual_failure_mechanisms(kind):
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    case='actual5-2/native_6h' if kind=='cutoff_phi' else 'transplant_work/parsed_request'
    contexts,_=inputs();r=compile_case(case);p=contexts[case]['prepared']
    packet=build_checked_expression_packet(p,r['plan'],r['selection'])
    source=r['conclusions'][0]['primary_source_ids'][0]
    text={'mixed_protocol':'Có thể cấy khi cây có 4–6 lá thật hoặc ít nhất 3–4 lá thật.',
          'soil_gate':'Nếu đất không đọng nước, có thể cấy.',
          'cutoff_phi':'Ngừng bón đạm theo thời gian cách ly của thuốc.',
          'invented_observation':'Cây đã có 4–6 lá thật nên đem cấy.',
          'source_dropped':'Có thể cân nhắc đem cấy.'}[kind]
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(text=text,
        evidence_ids=['N1'] if kind=='source_dropped' else [source]),source_explanation=None,soil_note=None)],follow_up_question=None)
    with pytest.raises(ValueError):render_conclusion_expression(p,r['plan'],packet,draft)


def test_conditional_leaf_reference_and_all_source_cards_are_published():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    contexts,_=inputs();case='transplant_work/parsed_request';r=compile_case(case);p=contexts[case]['prepared']
    packet=build_checked_expression_packet(p,r['plan'],r['selection'])
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Có thể cân nhắc cấy theo mốc tuổi của quy trình; khi cây có 4–6 lá thật, rễ khỏe và không bị sâu bệnh.',
        evidence_ids=['K1']),source_explanation=None,soil_note=None)],follow_up_question=None)
    result=render_conclusion_expression(p,r['plan'],packet,draft)
    assert result['checked_work_conclusions'][0]['age_relation']=='WITHIN_SOURCE_WINDOW'
    assert '20–25' in result['answer'] and '23 ngày' in result['answer']
    assert any(card['quote'].startswith('Cây con sau gieo') for card in result['source_cards'])
    assert not result['serving_changed']


def test_calendar_source_complements_action_without_becoming_harvest_readiness():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    contexts,_=inputs();case='harvest_work/parsed_request';r=compile_case(case);p=contexts[case]['prepared']
    packet=build_checked_expression_packet(p,r['plan'],r['selection'])
    view=conclusion_expression_view(packet,r['plan'])
    refs={s['id']:s for s in view['selected_operations'][0]['source_references']}
    assert refs['K3']['role']=='SOURCE_INFORMATION' and refs['K6']['role']=='CONDITIONAL_GUIDANCE'
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Khi rau đã đạt độ thu hoạch, thu hái nhẹ tay và loại bỏ lá già, lá bị sâu bệnh để hạn chế dập nát.',
        evidence_ids=['K6']),source_explanation=None,soil_note=None)],follow_up_question=None)
    rendered=render_conclusion_expression(p,r['plan'],packet,draft)
    assert '31 ngày' in rendered['server_calendar_statements'][0]
    assert '30–40' in rendered['server_calendar_statements'][0]
    assert 'chưa xác nhận' in rendered['server_calendar_statements'][0]
    assert any(c['evidence_id']=='K3' for c in rendered['source_cards'])


def test_source_phase_not_reused_for_ongoing_irrigation_and_exact_soil_spans():
    from app.services.agronomy.work_conclusion import _source_fragments
    r=compile_case('CONF-01-cai_cuc');c=r['conclusions'][0]
    assert 'K3' not in c['primary_source_ids']
    assert any(x['id']=='K3' and x['reason']=='SOURCE_EVENT_NOT_REQUESTED_OPERATION' for x in c['excluded_action_sources'])
    text='Thường xuyên tưới nước cho cây đảm bảo độ ẩm đất, cây không cần nhiều nước nên không nên tưới quá nhiều nước.'
    spans=_source_fragments(text)
    assert spans[0]['role']=='SUPPLEMENTARY_SOIL_CONTEXT'
    assert spans[1]['role']=='SOURCE_WORK_INFORMATION'
    assert all(text[s['start']:s['end']]==s['text'] for s in spans)
    contexts,_=inputs();case='water_work/native_6h';r=compile_case(case)
    packet=build_checked_expression_packet(contexts[case]['prepared'],r['plan'],r['selection'])
    view=conclusion_expression_view(packet,r['plan']);source=view['selected_operations'][0]['source_references'][0]
    assert 'độ ẩm đất' not in source['source_statement']
    assert source['supplementary_source_fragments']
    assert 'độ ẩm đất' in packet['selected_operations'][0]['claims'][source['id']]['source_statement']


def test_soil_if_condition_is_never_removed_to_create_unconditional_action():
    from app.services.agronomy.work_conclusion import _source_fragments
    text='Nếu đất khô, có thể tưới bổ sung cho cây.'
    spans=_source_fragments(text)
    assert spans==[dict(start=0,end=len(text),text=text,role='CONDITIONAL_SOURCE_INFORMATION')]


def test_question_focus_exact_spans_not_a_partial_table_recipe_or_lost_condition():
    from app.services.agronomy.work_conclusion import _focused_fragments
    contexts,_=inputs()
    for case in ['actual5-2/native_6h','drainage_work/parsed_request']:
        r=compile_case(case);p=contexts[case]['prepared']
        packet=build_checked_expression_packet(p,r['plan'],r['selection'])
        view=conclusion_expression_view(packet,r['plan'])
        source=view['selected_operations'][0]['source_references'][0]
        original=packet['selected_operations'][0]['claims'][source['id']]['source_statement']
        assert all(original[f['start']:f['end']]==f['text'] for f in
            source['source_fragments']+source['supplementary_source_fragments']+source['other_context_fragments'])
        if case.startswith('actual5'):
            assert source['source_statement']=='Khi cây có 1-2 lá thật tiến hành bón thúc 1'
            assert 'bảng' in original and 'bảng' not in source['source_statement']
        else:
            assert 'vệ sinh' not in source['source_statement'] and 'thoát nước' in source['source_statement']
    # A condition on drainage cannot be dropped because it mentions another task.
    text='Sau khi vệ sinh đồng ruộng, không mở rãnh nếu chưa kiểm tra an toàn.'
    assert all(f['role']!='OTHER_WORK_CONTEXT_NOT_MAIN_ANSWER' for f in _focused_fragments(text,'DRAINAGE'))
    soil='Nếu đất khô, có thể tưới bổ sung.'
    assert _focused_fragments(soil,'IRRIGATION')==[dict(start=0,end=len(soil),text=soil,role='CONDITIONAL_SOURCE_INFORMATION')]


def test_sowing_saved_horizon_is_not_lost_or_promoted_to_a_work_date():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    contexts,_=inputs();case='sowing_outlook/parsed_request';p=contexts[case]['prepared'];r=compile_case(case)
    horizon=r['plan']['horizon_evidence'];assert len(horizon)==14
    assert {h['id'] for h in horizon}=={'N'+str(n) for n in range(2,16)}
    assert all(not h['can_authorize_work'] for h in horizon)
    assert r['selection']['choices'][0]['candidate_id']==r['plan']['requested_option_id']
    packet=build_checked_expression_packet(p,r['plan'],r['selection']);view=conclusion_expression_view(packet,r['plan'])
    assert view['checked_horizon_evidence']==horizon
    assert view['selected_operations'][0]['question_contract']['requested_outcome']=='RAIN_OUTLOOK_AND_SOWING_RISK'
    id=r['conclusions'][0]['information_source_ids'][0]
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Ngò rí chịu úng kém; cần chú ý thoát nước khi có mưa lớn kéo dài.',evidence_ids=[id]),
        source_explanation=None,soil_note=None)],follow_up_question=None)
    rendered=render_conclusion_expression(p,r['plan'],packet,draft)
    assert rendered['server_outlook_statements']==horizon
    assert all(h['text'] in rendered['answer'] for h in horizon)
    bad=deepcopy(r['plan']);bad['horizon_evidence'][0]['text']='Mưa đã xác nhận gây úng.'
    with pytest.raises(ValueError,match='OUTLOOK_PLAN_EVIDENCE_CHANGED|ROLE_EXPRESSION_PLAN_CHANGED'):
        render_conclusion_expression(p,bad,packet,draft)


def test_named_source_principle_in_followup_is_not_a_dose_exemption():
    from app.services.agronomy.reference_rag import _unbound_followup_numbers
    selected={'op':dict(claims={'G':dict(kind='SOURCE_CONDITIONAL_REFERENCE',source_statement='Sử dụng theo phương pháp 4 đúng.')})}
    assert not _unbound_followup_numbers('Bạn đã đọc hướng dẫn theo phương pháp 4 đúng chưa?',selected)
    assert _unbound_followup_numbers('Theo 4 đúng, pha 4 lít nước được không?',selected)
    assert _unbound_followup_numbers('Theo 3 đúng được không?',selected)
    assert _unbound_followup_numbers('Theo 4 đúng được không?',{})


def test_method_and_requested_clock_never_prove_permission_for_that_clock():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    contexts,_=inputs();p=contexts['CONF-01-xa_lach']['prepared'];r=compile_case('CONF-01-xa_lach')
    packet=build_checked_expression_packet(p,r['plan'],r['selection'])
    draft=dict(sections=[dict(operation_id='work-1',proposal=dict(
        text='Bạn có thể bố trí tưới xà lách từ 22:00 ngày 03/12/2026 đến 02:00 ngày 04/12/2026.',
        evidence_ids=['K3','N1']),source_explanation=None,soil_note=None)],follow_up_question=None)
    with pytest.raises(ValueError,match='CONCLUSION_REQUESTED_CLOCK_NOT_ACTION_PERMISSION'):
        render_conclusion_expression(p,r['plan'],packet,draft)
    # Stating the requested clock does not promise it is suitable.
    draft['sections'][0]['proposal']['text']='Khoảng bạn hỏi: 22:00 ngày 03/12/2026–02:00 ngày 04/12/2026. Khi tưới, nên tưới nhẹ nhàng để tránh dập lá.'
    assert render_conclusion_expression(p,r['plan'],packet,draft)['main_answer']


def test_actual_age_comparison_and_material_question_false_positives_are_fixed_without_rewriting_raw():
    from app.services.agronomy.work_conclusion import render_conclusion_expression
    contexts,_=inputs()
    for case in ['transplant_work/parsed_request','spray_unspecified/parsed_request']:
        r=compile_case(case);p=contexts[case]['prepared'];packet=build_checked_expression_packet(p,r['plan'],r['selection'])
        text='Cây 23 ngày sau gieo nằm trong mốc 20–25 ngày của nguồn; khi cây có 4–6 lá thật và rễ khỏe có thể cân nhắc đem cấy.' if case.startswith('transplant') else 'Bạn định phun loại nào?'
        ids=['K1','N1','A1'] if case.startswith('transplant') else ['N1']
        draft=dict(sections=[dict(operation_id='work-1',proposal=dict(text=text,evidence_ids=ids),source_explanation=None,soil_note=None)],follow_up_question=None)
        original=deepcopy(draft);rendered=render_conclusion_expression(p,r['plan'],packet,draft)
        assert draft==original and rendered['generated']==original
        if case.startswith('spray'):
            assert 'phun nước, phân bón lá hay thuốc bảo vệ thực vật' in rendered['main_answer']
            assert rendered['server_material_validation_carrier_supplied']


@pytest.mark.parametrize('model',['gemini-3.1-flash-lite','gemini-3.5-flash-lite'])
def test_new_boundary_executor_and_cache_cover19_without_selection_or_retries(monkeypatch,model):
    from app.core.config import Settings
    from app.services.llm import gemini
    from app.services.agronomy.reference_rag import RoleCheckedWorkExpression
    from pipelines import development_evaluation as evaluator
    calls=[]
    class Client:
        def __init__(self):
            self.settings=Settings(_env_file=None);self.attempt_log=[];self.model_used=None
        async def express_role_checked_operations(self,prompt):
            view=json.loads(prompt.split('\nINPUT:\n',1)[1]);calls.append(view)
            self.attempt_log.append(dict(category='success',model='TEST_NOT_PROVIDER'))
            self.model_used='TEST_NOT_PROVIDER';sections=[]
            clarify=False
            for op in view['selected_operations']:
                ids=op['checked_work_conclusion']['primary_source_ids'] or op['source_prose_ids'] or op['question_context_prose_ids']
                clarify|=op['choice']['mode']=='CLARIFY_MATERIAL'
                labels=[s['id'] for s in op['source_references'] if isinstance(s.get('trigger'),dict)
                    and s['trigger'].get('phase')=='LABEL_DEPENDENCY' and s['trigger'].get('material')=='pesticide']
                sections.append(dict(operation_id=op['operation']['operation_id'],proposal=dict(
                    text='Thông tin tài liệu được trình bày theo phạm vi công việc đang hỏi.',evidence_ids=ids[:1]),
                    source_explanation=dict(text='Giữ điều kiện thời gian cách ly theo nhãn.',evidence_ids=labels) if labels else None,soil_note=None))
            return RoleCheckedWorkExpression.model_validate(dict(sections=sections,
                follow_up_question='Bạn định phun nước, phân bón lá hay thuốc bảo vệ thực vật?' if clarify else None))
    monkeypatch.setattr(gemini,'GeminiClient',Client)
    with tempfile.TemporaryDirectory(dir=ROOT/'reports') as folder:
        root=Path(folder);contexts=ROOT/'reports/development/20261207_checked_work_generation01/run02'
        plans=ROOT/'reports/development/20261207_checked_propositions01/run03'
        consent=root/'consent.json'
        evaluator.write(consent,dict(provider='Google Gemini',model=model,
            max_http_requests=19,contexts_manifest_sha256=evaluator.sha(contexts/'manifest.json'),
            plans_manifest_sha256=evaluator.sha(plans/'manifest.json'),expression_view='work-conclusion-v1',
            user_confirmation='TEST_ONLY_NOT_PROVIDER_AUTHORIZATION',serving_changed=False))
        prep=evaluator.work_conclusion_prepare(root/'payloads',contexts,plans,consent)
        assert prep['ready']==19 and prep['controls']==5
        summary=evaluator.checked_expression_run(root/'run',root/'payloads',consent)
        assert len(calls)==summary['http_requests']==19
        assert summary['statuses']=={'ADMITTED':19,'UNCHANGED_SOURCE_ONLY_CONTROL':5}
        replay=evaluator.checked_expression_revalidate(root/'cache',root/'run',root/'payloads')
        assert replay['new_http_requests']==0 and len(calls)==19
        assert replay['status_changes']==[]
        baseline=root/'baseline';baseline.mkdir()
        rows=evaluator.json_rows(root/'run/answers.jsonl')
        (baseline/'paired_drafts.jsonl').write_text('\n'.join(json.dumps(dict(case_id=r['case_id'],
            after_raw_output=r.get('output'),model='OTHER_TEST_MODEL')) for r in rows)+'\n',encoding='utf8')
        evaluator.seal_output(baseline,{})
        audit=evaluator.checked_expression_audit(root/'audit',root/'run',root/'payloads',baseline)
        assert audit['same_model_raw_pairs']==0 and audit['cross_or_unknown_model_raw_pairs']==19
        with pytest.raises(ValueError,match='Do not rerun'):
            evaluator.checked_expression_run(root/'run',root/'payloads',consent)

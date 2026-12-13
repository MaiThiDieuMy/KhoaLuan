"""Reviewed-span retrieval contracts; source reviews are not independent gold."""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import gzip
import json

import pytest

from app.services.agronomy.work_dossier import compile_work_components, supplement_work_context
from app.services.agronomy.reference_rag import validate_generation


ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/'reports/development/20261207_work_evidence_completion01'


def load(path):return json.loads(Path(path).read_text(encoding='utf8'))


def inputs():return load(REPORT/'source_texts.json'),load(REPORT/'component_reviews.json')['records']


@lru_cache
def library():return compile_work_components(*inputs())


@lru_cache
def cases():
    contexts=[json.loads(l) for l in (ROOT/'reports/development/20261207_growth_source_binding01/run02/paired_contexts.jsonl').read_text(encoding='utf8').splitlines()]
    result={}
    for cohort,part in [('core14','core_after01'),('secondary10','secondary_after01')]:
        folder=ROOT/'reports/development/20261206_work_answer_results01'/part
        for row in map(json.loads,(folder/'answers.jsonl').read_text(encoding='utf8').splitlines()):
            if row['variant']!='primary_hybrid_generation':continue
            ctx=next(r['context'] for r in contexts if r['cohort']==cohort and r['case_id']==row['case_id'])
            raw=json.loads(gzip.decompress((folder/row['raw_http_path']).read_bytes()))
            result[row['case_id']]=(ctx,raw['sources'])
    return result


def enrich(case):return supplement_work_context(*cases()[case],library())


def synthetic(crop,tasks,material=None,method=None):
    """Routing-only fixture, no agronomic measurements or label correctness."""
    return dict(request_focus='WEATHER_AWARE_WORK_PLANNING',
        evidence=[dict(id='C',kind='CROP_CONTEXT',text=json.dumps(dict(crop=crop,planting_method=method)))],
        work_answer_contract=dict(requested_tasks=tasks,spray_kind=material,task_evidence={}))


def test_seven_exact_components_have_offsets_conditions_scope_and_no_promotion():
    assert len(library())==7
    for c in library():
        a,b=c['source_span']['start'],c['source_span']['end']
        assert c['source']['text'][a:b]==c['review']['quote']
        assert c['review']['scope_quote'] in c['source']['scope_text']
        assert c['review']['conditions'] and not c['action_authorized'] and not c['serving_eligible']
        assert c['source']['rights_status']=='RIGHTS_REVIEW_REQUIRED'


@pytest.mark.parametrize('change',['quote','text_hash','scope','phase','duplicate','product_label','numeric_threshold'])
def test_unbound_source_components_are_rejected(change):
    texts,reviews=inputs()
    if change=='quote':reviews[0]['quote']='unseen source sentence'
    if change=='text_hash':texts['hcm_spray']['text']+='changed'
    if change=='scope':reviews[0]['scope_quote']='unseen crop scope'
    if change=='phase':reviews[0]['phase']='AUTOMATIC_APPROVAL'
    if change=='duplicate':reviews.append(deepcopy(reviews[0]))
    if change=='product_label':reviews[0]['no_product_label']=False
    if change=='numeric_threshold':reviews[0]['no_numeric_weather_threshold']=False
    with pytest.raises(ValueError):compile_work_components(texts,reviews)


def test_frozen_24_contexts_only_four_gain_guidance_and_all_old_content_stays_exact():
    changed=[]
    for key,(ctx,sources) in cases().items():
        before=deepcopy((ctx,sources));result=supplement_work_context(ctx,sources,library())
        assert (ctx,sources)==before
        assert result['context']['evidence'][:len(ctx['evidence'])]==ctx['evidence']
        assert result['sources'][:len(sources)]==sources
        for field,value in ctx.items():
            if field not in {'evidence','work_answer_contract'}:assert result['context'][field]==value
        if result['selected']:changed.append(key)
        else:assert result['context']==ctx and result['sources']==sources
    assert len(cases())==24
    assert set(changed)=={'spray_pesticide/native_6h','spray_and_water/parsed_request','spray_near_harvest/parsed_request','spray_foliar/parsed_request'}


@pytest.mark.parametrize('key',['spray_pesticide/native_6h','spray_and_water/parsed_request','spray_near_harvest/parsed_request'])
def test_pesticide_weather_and_phi_reference_not_foliar_or_product_permission(key):
    result=enrich(key)
    assert len(result['selected'])==2
    assert {r['phase'] for r in result['selected']}=={'WEATHER_SELECTION','LABEL_DEPENDENCY'}
    ctx=result['context'];assert 'G1' in ctx['work_answer_contract']['task_evidence']['SPRAY']['primary_evidence_ids']
    assert 'G2' in ctx['work_answer_contract']['task_evidence']['SPRAY']['dependency_evidence_ids']
    assert not result['product_label_coverage'] and not result['numeric_weather_limits_added']
    assert all('gialai' not in r['source']['source_url'] for r in result['selected'])


def test_foliar_guidance_cannot_be_replaced_by_root_fertigation_aftercare():
    result=enrich('spray_foliar/parsed_request')
    assert len(result['selected'])==2
    assert all(r['phase']!='AFTERCARE' for r in result['selected'])
    bodies=[json.loads(e['text']) for e in result['context']['evidence'] if e['id'].startswith('G')]
    assert all(json.loads(b['trigger_conditions_json'])['material']=='foliar_fertilizer' for b in bodies)


@pytest.mark.parametrize('key',['spray_water/parsed_request','spray_unspecified/parsed_request'])
def test_water_and_unknown_material_never_receive_chemical_spray_guidance(key):
    result=enrich(key);assert not result['selected']
    assert result['context']==cases()[key][0]


def test_source_only_and_unrelated_work_are_not_polluted_by_new_sources():
    controls=[key for key in cases() if key.startswith('CONF-15')]
    assert len(controls)==5 and all(enrich(key)['source_only_unchanged'] for key in controls)
    for key in ['actual5-1/native_6h','water_work/native_6h','drainage_work/parsed_request','harvest_work/parsed_request','sowing_outlook/parsed_request','transplant_work/parsed_request']:
        assert not enrich(key)['selected']


def test_aftercare_keeps_conflicting_protocol_times_separate_by_crop_and_method():
    water=supplement_work_context(synthetic('rau_muong',['FERTILIZATION']),[],library())
    leafy=supplement_work_context(synthetic('xa_lach',['FERTILIZATION']),[],library())
    assert len(water['selected'])==len(leafy['selected'])==1
    assert water['selected'][0]['conditional_application_method'] and leafy['selected'][0]['conditional_application_method']
    assert 'sáng hôm sau' in json.loads(water['context']['evidence'][-1]['text'])['action']
    assert 'ngay sau' in json.loads(leafy['context']['evidence'][-1]['text'])['action']
    foliar=supplement_work_context(synthetic('rau_muong',['FERTILIZATION','SPRAY'],'foliar_fertilizer'),[],library())
    assert not any(r['phase']=='AFTERCARE' for r in foliar['selected'])


@pytest.mark.parametrize('method,count',[('cutting',1),('direct_sowing',0),('transplant',0),(None,0)])
def test_cutting_aftercare_is_not_inferred_from_a_sowing_age_or_missing_method(method,count):
    result=supplement_work_context(synthetic('rau_muong',['CARE'],method=method),[],library())
    assert len(result['selected'])==count


def test_tampered_component_and_double_append_are_rejected():
    lib=deepcopy(library());lib[0]['review']['material']='water'
    with pytest.raises(ValueError,match='binding'):supplement_work_context(*cases()['spray_water/parsed_request'],lib)
    result=enrich('spray_pesticide/native_6h')
    with pytest.raises(ValueError,match='already exists'):supplement_work_context(result['context'],result['sources'],library())


def test_existing_generation_validator_resolves_new_ids_but_not_unknown_ids():
    result=enrich('spray_foliar/parsed_request');ctx=result['context']
    body=json.loads(next(e['text'] for e in ctx['evidence'] if e['id']=='G1'))
    generated=dict(paragraphs=[dict(text=body['action'],supports=[dict(evidence_id='G1')])],follow_up_question=None)
    assert validate_generation(ctx,generated)
    generated['paragraphs'][0]['supports'][0]['evidence_id']='G999'
    with pytest.raises(ValueError):validate_generation(ctx,generated)


def test_overlay_citations_bind_exact_document_version_span_and_retained_conditions():
    for key in ['spray_foliar/parsed_request','spray_pesticide/native_6h']:
        result=enrich(key)
        for entry in result['context']['evidence']:
            if not entry['id'].startswith('G'):continue
            body=json.loads(entry['text']);source=result['sources'][entry['citation']-1]
            assert source['chunk_id']==body['component_id']
            assert source['document_id']=='reviewed-version-'+body['source_raw_sha256']
            assert source['rights_status']==body['rights_status']=='RIGHTS_REVIEW_REQUIRED'
            assert json.loads(body['preconditions_json'])

"""Frozen graph/provenance regressions; these are not agronomic expert gold."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import tempfile

import pytest

from app.services.agronomy.reference_rag import digest
from app.services.agronomy.work_knowledge import (build_work_evidence_graph,
    verify_work_evidence_graph, query_work_evidence, validate_relation_catalog, combine_conditions)

ROOT = Path(__file__).resolve().parents[1]


@lru_cache
def inputs():
    def rows(name):
        return {r['case_id']: r for r in map(json.loads,(ROOT/name).read_text(encoding='utf8').splitlines())}
    requests = rows('reports/development/20261208_work_recommendations01/payloads/requests.jsonl')
    natives = rows('reports/development/20261207_native_work_candidates01/run01/candidates.jsonl')
    path = ROOT/'configs/rag_sources/work_weather_predicates_v1.json'
    parents = json.loads(path.read_text(encoding='utf8'))
    relations = json.loads((ROOT/'configs/rag_sources/work_relations_v1.json').read_text(encoding='utf8'))
    return requests, natives, relations, parents, hashlib.sha256(path.read_bytes()).hexdigest()


def arguments(case):
    requests,natives,relations,parents,sha=inputs();r=requests[case]
    return deepcopy((r['prepared'],r['plan'],natives[case]['plan'],relations,parents,sha))


@pytest.mark.parametrize('case',list(inputs()[0]))
def test_graph_preserves_all_frozen_questions_clocks_sources_and_source_only_controls(case):
    args=arguments(case);before=deepcopy(args);g=build_work_evidence_graph(*args)
    assert args==before and not g['serving_changed'] and not g['action_authorized']
    assert verify_work_evidence_graph(g,*args)
    if g['source_only_unchanged']:
        assert g['source_control']==args[1]
        return
    nodes={n['node_id']:n for n in g['nodes']}
    assert len(nodes)==len(g['nodes'])
    for e in g['edges']:
        assert e['subject'] in nodes and e['object'] in nodes
        for id in e['source_anchor_ids']:
            assert nodes[id]['kind']=='SOURCE_ANCHOR'
    for r in g['relation_checks']:
        assert r['condition_state']=='UNKNOWN' and not r['numeric_classification_available']
        assert not r['action_authorized'] and r['missing_requirements']


def test_compound_conditions_and_effect_each_retain_source_not_just_one_answer_citation():
    g=build_work_evidence_graph(*arguments('spray_foliar/parsed_request'))
    nodes={n['node_id']:n for n in g['nodes']}
    conditions=[n for n in nodes.values() if n['kind']=='SOURCE_CONDITION']
    assert {c['value']['term_quote'] for c in conditions}=={'trời nắng to','trời sắp mưa'}
    effects=[e for e in g['edges'] if e['relation']=='DESCRIBES_EFFECT']
    assert len(effects)==1
    e=effects[0];effect=nodes[e['object']]['value']['text']
    assert effect=='cháy lá, giảm hiệu lực của phân'
    assert all(effect in nodes[id]['value']['card']['quote'] for id in e['source_anchor_ids'])
    assert g['relation_checks'][0]['positive_rain_fact_ids']
    assert g['relation_checks'][0]['condition_state']=='UNKNOWN'


def test_absent_effect_is_a_data_gap_not_an_invented_causal_edge():
    g=build_work_evidence_graph(*arguments('spray_pesticide/native_6h'))
    assert not any(e['relation']=='DESCRIBES_EFFECT' for e in g['edges'])
    assert any(e['relation']=='MISSING_EFFECT_LINK' for e in g['edges'])


@pytest.mark.parametrize('case',['heat_work/parsed_request','drainage_work/parsed_request'])
def test_care_instruction_is_not_misrepresented_as_a_weather_condition(case):
    g=build_work_evidence_graph(*arguments(case))
    assert any(n['kind']=='SOURCE_PRACTICE_TEXT' for n in g['nodes'])
    for r in g['relation_checks']:
        if r['relation_kind']=='CARE_GUIDANCE':
            assert r['condition_state']=='UNKNOWN' and not r['action_authorized']


@pytest.mark.parametrize('change',['effect','condition','numeric','source_parent','negative_offset'])
def test_modified_data_cannot_silently_add_a_threshold_or_replace_a_source(change):
    args=list(arguments('spray_foliar/parsed_request'));rel=args[3]['records'][0]
    if change=='effect':rel['effect_quote']='Chắc chắn cây chết.'
    elif change=='condition':rel['conditions'][0]['term_quote']='trời lạnh'
    elif change=='numeric':rel['conditions'][0]['numeric_standard_id']='invented-35C'
    elif change=='negative_offset':rel['conditions'][0]['start']=-1
    else:args[3]['parent_catalog_sha256']='0'*64
    with pytest.raises(ValueError,match='RELATION_'):
        build_work_evidence_graph(*args)


def test_resealed_outer_plan_does_not_hide_changed_canonical_quote():
    args=list(arguments('spray_foliar/parsed_request'))
    args[1]['claims']['G1']['source_card']['quote']='Không còn nguyên văn.'
    args[1]['plan_sha256']=digest({k:v for k,v in args[1].items() if k!='plan_sha256'})
    with pytest.raises(ValueError,match='GRAPH_CANONICAL_SOURCE_CHANGED'):
        build_work_evidence_graph(*args)


def test_same_source_does_not_transfer_pesticide_relations_to_water_spray():
    args=list(arguments('spray_pesticide/native_6h'))
    args[1]['operations'][0]['material']='water'
    args[1]['plan_sha256']=digest({k:v for k,v in args[1].items() if k!='plan_sha256'})
    g=build_work_evidence_graph(*args)
    assert not g['relation_checks']


def test_query_is_by_work_and_retains_unresolved_joint_relation_without_cross_work_permission():
    g=build_work_evidence_graph(*arguments('spray_and_water/parsed_request'))
    water=query_work_evidence(g,'work-1');spray=query_work_evidence(g,'work-2')
    assert not any(n['kind']=='KNOWLEDGE_RELATION' for n in water['nodes'])
    assert any(n['kind']=='KNOWLEDGE_RELATION' for n in spray['nodes'])
    assert any(n['kind']=='KNOWLEDGE_GAP' and n['value'].get('unresolved')==
        'JOINT_SEQUENCE_OR_MATERIAL_AFTERCARE_NOT_ESTABLISHED' for n in water['nodes'])
    assert not water['action_authorized'] and not spray['action_authorized']


def test_recomputation_rejects_a_resealed_graph_promoted_to_permission():
    args=arguments('sowing_outlook/parsed_request');g=build_work_evidence_graph(*args)
    g['relation_checks'][0]['action_authorized']=True
    g['graph_sha256']=digest({k:v for k,v in g.items() if k!='graph_sha256'})
    with pytest.raises(ValueError,match='GRAPH_DIFFERS_FROM_SOURCE_PARENTS'):
        verify_work_evidence_graph(g,*args)


@pytest.mark.parametrize('operator,states,expected',[
    ('ALL',['TRUE','UNKNOWN'],'UNKNOWN'),('ALL',['FALSE','UNKNOWN'],'FALSE'),
    ('ALL',['TRUE','TRUE'],'TRUE'),('ANY',['FALSE','UNKNOWN'],'UNKNOWN'),
    ('ANY',['TRUE','UNKNOWN'],'TRUE'),('ANY',['FALSE','FALSE'],'FALSE')])
def test_generic_condition_algebra_never_treats_missing_as_good_weather(operator,states,expected):
    assert combine_conditions(operator,states)==expected


def test_frozen_evaluator_exports_all24_and_keeps_output_immutable():
    from pipelines.development_evaluation import work_evidence_graph
    with tempfile.TemporaryDirectory(dir=ROOT/'reports') as folder:
        output=Path(folder)/'graph'
        args=(output,ROOT/'reports/development/20261208_work_recommendations01/payloads',
            ROOT/'reports/development/20261207_native_work_candidates01/run01',
            ROOT/'configs/rag_sources/work_relations_v1.json',
            ROOT/'configs/rag_sources/work_weather_predicates_v1.json')
        summary=work_evidence_graph(*args)
        assert (summary['work_cases'],summary['controls'],summary['operations'])==(19,5,21)
        assert summary['source_bound_relation_paths']==12
        assert summary['numeric_classification_relations']==0
        assert not summary['serving_changed'] and not summary['database_writes']
        manifest=json.loads((output/'manifest.json').read_text(encoding='utf8'))
        assert 'graphs.jsonl' in manifest['files'] and 'query_paths.jsonl' in manifest['files']
        with pytest.raises(ValueError,match='immutable'):
            work_evidence_graph(*args)

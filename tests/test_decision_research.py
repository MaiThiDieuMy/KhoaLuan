import copy

import pytest

from pipelines.knowledge.decision_research import BASELINES, compact_result, expert_case, paired_analysis
from pipelines.knowledge.decision_research import layer_b_cases
from datetime import datetime,timezone,timedelta


def test_enrichment_ai_review_rejects_unbound_source_quotes(tmp_path,monkeypatch):
    from pipelines.knowledge import decision_research as d
    source=tmp_path/'source';source.mkdir()
    packet=dict(case_id='Q1',complete_answer='Observe the crop before watering.',
        explanation_records=[dict(fact_id='f1',statement='Source statement')],exact_stage_support=[])
    (source/'semantic_review_packets.jsonl').write_text(__import__('json').dumps(packet)+'\n',encoding='utf8')
    d.table(source/'explanation_cases.csv',[dict(case_id='Q1')])
    d.table(source/'stage_estimate_cases.csv',[],['case_id'])
    review=dict(case_id='Q1',kind='explanation',answer_sha256=d.digest(packet['complete_answer']),
        answer_quote='Observe the crop',source_anchors=[dict(fact_id='f1',path=['statement'],value='Invented statement')],
        support='SUPPORTED_WITH_LIMITS',usefulness_score=2,reason='Specific explanation and source-based judgement.')
    plan=tmp_path/'review.json';d.write(plan,dict(packet_sha256=d.sha(source/'semantic_review_packets.jsonl'),reviews=[review]))
    monkeypatch.setattr(d,'verify',lambda *args,**kwargs:dict(verified=True))
    with pytest.raises(ValueError,match='Source anchor changed'):
        d.review_enrichment(source,plan,tmp_path/'output')
    assert not (tmp_path/'output').exists()


def saved_row():
    return dict(case_id='case', baseline='full_engine', crop_id='cai_xanh', execution_status='EXECUTED',
        dataset_sha256='dataset', database_snapshot_id='snapshot', reference_time='2026-11-15T12:00:00+07:00',
        release_id='release', weather={'source': 'synthetic'}, input={'question': 'Question'},
        output=dict(answer='Answer', agronomic_advisory=dict(
            irrigation_planning={'decision': 'CHECK', 'reasoning_trace': {'selected_rule': 'weather_rule'}},
            reasoning_trace={'selection_trace': [
                {'crop_identity': {'matched': True}, 'included': False, 'reason': 'SOURCE_NOT_PUBLISHED', 'source_approval': {'eligible': False}},
                {'crop_identity': {'matched': False}, 'included': False, 'reason': 'CROP_MISMATCH', 'source_approval': {'eligible': False}}]})))


def test_other_crops_are_not_counted_as_own_crop_missing_evidence():
    compact, relevant = compact_result(saved_row(), 1)
    assert compact['crop_matched_candidates'] == 1
    assert compact['other_crop_candidates'] == 1
    assert compact['rejection_reasons'] == {'SOURCE_NOT_PUBLISHED': 1}
    assert len(relevant) == 1


def test_pairing_refuses_missing_arms_and_mismatched_clocks():
    base, _ = compact_result(saved_row(), 1)
    with pytest.raises(ValueError, match='Missing ablation'):
        paired_analysis([base])
    arms = [{**base, 'baseline': b} for b in BASELINES]
    result = paired_analysis(arms)
    assert len(result) == 2
    assert all(r['quality_improvement'] is None for r in result)
    arms[1]['reference_time'] = 'different clock'
    with pytest.raises(ValueError, match='Different snapshots'):
        paired_analysis(arms)


def test_unknown_decisions_do_not_become_agreement():
    base, _ = compact_result(saved_row(), 1)
    arms = [{**base, 'baseline': b} for b in BASELINES]
    arms[0]['decision'] = None
    result = paired_analysis(arms)
    assert all(r['same_decision'] is None for r in result)


def test_expectation_pack_never_exposes_answer_or_invents_gold():
    case = dict(case_id='case', crop_id='cai_xanh', input=dict(question='Question', age_days=7, age_basis='DAS'),
                weather_fixture={'pattern': 'dry'})
    compact, _ = compact_result(saved_row(), 1)
    result = expert_case(case, compact)
    assert result['expected_assessment'] is None
    assert result['acceptable_actions'] is None
    assert result['reviewer_id'] is None
    assert not {'answer', 'decision', 'selected_rule'} & result.keys()


def test_real_tcn_rebase_deduplicates_synthetic_scenarios_without_modifying_source_questions():
    clock=datetime(2026,12,2,tzinfo=timezone.utc)
    source=[dict(case_id='old-1',crop_id='cai_xanh',suite='forecast_scenarios',
        input=dict(question='Sáng mai tưới không?',age_days=15,age_basis='DAS',location='Hoài Nhơn'),
        weather_fixture={'pattern':'hot_dry'}),
        dict(case_id='old-2',crop_id='cai_xanh',suite='forecast_scenarios',
        input=dict(question='Sáng mai tưới không?',age_days=15,age_basis='DAS',location='Hoài Nhơn'),
        weather_fixture={'pattern':'rain'})]
    original=copy.deepcopy(source)
    resolver=lambda case,clock:(clock+timedelta(days=1),clock+timedelta(days=1,hours=6),{'notes':[]})
    cases,mapping=layer_b_cases(source,clock,resolver)
    assert len(cases)==1 and len(mapping)==2
    assert cases[0]['source_case_ids']==['old-1','old-2']
    assert cases[0]['input']['question']==source[0]['input']['question']
    assert cases[0]['input']['dashboard_window']['start'].startswith('2026-12-03')
    assert cases[0]['expected_assessment'] is None and cases[0]['acceptable_actions'] is None
    assert 'weather_fixture' not in cases[0] and source==original
    source[1]['input']['age_basis']='DAT'
    assert len(layer_b_cases(source,clock,resolver)[0])==2
    with pytest.raises(ValueError,match='aware frozen clock'):
        layer_b_cases(source,clock.replace(tzinfo=None),resolver)


def test_layer_b_pairing_rejects_different_observed_values_despite_same_missing_actionable_weather():
    base,_=compact_result(saved_row(),1)
    arms=[{**base,'baseline':b,'diagnostic_observations_sha256':'same'} for b in BASELINES]
    assert paired_analysis(arms)[0]['same_weather_input'] is True
    arms[1]['diagnostic_observations_sha256']='different'
    with pytest.raises(ValueError,match='Different diagnostic TCN'):
        paired_analysis(arms)


def test_contrast_request_keeps_scope_morphology_and_observation_without_changing_the_source():
    clock=datetime(2026,12,2,tzinfo=timezone.utc)
    source=[dict(case_id='contrast',crop_id='ngo',suite='contrast',contrast_group='seed_dat',
        evaluation_split='AUTHORED_DEVELOPMENT',contract_expectations=['PRESERVE_EXPLICIT_AGE_BASIS'],
        input=dict(question='Ngày mai cần lưu ý gì?',age_days=15,age_basis='DAT',production_system='hydroponic',
            production_goal='seed',planting_method='transplant',variety='source-specific',growth_stage='BOLTING',
            observed_true_leaves=2,field_observations=dict(observed_at=clock.isoformat(),flood_observed=False)))]
    before=copy.deepcopy(source)
    resolver=lambda old,now:(now,now+timedelta(hours=6),{})
    cases,_=layer_b_cases(source,clock,resolver)
    request=cases[0]['input']
    assert request['production_goal']=='seed' and request['production_system']=='hydroponic'
    assert request['age_basis']=='DAT' and request['planting_method']=='transplant'
    assert request['observed_true_leaves']==2 and request['field_observations']['flood_observed'] is False
    assert cases[0]['split']=='AUTHORED_DEVELOPMENT' and source==before
    request['field_observations']['flood_observed']=True
    assert source==before


def test_explicit_missing_weather_is_a_distinct_effective_case_not_a_synthetic_pattern():
    clock=datetime(2026,12,2,tzinfo=timezone.utc)
    base=dict(case_id='real',crop_id='cai_xanh',suite='contrast',input=dict(question='Question',age_days=15,age_basis='DAS'))
    resolver=lambda old,now:(now,now+timedelta(hours=6),{})
    cases,mapping=layer_b_cases([base,{**base,'case_id':'missing','diagnostic_weather_mode':'missing'}],clock,resolver)
    assert len(cases)==len(mapping)==2
    assert {r['diagnostic_weather_mode'] for r in cases}=={'actual_tcn','missing'}
    assert next(r for r in cases if r['diagnostic_weather_mode']=='missing')['weather_type']=='MISSING_BY_CONTRAST_DESIGN'
    with pytest.raises(ValueError,match='Unknown diagnostic'):
        layer_b_cases([{**base,'diagnostic_weather_mode':'invented-hot-weather'}],clock,resolver)


def test_finalizer_requires_exact_original_dependency_bytes_when_current_source_changed(tmp_path,monkeypatch):
    from pipelines.knowledge import decision_research as research
    root=tmp_path/'current';root.mkdir();path=root/'pipelines/dep.py';path.parent.mkdir();path.write_text('changed')
    archive=tmp_path/'archive';saved=archive/'pipelines/dep.py';saved.parent.mkdir(parents=True);saved.write_text('original')
    monkeypatch.setattr(research,'ROOT',root)
    code={'pipelines/dep.py':research.sha(saved)}
    with pytest.raises(ValueError,match='without matching archive'):
        research.finalized_dependencies(code,'runner.py',tmp_path/'capture')
    selected=research.finalized_dependencies(code,'runner.py',tmp_path/'capture',archive)
    assert selected['pipelines/dep.py']==saved
    saved.write_text('almost original')
    with pytest.raises(ValueError,match='without matching archive'):
        research.finalized_dependencies(code,'runner.py',tmp_path/'capture',archive)


def test_contrast_preservation_allows_schema_defaults_but_never_changes_explicit_observation():
    from pipelines.knowledge.decision_research import explicit_values_preserved
    expected={'observed_at':'2026-12-02T04:42:46+00:00','flood_observed':False}
    actual={**expected,'event':None,'symptoms_observed':None,'confirmed_preconditions':[]}
    assert explicit_values_preserved(expected,actual)
    assert not explicit_values_preserved(expected,{**actual,'flood_observed':True})
    assert not explicit_values_preserved(expected,{'observed_at':expected['observed_at']})
    assert explicit_values_preserved(expected,{**actual,'observed_at':'2026-12-02T04:42:46Z'})
    assert not explicit_values_preserved(expected,{**actual,'observed_at':'2026-12-02T04:42:47Z'})


def test_repeated_source_cautions_are_not_independent_conflicts_and_do_not_change_rows():
    from pipelines.knowledge.decision_research import group_conflict_rows
    base=dict(crop_id='ngo',source_version_id='v',source_id='s',source_title='Original',conflict_note='Timing unclear')
    source=[{**base,'view_row_id':str(i),'evidence_id':'e'+str(i%2)} for i in range(10)]
    original=copy.deepcopy(source)
    grouped=group_conflict_rows(source)
    assert len(grouped)==1 and grouped[0]['flagged_view_rows']==10
    assert grouped[0]['evidence_ids']==['e0','e1'] and source==original
    assert len(group_conflict_rows([*source,{**source[0],'source_version_id':'other'}]))==2
    with pytest.raises(ValueError,match='inconsistent source'):
        group_conflict_rows([*source,{**source[0],'source_id':'different-source'}])


def source_caution_binding_fixture():
    row=dict(view_row_id='r',crop_id='ngo',source_version_id='v',source_id='s',
        evidence_id='e',conflict_note='Source timing unclear',value_text='Original source statement',
        source_statement='Original source statement',production_system='upland',
        interpretation='SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD',variable='air_temperature',
        growth_stage='GENERAL',review_status='REVIEW_REQUIRED',fact_ids=['fact'])
    case=dict(case_id='caution',crop_id='ngo',source_version_id='v',source_id='s',
        source_note=row['conflict_note'],supporting_evidence_ids=['e'],flagged_view_rows=1,
        question='Ngò có thể dùng điều kiện nhiệt độ trong nguồn để quyết định không?',
        candidate_row_values=[dict(view_row_id='r',growth_stage='GENERAL',fact_ids=['fact'])])
    return case,row


def test_source_caution_binding_requires_exact_original_values_source_and_membership():
    from pipelines.knowledge.decision_research import bind_source_caution_rows
    case,row=source_caution_binding_fixture();original=copy.deepcopy(row)
    resolved=bind_source_caution_rows([case],[row]);resolved['caution'][0]['fact_ids'].append('not-original')
    assert row==original
    for changed in ({**row,'fact_ids':['other']},{**row,'source_version_id':'other'},
                    {**row,'evidence_id':'other'},{**row,'conflict_note':'Different note'}):
        with pytest.raises(ValueError):bind_source_caution_rows([case],[changed])
    with pytest.raises(ValueError,match='missing'):bind_source_caution_rows([case],[])
    with pytest.raises(ValueError,match='Duplicate canonical'):bind_source_caution_rows([case],[row,row])
    with pytest.raises(ValueError,match='nonempty note'):
        bind_source_caution_rows([{**case,'source_note':''}],[row])


def test_real_scope_component_rejects_flagged_source_and_wrong_crop_without_mutation_or_engine_claim():
    from pipelines.knowledge.decision_research import bind_source_caution_rows,evaluate_source_caution_scope
    case,row=source_caution_binding_fixture();members=bind_source_caution_rows([case],[row]);original=copy.deepcopy(members)
    calls,outputs=evaluate_source_caution_scope([case],members)
    assert len(calls)==len(outputs)==2 and members==original
    assert {r['variant']:r['rejection_reason'] for r in calls}=={
        'matched_leaf_upland':'CONFLICT_OR_REJECTED','wrong_crop_control':'CROP'}
    assert all(not r['admitted'] and r['expert_correctness'] is None for r in calls)
    assert all(not r['admitted_view_row_ids'] and not r['sections']['sources']
        and not r['software_failures'] and not r['sql_decision_engine_executed']
        and r['weather_context'] is None for r in outputs)


def runtime_mapping_fixture():
    case,row=source_caution_binding_fixture()
    case['knowledge_evidence']=[dict(evidence_id='e',quote_raw='Original source statement')]
    record=dict(fact_id='f',evidence_id='sql-e',source_version_id='sql-v',source_id='sql-s',
        crop_id='ngo',statement='Original  source\nstatement',review_status='REVIEW_REQUIRED')
    aliases=[dict(entity_type=kind,alias_id='sql-'+name,canonical_id=name)
        for kind,name in [('evidence','e'),('source_version','v'),('source','s')]]
    return case,record,aliases


def test_runtime_mapping_requires_literal_quote_and_full_source_identity_and_keeps_missing_cases():
    from pipelines.knowledge.decision_research import source_runtime_mappings
    case,record,aliases=runtime_mapping_fixture();clock=datetime(2026,12,2,4,42,tzinfo=timezone.utc)
    original=copy.deepcopy((case,record,aliases))
    prepared,mapping=source_runtime_mappings([case],aliases,{'ngo':[record]},'snapshot',clock)
    assert (case,record,aliases)==original
    assert mapping[0]['status']=='COMPLETE_EVIDENCE_ID_MAPPING' and len(prepared)==1
    assert prepared[0]['runtime_knowledge_scope']['fact_ids']==['f']
    assert prepared[0]['evaluation_window']==dict(start='2026-12-03T00:00:00+07:00',end='2026-12-04T00:00:00+07:00')
    assert prepared[0]['expected_assessment'] is None and not mapping[0]['identity_mapping_is_publication_approval']
    missing=source_runtime_mappings([case],aliases,{'ngo':[{**record,'statement':'Not the original quote'}]},'snapshot',clock)
    assert missing[0]==[] and missing[1][0]['status']=='NO_EXACT_RUNTIME_REFERENCE'
    assert missing[1][0]['statement_mismatch_fact_ids']==['f']
    with pytest.raises(ValueError,match='changed source'):
        source_runtime_mappings([case],aliases,{'ngo':[{**record,'source_version_id':'different'}]},'snapshot',clock)
    with pytest.raises(ValueError,match='Ambiguous'):
        source_runtime_mappings([case],aliases+[{**aliases[0],'canonical_id':'other'}],{'ngo':[record]},'snapshot',clock)


def test_scoped_layer_b_cases_keep_different_knowledge_inputs_distinct():
    source=dict(case_id='source',crop_id='ngo',suite='test',input=dict(question='Same question',age_days=None,age_basis=None),
        runtime_knowledge_scope=dict(fact_ids=['f'],evidence_ids=['e'],source_version_ids=['v'],source_ids=['s']))
    other=copy.deepcopy(source);other['case_id']='other';other['runtime_knowledge_scope']['fact_ids']=['other-f']
    clock=datetime(2026,12,2,tzinfo=timezone.utc)
    cases,mapping=layer_b_cases([source,other],clock,lambda old,now:(now,now+timedelta(days=1),{}))
    assert len(cases)==2 and len({r['case_id'] for r in cases})==2
    assert cases[0]['runtime_knowledge_scope']==source['runtime_knowledge_scope']
    with pytest.raises(ValueError,match='nonempty unique'):
        layer_b_cases([{**source,'runtime_knowledge_scope':dict(fact_ids=[],evidence_ids=['e'],source_version_ids=['v'],source_ids=['s'])}],
            clock,lambda old,now:(now,now+timedelta(days=1),{}))


def test_restricted_sql_session_blocks_other_fact_gets_writes_and_weather_only_knowledge():
    from sqlalchemy import create_engine,select,update
    from sqlalchemy.orm import Session
    from app.core.database import Base
    from app.models import AgroFact
    from pipelines.knowledge.decision_research import restricted_knowledge_session
    database=create_engine('sqlite:///:memory:');Base.metadata.create_all(database)
    with Session(database) as session:
        session.add_all([AgroFact(fact_id=f,evidence_id='e',source_version_id='v',crop_id='ngo',production_system='upland',
            release_id='fixture',fact_type='reference',review_status='REVIEW_REQUIRED',fact_payload={}) for f in ('f','other')])
        session.commit()
    scope=dict(fact_ids=['f'],evidence_ids=['e'],source_version_ids=['v'],source_ids=['s'])
    with database.connect() as connection,connection.begin():
        with restricted_knowledge_session(connection,scope) as (session,effective):
            assert [r.fact_id for r in session.scalars(select(AgroFact))]==['f']
            assert session.get(AgroFact,'other') is None
            with pytest.raises(ValueError,match='SELECT only'):
                session.execute(update(AgroFact).values(review_status='PUBLISHED'))
        with restricted_knowledge_session(connection,{**scope,'fact_ids':['other']}) as (session,effective):
            assert [r.fact_id for r in session.scalars(select(AgroFact))]==['other']
            assert session.get(AgroFact,'f') is None
        with restricted_knowledge_session(connection,scope,knowledge_disabled=True) as (session,effective):
            assert all(not ids for ids in effective.values())
            assert list(session.scalars(select(AgroFact)))==[]
    with Session(database) as session:
        assert {r.review_status for r in session.scalars(select(AgroFact))}=={'REVIEW_REQUIRED'}

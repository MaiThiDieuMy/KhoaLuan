"""Guard evaluation provenance, resumed reviews and honest denominators."""
from copy import deepcopy
import json
import math

import pytest

from pipelines import development_evaluation as ev


def test_release_retrieval_keeps_unjudged_unknown_and_preserves_original_splits(tmp_path,monkeypatch):
    """A new relevant-looking result cannot inherit gold or count as negative."""
    import csv,hashlib
    from types import SimpleNamespace
    from app.services.agronomy import canonical_reference as canonical,reference_rag as rag
    from app.core import config
    from app.services.weather.explanation import direct_weather_question  # import database before replacing settings
    monkeypatch.setattr(ev,'ROOT',tmp_path)
    questions=[dict(qid=f'Q{i:03}',family_id=f'F{i//5}',crop_id='ngo',age_days=15,
        age_basis='DAS',question='Tưới nước thế nào?',split='test' if i<180 else 'dev') for i in range(300)]
    def jsonl(name,rows):
        (tmp_path/name).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf8')
    jsonl('queries.jsonl',questions);jsonl('rankings.jsonl',[dict(qid=q['qid']) for q in questions[:60]])
    source=dict(view_row_id='known',evidence_id='e',source_id='s',source_version_id='v',action='Quan sát đất.')
    jsonl('pool.jsonl',[dict(query_id='Q000',view_row_id='known',evidence_id='e',source_id='s',source_version_id='v',evidence_text='Quan sát đất.')])
    with (tmp_path/'labels.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.DictWriter(f,fieldnames=['query_id','view_row_id','machine_suggested_label']);writer.writeheader()
        writer.writerow(dict(query_id='Q000',view_row_id='known',machine_suggested_label=3))
    (tmp_path/'runner.py').write_text('# fixture',encoding='utf8')
    cfg=dict(queries='queries.jsonl',old_rankings='rankings.jsonl',labels='labels.csv',label_pool='pool.jsonl',source_files=['runner.py'])
    cfg['input_hashes']={name:hashlib.sha256((tmp_path/name).read_bytes()).hexdigest() for name in list(cfg.values())[:4]}
    ev.write(tmp_path/'protocol.json',cfg)
    monkeypatch.setattr(config,'get_settings',lambda:SimpleNamespace(rag_canonical_corpus_path='fixture',rag_canonical_views_path='fixture'))
    monkeypatch.setattr(rag,'_view_rows',lambda _:([source],'snapshot'))
    class Reader:
        def __init__(self,*args):pass
        def search(self,request):return dict(claims=[source])
    monkeypatch.setattr(canonical,'CanonicalReferenceRetriever',Reader)
    monkeypatch.setattr(rag,'primary_retrieve',lambda *a,**k:dict(claims=[source,dict(view_row_id='new')],primary_hybrid_trace={}))
    summary=ev.release_retrieval(tmp_path/'out',tmp_path/'protocol.json')
    assert summary['queries']==300 and summary['original_splits']=={'test':180,'dev':120}
    assert summary['label_pairs_verified']==1 and summary['quality_accuracy'] is None
    rows=ev.csv_rows(tmp_path/'out/quality60.csv');candidate=next(r for r in rows if r['qid']=='Q000' and r['variant']=='primary_candidate')
    assert candidate['precision6']=='' and candidate['unjudged']=='1'
    assert float(candidate['precision6_lower'])==1/6 and float(candidate['precision6_upper'])==2/6
    with pytest.raises(ValueError,match='immutable'):ev.release_retrieval(tmp_path/'out',tmp_path/'protocol.json')


def intent_fixture():
    packet=dict(case_id='pair',input=dict(question='Mai vừa tưới vừa phun thuốc được không?'))
    expected=dict(requested_work=['IRRIGATION','SPRAY'],contextual_work=[],
        decision_goal='ASSESS_FEASIBILITY',work_relation='JOINT',material='pesticide',
        time_target='TOMORROW',outlook_days=None)
    label=dict(case_id='pair',input_sha256=ev.digest(packet['input']),expected=expected,
        evidence_quotes=['vừa tưới vừa phun thuốc'])
    candidate=dict(case_id='pair',input_sha256=label['input_sha256'],intent=deepcopy(expected),
        evidence_quotes=['vừa tưới vừa phun thuốc'])
    return packet,label,candidate


def test_work_intent_missing_candidate_stays_in_denominator_and_lost_work_fails():
    packet,label,candidate=intent_fixture()
    missing=ev.work_intent_contract_results([packet],[label],[])[0]
    assert missing['status']=='MISSING_CANDIDATE' and not any(missing['field_matches'].values())
    candidate['intent']['requested_work']=['SPRAY']
    row=ev.work_intent_contract_results([packet],[label],[candidate])[0]
    assert not row['field_matches']['requested_work'] and not row['exact_contract_match']
    assert row['field_matches']['work_relation']


def test_work_intent_does_not_confuse_alternatives_with_joint_or_context_with_action():
    packet,label,candidate=intent_fixture()
    candidate['intent'].update(work_relation='ALTERNATIVES',contextual_work=['HARVEST'])
    row=ev.work_intent_contract_results([packet],[label],[candidate])[0]
    assert not row['field_matches']['work_relation'] and not row['field_matches']['contextual_work']


@pytest.mark.parametrize('fault,status',[
    ('binding','INPUT_BINDING_MISMATCH'),('schema','INVALID_CONTRACT'),('quote','UNBOUND_QUOTE')])
def test_work_intent_invalid_outputs_never_score_as_success(fault,status):
    packet,label,candidate=intent_fixture()
    if fault=='binding':candidate['input_sha256']='other-question'
    elif fault=='schema':candidate['intent'].pop('decision_goal')
    else:candidate['evidence_quotes']=['not in the request']
    row=ev.work_intent_contract_results([packet],[label],[candidate])[0]
    assert row['status']==status and not any(row['field_matches'].values())


def test_work_intent_set_order_allowed_but_duplicate_actions_and_bool_horizon_rejected():
    packet,label,candidate=intent_fixture()
    candidate['intent']['requested_work'].reverse()
    assert ev.work_intent_contract_results([packet],[label],[candidate])[0]['exact_contract_match']
    candidate['intent']['requested_work'].append('SPRAY')
    candidate['intent']['outlook_days']=False
    row=ev.work_intent_contract_results([packet],[label],[candidate])[0]
    assert not row['field_matches']['requested_work'] and not row['field_matches']['outlook_days']


def test_work_intent_cohort_changes_and_duplicate_candidates_fail():
    packet,label,candidate=intent_fixture()
    with pytest.raises(ValueError,match='exactly once'):
        ev.work_intent_contract_results([packet],[],[])
    with pytest.raises(ValueError,match='Duplicate'):
        ev.work_intent_contract_results([packet],[label],[candidate,candidate])
    label['input_sha256']='changed'
    with pytest.raises(ValueError,match='different input'):
        ev.work_intent_contract_results([packet],[label],[])


@pytest.mark.parametrize('kind', ['HARVEST_WINDOW','MANAGEMENT_MILESTONE','CARE_ACTION','WEATHER_CARE_GUIDANCE'])
def test_stage_inventory_never_promotes_management_dates_to_biological_intervals(kind):
    fact=dict(fact_id='f',crop_id='ngo',evidence_id='e',source_version_id='v',review_status='REVIEW_REQUIRED',
        knowledge_type=kind,definition_json=json.dumps(dict(stage_interval_supported=True,
            source_supported_stage_intervals=[dict(stage_code='SEEDLING',age_basis='DAS',age_min_days=7,age_max_days=10)])))
    rows,_=ev.lifecycle_source_inventory([fact])
    assert rows[0]['source_explicit_interval'] is False


def test_stage_inventory_preserves_upper_bound_origin_and_distinct_source_observations():
    def fact(fid,origin,low,high):
        return dict(fact_id=fid,crop_id='cai_cuc',evidence_id='e-'+fid,source_version_id='v-'+fid,
            review_status='REVIEW_REQUIRED',definition_json=json.dumps(dict(lifecycle_observations=[
                dict(stage_estimate_code='GERMINATION',age_basis=origin,age_min_days=low,age_max_days=high)])))
    rows,_=ev.lifecycle_source_inventory([fact('a','DAS',None,10),fact('b','DAE',21,21)])
    assert rows[0]['age_min_days'] is None
    assert rows[0]['classification']=='INCOMPLETE_BOUND_NOT_STAGE_DURATION'
    assert rows[1]['age_basis']=='DAE'
    assert rows[1]['classification']=='NONCONVERTIBLE_AGE_ORIGIN'
    assert rows[0]['source_version_id']!=rows[1]['source_version_id']
    assert all(not r['source_explicit_interval'] for r in rows)


@pytest.mark.parametrize('status,basis,low,high,expected',[
    ('REVIEW_REQUIRED','DAS',7,10,True),('REJECTED','DAS',7,10,False),
    ('REVIEW_REQUIRED','DAE',7,10,False),('REVIEW_REQUIRED','DAS',10,7,False),
    ('REVIEW_REQUIRED','DAS',None,10,False)])
def test_stage_inventory_counts_only_source_explicit_well_formed_intervals(status,basis,low,high,expected):
    fact=dict(fact_id='f',crop_id='ngo',evidence_id='e',source_version_id='v',review_status=status,
        definition_json=json.dumps(dict(stage_interval_supported=True,source_supported_stage_intervals=[
            dict(stage_code='SEEDLING',age_basis=basis,age_min_days=low,age_max_days=high)])))
    rows,_=ev.lifecycle_source_inventory([fact])
    assert rows[0]['source_explicit_interval'] is expected


def test_stage_audit_cli_dispatch(monkeypatch,capsys):
    monkeypatch.setattr(ev.sys,'argv',['evaluation','stage-chain-audit','--output','new-dir'])
    calls=[]
    def audit(output,protocol):
        calls.append((output,protocol));return {'done':True}
    monkeypatch.setattr(ev,'stage_chain_audit',audit)
    ev.main()
    assert calls==[('new-dir','configs/development_stage_chain_v1.json')]
    assert json.loads(capsys.readouterr().out)=={'done':True}


def test_stage_context_pairs_reject_changed_clock_and_keep_failed_citation():
    before=[dict(case_id='x',input_sha256='fixed',reference_time='fixed-clock',source_resolved_context=True,
        stage_forwarded=False,stage_source_public=False,claim_ids=['general'],answer_sha256='old',
        weather_engine_response_guards=True,general_care_retained_when_unresolved=None)]
    after=deepcopy(before);after[0].update(stage_forwarded=True,stage_source_public=False,answer_sha256='new')
    row=ev.stage_context_pairs(before,after)[0]
    assert row['after_forwarded'] and row['after_source_public'] is False
    assert row['answer_changed'] and not row['source_selection_changed']
    after[0]['reference_time']='different-clock'
    with pytest.raises(ValueError,match='clock'):ev.stage_context_pairs(before,after)


def test_stage_context_pairs_expose_unexpected_stage_and_general_source_loss():
    before=[dict(case_id='x',input_sha256='fixed',reference_time='clock',source_resolved_context=False,
        stage_forwarded=None,stage_source_public=None,claim_ids=['general'],answer_sha256='old',
        weather_engine_response_guards=True,general_care_retained_when_unresolved=True)]
    after=deepcopy(before);after[0].update(stage_context={'applied_to_retrieval':True},claim_ids=[],
        general_care_retained_when_unresolved=False)
    row=ev.stage_context_pairs(before,after)[0]
    assert row['unexpected_resolved_stage'] and row['unresolved_general_sources_retained'] is False


def test_stage_citation_identity_accepts_recorded_aliases_not_titles_or_urls():
    citation=dict(source_id='s',source_version_id='v',fact_id='f')
    aliases=dict(source=['legacy-s'],version=['legacy-v'],fact=['legacy-f'])
    source=dict(source_id='legacy-s',document_id='legacy-v',chunk_ids=['legacy-f'],title='same title',source_url='same-url')
    assert ev.bound_stage_citation_count({'sources':[source]},citation,aliases)==1
    assert ev.bound_stage_citation_count({'sources':[source,source]},citation,aliases)==2
    for update in [dict(source_id='unbound'),dict(document_id='wrong-version'),dict(chunk_ids=['other-fact'])]:
        assert ev.bound_stage_citation_count({'sources':[source|update]},citation,aliases)==0


@pytest.fixture
def rain_archive(tmp_path,monkeypatch):
    monkeypatch.setattr(ev,'ROOT',tmp_path)
    archive=tmp_path/'archive';archive.mkdir()
    totals=[];bins=[];events=[]
    for model in ('Surface_L8_neighbor','B1'):
        for group in ('6-24h','day2-3','day4-7','day8-15'):
            totals.append(dict(model=model,target='tp',axis='lead_group',group=group,N=5,MAE=3,RMSE=math.sqrt(11),Bias=3))
            for i,label in enumerate(('[0,.1)','[.1,1)','[1,5)','[5,10)','>=10'),1):
                bins.append(dict(model=model,group=group,observed_bin=label,N=1,MAE=i,RMSE=i,Bias=i))
            events.append(dict(model=model,group=group,hits=1,misses=0,false_alarms=0))
    for name,rows in [('metrics.csv',totals),('rain_intensity.csv',bins),('rain_events.csv',events)]:
        ev.table(archive/name,rows,list(rows[0]))
    ev.write(archive/'cohort.json',{'origins':1})
    ev.write(archive/'benchmark_config.json',{'dataset':'SYNTHETIC_TEST_ONLY','role':'test'})
    def seal():
        manifest=archive/'experiment_manifest.json'
        manifest.write_text(json.dumps({'files':{p.name:ev.sha(p) for p in archive.glob('*') if p!=manifest}}),encoding='utf8')
    seal()
    return archive,bins,seal,tmp_path/'output'


def test_rain_attribution_preserves_population_and_is_not_new_forecast_skill(rain_archive):
    archive,bins,seal,output=rain_archive
    result=ev.rain_diagnosis(archive,output)
    assert result['reconciled_groups']==8 and result['independent_case_count'] is None
    rows=ev.csv_rows(output/'error_attribution.csv')
    first=[r for r in rows if r['model']=='Surface_L8_neighbor' and r['group']=='6-24h']
    assert sum(float(r['squared_error_fraction']) for r in first)==pytest.approx(1)
    assert float(first[-1]['squared_error_fraction'])==pytest.approx(25/55)
    assert all(float(r['delta_total_MSE_contribution'])==0 for r in ev.csv_rows(output/'paired_bin_contributions.csv'))
    assert ev.read(output/'config.json')['parameter_selection'] is False
    with pytest.raises(ValueError,match='new rain diagnosis'):ev.rain_diagnosis(archive,output)


def test_rain_diagnosis_rejects_incompatible_counts_instead_of_inventing_zero(rain_archive):
    archive,bins,seal,output=rain_archive
    bins[0]['N']=0
    with (archive/'rain_intensity.csv').open('w',encoding='utf-8',newline='') as stream:
        import csv
        writer=csv.DictWriter(stream,fieldnames=list(bins[0]));writer.writeheader();writer.writerows(bins)
    seal()
    with pytest.raises(ValueError,match='Missing rain bin'):ev.rain_diagnosis(archive,output)
    assert not output.exists()


def test_reference_comparison_rejects_different_frozen_inputs(review):
    *_,tmp=review
    before=tmp/'before.jsonl';after=tmp/'after.jsonl'
    row=dict(case_id='same-question',packet_sha256='old-source-and-clock',sections=None)
    before.write_text(json.dumps(row)+'\n',encoding='utf8')
    after.write_text(json.dumps(row|{'packet_sha256':'different-source-or-clock'})+'\n',encoding='utf8')
    with pytest.raises(ValueError,match='knowledge/input/clock differs'):
        ev.compare_reference(before,after,tmp/'comparison')
    assert not (tmp/'comparison').exists()


def topk_fixture(method='D',returned=10):
    """Synthetic evaluator test, never research relevance labels."""
    ids=[f'v{i}' for i in range(returned)]
    grades={'q':{v:(2 if i<7 else 0) for i,v in enumerate(ids)}}
    pool={('q',v):dict(evidence_id=f'e{i}',evidence_text=f'SYNTHETIC TEST excerpt {i}') for i,v in enumerate(ids)}
    return [dict(qid='q',family_id='test',method=method,status='EXECUTED',ranked_view_row_ids=ids)],grades,pool


def test_topk_larger_prefix_can_improve_recall_without_beating_precision():
    rows,grades,pool=topk_fixture()
    scored,_=ev.topk_rows(rows,grades,pool,[6,10])
    a,b=scored
    assert a['pool_recall']==pytest.approx(6/7) and b['pool_recall']==1
    assert a['precision']==1 and b['precision']==pytest.approx(.7)
    assert b['new_relevant_evidence_vs_k6']==1 and b['extra_below_positive_threshold']==3
    assert b['evidence_characters']>a['evidence_characters']


def test_topk_never_pads_runtime_F_to_claim_a_larger_cutoff():
    rows,grades,pool=topk_fixture(method='F',returned=6)
    scored,coverage=ev.topk_rows(rows,grades,pool,[6,7,8,10])
    assert len(scored)==1 and scored[0]['k']==6
    assert sum(c['status']=='NOT_MEASURED_TRUNCATED_RUNTIME_TRACE' for c in coverage)==3
    assert all(c['returned'] is None for c in coverage if c['k']>6)


def test_topk_all_integer_cutoffs_are_measured_without_silent_omission():
    rows,grades,pool=topk_fixture()
    scored,coverage=ev.topk_rows(rows,grades,pool,list(range(1,11)))
    assert [r['k'] for r in scored]==list(range(1,11)) and len(coverage)==10
    rows,grades,pool=topk_fixture(method='F',returned=6)
    scored,coverage=ev.topk_rows(rows,grades,pool,list(range(1,11)))
    assert [r['k'] for r in scored]==list(range(1,7))
    assert [r['k'] for r in coverage if r['status'].startswith('NOT_MEASURED')]==[7,8,9,10]


def test_cutoff_cache_ignores_only_timings_and_never_reuses_changed_evidence_or_clock():
    packet={'claims':[{'source_id':'s','text':'giữ điều kiện'}],'condition_gaps':[],
            'retrieval_seconds':.1,'model_timings':{'ms':1}}
    req={'question':'q'};weather={'status':'missing'};engine={'decision':'blocked'}
    key=ev.cutoff_response_key(packet,req,weather,engine,'clock1')
    assert key==ev.cutoff_response_key(packet|{'retrieval_seconds':3,'model_timings':{}},req,weather,engine,'clock1')
    assert key!=ev.cutoff_response_key(packet|{'condition_gaps':['missing']},req,weather,engine,'clock1')
    assert key!=ev.cutoff_response_key(packet|{'claims':[]},req,weather,engine,'clock1')
    assert key!=ev.cutoff_response_key(packet,req,weather,engine,'clock2')
    assert key!=ev.cutoff_response_key(packet,req,weather,{'decision':'allowed'},'clock1')
    assert key!=ev.cutoff_response_key(packet,req,{'status':'available'},engine,'clock1')


def test_rain_population_keeps_missing_and_negative_separate_from_dry():
    result,bins=ev.rain_population([0,.05,.1,1,5,10,float('nan'),-1])
    assert result['total_cells']==8 and result['valid_cells']==6
    assert result['nonfinite']==1 and result['negative']==1
    assert [r['count'] for r in bins]==[2,1,1,1,1]
    assert sum(r['fraction'] for r in bins)==pytest.approx(1)
    result,bins=ev.rain_population([float('nan'),-1])
    assert result['mean'] is None and all(r['fraction'] is None for r in bins)


def test_event_accuracy_can_be_high_while_all_observed_events_are_missed():
    d=ev.event_accuracy_diagnostics(0,3,0,97)
    assert d['categorical_accuracy']==pytest.approx(.97)
    assert d['always_no_event_accuracy']==pytest.approx(.97)
    assert d['POD']==0 and d['CSI']==0 and d['balanced_accuracy']==.5
    assert d['FAR'] is None and d['FAR_status']=='NOT_AVAILABLE_NO_POSITIVE_FORECAST'
    d=ev.event_accuracy_diagnostics(2,3,5,90)
    assert d['always_no_event_accuracy']==pytest.approx(.95) # observed negatives, not forecast negatives
    assert d['categorical_accuracy']==pytest.approx(.92)


def test_event_accuracy_absent_class_or_empty_population_remains_unavailable():
    d=ev.event_accuracy_diagnostics(0,0,0,100)
    assert d['categorical_accuracy']==1 and d['POD'] is None and d['balanced_accuracy'] is None
    d=ev.event_accuracy_diagnostics(0,0,0,0)
    assert d['categorical_accuracy'] is None and d['accuracy_status']=='NOT_AVAILABLE_EMPTY_COHORT'
    with pytest.raises(ValueError):ev.event_accuracy_diagnostics(-1,1,1,1)
    with pytest.raises(ValueError):ev.event_accuracy_diagnostics(True,1,1,1)


def test_cutoff_delta_audit_retains_source_bytes_and_does_not_score_omission_as_error():
    row=dict(opaque_id='base',case_id='x',input={'question':'q'},weather_snapshot={'status':'missing'},reference_time='clock',
        reference_packet={'claims':[{'view_row_id':'a','evidence_id':'ea','source_statement':'A'},
                                    {'view_row_id':'b','evidence_id':'eb','source_statement':'B'}]},
        response={'answer':'A [1].\n\nNguồn:\n[1] citation',
                  'sources':[{'source_id':'s'}],'agronomic_advisory':{'decision_engine':{'status':'blocked'}}})
    candidate=deepcopy(row);candidate['opaque_id']='small'
    candidate['reference_packet']['claims']=candidate['reference_packet']['claims'][:1]
    delta=ev.cutoff_evidence_delta(row,candidate)
    assert delta['removed_claims']==1 and delta['semantic_necessity']=='NOT_SCORED'
    assert delta['omitted_texts'][0]['text']=='B'
    changed=deepcopy(candidate);changed['reference_packet']['claims'][0]['source_statement']='Changed'
    with pytest.raises(ValueError,match='source claims'):ev.cutoff_evidence_delta(row,changed)
    changed=deepcopy(candidate);changed['response']['answer']='A [2].'
    with pytest.raises(ValueError,match='Dangling citation'):ev.cutoff_evidence_delta(row,changed)


def cutoff_role_fixture():
    claim=dict(view_row_id='a',evidence_id='e',source_statement='Direct source',value_text='Direct source')
    row=dict(opaque_id='base',case_id='q',origin='SAVED_CURRENT_K6',input={'question':'q'},
        weather_snapshot={'status':'missing'},reference_time='clock',reference_packet={'claims':[claim]},
        response={'answer':'Source [1].','sources':[{'source_id':'s'}],
                  'agronomic_advisory':{'decision_engine':{'status':'blocked'}}})
    mapping=[dict(case_id='q',k=k,opaque_id='base') for k in range(1,11)]
    review=dict(case_id='q',view_row_id='a',claim_sha256=ev.digest(claim),
        input_sha256=ev.digest(row['input']),role='ANSWER_BEARING',quote='Direct source',
        reason='Addresses the requested fact but does not establish local efficacy.',
        judge_backend='CODEX_AGENT_SOURCE_REVIEW_NOT_INDEPENDENT',expert_gold=False)
    return row,mapping,review


def test_cutoff_role_unknown_not_negative_and_empty_baseline_has_no_accuracy():
    row,mapping,review=cutoff_role_fixture()
    rows,aggregates=ev.cutoff_role_rows([row],mapping,[review])
    assert len(rows)==10 and aggregates[0]['answer_bearing_retention']==1
    assert aggregates[0]['final_answer_accuracy'] is None
    with pytest.raises(ValueError,match='Missing source-role'):ev.cutoff_role_rows([row],mapping,[])
    empty=deepcopy(row);empty['reference_packet']=None
    rows,aggregates=ev.cutoff_role_rows([empty],mapping,[])
    assert aggregates[0]['questions_with_baseline_claims']==0
    assert aggregates[0]['answer_bearing_retention'] is None


def test_cutoff_role_rejects_fabricated_quote_changed_question_duplicate_and_missing_k():
    row,mapping,review=cutoff_role_fixture()
    wrong=deepcopy(review);wrong['quote']='Not in source'
    with pytest.raises(ValueError,match='quote absent'):ev.cutoff_role_rows([row],mapping,[wrong])
    wrong=deepcopy(review);wrong['input_sha256']='different'
    with pytest.raises(ValueError,match='content changed'):ev.cutoff_role_rows([row],mapping,[wrong])
    with pytest.raises(ValueError,match='duplicate'):ev.cutoff_role_rows([row],mapping,[review,review])
    with pytest.raises(ValueError,match='Incomplete'):ev.cutoff_role_rows([row],mapping[:-1],[review])
    with pytest.raises(ValueError,match='Duplicate source-role'):ev.cutoff_role_rows([row,row],mapping,[review])
    with pytest.raises(ValueError,match='No source-role'):ev.cutoff_role_rows([],[],[])


def test_cutoff_role_reports_omitted_useful_claim_without_labeling_whole_answer_failed():
    row,mapping,review=cutoff_role_fixture()
    small=deepcopy(row);small.update(opaque_id='small',origin='NEW_LOCAL_ASSEMBLY',reference_packet={'claims':[]})
    small['response'].update(answer='No specific source.',sources=[])
    mapping[0]['opaque_id']='small'
    rows,aggregate=ev.cutoff_role_rows([row,small],mapping,[review])
    assert aggregate[0]['questions_losing_answer_bearing']==1
    assert aggregate[0]['answer_bearing_omitted']==1
    assert aggregate[0]['final_answer_accuracy'] is None


def test_saved_cutoff_cache_rejects_clock_evidence_and_missing_cutoffs():
    row,mapping,_=cutoff_role_fixture()
    key=ev.cutoff_response_key(row['reference_packet'],row['input'],row['weather_snapshot'],
        row['response']['agronomic_advisory']['decision_engine'],row['reference_time'])
    row.update(opaque_id=key[:24],full_key=key)
    for m in mapping:m['opaque_id']=row['opaque_id']
    packets={'q':dict(input=row['input'],weather_snapshot=row['weather_snapshot'],reference_packet=row['reference_packet'])}
    # Baseline answer records intentionally have no weather_snapshot field.
    baseline=deepcopy(row);baseline.pop('weather_snapshot')
    assert len(ev.saved_cutoff_packets([row],mapping,{'q':baseline},packets))==10
    wrong=deepcopy(row);wrong['reference_time']='other clock'
    with pytest.raises(ValueError,match='population differs'):ev.saved_cutoff_packets([wrong],mapping,{'q':baseline},packets)
    wrong=deepcopy(row);wrong['reference_packet']['claims'][0]['source_statement']='Edited source'
    with pytest.raises(ValueError,match='input/clock/Engine'):ev.saved_cutoff_packets([wrong],mapping,{'q':baseline},packets)
    with pytest.raises(ValueError,match='Incomplete'):ev.saved_cutoff_packets([row],mapping[:-1],{'q':baseline},packets)


def test_user_task_inventory_never_sends_validation_or_test_questions_to_router():
    spec=dict(crops=['a','b'],label_status='AUTHORED_NOT_GOLD',
        split_by_variant=['development','validation','test'],
        groups=[dict(id='watering',questions=['dev question','reserved validation','reserved test'])])
    config=dict(eligible_split='development',group_tasks={'watering':'IRRIGATION'},tasks={'IRRIGATION':{}})
    rows=ev.development_task_questions(spec,config)
    assert len(rows)==1 and rows[0]['question']=='dev question'
    assert rows[0]['intended_workflow']=='IRRIGATION'
    assert rows[0]['expectations_status']=='AUTHORED_NOT_GOLD'
    assert all(r['split']=='development' for r in rows)


def test_user_task_inventory_rejects_silent_family_loss_and_unmatched_split_mapping():
    spec=dict(crops=['a'],label_status='AUTHORED_NOT_GOLD',split_by_variant=['development'],
        groups=[dict(id='watering',questions=['q'])])
    config=dict(eligible_split='development',group_tasks={'watering':'IRRIGATION'},tasks={'IRRIGATION':{}})
    with pytest.raises(ValueError,match='inventory differs'):
        ev.development_task_questions(spec,config|{'group_tasks':{}})
    with pytest.raises(ValueError,match='Undefined'):
        ev.development_task_questions(spec,config|{'tasks':{}})
    with pytest.raises(ValueError,match='Split mapping'):
        ev.development_task_questions(spec|{'split_by_variant':[]},config)
    with pytest.raises(ValueError,match='development only'):
        ev.development_task_questions(spec,config|{'eligible_split':'test'})


def test_routing_contract_penalizes_spurious_task_and_missing_clarification():
    probe=dict(case_id='q',question='age harvest?',request={'crop':'ngo'},actual_canonical_topics=['HARVEST','WATER'])
    contract=dict(case_id='q',question_sha256=ev.digest(probe['question']),request_sha256=ev.digest(probe['request']),
        expected_topics=['HARVEST'],expected_clarification_fields=['spray_material'])
    rows,metrics=ev.routing_contract_metrics([probe],[contract])
    assert rows[0]['extra_topics']=='WATER' and not rows[0]['contract_pass']
    assert not rows[0]['clarification_match']
    water=next(r for r in metrics if r['topic']=='WATER')
    assert water['fp']==1 and water['precision']==0 and water['recall'] is None
    probe.update(actual_canonical_topics=['HARVEST'],clarification_fields=['spray_material'])
    assert ev.routing_contract_metrics([probe],[contract])[0][0]['contract_pass']


def test_routing_contract_rejects_different_question_population_or_context():
    probe=dict(case_id='q',question='q',request={'crop':'ngo'},actual_canonical_topics=[])
    contract=dict(case_id='q',question_sha256=ev.digest('q'),request_sha256=ev.digest(probe['request']),
        expected_topics=[],expected_clarification_fields=[])
    with pytest.raises(ValueError,match='population differs'):ev.routing_contract_metrics([probe],[])
    with pytest.raises(ValueError,match='input changed'):
        ev.routing_contract_metrics([probe|{'request':{'crop':'cai_xanh'}}],[contract])


def test_topk_reports_vacancies_separately_and_rejects_missing_labels():
    rows,grades,pool=topk_fixture(returned=3)
    scored,_=ev.topk_rows(rows,grades,pool,[10])
    assert scored[0]['returned']==3 and scored[0]['precision']==pytest.approx(.3)
    assert scored[0]['precision_returned']==1
    del grades['q']['v2']
    with pytest.raises(ValueError,match='Unjudged'):
        ev.topk_rows(rows,grades,pool,[10])


@pytest.fixture
def review(tmp_path, monkeypatch):
    rules=ev.read(ev.DEFAULT_PROTOCOL)['judge']
    packet=dict(case_id='case-1',rubric_version=ev.digest(rules),cohort_id='frozen',
                input={'question':'Câu hỏi'},answer='Một câu trả lời dễ đọc.',
                reference_packet={'text':'Bằng chứng nguyên văn.'},weather_snapshot={'text':'0,9 mm trong 24 giờ.'})
    packet['packet_sha256']=ev.digest(packet)
    item=dict(case_id=packet['case_id'],packet_sha256=packet['packet_sha256'],rubric_version=packet['rubric_version'],
              judge_run_id='run-1',judge_model='NOT_AVAILABLE',judge_backend='CODEX_AGENT_SOURCE_REVIEW',
              criteria=[dict(criterion=c,verdict='NOT_VERIFIABLE',reason='Nguồn chưa đủ.',evidence_field=None,quote=None)
                        for c in rules['criteria']])
    monkeypatch.setattr(ev,'ROOT',tmp_path)
    packets=tmp_path/'packets.jsonl';packets.write_text(json.dumps(packet,ensure_ascii=False)+'\n',encoding='utf-8')
    rubric=tmp_path/'rubric.json';ev.write(rubric,rules)
    judgment=tmp_path/'judgment.json';ev.write(judgment,item)
    return packet,rules,item,packets,rubric,judgment,tmp_path


def test_source_support_cannot_quote_its_own_answer(review):
    p,r,j,*_=review
    row=next(x for x in j['criteria'] if x['criterion']=='source_support')
    row.update(verdict='PASS',evidence_field='answer',quote=p['answer'])
    with pytest.raises(ValueError,match='cannot certify'):
        ev.validate_judgment(j,p,r)


def test_fabricated_source_quote_is_rejected(review):
    p,r,j,*_=review
    row=next(x for x in j['criteria'] if x['criterion']=='source_support')
    row.update(verdict='PASS',evidence_field='reference_packet',quote='Không có trong nguồn')
    with pytest.raises(ValueError,match='Quote absent'):
        ev.validate_judgment(j,p,r)


def test_valid_source_quote_and_explicit_unknown_are_allowed(review):
    p,r,j,*_=review
    row=next(x for x in j['criteria'] if x['criterion']=='source_support')
    row.update(verdict='PASS',evidence_field='reference_packet',quote='Bằng chứng nguyên văn.')
    assert ev.validate_judgment(j,p,r)==j


def test_tampered_packet_cannot_reuse_old_scores(review):
    p,r,j,*_=review
    p['answer']='Nội dung khác'
    with pytest.raises(ValueError,match='Packet hash changed'):
        ev.validate_judgment(j,p,r)


def test_missing_or_duplicate_criteria_are_rejected(review):
    p,r,j,*_=review
    j['criteria'][-1]=deepcopy(j['criteria'][0])
    with pytest.raises(ValueError,match='six criteria'):
        ev.validate_judgment(j,p,r)


def test_record_is_idempotent_and_conflict_does_not_replace(review):
    p,r,j,packets,rubric,judgment,tmp=review
    ledger=tmp/'ledger.jsonl'
    assert ev.record(packets,rubric,judgment,ledger)['status']=='SAVED'
    original=ledger.read_bytes()
    assert ev.record(packets,rubric,judgment,ledger)['status']=='ALREADY_SAVED_NOT_REJUDGED'
    j['criteria'][0]['reason']='Nhận xét khác'
    judgment.write_text(json.dumps(j,ensure_ascii=False),encoding='utf-8')
    with pytest.raises(ValueError,match='Conflicting'):
        ev.record(packets,rubric,judgment,ledger)
    assert ledger.read_bytes()==original


def test_unknown_is_not_scored_as_zero_and_missing_answers_stay_missing(review):
    p,r,j,packets,rubric,judgment,tmp=review
    p2=deepcopy(p);p2['case_id']='case-2';p2.pop('packet_sha256');p2['packet_sha256']=ev.digest(p2)
    with packets.open('a',encoding='utf-8') as f:f.write(json.dumps(p2,ensure_ascii=False)+'\n')
    ledger=tmp/'ledger.jsonl';ev.record(packets,rubric,judgment,ledger)
    result=ev.score(packets,rubric,ledger,tmp/'scores')
    assert result['completed_answers']==1 and result['missing_answers']==1
    assert result['completed_criterion_opinions']==6
    for row in ev.csv_rows(tmp/'scores/judge_metrics.csv'):
        assert row['pass_rate']=='' and row['scored_denominator']=='0'
        assert row['not_verifiable']=='1' and row['missing_answers']=='1'


def test_different_judges_must_not_be_pooled(review):
    p,r,j,packets,rubric,judgment,tmp=review
    ledger=tmp/'ledger.jsonl';ev.record(packets,rubric,judgment,ledger)
    j['judge_backend']='OTHER_BACKEND'
    judgment.write_text(json.dumps(j,ensure_ascii=False),encoding='utf-8')
    with pytest.raises(ValueError,match='separate ledger'):
        ev.record(packets,rubric,judgment,ledger)


def test_sealed_measurement_must_match_archive_hash(tmp_path,monkeypatch):
    monkeypatch.setattr(ev,'ROOT',tmp_path)
    folder=tmp_path/'run';folder.mkdir()
    p=folder/'metrics.csv';p.write_text('value\n1\n',encoding='utf-8')
    ev.write(folder/'manifest.json',{'files':{'metrics.csv':ev.sha(p)}})
    p.write_text('value\n2\n',encoding='utf-8')
    with pytest.raises(ValueError,match='Archived measurement changed'):
        ev.sealed(folder,'manifest.json','metrics.csv')


def test_wording_pair_rejects_weather_decision_or_citation_drift():
    before=dict(case_id='x',input_packet_sha256='p',input={'question':'q'},reference_time='clock',scope='frozen',
        response={'answer':'Giữ điều kiện [1].','summary':'cũ','status':'missing',
                  'agronomic_advisory':{'decision_engine':{'status':'BLOCKED'}},
                  'advisory_sections':{'sources':[{'source_id':'s'}],'canonical_claim_ids':['c']}})
    after=deepcopy(before);after['response']['answer']='Diễn đạt rõ hơn [1].'
    assert ev.wording_pair(before,after)['protected_state_unchanged']
    changed=deepcopy(after);changed['response']['status']='available'
    with pytest.raises(ValueError,match='Weather/Decision'):ev.wording_pair(before,changed)
    changed=deepcopy(after);changed['response']['agronomic_advisory']['decision_engine']['status']='ALLOWED'
    with pytest.raises(ValueError,match='Weather/Decision'):ev.wording_pair(before,changed)
    changed=deepcopy(after);changed['response']['answer']='Không dẫn nguồn.'
    with pytest.raises(ValueError,match='cited source set'):ev.wording_pair(before,changed)


def test_display_title_projection_guard_rejects_other_source_fields_and_arbitrary_names():
    source=dict(source_id='source-34fc463dabda5dc4fd4db628',
        source_version_id='version-5bd253f7a8088bf44a43900b8df3b8b106e9148ebe7fb5d11c3abe37be967d5f',
        source_url='https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf',
        title='Quy trình kỹ thuật sản xuất cây rau cải cúc trên địa bàn tỉnh Hưng Yên')
    public=dict(source_id=source['source_id'],document_id=source['source_version_id'],
        title=source['title'],source_url=source['source_url'],page_or_section='trang PDF 211')
    before=dict(case_id='x',input_packet_sha256='p',input={},reference_time='clock',scope='frozen',
        response=dict(answer='Giữ điều kiện [1].',sources=[public],advisory_sections={'sources':[source]}))
    after=deepcopy(before)
    after['response']['sources'][0]['title']='Tài liệu tổng hợp quy trình kỹ thuật cây trồng tại Hưng Yên'
    with pytest.raises(ValueError,match='Weather/Decision'):ev.wording_pair(before,after)
    assert ev.wording_pair(before,after,allow_display_title_projection=True)['protected_state_unchanged']
    for key,value in [('title','Tên tùy ý'),('source_url','https://example.org'),('page_or_section','trang khác'),('document_id','version-khac')]:
        changed=deepcopy(after);changed['response']['sources'][0][key]=value
        with pytest.raises(ValueError,match='exceed verified'):
            ev.wording_pair(before,changed,allow_display_title_projection=True)

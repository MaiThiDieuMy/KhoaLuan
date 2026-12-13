"""Measured scorecard arithmetic/identity guards, not semantic reference labels."""
import pytest
from pipelines import system_evaluation as e
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace


def test_publication_contract_empty_cohort_cannot_pass(tmp_path):
    run=tmp_path/'run';(run/'rag').mkdir(parents=True)
    source=run/'rag/answers.jsonl';source.write_text('',encoding='utf8')
    e.write(run/'measurement_manifest.json',{'files':{'rag/answers.jsonl':e.sha(source)}})
    e.write(run/'summary.json',{'decision':'NOT_AVAILABLE'})
    result=e.audit_publication_contract(run,tmp_path/'audit')
    assert result['decision']=='NOT_AVAILABLE_EMPTY_COHORT'
    assert result['evaluated']==0 and result['expert_accuracy'] is None


def scheduled_fixture(tmp_path,monkeypatch):
    monkeypatch.setattr(e,'ROOT',tmp_path)
    state=tmp_path/'.runtime/system_evaluation';output=tmp_path/'reports/system_evaluation'
    source=tmp_path/'backend/app/current.py';source.parent.mkdir(parents=True);source.write_text('current')
    clock=datetime(2026,11,29,tzinfo=timezone.utc)
    def runner(command,**kwargs):
        folder=tmp_path/command[-1];folder.mkdir(parents=True)
        e.table(folder/'measurements.csv',[e.metric('rag','current','bound',1,50)])
        e.write(folder/'summary.json',dict(rag_executions=100,decision_executions=450,failing_executions=0,quality_labels_reviewed=0))
        e.write(folder/'environment.json',dict(finished_at_utc=clock.isoformat()))
        e.write(folder/'measurement_manifest.json',dict(cohorts={'fixture':'same'},source_hashes={'backend/app/current.py':e.sha(source)},
            files={p.name:e.sha(p) for p in folder.iterdir()}))
        return SimpleNamespace(returncode=0)
    return state,output,source,clock,runner


def test_scheduled_run_keeps_evidence_and_does_not_repeat_a_recent_compatible_run(tmp_path,monkeypatch):
    state,output,_,clock,runner=scheduled_fixture(tmp_path,monkeypatch)
    assert e.evaluation_status(state,tmp_path,clock)['status']=='NOT_AVAILABLE'
    first=e.scheduled(output,runner=runner,clock=clock,state=state)
    assert first['status']=='PASS'
    status=e.evaluation_status(state,tmp_path,clock)
    assert status['status']=='CURRENT' and status['last_success']['quality_labels_reviewed']==0
    def forbidden(*a,**kw):pytest.fail('A logon must not duplicate a recent compatible measurement')
    assert e.scheduled(output,runner=forbidden,clock=clock+timedelta(hours=1),state=state)['status']=='ALREADY_MEASURED_RECENTLY'


def test_scheduled_failure_cannot_hide_behind_a_previous_success(tmp_path,monkeypatch):
    state,output,_,clock,runner=scheduled_fixture(tmp_path,monkeypatch)
    e.scheduled(output,runner=runner,clock=clock,state=state)
    pointer=(state/'latest_success.json').read_bytes()
    with pytest.raises(RuntimeError):
        e.scheduled(output,runner=lambda *a,**k:SimpleNamespace(returncode=1),clock=clock+timedelta(days=1),state=state)
    assert (state/'latest_success.json').read_bytes()==pointer
    assert e.evaluation_status(state,tmp_path,clock+timedelta(days=1))['status']=='FAILED'


def test_status_marks_stale_changed_and_tampered_evidence_without_accuracy_claims(tmp_path,monkeypatch):
    state,output,source,clock,runner=scheduled_fixture(tmp_path,monkeypatch)
    record=e.scheduled(output,runner=runner,clock=clock,state=state)
    assert e.evaluation_status(state,tmp_path,clock+timedelta(hours=37))['status']=='STALE'
    source.write_text('changed')
    assert e.evaluation_status(state,tmp_path,clock)['status']=='CODE_CHANGED'
    folder=tmp_path/record['run'];(folder/'measurements.csv').write_text('tampered')
    assert e.evaluation_status(state,tmp_path,clock)['status']=='INVALID_EVIDENCE'


def test_scheduled_job_lock_prevents_two_workers_and_path_escape(tmp_path,monkeypatch):
    from pipelines.weather.surface_operations import lease
    state,output,_,clock,runner=scheduled_fixture(tmp_path,monkeypatch)
    with lease(state),pytest.raises(RuntimeError,match='ANOTHER_MAINTENANCE'):
        e.scheduled(output,runner=runner,clock=clock,state=state)
    with pytest.raises(ValueError,match='reports/system_evaluation'):
        e.scheduled(tmp_path/'elsewhere',runner=runner,clock=clock,state=state)


def saved(tmp_path,name,rows,cohort='same'):
    out=tmp_path/name;out.mkdir()
    e.table(out/'measurements.csv',rows)
    e.write(out/'measurement_manifest.json',dict(cohorts={'fixture':cohort},files={'measurements.csv':e.sha(out/'measurements.csv')}))
    return out


def test_comparison_keeps_improvements_regressions_and_missing_labels(tmp_path):
    a=[e.metric('weather','frozen','MAE',2,10,direction='lower'),
       e.metric('rag','current','accuracy',None,0),e.metric('weather','frozen','Bias',-.2,10,direction='zero')]
    b=[e.metric('weather','frozen','MAE',3,10,direction='lower'),
       e.metric('rag','current','accuracy',None,0),e.metric('weather','frozen','Bias',.1,10,direction='zero')]
    result=e.compare(saved(tmp_path,'a',a),saved(tmp_path,'b',b),tmp_path/'comparison')
    assert result=={'NOT_AVAILABLE':1,'IMPROVED':1,'REGRESSED':1}


def test_comparison_rejects_changed_population_and_tampered_table(tmp_path):
    rows=[e.metric('rag','current','success',1,50)]
    a=saved(tmp_path,'a',rows);b=saved(tmp_path,'b',rows,cohort='different')
    with pytest.raises(ValueError,match='identical'):e.compare(a,b,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()
    (a/'measurements.csv').write_text('tampered')
    with pytest.raises(ValueError,match='checksum'):e.compare(a,b,tmp_path/'bad')


def test_more_actions_is_a_coverage_change_not_quality_gain(tmp_path):
    a=[e.metric('decision','full','actions',.1,150,scope='DESCRIPTIVE_COVERAGE_NOT_CORRECTNESS')]
    b=[e.metric('decision','full','actions',.9,150,scope='DESCRIPTIVE_COVERAGE_NOT_CORRECTNESS')]
    result=e.compare(saved(tmp_path,'a',a),saved(tmp_path,'b',b),tmp_path/'comparison')
    assert result=={'COVERAGE_CHANGED':1}


def test_no_citation_denominator_is_unavailable_not_perfect():
    assert e.ratio('rag','current','citations',0,0)['value'] is None
    assert e.ratio('rag','current','citations',0,4)['value']==0
    with pytest.raises(ValueError):e.metric('rag','current','wrong',float('nan'),1)
    with pytest.raises(ValueError):e.ratio('rag','current','wrong',5,4)


def test_rag_engineering_pass_does_not_create_semantic_accuracy():
    rows=[dict(variant='canonical_reference',engineering_checks={'citations_bound':True},error=None,
               response={'sources':[{'id':'fixture'}]},runtime_ms=2.)]
    measured=e.summarize_rag(rows)
    assert next(r for r in measured if r['metric']=='citations_bound')['value']==1
    assert next(r for r in measured if r['metric']=='answer_correctness')['value'] is None


def test_full_source_passage_can_move_to_expandable_reference_but_cannot_change():
    from pipelines.knowledge.agronomy_evaluation import canonical_source_text_present
    expected='Chỉ khi đã cấy: 3–4 cm [1].'
    response=dict(answer='Thông tin thời tiết.',advisory_sections=dict(conditional_references=[expected]))
    assert canonical_source_text_present(expected,response)
    for changed in ['3–4 cm [1].','Chỉ khi đã cấy: 30–40 cm [1].','Chỉ khi đã cấy: 3–4 cm [9].']:
        response['advisory_sections']['conditional_references']=[changed]
        assert not canonical_source_text_present(expected,response)


def test_public_source_contract_v3_keeps_all_claims_and_shared_condition_ownership():
    from pipelines.knowledge.agronomy_evaluation import canonical_public_projection_retained as retained
    request=SimpleNamespace(question='Bón thế nào?',crop='ngo')
    condition='Chỉ sau lần bón trước 10–15 ngày; không phải tuổi sau gieo.'
    expected=dict(main_answer='A [1].\n\nPhạm vi và điều kiện của [1]:\n– '+condition,
                  reasons=['B [2].\n\nPhạm vi và điều kiện của [2]:\n– '+condition],sources=[{},{}])
    response=dict(answer='Thời tiết.',advisory_sections=dict(main_answer='A [1].',
        reasons=['B [2].','Điều kiện chung của [1] [2]:\n– '+condition+' [3]']))
    assert retained(expected,response,request)
    for changed in ['Sau lần bón trước 10–15 ngày; không phải tuổi sau gieo.',
                    condition.replace('10–15','1–5'),condition.replace('lần bón trước','gieo')]:
        response['advisory_sections']['reasons'][-1]='Điều kiện chung của [1] [2]:\n– '+changed
        assert not retained(expected,response,request)
    response['advisory_sections']['reasons']=['B [2].','Điều kiện chung của [1]:\n– '+condition]
    assert not retained(expected,response,request), 'Source2 must retain its condition'
    response['advisory_sections']['reasons']=['Điều kiện chung của [1] [2]:\n– '+condition]
    assert not retained(expected,response,request), 'The second claim cannot disappear'


def test_source_contract_v3_does_not_accept_care_hidden_in_internal_trace():
    from pipelines.knowledge.agronomy_evaluation import canonical_public_projection_retained as retained
    expected=dict(main_answer='Chăm sóc có điều kiện [1].',reasons=[],sources=[{}])
    response=dict(answer='Có nguồn [1].',advisory_sections=dict(main_answer='Có nguồn [1].',
        source_review_notes=[expected['main_answer']]))
    assert not retained(expected,response,SimpleNamespace(question='Tưới thế nào?',crop='ngo'))
    response['advisory_sections']['scope_comparison_original_sections']=dict(main_answer=expected['main_answer'])
    assert not retained(expected,response,SimpleNamespace(question='Tưới thế nào?',crop='rau_muong'))


def test_changed_source_contract_cannot_be_compared_as_the_old_metric(tmp_path):
    a=[e.metric('rag','current','source_text_present',1,50)]
    b=[e.metric('rag','current','source_text_present',1,50,scope='PUBLIC_STRUCTURED_SOURCE_CONTRACT_V2')]
    old=saved(tmp_path,'old',a);new=saved(tmp_path,'new',b)
    with pytest.raises(ValueError,match='meaning changed'):e.compare(old,new,tmp_path/'compare')
    assert e.compare(old,new,tmp_path/'explicit',record_incompatible_metrics=True)=={'EXCLUDED_METRIC_MEANING_CHANGED':1}
    assert e.csv_rows(tmp_path/'explicit/before_after.csv')[0]['delta']==''


def publication_fixture():
    expected=dict(main_answer='Chỉ khi đã cấy: giữ khoảng 3–4 cm [1] (Điều kiện chung cho cây.).',
        reasons=['Phạm vi và điều kiện của [1]:\n– Hạn chế nguồn: Không đổi DAS thành DAT.'],sources=[{}])
    response=dict(answer='',advisory_sections=dict(main_answer='Chỉ khi đã cấy: giữ khoảng 3–4 cm [1].',
        reasons=['Phạm vi và điều kiện của [1]:\n– Giới hạn: Không đổi ngày sau gieo thành ngày sau cấy.'],
        notes=['Phạm vi nguồn dùng chung:\n\n[1] (Điều kiện chung cho cây.)']))
    # A source annotation's punctuation is preserved too.
    expected['main_answer']=expected['main_answer'].replace('cây.).','cây.)')
    response['advisory_sections']['main_answer']=response['advisory_sections']['main_answer'].removesuffix('.')
    return expected,response,SimpleNamespace(question='Cấy thế nào?',crop='ngo')


def test_source_publication_v4_accepts_declared_aliases_and_visible_owned_scope():
    from pipelines.knowledge.agronomy_evaluation import canonical_publication_audit as audit
    expected,response,request=publication_fixture()
    assert audit(expected,response,request)['passed']


@pytest.mark.parametrize('fault',['claim','condition','number','age_origin','scope_owner','condition_owner','negation'])
def test_source_publication_v4_rejects_real_loss_even_with_forged_internal_ledger(fault):
    from pipelines.knowledge.agronomy_evaluation import canonical_publication_audit as audit
    expected,response,request=publication_fixture();s=response['advisory_sections']
    if fault=='claim':s['main_answer']='Có nguồn [1].'
    elif fault=='condition':s['reasons']=[]
    elif fault=='number':s['main_answer']=s['main_answer'].replace('3–4','30–40')
    elif fault=='age_origin':s['reasons'][0]=s['reasons'][0].replace('ngày sau gieo','ngày sau cắt')
    elif fault=='scope_owner':s['notes'][0]=s['notes'][0].replace('[1]','[9]')
    elif fault=='condition_owner':s['reasons'][0]=s['reasons'][0].replace('[1]','[9]')
    else:s['main_answer']=s['main_answer'].replace('Chỉ khi đã cấy: ','')
    s['original_sections']=expected
    s['public_wording_compaction']={'edits':[{'before':expected['main_answer'],'after':s['main_answer']}]}
    assert not audit(expected,response,request)['passed']


def test_source_publication_preview_restores_missing_condition_without_mutating_original():
    from copy import deepcopy
    from pipelines.knowledge.agronomy_evaluation import canonical_publication_audit as audit
    from app.services.agronomy.farmer_answer import preview_source_publication
    expected,response,request=publication_fixture()
    response['advisory_sections']['reasons']=[]
    old=deepcopy(response);before=audit(expected,response,request)
    response['advisory_sections']=preview_source_publication(response['advisory_sections'],before['missing'])
    assert audit(expected,response,request)['passed']
    assert old['advisory_sections']['reasons']==[]
    assert response['advisory_sections']['main_answer']==old['advisory_sections']['main_answer']
    assert response['advisory_sections']['source_publication_preview']['action_authorized'] is False
    assert not response['advisory_sections']['source_publication_preview']['serving_enabled']


def test_source_publication_preview_preserves_condition_and_scope_of_restored_claim():
    from copy import deepcopy
    from pipelines.knowledge.agronomy_evaluation import canonical_publication_audit as audit
    from app.services.agronomy.farmer_answer import preview_source_publication
    expected,response,request=publication_fixture()
    expected['main_answer']+='\n\n'+expected['reasons'][0]
    expected['reasons']=[]
    response['advisory_sections']['main_answer']='Thời tiết còn thiếu.'
    response['advisory_sections']['reasons']=[];response['advisory_sections']['notes']=[]
    original=deepcopy(response['advisory_sections'])
    missing=audit(expected,response,request)['missing']
    preview=preview_source_publication(original,missing)
    assert original==response['advisory_sections']
    response['advisory_sections']=preview
    assert audit(expected,response,request)['passed']
    assert len(preview['conditional_references'])==1, 'Claim already carries its condition; no duplicate restoration'


def test_verbatim_source_appendix_retains_strict_contract_without_replacing_main_answer():
    from copy import deepcopy
    from app.services.agronomy.farmer_answer import preview_verbatim_source_appendix
    from pipelines.knowledge.agronomy_evaluation import canonical_public_projection_retained
    expected,response,request=publication_fixture()
    response['advisory_sections']['main_answer']='Thông tin chính cần giữ.'
    response['advisory_sections']['reasons']=[]
    before=deepcopy(response['advisory_sections'])
    response['advisory_sections']=preview_verbatim_source_appendix(before,expected)
    assert before['main_answer']==response['advisory_sections']['main_answer']
    assert before['reasons']==[]
    assert canonical_public_projection_retained(expected,response,request)
    assert not response['advisory_sections']['source_publication_preview']['serving_enabled']


def test_empty_decision_outputs_expose_coverage_without_fabricated_gold():
    rows=[dict(baseline='full_engine',execution_status='EXECUTED',technical_checks={},output={},latency_ms=2.)]
    measured=e.summarize_decision(rows)
    assert next(r for r in measured if r['metric']=='execution_success')['value']==1
    assert next(r for r in measured if r['metric']=='answers_with_care_actions')['value']==0
    assert next(r for r in measured if r['metric']=='decision_accuracy')['value'] is None


def test_technical_gate_does_not_approve_failed_replay():
    assert e.technical_gate([{'case_id':'bad'}])=='NO_GO_TECHNICAL_FAILURES'
    assert 'QUALITY_PENDING' in e.technical_gate([])


def test_publication_mutations_change_visible_data_and_keep_trace_for_negative_control():
    from copy import deepcopy
    from pipelines.knowledge.agronomy_evaluation import canonical_publication_audit as audit
    expected,response,request=publication_fixture();old=deepcopy(response)
    controls=e.publication_mutations(expected,response)
    assert {'visible_text_removed','citation_owner','source_number','source_negation','source_condition_removed'} <= {k for k,_ in controls}
    assert response==old
    for name,mutated in controls:
        assert mutated['advisory_sections']['diagnostic_original_sections']==expected
        assert not audit(expected,mutated,request)['passed'],name


def test_public_mutation_cannot_erase_or_use_internal_original_as_visible_text():
    expected,response,_=publication_fixture()
    response['advisory_sections']['original_sections']=expected
    result=e._map_public_response(response,lambda _: '')
    assert result['advisory_sections']['original_sections']==expected
    assert result['advisory_sections']['main_answer']==''
    assert response['advisory_sections']['main_answer']


def test_ablation_agreement_is_case_paired_and_skips_unknown_decisions():
    def row(case,baseline,decision):
        return dict(case_id=case,baseline=baseline,execution_status='EXECUTED',
            output={'agronomic_advisory':{'irrigation_planning':{'decision':decision}}})
    rows=[row('a','full_engine','MONITOR'),row('a','weather_only','MONITOR'),
          row('b','full_engine','DIFFERENT'),row('b','weather_only','MONITOR'),row('a','rag_only',None)]
    result=e.decision_agreement(rows)
    assert result['weather_only']['same_decisions']==1 and result['weather_only']['changed_decisions']==1
    assert result['rag_only']['decision_pairs']==0
    with pytest.raises(ValueError):e.decision_agreement(rows+[rows[0]])


def test_comparison_rejects_duplicate_metric_rows(tmp_path):
    row=e.metric('rag','current','success',1,50)
    a=saved(tmp_path,'a',[row,row]);b=saved(tmp_path,'b',[row])
    with pytest.raises(ValueError,match='Duplicate'):e.compare(a,b,tmp_path/'bad')


def test_presentation_audit_reports_regressions_and_provenance_changes_without_quality_gold():
    from copy import deepcopy
    row=dict(case_id='fixture',variant='canonical_reference',input={'question':'same'},reference_time='fixed',
        reference_packet={'claims':[{'source_statement':'20 C','evidence_id':'e'}]},
        response={'answer':'Action [1]\n\nSteps:\n• Action [1]\n• Review agronomic transfer', 'sources':[{'id':'e'}]})
    after=deepcopy(row);after['response']['answer']='Action [1]'
    rows,summary=e.presentation_comparison([row],[after])
    assert rows[0]['provenance_unchanged'] and summary['before_duplicate_units']==1
    assert summary['after_duplicate_units']==0 and summary['after_answers_with_audit_markers']==0
    assert summary['before_main_first_eligible']==0  # absent sections are not fabricated passes
    after['response']['sources']=[]
    assert e.presentation_comparison([row],[after])[1]['provenance_unchanged']==0
    assert 'accuracy' not in summary
    with pytest.raises(ValueError,match='Duplicate'):e.presentation_comparison([row,row],[after])
    after['input']={'question':'different'}
    with pytest.raises(ValueError,match='questions'):e.presentation_comparison([row],[after])


def test_presentation_audit_measures_answer_first_and_source_narration():
    from copy import deepcopy
    row=dict(case_id='style',variant='canonical_reference',input={},reference_time='fixed',reference_packet=None,
        response={'answer':'LABEL\n\nTheo nguồn, kiểm tra cây.',
            'advisory_sections':{'main_answer':'Theo nguồn, kiểm tra cây.'},'sources':[]})
    after=deepcopy(row)
    after['response'].update(answer='Kiểm tra cây.\n\nLABEL',advisory_sections={'main_answer':'Kiểm tra cây.'})
    summary=e.presentation_comparison([row],[after])[1]
    assert summary['before_main_first']==0 and summary['after_main_first']==1
    assert summary['before_main_first_eligible']==summary['after_main_first_eligible']==1
    assert summary['before_source_narration']==1 and summary['after_source_narration']==0


def test_presentation_audit_counts_clarifications_without_a_retrieval_packet(tmp_path):
    row=dict(case_id='clarify',variant='canonical_reference',input={'question':'which species?'},
        reference_time='fixed',reference_packet=None,response={'answer':'Please clarify.', 'sources':[]})
    assert e.presentation_comparison([row],[row])[1]['provenance_unchanged']==1
    folders=[]
    for name in ('old','new'):
        folder=saved(tmp_path,name,[e.metric('rag','current','success',1,1)])
        (folder/'rag').mkdir();e.write(folder/'rag/answers.jsonl',row)
        # write() emits pretty JSON; the actual artifact is JSONL.
        import json
        (folder/'rag/answers.jsonl').write_text(json.dumps(row)+'\n',encoding='utf-8')
        manifest=e.read(folder/'measurement_manifest.json')
        manifest['files']['rag/answers.jsonl']=e.sha(folder/'rag/answers.jsonl')
        (folder/'measurement_manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
        folders.append(folder)
    assert e.compare(*folders,tmp_path/'ok')=={'UNCHANGED':1}
    (folders[1]/'rag/answers.jsonl').write_text('tampered',encoding='utf-8')
    with pytest.raises(ValueError,match='checksum'):e.compare(*folders,tmp_path/'bad')

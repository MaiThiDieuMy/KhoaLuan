"""Freeze, provenance, family/clock and full-source judge contract checks."""
from datetime import datetime,timezone,timedelta
import copy
import json

import pytest

from pipelines.knowledge import answer_confirmation as confirmation


def test_content_review_cannot_rebind_a_real_quote_to_another_answer_or_forecast():
    context={'request':{'dashboard_window':{'timezone':'Asia/Ho_Chi_Minh'}},
             'uncertainty':{'values':[{'quantiles':{'tp':[0.01,0.58,5.04]}}]}}
    answer='P90 is 2.74 mm.'
    item=dict(case_id='q',arm='gemini_candidate',criterion='weather_values',finding='ISSUE',
        answer_sha256=confirmation.digest(answer),context_sha256=confirmation.digest(context),
        answer_quote='P90 is 2.74 mm.',reason='Point value has been described as a quantile.',
        context_anchors=[{'path':['uncertainty','values',0,'quantiles','tp'],'value':[0.01,0.58,5.04]}])
    args=({'q':{'family_id':'quantile','crop_id':'ngo'}},{('q','gemini_candidate'):answer},{'q':context})
    checked=confirmation.bind_content_findings([item],*args)
    assert checked[0]['human_verified_label'] is None and checked[0]['adjudicated_label'] is None
    assert checked[0]['scope']=='TARGETED_CRITERION_ONLY_NOT_FULL_ANSWER_CERTIFICATION'
    with pytest.raises(ValueError,match='identity changed'):
        confirmation.bind_content_findings([item],args[0],{('q','gemini_candidate'):answer+' Edited.'},args[2])
    wrong=copy.deepcopy(item);wrong['context_anchors'][0]['value']=[0.01,0.58,2.74]
    with pytest.raises(ValueError,match='anchor differs'):
        confirmation.bind_content_findings([wrong],*args)
    wrong=copy.deepcopy(item);wrong['context_anchors'][0]['value']=[False,0.58,5.04]
    with pytest.raises(ValueError,match='anchor differs'):
        confirmation.bind_content_findings([wrong],*args)
    wrong=copy.deepcopy(item);wrong['answer_quote']='P90 is 5.04 mm.'
    with pytest.raises(ValueError,match='quote absent'):
        confirmation.bind_content_findings([wrong],*args)


def test_semantic_exposure_requires_prior_literal_evidence_and_never_certifies_unseen():
    cohort=[dict(case_id='a',family_id='f',crop_id='cai_xanh',input={'question':'Cải xanh có dùng DAS thay DAT không?'}),
            dict(case_id='b',family_id='f',crop_id='xa_lach',input={'question':'Xà lách có dùng DAS thay DAT không?'})]
    old=[dict(path='old.jsonl',case_id='old',question='DAS có thay DAT được không?')]
    review=dict(family_id='f',representative_case_id='a',new_question=cohort[0]['input']['question'],
        category='PRIOR_CONSTRUCT_OVERLAP',reason='Same age-clock distinction.',prior_questions=copy.deepcopy(old))
    result=confirmation.bind_exposure_reviews([review],cohort,old)
    assert result[0]['case_ids']==['a','b'] and result[0]['certified_unseen'] is False
    assert result[0]['human_verified_label'] is None and result[0]['adjudicated_label'] is None
    with pytest.raises(ValueError,match='every frozen family'):
        confirmation.bind_exposure_reviews([],cohort,old)
    wrong=copy.deepcopy(review);wrong['category']='CERTIFIED_UNSEEN'
    with pytest.raises(ValueError,match='cannot certify'):
        confirmation.bind_exposure_reviews([wrong],cohort,old)
    wrong=copy.deepcopy(review);wrong['prior_questions'][0]['question']='Unrecorded prior wording'
    with pytest.raises(ValueError,match='absent from frozen pool'):
        confirmation.bind_exposure_reviews([wrong],cohort,old)
    changed=copy.deepcopy(cohort);changed[1]['input']['question']='Xà lách tưới thế nào?'
    with pytest.raises(ValueError,match='distinct tasks'):
        confirmation.bind_exposure_reviews([review],changed,old)


def test_full_content_audit_counts_empty_reference_panel_and_failed_generation_separately(tmp_path,monkeypatch):
    run=tmp_path/'run';capture=tmp_path/'capture';generation=tmp_path/'generation'
    for folder in (run,capture,generation):folder.mkdir()
    confirmation.write(run/'manifest.json',{'frozen':True})
    case=dict(case_id='q',family_id='f',crop_id='ngo',input={'question':'Q'})
    confirmation.jsonl(run/'answer_confirmation_dataset.jsonl',[case])
    confirmation.write(capture/'artifact_manifest.json',{'frozen':True})
    baseline={'q':dict(status='EXECUTED',full_answer='No citation.',response={})}
    monkeypatch.setattr(confirmation,'verify_capture',lambda a,b:baseline)
    confirmation.write(generation/'execution_plan.json',{'dataset_manifest_sha256':confirmation.sha(run/'manifest.json')})
    confirmation.write(generation/'CONF-q__gemini_base.json',dict(case_id='q',arm='gemini_base',status='RESPONDED',full_answer='Claim [1].'))
    confirmation.write(generation/'CONF-q__gemini_candidate.json',dict(case_id='q',arm='gemini_candidate',status='API_FAILED'))
    confirmation.write(generation/'generation_manifest.json',{'files':{p.name:confirmation.sha(p) for p in generation.iterdir()}})
    plan=tmp_path/'review.json';confirmation.write(plan,{'reviews':[]})
    output=tmp_path/'audit'
    summary=confirmation.audit_content(run,capture,generation,plan,output)
    assert summary['planned_answers']==3 and summary['available_answers']==2 and summary['unavailable_answers']==1
    assert summary['answers_with_dangling_citations']==1 and summary['generated_reference_panels_identical']==1
    assert summary['compatible_citation_pairs']==0 and summary['excluded_citation_pairs']==1
    import csv
    with (output/'answer_content_checks.csv').open(encoding='utf-8-sig',newline='') as stream:checks=list(csv.DictReader(stream))
    failed=next(r for r in checks if r['arm']=='gemini_candidate')
    assert failed['has_dangling_citation']=='' and failed['weather_values']==''
    assert all(r['full_semantic_content_correctness']=='' for r in checks)


def test_grouped_citations_cannot_hide_a_missing_source_among_valid_sources():
    body='Valid group [1, 2] and mixed group [2, 9]; repeated [1][2], alternative [1; 2].'
    panel='\n\nNguồn:\n[1] First source.\n[2] Second source.'
    assert confirmation.numeric_citation_ids(body)-confirmation.numeric_citation_ids(panel)=={'9'}
    assert confirmation.numeric_citation_ids('Quantiles [0.1, 0.5, 0.9]; temperature [22.57, 25.25].')==set()


def clock():return datetime(2026,12,2,5,tzinfo=timezone.utc)


def test_balanced_candidate_cohort_keeps_families_and_unknown_expert_labels():
    rows=confirmation.cases(clock())
    assert len(rows)==100 and len({r['family_id'] for r in rows})==20
    assert len({r['case_id'] for r in rows})==100
    assert all(sum(r['crop_id']==crop for r in rows)==20 for crop in confirmation.CROPS)
    assert all(r['human_verified_label'] is None and r['expected_assessment'] is None and
        r['supporting_evidence_ids'] is None and r['expert_review_status']=='UNREVIEWED' for r in rows)
    assert all(r['independence_status'].startswith('NOT_CERTIFIED') for r in rows)
    assert all(r['split']=='confirmation_candidate' for r in rows)


def test_candidate_times_cross_local_midnight_without_unbounded_windows():
    rows=confirmation.cases(clock())
    for r in rows:
        window=r['input'].get('dashboard_window')
        if window:
            a,b=(datetime.fromisoformat(window[k]) for k in ('start','end'))
            assert a.tzinfo is not None and a<b and b-a<=timedelta(days=15)
            if r['family_id']=='MIDNIGHT_WINDOW':
                assert (a.hour,b.hour)==(22,2) and b.date()-a.date()==timedelta(days=1)
            if r['family_id']=='PARTIAL_ACCUMULATION':assert b-a==timedelta(hours=2)
    with pytest.raises(ValueError,match='timezone'):confirmation.cases(datetime(2026,12,2))


def test_crop_age_clocks_and_observations_are_explicit_authored_inputs():
    for r in confirmation.cases(clock()):
        request=r['input']
        assert r['farm_context_origin']=='AUTHORED_NOT_OBSERVED_FIELD_DATA'
        if r['family_id']=='REGROWTH_CLOCK':assert (request['crop_age_days'],request['age_basis'])==(8,'DAC')
        elif r['family_id']=='DAS_DAT_DIFFERENT_CLOCKS':assert request['age_basis']=='DAS'
        if r['family_id']=='UNOBSERVED_DISEASE_PRECONDITION':
            assert request['field_observations']['symptoms_observed'] is False
        assert not any(k in request for k in ('soil','soil_moisture','soil_type','irrigation_history'))


def test_all_authored_requests_pass_actual_schema():
    from app.schemas.chat import ChatRequest
    for r in confirmation.cases(clock()):assert ChatRequest(**r['input']).crop==r['crop_id']


def test_lexical_crop_neutral_duplicate_is_not_semantic_certification():
    assert confirmation.normal('Tưới cải xanh ngày mai?')==confirmation.normal('Tưới xà lách ngày mai?')
    assert confirmation.similarity('Tưới cải xanh ngày mai?','Tưới xà lách ngày mai?')==1
    assert confirmation.similarity('tưới cây','thu hoạch lá')==0


def test_source_panel_remains_complete_in_blind_and_repeat_requests():
    case=confirmation.cases(clock())[0]
    predictions={arm:'Thân câu '+arm+'\n\nNguồn:\n[1] Đúng điều kiện và URL gốc.' for arm in
                 ('rule_renderer','gemini_base','gemini_candidate')}
    original=copy.deepcopy(predictions)
    normal,key=confirmation.judge_payload(case,predictions,{'frozen':True},'normal')
    repeat,key2=confirmation.judge_payload(case,predictions,{'frozen':True},'repeat')
    reverse,key3=confirmation.judge_payload(case,predictions,{'frozen':True},'reverse')
    assert normal==repeat and key==key2
    assert [a['answer'] for a in normal['answers']]==[a['answer'] for a in reverse['answers']][::-1]
    for payload,mapping in ((normal,key),(reverse,key3)):
        assert all(a['answer']==predictions[mapping[a['blind_id']]] for a in payload['answers'])
        assert all('Nguồn:' in a['answer'] and 'URL gốc.' in a['answer'] for a in payload['answers'])
        assert all('arm' not in a for a in payload['answers'])
    assert predictions==original
    with pytest.raises(ValueError,match='actual answers'):
        confirmation.judge_payload(case,{'rule_renderer':'only'},None,'normal')


def test_reference_tail_split_is_lossless():
    full='Một câu có [1].\n\nNguồn:\n[1] Điều kiện không được bỏ.\nhttps://example.invalid'
    body,tail=confirmation.split_answer(full)
    assert body+tail==full and tail.startswith('\n\nNguồn:')
    assert confirmation.split_answer('Không có nguồn')==('Không có nguồn','')


def test_shared_source_transport_is_lossless_for_every_full_answer_including_newlines():
    payload={'context':{'source':'full'},'answers':[
        {'blind_id':'A1','answer':'Thân một\n\nNguồn:\n[1] Giữ nguyên điều kiện\nhttps://example.invalid'},
        {'blind_id':'A2','answer':'Thân hai dài hơn\n\nNguồn:\n[1] Giữ nguyên điều kiện\nhttps://example.invalid'}]}
    original=copy.deepcopy(payload); wire=confirmation.judge_wire_payload(payload)
    assert wire['shared_reference_panel'].startswith('\n\nNguồn:')
    assert all(row['answer']+wire['shared_reference_panel']==full['answer'] for row,full in zip(wire['answers'],payload['answers']))
    assert wire['context']==payload['context'] and payload==original
    payload['answers'][1]['answer']+='\nMột hạn chế nguồn khác'
    assert confirmation.judge_wire_payload(payload)==payload


def test_rule_only_judge_is_explicit_separate_and_cannot_claim_order_stability():
    case=confirmation.cases(clock())[0]
    answers={'rule_renderer':'Câu đầy đủ\n\nNguồn:\n[1] Trích nguyên nguồn.'}
    a,key=confirmation.judge_payload(case,answers,{'frozen':True},'normal',rule_only=True)
    b,key2=confirmation.judge_payload(case,answers,{'frozen':True},'repeat',rule_only=True)
    assert a==b and key==key2=={'A1':'rule_renderer'}
    assert a['answers'][0]['answer']==answers['rule_renderer']
    with pytest.raises(ValueError,match='requires multiple'):
        confirmation.judge_payload(case,answers,{},'reverse',rule_only=True)


def test_explicit_partial_arm_protocol_preserves_missing_generation_without_synthetic_answer():
    case=confirmation.cases(clock())[0]
    answers={'rule_renderer':'Đáp án thật và nguồn','gemini_base':'Một đầu ra Gemini thực tế'}
    a,mapping=confirmation.judge_payload(case,answers,{},'normal',allow_partial_arms=True)
    b,mapping2=confirmation.judge_payload(case,answers,{},'repeat',allow_partial_arms=True)
    assert a==b and mapping==mapping2
    assert set(mapping.values())==set(answers) and len(a['answers'])==2
    assert all(row['answer']==answers[mapping[row['blind_id']]] for row in a['answers'])
    with pytest.raises(ValueError,match='actual rule answer'):
        confirmation.judge_payload(case,{'gemini_base':'Only model output'}, {}, 'normal',allow_partial_arms=True)


def test_continuation_never_retries_failed_or_uncertain_provider_attempts(tmp_path):
    jobs=[dict(case_id='CONF-01-cai_xanh',arm=a,request_sha256=a) for a in ('base','candidate','third')]
    confirmation.write(tmp_path/'execution_plan.json',dict(request_packet_sha256='packet',dataset_manifest_sha256='dataset',model='model'))
    for j,status in zip(jobs,('RESPONDED','API_FAILED')):
        confirmation.write(tmp_path/(j['case_id']+'__'+j['arm']+'.json'),dict(**j,status=status))
    remaining,inherited=confirmation.continued_generation_jobs(jobs,tmp_path,packet_sha256='packet',dataset_sha256='dataset',model='model')
    assert remaining==[jobs[2]] and len(inherited)==2
    with pytest.raises(ValueError,match='identical frozen'):
        confirmation.continued_generation_jobs(jobs,tmp_path,packet_sha256='changed',dataset_sha256='dataset',model='model')
    confirmation.write(tmp_path/'CONF-01-cai_xanh__third.attempt',{'status':'ATTEMPTED'})
    with pytest.raises(ValueError,match='Unresolved attempted request'):
        confirmation.continued_generation_jobs(jobs,tmp_path,packet_sha256='packet',dataset_sha256='dataset',model='model')


def test_unmeasured_content_is_not_automatic_pass():
    result=confirmation.content_checks(confirmation.cases(clock())[0],{'answer':'Có câu trả lời'})
    assert result['nonempty'] is True
    assert result['numeric_factual_correctness'] is None
    assert result['semantic_relevance'] is None and result['agronomic_correctness'] is None


def test_evidence_projection_retains_all_selected_claims_and_selected_quantiles():
    case=confirmation.cases(clock())[0]
    claims=[{'evidence_id':str(i),'full_condition':'Điều kiện '+str(i)} for i in range(7)]
    response={'weather':{'values':[{'target':'tp','lead_time_hours':6,'corrected_value':.2,'unit':'mm/6h'}]},
        'research_weather':{'uncertainty':{'values':[{'lead_time_hours':6,'quantiles':[1,2,3]},
            {'lead_time_hours':12,'quantiles':[4,5,6]}]}},
        'agronomic_advisory':{'canonical_retrieval':{'claims':claims}}}
    original=copy.deepcopy(response)
    projection=confirmation.evidence_projection(case,response)
    assert projection['source_claims']==claims
    assert [r['lead_time_hours'] for r in projection['uncertainty']['values']]==[6]
    assert projection['weather_values']['rows'][0][4]==.2
    assert response==original


def test_decision_projection_declares_omitted_trace_without_sending_recursive_corpus():
    case=confirmation.cases(clock())[0]
    engine={'status':'reference','selected_care_actions':[], 'stage_estimate':{'status':'unknown'},
        'reasoning_trace':{'duplicated_corpus':'x'*100000}, 'lifecycle_profile':{'all_sources':['source']}}
    response={'agronomic_advisory':{'decision_engine':engine,'canonical_retrieval':{'claims':[{'source_statement':'Full original statement'}]}}}
    result=confirmation.evidence_projection(case,response)
    assert result['decision']=={'status':'reference','selected_care_actions':[],'stage_estimate':{'status':'unknown'}}
    assert result['decision_projection']['omitted_trace_fields']==['lifecycle_profile','reasoning_trace']
    assert result['decision_projection']['full_decision_sha256']==confirmation.digest(engine)
    assert result['source_claims']==response['agronomic_advisory']['canonical_retrieval']['claims']
    assert len(confirmation.packed(result))<5000


def test_network_gates_run_before_credentials_or_input_reads(tmp_path):
    with pytest.raises(RuntimeError,match='remote execution'):
        confirmation.execute_generation(tmp_path,tmp_path,tmp_path,tmp_path/'out')
    with pytest.raises(RuntimeError,match='remote execution'):
        confirmation.execute_judge(tmp_path,tmp_path,tmp_path,tmp_path/'out')
    assert not (tmp_path/'out').exists()
    with pytest.raises(ValueError,match='New-job budget'):
        confirmation.execute_judge(tmp_path,tmp_path,tmp_path,tmp_path/'out',allow_remote=True,max_new_jobs=-1)
    assert not (tmp_path/'out').exists()


def judge_continuation_fixture(tmp_path):
    schedule=[dict(case_id='CONF-01-cai_xanh',variant='normal'),dict(case_id='CONF-02-ngo',variant='normal')]
    plan=dict(input_manifest_sha256='dataset',capture_sha256='capture',generation_plan_sha256='generation',
        model='judge',rule_only=False,allow_partial_arms=True,schedule=schedule,
        transport_protocol='full_answers_lossless_shared_sources_v3_exact_cardinality_explicit_style_only')
    confirmation.write(tmp_path/'execution_plan.json',plan)
    kwargs=dict(dataset_sha256='dataset',capture_sha256='capture',generation_plan_sha256='generation',
        model='judge',rule_only=False,allow_partial_arms=True)
    return schedule,kwargs


def test_judge_continuation_never_retries_failed_attempts_or_changes_prior_bytes(tmp_path):
    schedule,kwargs=judge_continuation_fixture(tmp_path)
    record=dict(case_id=schedule[0]['case_id'],variant='normal',status='JUDGE_FAILED',http_status=429,request_sha256='request')
    p=tmp_path/(record['case_id']+'__normal.json')
    confirmation.write(p,record);confirmation.write(p.with_suffix('.attempt'),dict(request_sha256='request'))
    before=p.read_bytes()
    remaining,inherited=confirmation.continued_judge_jobs(schedule,tmp_path,**kwargs)
    assert remaining==schedule[1:] and list(inherited)==[p.name] and p.read_bytes()==before
    with pytest.raises(ValueError,match='identical cohort'):
        confirmation.continued_judge_jobs(schedule,tmp_path,**{**kwargs,'model':'different'})
    with pytest.raises(ValueError,match='schedule differs'):
        confirmation.continued_judge_jobs(schedule[:1],tmp_path,**kwargs)


def test_judge_continuation_refuses_uncertain_inflight_or_mismatched_request(tmp_path):
    schedule,kwargs=judge_continuation_fixture(tmp_path)
    p=tmp_path/(schedule[0]['case_id']+'__normal.attempt')
    confirmation.write(p,dict(request_sha256='request'))
    with pytest.raises(ValueError,match='Unresolved judge attempt'):
        confirmation.continued_judge_jobs(schedule,tmp_path,**kwargs)
    confirmation.write(p.with_suffix('.json'),dict(case_id=schedule[0]['case_id'],variant='normal',status='JUDGE_FAILED',request_sha256='different'))
    with pytest.raises(ValueError,match='identity differs'):
        confirmation.continued_judge_jobs(schedule,tmp_path,**kwargs)


def test_partial_judge_report_keeps_entire_planned_denominator_and_never_zero_scores(tmp_path,monkeypatch):
    run=tmp_path/'run';capture=tmp_path/'capture';judge=tmp_path/'judge'
    for p in (run,capture,judge):p.mkdir()
    cases=confirmation.cases(clock())[:2]
    confirmation.jsonl(run/'answer_confirmation_dataset.jsonl',cases)
    confirmation.write(run/'manifest.json',{'frozen':'dataset'})
    confirmation.write(capture/'artifact_manifest.json',{'frozen':'capture'})
    confirmation.write(run/'system_prompt_versions.json',{'generator_model':'generator','judge_model':'judge'})
    predictions={c['case_id']:dict(status='EXECUTED',full_answer='Actual full answer') for c in cases}
    monkeypatch.setattr(confirmation,'verify_capture',lambda *args,**kwargs:predictions)
    schedule=[dict(case_id=c['case_id'],variant='normal') for c in cases]
    confirmation.write(judge/'execution_plan.json',dict(model='judge',input_manifest_sha256=confirmation.sha(run/'manifest.json'),
        capture_sha256=confirmation.sha(capture/'artifact_manifest.json'),schedule=schedule))
    confirmation.write(judge/(cases[0]['case_id']+'__normal.json'),dict(case_id=cases[0]['case_id'],variant='normal',
        status='JUDGE_FAILED',error_type='HTTPError',http_status=429))
    summary=confirmation.report(run,capture,tmp_path/'report',judge_dir=judge)
    assert summary['judge_planned_jobs']==2 and summary['judge_observed_jobs']==1
    assert summary['judge_never_attempted_jobs']==1 and summary['valid_judge_opinions']==0
    assert all(v is None for scores in summary['style_means'].values() for v in scores.values())


def test_ordinal_judge_agreement_preserves_undefined_and_correlated_scope():
    result=confirmation.agreement([0,1,2,3,4],[0,1,2,3,4])
    assert result['exact_agreement']==1 and result['quadratic_weighted_kappa']==pytest.approx(1)
    assert confirmation.agreement([2,2],[2,2])['quadratic_weighted_kappa'] is None
    assert confirmation.agreement([],[])['exact_agreement'] is None
    with pytest.raises(ValueError):confirmation.agreement([1],[1,2])
    with pytest.raises(ValueError):confirmation.agreement([True],[1])


def test_preparation_freezes_balanced_stability_schedule_without_network_or_human_gold(tmp_path,monkeypatch):
    root=tmp_path/'repo';root.mkdir()
    old=root/'reports/rag_benchmark/dataset/queries_v1.jsonl';old.parent.mkdir(parents=True)
    old.write_text(json.dumps({'qid':'old','question':'Một câu cũ hoàn toàn khác về rau.'}),encoding='utf8')
    base=root/'reports/answer_quality/20261128_run03/prompts.json';base.parent.mkdir(parents=True)
    base.write_text(json.dumps({'current':'Frozen old policy'}),encoding='utf8')
    candidate=root/'configs/rag_sources/farmer_answer_candidate_v2.txt';candidate.parent.mkdir(parents=True)
    candidate.write_text('Frozen candidate',encoding='utf8')
    policy=root/'backend/app/services/agronomy/presentation.py';policy.parent.mkdir(parents=True)
    policy.write_text("FARMER_ANSWER_POLICY='Frozen literal policy'\n",encoding='utf8')
    out=tmp_path/'prepared'
    result=confirmation.prepare(out,clock(),root=root)
    assert result['questions']==100 and result['judge_requests']==140
    import csv
    with (out/'judge_schedule.csv').open(encoding='utf-8-sig',newline='') as f:schedule=list(csv.DictReader(f))
    assert sum(r['variant']=='normal' for r in schedule)==100
    assert sum(r['variant']=='reverse' for r in schedule)==20
    assert sum(r['variant']=='repeat' for r in schedule)==20
    repeated={r['case_id'] for r in schedule if r['variant']=='repeat'}
    assert all(sum(q.endswith('-'+crop) for q in repeated)==4 for crop in confirmation.CROPS)
    assert confirmation.read(out/'answer_split_manifest.json')['independent_expert_gold'] is False
    monkeypatch.setattr(confirmation,'ROOT',root)
    confirmation.verify(out,check_code=False)
    (out/'judge_schedule.csv').write_text('changed',encoding='utf8')
    with pytest.raises(ValueError,match='Frozen confirmation file changed'):
        confirmation.verify(out,check_code=False)


def test_policy_snapshot_matches_literal_runtime_policy_without_database_initialization():
    from app.services.agronomy.presentation import FARMER_ANSWER_POLICY
    assert confirmation.policy_from_source()==FARMER_ANSWER_POLICY


def test_review_payload_keeps_full_sources_losslessly_and_never_supplies_human_scores():
    case=confirmation.cases(clock())[0]
    answer=('Cải xanh\nCó căn cứ tại thời điểm cụ thể. '*20)+'\n\nNguồn:\n[1] Tài liệu gốc\nhttps://example.invalid/source'
    prediction=dict(case_id=case['case_id'], full_answer=answer)
    payload=confirmation.review_workbook_payload([case],[prediction],{'capture':'frozen'})
    scores, text, guide=payload['books'][0]['sheets']
    assert ''.join(r['full_answer_part'] for r in text['rows'])==answer
    assert all(len(r['full_answer_part'])<=350 for r in text['rows'])
    assert [r['part'] for r in text['rows']]==list(range(1,len(text['rows'])+1))
    assert all(scores['rows'][0][key] is None for key in confirmation.STYLE)
    assert scores['rows'][0]['annotation_status']=='UNREVIEWED'
    assert scores['rows'][0]['reviewer_id'] is None
    assert guide['rows'] and payload['sourceBindings']=={'capture':'frozen'}
    with pytest.raises(ValueError,match='IDs must match'):
        confirmation.review_workbook_payload([case],[prediction,prediction],{})


def temporal_context_fixture():
    return dict(request=dict(dashboard_window=dict(start='2026-12-16T00:00:00+07:00',end='2026-12-18T00:00:00+07:00')),
        forecast_metadata=dict(serving=dict(valid_until='2026-12-16T18:00:00Z')),
        weather_values=dict(columns=['target','valid_time','interval_start','interval_end','corrected_value','unit'],rows=[
            ['tp','2026-12-15T18:00:00Z','2026-12-15T12:00:00Z','2026-12-15T18:00:00Z',12.,'mm'],
            ['tp','2026-12-16T00:00:00Z','2026-12-15T18:00:00Z','2026-12-16T00:00:00Z',2.,'mm'],
            ['2t','2026-12-15T18:00:00Z','2026-12-15T18:00:00Z','2026-12-15T18:00:00Z',295.,'K']]))


def test_temporal_diagnostics_keep_partial_rain_point_times_and_horizon_distinct():
    result=confirmation.temporal_context_diagnostics(temporal_context_fixture())
    assert result['covered_rain_hours']==6 and result['covered_interval_subtotal_mm']==2
    assert result['whole_window_rain_mm'] is None
    assert result['fully_contained_rain_intervals'][0]['start_local']=='2026-12-16T01:00:00+07:00'
    assert result['partial_rain_intervals_excluded'][0]['rain_mm']==12
    assert result['gaps_without_separable_rain_total']==[
        dict(start_local='2026-12-16T00:00:00+07:00',end_local='2026-12-16T01:00:00+07:00'),
        dict(start_local='2026-12-16T07:00:00+07:00',end_local='2026-12-18T00:00:00+07:00')]
    assert result['point_times_local']['2t']==['2026-12-16T01:00:00+07:00']
    assert result['forecast_valid_until_local']=='2026-12-17T01:00:00+07:00'
    assert result['answer_correctness'] is None and result['forecast_skill'] is None


def test_temporal_diagnostics_do_not_invent_zero_or_sum_duplicate_intervals():
    context=temporal_context_fixture();context['weather_values']['rows']=[]
    result=confirmation.temporal_context_diagnostics(context)
    assert result['covered_interval_subtotal_mm'] is None and result['whole_window_rain_mm'] is None
    context=temporal_context_fixture();context['weather_values']['rows'].append(context['weather_values']['rows'][1])
    result=confirmation.temporal_context_diagnostics(context)
    assert result['status']=='INVALID_PRECIPITATION_SUPPORT'
    assert result['covered_rain_hours'] is None and result['covered_interval_subtotal_mm'] is None


def test_temporal_diagnostics_full_dry_interval_is_zero_but_bad_units_and_naive_time_are_rejected():
    context=temporal_context_fixture()
    context['request']['dashboard_window']=dict(start='2026-12-15T18:00:00Z',end='2026-12-16T00:00:00Z')
    context['weather_values']['rows']=context['weather_values']['rows'][1:2]
    context['weather_values']['rows'][0][4]=0.
    assert confirmation.temporal_context_diagnostics(context)['whole_window_rain_mm']==0
    context['weather_values']['rows'][0][5]='m'
    assert confirmation.temporal_context_diagnostics(context)['covered_interval_subtotal_mm'] is None
    context['request']['dashboard_window']['start']='2026-12-15T18:00:00'
    with pytest.raises(ValueError,match='timezone-aware'):
        confirmation.temporal_context_diagnostics(context)


def test_targeted_content_pairs_require_same_question_criterion_and_actual_generator_compatibility():
    def finding(arm,criterion,label,context='frozen'):
        return dict(case_id='q',family_id='family',crop_id='crop',arm=arm,criterion=criterion,
            finding=label,context_sha256=context,answer_sha256='answer-'+arm)
    labels=[finding('rule_renderer','time','PARTIAL'),finding('gemini_base','time','SUPPORTED'),
            finding('gemini_candidate','time','ISSUE'),finding('gemini_candidate','evidence','SUPPORTED')]
    result=confirmation.paired_content_findings(labels,compatible_generated_cases={'q'})
    time={ (r['left_arm'],r['right_arm']):r for r in result if r['criterion']=='time' }
    assert time[('gemini_base','gemini_candidate')]['right_minus_left']==-2
    assert time[('rule_renderer','gemini_base')]['right_minus_left']==1
    assert time[('rule_renderer','gemini_candidate')]['right_minus_left']==-1
    evidence=[r for r in result if r['criterion']=='evidence']
    assert len(evidence)==2 and all(r['right_minus_left'] is None for r in evidence)
    assert all(r['independent_accuracy'] is None and r['quality_generalization'] is None for r in result)
    incompatible=confirmation.paired_content_findings(labels,compatible_generated_cases=set())
    assert next(r for r in incompatible if r['criterion']=='time' and r['left_arm']=='gemini_base')['status']=='EXCLUDED_INCOMPATIBLE_GENERATORS'
    with pytest.raises(ValueError,match='different frozen contexts'):
        confirmation.paired_content_findings([labels[0],finding('gemini_base','time','SUPPORTED','other')],compatible_generated_cases={'q'})
    with pytest.raises(ValueError,match='Duplicate'):
        confirmation.paired_content_findings([labels[0],labels[0]],compatible_generated_cases={'q'})
    uncertain=confirmation.paired_content_findings([labels[0],finding('gemini_candidate','time','UNDETERMINED')],compatible_generated_cases={'q'})
    assert all(r['right_minus_left'] is None for r in uncertain)


def matched_style_fixture():
    scores=[];pairs=[]
    for qid,base,candidate in [('q1',0,1),('q2',4,3)]:
        for criterion in confirmation.STYLE:
            for arm,value in [('rule_renderer',base),('gemini_base',base),('gemini_candidate',candidate)]:
                scores.append(dict(case_id=qid,family_id=qid,variant='normal',arm=arm,criterion=criterion,score=str(value)))
            pairs.append(dict(case_id=qid,family_id=qid,criterion=criterion,status='PAIRED_LLM_OBSERVATION',
                base_score=str(base),candidate_score=str(candidate),difference=str(candidate-base)))
    # An unpaired high-scoring candidate must not inflate a paired arm mean.
    for criterion in confirmation.STYLE:
        scores.append(dict(case_id='q3',family_id='q3',variant='normal',arm='gemini_candidate',criterion=criterion,score='4'))
        pairs.append(dict(case_id='q3',family_id='q3',criterion=criterion,status='NOT_AVAILABLE_MISSING_OR_INCOMPATIBLE_PAIR',
            base_score='',candidate_score='',difference=''))
    return scores,pairs


def test_matched_style_statistics_exclude_unpaired_high_scores_without_imputing_missing():
    scores,pairs=matched_style_fixture();metrics,cases=confirmation.matched_style_statistics(scores,pairs)
    assert len(cases)==2 and {r['case_id'] for r in cases}=={'q1','q2'}
    assert {r['classification'] for r in cases}=={'HIGHER_MEAN_STYLE','LOWER_MEAN_STYLE'}
    assert all(r['paired_questions']==2 and r['gemini_base_mean']==2 and r['gemini_candidate_mean']==2
        and r['rule_renderer_mean']==2 and r['candidate_minus_base']==0 and r['higher']==r['lower']==1 for r in metrics)
    empty,_=confirmation.matched_style_statistics([],[])
    assert len(empty)==len(confirmation.STYLE)
    assert all(r['candidate_minus_base'] is None and r['rule_renderer_mean'] is None and r['paired_questions']==0 for r in empty)


def test_matched_style_statistics_reject_duplicates_inconsistent_cohorts_and_changed_exported_scores():
    scores,pairs=matched_style_fixture()
    with pytest.raises(ValueError,match='Duplicate normal'):confirmation.matched_style_statistics(scores+[scores[0]],pairs)
    with pytest.raises(ValueError,match='different case cohorts'):confirmation.matched_style_statistics(scores,pairs[1:])
    changed=copy.deepcopy(pairs);changed[0]['difference']='4'
    with pytest.raises(ValueError,match='differ from normal'):confirmation.matched_style_statistics(scores,changed)
    invalid=copy.deepcopy(scores);invalid[0]['score']=True
    with pytest.raises(ValueError,match='integers'):confirmation.matched_style_statistics(invalid,pairs)


def test_style_content_crosscheck_preserves_identity_missing_criteria_and_style_content_disagreement():
    cases=[dict(case_id='q',family_id='f',classification='HIGHER_MEAN_STYLE',mean_candidate_minus_base=1)]
    answers={('q',arm):'Literal answer '+arm for arm in ('rule_renderer','gemini_base','gemini_candidate')}
    content=[dict(case_id='q',family_id='f',arm=arm,status='AVAILABLE',answer_sha256=confirmation.digest(answer),
        has_dangling_citation=arm=='gemini_candidate',time='AI_ISSUE' if arm=='gemini_candidate' else '')
        for (qid,arm),answer in answers.items()]
    rows,summary=confirmation.crosscheck_style_content(cases,content,answers)
    assert summary['higher_style_cases_with_any_observed_issue']==1
    assert summary['higher_style_cases_with_unlisted_citations']==1 and summary['higher_style_cases_with_targeted_ai_issues']==1
    assert summary['independent_accuracy'] is None and rows[0]['independent_content_accuracy'] is None
    assert rows[0]['candidate_targeted_ai_issue_criteria']==['time']
    assert 'evidence' in rows[0]['candidate_unreviewed_criteria']
    with pytest.raises(ValueError,match='identity differs'):
        confirmation.crosscheck_style_content(cases,content,{**answers,('q','gemini_candidate'):'Changed answer'})
    with pytest.raises(ValueError,match='Duplicate content'):
        confirmation.crosscheck_style_content(cases,content+[content[0]],answers)


def test_style_analysis_empty_judged_cohort_exports_unknown_means_and_header_only_crosscheck(tmp_path,monkeypatch):
    run,capture,generation,report,content=[tmp_path/name for name in ('run','capture','generation','report','content')]
    for p in (run,capture,generation,report,content):p.mkdir()
    case=confirmation.cases(clock())[0]
    confirmation.jsonl(run/'answer_confirmation_dataset.jsonl',[case])
    confirmation.write(run/'manifest.json',{'frozen':'run'})
    confirmation.write(capture/'artifact_manifest.json',{'frozen':'capture'})
    monkeypatch.setattr(confirmation,'verify_capture',lambda *args:{case['case_id']:dict(full_answer='Actual answer')})
    confirmation.write(generation/'execution_plan.json',dict(dataset_manifest_sha256=confirmation.sha(run/'manifest.json')))
    confirmation.write(generation/'generation_manifest.json',dict(files={}))
    confirmation.table(report/'answer_judge_scores.csv',[],['case_id','family_id','variant','arm','criterion','score'])
    confirmation.table(report/'answer_pairwise_comparison.csv',[],['case_id','family_id','criterion','status'])
    confirmation.table(report/'judge_stability.csv',[],['variant','criterion','mean_absolute_difference'])
    confirmation.write(report/'answer_summary.json',dict(judge_planned_jobs=140,valid_judge_opinions=0,
        judge_failed_or_excluded=0,judge_never_attempted_jobs=140))
    bindings={str(p):confirmation.sha(p) for p in (run/'manifest.json',capture/'artifact_manifest.json',generation/'generation_manifest.json')}
    confirmation.write(report/'artifact_manifest.json',dict(inputs=bindings,files={p.name:confirmation.sha(p) for p in report.iterdir()}))
    confirmation.table(content/'answer_content_checks.csv',[],['case_id','arm','status','answer_sha256','family_id','has_dangling_citation'])
    confirmation.write(content/'artifact_manifest.json',dict(inputs=bindings,files={'answer_content_checks.csv':confirmation.sha(content/'answer_content_checks.csv')}))
    out=tmp_path/'analysis'
    summary=confirmation.analyze_style(run,capture,generation,report,out,content_audit_dir=content)
    assert summary['complete_three_arm_cases']==0 and summary['never_attempted_jobs']==140
    import csv
    with (out/'paired_style_metrics.csv').open(encoding='utf-8-sig') as f:metrics=list(csv.DictReader(f))
    assert all(r['candidate_minus_base']=='' and r['gemini_base_mean']=='' for r in metrics)
    with (out/'style_content_crosscheck.csv').open(encoding='utf-8-sig') as f:assert list(csv.DictReader(f))==[]
    assert confirmation.read(out/'style_content_crosscheck.json')['independent_accuracy'] is None
def test_quota_queue_obeys_provider_cooldown_and_rejects_tight_polling():
    from pipelines.knowledge import answer_confirmation as c
    assert c.quota_wait_seconds('Please try again in 5m52.512s.',60)==358
    assert c.quota_wait_seconds('Please try again in 1h2m3s.',60)==3728
    assert c.quota_wait_seconds('unknown provider message')==3600
    import pytest
    with pytest.raises(ValueError):c.quota_wait_seconds('',1)


def test_judge_queue_is_finite_and_continues_after_quota_without_retrying_old_job(tmp_path,monkeypatch):
    from pipelines.knowledge import answer_confirmation as c
    import json
    run=tmp_path/'run';capture=tmp_path/'capture';generation=tmp_path/'generation';prior=tmp_path/'prior'
    for path in (run,capture,generation,prior):path.mkdir()
    for path in (run/'manifest.json',capture/'artifact_manifest.json',generation/'execution_plan.json'):
        path.write_text('{}',encoding='utf8')
    (prior/'execution_plan.json').write_text(json.dumps(dict(schedule=[{'case_id':'old'},{'case_id':'new'}],
        allow_partial_arms=True,model='frozen-test-judge')),encoding='utf8')
    calls=[]
    def fake_execute(run,capture,generation,target,**kwargs):
        calls.append(kwargs['continue_from']);target.mkdir()
        c.write(target/'execution_plan.json',{'inherited_records':{'CONF-old.json':{}}})
        c.write(target/'CONF-old.json',dict(status='JUDGE_FAILED',http_status=429))
        c.write(target/'CONF-new.json',dict(status='JUDGE_FAILED' if len(calls)==1 else 'JUDGED',
            http_status=429 if len(calls)==1 else None))
        return {'status':'STOPPED_PROVIDER_OR_SCHEMA_ERROR' if len(calls)==1 else 'COMPLETED_SELECTED_JUDGE_SCHEDULE'}
    monkeypatch.setattr(c,'execute_judge',fake_execute)
    monkeypatch.setattr(c,'report',lambda *a,**k:dict(valid_judge_opinions=len(calls)-1,
        judge_failed_or_excluded=1,judge_never_attempted_jobs=1 if len(calls)==1 else 0))
    monkeypatch.setattr(c,'quota_wait_seconds',lambda *a:0)
    state=c.execute_judge_queue(run,capture,generation,prior,tmp_path/'queue',allow_remote=True,
        initial_delay_seconds=0,quota_pause_seconds=60)
    assert state['status']=='TERMINAL_SCHEDULE_WITH_RETAINED_FAILURES'
    assert calls==[prior,tmp_path/'queue'/'cycle_001']
    assert c.read(tmp_path/'queue'/'queue_protocol.json')['no_retry_of_attempted_jobs'] is True


def test_queue_requires_authorization_before_any_file_access(tmp_path):
    from pipelines.knowledge import answer_confirmation as c
    import pytest
    with pytest.raises(RuntimeError):c.execute_judge_queue(tmp_path,tmp_path,tmp_path,tmp_path,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_release_api_report_preserves_broken_citation_and_only_continues_budget_cases(tmp_path,monkeypatch):
    """A full cohort report must expose failures instead of selecting nicer retries."""
    import gzip
    from app.services.agronomy import reference_rag
    from app.schemas.chat import ChatResponse
    from pipelines import development_evaluation as evaluator
    run=tmp_path/'run';extra=tmp_path/'extra';run.mkdir();extra.mkdir()
    cohort=tmp_path/'cohort.jsonl';cases=[];original=[];continued=[]
    for i in range(100):
        cid=f'CONF-{i:02d}'
        cases.append(dict(case_id=cid,family_id='fixture',input={'question':'test'}))
        for variant in ('current_canonical','primary_hybrid_generation'):
            body=dict(answer='Original [5]' if i==0 and variant=='current_canonical' else 'Answer',
                advisory_sections={'sources':[]},status='answered',time_start='start',time_end='end')
            name=f'{cid}-{variant}.json.gz'
            (run/name).write_bytes(gzip.compress(json.dumps(body).encode()))
            row=dict(case_id=cid,variant=variant,input={'question':'test'},response=body,
                http_status=200,raw_http_path=name,observed={'generation':{'status':
                'NO_PROVIDER_BUDGET' if i==0 and variant=='primary_hybrid_generation' else 'GENERATION_REJECTED'}})
            original.append(row)
            if i==0:
                new=copy.deepcopy(row);new['observed']['generation']['status']='GENERATION_REJECTED'
                continued.append(new);(extra/name).write_bytes((run/name).read_bytes())
    confirmation.jsonl(cohort,cases)
    for folder,records in ((run,original),(extra,continued)):
        confirmation.jsonl(folder/'answers.jsonl',records)
        confirmation.write(folder/'manifest.json',{})
        confirmation.write(folder/'summary.json',{'source_hashes':{'same':'hash'}})
    monkeypatch.setattr(evaluator,'sealed',lambda folder,manifest,name:folder/name)
    monkeypatch.setattr(confirmation,'content_checks',lambda *a:{'nonempty':True})
    monkeypatch.setattr(ChatResponse,'model_validate',classmethod(lambda cls,body:body))
    monkeypatch.setattr(reference_rag,'reference_preview',lambda body,**k:'Preserved answer')
    result=confirmation.release_api_report(run,cohort,tmp_path/'report',extra)
    assert result['questions']==100 and result['actual_executions']==202
    assert result['variants']['current_canonical']['invalid_main_citations']==1
    assert result['variants']['primary_hybrid_generation']['generation_accepted']==0
    assert result['variants']['primary_hybrid_generation']['agronomic_correctness'] is None
    assert 'Original [5]' in (tmp_path/'report/QUICK_PREVIEW.md').read_text(encoding='utf8')
    # A rejected case cannot be replaced even if a later answer looks preferable.
    continued[0]['case_id']='CONF-01'
    (extra/'answers.jsonl').write_text('\n'.join(json.dumps(r) for r in continued)+'\n',encoding='utf8')
    with pytest.raises(ValueError,match='Cannot retry previously attempted answer'):
        confirmation.release_api_report(run,cohort,tmp_path/'invalid-report',extra)
    assert not (tmp_path/'invalid-report').exists()

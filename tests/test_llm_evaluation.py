import json
from pathlib import Path

import pytest

from pipelines.knowledge import llm_evaluation as ev


def answer_job():
    return ev.make_job('answers', dict(records=[dict(record_id='A1', answer='Mưa dự báo 2 mm trong sáu giờ.')],
        context=dict(question='Có mưa không?', rain='2 mm trong sáu giờ')), ['weather_values'],
        dict(case_id='Q1', family_id='F1', arms={'A1': 'rule_renderer'}))


def opinion(**changes):
    row = dict(record_id='A1', criterion='weather_values', status='PASS', score=4,
        answer_quote='2 mm', context_quote='2 mm', reason='Khớp lượng mưa dự báo được cung cấp.')
    row.update(changes)
    return dict(judgments=[row])


def test_lossless_factoring_including_nested_json_strings():
    repeated = 'Điều kiện áp dụng có nguồn và không suy thành ngưỡng mới. ' * 4
    value = dict(first=repeated, nested=json.dumps(dict(text=repeated), ensure_ascii=False, sort_keys=True))
    wire = ev.factor_strings(value)
    assert ev.unpack_strings(wire) == value
    assert len(ev.packed(wire)) < len(ev.packed(value))


def test_transport_rejects_reserved_key_collision():
    with pytest.raises(ValueError, match='Reserved'):
        ev.factor_strings({'$text': 'untrusted'})


def test_literal_context_and_answer_are_bound():
    assert ev.validate_opinion(opinion(), answer_job())['judgments'][0]['score'] == 4
    for key in ('answer_quote', 'context_quote'):
        with pytest.raises(ValueError, match='fabricated'):
            ev.validate_opinion(opinion(**{key: 'mưa 99 mm'}), answer_job())


@pytest.mark.parametrize('change', [dict(score=True), dict(score=5), dict(status='PASS', score=0),
    dict(status='NOT_VERIFIABLE', score=4), dict(record_id='A2'), dict(criterion='time')])
def test_rejects_foreign_or_unverifiable_scores(change):
    with pytest.raises(ValueError): ev.validate_opinion(opinion(**change), answer_job())


def test_missing_and_duplicate_ratings_do_not_count_as_completed():
    job = answer_job()
    for values in ([], opinion()['judgments'] * 2):
        with pytest.raises(ValueError): ev.validate_opinion(dict(judgments=values), job)


def test_not_verifiable_is_null_not_zero():
    result = ev.validate_opinion(opinion(status='NOT_VERIFIABLE', score=None,
        answer_quote=None, context_quote=None, reason='Thiếu dự báo cho thời điểm được hỏi.'), answer_job())
    assert result['judgments'][0]['score'] is None


def test_positive_retrieval_requires_quote_in_its_own_passage():
    job = ev.make_job('retrieval', dict(records=[dict(record_id='P1', passage='Hạt nảy mầm trong 5 ngày.')]),
        ['relevance'], dict(qid='Q1', family_id='F1', units={'P1': 'u1'}))
    row = dict(record_id='P1', criterion='relevance', status='RATED', score=2,
        answer_quote=None, context_quote='5 ngày', reason='Có căn cứ về thời gian nảy mầm.')
    assert ev.validate_opinion(dict(judgments=[row]), job)
    for bad in (None, '20 ngày'):
        with pytest.raises(ValueError):
            ev.validate_opinion(dict(judgments=[dict(row, context_quote=bad)]), job)


def test_changed_plan_inputs_are_rejected(tmp_path):
    source = tmp_path/'source.json'; ev.write(source, {'frozen': True})
    plan = tmp_path/'plan'
    ev.seal_plan(plan, [answer_job()], [source], dict(kind='answers'))
    assert ev.verify_plan(plan)[1][0]['job_id'] == answer_job()['job_id']
    ev.write(source, {'frozen': False})
    with pytest.raises(ValueError, match='Frozen input changed'): ev.verify_plan(plan)


def test_unjudged_pool_is_not_a_negative_label(tmp_path):
    plan = tmp_path/'plan'; queue = tmp_path/'queue'; queue.mkdir()
    job = ev.make_job('retrieval', dict(records=[dict(record_id='P1', passage='Cây cần nước.')]),
        ['relevance'], dict(qid='Q1', family_id='F1', units={'P1': 'u1'}))
    ev.seal_plan(plan, [job], [], dict(kind='retrieval'))
    ev.jsonl(plan/'pool.jsonl', [dict(qid='Q1', unit_id='u1')])
    trace = dict(trace_run='run', qid='Q1', family_id='F1', configuration_id='cfg', strategy='child',
        method='HYBRID', embedding_mode='contextual', expansion=False, candidate_k=20, context_k=3,
        rerank=False, parent_expansion=False, context_e5_tokens=50, ranked_units=['u1'])
    ev.jsonl(plan/'traces.jsonl', [trace])
    result = ev.score([plan], queue, tmp_path/'score')
    assert not result['complete']
    assert result['retrieval_questions_complete'] == 0
    import csv
    row = next(csv.DictReader((tmp_path/'score/retrieval_per_query.csv').open()))
    assert row['precision_at_k'] == ''
    assert row['unjudged_pool_units'] == '1'


def test_api_execution_requires_explicit_authorization(tmp_path):
    with pytest.raises(RuntimeError, match='authorization'):
        ev.run_queue([], tmp_path/'queue')


def test_original_experiment_pools_keep_separate_recall_denominators(tmp_path):
    plan = tmp_path/'plan'; queue = tmp_path/'queue'; queue.mkdir()
    jobs = [ev.make_job('retrieval', dict(records=[dict(record_id='P1', passage='Cây cần nước.')]),
        ['relevance'], dict(qid='Q1', family_id='F1', units={'P1': unit})) for unit in ('u1', 'u2')]
    # Job payloads are identical in this fixture; give each a distinct passage.
    jobs[1] = ev.make_job('retrieval', dict(records=[dict(record_id='P1', passage='Cây cần ánh sáng.')]),
        ['relevance'], dict(qid='Q1', family_id='F1', units={'P1': 'u2'}))
    ev.seal_plan(plan, jobs, [], dict(kind='retrieval'))
    ev.jsonl(plan/'pool.jsonl', [dict(qid='Q1', unit_id=u) for u in ('u1', 'u2')])
    base = dict(qid='Q1', family_id='F1', configuration_id='cfg', strategy='child',
        method='HYBRID', candidate_k=20, context_k=3, context_e5_tokens=50)
    ev.jsonl(plan/'traces.jsonl', [dict(base, trace_run='shared28', ranked_units=['u1']),
        dict(base, trace_run='expanded236', ranked_units=['u1', 'u2'])])
    rating = dict(record_id='P1', criterion='relevance', status='RATED', score=2,
        answer_quote=None, context_quote='cần nước', reason='Có thông tin về nhu cầu nước của cây.')
    ev.write(queue/(jobs[0]['job_id']+'.json'), dict(status='JUDGED', opinion=dict(judgments=[rating]),
        payload_sha256=jobs[0]['payload_sha256'], plan_sha256=ev.sha(plan/'plan.json')))
    ev.score([plan], queue, tmp_path/'score')
    import csv
    values = {r['trace_run']: r for r in csv.DictReader((tmp_path/'score/retrieval_per_query.csv').open())}
    assert values['shared28']['pool_recall'] == '1.0'
    assert values['expanded236']['pool_recall'] == ''
    assert values['shared28']['pool_units'] == '1'


def batch_parent(tmp_path):
    parent = tmp_path/'parent'
    job = answer_job()
    job['payload']['question'] = 'Rain tomorrow?'
    job['criteria'] = list(ev.CONTENT_CRITERIA)
    job['payload']['required_criteria'] = list(ev.CONTENT_CRITERIA)
    job['payload_sha256'] = ev.digest(job['payload'])
    ev.seal_plan(parent, [job], [], dict(kind='answers', questions=1, available_answers=1,
        planned_criterion_ratings=10, missing_answers=[], cohort='development'))
    return parent, job


def test_answer_batching_keeps_complete_answer_and_evidence(tmp_path, monkeypatch):
    parent, original = batch_parent(tmp_path)
    monkeypatch.setattr(ev, 'request_token_estimate', lambda job: 1000+1000*len(job['criteria']))
    output = tmp_path/'batches'
    result = ev.prepare_answer_batches(parent, output, max_request_tokens=4500)
    assert result['scheduled_criterion_ratings'] == 10
    assert result['blocked_criterion_ratings'] == 0
    jobs = ev.rows(output/'jobs.jsonl')
    assert [len(j['criteria']) for j in jobs] == [3, 3, 3, 1]
    assert sorted(c for j in jobs for c in j['criteria']) == sorted(ev.CONTENT_CRITERIA)
    assert all(j['payload']['records'] == original['payload']['records'] for j in jobs)
    assert all(j['payload']['context'] == original['payload']['context'] for j in jobs)


def test_blocked_criteria_remain_missing_even_after_feasible_jobs_finish(tmp_path, monkeypatch):
    parent, _ = batch_parent(tmp_path)
    monkeypatch.setattr(ev, 'request_token_estimate',
        lambda job: 9000 if 'evidence' in job['criteria'] else 1000)
    output = tmp_path/'batches'; queue = tmp_path/'queue'; queue.mkdir()
    result = ev.prepare_answer_batches(parent, output)
    assert result['blocked_criterion_ratings'] == 1
    for job in ev.rows(output/'jobs.jsonl'):
        opinions = [dict(record_id='A1', criterion=c, status='NOT_VERIFIABLE', score=None,
            answer_quote=None, context_quote=None, reason='Required evidence is unavailable.') for c in job['criteria']]
        ev.write(queue/(job['job_id']+'.json'), dict(status='JUDGED', opinion=dict(judgments=opinions),
            invalid_criteria=[], raw_response={'choices': [{'message': {'content': json.dumps(dict(judgments=opinions))}}]},
            payload_sha256=job['payload_sha256'], plan_sha256=ev.sha(output/'plan.json')))
    measured = ev.score([output], queue, tmp_path/'measured')
    assert measured['answer_criterion_ratings'] == 9
    assert measured['blocked_criterion_ratings'] == 1
    assert not measured['complete']
    (output/'blocked_jobs.jsonl').write_text('tampered', encoding='utf8')
    with pytest.raises(ValueError, match='Blocked input changed'): ev.verify_plan(output)


def test_no_evidence_is_truncated_to_force_a_request_to_fit(tmp_path, monkeypatch):
    parent, _ = batch_parent(tmp_path)
    monkeypatch.setattr(ev, 'request_token_estimate', lambda job: 9000)
    with pytest.raises(ValueError, match='No complete-evidence request fits'):
        ev.prepare_answer_batches(parent, tmp_path/'batches')
    assert not (tmp_path/'batches').exists()


def test_recovery_only_schedules_blocked_assignments_without_changing_evidence(tmp_path,monkeypatch):
    parent,original=batch_parent(tmp_path)
    oversized={'evidence','units','time'}
    monkeypatch.setattr(ev,'request_token_estimate',lambda j:9000 if oversized & set(j['criteria']) else 1000)
    batches=tmp_path/'batches';ev.prepare_answer_batches(parent,batches)
    assert ev.read(batches/'plan.json')['blocked_criterion_ratings']==3
    # Smaller headroom still leaves evidence too big; the other two can share one request.
    monkeypatch.setattr(ev,'request_token_estimate',lambda j:9000 if 'evidence' in j['criteria'] else 7000+100*len(j['criteria']))
    recovered=tmp_path/'recovered'
    result=ev.recover_blocked_answers(batches,recovered)
    assert result['scheduled_criterion_ratings']==2 and result['blocked_criterion_ratings']==1
    _,jobs=ev.verify_plan(recovered)
    assert len(jobs)==1 and set(jobs[0]['criteria'])=={'units','time'}
    assert jobs[0]['payload']['context']==original['payload']['context']
    assert jobs[0]['payload']['records']==original['payload']['records']
    assert jobs[0]['bindings']['original_context_sha256']==ev.digest(original['payload']['context'])
    assert not result['provider_acceptance_verified']
    (batches/'blocked_jobs.jsonl').write_text('changed')
    with pytest.raises(ValueError,match='Frozen blocked parent changed'):
        ev.recover_blocked_answers(batches,tmp_path/'invalid')


def test_recovery_rejects_budget_at_or_above_free_tier_limit(tmp_path):
    parent,_=batch_parent(tmp_path)
    with pytest.raises(ValueError,match='headroom below 8000'):
        ev.recover_blocked_answers(parent,tmp_path/'recovery',max_request_tokens=8000)


def test_partial_retrieval_bounds_contain_every_completion_without_filling_labels():
    from itertools import product
    ranked=['a','b','c','d']
    for known in ({'a':None,'b':1,'c':3}, {'a':0}, {}, {'a':2,'b':1,'c':3,'d':0}):
        original=dict(known)
        for k in (1,3,6):
            bound=ev.partial_ranking_bounds(ranked,known,k)
            unknown=[u for u in ranked if known.get(u) is None]
            for values in product((0,1,2,3),repeat=len(unknown)):
                complete=dict(known,**dict(zip(unknown,values)))
                ranks=[i+1 for i,u in enumerate(ranked[:k]) if complete[u]>=2]
                precision=len(ranks)/k;rr=1/min(ranks) if ranks else 0
                assert bound['precision_lower']<=precision<=bound['precision_upper']
                assert bound['rr_lower']<=rr<=bound['rr_upper']
        assert known==original


def test_empty_ranking_has_no_unknown_slots_or_inferred_relevance():
    bound=ev.partial_ranking_bounds([],{},6)
    assert bound['selected_labels_complete']
    assert bound['precision_upper']==bound['rr_upper']==0
    assert bound['unjudged_at_k']==0
    with pytest.raises(ValueError):ev.partial_ranking_bounds(['a','a'],{},3)
    with pytest.raises(ValueError):ev.partial_ranking_bounds(['a'],{'a':True},3)


def test_layout_flags_do_not_turn_mixed_science_into_a_relevance_label():
    bibliography='\n'.join(f'{n}. Author, A. Research title. Journal {2010+n}. [CrossRef]' for n in range(1,4))
    flags=ev.passage_structure_flags(bibliography)
    assert 'BIBLIOGRAPHY_LIKE_LAYOUT' in flags['flags']
    mixed='Plants grew under the measured treatment.\nFunding: Grant2018.\nReferences\n'+bibliography
    assert set(ev.passage_structure_flags(mixed)['flags'])=={
        'BIBLIOGRAPHY_LIKE_LAYOUT','REFERENCE_HEADING_PRESENT','ADMINISTRATIVE_SECTION_PRESENT'}
    assert 'grade' not in flags and 'reject' not in flags
    ordinary='1. Sow in2018.\n2. Compare the2019 experiment.\n3. Measure in2020.'
    assert not ev.passage_structure_flags(ordinary)['flags']


def test_anchor_audit_does_not_accept_answer_as_independent_source_or_change_score():
    job=answer_job();job['criteria']=['evidence'];job['payload']['context']={
        'decision':{'answer_text_vi':'Mưa dự báo 2 mm trong sáu giờ.'},'source_claims':[]}
    row=opinion(criterion='evidence',answer_quote='2 mm',context_quote='2 mm')['judgments'][0]
    # Original validator accepts an exact match anywhere in context; audit flags
    # that a decision renderer is not an agricultural evidence source.
    assert ev.validate_opinion({'judgments':[row]},job)
    result=ev.opinion_anchor_audit(row,job)
    assert result['flags']==['PASS_WITHOUT_CRITERION_SPECIFIC_ANCHOR']
    assert row['score']==4 and result['semantic_correctness'] is None
    assert result['pipeline_error_attribution'].startswith('UNRESOLVED')


def test_anchor_audit_distinguishes_own_answer_and_other_answer_quotes():
    job=answer_job();job['payload']['records'].append(dict(record_id='A2',answer='Không có mưa trong fixture.'))
    row=opinion(answer_quote='Không có mưa',context_quote='Mưa dự báo 2 mm')['judgments'][0]
    result=ev.opinion_anchor_audit(row,job)
    assert 'CROSS_ANSWER_QUOTE' in result['flags']
    assert 'OWN_ANSWER_USED_AS_SOURCE' in result['flags']


def test_anchor_audit_accepts_correct_forecast_and_source_domains():
    job=answer_job();job['payload']['context']={
        'weather_values':{'columns':['unit','value'],'rows':[['mm',2]]},
        'source_claims':[{'source_statement':'Giữ nguyên điều kiện áp dụng của nguồn.'}]}
    weather=opinion(context_quote='"mm",2')['judgments'][0]
    assert ev.opinion_anchor_audit(weather,job)['matched_allowed_paths']==['weather_values']
    evidence=opinion(criterion='evidence',context_quote='điều kiện áp dụng')['judgments'][0]
    assert ev.opinion_anchor_audit(evidence,job)['matched_allowed_paths']==['source_claims']


def test_validity_audit_keeps_original_opinions_and_raw_bindings(tmp_path):
    plan=tmp_path/'plan';queue=tmp_path/'queue';queue.mkdir()
    job=answer_job();job['payload']['context']={'decision':{'answer_text_vi':job['payload']['records'][0]['answer']}}
    job['criteria']=['evidence'];job['payload']['required_criteria']=['evidence']
    job['payload_sha256']=ev.digest(job['payload'])
    ev.seal_plan(plan,[job],[],dict(kind='answers',validation_granularity='criterion'))
    judged=opinion(criterion='evidence')
    ev.write(queue/(job['job_id']+'.json'),dict(status='JUDGED',payload_sha256=job['payload_sha256'],
        plan_sha256=ev.sha(plan/'plan.json'),raw_response={'choices':[{'message':{'content':json.dumps(judged)}}]},
        opinion=judged,invalid_criteria=[]))
    result=ev.judge_validity_audit(plan,queue,tmp_path/'audit')
    assert result['original_validator_valid']==1 and result['originally_valid_passes_flagged']==1
    assert result['scores_modified']==result['labels_created']==0
    assert ev.rows(tmp_path/'audit/judge_anchor_findings.jsonl')[0]['original_score']==4


def test_failure_analysis_retains_positive_mixed_passage_and_rejects_tampered_snapshot(tmp_path):
    plan=tmp_path/'plan';plan.mkdir();scored=tmp_path/'scored';scored.mkdir()
    passage='Funding: Sample grant.\nPlants need the supplied source conditions.'
    job=ev.make_job('retrieval',dict(question=dict(question='How to grow the crop?'),
        records=[dict(record_id='P1',passage=passage)]),['relevance'],
        dict(qid='Q1',family_id='F1',units={'P1':'u1'}))
    ev.jsonl(plan/'jobs.jsonl',[job])
    ev.jsonl(plan/'pool.jsonl',[dict(qid='Q1',unit_id='u1',passage=passage,
        source_id='s1',source_version_id='v1',section_id='sec1',locator='page2')])
    ev.jsonl(plan/'traces.jsonl',[dict(qid='Q1',trace_run='run1',configuration_id='cfg1',
        context_k=6,method='HYBRID_RRF',ranked_units=['u1'])])
    ev.write(plan/'plan.json',dict(kind='retrieval',model=ev.MODEL,jobs_sha256=ev.sha(plan/'jobs.jsonl'),
        scoring_files={name:ev.sha(plan/name) for name in ('pool.jsonl','traces.jsonl')}))
    ev.jsonl(scored/'judgments.jsonl',[dict(kind='retrieval',question_id='Q1',arm_or_unit='u1',
        status='RATED',score=3,reason='Supports the question within source limits.',context_quote='Plants need',
        label_origin=ev.ORIGIN,expert_gold=False)])
    ev.write(scored/'artifact_manifest.json',dict(inputs={str(plan/'plan.json'):ev.sha(plan/'plan.json')},
        files={'judgments.jsonl':ev.sha(scored/'judgments.jsonl')}))
    result=ev.retrieval_failure_analysis(plan,scored,tmp_path/'analysis')
    assert result['grade2_or3']==1 and result['selected_passages_removed']==0
    row=ev.rows(tmp_path/'analysis/source_bound_review_cases.jsonl')[0]
    assert row['passage']==passage and row['ai_grade']==3
    assert row['error_component']=='UNRESOLVED'
    (scored/'judgments.jsonl').write_text('changed')
    with pytest.raises(ValueError,match='Judged snapshot changed'):
        ev.retrieval_failure_analysis(plan,scored,tmp_path/'bad')


def test_bad_quote_does_not_discard_other_valid_criteria():
    job = answer_job(); job['criteria'] = ['weather_values', 'units']
    valid = opinion()['judgments'][0]
    invalid = dict(valid, criterion='units', context_quote='unsupported quote')
    good, failures = ev.validate_criterion_opinion(dict(judgments=[valid, invalid]), job)
    assert good['judgments'] == [valid]
    assert failures[0]['criterion'] == 'units'
    assert failures[0]['validation_error'] == 'Context quote fabricated'
    with pytest.raises(ValueError, match='Incomplete or duplicate'):
        ev.validate_criterion_opinion(dict(judgments=[valid, valid]), job)


def test_mechanical_weather_checks_convert_units_but_do_not_claim_time_correctness():
    job = answer_job()
    job['payload']['records'][0]['answer'] = 'Nhiệt độ 25.00 °C; bức xạ 10 W/m²; mưa 99 mm.'
    job['payload']['context'] = dict(weather_values=dict(
        columns=['target','corrected_value','unit','valid_time','interval_start','interval_end'], rows=[
            ['2t',298.15,'K','2026-12-03T06:00:00Z','2026-12-03T06:00:00Z','2026-12-03T06:00:00Z'],
            ['ssr',216000,'J m-2','2026-12-03T06:00:00Z','2026-12-03T00:00:00Z','2026-12-03T06:00:00Z']]))
    result = ev.answer_mechanical_diagnostics(job)[0]
    assert [r['status'] for r in result['measurements']] == [
        'MATCHED_SUPPLIED_VALUE_ROUNDING_ONLY','MATCHED_SUPPLIED_VALUE_ROUNDING_ONLY','REQUIRES_CONTEXTUAL_REVIEW']
    assert result['measurements'][1]['context_anchors'][0]['transform'] == 'native_joules / exact_interval_seconds'
    assert result['automated_semantic_pass'] is None


def test_no_weather_literal_does_not_become_pass_and_negated_action_is_review_only():
    job = answer_job(); job['payload']['records'][0]['answer'] = 'Không nên bón ngay. [2]\n\nNguồn:\n[1] Tài liệu'
    job['payload']['context']['derived'] = {'agricultural_action_allowed':False}
    result = ev.answer_mechanical_diagnostics(job)[0]
    assert result['measurements'] == []
    assert result['dangling_citation_ids'] == ['2']
    assert result['action_contract_flags'][0]['status'] == 'REVIEW_POSSIBLE_CONTRACT_CONTRADICTION'
    assert result['automated_semantic_pass'] is None


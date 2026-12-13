"""Resume invariants using software fixtures; never research labels/model scores."""
from copy import deepcopy
from dataclasses import asdict
import gzip
import json
import sqlite3

import pytest

from pipelines.knowledge import retrieval_resume as resume
from pipelines.knowledge import retrieval_experiment as original


def test_missing_scope_does_not_schedule_completed_configs_or_traces():
    base = original.configuration(expansion=True)
    rerank = original.configuration(expansion=True, rerank=True)
    done = dict(qid='q1', **base, candidate_chunk_ids=['a'])
    jobs = resume.missing_plan([base, rerank], [done], ['q1'])
    assert jobs == [dict(qid='q1', configuration_id=rerank['configuration_id'],
        baseline_configuration_id=base['configuration_id'])]
    assert resume.missing_plan([base, rerank], [done, dict(qid='q1', **rerank)], ['q1']) == []
    with pytest.raises(ValueError, match='candidate pool'):
        resume.missing_plan([base, rerank], [], ['q1'])
    with pytest.raises(ValueError, match='Duplicate'):
        resume.missing_plan([base, rerank], [done, done], ['q1'])


def test_pair_scores_reused_across_k_and_after_restart(tmp_path):
    path = tmp_path/'checkpoint.sqlite'
    records = [dict(chunk_id=str(i), text=f'passage {i}') for i in range(5)]
    calls = []
    def backend(pairs):
        calls.append(pairs)
        return [float(len(p)) for _, p in pairs]
    cache = resume.PairCache(path, 'frozen-plan')
    first = cache.score('question', records[:3], 'model-v1', backend)
    cache.save_trace('q-k3', dict(fixture=True))
    cache.close()
    cache = resume.PairCache(path, 'frozen-plan')
    try:
        assert cache.trace('q-k3') == dict(fixture=True)
        second = cache.score('question', records, 'model-v1', backend)
        third = cache.score('question', records[:3], 'model-v1', backend)
        assert first == third == second[:3]
        assert sum(map(len, calls)) == 5  # five pairs, not three + five + three
        # A changed question/model is a distinct computation, never a cache hit.
        cache.score('other question', records[:1], 'model-v1', backend)
        cache.score('question', records[:1], 'model-v2', backend)
        assert sum(map(len, calls)) == 7
    finally:
        cache.close()
    with pytest.raises(ValueError, match='another frozen plan'):
        resume.PairCache(path, 'changed-plan')


@pytest.mark.parametrize('bad', [[], [float('nan')], [True]])
def test_invalid_response_kept_and_not_resampled(tmp_path, bad):
    cache = resume.PairCache(tmp_path/'cache.sqlite', 'binding')
    records = [dict(chunk_id='a', text='raw passage')]
    try:
        with pytest.raises(ValueError, match='response'):
            cache.score('q', records, 'model', lambda _:bad)
        with pytest.raises(ValueError, match='Unresolved/failed'):
            cache.score('q', records, 'model', lambda _:pytest.fail('must not call again'))
    finally:
        cache.close()


def test_interrupted_intent_blocks_duplicate_dispatch_and_second_writer(tmp_path):
    path = tmp_path/'cache.sqlite'
    cache = resume.PairCache(path, 'binding')
    with pytest.raises(sqlite3.OperationalError, match='locked'):
        resume.PairCache(path, 'binding')
    key = resume.pair_id('q', 'p', 'm')
    cache.db.execute('INSERT INTO pairs VALUES (?,?,?,?,?,NULL)', (key, 'q', 'p', 'm', 'ATTEMPT'))
    cache.db.commit();cache.close()
    cache = resume.PairCache(path, 'binding')
    try:
        with pytest.raises(ValueError, match='Unresolved/failed'):
            cache.score('q', [dict(chunk_id='c', text='p')], 'm', lambda _:pytest.fail('duplicate'))
    finally:
        cache.close()


@pytest.fixture
def fixture_result(tmp_path, monkeypatch):
    from backend.app.services.unified_retrieval import understand
    root = tmp_path/'package';root.mkdir()
    (root/'frozen').mkdir()
    original.save(root/'bundle_manifest.json', {'fixture':True})
    original.save(root/'frozen/reranker_model_proof.json', dict(model='fixture',revision='a'*40,files=[]))
    (root/'resume_worker.py').write_text('fixture only', encoding='utf8')
    config = original.configuration(expansion=False)
    new = original.configuration(expansion=False, rerank=True)
    text = 'Coriander source passage.'
    section = dict(section_id='s',source_id='src',source_version_id='v',raw_text=text,
        crop_ids=['ngo'],rights_status='VERIFIED_CC_BY_4_0',retrieval_eligible=True,
        review_status='REVIEWED',relevance='RELEVANT')
    chunk = dict(chunk_id='c',source_id='src',source_version_id='v',section_id='s',parent_chunk_id=None,
        strategy=config['strategy'],start_char=0,end_char=len(text),raw_text=text,crop_ids=['ngo'],
        locator_json='{"page":1}',fact_ids=[],evidence_ids=[])
    q = dict(qid='q',question='ngo',crop_id='ngo',family_id='fixture',split='development')
    payload = dict(sections=[section],evidence=[],facts=[],queries=[q])
    plan = understand(q['question'],crop_id='ngo',expand=False)
    base = dict(qid='q',split='development',family_id='fixture',**config,query_trace=asdict(plan),
        candidate_chunk_ids=['c'],selected_chunk_ids=['c'],context_view_ids=['c'],ranked_canonical_fact_ids=[],
        returned=1,scope_violations=0,locator_valid=1,duplicate_contexts=0,context_e5_tokens=4,
        parse_seconds=.01,search_seconds=.02,rerank_seconds=0,context_seconds=.03,latency_seconds=.06,
        quality_reason='NOT_AVAILABLE_UNANNOTATED_QRELS',**{k:None for k in original.QUALITY})
    base = json.loads(json.dumps(base))  # archived JSON serializes tuple fields as lists
    jobs = resume.missing_plan([config,new],[base],['q'])
    specification = dict(jobs=jobs)
    monkeypatch.setattr(resume,'validate_package',lambda _: (payload,[chunk],[config,new],[base],specification))
    records = original.canonical.research_chunk_records(payload,[chunk])
    trace = resume.derive_trace(base,new,q,payload,records,[dict(records['c'],score=.7)],lambda _:4,.03)
    out = tmp_path/'result';out.mkdir()
    with gzip.open(out/'traces.jsonl.gz','wt',encoding='utf8') as stream:
        stream.write(json.dumps(trace)+'\n')
    model_hash = original.sha(root/'frozen/reranker_model_proof.json')
    pair = dict(pair_id=resume.pair_id('ngo',text,model_hash),question='ngo',passage=text,
        model_proof_sha256=model_hash,score=.7)
    original.save(out/'pair_scores.json',[pair])
    original.save(out/'summary.json',dict(new_traces=1,unique_bge_pairs=1,original_rows_reused=1,
        adapter_sha256=original.sha(root/'resume_worker.py'),e5_new_embeddings=0,repeated_baseline_retrievals=0,
        provider_calls=0,human_labels=0,selected_configuration=None,
        new_model_config=dict(model='fixture',revision='a'*40,artifact_sha256={},dtype='float32',
            device='cuda:0',maximum_pair_tokens=512,truncation='REJECT')))
    def seal():
        resume.atomic_json(out/'result_manifest.json',dict(schema=resume.SCHEMA,
            package_manifest_sha256=original.sha(root/'bundle_manifest.json'),
            files={n:original.sha(out/n) for n in ['traces.jsonl.gz','pair_scores.json','summary.json']}))
    seal()
    return root,out,trace,pair,base,jobs,seal


def test_verify_replays_saved_scores_without_new_quality_claims(fixture_result):
    root,out,*_=fixture_result
    result=resume.verify(root,out)
    assert result['new_traces']==1 and result['baseline_rows']==1
    assert result['quality_metrics'] is None and result['selected_configuration'] is None


@pytest.mark.parametrize('mutation',['configuration','selection','quality','pair_text','extra_pair','model'])
def test_resealed_wrong_results_rejected(fixture_result,mutation):
    root,out,trace,pair,_,_,seal=fixture_result
    if mutation=='pair_text':
        pair['passage']='changed'
        resume.atomic_json(out/'pair_scores.json',[pair])
    elif mutation=='extra_pair':
        extra=deepcopy(pair);extra['passage']='unplanned';extra['pair_id']=resume.pair_id(extra['question'],extra['passage'],extra['model_proof_sha256'])
        resume.atomic_json(out/'pair_scores.json',[pair,extra])
    elif mutation=='model':
        summary=original.load(out/'summary.json');summary['new_model_config']['maximum_pair_tokens']=256
        resume.atomic_json(out/'summary.json',summary)
    else:
        if mutation=='configuration':trace['context_k']=10
        elif mutation=='quality':trace['precision_at_k']=1
        else:trace['context_view_ids']=[]
        with gzip.open(out/'traces.jsonl.gz','wt',encoding='utf8') as stream:stream.write(json.dumps(trace)+'\n')
    seal()
    with pytest.raises(ValueError):resume.verify(root,out)


def test_completed_run_reentry_exports_without_loading_models(fixture_result):
    root,out,trace,_,_,jobs,_=fixture_result
    cache=resume.PairCache(out/'checkpoint.sqlite',original.sha(root/'bundle_manifest.json'))
    cache.save_trace(original.canonical.digest(jobs[0]),trace);cache.close()
    # No CUDA import/load or score is required when the checkpoint is complete.
    result=resume.execute(root,out,execution_allowed=True)
    assert result['verified'] and (out.parent/(out.name+'_results.zip')).is_file()
    assert resume.execute(root,out,execution_allowed=True)['verified']


def test_import_preserves_baseline_trace_and_refuses_overlap(fixture_result, tmp_path):
    root,out,trace,pair,base,jobs,seal=fixture_result
    (root/'baseline').mkdir()
    original.save(root/'baseline/result_manifest.json',{'fixture':True})
    with gzip.open(root/'baseline/traces.jsonl.gz','wt',encoding='utf8') as stream:
        stream.write(json.dumps(base)+'\n')
    archive=resume.export_result(out)
    target=tmp_path/'imported'
    result=resume.import_result(root,archive,target)
    assert result['verified']
    combined=resume.rows(target/'combined_traces.jsonl.gz')
    assert combined[0]==base and combined[1]==trace
    assert original.load(target/'import_receipt.json')['old_rows_unchanged']

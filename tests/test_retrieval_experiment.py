"""Portable worker provenance and actual-vector search; fixtures are not gold."""
import copy
import csv
from dataclasses import asdict
import gzip
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np
import pytest

from pipelines.knowledge import retrieval_experiment as experiment


def frozen_bootstrap_fixture(tmp_path):
    bundle=tmp_path/'original';bundle.mkdir()
    with gzip.open(bundle/'worker_input.json.gz','wt',encoding='utf8') as stream:
        stream.write('{"frozen":"source text"}')
    data=(bundle/'worker_input.json.gz').read_bytes()
    end=data.index(b'\0',10)
    spec={'worker_input.json.gz':dict(raw_sha256=hashlib.sha256(gzip.decompress(data)).hexdigest(),
        filename=data[10:end].decode('latin1'),mtime=int.from_bytes(data[4:8],'little'))}
    manifest=dict(schema=experiment.SCHEMA,files={'worker_input.json.gz':experiment.sha(bundle/'worker_input.json.gz')})
    experiment.save(bundle/'bundle_manifest.json',manifest)
    return bundle,experiment.sha(bundle/'bundle_manifest.json'),spec


@pytest.mark.parametrize('layout',['zip','expanded','expanded_gzip'])
@pytest.mark.parametrize('compresslevel',[6,9])
def test_grid_bootstrap_preserves_frozen_inputs_across_kaggle_layouts(tmp_path,layout,compresslevel):
    import shutil
    bundle,checksum,spec=frozen_bootstrap_fixture(tmp_path)
    if compresslevel==6:
        with gzip.open(bundle/'worker_input.json.gz','wt',encoding='utf8',compresslevel=6) as stream:
            stream.write('{"frozen":"source text"}')
        manifest=json.loads((bundle/'bundle_manifest.json').read_text())
        manifest['files']['worker_input.json.gz']=experiment.sha(bundle/'worker_input.json.gz')
        (bundle/'bundle_manifest.json').write_text(json.dumps(manifest))
        checksum=experiment.sha(bundle/'bundle_manifest.json')
    spec['worker_input.json.gz'].update(compresslevel=compresslevel,flush=True)
    inputs=tmp_path/'inputs';inputs.mkdir()
    if layout=='zip':
        with zipfile.ZipFile(inputs/'retrieval_experiment_input.zip','w') as z:
            for p in bundle.iterdir():z.write(p,p.name)
    else:
        shutil.copytree(bundle,inputs/'dataset')
        if layout=='expanded_gzip':
            p=inputs/'dataset'/'worker_input.json.gz'
            p.with_suffix('').write_bytes(gzip.decompress(p.read_bytes()));p.unlink()
    staged=experiment.bootstrap_frozen(inputs,tmp_path/'stage',checksum,spec)
    assert experiment.files(staged)==experiment.files(bundle)
    assert experiment.bootstrap_frozen(inputs,staged,checksum,spec)==staged
    (staged/'worker_input.json.gz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='Changed frozen input'):
        experiment.bootstrap_frozen(inputs,staged,checksum,spec)


def test_grid_bootstrap_rejects_archive_code_not_in_seal(tmp_path):
    bundle,checksum,spec=frozen_bootstrap_fixture(tmp_path)
    inputs=tmp_path/'inputs';inputs.mkdir()
    with zipfile.ZipFile(inputs/'retrieval_experiment_input.zip','w') as z:
        for p in bundle.iterdir():z.write(p,p.name)
        z.writestr('sitecustomize.py','raise RuntimeError("unverified code")')
    with pytest.raises(ValueError,match='Unexpected or missing'):
        experiment.bootstrap_frozen(inputs,tmp_path/'stage',checksum,spec)
    assert not (tmp_path/'stage'/'sitecustomize.py').exists()


def test_grid_notebook_runs_exact_group_and_exports_separate_environment(monkeypatch,tmp_path):
    bundle,_,_=frozen_bootstrap_fixture(tmp_path)
    manifest=json.loads((bundle/'bundle_manifest.json').read_text())
    experiment.save(bundle/'design.json',dict(groups={'development_grid':dict(configurations=[{'rerank':True}])}))
    monkeypatch.setattr(experiment,'verify_bundle',lambda _: (manifest,dict(queries=[dict(split='development')]),[],{}))
    experiment.notebook(tmp_path,bundle=bundle,group='development_grid')
    nb=json.loads((tmp_path/'retrieval_kaggle.ipynb').read_text())
    for cell in nb['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'cell','exec')
    calls=[]
    exec(''.join(nb['cells'][3]['source']),dict(root=tmp_path,environment_dir=tmp_path/'environment',run_id='fixture',
        run_worker_process=lambda code,*args:calls.append(code)))
    compile(calls[0],'fresh-worker','exec')
    assert "group='development_grid'" in calls[0]
    assert "cohort='development'" in calls[0]
    assert 'encode_e5' not in calls[0]
    export=''.join(nb['cells'][4]['source'])
    assert "'_results.zip'" in export and 'environment_dir.with_suffix' in export
    assert 'result_manifest.json' not in export


@pytest.mark.parametrize('path',['../escape','/absolute','a/../../escape','a\\b','C:/temp','./a','a//b',''])
def test_manifest_paths_cannot_escape_or_alias(tmp_path,path):
    with pytest.raises(ValueError):experiment.safe_path(tmp_path,path)


def test_checksums_and_extra_files_are_checked(tmp_path):
    (tmp_path/'a.json').write_text('{}')
    proofs={'a.json':experiment.sha(tmp_path/'a.json')}
    experiment.verify_files(tmp_path,proofs)
    (tmp_path/'surprise.json').write_text('{}')
    with pytest.raises(ValueError,match='Unexpected'):experiment.verify_files(tmp_path,proofs)
    (tmp_path/'surprise.json').unlink()
    (tmp_path/'a.json').write_text('{"changed":true}')
    with pytest.raises(ValueError,match='checksum'):experiment.verify_files(tmp_path,proofs)


def test_design_uses_common_sections_and_identical_query_expansion():
    strategies=['hierarchical_256_32','evidence_baseline_384_32','hierarchical_128_16',
        'hierarchical_384_64','recursive_128_16','recursive_256_32','recursive_384_64','document_boundary_384']
    chunks=[dict(strategy=s,section_id='common') for s in strategies]
    chunks.append(dict(strategy='hierarchical_256_32',section_id='not_common'))
    chunks.append(dict(strategy='parent_1024_64',section_id='not_common'))
    design=experiment.experiment_design(chunks)
    assert design['groups']['chunking']['section_ids']==['common']
    configs=design['groups']['algorithm']['configurations']
    assert len(configs)==5 and len({c['strategy'] for c in configs})==1
    assert all(c['expansion'] is False for c in configs)
    raw,contextual=configs[1:3]
    assert {k:v for k,v in raw.items() if k not in {'configuration_id','embedding_mode'}}=={
        k:v for k,v in contextual.items() if k not in {'configuration_id','embedding_mode'}}
    assert design['arms']['F'].startswith('BLOCKED')


def test_smoke_only_exposes_existing_development_and_filters_source_scope():
    payload=dict(queries=[dict(qid='d1',split='development',crop_id='ngo'),
        dict(qid='d2',split='development',crop_id='ngo'),dict(qid='v1',split='validation',crop_id='ngo')],
        sections=[dict(section_id='s1'),dict(section_id='s2')],
        evidence=[dict(evidence_id='e1',section_id='s1'),dict(evidence_id='e2',section_id='s2')],
        facts=[dict(fact_id='f1',evidence_id='e1'),dict(fact_id='f2',evidence_id='e2')])
    original=copy.deepcopy(payload)
    result=experiment.selected_payload(payload,dict(section_ids=['s1']),'development',True)
    assert [q['qid'] for q in result['queries']]==['d1']
    assert [f['fact_id'] for f in result['facts']]==['f1']
    assert payload==original
    with pytest.raises(ValueError,match='held-out'):
        experiment.selected_payload(payload,{},'validation',True)


@pytest.mark.parametrize('bad',['zero','nan','duplicate','wrong_dim'])
def test_bad_embedding_cache_rejected(tmp_path,bad):
    vectors=np.zeros((2,768),dtype=np.float32);vectors[:,0]=1
    keys=np.array(['one','two'])
    if bad=='zero':vectors[1]=0
    elif bad=='nan':vectors[1,0]=np.nan
    elif bad=='duplicate':keys=np.array(['one','one'])
    else:vectors=vectors[:,:3]
    np.savez(tmp_path/'embedding_cache.npz',keys=keys,vectors=vectors)
    with pytest.raises(ValueError,match='E5 cache'):experiment.cache_vectors(tmp_path)


def test_execution_gate_precedes_all_artifact_loading(tmp_path):
    with pytest.raises(RuntimeError,match='execution flag'):
        experiment.run(tmp_path/'missing',tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_grid_cannot_run_validation_even_with_valid_bundle(monkeypatch,tmp_path):
    monkeypatch.setattr(experiment,'verify_bundle',lambda _:({'files':{n:'frozen' for n in experiment.CODE_FILES}},{},[],{}))
    monkeypatch.setattr(experiment,'sha',lambda _: 'frozen')
    monkeypatch.setattr(experiment,'load',lambda _: {'groups':{'development_grid':{}}})
    with pytest.raises(ValueError,match='development-only'):
        experiment.run(tmp_path,tmp_path/'out',group='development_grid',cohort='validation',execution_allowed=True)


def test_import_rejects_zip_slip_before_reading_payload(monkeypatch,tmp_path):
    monkeypatch.setattr(experiment,'verify_bundle',lambda _:None)
    archive=tmp_path/'bad.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr('../escape.txt','forged')
    with pytest.raises(ValueError,match='Unsafe'):
        experiment.import_results(tmp_path,archive,tmp_path/'imported')
    assert not (tmp_path/'imported'/'escape.txt').exists()
    assert not (tmp_path/'escape.txt').exists()


def test_actual_local_qdrant_uses_separate_named_raw_and_contextual_vectors():
    pytest.importorskip('qdrant_client')
    from backend.app.services.unified_retrieval import understand
    text='Ngò cần được giữ đúng phạm vi nguồn.'
    section=dict(section_id='s',source_id='src',source_version_id='v',raw_text=text,
        crop_ids=['ngo'],rights_status='VERIFIED_CC_BY_4_0',retrieval_eligible=True,
        review_status='REVIEWED',relevance='RELEVANT')
    chunk=dict(chunk_id='c',source_id='src',source_version_id='v',section_id='s',parent_chunk_id=None,
        strategy='hierarchical_256_32',start_char=0,end_char=len(text),raw_text=text,crop_ids=['ngo'],
        locator_json='{"page":1}',fact_ids=[],evidence_ids=[],provenance_json=json.dumps({'raw_embedding_key':'r','contextual_embedding_key':'c'}))
    config={'fixture':'not_real_e5'}
    query=understand('ngò',crop_id='ngo',expand=False)
    qkey=experiment.canonical.digest([config,'query: '+query.expanded])
    one=np.zeros(768,dtype=np.float32);one[0]=1
    other=np.zeros(768,dtype=np.float32);other[1]=1
    vectors={'r':one,'c':other,qkey:one}
    client,dense,points=experiment.local_dense(dict(frozen_input_id='a'*64,sections=[section]),[chunk],
        dict(model_config=config),vectors)
    try:
        assert points==1
        raw=dense(query,'hierarchical_256_32','raw',3)
        contextual=dense(query,'hierarchical_256_32','contextual',3)
        assert raw[0]['score']==pytest.approx(1)
        assert contextual[0]['score']==pytest.approx(0)
        assert raw[0]['chunk_id']==contextual[0]['chunk_id']=='c'
    finally:client.close()


@pytest.fixture
def returned_result(tmp_path,monkeypatch):
    """Minimal declared technical result, not a generated research/gold label."""
    from backend.app.services.unified_retrieval import understand
    bundle=tmp_path/'bundle';bundle.mkdir()
    experiment.save(bundle/'bundle_manifest.json',{'fixture':True})
    config=experiment.configuration(method='BM25',embedding_mode=None)
    experiment.save(bundle/'design.json',{'groups':{'algorithm':{'configurations':[config],'section_ids':None}}})
    text='Ngò cần được giữ đúng phạm vi nguồn.'
    section=dict(section_id='s',source_id='src',source_version_id='v',raw_text=text,
        crop_ids=['ngo'],rights_status='VERIFIED_CC_BY_4_0',retrieval_eligible=True,
        review_status='REVIEWED',relevance='RELEVANT')
    chunk=dict(chunk_id='c',source_id='src',source_version_id='v',section_id='s',parent_chunk_id=None,
        strategy=config['strategy'],start_char=0,end_char=len(text),raw_text=text,crop_ids=['ngo'],
        locator_json='{"page":1}',fact_ids=[],evidence_ids=[])
    q=dict(qid='d1',family_id='fixture-family',split='development',question='ngò 15 DAS',
        crop_id='ngo',age_basis='DAS',age_days=15)
    payload=dict(sections=[section],evidence=[],facts=[],queries=[q])
    source_proof={name:'fixture-code-hash' for name in experiment.CODE_FILES}
    monkeypatch.setattr(experiment,'verify_bundle',lambda _:
        ({'files':source_proof},payload,[chunk],{}))
    output=tmp_path/'result';output.mkdir()
    plan=understand(q['question'],crop_id='ngo',age_basis='DAS',age_days=15,expand=False)
    trace=dict(qid='d1',split='development',family_id=q['family_id'],**config,query_trace=asdict(plan),
        candidate_chunk_ids=['c'],selected_chunk_ids=['c'],context_view_ids=['c'],ranked_canonical_fact_ids=[],
        returned=1,scope_violations=0,latency_seconds=.1,parse_seconds=.01,search_seconds=.05,
        rerank_seconds=0,context_seconds=.04,**{k:None for k in experiment.QUALITY})
    def traces(rows):
        with gzip.open(output/'traces.jsonl.gz','wt',encoding='utf8') as f:
            for r in rows:f.write(json.dumps(r,ensure_ascii=False)+'\n')
    traces([trace])
    metrics=[dict(configuration_id=config['configuration_id'],split=split,queries=1,nonempty_queries=1,
        latency_p50_ms=100,latency_p95_ms=100,**{k:'' for k in experiment.QUALITY},
        **{k+'_queries':0 for k in experiment.QUALITY}) for split in ('ALL','development')]
    def metric_rows(rows):
        with (output/'retrieval_metrics.csv').open('w',encoding='utf8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    metric_rows(metrics)
    experiment.save(output/'experiment_manifest.json',dict(bundle_manifest_sha256=experiment.sha(bundle/'bundle_manifest.json'),
        source_code_sha256=source_proof,group='algorithm',cohort='development',smoke=False,query_ids=['d1'],
        reranker_config=None,summary={'trace_rows':1},human_labels=0,machine_labels_used_as_human=False,
        selected_configuration=None,execution_environment='FIXTURE_NOT_RESEARCH'))
    def seal():
        proof=dict(schema=experiment.SCHEMA,files={k:v for k,v in experiment.files(output).items() if k!='result_manifest.json'},
            bundle_manifest_sha256=experiment.sha(bundle/'bundle_manifest.json'))
        (output/'result_manifest.json').write_text(json.dumps(proof),encoding='utf8')
    seal()
    return bundle,output,trace,metrics,traces,metric_rows,seal


def test_complete_declared_result_validates_without_creating_quality(returned_result):
    bundle,out,*_=returned_result
    result=experiment.verify_result(bundle,out)
    assert result['trace_rows']==1 and result['independent_quality_metrics']=='BLOCKED'
    assert result['semantic_correctness_certified'] is False


@pytest.mark.parametrize('mutation', ['quality_table','quality_trace','missing_trace',
                                    'query_scope','unknown_context','latency_table'])
def test_resealed_but_semantically_inconsistent_results_rejected(returned_result,mutation):
    bundle,out,trace,metrics,write_traces,write_metrics,seal=returned_result
    if mutation=='quality_table':metrics[0]['precision_at_k']=.9;write_metrics(metrics)
    elif mutation=='quality_trace':trace['precision_at_k']=.9;write_traces([trace])
    elif mutation=='missing_trace':write_traces([])
    elif mutation=='query_scope':trace['query_trace']['age_basis']='DAT';write_traces([trace])
    elif mutation=='unknown_context':trace['context_view_ids']=['forged'];write_traces([trace])
    else:metrics[0]['latency_p95_ms']=999;write_metrics(metrics)
    seal()  # A coherent checksum alone must not turn these into valid results.
    with pytest.raises(ValueError):experiment.verify_result(bundle,out)
def test_actual_runtime_trace_keeps_out_of_algorithm_population_facts_without_scoring_them():
    from pipelines.knowledge.retrieval_experiment import runtime_trace
    query=dict(qid='q',family_id='family',intent='WATER',crop_id='cai_xanh',split='test',question='Tưới khi nào?')
    packet=dict(claims=[dict(view_row_id='v1',evidence_id='e1',fact_ids=['f1','f2'],crop_id='cai_xanh',action='Nguyên văn có điều kiện'),
                        dict(view_row_id='v2',evidence_id='e1',fact_ids=['f2'],crop_id='cai_xanh',action='Nội dung nguồn khác')])
    result=runtime_trace(query,packet,12.5,algorithm_fact_ids={'f1'})
    assert result['ranked_fact_ids']==['f1','f2']
    assert result['algorithm_population_fact_ids']==['f1']
    assert result['packet']==packet and result['metadata_crop_mismatches']==0
    assert result['semantic_relevance'] is None and result['exposure']=='LEGACY_EXPOSED_NOT_NEW_HELDOUT'

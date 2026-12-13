"""Common source units, no synthetic model substitute, portable result identity."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

import pytest

from pipelines.knowledge import view_retrieval as view


class CharacterTokenizer:
    """Unit-test offsets only; never used as a research tokenizer/encoder."""
    def __call__(self,text,**kwargs):return {'offset_mapping':[(i,i+1) for i in range(len(text))]}
    def encode(self,text,add_special_tokens=False,**kwargs):return list(range(len(text)+(2 if add_special_tokens else 0)))


def row(key='v'):
    return dict(view_row_id=key,view='crop_growth_conditions',crop_id='cai_xanh',crop_name='Cải xanh',
        condition_group='temperature',value_text='Tư liệu đầy đủ. '*110,variable='air_temperature',
        evidence_id='e-'+key,source_id='s',source_version_id='version',production_system='upland',
        source_title='Original source title '+('long '*80))


def frozen_bundle(tmp_path):
    bundle=tmp_path/'bundle';bundle.mkdir();r=row();nodes=view.fragment_rows([r],CharacterTokenizer())
    query=dict(qid='q',family_id='family',crop_id='cai_xanh',intent='ENVIRONMENT',split='test',effective_role='development_pilot',
        question='Question',eligible_view_ids=['v'],runtime_F_view_ids=['v'],runtime_F_latency_ms=1.2)
    view.write_gz(bundle/'input.json.gz',{'rows':[r],'nodes':nodes,'queries':[query]})
    (bundle/'requirements_worker.txt').write_text('numpy==1.26.4\nqdrant-client==1.14.2\n',encoding='utf8')
    view.save(bundle/'protocol.json',{'context_k':6})
    view.save(bundle/'manifest.json',dict(schema=view.SCHEMA,files=view.files(bundle)))
    return bundle,r,nodes,query


@pytest.mark.parametrize('layout',['zip','expanded','expanded_gzip'])
def test_generated_notebook_stages_same_frozen_bytes_for_kaggle_upload_layouts(tmp_path,monkeypatch,layout):
    import gzip
    bundle,_,_,_=frozen_bundle(tmp_path)
    output=tmp_path/'notebook';output.mkdir();view.notebook(output,bundle=bundle)
    inputs=tmp_path/'input';inputs.mkdir()
    if layout=='zip':
        with zipfile.ZipFile(inputs/'common_view_retrieval_input.zip','w') as z:
            for p in bundle.iterdir():z.write(p,p.name)
    else:
        source=inputs/'weather';shutil.copytree(bundle,source)
        if layout=='expanded_gzip':
            original=source/'input.json.gz'
            (source/'input.json').write_bytes(gzip.decompress(original.read_bytes()));original.unlink()
    stage=tmp_path/'working'/'bundle'
    source=view.load(output/'common_view_kaggle.ipynb')['cells'][1]['source']
    source=''.join(source).replace("Path('/kaggle/input')",repr(str(inputs))).replace(
        "Path('/kaggle/working/common_view_bundle')",repr(str(stage)))
    calls=[];monkeypatch.setattr(subprocess,'run',lambda *a,**kw:calls.append((a,kw)))
    monkeypatch.chdir(tmp_path)
    exec(compile(source,'generated-bootstrap','exec'),{})
    assert view.sha(stage/'manifest.json')==view.sha(bundle/'manifest.json')
    assert view.files(stage)==view.files(bundle)
    assert len(calls)==1 and calls[0][1]['check'] is True
    # Re-running setup is safe; it verifies and reuses the identical staged bytes.
    exec(compile(source,'generated-bootstrap-rerun','exec'),{})
    assert view.verify_bundle(stage)


def test_bootstrap_rejects_changed_expanded_bytes_and_ambiguous_inputs(tmp_path):
    bundle,_,_,_=frozen_bundle(tmp_path)
    inputs=tmp_path/'input';inputs.mkdir();source=inputs/'weather';shutil.copytree(bundle,source)
    expected=view.sha(bundle/'manifest.json')
    (source/'input.json.gz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum differs'):
        view.bootstrap_input(inputs,tmp_path/'changed',expected)
    shutil.copytree(bundle,inputs/'duplicate')
    with pytest.raises(ValueError,match='Multiple benchmark inputs'):
        view.bootstrap_input(inputs,tmp_path/'ambiguous',expected)
    assert not (tmp_path/'ambiguous').exists()


def test_bootstrap_missing_input_reports_actionable_message(tmp_path):
    with pytest.raises(FileNotFoundError,match='No benchmark ZIP or matching expanded manifest'):
        view.bootstrap_input(tmp_path,tmp_path/'stage','missing')
    assert not (tmp_path/'stage').exists()


@pytest.mark.parametrize('version,expected',[((3,10),'1.26.4'),((3,12),'1.26.4'),((3,13),'2.2.6')])
def test_worker_runtime_requirements_adapt_python_without_mutating_frozen_bundle(tmp_path,version,expected):
    bundle,_,_,_=frozen_bundle(tmp_path);before=view.files(bundle)
    requirements=view.worker_environment_requirements(bundle,tmp_path/'environment',version)
    assert requirements.read_text(encoding='utf8').splitlines()==['numpy=='+expected,'qdrant-client==1.14.2']
    assert view.files(bundle)==before
    proof=view.load(requirements.parent/'setup_environment.json')
    assert proof['requested_numpy']==expected and proof['installed_versions'] is None
    assert proof['original_requirements_sha256']==view.sha(bundle/'requirements_worker.txt')
    assert proof['runtime_requirements_sha256']==view.sha(requirements)


def test_worker_runtime_requirements_reject_unknown_pin_or_unsupported_python(tmp_path):
    bundle,_,_,_=frozen_bundle(tmp_path)
    with pytest.raises(RuntimeError,match='3.10 through 3.13'):
        view.worker_environment_requirements(bundle,tmp_path/'unsupported',(3,14))
    (bundle/'requirements_worker.txt').write_text('numpy==1.25.0\n',encoding='utf8')
    with pytest.raises(ValueError,match='Unexpected worker NumPy pin'):
        view.worker_environment_requirements(bundle,tmp_path/'unknown',(3,13))


def test_worker_uses_fresh_module_cache_and_pytorch_framework_flags(tmp_path,monkeypatch):
    import sys
    from types import SimpleNamespace
    monkeypatch.setitem(sys.modules,'transformers',SimpleNamespace(stale=True))
    code="import sys,os; assert 'transformers' not in sys.modules; assert os.environ['USE_TORCH']=='1'; assert os.environ['USE_TF']=='0'; assert os.environ['USE_FLAX']=='0'; print('FRESH_INTERPRETER_VERIFIED')"
    log=view.run_worker_process(code,tmp_path,tmp_path,'fresh')
    assert 'FRESH_INTERPRETER_VERIFIED' in log.read_text(encoding='utf8')


def test_worker_failure_keeps_original_traceback_and_does_not_retry(tmp_path):
    with pytest.raises(RuntimeError,match='full traceback retained'):
        view.run_worker_process("raise ImportError('original import failure')",tmp_path,tmp_path,'failed')
    assert "ImportError: original import failure" in (tmp_path/'failed.log').read_text(encoding='utf8')
    assert len(list(tmp_path.glob('*.log')))==1


def machine_review_fixture(tmp_path):
    row=dict(annotation_id='a',query_id='q',family_id='f',view_row_id='v',evidence_id='e',source_id='s',
        source_version_id='sv',evidence_text='literal evidence quote')
    pool=tmp_path/'pool.jsonl';pool.write_text(json.dumps(row)+'\n',encoding='utf8')
    review=dict(annotation_id='a',machine_suggested_label=2,evidence_quote='literal evidence',
        annotation_reason='Partial support only',issue='PARTIAL',crop_match='UNDETERMINED',
        stage_match='UNDETERMINED',cultivation_match='MATCH')
    plan=dict(pool_sha256=view.sha(pool),label_origin='AI_AGENT_REVIEW_NOT_INDEPENDENT',complete_families=['f'],reviews=[review])
    path=tmp_path/'plan.json';view.save(path,plan)
    return pool,path,plan


def test_machine_review_preserves_unknown_human_labels_and_literal_identity(tmp_path):
    pool,plan,_=machine_review_fixture(tmp_path)
    summary=view.import_machine_review(pool,plan,tmp_path/'out')
    assert summary['reviewed_pairs']==1 and summary['human_labels']==0 and summary['precision'] is None
    row=json.loads((tmp_path/'out'/'reviewed_evidence.jsonl').read_text(encoding='utf8'))
    assert row['human_verified_label'] is row['adjudicated_label'] is None
    assert row['source_version_id']=='sv' and row['stage_match']=='UNDETERMINED'


@pytest.mark.parametrize('mutation', ['quote','coverage','grade','family','origin','pool'])
def test_machine_review_rejects_unsupported_quote_missing_candidates_and_generated_gold(tmp_path,mutation):
    pool,path,plan=machine_review_fixture(tmp_path)
    if mutation=='quote':plan['reviews'][0]['evidence_quote']='not in evidence'
    if mutation=='coverage':plan['reviews']=[]
    if mutation=='grade':plan['reviews'][0]['machine_suggested_label']=True
    if mutation=='family':plan['complete_families']=['unknown']
    if mutation=='origin':plan['label_origin']='HUMAN_GOLD'
    if mutation=='pool':plan['pool_sha256']='changed'
    path.write_text(json.dumps(plan),encoding='utf8')
    with pytest.raises(ValueError):view.import_machine_review(pool,path,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_generated_model_worker_compiles_and_preserves_frozen_methods_and_population(tmp_path):
    bundle,_,_,_=frozen_bundle(tmp_path);out=tmp_path/'notebook';out.mkdir();view.notebook(out,bundle=bundle)
    notebook=view.load(out/'common_view_kaggle.ipynb');captured=[]
    for cell in notebook['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'generated-cell','exec')
    exec(''.join(notebook['cells'][3]['source']),dict(root=tmp_path,run_id='fixture',environment_dir=tmp_path/'environment',
        run_worker_process=lambda code,*args:captured.append(code)))
    assert len(captured)==1
    compile(captured[0],'fresh-gpu-worker','exec')
    assert "methods=tuple('ABCDEF'),cohort='pilot'" in captured[0]
    assert captured[0].index("reranker.score_pairs")<captured[0].index('result=run(')
    assert 'common_view_results_fixture' in captured[0]


def test_fragments_cover_every_source_character_without_hidden_input_truncation():
    source=row();before=copy.deepcopy(source)
    nodes=view.fragment_rows([source],CharacterTokenizer())
    assert len(nodes)>1 and source==before
    text=view.row_text(source)
    assert nodes[0]['span_start']==0 and nodes[-1]['span_end']==len(text)
    assert all(n['raw_text']==text[n['span_start']:n['span_end']] for n in nodes)
    assert all(max(n['model_input_tokens'].values())<=512 for n in nodes)
    assert all(n['metadata_prefix_limited'] for n in nodes)
    assert all(n['embedding_text']==n['context_prefix_used']+'\n'+n['raw_text'] for n in nodes)
    assert len({n['chunk_id'] for n in nodes})==len(nodes)


def test_same_parent_aggregation_is_max_with_stable_ties_not_evidence_count():
    nodes=[{'chunk_id':'b','view_row_id':'v1'},{'chunk_id':'a','view_row_id':'v1'},
           {'chunk_id':'c','view_row_id':'v2'}]
    ranked,best=view.aggregate_rows(nodes,[.4,.4,.5])
    assert ranked==['v2','v1'] and best['v1']['chunk_id']=='a'
    with pytest.raises(ValueError,match='Nonfinite'):
        view.aggregate_rows(nodes,[.4,float('nan'),.5])
    with pytest.raises(ValueError,match='cardinality'):
        view.aggregate_rows(nodes,[.4])


def test_bundle_detects_missing_tail_even_when_remaining_fragments_and_manifest_are_self_consistent(tmp_path):
    bundle,_,_,_=frozen_bundle(tmp_path)
    assert view.verify_bundle(bundle)
    payload=view.read_gz(bundle/'input.json.gz');payload['nodes'].pop()
    path=bundle/'input.json.gz';path.unlink();view.write_gz(path,payload)
    manifest=view.load(bundle/'manifest.json');manifest['files']['input.json.gz']=view.sha(path)
    (bundle/'manifest.json').write_text(json.dumps(manifest),encoding='utf8')
    with pytest.raises(ValueError,match='coverage incomplete'):
        view.verify_bundle(bundle)


def test_explicit_execution_gate_runs_before_file_or_model_access(tmp_path):
    with pytest.raises(RuntimeError,match='Explicit experiment'):
        view.run(tmp_path/'absent',tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_model_proof_cannot_escape_snapshot_or_accept_revised_bytes(tmp_path):
    snapshot=tmp_path/'revision';snapshot.mkdir();(snapshot/'config.json').write_text('{}')
    proof=dict(revision='revision',files=[dict(relative_path='../outside',bytes=1,sha256='x')])
    with pytest.raises(ValueError,match='Unsafe'):
        view.model_proof(snapshot,proof)
    proof['files']=[dict(relative_path='config.json',bytes=2,sha256='incorrect')]
    with pytest.raises(ValueError,match='differs'):
        view.model_proof(snapshot,proof)


@pytest.mark.parametrize('name',['../escape.json','/absolute.json','C:/escape.json'])
def test_returned_archive_rejects_path_escape_before_scoring(tmp_path,name):
    archive=tmp_path/'bad.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr(name,'{}')
    with pytest.raises(ValueError):view.import_result(tmp_path/'no_bundle',archive,tmp_path/'returned')
    assert not (tmp_path/'escape.json').exists()


def saved_result(tmp_path):
    bundle,r,_,q=frozen_bundle(tmp_path)
    result=tmp_path/'result';result.mkdir()
    record=dict(qid='q',method='F',family_id='family',crop_id='cai_xanh',
        ranked_view_row_ids=['v'],selected_context_view_row_ids=['v'],
        ranked_evidence_ids=[r['evidence_id']],ranked_source_version_ids=[r['source_version_id']],
        independent_relevance=None,agronomic_accuracy=None)
    view.save(result/'summary.json',dict(cohort='pilot',methods=['F'],executions=1,questions=1,
        independent_labels=0,e5_actual_execution=False,bge_actual_execution=False))
    (result/'rankings.jsonl').write_text(json.dumps(record)+'\n',encoding='utf8')
    seal_result(bundle,result)
    return bundle,result,record


def seal_result(bundle,result):
    manifest=result/'result_manifest.json'
    if manifest.exists():manifest.unlink()
    view.save(manifest,dict(schema=view.SCHEMA,bundle_manifest_sha256=view.sha(bundle/'manifest.json'),
        files=view.files(result)))


def test_notebook_result_archive_retains_environment_proof_and_original_predictions(tmp_path,monkeypatch):
    import sys
    from types import SimpleNamespace
    bundle,result,_=saved_result(tmp_path);before=view.sha(result/'rankings.jsonl')
    output=tmp_path/'notebook';output.mkdir();view.notebook(output,bundle=bundle)
    environment=tmp_path/'environment'
    view.worker_environment_requirements(bundle,environment,(3,13))
    (environment/'worker_environment.json').write_text('{"test_fixture":true}',encoding='utf8')
    archive=tmp_path/'returned.zip'
    code=''.join(view.load(output/'common_view_kaggle.ipynb')['cells'][-1]['source'])
    code=code.replace("Path('/kaggle/working/common_view_results')",'Path('+repr(str(result))+')').replace(
        '/kaggle/working/common_view_results.zip',archive.as_posix())
    monkeypatch.setitem(sys.modules,'IPython.display',SimpleNamespace(display=lambda *a:None,FileLink=lambda p:p))
    exec(compile(code,'generated-result-archive','exec'),dict(Path=Path,json=json,zipfile=zipfile,environment_dir=environment,result_dir=result))
    assert view.sha(result/'rankings.jsonl')==before
    assert view.verify_result(bundle,result)['verified']
    archive=result.with_suffix('.zip')
    assert view.import_result(bundle,archive,tmp_path/'imported')['verified']
    assert (tmp_path/'imported'/'worker_worker_environment.json').is_file()


@pytest.mark.parametrize('field,value,reason',[
    ('ranked_evidence_ids',['different-source'],'evidence/source'),
    ('ranked_view_row_ids',['outside-population'],'out-of-scope'),
    ('independent_relevance',3,'invent relevance'),
    ('ranked_view_row_ids',[],'Context does not match'),
])
def test_result_rejects_wrong_source_scope_or_generated_gold_even_with_consistent_checksums(tmp_path,field,value,reason):
    bundle,result,record=saved_result(tmp_path)
    assert view.verify_result(bundle,result)['executions']==1
    record[field]=value
    (result/'rankings.jsonl').write_text(json.dumps(record)+'\n',encoding='utf8')
    seal_result(bundle,result)
    with pytest.raises(ValueError,match=reason):view.verify_result(bundle,result)


def test_ai_metrics_use_frozen_threshold_fixed_k_and_pool_denominator():
    measured=view.machine_rank_metrics(['indirect','partial'],{'indirect':1,'partial':2,'direct':3},3)
    assert measured['precision']==pytest.approx(1/3)
    assert measured['pool_recall']==.5
    assert measured['mrr_at_k']==.5
    assert measured['hit']==1 and measured['returned']==2
    import math
    expected=(1+3/math.log2(3))/(7+3/math.log2(3)+1/math.log2(4))
    assert measured['pool_ndcg']==pytest.approx(expected)


def test_ai_metrics_do_not_count_absent_relevance_as_negative_or_successful_refusal():
    empty=view.machine_rank_metrics([],{},6)
    assert all(empty[k] is None for k in ('precision','pool_recall','hit','mrr_at_k','pool_ndcg'))
    no_positive=view.machine_rank_metrics(['background'],{'background':1},6)
    assert no_positive['precision']==0 and no_positive['pool_recall'] is None
    assert no_positive['hit'] is None and no_positive['mrr_at_k'] is None
    assert no_positive['pool_ndcg']==1  # graded relevance differs from binary relevance
    with pytest.raises(ValueError,match='Unjudged'):view.machine_rank_metrics(['unknown'],{'known':2},1)
    with pytest.raises(ValueError,match='Duplicate'):view.machine_rank_metrics(['v','v'],{'v':2},3)
    with pytest.raises(ValueError,match='integer AI'):view.machine_rank_metrics(['v'],{'v':True},1)


def test_ai_scoring_binds_real_saved_rankings_and_cannot_become_human_gold(tmp_path):
    bundle,runtime,ranked=saved_result(tmp_path)
    pool,plan,proposal=machine_review_fixture(tmp_path)
    source=json.loads(pool.read_text(encoding='utf8'))
    source.update(family_id='family',source_version_id='version',evidence_id='e-v')
    pool.write_text(json.dumps(source)+'\n',encoding='utf8')
    proposal.update(pool_sha256=view.sha(pool),complete_families=['family'])
    plan.write_text(json.dumps(proposal),encoding='utf8')
    reviewed=tmp_path/'reviewed';view.import_machine_review(pool,plan,reviewed)
    summary=view.score_machine_review(bundle,runtime,pool,reviewed,tmp_path/'scored')
    assert summary['reviewed_pairs']==1 and summary['independent_accuracy'] is None
    assert summary['production_promotion'] is False
    with (tmp_path/'scored'/'aggregate_metrics.csv').open(encoding='utf-8-sig') as f:
        import csv
        metrics=list(csv.DictReader(f))
    assert float(next(r['value'] for r in metrics if r['metric']=='precision' and r['k']=='6'))==pytest.approx(1/6)
    (reviewed/'reviewed_evidence.jsonl').write_text('{}',encoding='utf8')
    with pytest.raises(ValueError,match='checksum'):
        view.score_machine_review(bundle,runtime,pool,reviewed,tmp_path/'tampered')
    assert not (tmp_path/'tampered').exists()

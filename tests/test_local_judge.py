"""Software fixtures only: no model opinions here are research labels."""
import json
from pathlib import Path
import shutil
import zipfile

import pytest

from pipelines.knowledge import llm_evaluation as ev
from pipelines.knowledge import local_judge as local


def package(tmp_path):
    parent=tmp_path/'parent';parent.mkdir()
    blocked=[]
    for rid,criteria in [('A1',['weather_values','units']),('A2',['weather_values'])]:
        for c in criteria:
            payload=dict(task='ANSWER_CONTENT',question='Có mưa không?',context=dict(rain='2 mm'),
                records=[dict(record_id=rid,answer='Dự báo mưa 2 mm.')],required_criteria=[c])
            blocked.append(ev.make_job('answers',payload,[c],dict(case_id='Q1',family_id='F1',
                arms={rid:'gemini_base' if rid=='A1' else 'gemini_candidate'})))
    ev.jsonl(parent/'blocked_jobs.jsonl',blocked);ev.jsonl(parent/'jobs.jsonl',[])
    (parent/'runner_source.py').write_text('# Frozen software fixture, not model output.')
    ev.write(parent/'plan.json',dict(kind='answers',model=ev.MODEL,system_prompt=ev.SYSTEM,
        jobs_sha256=local.sha(parent/'jobs.jsonl'),blocked_jobs_sha256=local.sha(parent/'blocked_jobs.jsonl'),
        runner_sha256=local.sha(parent/'runner_source.py'),input_hashes={},blocked_criterion_ratings=3))
    out=tmp_path/'package';receipt=local.prepare(parent,out)
    return out,receipt


def fake_api(path,payload=None,timeout=180,*,bad_units=False,long=False):
    if path=='/apply-template':return {'prompt':'Software fixture, not real tokenizer.'}
    if path=='/tokenize':return {'tokens':list(range(100000 if long else 10))}
    assert path=='/v1/chat/completions'
    decoded=ev.unpack_strings(json.loads(payload['messages'][1]['content']))
    opinions=[]
    for r in decoded['records']:
        for c in decoded['required_criteria']:
            opinions.append(dict(record_id=r['record_id'],criterion=c,status='PASS',score=4,
                answer_quote='2 mm',context_quote='fabricated' if bad_units and c=='units' else '2 mm',
                reason='Khớp số liệu đã cung cấp trong fixture.'))
    return dict(model='research-gpt-oss-20b-gguf',choices=[dict(finish_reason='stop',
        message=dict(content=json.dumps(dict(judgments=opinions),ensure_ascii=False)))])


def test_packaging_preserves_nonrectangular_assignments_and_all_evidence(tmp_path):
    out,receipt=package(tmp_path);jobs=ev.rows(out/'bundle/jobs.jsonl')
    assert receipt['criteria']==3 and receipt['jobs']==2
    assert sum(len(j['criteria'])*len(j['payload']['records']) for j in jobs)==3
    assert all(j['payload']['context']=={'rain':'2 mm'} for j in jobs)
    assert all(r['answer']=='Dự báo mưa 2 mm.' for j in jobs for r in j['payload']['records'])
    assert not any(j['bindings']['arms'].get('A2') and 'units' in j['criteria'] for j in jobs)
    assert not any('.env' in n or n.endswith('.gguf') for n in local.files(out/'bundle'))
    nb=local.read(out/'local_judge_kaggle.ipynb')
    for cell in nb['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'notebook-cell','exec')


@pytest.mark.parametrize('expanded',[False,True])
def test_embedded_bootstrap_accepts_kaggle_layout_and_rejects_changed_file(tmp_path,expanded):
    out,receipt=package(tmp_path);inputs=tmp_path/'inputs';inputs.mkdir()
    if expanded:shutil.copytree(out/'bundle',inputs/'dataset')
    else:shutil.copyfile(out/'local_judge_input.zip',inputs/'local_judge_input.zip')
    nb=local.read(out/'local_judge_kaggle.ipynb');source=''.join(nb['cells'][1]['source'])
    namespace={};exec(source[:source.index('root=stage_bundle(')],namespace)
    staged=namespace['stage_bundle'](inputs,tmp_path/'stage',receipt['bundle_manifest_sha256'])
    assert local.files(staged)==local.files(out/'bundle')
    (staged/'jobs.jsonl').write_text('changed')
    with pytest.raises(ValueError,match='Frozen judge file changed'):
        namespace['stage_bundle'](inputs,staged,receipt['bundle_manifest_sha256'])


def test_local_output_keeps_invalid_quote_separate_and_does_not_fill_missing(tmp_path):
    out,_=package(tmp_path);result=tmp_path/'result';result.mkdir()
    summary=local.run_jobs(out/'bundle',result,call=lambda *a,**kw:fake_api(*a,**kw,bad_units=True))
    assert summary['planned_criteria']==3 and summary['valid_criterion_opinions']==2
    assert not summary['complete'] and not summary['expert_gold']
    outcomes=[local.read(p) for p in result.glob('answers-*.json')]
    assert sum(len(r.get('invalid_criteria',[])) for r in outcomes)==1
    assert all(r['raw_response'] for r in outcomes)


def test_oversized_preflight_stops_before_attempt_without_truncation(tmp_path):
    out,_=package(tmp_path);result=tmp_path/'result';result.mkdir();calls=[]
    def call(path,payload=None,**kw):
        calls.append((path,payload));return fake_api(path,payload,long=True,**kw)
    with pytest.raises(ValueError,match='never truncate evidence'):local.run_jobs(out/'bundle',result,call=call)
    assert not list(result.glob('*.attempt'))
    assert all(path!='/v1/chat/completions' for path,_ in calls)
    original=ev.rows(out/'bundle/jobs.jsonl')[0]['payload']
    transported=json.loads(calls[0][1]['messages'][1]['content'])
    assert ev.unpack_strings(transported)==original


def test_interrupted_attempt_is_not_sent_again(tmp_path):
    out,_=package(tmp_path);result=tmp_path/'result';result.mkdir()
    job=ev.rows(out/'bundle/jobs.jsonl')[0];(result/(job['job_id']+'.attempt')).write_text('{}')
    with pytest.raises(ValueError,match='Unresolved local attempt'):
        local.run_jobs(out/'bundle',result,call=lambda *a,**kw:pytest.fail('No resampling allowed'))


def result_archive(tmp_path,bundle,*,tamper_request=False):
    returned=tmp_path/'returned';returned.mkdir();local.run_jobs(bundle,returned,call=fake_api)
    config=local.read(bundle/'config.json')
    local.save(returned/'execution_environment.json',dict(llama_commit=config['llama_commit'],
        model_sha256=config['model']['sha256'],binary_sha256='f'*64,
        bundle_manifest_sha256=local.sha(bundle/'local_judge_manifest.json'),scope='Software fixture, no GPU inference'))
    local.save(returned/'gpu_offload.json',dict(all_layers_on_gpu=True,layers=25,total_layers=25,scope='Software fixture'))
    if tamper_request:
        p=next(returned.glob('*.attempt'));d=local.read(p);d['request']['messages'][0]['content']='Changed rubric'
        p.write_text(json.dumps(d))
    local.save(returned/'result_manifest.json',dict(schema=local.SCHEMA,files=local.files(returned),
        bundle_manifest_sha256=local.sha(bundle/'local_judge_manifest.json')))
    archive=tmp_path/'results.zip'
    with zipfile.ZipFile(archive,'x') as z:
        for p in returned.iterdir():z.write(p,p.name)
    return archive


def test_import_revalidates_local_labels_and_keeps_backend_separate(tmp_path):
    out,_=package(tmp_path);archive=result_archive(tmp_path,out/'bundle')
    summary=local.import_results(out/'bundle',archive,tmp_path/'imported')
    assert summary['complete'] and summary['valid_criterion_opinions']==3
    assert summary['label_origin']==local.ORIGIN and summary['label_origin']!=ev.ORIGIN
    assert not summary['expert_gold'] and not summary['automatic_promotion']
    assert (tmp_path/'imported/analysis/opinion_completeness.png').is_file()


def test_import_rejects_resealed_changed_prompt(tmp_path):
    out,_=package(tmp_path);archive=result_archive(tmp_path,out/'bundle',tamper_request=True)
    with pytest.raises(ValueError,match='request, evidence or provenance changed'):
        local.import_results(out/'bundle',archive,tmp_path/'imported')


def test_no_gpu_worker_does_not_download_or_start_cpu_inference(tmp_path,monkeypatch):
    out,_=package(tmp_path)
    monkeypatch.setattr(local.platform,'system',lambda:'Linux')
    monkeypatch.setattr(local.subprocess,'check_output',lambda *a,**kw:'Tesla T4,15095,15000,7.5\n')
    monkeypatch.setattr(local.subprocess,'run',lambda *a,**kw:pytest.fail('No build or model download without two GPUs'))
    with pytest.raises(RuntimeError,match='no CPU fallback'):
        local.build_and_run(out/'bundle',tmp_path/'failed')
    assert (tmp_path/'failed.zip').is_file()
    assert local.read(tmp_path/'failed/failure.json')['status']=='INCOMPLETE'


@pytest.mark.parametrize('bad',['../escape','/absolute','C:/secret','a\\b','.', './alias'])
def test_local_archive_paths_are_not_executable_escape_paths(tmp_path,bad):
    with pytest.raises(ValueError):local.safe_path(tmp_path,bad)


def test_real_loaded_versioned_driver_is_used_without_unversioned_symlink(tmp_path):
    path=tmp_path/'libcuda.so.580.0';path.write_bytes(b'fixture, not an actual driver')
    line='0000-1000 r-xp 00000000 00:01 1 '+str(path.resolve())
    assert local.driver_from_maps(line+'\n'+line)==path.resolve()
    args=local.cuda_configure_args(tmp_path/'source',tmp_path/'build','75',path)
    assert '-DCUDA_cuda_driver_LIBRARY:FILEPATH='+str(path.resolve()) in args
    assert '-DGGML_CUDA=ON' in args and '-DCMAKE_CUDA_ARCHITECTURES=75' in args


@pytest.mark.parametrize('kind',['missing','stub','deleted','ambiguous'])
def test_driver_mapping_does_not_fall_back_to_stubs_or_unknown_library(tmp_path,kind):
    path=tmp_path/('stubs/libcuda.so' if kind=='stub' else 'libcuda.so.1')
    path.parent.mkdir(parents=True,exist_ok=True)
    if kind!='missing':path.write_bytes(b'fixture')
    text='0-1 r-xp 0 00:01 1 '+str(path.resolve())
    if kind=='deleted':text+=' (deleted)'
    if kind=='ambiguous':
        second=tmp_path/'libcuda.so.2';second.write_bytes(b'fixture')
        text+='\n0-1 r-xp 0 00:01 2 '+str(second.resolve())
    with pytest.raises(RuntimeError):local.driver_from_maps(text)


def test_cmake_failure_exposes_root_log_and_retains_original_error(tmp_path,monkeypatch,capsys):
    def fail(args,stdout,**kw):
        stdout.write('CMake Error: Target CUDA::cuda_driver was not found\n')
        raise local.subprocess.CalledProcessError(1,args)
    monkeypatch.setattr(local.subprocess,'run',fail)
    path=tmp_path/'build.log'
    with path.open('x',encoding='utf8') as log:
        with pytest.raises(local.subprocess.CalledProcessError):local.run_build_command(['cmake','fixture'],log)
    assert 'CUDA::cuda_driver' in capsys.readouterr().out
    assert 'COMMAND' in path.read_text(encoding='utf8')


@pytest.mark.parametrize('attempted',[False,True])
def test_logging_recovery_reuses_frozen_worker_and_blocks_duplicate_judging(tmp_path,monkeypatch,attempted):
    import os
    import sys
    from types import SimpleNamespace
    source=(local.ROOT/'reports/research_completion/20261202_run02/GPU_LOG_RECOVERY_CELL.txt').read_text(encoding='utf8')
    working=tmp_path/'working';working.mkdir()
    bundle=tmp_path/'bundle';bundle.mkdir();(bundle/'local_judge_manifest.json').write_text('{}')
    for name in ('build/bin/llama-server','gpt-oss-20b-MXFP4.gguf'):
        target=working/'local_judge_work'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b'fixture')
    prior=working/'local_judge_results_cuda_fix01';prior.mkdir()
    local.save(prior/'failure.json',dict(reason='Full GPU offload not proved in server.log; no bulk CPU inference'))
    if attempted:(prior/'answers-fixture.attempt').write_text('{}')
    source=source.replace('/kaggle/working',working.as_posix()).replace(
        'c953e93a8135a31dec7189bafcfbe339cf3d4a97b1237bcd6cdcf1381039755b',local.sha(bundle/'local_judge_manifest.json'))
    calls=[]
    def runner(root,output):
        assert root==bundle and os.environ['LLAMA_ARG_LOG_VERBOSITY']=='5'
        calls.append((root,output));return {'fixture_only':True}
    monkeypatch.setenv('LLAMA_ARG_LOG_VERBOSITY','3')
    monkeypatch.setitem(sys.modules,'IPython.display',SimpleNamespace(FileLink=str,display=lambda *args:None))
    if attempted:
        with pytest.raises(AssertionError,match='already attempted'):
            exec(compile(source,'recovery-cell','exec'),dict(root=bundle,build_and_run=runner))
        assert not calls and not (working/'gpu_log_recovery_fix02.json').exists()
    else:
        exec(compile(source,'recovery-cell','exec'),dict(root=bundle,build_and_run=runner))
        assert len(calls)==1
        receipt=local.read(working/'gpu_log_recovery_fix02.json')
        assert not receipt['package_source_changed'] and receipt['full_gpu_offload_check_preserved']
    assert os.environ['LLAMA_ARG_LOG_VERBOSITY']=='3'


@pytest.mark.parametrize('stop_count,attempts',[(3,3),(0,5)])
def test_finite_judge_schedule_can_finish_without_resampling_failed_jobs(tmp_path,stop_count,attempts):
    out,_=package(tmp_path);bundle=out/'bundle'
    template=ev.rows(bundle/'jobs.jsonl')[0];jobs=[]
    for i in range(5):
        payload={**template['payload'],'question':'Software fixture '+str(i)}
        jobs.append(ev.make_job('answers',payload,template['criteria'],template['bindings']))
    ev.jsonl(bundle/'jobs.jsonl',jobs)
    cfg=local.read(bundle/'config.json');cfg['planned_criterion_ratings']=sum(len(j['criteria']) for j in jobs)
    (bundle/'config.json').write_text(json.dumps(cfg))
    result=tmp_path/'result';result.mkdir();calls=[]
    def failed_call(path,payload=None,**kwargs):
        if path=='/v1/chat/completions':
            calls.append(payload);return dict(model='wrong fixture model')
        return fake_api(path,payload,**kwargs)
    summary=local.run_jobs(bundle,result,call=failed_call,stop_after_consecutive_failures=stop_count)
    assert summary['attempted_jobs']==attempts and summary['failed_jobs']==attempts
    assert summary['valid_criterion_opinions']==0 and len(calls)==attempts
    assert len({ev.digest(p) for p in calls})==attempts
    before={p.name:local.sha(p) for p in result.glob('answers-*')}
    for p in result.iterdir():
        if not p.name.startswith('answers-'):p.unlink()
    local.run_jobs(bundle,result,call=failed_call,stop_after_consecutive_failures=0)
    assert len(calls)==5
    assert all(local.sha(result/name)==digest for name,digest in before.items())

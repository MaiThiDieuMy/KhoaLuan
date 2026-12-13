"""Portable long-context GPT-OSS judge; preparation never runs model inference.

The GGUF/llama.cpp backend has its own provenance, separate from Groq opinions.
Only previously unscheduled assignments are exported. No credentials, production
services, downloaded models, training or automatic promotion are involved.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import inspect
import json
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

from pipelines.knowledge import llm_evaluation as evaluation

ROOT=Path(__file__).resolve().parents[2]
SCHEMA='local_gpt_oss_judge_v1'
ORIGIN='LLM_AS_A_JUDGE_GPT_OSS_20B_GGUF_LLAMA_CPP'
CODE=('pipelines/knowledge/local_judge.py','pipelines/knowledge/llm_evaluation.py',
      'pipelines/knowledge/answer_confirmation.py')
MODEL_PROOF=dict(repository='ggml-org/gpt-oss-20b-GGUF',
    revision='41e8a94d15d62070b36cf4553a0250717ecf46b8',filename='gpt-oss-20b-MXFP4.gguf',
    bytes=12109566624,sha256='27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901',
    original_model='openai/gpt-oss-20b',format='GGUF MXFP4; separate backend, not asserted identical to Groq')
LLAMA_COMMIT='074f1f3f730c1d17f34645d62c1859c74bedbdd8'


def read(path): return json.loads(Path(path).read_text(encoding='utf8'))


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024**2),b''):h.update(block)
    return h.hexdigest()


def save(path,value):
    with Path(path).open('x',encoding='utf8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)


def files(root):
    return {p.relative_to(root).as_posix():sha(p) for p in sorted(Path(root).rglob('*'))
        if p.is_file() and '__pycache__' not in p.parts}


def safe_path(root,name):
    path=PurePosixPath(name)
    if (not name or name=='.' or '\\' in name or ':' in name or path.is_absolute()
            or '..' in path.parts or path.as_posix()!=name):raise ValueError('Unsafe package path')
    target=Path(root)/name
    if not target.resolve().is_relative_to(Path(root).resolve()) or target.is_symlink():
        raise ValueError('Package path leaves root')
    return target


def stage_bundle(input_root,root,expected_manifest):
    """Validate ZIP/expanded data before importing any packaged Python code."""
    input_root,root=Path(input_root),Path(root)
    def verify(base):
        if sha(base/'local_judge_manifest.json')!=expected_manifest:raise ValueError('Different judge package')
        manifest=read(base/'local_judge_manifest.json')
        if manifest['schema']!='local_gpt_oss_judge_v1':raise ValueError('Different judge schema')
        for name,expected in manifest['files'].items():
            if sha(safe_path(base,name))!=expected:raise ValueError('Frozen judge file changed: '+name)
        return manifest
    if root.exists():verify(root);return root
    expanded=[p.parent for p in input_root.rglob('local_judge_manifest.json') if sha(p)==expected_manifest]
    archives=list(input_root.rglob('local_judge_input.zip'))
    if len(expanded)>1 or (not expanded and len(archives)>1):raise ValueError('Keep one matching judge dataset')
    if not expanded and not archives:raise FileNotFoundError('Attach local_judge_input.zip or its expanded dataset')
    root.mkdir(parents=True,exist_ok=False)
    if expanded:
        source=expanded[0];manifest=verify(source)
        for name in [*manifest['files'],'local_judge_manifest.json']:
            target=safe_path(root,name);target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(safe_path(source,name),target)
    else:
        with zipfile.ZipFile(archives[0]) as archive:
            entries=archive.infolist()
            if len(entries)!=len({e.filename for e in entries}) or sum(e.file_size for e in entries)>64*1024**2:
                raise ValueError('Duplicate/oversized judge archive')
            for e in entries:
                safe_path(root,e.filename)
                if e.is_dir() or ((e.external_attr>>16)&0o170000)==0o120000:raise ValueError('Directory/symlink in archive')
            seal=archive.read('local_judge_manifest.json')
            if hashlib.sha256(seal).hexdigest()!=expected_manifest:raise ValueError('Different judge package')
            expected=set(json.loads(seal)['files'])|{'local_judge_manifest.json'}
            if {e.filename for e in entries}!=expected:raise ValueError('Unexpected archive files')
            archive.extractall(root)
    verify(root)
    return root


def prepare(parent_plan,output):
    """Group remaining criteria by original question, retaining every source byte."""
    parent_plan,output=Path(parent_plan),Path(output)
    plan=read(parent_plan/'plan.json')
    if (plan['kind']!='answers' or plan['model']!=evaluation.MODEL
            or plan['system_prompt']!=evaluation.SYSTEM):raise ValueError('Different answer rubric')
    for name,key in [('jobs.jsonl','jobs_sha256'),('blocked_jobs.jsonl','blocked_jobs_sha256'),('runner_source.py','runner_sha256')]:
        if sha(parent_plan/name)!=plan[key]:raise ValueError('Changed frozen parent')
    for name,expected in plan['input_hashes'].items():
        if sha(name)!=expected:raise ValueError('Changed parent evidence input')
    blocked=evaluation.rows(parent_plan/'blocked_jobs.jsonl');groups=defaultdict(list)
    original=set();scheduled=set()
    def keys(j):
        return {(j['bindings']['case_id'],j['bindings']['arms'][r['record_id']],c)
            for r in j['payload']['records'] for c in j['criteria']}
    for j in evaluation.rows(parent_plan/'jobs.jsonl'):scheduled.update(keys(j))
    for job in blocked:
        if evaluation.digest(job['payload'])!=job['payload_sha256']:raise ValueError('Parent payload changed')
        if len(job['criteria'])!=1 or len(job['payload']['records'])!=1:raise ValueError('Unexpected blocked job shape')
        if original & keys(job):raise ValueError('Duplicate blocked assignment')
        original.update(keys(job));groups[job['bindings']['case_id']].append(job)
    if original & scheduled or len(original)!=plan['blocked_criterion_ratings']:raise ValueError('Parent coverage mismatch')
    jobs=[]
    for case,parts in groups.items():
        first=parts[0];records={};criteria=defaultdict(list);arms={}
        for part in parts:
            if part['payload']['context']!=first['payload']['context'] or part['payload']['question']!=first['payload']['question']:
                raise ValueError('Cannot group different evidence or questions')
            r=part['payload']['records'][0];rid=r['record_id']
            if rid in records and records[rid]!=r:raise ValueError('Different answer under same ID')
            records[rid]=r;criteria[rid].extend(part['criteria']);arms[rid]=part['bindings']['arms'][rid]
        # A rectangular answer x criterion request; never invent missing assignments.
        by_criteria=defaultdict(list)
        for rid,values in criteria.items():by_criteria[tuple(c for c in evaluation.CONTENT_CRITERIA if c in values)].append(rid)
        for required,rids in by_criteria.items():
            payload=deepcopy(first['payload']);payload.update(records=[records[r] for r in sorted(rids)],required_criteria=list(required))
            binding=deepcopy(first['bindings']);binding.update(arms={r:arms[r] for r in rids},
                original_context_sha256=evaluation.digest(payload['context']),
                original_records_sha256=evaluation.digest(payload['records']))
            jobs.append(evaluation.make_job('answers',payload,required,binding))
    merged=set()
    for j in jobs:
        if merged & keys(j):raise ValueError('Duplicate regrouped assignment')
        merged.update(keys(j))
    if merged!=original:raise ValueError('Assignment coverage changed')
    output.mkdir(parents=True,exist_ok=False);bundle=output/'bundle';bundle.mkdir()
    evaluation.jsonl(bundle/'jobs.jsonl',jobs)
    config=dict(schema=SCHEMA,model=MODEL_PROOF,llama_commit=LLAMA_COMMIT,
        ctx_size=49152,parallel=1,seed=evaluation.SEED,temperature=0,reasoning_effort='low',
        system_prompt=evaluation.SYSTEM,label_origin=ORIGIN,expert_gold=False,
        planned_criterion_ratings=len(merged),questions=len(groups),jobs=len(jobs),
        parent_plan_sha256=sha(parent_plan/'plan.json'),parent_blocked_sha256=sha(parent_plan/'blocked_jobs.jsonl'),
        original_contexts_preserved=True,groq_results_must_remain_separate=True,
        deployment_changes=0,training=False)
    save(bundle/'config.json',config)
    for name in CODE:
        target=bundle/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
    save(bundle/'local_judge_manifest.json',dict(schema=SCHEMA,files=files(bundle),
        source_input_hashes={str(parent_plan/n):sha(parent_plan/n) for n in ('plan.json','blocked_jobs.jsonl','jobs.jsonl')},
        credentials_included=False,prepared_only=True))
    archive=output/'local_judge_input.zip'
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for name in files(bundle):z.write(bundle/name,name)
    setup=('from pathlib import Path\nimport hashlib,json,shutil,zipfile\nfrom pathlib import PurePosixPath\n'
        +inspect.getsource(sha)+'\n'+inspect.getsource(read)+'\n'+inspect.getsource(safe_path)+'\n'
        +inspect.getsource(stage_bundle)+'\nroot=stage_bundle(Path("/kaggle/input"),Path("/kaggle/working/local_judge_bundle"),'
        +repr(sha(bundle/'local_judge_manifest.json'))+')\n'
        +'import os,sys\nos.chdir(root)\nsys.path.insert(0,str(root))\n'
        +'from pipelines.knowledge.local_judge import build_and_run\n')
    run='result=build_and_run(root,Path("/kaggle/working/local_judge_results"))\nprint(result)\n'
    export='from IPython.display import FileLink,display\ndisplay(FileLink("/kaggle/working/local_judge_results.zip"))\n'
    def cell(kind,text):return dict(cell_type=kind,id=evaluation.digest([kind,text])[:12],metadata={},source=text.splitlines(keepends=True),**({'outputs':[],'execution_count':None} if kind=='code' else {}))
    save(output/'local_judge_kaggle.ipynb',dict(nbformat=4,nbformat_minor=5,cells=[cell('markdown',
        '# Long-context GPT-OSS-20B judge\n\nPrivate dataset + Internet + GPU T4 x2. Run separately from BGE. '
        'Downloads a pinned12.1GB GGUF and builds pinned llama.cpp; no API keys or paid endpoint. '
        'Full original evidence, separate GGUF backend. CUDA has not been verified until you run this notebook. '
        'Every attempted response is retained; failures are not sampled again. Results are AI opinions, never expert gold.\n'),
        cell('code',setup),cell('code',run),cell('code',export)],metadata={'kernelspec':{'display_name':'Python3','language':'python','name':'python3'}}))
    (output/'RUN_VI.md').write_text('# Chấm ngữ cảnh dài bằng GPU Kaggle\n\n'
        '1. Upload local_judge_input.zip thành dataset Private. Import local_judge_kaggle.ipynb và Add Input dataset.\n'
        '2. Bật Internet, GPU T4×2; chạy riêng sau notebook BGE để đủ bộ nhớ. Run All. Không cần khóa Groq.\n'
        '3. Notebook tải12,1GB GGUF, build llama.cpp theo commit khóa, kiểmGPU và API, rồi chấm bộ còn lại. '
        'Chưa có thời gian chạy đo thực tế hoặc bảo đảm GPU trước khi bạn chạy.\n'
        '4. Tải local_judge_results.zip. Nếu cell báo lỗi, ZIP chẩn đoán vẫn được tạo khi worker đã bắt đầu; '
        'giữ nguyên lỗi và gửi file/log, không xóa outcome để chấm lại.\n\n'
        f'{len(groups)} câu/{len(merged)} tiêu chí cũ, đầy đủ đáp án và bằng chứng. Không chấm trùng810 mục đang có lịch Groq. '
        'Đây là GPT-OSS-20B bản GGUF/llama.cpp, ghi riêng với backend Groq, không cộng mù điểm giữa hai backend. '
        'Giữ nguyên TCN, nguồn, corpus và cấu hình phục vụ.\n',encoding='utf8')
    save(output/'package_receipt.json',dict(schema=SCHEMA,jobs=len(jobs),questions=len(groups),criteria=len(merged),
        bundle_manifest_sha256=sha(bundle/'local_judge_manifest.json'),archive_sha256=sha(archive),
        notebook_sha256=sha(output/'local_judge_kaggle.ipynb'),model=MODEL_PROOF,
        gpu_executed=False,source_sha256=sha(Path(__file__))))
    save(output/'artifact_manifest.json',dict(schema=SCHEMA,prepared_only=True,
        inputs={str(parent_plan/n):sha(parent_plan/n) for n in ('plan.json','jobs.jsonl','blocked_jobs.jsonl')},
        files={p.name:sha(p) for p in output.iterdir() if p.is_file()},source_sha256=sha(Path(__file__))))
    return read(output/'package_receipt.json')


def api(path,payload=None,timeout=180):
    request=urllib.request.Request('http://127.0.0.1:8099'+path,
        data=evaluation.packed(payload).encode() if payload is not None else None,
        headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=timeout) as response:return json.load(response)


def validate_return(job,raw):
    if raw.get('model')!='research-gpt-oss-20b-gguf':raise ValueError('Unexpected local model alias')
    if raw['choices'][0]['finish_reason']!='stop':raise ValueError('Incomplete model output')
    opinion=json.loads(raw['choices'][0]['message']['content'])
    return evaluation.validate_criterion_opinion(opinion,job)


def job_request(job,config):
    expected=[(r['record_id'],c) for r in job['payload']['records'] for c in job['criteria']]
    return dict(model='research-gpt-oss-20b-gguf',temperature=0,seed=config['seed'],
        max_tokens=min(8192,1024+220*len(expected)),reasoning_effort='low',stream=False,
        messages=[dict(role='system',content=config['system_prompt']),
            dict(role='user',content=evaluation.packed(evaluation.factor_strings(job['payload'])))],
        response_format=dict(type='json_schema',json_schema=dict(name='answer_evaluation',strict=True,
            schema=evaluation.response_schema(expected,'answers'))))


def run_jobs(bundle,output,call=api,*,stop_after_consecutive_failures=3):
    """Finite local-only schedule. A failed response remains failed, not retried."""
    if type(stop_after_consecutive_failures) is not int or stop_after_consecutive_failures<0:
        raise ValueError('Failure stop count must be a nonnegative integer; zero finishes the finite schedule')
    bundle,output=Path(bundle),Path(output);config=read(bundle/'config.json')
    jobs=evaluation.rows(bundle/'jobs.jsonl');results=[]
    for job in jobs:
        target=output/(job['job_id']+'.json');marker=target.with_suffix('.attempt')
        if target.exists():
            prior=read(target)
            if prior['payload_sha256']!=job['payload_sha256']:raise ValueError('Changed resumed job')
            results.append(prior);continue
        if marker.exists():raise ValueError('Unresolved local attempt; reconcile before resuming')
        request=job_request(job,config);budget=request['max_tokens']
        template=call('/apply-template',dict(messages=request['messages']))['prompt']
        prompt_tokens=len(call('/tokenize',dict(content=template,add_special=True))['tokens'])
        if prompt_tokens+budget+512>config['ctx_size']:raise ValueError('Full prompt cannot fit; never truncate evidence')
        save(marker,dict(request_sha256=evaluation.digest(request),payload_sha256=job['payload_sha256'],
            prompt_tokens_preflight=prompt_tokens,request=request))
        raw=None;started=time.monotonic()
        try:
            raw=call('/v1/chat/completions',request,timeout=1800)
            opinion,invalid=validate_return(job,raw)
            result=dict(status='JUDGED' if not invalid else ('PARTIALLY_JUDGED' if opinion['judgments'] else 'FAILED'),opinion=opinion,invalid_criteria=invalid)
        except Exception as error:
            result=dict(status='FAILED',error_type=type(error).__name__,reason=str(error)[:1200])
        result.update(job_id=job['job_id'],payload_sha256=job['payload_sha256'],request_sha256=evaluation.digest(request),
            raw_response=raw,elapsed_seconds=time.monotonic()-started,label_origin=ORIGIN,expert_gold=False)
        save(target,result);results.append(result)
        print(evaluation.packed(dict(done=len(results),planned=len(jobs),status=result['status'])),flush=True)
        if (stop_after_consecutive_failures and len(results)>=stop_after_consecutive_failures
                and all(r['status']=='FAILED' for r in results[-stop_after_consecutive_failures:])):break
    return summarize(bundle,output,results)


def summarize(bundle,output,results):
    config=read(Path(bundle)/'config.json');jobs={j['job_id']:j for j in evaluation.rows(Path(bundle)/'jobs.jsonl')}
    graded=[]
    for result in results:
        job=jobs[result['job_id']]
        if result['payload_sha256']!=job['payload_sha256']:raise ValueError('Returned payload changed')
        if result['status'] not in {'JUDGED','PARTIALLY_JUDGED'}:continue
        validated,invalid=validate_return(job,result['raw_response'])
        if validated!=result['opinion'] or invalid!=result['invalid_criteria']:raise ValueError('Returned validation changed')
        for row in validated['judgments']:
            graded.append(dict(case_id=job['bindings']['case_id'],arm=job['bindings']['arms'][row['record_id']],
                **row,label_origin=ORIGIN,expert_gold=False))
    evaluation.jsonl(Path(output)/'judgments.jsonl',graded)
    metrics=[]
    for arm,criterion in sorted({(r['arm'],r['criterion']) for r in graded}):
        selected=[r for r in graded if r['arm']==arm and r['criterion']==criterion]
        numeric=[r['score'] for r in selected if r['score'] is not None]
        metrics.append(dict(arm=arm,criterion=criterion,opinions=len(selected),numeric_scores=len(numeric),
            mean_ordinal_score=sum(numeric)/len(numeric) if numeric else None,label_origin=ORIGIN))
    evaluation.table(Path(output)/'content_metrics.csv',metrics,
        ['arm','criterion','opinions','numeric_scores','mean_ordinal_score','label_origin'])
    indexed={(r['case_id'],r['arm'],r['criterion']):r for r in graded}
    pairs=[]
    for case in sorted({j['bindings']['case_id'] for j in jobs.values()}):
        for criterion in evaluation.CONTENT_CRITERIA:
            a=indexed.get((case,'gemini_base',criterion));b=indexed.get((case,'gemini_candidate',criterion))
            included=a is not None and b is not None and a['score'] is not None and b['score'] is not None
            pairs.append(dict(case_id=case,criterion=criterion,included=included,
                base_score=a['score'] if a else None,candidate_score=b['score'] if b else None,
                candidate_minus_base=b['score']-a['score'] if included else None,
                exclusion_reason=None if included else 'MISSING_OR_NULL_LOCAL_OPINION_NO_CROSS_BACKEND_FILL'))
    evaluation.table(Path(output)/'content_pairs.csv',pairs,list(pairs[0]) if pairs else ['case_id','criterion','included'])
    summary=dict(planned_jobs=len(jobs),attempted_jobs=len(results),planned_criteria=config['planned_criterion_ratings'],
        valid_criterion_opinions=len(graded),numeric_scores=sum(r['score'] is not None for r in graded),
        null_opinions=sum(r['score'] is None for r in graded),failed_jobs=sum(r['status']=='FAILED' for r in results),
        complete=len(graded)==config['planned_criterion_ratings'],label_origin=ORIGIN,expert_gold=False,
        comparison='Separate GGUF backend; not pooled with Groq ordinal means',automatic_promotion=False)
    save(Path(output)/'summary.json',summary)
    return summary


def import_results(bundle,archive,output):
    """Verify returned model/input/request/opinion bindings before reporting."""
    bundle,archive,output=Path(bundle),Path(archive),Path(output)
    manifest=read(bundle/'local_judge_manifest.json');config=read(bundle/'config.json')
    for name,expected in manifest['files'].items():
        if sha(safe_path(bundle,name))!=expected:raise ValueError('Original local bundle changed')
    output.mkdir(parents=True,exist_ok=False);returned=output/'returned';returned.mkdir()
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist()
        if len(entries)!=len({e.filename for e in entries}) or len(entries)>1000 or sum(e.file_size for e in entries)>256*1024**2:
            raise ValueError('Duplicate/oversized local result archive')
        for item in entries:
            target=safe_path(returned,item.filename)
            if item.is_dir() or ((item.external_attr>>16)&0o170000)==0o120000:raise ValueError('Directory/symlink in results')
            target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst)
    seal=read(returned/'result_manifest.json')
    if seal['schema']!=SCHEMA or seal['bundle_manifest_sha256']!=sha(bundle/'local_judge_manifest.json'):
        raise ValueError('Different returned local experiment')
    if set(files(returned))!=set(seal['files'])|{'result_manifest.json'}:raise ValueError('Unexpected result files')
    for name,expected in seal['files'].items():
        if sha(safe_path(returned,name))!=expected:raise ValueError('Returned file changed')
    env=read(returned/'execution_environment.json')
    if (env['llama_commit']!=config['llama_commit'] or env['model_sha256']!=config['model']['sha256']
            or env['bundle_manifest_sha256']!=sha(bundle/'local_judge_manifest.json') or len(env['binary_sha256'])!=64):
        raise ValueError('Returned model/environment does not match')
    offload=read(returned/'gpu_offload.json')
    if not offload.get('all_layers_on_gpu') or offload.get('layers',0)<1:
        raise ValueError('No recorded full GPU offload')
    results=[]
    for job in evaluation.rows(bundle/'jobs.jsonl'):
        path=returned/(job['job_id']+'.json');attempt=path.with_suffix('.attempt')
        if not path.exists():
            if attempt.exists():raise ValueError('Interrupted attempt requires reconciliation; do not silently resample')
            continue
        result=read(path);request=job_request(job,config);marker=read(attempt)
        if (marker['request']!=request or marker['request_sha256']!=evaluation.digest(request)
                or marker['payload_sha256']!=job['payload_sha256']
                or marker['prompt_tokens_preflight']+request['max_tokens']+512>config['ctx_size']
                or result['request_sha256']!=evaluation.digest(request)
                or result['label_origin']!=ORIGIN or result['expert_gold']):
            raise ValueError('Returned request, evidence or provenance changed')
        results.append(result)
    analysis=output/'analysis';analysis.mkdir();summary=summarize(bundle,analysis,results)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(6.7,4))
    ax.bar(['Valid numeric','Valid null','Still unscored'],[summary['numeric_scores'],summary['null_opinions'],
        summary['planned_criteria']-summary['valid_criterion_opinions']],color=['#666666','#aaaaaa','#dddddd'])
    ax.set(ylabel='Criterion opinions, not expert accuracy',title='GPT-OSS-20B GGUF | frozen long-context cohort')
    fig.tight_layout();fig.savefig(analysis/'opinion_completeness.png',dpi=300);plt.close(fig)
    save(output/'import_receipt.json',dict(archive_sha256=sha(archive),bundle_manifest_sha256=sha(bundle/'local_judge_manifest.json'),
        result=summary,actual_gpu_computation_independently_attested=False,production_changes=0,
        scope='Hashes, schema, source/request binding and recorded environment; not expert correctness or hardware attestation'))
    save(output/'artifact_manifest.json',dict(inputs={str(bundle/'local_judge_manifest.json'):sha(bundle/'local_judge_manifest.json'),
        str(archive):sha(archive)},files=files(output),source_sha256=sha(Path(__file__)),seed=config['seed']))
    return summary


def driver_from_maps(text):
    """Resolve the real loaded Linux driver; never choose a toolkit stub."""
    paths=set()
    for line in text.splitlines():
        fields=line.split(maxsplit=5)
        if len(fields)!=6:continue
        name=fields[-1]
        if 'libcuda.so' not in Path(name).name or not Path(name).is_absolute() or name.endswith(' (deleted)'):
            continue
        path=Path(name).resolve()
        if path.is_file() and 'stubs' not in path.parts:paths.add(path)
    if len(paths)!=1:
        raise RuntimeError('Cannot identify exactly one real loaded CUDA driver; no stub/CPU fallback')
    return paths.pop()


def cuda_driver_library():
    """Find the runtime driver even when only versioned libcuda.so.1 is installed."""
    import ctypes
    driver=ctypes.CDLL('libcuda.so.1')
    driver.cuInit.argtypes=[ctypes.c_uint];driver.cuInit.restype=ctypes.c_int
    status=driver.cuInit(0)
    if status!=0:raise RuntimeError(f'CUDA driver initialization failed: {status}')
    return driver_from_maps(Path('/proc/self/maps').read_text(encoding='utf8'))


def cuda_configure_args(source,build,architectures,driver):
    driver=Path(driver).resolve()
    if not driver.is_file() or 'stubs' in driver.parts:
        raise ValueError('Real existing CUDA driver library required')
    if not re.fullmatch(r'\d+[a-z]?(;\d+[a-z]?)*',architectures):
        raise ValueError('Invalid measured CUDA architectures')
    return ['cmake','-S',str(source),'-B',str(build),'-DGGML_CUDA=ON','-DGGML_NATIVE=OFF',
        '-DLLAMA_CURL=OFF','-DLLAMA_BUILD_TESTS=OFF','-DCMAKE_BUILD_TYPE=Release',
        '-DCMAKE_CUDA_ARCHITECTURES='+architectures,
        '-DCUDA_cuda_driver_LIBRARY:FILEPATH='+str(driver)]


def run_build_command(args,log):
    log.write('COMMAND '+json.dumps(args)+'\n');log.flush()
    try:
        subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True)
    except subprocess.CalledProcessError:
        log.flush()
        print('Build failed. Full log: '+str(log.name),flush=True)
        print(Path(log.name).read_text(encoding='utf8',errors='replace')[-18000:],flush=True)
        raise


def build_and_run(bundle,output):
    bundle,output=Path(bundle),Path(output);config=read(bundle/'config.json')
    manifest=read(bundle/'local_judge_manifest.json')
    for name,expected in manifest['files'].items():
        if sha(safe_path(bundle,name))!=expected:raise ValueError('Frozen local worker changed')
    if platform.system()!='Linux':raise RuntimeError('Run this GPU worker in Kaggle Linux')
    output.mkdir(parents=True,exist_ok=False);server=None;server_log=None
    work=output.parent/'local_judge_work';work.mkdir(exist_ok=True)
    try:
        gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,memory.free,compute_cap','--format=csv,noheader,nounits'],text=True)
        devices=[line.split(',') for line in gpu.strip().splitlines()]
        if len(devices)<2 or sum(int(r[2].strip()) for r in devices)<28000:raise RuntimeError('Enable T4x2, leave >=28000MiB free; no CPU fallback')
        cuda_driver=cuda_driver_library()
        source=work/'llama.cpp'
        with (output/'build.log').open('x',encoding='utf8') as log:
            def command(args):run_build_command(args,log)
            if not source.exists():
                command(['git','init',str(source)])
                command(['git','-C',str(source),'remote','add','origin','https://github.com/ggml-org/llama.cpp.git'])
                command(['git','-C',str(source),'fetch','--depth','1','origin',config['llama_commit']])
                command(['git','-C',str(source),'checkout','--detach','FETCH_HEAD'])
            actual=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
            if actual!=config['llama_commit']:raise ValueError('Different llama.cpp commit')
            architectures=';'.join(sorted({r[3].strip().replace('.','') for r in devices}))
            command(cuda_configure_args(source,work/'build',architectures,cuda_driver))
            command(['cmake','--build',str(work/'build'),'--config','Release','-j','2','--target','llama-server'])
        proof=config['model'];model=work/proof['filename']
        if not model.exists():
            print('Downloading pinned GGUF (12.1GB); no provider key required',flush=True)
            url=f"https://huggingface.co/{proof['repository']}/resolve/{proof['revision']}/{proof['filename']}"
            with urllib.request.urlopen(url,timeout=120) as src,model.with_suffix('.partial').open('xb') as dest:shutil.copyfileobj(src,dest,8*1024**2)
            model.with_suffix('.partial').rename(model)
        if model.stat().st_size!=proof['bytes'] or sha(model)!=proof['sha256']:raise ValueError('GGUF checksum differs')
        binary=work/'build/bin/llama-server'
        backend_devices=subprocess.check_output([str(binary),'--list-devices'],text=True,stderr=subprocess.STDOUT)
        if len(re.findall(r'CUDA\d+\s*:',backend_devices))<2:raise RuntimeError('llama.cpp did not expose two CUDA devices')
        args=[str(binary),'-m',str(model),'--host','127.0.0.1','--port','8099','--alias','research-gpt-oss-20b-gguf',
            '--ctx-size',str(config['ctx_size']),'--parallel','1','--n-gpu-layers','99','--split-mode','layer',
            '--tensor-split',','.join('1' for _ in devices),'--flash-attn','on','--batch-size','512','--ubatch-size','128',
            '--jinja','--reasoning-effort','low','--no-context-shift','--seed',str(config['seed']),
            '--verbosity','5','--log-colors','off']
        save(output/'execution_environment.json',dict(python=sys.version,platform=platform.platform(),gpu_inventory=gpu,backend_devices=backend_devices,
            cuda_driver_library=str(cuda_driver),
            llama_commit=actual,binary_sha256=sha(binary),model_sha256=sha(model),server_command=args,
            bundle_manifest_sha256=sha(bundle/'local_judge_manifest.json'),scope='Worker receipts, not hardware attestation or expert accuracy'))
        server_log=(output/'server.log').open('x',encoding='utf8')
        server=subprocess.Popen(args,stdout=server_log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+600
        while time.monotonic()<deadline:
            if server.poll() is not None:raise RuntimeError('Server exited; inspect server.log')
            try:
                if api('/health',timeout=5).get('status')=='ok':break
            except Exception:pass
            time.sleep(2)
        else:raise RuntimeError('Server startup timed out')
        server_log.flush()
        loading=(output/'server.log').read_text(encoding='utf8',errors='replace')
        offload=re.search(r'offloaded\s+(\d+)/(\d+)\s+layers\s+to\s+GPU',loading)
        if not offload or int(offload[1])!=int(offload[2]) or int(offload[1])<1:
            raise RuntimeError('Full GPU offload not proved in server.log; no bulk CPU inference')
        save(output/'gpu_offload.json',dict(layers=int(offload[1]),total_layers=int(offload[2]),all_layers_on_gpu=True,
            scope='Runtime log assertion, not independent hardware attestation'))
        # This validates software formatting only; it is not a semantic judge calibration.
        smoke=api('/v1/chat/completions',dict(model='research-gpt-oss-20b-gguf',temperature=0,max_tokens=1024,reasoning_effort='low',
            messages=[dict(role='user',content='Return exactly a JSON object with key ready and boolean true.')],
            response_format=dict(type='json_object')),timeout=120)
        if json.loads(smoke['choices'][0]['message']['content'])!={'ready':True}:raise ValueError('JSON smoke failed')
        save(output/'software_smoke.json',dict(response=smoke,semantic_calibration=False))
        return run_jobs(bundle,output)
    except Exception as error:
        save(output/'failure.json',dict(status='INCOMPLETE',error_type=type(error).__name__,reason=str(error)[:1600]))
        raise
    finally:
        if server is not None:
            server.terminate()
            try:server.wait(timeout=30)
            except subprocess.TimeoutExpired:server.kill();server.wait()
        if server_log is not None:server_log.close()
        save(output/'result_manifest.json',dict(schema=SCHEMA,bundle_manifest_sha256=sha(bundle/'local_judge_manifest.json'),files=files(output)))
        archive=output.with_suffix('.zip')
        with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(output.iterdir()):
                if p.is_file():z.write(p,p.name)
        print('Results/diagnostics archive: '+str(archive),flush=True)


def main():
    parser=argparse.ArgumentParser(__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--parent-plan',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('import');p.add_argument('--bundle',type=Path,required=True);p.add_argument('--archive',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=prepare(args.parent_plan,args.output) if args.command=='prepare' else import_results(args.bundle,args.archive,args.output)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()

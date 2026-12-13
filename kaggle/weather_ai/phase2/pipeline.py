"""Kaggle handoff, safe archives, checkpoint orchestration and result import.

Local commands only copy/hash/validate files or smoke saved weights. Numerical
experiments and scientific rendering are guarded by the Kaggle runtime check.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tempfile
import traceback
import subprocess
import zipfile

DATASET='era5_surface_6h_v1_20261121'
DATA_HASH='7a6a0d3665bea211d0a7ea0d784153a7d1da9df64b6a79580a0c567f338f68ad'
HERE=Path(__file__).resolve().parent
ROOT=next((p for p in HERE.parents if (p/'AGENTS.md').is_file()),Path.cwd())
MAX_BYTES=20*1024**3


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(4*1024*1024),b''): h.update(block)
    return h.hexdigest()


def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path,data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def stamp(): return datetime.now(timezone.utc).isoformat()


def safe_name(name):
    if not isinstance(name,str) or '\\' in name or ':' in name or '\x00' in name:
        raise ValueError('Unsafe archive/manifest path')
    p=PurePosixPath(name)
    if p.is_absolute() or not p.parts or any(x in ('','..','.') for x in name.split('/')):
        raise ValueError('Unsafe archive/manifest path')
    if any(x.endswith(('.', ' ')) or x.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]} for x in p.parts):
        raise ValueError('Unsafe Windows archive name')
    return p.as_posix()


def files(root,exclude=()):
    result={}; folded=set()
    for p in sorted(Path(root).rglob('*')):
        if p.is_symlink(): raise ValueError('Symlinks forbidden')
        if not p.is_file(): continue
        name=p.relative_to(root).as_posix()
        if '__pycache__' in p.parts or p.suffix=='.pyc': continue
        safe_name(name)
        if name in exclude: continue
        if name.casefold() in folded: raise ValueError('Case-colliding paths')
        folded.add(name.casefold())
        result[name]=dict(bytes=p.stat().st_size,sha256=sha(p))
    return result


def check_files(root,expected,manifest_name):
    names={safe_name(n) for n in expected}
    actual=files(root,exclude=(manifest_name,))
    if set(actual)!=names: raise ValueError('Missing or unmanifested artifacts')
    for n,info in expected.items():
        if actual[n]!=info: raise ValueError(f'Checksum/size mismatch: {n}')


def extract_safe(archive,dest):
    """Preflight every entry before creating any payload; no extractall."""
    dest=Path(dest).resolve()
    with zipfile.ZipFile(archive) as z:
        entries=[]; seen=set(); size=0
        for item in z.infolist():
            name=safe_name(item.orig_filename.rstrip('/'))
            mode=item.external_attr>>16
            if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR)):
                raise ValueError('Archive links/special files forbidden')
            if name.casefold() in seen: raise ValueError('Duplicate/case-colliding ZIP entry')
            seen.add(name.casefold()); size+=item.file_size
            if size>MAX_BYTES or item.file_size>MAX_BYTES or (item.file_size>1024**2 and item.file_size/max(1,item.compress_size)>1000):
                raise ValueError('Archive resource limit exceeded')
            target=(dest/name).resolve()
            if not target.is_relative_to(dest): raise ValueError('Path traversal')
            entries.append((item,target))
        for item,target in entries:
            if item.is_dir(): target.mkdir(parents=True,exist_ok=True); continue
            target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as source,target.open('xb') as output: shutil.copyfileobj(source,output,1024**2)


def archive(root,target):
    target=Path(target)
    if target.exists(): raise FileExistsError(target)
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4,allowZip64=True) as z:
        for name in files(root): z.write(Path(root)/name,name)
    return dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target))


def context_paths(root):
    paths=['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
           'reports/weather_ai/data_readiness_audit.md','reports/weather_ai/data_inventory.csv',
           'reports/weather_ai/variable_coverage.csv','reports/weather_ai/model_feasibility.md','reports/weather_ai/research_plan.md']
    p1=root/f'reports/weather_ai/phase1/{DATASET}'
    paths += [p.relative_to(root).as_posix() for p in p1.glob('*') if p.suffix in ('.md','.json','.csv')]
    for report in (root/'reports/weather_ai/phase0/research_reporting_v2_20261122',p1/'research_reporting_v2_20261122'):
        paths += [p.relative_to(root).as_posix() for p in report.rglob('*') if p.is_file() and p.suffix in ('.md','.json','.csv','.png','.py','.txt')]
    return sorted(set(paths))


def prepare(root=ROOT,output=None):
    root=Path(root).resolve(); output=Path(output or root/'.runtime/weather_ai_kaggle/phase2_upload_v5_20261122').resolve()
    if not output.is_relative_to(root): raise ValueError('Package output must be inside workspace')
    if output.exists(): raise FileExistsError('Use a fresh package directory')
    dataset=root/f'data/weather/research/era5_state/{DATASET}'
    if sha(dataset/'manifest.json')!=DATA_HASH: raise ValueError('Phase1 manifest differs from locked dataset')
    original=read(dataset/'manifest.json')
    for n,info in original['files'].items():
        if sha(dataset/safe_name(n))!=info['sha256']: raise ValueError(f'Canonical checksum: {n}')
    output.mkdir(parents=True)
    payload=output/'payload'; payload.mkdir()
    sources=['pipelines/weather/era5_state_dataset.py','pipelines/weather/research_reporting.py',
             'training/weather_ai_baseline/experiment.py','training/weather_ai_baseline/evaluation.py',
             'tests/test_era5_state_dataset.py','tests/test_weather_research_reporting.py','tests/test_weather_ai_phase2.py',
             'tests/test_weather_ai_kaggle.py',
             *[p.relative_to(root).as_posix() for p in (root/'kaggle/weather_ai/phase2').glob('*') if p.suffix in ('.py','.txt','.md','.ipynb') or p.name=='config.json']]
    paths=[f'data/weather/research/era5_state/{DATASET}/{n}' for n in [*original['files'],'manifest.json']]+sources+context_paths(root)
    for name in sorted(set(paths)):
        src=root/name; dst=payload/name; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
    manifest=dict(status='PREPARED_FOR_KAGGLE',created_at=stamp(),dataset_version=DATASET,
                  dataset_manifest_sha256=DATA_HASH,files=files(payload),no_raw_weather_files=True,
                  numerical_experiment_status='NOT_AVAILABLE; Kaggle has not executed',
                  source_values='Canonical arrays copied byte-for-byte; no reconstruction or normalization applied')
    write(payload/'dataset_upload_manifest.json',manifest)
    zipped=archive(payload,output/'weather_ai_phase2_input.zip')
    manifest['archive']=zipped
    write(output/'dataset_upload_manifest.json',manifest)
    write(root/'kaggle/weather_ai/phase2/dataset_upload_manifest.json',manifest)
    shutil.copy2(root/'kaggle/weather_ai/phase2/weather_ai_phase2.ipynb',output/'weather_ai_phase2.ipynb')
    verified=verify_dataset(payload)
    write(output/'packaging_verification.json',verified)
    return dict(status='PREPARED_FOR_KAGGLE',archive=zipped,verification=verified)


def verify_dataset(payload,allow_generated=False):
    import numpy as np
    import pandas as pd
    p=Path(payload); manifest=read(p/'dataset_upload_manifest.json')
    if manifest['dataset_version']!=DATASET or manifest['dataset_manifest_sha256']!=DATA_HASH:
        raise ValueError('Dataset version/hash mismatch')
    if allow_generated:
        for name,info in manifest['files'].items():
            source=p/safe_name(name)
            if source.is_symlink() or source.stat().st_size!=info['bytes'] or sha(source)!=info['sha256']:
                raise ValueError(f'Workspace input checksum mismatch: {name}')
    else: check_files(p,manifest['files'],'dataset_upload_manifest.json')
    d=p/f'data/weather/research/era5_state/{DATASET}'
    if sha(d/'manifest.json')!=DATA_HASH: raise ValueError('Nested manifest mismatch')
    for name,info in read(d/'manifest.json')['files'].items():
        if sha(d/safe_name(name))!=info['sha256']: raise ValueError('Canonical payload mismatch')
    s=read(d/'schema.json'); w=pd.read_parquet(d/'windows.parquet'); t=np.load(d/'valid_hour.npy',allow_pickle=False)
    x=np.load(d/'states.npy',mmap_mode='r',allow_pickle=False); q=np.load(d/'qc.npy',mmap_mode='r',allow_pickle=False)
    if list(x.shape)!=s['shape'] or q.shape!=x.shape or len(t)!=len(x): raise ValueError('Canonical shape mismatch')
    if not np.all(np.diff(t)==6) or w.sample_id.duplicated().any(): raise ValueError('Timeline/identity mismatch')
    if set(zip(w.L,w.H,w.split))!={(l,h,s) for l in (4,8,28) for h in (1,4,12,28,60) for s in ('train','validation','test')}:
        raise ValueError('Missing L/H/split configuration')
    if not np.array_equal(t[w.origin_index],w.origin_hour) or not np.array_equal(t[w.y_end_index],w.origin_hour+w.H*6):
        raise ValueError('Window identity mismatch')
    # Only boundary samples per configuration, never local full evaluation.
    for _,g in w.groupby(['L','H','split']):
        for row in g.iloc[[0,-1]].itertuples():
            a=x[row.x_start_index:row.y_end_index+1]; mask=q[row.x_start_index:row.y_end_index+1]
            if not np.isfinite(a).all() or np.any(mask): raise ValueError('Invalid boundary window')
    return dict(status='VERIFIED',scope='copy/checksums/schema/config identities and boundary windows; no fitting/evaluation',
                files_verified=len(manifest['files']),configuration_count=45,window_rows=len(w),
                complete_states=int((q==0).all(axis=(1,2,3)).sum()),dataset_version=DATASET)


def install(input_path,working,verify=True):
    """Called by notebook. Read /kaggle/input, write /kaggle/working only."""
    working=Path(working).resolve()
    if not working.is_relative_to(Path('/kaggle/working')): raise ValueError('Kaggle working path required')
    if working.exists():
        source=Path(input_path)
        if source.is_file():
            with zipfile.ZipFile(source) as zipped: incoming=zipped.read('dataset_upload_manifest.json')
        else: incoming=(source/'dataset_upload_manifest.json').read_bytes()
        if hashlib.sha256(incoming).hexdigest()!=sha(working/'dataset_upload_manifest.json'):
            raise ValueError('Workspace belongs to another input package; start a fresh Kaggle session/workspace')
        if verify: verify_dataset(working,allow_generated=True)
        else:
            for name,info in read(working/'dataset_upload_manifest.json')['files'].items():
                source=working/safe_name(name)
                if source.is_symlink() or source.stat().st_size!=info['bytes'] or sha(source)!=info['sha256']:
                    raise ValueError(f'Workspace input checksum mismatch: {name}')
        return working
    working.mkdir(parents=True)
    path=Path(input_path)
    if path.is_file(): extract_safe(path,working)
    else: shutil.copytree(path,working,dirs_exist_ok=True)
    if verify: verify_dataset(working)
    else: check_files(working,read(working/'dataset_upload_manifest.json')['files'],'dataset_upload_manifest.json')
    return working


def worker_environment(working,base=None):
    """Headless child environment; never change the notebook kernel backend.

    -I ignores Python environment switches, but MPLBACKEND still propagates.
    Override it before any child interpreter imports LightGBM/Matplotlib.
    """
    env=dict(os.environ if base is None else base)
    env.pop('PYTHONPATH',None); env.pop('PYTHONHOME',None)
    env['PYTHONNOUSERSITE']='1'
    env['MPLBACKEND']='Agg'
    env['MPLCONFIGDIR']=str(Path(working).resolve()/'matplotlib')
    env['OMP_NUM_THREADS']='4'
    return env


def prepare_runtime(requirements,working,allow_install=True):
    """Stdlib bootstrap: isolate binary packages from the notebook kernel.

    venv without ensurepip works on distro Python installs missing ensurepip;
    the kernel's pip --python manages this environment without mutating it.
    """
    import venv
    if not (Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE')):
        raise RuntimeError('Kaggle execution required for dependency installation')
    if not ((3,10)<=sys.version_info[:2]<(3,14)):
        raise RuntimeError('Prepared runtime supports CPython 3.10-3.13; do not build untested source packages')
    working=Path(working).resolve()
    if not working.is_relative_to(Path('/kaggle/working')): raise ValueError('Kaggle working path required')
    working.mkdir(parents=True,exist_ok=True)
    req=working/'requirements_selected.txt'; req.write_text(requirements,encoding='utf-8')
    envroot=working/'venv'; python=envroot/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    lock=working/'runtime_ready.json'
    expected=dict(requirements_sha256=sha(req),python_minor=list(sys.version_info[:2]),isolation='venv; system_site_packages=false')
    env=worker_environment(working)
    def logged(command,name):
        with (working/name).open('w',encoding='utf-8') as stream:
            stream.write(json.dumps(command)+'\n'); stream.flush()
            result=subprocess.run(command,env=env,stdout=stream,stderr=subprocess.STDOUT,text=True)
        output=(working/name).read_text(encoding='utf-8',errors='replace')
        if result.returncode or (name=='dependency_imports.json.log' and 'Error in sitecustomize' in output):
            tail=output[-12000:]
            raise RuntimeError(f'Runtime setup failed; {working/name}\n{tail}')
    if not lock.exists():
        if not allow_install: raise RuntimeError('No isolated runtime yet; enable INSTALL_DEPENDENCIES and Kaggle Internet')
        venv.EnvBuilder(with_pip=False,system_site_packages=False).create(envroot)
        logged([sys.executable,'-m','pip','--python',str(python),'install','--only-binary=:all:',
                '--report',str(working/'installation_report.json'),'-r',str(req)],'dependency_install.log')
    elif read(lock)!=expected:
        raise ValueError('Runtime lock differs; restart Kaggle session before using a new package/profile')
    logged([sys.executable,'-m','pip','--python',str(python),'check'],'dependency_check.log')
    # Fresh interpreter catches ABI/shared-library errors before the first fit.
    probe="import sys,json,importlib.metadata as m; import numpy,pandas,pyarrow,lightgbm,matplotlib,scipy,psutil,eccodes,wrapt; assert matplotlib.get_backend().lower()=='agg',matplotlib.get_backend(); print(json.dumps({'python':sys.version,'executable':sys.executable,'prefix':sys.prefix,'base_prefix':sys.base_prefix,'matplotlib_backend':matplotlib.get_backend(),'packages':dict(sorted((d.metadata['Name'],d.version) for d in m.distributions() if d.metadata['Name']))},indent=2))"
    logged([str(python),'-I','-c',probe],'dependency_imports.json.log')
    write(lock,expected)
    return python


def capture_runtime_logs(out):
    runtime=Path(os.environ.get('WEATHER_AI_RUNTIME_DIR','/kaggle/working/weather_ai_runtime_v5'))
    if not runtime.is_dir(): return
    dest=Path(out)/'sources/runtime_setup'; dest.mkdir(parents=True,exist_ok=True)
    for name in ('requirements_selected.txt','runtime_ready.json','dependency_install.log','dependency_check.log',
                 'dependency_imports.json.log','installation_report.json'):
        if (runtime/name).is_file(): shutil.copy2(runtime/name,dest/name)


def checkpoint(out,target):
    write(out/'checkpoint_manifest.json',dict(experiment_id=out.name,status='KAGGLE_EXPERIMENT_RUNNING',
          files=files(out,exclude=('checkpoint_manifest.json',)),created_at=stamp()))
    return archive(out,target)


def restore_checkpoint(path,out):
    if out.exists(): raise FileExistsError('Checkpoint destination exists')
    out.mkdir(parents=True)
    if Path(path).is_file(): extract_safe(path,out)
    else: shutil.copytree(path,out,dirs_exist_ok=True)
    m=read(out/'checkpoint_manifest.json')
    check_files(out,m['files'],'checkpoint_manifest.json')
    if m['experiment_id']!=out.name: raise ValueError('Checkpoint experiment ID differs')


def run(workspace,experiment_id,stage='all',max_new_heads=None,checkpoint_path=None):
    from training.weather_ai_baseline import experiment as e
    e.require_kaggle()
    root=Path(workspace); out=root/'reports/weather_ai/phase2'/experiment_id
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,90}',experiment_id): raise ValueError('Invalid experiment ID')
    if max_new_heads is not None and (not isinstance(max_new_heads,int) or max_new_heads<1): raise ValueError('Invalid new-head budget')
    if stage not in ('all','train','evaluate','package'): raise ValueError('Invalid run stage')
    if checkpoint_path and not out.exists(): restore_checkpoint(checkpoint_path,out)
    if out.exists() and (out/'completion.json').exists(): raise FileExistsError('Completed experiment; use a new ID')
    free=shutil.disk_usage('/kaggle/working').free
    import psutil
    if free<8*1024**3 or psutil.virtual_memory().available<3*1024**3:
        raise RuntimeError('Need at least 8 GiB disk and 3 GiB available RAM; no silent target/horizon reduction')
    e.MAX_NEW_HEADS=max_new_heads; e.NEW_HEADS=0
    try:
        if stage in ('all','train'): e.train(root,experiment_id)
        capture_runtime_logs(out)
        if stage in ('all','evaluate'):
            from training.weather_ai_baseline.evaluation import evaluate
            evaluate(out,root)
        if stage in ('all','package'): return finalize(out,root)
        return dict(status='KAGGLE_EXPERIMENT_RUNNING',checkpoint=checkpoint(out,Path('/kaggle/working')/f'{experiment_id}_{stage}_checkpoint.zip'))
    except e.CheckpointPause as exc:
        capture_runtime_logs(out)
        write(out/'planned_pause.json',dict(status='KAGGLE_EXPERIMENT_RUNNING',reason=str(exc),new_heads=e.NEW_HEADS,at=stamp()))
        return dict(status='KAGGLE_EXPERIMENT_RUNNING',checkpoint=checkpoint(out,Path('/kaggle/working')/f'{experiment_id}_checkpoint.zip'))
    except BaseException as exc:
        if out.exists():
            write(out/'failed_kaggle_stage.json',dict(status='FAILED',stage=stage,at=stamp(),exception=str(exc),traceback=traceback.format_exc()))
        raise


def export_models(out,root):
    import numpy as np
    import pandas as pd
    from training.weather_ai_baseline.experiment import CHANNELS,UNITS,LAT,LON,feature_names
    reg=read(out/'artifacts/model_registry.json'); norm=read(out/'sources/config_snapshot/normalization.json')
    dest=out/'models/model_files'; dest.mkdir(parents=True,exist_ok=True)
    heads={}
    for name,r in reg.items():
        trial=r['trial_id']; dst=dest/f'{trial}.txt'; shutil.copy2(out/r['artifact'],dst)
        target=name.split('__')[1]; c=CHANNELS.index(target); cfg=read(out/f'trials/{trial}/config.json')
        heads[name]=dict(artifact=dst.relative_to(out).as_posix(),sha256=sha(dst),model_version=out.name+'__'+name,
            target=target,unit=UNITS[c],L=r['L'],rolling=r.get('rolling',True),calendar=r.get('calendar',True),
            target_mean=cfg['mean'],target_scale=cfg['scale'],feature_order=cfg['features'],params=r['params'],
            trial_id=trial,best_iteration=r['best_iteration'],validation_case_MAE=r['validation_case_MAE'],
            selection='Trial by validation-case MAE, history by full validation MAE; test never selects',
            results='metrics/metrics_by_target_lead.csv; metrics/metrics_by_lead_group.csv',
            config_sha256=sha(out/'config.json'),dataset_version=DATASET)
    # Non-selected challenger weights stay in trials, with their own configs,
    # hashes, curves, validation predictions/results and explicit retained index.
    challengers=[]
    for p in sorted((out/'trials').glob('*/result.json')):
        r=read(p); challengers.append(dict(**r,configuration=(p.parent/'config.json').relative_to(out).as_posix(),
                         retained=any(h['trial_id']==r['trial_id'] for h in heads.values()),
                         reason='validation-selected or feature-ablation head' if any(h['trial_id']==r['trial_id'] for h in heads.values()) else 'challenger retained; not selected by validation-case MAE'))
    write(out/'models/model_registry.json',dict(dataset_version=DATASET,experiment_id=out.name,heads=heads,
          challengers=challengers,baselines=dict(persistence='Repeat origin state; no weights',seasonal_persistence='Last four complete 6h states by UTC hour',climatology='artifacts/climatology.npz')))
    contract=dict(dataset_version=DATASET,channels=list(CHANNELS),units=list(UNITS),latitude=LAT.tolist(),longitude=LON.tolist(),
        input_shape=[28,7,6,3],output_shape=[60,7,6,3],input_order='oldest to origin; UTC epoch integer hours, 6h spacing',
        interval='instant first four; complete (valid-6h,valid] last three; no cumulative counters',
        feature_generation='training.weather_ai_baseline.experiment.features',feature_source_sha256=sha(root/'training/weather_ai_baseline/experiment.py'),
        normalization='physical input features; per-head train-X scaler for y, inverse in adapter; tp floor zero',
        supported_lead_steps=list(range(1,61)),timestep_hours=6,operational_compatibility='NOT_AVAILABLE',
        requirements='source_snapshot/kaggle/weather_ai/phase2/requirements_kaggle.txt',library_versions=read(out/'environment.json')['packages'],
        smoke_tolerance={v:dict(atol=1e-5,rtol=1e-6) for v in CHANNELS},
        smoke_fixture_provenance='first common validation origin, 28 canonical history states; expected from saved B2_selected validation predictions',
        inference_policy='Research ERA5 final-compatible only; no operational release authorization')
    write(out/'models/inference_contract.json',contract)
    data=root/f'data/weather/research/era5_state/{DATASET}'
    oi=int(pd.read_parquet(out/'predictions/origins_validation.parquet').origin_index.iloc[0])
    states=np.load(data/'states.npy',mmap_mode='r'); times=np.load(data/'valid_hour.npy',allow_pickle=False)
    qc=np.load(data/'qc.npy',mmap_mode='r')
    np.savez(out/'models/smoke_input.npz',states=states[oi-27:oi+1],valid_hours=times[oi-27:oi+1],qc=qc[oi-27:oi+1])
    pred=np.load(out/'predictions/B2_selected__validation.npy',mmap_mode='r')[0].reshape(60,7,6,3)
    np.save(out/'models/smoke_expected.npy',pred,allow_pickle=False)
    from weather_ai.phase2.inference import smoke
    write(out/'models/smoke_verification.json',smoke(out))


def finalize(out,root):
    from training.weather_ai_baseline.experiment import require_kaggle
    require_kaggle(); out=Path(out); root=Path(root)
    if not (out/'verification.json').exists() or (out/'RUN_INCOMPLETE.json').exists(): raise ValueError('Evaluation not accepted')
    if read(out/'verification.json')['status']!='VERIFIED' or read(out/'reproduction.json')['status']!='VERIFIED': raise ValueError('Missing verification/reproduction')
    export_models(out,root)
    logs=out/'logs'; logs.mkdir(exist_ok=True)
    for source in ('sources/commands.log','sources/tests.log'):
        if (out/source).exists(): shutil.copy2(out/source,logs/Path(source).name)
    write(logs/'execution_stages.json',dict(status='KAGGLE_EXPERIMENT_COMPLETED',
          training=read(out/'training_complete.json'),evaluation=read(out/'verification.json'),
          resource_snapshot=read(out/'environment.json'),trial_log='trials/*/result.json; trials/*/failed.json; trials/trial_registry.csv'))
    # Keep reporting standard's factorized raw arrays rather than duplicate
    # hundreds of millions of identity/coordinate columns in long Parquet.
    for name in ('methods_report.md','results_report.md','phase2_conclusion.md','limitations.csv'):
        dst=out/'reports'/name; dst.parent.mkdir(exist_ok=True); shutil.copy2(out/name,dst)
    for src,name in [('metric_dictionary.csv','metric_dictionary.csv'),('model_comparison.csv','model_comparison.csv'),('metrics/paired_comparison.csv','statistical_comparison.csv')]:
        shutil.copy2(out/src,out/'metrics'/name)
    for src in sorted(root.rglob('*.py')):
        rel=src.relative_to(root)
        if rel.parts[0] not in ('kaggle','training','pipelines','tests'): continue
        dst=out/'source_snapshot'/rel; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
    req=out/'source_snapshot/kaggle/weather_ai/phase2/requirements_kaggle.txt'
    req.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(root/'kaggle/weather_ai/phase2/requirements_kaggle.txt',req)
    write(out/'completion.json',dict(status='KAGGLE_EXPERIMENT_COMPLETED',experiment_id=out.name,at=stamp(),
         deployment_status='NOT_AVAILABLE; operational approval is a separate process'))
    manifest=dict(status='KAGGLE_EXPERIMENT_COMPLETED',experiment_id=out.name,dataset_version=DATASET,
        dataset_manifest_sha256=DATA_HASH,files=files(out,exclude=('experiment_manifest.json',)),
        input_hashes=read(out/'sources/input_hashes.json'),prediction_format='factorized NPY + origin Parquet + prediction_schema.json; all identity fields and masks retained',
        trusted_code_sha256=sha(root/'training/weather_ai_baseline/experiment.py'),
        scope='retrospective perfect-initial-condition research; no operational release')
    write(out/'experiment_manifest.json',manifest)
    validate_results(out,root,smoke_test=True)
    target=Path('/kaggle/working/weather_ai_phase2_results')
    if target.exists(): raise FileExistsError(target)
    shutil.copytree(out,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    result=archive(target,Path('/kaggle/working/weather_ai_phase2_results.zip'))
    write(Path('/kaggle/working/weather_ai_phase2_results_zip_checksum.json'),result)
    return dict(status='KAGGLE_EXPERIMENT_COMPLETED',archive=result)


def validate_results(package,root=ROOT,smoke_test=True):
    """Streaming structural checks, not recomputation of evaluation metrics."""
    import numpy as np
    import pandas as pd
    p=Path(package); root=Path(root); m=read(p/'experiment_manifest.json')
    identifier=m['experiment_id']
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,90}',identifier): raise ValueError('Invalid experiment ID')
    if m['status']!='KAGGLE_EXPERIMENT_COMPLETED' or m['dataset_version']!=DATASET or m['dataset_manifest_sha256']!=DATA_HASH:
        raise ValueError('Incomplete or incompatible experiment')
    if (p/'RUN_INCOMPLETE.json').exists(): raise ValueError('Incomplete marker')
    check_files(p,m['files'],'experiment_manifest.json')
    # A checksum alone is integrity, not authenticity. Use trusted local
    # feature implementation; never execute downloaded scripts/pickle/joblib.
    if m['trusted_code_sha256']!=sha(root/'training/weather_ai_baseline/experiment.py'):
        raise ValueError('Training feature implementation differs from trusted preparation')
    if (p/'models/inference_contract.json').exists() and read(p/'models/inference_contract.json').get('feature_source_sha256')!=m['trusted_code_sha256']:
        raise ValueError('Inference source pin differs')
    required=['reports/methods_report.md','reports/results_report.md','reports/phase2_conclusion.md','reports/limitations.csv',
              'models/model_registry.json','models/inference_contract.json','models/smoke_input.npz','models/smoke_expected.npy',
              'metrics/metric_dictionary.csv','metrics/model_comparison.csv','metrics/metrics_by_target_lead.csv',
              'metrics/rain_event_metrics.csv','metrics/statistical_comparison.csv','metrics/ablation_results.csv',
              'config.json','environment.json','figure_index.csv','verification.json','selection_lock.json','protocol_lock.json','completion.json']
    if any(not (p/n).is_file() for n in required): raise ValueError('Missing required result artifact')
    if read(p/'verification.json')['status']!='VERIFIED' or read(p/'completion.json')['status']!='KAGGLE_EXPERIMENT_COMPLETED': raise ValueError('Incomplete verification')
    cfg=read(p/'config.json'); lock=read(p/'selection_lock.json')
    trusted_config=read(root/'kaggle/weather_ai/phase2/config.json'); trusted_config['experiment_id']=identifier
    if cfg!=trusted_config: raise ValueError('Results differ from prepared research protocol/config')
    if cfg['experiment_id']!=identifier or cfg['dataset']!=DATASET or sha(p/'config.json')!=read(p/'protocol_lock.json')['config_sha256']:
        raise ValueError('Configuration/identity lock mismatch')
    if not lock['selection_only_validation'] or lock['test_scores_accessed'] or lock['trained_heads']!=56: raise ValueError('Selection protocol mismatch')
    if read(p/'protocol_lock.json').get('training_code_sha256')!=m['trusted_code_sha256'] or lock['training_code_sha256']!=m['trusted_code_sha256']:
        raise ValueError('Training/selection source pin mismatch')
    registry=read(p/'models/model_registry.json'); contract=read(p/'models/inference_contract.json')
    from training.weather_ai_baseline.experiment import CHANNELS,UNITS,MODELS,SPLITS,feature_names,LAT,LON
    if registry['dataset_version']!=DATASET or registry['experiment_id']!=identifier or contract['dataset_version']!=DATASET:
        raise ValueError('Model registry mismatch')
    if contract['channels']!=list(CHANNELS) or contract['units']!=list(UNITS) or contract['latitude']!=LAT.tolist() or contract['longitude']!=LON.tolist():
        raise ValueError('Inference schema mismatch')
    if set(registry['heads'])!={f'{model}__{v}' for model in MODELS[3:] for v in CHANNELS}: raise ValueError('Missing retained head')
    if len(registry['challengers'])!=56 or len({r['trial_id'] for r in registry['challengers']})!=56: raise ValueError('Missing challenger trials')
    for r in registry['heads'].values():
        name=safe_name(r['artifact'])
        if not name.startswith('models/model_files/') or sha(p/name)!=r['sha256'] or r['feature_order']!=feature_names(r['L'],r['rolling'],r['calendar']):
            raise ValueError('Model weight/feature contract mismatch')
    prediction=read(p/'prediction_schema.json')
    if prediction['dataset']!=DATASET or prediction['experiment']!=identifier or prediction['channels']!=list(CHANNELS) or prediction['units']!=list(UNITS) or prediction['leads_hours']!=list(range(6,361,6)):
        raise ValueError('Prediction schema mismatch')
    split_counts={}; origin_sets={}
    for s in SPLITS:
        origins=pd.read_parquet(p/f'predictions/origins_{s}.parquet'); hours=origins.origin_hour.to_numpy()
        if not len(hours) or origins.origin_hour.duplicated().any() or np.any(np.diff(hours)<=0) or np.any(hours%6): raise ValueError('Prediction origin identity mismatch')
        if not np.array_equal(pd.to_datetime(origins.origin_utc,utc=True).astype('int64').to_numpy()//3600000000000,hours): raise ValueError('Origin UTC mismatch')
        expected=(len(hours),60,7,18); origin_sets[s]=hours
        for model in ['reference',*MODELS]:
            path=p/f'predictions/{model}_{s}.npy' if model=='reference' else p/f'predictions/{model}__{s}.npy'
            a=np.load(path,mmap_mode='r',allow_pickle=False)
            if a.shape!=expected or a.dtype.kind!='f': raise ValueError('Prediction shape/dtype mismatch')
            for start in range(0,len(a),64):
                if not np.isfinite(a[start:start+64]).all(): raise ValueError('Nonfinite prediction/reference')
        split_counts[s]=len(hours)
    # Verify cohort identity against immutable local canonical window indices,
    # not merely a self-consistent set of downloaded result files.
    canonical=root/f'data/weather/research/era5_state/{DATASET}'
    if sha(canonical/'manifest.json')!=DATA_HASH: raise ValueError('Local canonical dataset differs')
    from pipelines.weather.research_reporting import common_cohort
    cohort=common_cohort(pd.read_parquet(canonical/'windows.parquet'))
    times=np.load(canonical/'valid_hour.npy',allow_pickle=False)
    for s,hours in origin_sets.items():
        native='train' if s=='train_diagnostic' else s
        expected=cohort.loc[cohort.split.eq(native),'origin_hour'].to_numpy()
        if s=='train_diagnostic':
            if len(hours)!=512 or not np.isin(hours,expected).all(): raise ValueError('Train diagnostic cohort mismatch')
        elif not np.array_equal(hours,expected): raise ValueError('Common evaluation cohort differs from Phase1')
        indices=pd.read_parquet(p/f'predictions/origins_{s}.parquet').origin_index.to_numpy()
        if np.any(indices<0) or np.any(indices>=len(times)) or not np.array_equal(times[indices],hours): raise ValueError('Origin canonical index mismatch')
    cutoff=lambda t:int(pd.Timestamp(t,tz='UTC').timestamp()//3600)
    if np.any(origin_sets['train_diagnostic']>=cutoff('2024-01-01')) or np.any((origin_sets['validation']<cutoff('2024-01-16'))|(origin_sets['validation']>=cutoff('2025-01-01'))) or np.any((origin_sets['test']<cutoff('2025-01-16'))|(origin_sets['test']>=cutoff('2026-07-01'))): raise ValueError('Temporal split mismatch')
    if origin_sets['train_diagnostic'].max()+360>=origin_sets['validation'].min()+6 or origin_sets['validation'].max()+360>=origin_sets['test'].min()+6: raise ValueError('Cross-split labels overlap')
    figures=pd.read_csv(p/'figure_index.csv')
    if len(figures)<15 or figures.dpi.min()<300: raise ValueError('Missing publication figures')
    from PIL import Image
    for r in figures.to_dict('records'):
        # Existing reporting index uses file or path depending phase.
        name=r.get('path',r.get('file',r.get('figure')))
        if name is None: raise ValueError('Figure index path missing')
        if not (p/'figures'/safe_name(str(name))).is_file(): raise ValueError('Missing indexed figure')
        with Image.open(p/'figures'/str(name)) as png:
            if png.format!='PNG' or min(png.info.get('dpi',(0,0)))<299.9: raise ValueError('Figure PNG/DPI mismatch')
        for field in ('title','caption','split','script','model_version','dataset_version'):
            if not isinstance(r.get(field),str) or not r[field]: raise ValueError('Figure metadata missing')
        if r['model_version']!=identifier or r['dataset_version']!=DATASET: raise ValueError('Figure version mismatch')
        sources=r.get('source_csv',r.get('source_tables',''))
        if not str(sources) or str(sources)=='nan': raise ValueError('Figure provenance missing')
        for source in str(sources).split(';'):
            if not (p/safe_name(source)).is_file(): raise ValueError('Figure source table missing')
    metrics=pd.read_csv(p/'metrics/metrics_by_target_lead.csv')
    keys=['split','model','target','lead_hours']
    if metrics.duplicated(keys).any() or len(metrics)!=3*9*7*60 or not np.isfinite(metrics[['MAE','RMSE','Bias']].to_numpy()).all() or (metrics[['MAE','RMSE']]<0).any().any(): raise ValueError('Metric coverage/identity mismatch')
    if set(metrics.model)!=set(MODELS) or set(metrics.target)!=set(CHANNELS): raise ValueError('Metric model/target coverage mismatch')
    for r in metrics.itertuples():
        if r.N!=split_counts[r.split]*18 or r.unit!=UNITS[CHANNELS.index(r.target)] or r.lead_hours not in range(6,361,6):
            raise ValueError('Metric unit/count/lead mismatch')
    smoke_result=None
    if smoke_test:
        if importlib.metadata.version('lightgbm')!=contract['library_versions']['lightgbm']: raise ValueError('LightGBM version differs; install requirements_kaggle.txt before import')
        from weather_ai.phase2.inference import smoke
        smoke_result=smoke(p)
    return dict(status='VERIFIED',experiment_id=identifier,files_verified=len(m['files']),split_origins=split_counts,
                smoke=smoke_result,scope='checksum/identity/schema and tiny saved-weight inference; no metric recomputation')


def import_results(source,root=ROOT,dry_run=False):
    root=Path(root).resolve(); source=Path(source).resolve()
    runtime=root/'.runtime/weather_ai_kaggle/imports'; runtime.mkdir(parents=True,exist_ok=True)
    from pipelines.weather.era5_state_dataset import protection_guard
    guard=protection_guard(root)
    with tempfile.TemporaryDirectory(prefix='import_',dir=runtime) as tmp:
        stage=Path(tmp); payload=stage/'payload'; payload.mkdir()
        if source.is_file(): extract_safe(source,payload)
        else:
            files(source)  # refuse links before copying
            shutil.copytree(source,payload,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        result=validate_results(payload,root,smoke_test=True)
        identifier=result['experiment_id']; report=root/'reports/weather_ai/phase2'/identifier
        models=root/'artifacts/weather/research/weather_ai/phase2'/identifier
        if report.exists() or models.exists(): raise FileExistsError('Never overwrite an existing experiment')
        if protection_guard(root)!=guard: raise ValueError('Production guard changed during validation')
        receipt=dict(status='RESULTS_IMPORTED_AND_VERIFIED' if not dry_run else 'DRY_RUN_VERIFIED',created_at=stamp(),
            experiment_id=identifier,source=str(source),manifest_sha256=sha(payload/'experiment_manifest.json'),
            verification=result,model_status='RESEARCH_CANDIDATE_READY' if not dry_run else 'NOT_AVAILABLE; dry-run only',
            operational_release='NOT_AVAILABLE; separate approval and compatibility evaluation required',
            production_guard_before=guard,production_guard_unchanged=True,report_path=str(report),research_model_path=str(models),
            authenticity='SHA256 verifies integrity and pinned feature source; external ZIP is not a cryptographic signature')
        if dry_run: return receipt
        # Both trees are fully verified/staged before either final rename.
        model_stage=stage/'research_models'; shutil.copytree(payload/'models',model_stage)
        write(model_stage/'origin_manifest.json',dict(experiment_id=identifier,manifest_sha256=receipt['manifest_sha256'],reports=str(report)))
        write(payload/'import_receipt.json',receipt)
        models.parent.mkdir(parents=True,exist_ok=True); report.parent.mkdir(parents=True,exist_ok=True)
        model_stage.rename(models)
        try: payload.rename(report)
        except BaseException:
            models.rename(stage/'rolled_back_models')
            raise
        return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','verify-dataset','import'])
    parser.add_argument('path',nargs='?',type=Path); parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--output',type=Path); parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    if args.command=='prepare': result=prepare(args.root,args.output)
    elif args.command=='verify-dataset': result=verify_dataset(args.path)
    else: result=import_results(args.path,args.root,args.dry_run)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__': main()

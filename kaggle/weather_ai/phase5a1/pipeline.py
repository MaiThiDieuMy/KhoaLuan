"""Phase5A.1 handoff, immutable manifests, progressive Kaggle worker and importer.

Local: prepare/verify-input/import. Scientific work requires Kaggle. No correction
training, model promotion, downloads of weather data, CDS access or soil inputs.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[3]
for _path in [ROOT,ROOT/'kaggle']:
    if str(_path) not in sys.path:
        sys.path.insert(0,str(_path))
from weather_ai.phase2 import pipeline as b

FOLDER = Path('kaggle/weather_ai/phase5a1')
DATASET = b.DATASET
CANONICAL = Path('data/weather/research/era5_state')/DATASET
READINESS = Path('reports/weather_ai/phase5a/phase5a_readiness_v4_20261122')
FOLD_INDICES_SHA256 = '7c652036562f3ec0732e07f90e6945d6bdbd2a2914de589a349fa4c9a93916ad'
EXPERIMENT = 'phase5a1_oof_v1_20261122'
UPLOAD = Path('.runtime/weather_ai_kaggle/phase5a1_upload_v2_20261122')
PREPARATION = Path('reports/weather_ai/phase5a1_preparation')/(EXPERIMENT+'_handoff_v2')
CODE = [str(FOLDER/'pipeline.py').replace('\\','/'), 'training/weather_ai_oof/experiment.py',
        'training/weather_ai_oof/evaluation.py', 'training/weather_ai_phase3/model.py',
        'kaggle/weather_ai/phase2/pipeline.py', 'tests/test_weather_ai_phase5a1.py']
CHANNELS = ['2t','2d','10u','10v','tp','ssr','str']
UNITS = ['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h']
ROLES = ['inner_fit','inner_tune','outer_refit','outer_predict']


def stamp():
    return datetime.now(timezone.utc).isoformat()


def require_kaggle(root=None):
    if not (Path('/kaggle/input').is_dir() and Path('/kaggle/working').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE')):
        raise RuntimeError('Base fitting, OOF inference, evaluation/bootstrap/render are Kaggle-only')
    if root is not None and not Path(root).resolve().is_relative_to(Path('/kaggle/working').resolve()):
        raise RuntimeError('Worker root must be within /kaggle/working')


def validate_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]+',value):
        raise ValueError('Unsafe run ID')
    return value


def output(root, run_id):
    return Path(root)/'reports/weather_ai/phase5a1'/validate_id(run_id)


def fingerprint(values):
    import numpy as np
    return hashlib.sha256(np.asarray(values,dtype='<i8').tobytes()).hexdigest()


def fold_check(frame, expected=(1404,1400,1400,1400)):
    """Metadata-only gate. Exact locked roles, keys, cadence and label boundaries."""
    import numpy as np
    import pandas as pd
    needed={'fold','role','origin_hour','origin_utc'}
    if not needed.issubset(frame) or frame.duplicated(['fold','role','origin_hour']).any():
        raise ValueError('Missing/duplicate fold identities')
    names=[f'OOF_{y}' for y in range(2020,2024)]
    if set(frame.fold)!=set(names) or set(frame.role)!=set(ROLES):
        raise ValueError('Locked four-fold roles changed')
    rows=[]; outer_all=[]
    for fold,n in zip(names,expected):
        year=int(fold[-4:]); groups={role:frame[(frame.fold==fold)&(frame.role==role)].origin_hour.to_numpy(dtype=np.int64) for role in ROLES}
        for role,a in groups.items():
            if not len(a) or np.any(np.diff(a)<=0) or np.any(a%6):
                raise ValueError('Unsorted/invalid role time axis')
        for left,right in [('inner_fit','inner_tune'),('inner_tune','outer_predict'),('outer_refit','outer_predict')]:
            # Accumulation support begins at the prediction origin, not first valid endpoint.
            if groups[left].max()+360 > groups[right].min():
                raise ValueError('Training labels after prediction cutoff')
        if not np.isin(np.r_[groups['inner_fit'],groups['inner_tune']],groups['outer_refit']).all():
            raise ValueError('Inner roles not contained in refit prefix')
        def hh(s):return int(pd.Timestamp(s,tz='UTC').value//3_600_000_000_000)
        if groups['inner_fit'].max()>=hh(f'{year-1}-07-01') or groups['inner_tune'].min()<hh(f'{year-1}-07-16'):
            raise ValueError('Inner calendar cutoffs changed')
        if groups['inner_tune'].max()>=hh(f'{year}-01-01') or groups['outer_refit'].max()>=hh(f'{year}-01-01'):
            raise ValueError('Prefix contains future year')
        if groups['outer_predict'].min()!=hh(f'{year}-01-16') or groups['outer_predict'].max()!=hh(f'{year}-12-31 18:00') or len(groups['outer_predict'])!=n:
            raise ValueError('Outer prediction cohort changed')
        for role,a in groups.items():
            stamp_hours=pd.to_datetime(frame[(frame.fold==fold)&(frame.role==role)].origin_utc,utc=True).astype('int64').to_numpy()//3_600_000_000_000
            if not np.array_equal(a,stamp_hours):raise ValueError('Fold UTC/hour mismatch')
            rows.append(dict(fold_id=fold,role=role,origins=len(a),first_hour=int(a.min()),last_hour=int(a.max()),
                max_label_hour=int(a.max()+360),cohort_hash=fingerprint(a),status='VERIFIED'))
        outer_all.extend(groups['outer_predict'].tolist())
    if len(set(outer_all))!=sum(expected):raise ValueError('Overlapping outer origins across folds')
    return rows


def protected(root):
    """No model loading/network; compare source release and local paused pilot bytes."""
    root=Path(root)
    paths=[root/'configs/weather_model_release.json',root/'configs/weather_contract.yaml']
    for directory in ['data/weather/candidate_artifacts/runtime_releases','data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122']:
        paths += [p for p in (root/directory).rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    return {p.relative_to(root).as_posix():b.sha(p) for p in sorted(paths) if p.is_file()}


def input_verify(root, full=True):
    import numpy as np
    import pandas as pd
    root=Path(root);m=b.read(root/'dataset_upload_manifest.json')
    if m['phase']!='5A.1' or m['handoff_version']!=2 or m['dataset_manifest_sha256']!=b.DATA_HASH or m['experiment_id']!=EXPERIMENT:
        raise ValueError('Wrong input handoff')
    if full:
        for n,item in m['files'].items():
            p=root/b.safe_name(n)
            if p.is_symlink() or p.stat().st_size!=item['bytes'] or b.sha(p)!=item['sha256']:
                raise ValueError('Input checksum mismatch: '+n)
    if b.sha(root/CANONICAL/'manifest.json')!=b.DATA_HASH:raise ValueError('Dataset manifest differs')
    for name,item in b.read(root/CANONICAL/'manifest.json')['files'].items():
        path=root/CANONICAL/b.safe_name(name)
        if path.stat().st_size!=item['bytes'] or b.sha(path)!=item['sha256']:
            raise ValueError('Nested canonical payload differs from Phase1 lock: '+name)
    df=pd.read_parquet(root/'oof_inputs/fold_origin_indices.parquet')
    if b.sha(root/'oof_inputs/fold_origin_indices.parquet')!=FOLD_INDICES_SHA256:raise ValueError('Phase5A v4 fold index bytes changed')
    cfg=b.read(root/FOLDER/'config.json');rows=fold_check(df,cfg['expected_origins'])
    windows=pd.read_parquet(root/CANONICAL/'windows.parquet')
    allowed=windows[(windows.L==28)&(windows.H==60)&(windows.split=='train')]
    if not np.isin(df.origin_hour,allowed.origin_hour).all():raise ValueError('Fold outside original train')
    times=np.load(root/CANONICAL/'valid_hour.npy',allow_pickle=False)
    states=np.load(root/CANONICAL/'states.npy',mmap_mode='r',allow_pickle=False)
    qc=np.load(root/CANONICAL/'qc.npy',mmap_mode='r',allow_pickle=False)
    try:
        if states.shape!=qc.shape or states.shape[1:]!=(7,6,3):raise ValueError('State axes')
        indices=pd.Index(times).get_indexer(np.unique(df.origin_hour))
        if (indices<27).any() or (indices+60>=len(times)).any():raise ValueError('Window bounds')
        # Local lightweight structural check at each role boundary; all windows checked on Kaggle.
        selected=indices if Path('/kaggle/working').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE') else np.unique(np.r_[indices[:1],indices[-1:],[pd.Index(times).get_indexer([v])[0] for v in set(df.groupby(['fold','role']).origin_hour.min())|set(df.groupby(['fold','role']).origin_hour.max())]])
        for i in selected:
            if np.any(qc[i-27:i+61]) or not np.isfinite(states[i-27:i+61]).all() or not np.all(np.diff(times[i-27:i+61])==6):
                raise ValueError('Invalid/gapped required window')
    finally:
        states._mmap.close();qc._mmap.close()
    return dict(status='VERIFIED',files=len(m['files']),fold_registry=rows,expected_outer_origins=sum(cfg['expected_origins']),
                windows_structurally_checked=len(selected),boundary_scope='all on Kaggle, role-boundaries only local',input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'))


def prepare(root=ROOT, destination=None):
    """Copy existing numeric data/code/metadata, never fit/scaler/forecast inference."""
    import pandas as pd
    root=Path(root);dest=Path(destination) if destination else root/UPLOAD
    if dest.exists():raise FileExistsError('Immutable handoff; use revised handoff ID/source for any change')
    before=protected(root)
    payload=dest/'payload';payload.mkdir(parents=True)
    cfg=b.read(root/FOLDER/'config.json')
    paths=CODE+[str(FOLDER/n).replace('\\','/') for n in ['config.json','requirements_kaggle.txt','PROTOCOL.md','ROADMAP.md','README_KAGGLE.md','weather_ai_phase5a1.ipynb']]
    paths += [str(CANONICAL/'manifest.json').replace('\\','/')]+[str(CANONICAL/n).replace('\\','/') for n in b.read(root/CANONICAL/'manifest.json')['files']]
    context=[Path('AGENTS.md'),Path('README.md'),Path('docs/weather/WEATHER_AI_RESEARCH_REPORTING.md'),Path('reports/weather_ai/research_plan.md')]
    context += [READINESS/n for n in ['handoff.md','results_report.md','correction_experiment_protocol.md','leakage_oof_feasibility.md','oof_fold_support.csv','proposed_fold_origin_indices.parquet','experiment_manifest.json','manifest_checksum.json']]
    context += [Path('reports/weather_ai/phase1/era5_surface_6h_v1_20261121/dataset_report.md'),Path('pipelines/weather/era5_state_dataset.py')]
    for phase,exp in [('phase2','phase2_kaggle_v2_20261122'),('phase2b','phase2b_kaggle_v1_20261122'),('phase2c','phase2c_kaggle_v1_20261122'),('phase3','phase3_kaggle_v1_20261122')]:
        d=Path('reports/weather_ai')/phase/exp
        context += [d/n for n in ['config.json','selection_lock.json','models/inference_contract.json','import_receipt.json','experiment_manifest.json']]
        if (root/d/'models/model_registry.json').is_file():context.append(d/'models/model_registry.json')
    context += [Path('reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/results_interpretation.md'),Path('training/weather_ai_baseline/experiment.py')]
    for name in paths:
        p=payload/b.safe_name(name);p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,p)
    for rel in context:
        p=payload/'context'/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/rel,p)
    # Frozen final artifacts are provenance-only and never initialized as prefix models.
    p2=Path('reports/weather_ai/phase2/phase2_kaggle_v2_20261122')
    for target,record in b.read(root/p2/'selection_lock.json')['selected'].items():
        source=root/p2/record['artifact'];target_path=payload/'frozen_final_provenance/lightgbm'/f'{target}.txt'
        if b.sha(source)!=record['artifact_sha256']:raise ValueError('Frozen final LightGBM changed')
        target_path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target_path)
    p3=Path('reports/weather_ai/phase3/phase3_kaggle_v1_20261122');reg=b.read(root/p3/'models/model_registry.json')
    for model_id in reg['selected_seed_ids']:
        r=reg['models'][model_id];source=root/p3/'models'/r['weights']
        if b.sha(source)!=r['sha256']:raise ValueError('Frozen final model changed')
        target_path=payload/'frozen_final_provenance/tcn'/f'{model_id}.npz';target_path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target_path)
    fold_src=root/READINESS/'proposed_fold_origin_indices.parquet'
    if b.sha(fold_src)!=b.read(root/READINESS/'experiment_manifest.json')['files']['proposed_fold_origin_indices.parquet']['sha256']:
        raise ValueError('Locked Phase5A indices changed')
    d=payload/'oof_inputs';d.mkdir();shutil.copyfile(fold_src,d/'fold_origin_indices.parquet')
    pd.DataFrame(fold_check(pd.read_parquet(fold_src),cfg['expected_origins'])).to_csv(d/'oof_fold_registry.csv',index=False)
    b.write(d/'protection_guard.json',before)
    b.write(payload/'dataset_upload_manifest.json',dict(phase='5A.1',handoff_version=2,experiment_id=EXPERIMENT,
        dataset_version=DATASET,dataset_manifest_sha256=b.DATA_HASH,files=b.files(payload),status='PREPARED_FOR_KAGGLE'))
    verified=input_verify(payload)
    info=b.archive(payload,dest/'weather_ai_phase5a1_input.zip')
    b.write(dest/'zip_checksum.json',info)
    if before!=protected(root):raise ValueError('Protected production/pilot files changed')
    report=root/PREPARATION
    report.mkdir(parents=True,exist_ok=False)
    b.write(report/'package_manifest.json',dict(**info,input_manifest_sha256=b.sha(payload/'dataset_upload_manifest.json'),
        payload_bytes=sum(v['bytes'] for v in b.read(payload/'dataset_upload_manifest.json')['files'].values()),
        files=verified['files'],status='PREPARED_FOR_KAGGLE',OOF_generated=False,Phase5B='BLOCKED_PENDING_PHASE5A2',operational='NO_GO'))
    pd.DataFrame(verified['fold_registry']).to_csv(report/'oof_fold_registry.csv',index=False)
    b.write(report/'local_integrity_verification.json',verified)
    b.write(report/'handoff_revision.json',dict(handoff_version=2,scientific_protocol_revision=cfg['protocol_revision'],
        supersedes_internal_handoff=1,reason='Nested canonical hash/fold pin and import run/dataset identity checks strengthened; no fold/candidate/seed/fit-budget change',
        original_experiments_modified=False))
    b.write(report/'environment.json',dict(at=stamp(),python=sys.version,OS=platform.platform(),command=sys.argv,
        packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','pytest']},seed=None,scope='local packaging/integrity only; no scientific fitting'))
    for name in ['PROTOCOL.md','ROADMAP.md','README_KAGGLE.md','config.json']:
        shutil.copyfile(root/FOLDER/name,report/name)
    (report/'methods_report.md').write_text((root/FOLDER/'PROTOCOL.md').read_text(encoding='utf-8'),encoding='utf-8')
    (report/'results_report.md').write_text('''# Phase5A.1 — local handoff\n\n**PREPARED_FOR_KAGGLE**, chưa có OOF scientific results. Local chỉ copy/hash/schema/fold-boundary checks và lightweight software tests.\n\nVerified locked4folds, expected5604origins,18grid,60leads,7targets. Scalers chưa fit, models chưa train, predictions/metrics/learning curves/PNG chưa sinh. Không tạo kết quả giả.\n\nGO staged Kaggle OOF execution sau runtime/preflight/smoke. TCN chỉ chạy sau LightGBM acceptance. Historical family/hyperparameter prior disclosed; fitting/selection/scalers phải prefix-safe. Phase5A.2 acceptance PLANNED, Phase5B correction BLOCKED, operational NO-GO. Production/pilot protected; no CDS poll/resume/download, no RAG/soil changes.\n''',encoding='utf-8')
    pd.DataFrame([dict(metric=k,value=v,unit=u,status='VERIFIED',scope=s) for k,v,u,s in [
        ('payload_files',verified['files'],'files','Sealed handoff, not forecast samples'),
        ('payload_bytes',sum(v['bytes'] for v in b.read(payload/'dataset_upload_manifest.json')['files'].values()),'bytes','Input package measured'),
        ('archive_bytes',info['bytes'],'bytes','ZIP measured'),('eligible_outer_origins',sum(cfg['expected_origins']),'origins','Locked metadata support; OOF not generated'),
        ('role_boundary_windows_checked',verified['windows_structurally_checked'],'windows','Local integrity only; all windows checked on Kaggle')]]).to_csv(report/'processing_metrics.csv',index=False)
    pd.DataFrame([dict(model=m,MAE=None,RMSE=None,Bias=None,status='NOT_AVAILABLE',reason='Base replicas not fitted; local packaging only') for m in ['B2_OOF','TCN_mean']]).to_csv(report/'model_comparison.csv',index=False)
    pd.DataFrame([dict(fold_id=f'OOF_{year}',expected_origins=n,actual_generated_origins=None,status='NOT_AVAILABLE',reason='Eligible support verified, generation runs on Kaggle') for year,n in zip(cfg['fold_years'],cfg['expected_origins'])]).to_csv(report/'oof_coverage.csv',index=False)
    pd.DataFrame([dict(item=k,status=s,reason=r) for k,s,r in [
        ('OOF numerical evidence','NOT_AVAILABLE','No base fitting/inference/evaluation/render locally'),
        ('Model discovery','EXPERIMENTAL','Family/history/loss prior inherited from viewed research; not blind historical discovery'),
        ('Runtime and true peak','NOT_AVAILABLE','Planning8GiB RAM/10GiB disk, not measured Kaggle completion guarantee'),
        ('Correction and operational skill','NOT_AVAILABLE','Phase5B pending independent Phase5A.2; actual available_at/prospective observations missing'),
        ('Full development attempt history','NOT_AVAILABLE','Recorded engineering fixes do not prove no other unlogged attempts')]]).to_csv(report/'limitations.csv',index=False)
    figure_names=['01_fold_timeline','02_coverage','03_residual_distributions','04_bias_by_lead','05_fold_MAE_RMSE','06_error_over_time','07_rain_intensity','08_learning_curves','09_seed_variation','10_missing_rejections']
    pd.DataFrame([dict(figure=n,status='PROPOSED',dpi_required=300,path=None,reason='Kaggle-only scientific renderer; no local placeholder PNG') for n in figure_names]).to_csv(report/'figure_index.csv',index=False)
    (report/'figures').mkdir()
    (report/'figures/README.md').write_text('NOT_AVAILABLE: scientific PNG generation on Kaggle only, expected10families in figure_index.csv. No fake results/learning curves.\n',encoding='utf-8')
    for name in CODE+[str(FOLDER/'config.json').replace('\\','/')]:
        to=report/'sources/code_snapshot'/name;to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(payload/name,to)
    shutil.copyfile(payload/'dataset_upload_manifest.json',report/'sources/input_manifest.json')
    pd.DataFrame([dict(metric='origin_count',formula='count distinct locked origin_hour',unit='origins',aggregation='fold; not grids/leads as IID',direction='data support, not skill'),
        dict(metric='file_bytes',formula='filesystem stat byte count',unit='bytes',aggregation='declared package inventory',direction='size, not skill')]).to_csv(report/'metric_dictionary.csv',index=False)
    pd.DataFrame([dict(at='NOT_AVAILABLE',scope='local engineering test',result='1 failed,42 passed',
        reason='Windows ZipInfo normalized backslash in synthetic archive fixture; fixed fixture raw filename bytes; no production code safety bypass, no scientific fit'),
        dict(at='NOT_AVAILABLE',scope='notebook development syntax checks',result='transient literal/escape checks corrected',
        reason='Notebook code cells now AST-validated; real newlines verified in dependency profiles; no Kaggle installation/fitting performed')]).to_csv(report/'engineering_attempts.csv',index=False)
    test=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase5a1.py','-q','-p','no:cacheprovider'],cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace')
    (report/'tests.log').write_text(test.stdout+test.stderr,encoding='utf-8')
    if test.returncode:
        b.write(report/'failed_run.json',dict(status='FAILED_PREPARATION',reason='Lightweight tests failed'));raise RuntimeError(test.stdout+test.stderr)
    # Independently verify the sealed archive stream without extracting/reexecuting it.
    archive_verify(dest)
    b.write(report/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',inputs={n:b.sha(payload/n) for n in b.read(payload/'dataset_upload_manifest.json')['files']},files=b.files(report)))
    return b.read(report/'package_manifest.json')


def archive_verify(dest):
    dest=Path(dest);info=b.read(dest/'zip_checksum.json');path=dest/'weather_ai_phase5a1_input.zip'
    if b.sha(path)!=info['sha256'] or path.stat().st_size!=info['bytes']:raise ValueError('Input ZIP checksum')
    with zipfile.ZipFile(path) as z:
        m=json.loads(z.read('dataset_upload_manifest.json'));expected=set(m['files'])|{'dataset_upload_manifest.json'}
        if set(z.namelist())!=expected or len(z.namelist())!=len(expected):raise ValueError('Input ZIP coverage/duplicates')
        for name,item in m['files'].items():
            b.safe_name(name);h=hashlib.sha256();count=0
            with z.open(name) as f:
                for block in iter(lambda:f.read(4*1024**2),b''):h.update(block);count+=len(block)
            if h.hexdigest()!=item['sha256'] or count!=item['bytes']:raise ValueError('Input ZIP payload checksum')
    return dict(status='VERIFIED',sha256=info['sha256'],files=len(m['files']))


def notebook(root=ROOT):
    cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.splitlines(keepends=True)))
    md('# Phase5A.1 — Chronological OOF\n\nPREPARED_FOR_KAGGLE. Generate base-model OOF only; no correction fit. Run top to bottom. GPU T4 recommended.\n\n'+(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8'))
    code('''from pathlib import Path
import os,sys,json,hashlib,zipfile,importlib.util,subprocess,shutil,time
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
INPUT_PATH=None
INSTALL_DEPENDENCIES=True
DEVICE='auto'
RUN_ID='phase5a1_oof_v1_20261122_run01'  # New ID for an independent repeat; same ID to resume checked checkpoint
MAX_NEW_FITS=None  # e.g. 21; completed heads/epochs retained, scope never dropped
MAX_NEW_EPOCHS=None  # e.g. 30; pause with downloadable checkpoint
CHECKPOINT_PATH=None  # /kaggle/input/.../phase5a1_*_checkpoint.zip from earlier session
WORKSPACE=Path('/kaggle/working/weather_ai_phase5a1_workspace_v2')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'),'Run on Kaggle'
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase5a1_input.zip'))
    if not choices:choices=[p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase')=='5A.1']
    if len(choices)!=1:raise RuntimeError('Attach exactly one prepared Phase5A.1 input or set INPUT_PATH: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input'))
def input_bytes(name):
    if INPUT_PATH.is_dir():return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z:return z.read(name)
input_meta=json.loads(input_bytes('dataset_upload_manifest.json'))
assert input_meta['phase']=='5A.1' and input_meta['handoff_version']==2,'Attach matching Phase5A.1 input handoff v2'
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='BOOT_HASH','Notebook/input bootstrap mismatch'
path=Path('/kaggle/working/weather_ai_phase5a1_bootstrap.py');path.write_bytes(module)
spec=importlib.util.spec_from_file_location('oof_bootstrap',path);bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
if DEVICE=='auto':
    try:
        probe=subprocess.run(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],capture_output=True,text=True)
        DEVICE='cuda' if probe.returncode==0 and probe.stdout.strip() else 'cpu'
    except FileNotFoundError:DEVICE='cpu'
assert DEVICE in ('cpu','cuda')
print('Device locked:',DEVICE,'free disk before install GiB:',round(shutil.disk_usage('/kaggle/working').free/1024**3,3))
'''.replace('BOOT_HASH',b.sha(root/'kaggle/weather_ai/phase2/pipeline.py')))
    md('## 0 — Environment and resource gate\n\nInternet On for binary packages only. Isolated runtime; no notebook kernel downgrade. RAM≥8GiB, disk≥10GiB after install/input. Guard prints measured values and writes failures; no manual threshold bypass.')
    code('''RUNTIME=Path('/kaggle/working/weather_ai_phase5a1_runtime_v1_'+DEVICE)
os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME);os.environ['PIP_NO_CACHE_DIR']='1'
req=input_bytes('kaggle/weather_ai/phase5a1/requirements_kaggle.txt').decode()
profile='torch==2.9.1+cu126\\n--extra-index-url https://download.pytorch.org/whl/cu126\\n' if DEVICE=='cuda' else 'torch==2.9.1+cpu\\n--extra-index-url https://download.pytorch.org/whl/cpu\\n'
PYTHON=bootstrap.prepare_runtime(req+'\\n'+profile,RUNTIME,allow_install=INSTALL_DEPENDENCIES)
WORKSPACE=bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
def worker(stage):
    args=['worker','--root',str(WORKSPACE),'--run-id',RUN_ID,'--stage',stage,'--device',DEVICE]
    if MAX_NEW_FITS is not None:args+=['--max-new-fits',str(MAX_NEW_FITS)]
    if MAX_NEW_EPOCHS is not None:args+=['--max-new-epochs',str(MAX_NEW_EPOCHS)]
    if CHECKPOINT_PATH is not None:args+=['--checkpoint',str(CHECKPOINT_PATH)]
    launch="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";sys.argv=['oof_worker']+"+repr(args)+";runpy.run_module('weather_ai.phase5a1.pipeline',run_name='__main__')"
    log=Path('/kaggle/working')/('phase5a1_'+stage+'.log')
    with log.open('a') as stream:
        process=subprocess.Popen([str(PYTHON),'-I','-u','-c',launch],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout:print(line,end='');stream.write(line);stream.flush()
        result=process.wait()
    if result:raise RuntimeError('Stage '+stage+' stopped (exit '+str(result)+'). Read printed reason. Keep checkpoint; do not label partial run complete.')
worker('preflight')
print((WORKSPACE/'kaggle/weather_ai/phase5a1/PROTOCOL.md').read_text())
''')
    for stage,title in [('smoke','1 — Engineering smoke; not scientific performance'),('lightgbm','2 — Full LightGBM OOF'),('tcn','3 — TCN OOF after LightGBM gate'),('consolidate','4 — Full coverage and lineage validation'),('evaluate','5 — Scientific diagnostics, bootstrap and figures'),('package','6 — Export complete results')]:
        md('## '+title)
        code("worker('"+stage+"')")
    md('Download weather_ai_phase5a1_results.zip and weather_ai_phase5a1_results_checksum.json. A pause/failure checkpoint is not a completed result. Reattach the original input plus checkpoint in a fresh session, set same RUN_ID/CHECKPOINT_PATH, rerun from top. Phase5A.2 must independently accept OOF before Phase5B; operational NO-GO.')
    b.write(root/FOLDER/'weather_ai_phase5a1.ipynb',dict(cells=cells,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3')),nbformat=4,nbformat_minor=5))


def checkpoint(out, root, reason):
    out=Path(out);b.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',reason=reason,at=stamp()))
    name=Path('/kaggle/working')/(out.name+'_checkpoint_'+str(time.time_ns())+'.zip')
    # Includes only committed artifacts and diagnostic/failure logs; partial dirs excluded.
    inventory=b.files(out)
    with zipfile.ZipFile(name,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        accepted={n:i for n,i in inventory.items() if not any('.partial' in x for x in Path(n).parts) and n not in ['checkpoint_manifest.json','experiment_manifest.json','completion.json']
                  and not n.startswith(('oof_raw/','diagnostic_baselines/'))}
        for n in accepted:z.write(out/n,n)
        z.writestr('checkpoint_manifest.json',json.dumps(dict(kind='PHASE5A1_CHECKPOINT_NOT_COMPLETE',run_id=out.name,
            input_manifest_sha256=b.sha(Path(root)/'dataset_upload_manifest.json'),files=accepted,
            omitted_regenerable_names=[n for n in inventory if n.startswith(('oof_raw/','diagnostic_baselines/'))],
            restore_requires_consolidation=True)))
    info=dict(path=str(name),bytes=name.stat().st_size,sha256=b.sha(name),status='PAUSED_OR_FAILED_NOT_COMPLETE')
    b.write(name.with_suffix('.checksum.json'),info);print(json.dumps(info),flush=True)
    return info


def restore(archive,out,root):
    if out.exists():
        if not (out/'protocol_lock.json').is_file():raise ValueError('Existing output is not a resumable run')
        return
    with zipfile.ZipFile(archive) as z:
        m=json.loads(z.read('checkpoint_manifest.json'))
    if m['kind']!='PHASE5A1_CHECKPOINT_NOT_COMPLETE' or m['run_id']!=out.name or m['input_manifest_sha256']!=b.sha(Path(root)/'dataset_upload_manifest.json'):
        raise ValueError('Checkpoint belongs to another run/input')
    b.extract_safe(archive,out)
    b.check_files(out,m['files'],'checkpoint_manifest.json')
    (out/'checkpoint_manifest.json').unlink()
    # No fit/forecast information is dropped. Large deterministic long-form copies
    # are reconstructed by consolidation from committed NPY predictions and sources.
    for name in ['consolidation_complete.json','evaluation_complete.json']:
        if (out/name).exists():(out/name).unlink()


def worker(args):
    require_kaggle(args.root)
    os.environ['MPLBACKEND']='Agg';os.environ['CUBLAS_WORKSPACE_CONFIG']=':4096:8'
    root=Path(args.root);input_verify(root);cfg=b.read(root/FOLDER/'config.json');out=output(root,args.run_id)
    if args.checkpoint:restore(args.checkpoint,out,root)
    from training.weather_ai_oof import experiment as e
    from training.weather_ai_oof import evaluation as ev
    if (out/'experiment_manifest.json').exists():raise ValueError('Completed result is sealed; start a new run ID instead of rerunning stages')
    try:
        e.initialize(root,out,cfg,args.device)
        if args.stage=='preflight':
            info=e.preflight(root,out,cfg,args.device)
            test=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase5a1.py','-q','-p','no:cacheprovider'],cwd=root,capture_output=True,text=True)
            (out/'sources/kaggle_tests.log').write_text(test.stdout+test.stderr,encoding='utf-8')
            if test.returncode:raise RuntimeError('Kaggle software tests failed: '+test.stdout[-6000:])
            print(json.dumps(info),flush=True);return
        budgets=e.Budgets(cfg,args.max_new_fits,args.max_new_epochs)
        if args.stage=='smoke':e.smoke(root,out,cfg,budgets)
        elif args.stage=='lightgbm':e.lightgbm(root,out,cfg,budgets)
        elif args.stage=='tcn':e.tcn(root,out,cfg,budgets,args.device)
        elif args.stage=='consolidate':e.consolidate(root,out,cfg)
        elif args.stage=='evaluate':ev.evaluate(root,out,cfg)
        elif args.stage=='package':
            needed=sum(i['bytes'] for i in b.files(out).values())+1024**3
            if shutil.disk_usage('/kaggle/working').free<needed:
                raise e.Pause('Insufficient export disk; checkpoint retains scientific model/forecast state; Parquet is regenerable')
            ev.package(root,out,cfg)
            target=Path('/kaggle/working/weather_ai_phase5a1_results.zip')
            info=b.archive(out,target);b.write(target.with_name('weather_ai_phase5a1_results_checksum.json'),info)
            print(json.dumps(info),flush=True)
        print('Stage completed:',args.stage,flush=True)
    except e.Pause as error:
        checkpoint(out,root,str(error));raise SystemExit(75)
    except BaseException:
        if out.exists():
            b.write(out/'failures'/f'{time.time_ns()}.json',dict(stage=args.stage,at=stamp(),traceback=traceback.format_exc(),status='FAILED',
                current_job=b.read(out/'current_job.json') if (out/'current_job.json').exists() else None))
            checkpoint(out,root,'Failure; inspect traceback, resume only after cause resolved with same locked protocol')
        raise


def trusted_handoff(root,out):
    root=Path(root);actual=b.sha(Path(out)/'sources/input_manifest.json')
    candidates=sorted((root/'.runtime/weather_ai_kaggle').glob('phase5a1_upload_*/payload'))
    for candidate in candidates:
        if b.sha(candidate/'dataset_upload_manifest.json')!=actual:continue
        m=b.read(candidate/'dataset_upload_manifest.json')
        from pipelines.weather.oof_acceptance import verify_validator_revision
        verify_validator_revision(root,candidate,m)
        for name in CODE+[str(FOLDER/'config.json').replace('\\','/')]:
            pin=m['files'][name]
            if b.sha(candidate/name)!=pin['sha256']:
                raise ValueError('Unsupported local trusted source version: '+name)
            if b.sha(Path(out)/'sources/code_snapshot'/name)!=pin['sha256']:
                raise ValueError('Result source snapshot differs')
        archive_verify(candidate.parent)
        return candidate
    raise ValueError('No trusted locally sealed handoff matches result; never execute downloaded Python')


def validate_result(out,root=ROOT):
    """Structural OOF/reference/receipt verification, then tiny saved-weight smoke.

    Does not recompute full scientific forecast metrics or fit any parameter.
    """
    import numpy as np
    import pandas as pd
    from PIL import Image
    out=Path(out);root=Path(root);m=b.read(out/'experiment_manifest.json')
    if m['status']!='OOF_GENERATED_PENDING_PHASE5A2' or m['experiment_id']!=EXPERIMENT or m['dataset']!=DATASET or (out/'RUN_INCOMPLETE.json').exists():
        raise ValueError('Incomplete OOF results')
    if m['input_manifest_sha256']!=b.sha(out/'sources/input_manifest.json') or m['run_id']!=b.read(out/'run_identity.json')['run_id']:
        raise ValueError('Manifest input/run identity differs')
    b.check_files(out,m['files'],'experiment_manifest.json')
    source=trusted_handoff(root,out);cfg=b.read(source/FOLDER/'config.json')
    if b.read(out/'config.json')!=cfg:raise ValueError('Result config differs')
    # Trusted local implementations only; run structural streaming validation, no fitting.
    from training.weather_ai_oof import experiment as e
    summary=e.verify_materialized(source,out,cfg,local=True)
    index=pd.read_csv(out/'figure_index.csv')
    if len(index)!=10 or set(index.status)!= {'VERIFIED'}:raise ValueError('Missing scientific figure families')
    for row in index.itertuples():
        with Image.open(out/b.safe_name(row.path)) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299:raise ValueError('Figure format/DPI')
        if b.sha(out/b.safe_name(row.source_csv))!=row.source_sha256:raise ValueError('Figure CSV source hash')
    tests=(out/'sources/kaggle_tests.log').read_text(encoding='utf-8')
    if 'failed' in tests.lower() or 'passed' not in tests:raise ValueError('Kaggle tests not accepted')
    reproduction=b.read(out/'reproduction.json')
    if reproduction['status']!='VERIFIED' or not reproduction['tables_equal'] or not reproduction['png_equal']:
        raise ValueError('Kaggle replay not verified')
    fixtures=e.fixture_check(source,out,cfg)
    if protected(root)!=b.read(source/'oof_inputs/protection_guard.json'):raise ValueError('Production/pilot changed')
    return dict(status='RESULTS_IMPORTED_AND_STRUCTURALLY_VERIFIED_PENDING_PHASE5A2',**summary,fixtures=fixtures,
        independent_full_metric_recomputation=False,operational='NO_GO',correction_training='NO_GO_PENDING_PHASE5A2')


def import_result(root,archive,sidecar,dry_run=False):
    root=Path(root);archive=Path(archive);info=b.read(sidecar)
    if b.sha(archive)!=info['sha256'] or archive.stat().st_size!=info['bytes']:raise ValueError('Result ZIP/sidecar mismatch')
    before=protected(root)
    staging=root/'.runtime/weather_ai_kaggle/import_phase5a1';staging.mkdir(parents=True,exist_ok=True)
    pending=None
    with tempfile.TemporaryDirectory(prefix='review_',dir=staging) as tmp:
        out=Path(tmp);b.extract_safe(archive,out)
        # All Python stays data. Imports above resolve exclusively trusted repository code.
        result=validate_result(out,root)
        run=b.read(out/'run_identity.json')['run_id'];target=output(root,run)
        if not dry_run:
            if target.exists():raise FileExistsError('Immutable imported experiment already exists')
            pending=staging/('commit_'+str(time.time_ns()));shutil.copytree(out,pending)
        if before!=protected(root):raise ValueError('Protected state changed during import')
    # Receipt/official directory are committed only AFTER temporary cleanup PASS.
    if Path(tmp).exists():raise ValueError('Import temporary cleanup incomplete')
    if before!=protected(root):raise ValueError('Protected state changed before commit')
    if not dry_run:
        from pipelines.weather.oof_acceptance import validator_hashes
        b.write(pending/'import_receipt.json',dict(**result,at=stamp(),archive_sha256=info['sha256'],archive_bytes=info['bytes'],
            original_manifest_sha256=b.sha(pending/'experiment_manifest.json'),temporary_cleanup='PASS',validator_code_sha256=validator_hashes(root)))
        target.parent.mkdir(parents=True,exist_ok=True);pending.replace(target)
    return dict(**result,dry_run=dry_run,path=str(target),temporary_cleanup='PASS')


def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument('command',choices=['notebook','prepare','verify-input','worker','import'])
    p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--run-id',default=EXPERIMENT+'_run01')
    p.add_argument('--stage',choices=['preflight','smoke','lightgbm','tcn','consolidate','evaluate','package'])
    p.add_argument('--device',choices=['cpu','cuda'],default='cpu');p.add_argument('--max-new-fits',type=int);p.add_argument('--max-new-epochs',type=int)
    p.add_argument('--checkpoint',type=Path);p.add_argument('--archive',type=Path);p.add_argument('--sidecar',type=Path);p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    if a.command=='notebook':notebook(a.root);r=dict(status='NOTEBOOK_PREPARED')
    elif a.command=='prepare':r=prepare(a.root)
    elif a.command=='verify-input':r=archive_verify(a.root/UPLOAD)
    elif a.command=='worker':
        if not a.stage:p.error('--stage required')
        worker(a);return
    else:
        if not a.archive or not a.sidecar:p.error('--archive and --sidecar required')
        r=import_result(a.root,a.archive,a.sidecar,a.dry_run)
    print(json.dumps(r,ensure_ascii=False))


if __name__=='__main__':
    main()

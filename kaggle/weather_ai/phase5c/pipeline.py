"""Immutable Phase5C handoff, Kaggle stages and trusted local result import.

Local entry points perform packaging/security/QC and tiny saved-weight fixtures.
No local full inference, scoring, bootstrap, fitting or scientific PNG rendering.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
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
import threading
import time
import traceback
import zipfile

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[3]
for p in [ROOT,ROOT/'kaggle']:
    if str(p) not in sys.path:sys.path.insert(0,str(p))
from weather_ai.phase2 import pipeline as b
from training.weather_ai_transfer import experiment as e
from training.weather_ai_transfer import evaluation as v

FOLDER=Path('kaggle/weather_ai/phase5c')
READINESS=Path('reports/weather_ai/phase5c_readiness/post5b_transfer_phase6_readiness_v1_20261123')
P2=Path('reports/weather_ai/phase2/phase2_kaggle_v2_20261122')
P3=Path('reports/weather_ai/phase3/phase3_kaggle_v1_20261122')
P5=Path('reports/weather_ai/phase5b/phase5b_correction_v2_20261123_run01')
CANONICAL=Path('data/weather/research/era5_state')/b.DATASET
PREPARATION=Path('reports/weather_ai/phase5c_preparation/phase5c_handoff_v2_20261123')
UPLOAD=Path('.runtime/weather_ai_kaggle/phase5c_upload_v2_20261123')
CODE=[str(FOLDER/'pipeline.py').replace('\\','/'),'training/weather_ai_transfer/experiment.py',
      'training/weather_ai_transfer/evaluation.py','training/weather_ai_correction/experiment.py',
      'training/weather_ai_correction/evaluation.py','kaggle/weather_ai/phase2/pipeline.py','tests/test_weather_ai_phase5c.py']
STAGES=['preflight','smoke','predict','metrics','bootstrap','shift','report','package']


def valid_id(name):
    if not re.fullmatch(r'[A-Za-z0-9_-]+',name):raise ValueError('Unsafe run ID')
    return name


def config(root):return b.read(Path(root)/FOLDER/'config.json')


def environment():
    return dict(python=sys.version,executable=sys.executable,platform=platform.platform(),utc=b.stamp(),
        packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata['Name']},
        command=sys.argv,seed_policy='20261123 plus SHA256 comparison key; no training seeds used',
        base_inference='cached forecasts; TCN three optimization seeds checked; not recomputed base-model latency')


def guard(root):
    from pipelines.weather.correction_readiness import protective_snapshot
    return protective_snapshot(Path(root))


def roadmap():
    return [('0','Data Audit','COMPLETED'),('1','ERA5 Surface','COMPLETED'),('2','LightGBM','COMPLETED offline'),
        ('2B','Rain/SSR','COMPLETED offline'),('2C','Rain Policy/Calibration','COMPLETED offline'),('3','Surface TCN','COMPLETED offline'),
        ('3B','RAW/AI benchmark','COMPLETED offline; MOSV14 lineage BLOCKED'),('4A','Multi-level readiness','COMPLETED'),
        ('4A.1','CDS pressure pilot','PAUSED_WAITING_FOR_CDS'),('4B','Multi-level Kaggle training','PENDING DATA'),
        ('4C','Aurora','CONDITIONAL NO-GO'),('5A','Correction readiness','COMPLETED'),('5A.1','OOF generation','ACCEPTED retrospective'),
        ('5A.2','OOF acceptance','COMPLETED'),('5B','Correction','COMPLETED offline; no blanket gains'),
        ('5C','Frozen final-model transfer','CURRENT PREPARATION; no transfer results yet'),
        ('6','Probabilistic P10/P50/P90, occurrence/amount, Brier/CRPS/coverage/calibration','PREPARATION GO; full experiments not GO'),
        ('7','Final RAW/MOSV14/AI benchmark','PLANNED'),('8','Initial state/ERA5T/MLOps/retraining/self-host','PLANNED')]


def checked_archive(path, expected=None, max_bytes=10*1024**3):
    """Read-only validation before extraction; Windows collisions and ZIP bombs fail."""
    with zipfile.ZipFile(path) as z:
        seen=set();total=0
        if len(z.infolist())>10000:raise ValueError('Archive entry-count limit')
        for item in z.infolist():
            name=b.safe_name(item.orig_filename.rstrip('/'))
            if item.is_dir():raise ValueError('Only regular payload files allowed')
            mode=item.external_attr>>16
            import stat
            if stat.S_ISLNK(mode) or stat.S_IFMT(mode) not in (0,stat.S_IFREG):raise ValueError('Archive link/special entry')
            if name.casefold() in seen:raise ValueError('Duplicate/case-colliding archive entries')
            seen.add(name.casefold());total+=item.file_size
            if name.endswith('.json') and item.file_size>16*1024**2:raise ValueError('JSON metadata exceeds bounded parse size')
            if total>max_bytes or item.file_size>max_bytes or (item.file_size>1024**2 and item.file_size/max(1,item.compress_size)>1000):
                raise ValueError('Archive decompression bounds')
        if expected is not None and seen!={b.safe_name(k).casefold() for k in expected}:raise ValueError('Exact archive allowlist mismatch')
    return total


def archive_outputs(folder,target):
    """Store NPY verbatim: valid all-one masks must not trigger ZIP-bomb guards.

    Export/checkpoint budgets use uncompressed upper bounds. Scientific arrays
    remain unchanged and can be extracted by the existing strict safe reader.
    """
    folder,target=Path(folder),Path(target)
    if target.exists():raise FileExistsError(target)
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4,allowZip64=True) as z:
        for name in b.files(folder):
            z.write(folder/name,name,compress_type=zipfile.ZIP_STORED if name.endswith('.npy') else zipfile.ZIP_DEFLATED)
    checked_archive(target)
    return dict(path=str(target),bytes=target.stat().st_size,sha256=b.sha(target))


def input_info(root, exact=False):
    root=Path(root);m=b.read(root/'dataset_upload_manifest.json')
    if (m['phase'],m['handoff_version'],m['dataset'])!=('5C',2,b.DATASET):raise ValueError('Attach Phase5C input v2, not earlier handoff')
    if exact:b.check_files(root,m['files'],'dataset_upload_manifest.json')
    else:
        for name,item in m['files'].items():
            p=root/b.safe_name(name)
            if p.is_symlink() or p.stat().st_size!=item['bytes'] or b.sha(p)!=item['sha256']:raise ValueError('Input checksum: '+name)
    cfg=config(root)
    if cfg['streams']!=e.STREAMS or cfg['roles']!=dict(zip(e.ROLES,[1404,2124])):raise ValueError('Frozen experiment scope')
    binding=b.read(root/'inputs/bindings.json')
    if len(binding['B2_heads'])!=7 or len(binding['TCN_seeds'])!=3 or len(binding['corrections'])!=14:raise ValueError('Frozen checkpoint counts')
    registry=b.read(root/'inputs/evidence/phase2_registry.json')
    for target,head in zip(e.CHANNELS,binding['B2_heads']):
        if head['record']!=registry['heads']['B2_selected__'+target] or b.sha(root/head['path'])!=head['record']['sha256']:
            raise ValueError('Target-specific final B2 binding/scaler/transform')
    tcn=b.read(root/'inputs/evidence/phase3_registry.json')
    if tcn['selected_seed_ids']!=[f'L28_huber_s{s}' for s in [20261122,20261123,20261124]]:raise ValueError('Three fixed TCN seeds')
    for seed in binding['TCN_seeds']:
        if seed['record']!=tcn['models'][seed['id']] or b.sha(root/seed['path'])!=seed['record']['sha256']:raise ValueError('Final TCN weights')
    lock=b.read(root/'inputs/correction/selection_lock.json')
    for alias in e.ALIASES.values():
        if lock['models'][alias]['selected']!='M4_M3_l1' or lock['models'][alias]['M3_selected']!='M3_l1':raise ValueError('Frozen selection lock')
    for item in binding['corrections']:
        receipt=b.read(root/item['receipt'])
        if (receipt['features']!=e.feature_names() or receipt['model_sha256']!=b.sha(root/item['path'])
                or receipt['fit_origin_hash']!=lock['fit_origin_hash'] or receipt['objective']!='regression_l1'):
            raise ValueError('Frozen correction lineage/semantics')
        header=next(x for x in (root/item['path']).read_text(encoding='utf-8').splitlines() if x.startswith('feature_names='))
        if header.split('=',1)[1].split()!=e.feature_names():raise ValueError('Model text feature order')
    with e.FinalTransferView(root) as view:
        for role in e.ROLES:
            h=view.origins[role]
            if e.identity(h)!=m['cohorts'][role]:raise ValueError('Immutable cohort identity')
            with ExitStack() as stack:
                seeds=[stack.enter_context(e.frozen.mapped(root/f'inputs/final/{role}/seed_{s}.npy')) for s in [20261122,20261123,20261124]]
                for j in range(0,len(h),16):
                    oh=h[j:j+16];ref=view.reference(oh)
                    if not np.array_equal(view.array(role,'reference')[j:j+len(oh)],ref):raise ValueError('Exact canonical reference identity')
                    for base in e.BASES:
                        a=view.array(role,base)[j:j+len(oh)]
                        if not np.isfinite(a).all():raise ValueError('Missing final base values')
                    if not np.array_equal(e.seed_mean([s[j:j+len(oh)] for s in seeds]),view.array(role,'TCN_ensemble')[j:j+len(oh)]):
                        raise ValueError('Three-seed arithmetic mean identity')
            for base in e.BASES:
                for oi in [0,len(h)//2,len(h)-1]:e.probe(view,h[oi],view.array(role,base)[oi:oi+1])
    return dict(status='VERIFIED',files=len(m['files']),cohorts=m['cohorts'],origins=3528,features=237,checkpoint_count=24,
        scope='hashes/identities/cache QC/feature probes only; no model inference or losses')


def prepare(root):
    root=Path(root);upload=root/UPLOAD;report=root/PREPARATION
    if upload.exists() or report.exists():raise FileExistsError('Immutable handoff already exists; verify it or use a new version')
    before=guard(root);upload.mkdir(parents=True);payload=upload/'payload';payload.mkdir();report.mkdir(parents=True)
    (report/'RUN_INCOMPLETE').write_text('Preparation not yet sealed',encoding='utf-8')
    source_rows=[];known=b.read(root/READINESS/'input_hashes.json')
    # Verify the sealed readiness report without changing it.
    rm=b.read(root/READINESS/'experiment_manifest.json')
    for name,item in rm['files'].items():
        if b.sha(root/READINESS/name)!=item['sha256']:raise ValueError('Sealed readiness report changed: '+name)
    manifests={phase:b.read(root/path/'experiment_manifest.json')['files'] for phase,path in [('p2',P2),('p3',P3),('p5',P5)]}
    def copy(src,dst,phase=None):
        src=Path(src);dst=b.safe_name(str(dst).replace('\\','/'));path=root/src
        digest=b.sha(path)
        key=src.as_posix()
        if key in known and digest!=known[key]['sha256']:raise ValueError('Readiness source hash mismatch: '+key)
        if phase:
            parent={'p2':P2,'p3':P3,'p5':P5}[phase];item=manifests[phase][src.relative_to(parent).as_posix()]
            if item['sha256']!=digest or item['bytes']!=path.stat().st_size:raise ValueError('Original artifact manifest mismatch: '+key)
        dest=payload/dst;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
        source_rows.append(dict(source=key,path=dst,bytes=path.stat().st_size,sha256=digest,status='VERIFIED'))
    for name in ['states.npy','valid_hour.npy','qc.npy','schema.json','manifest.json','normalization.json','sources.json','lineage.npy','raw_lineage.parquet','time_metadata.parquet']:
        copy(CANONICAL/name,'inputs/canonical/'+name)
    for name in CODE+[(FOLDER/'config.json').as_posix(),(FOLDER/'requirements_kaggle.txt').as_posix(),(FOLDER/'README_KAGGLE.md').as_posix()]:copy(name,name)
    for name in ['AGENTS.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:copy(name,'inputs/evidence/'+Path(name).name)
    for name in ['final_transfer_protocol.md','final_checkpoint_inventory.csv','frozen_correction_inventory.csv','final_prediction_inventory.csv',
            'feature_adapter_probes.csv','feature_contract_comparison.csv','resource_budget.csv','experiment_manifest.json','results_report.md','roadmap.md']:
        copy(READINESS/name,'inputs/evidence/readiness/'+name)
    for phase,path in [('p2',P2),('p3',P3),('p5',P5)]:
        for name in ['import_receipt.json','completion.json','config.json','experiment_manifest.json']:
            copy(path/name,f'inputs/evidence/{phase}_{name}',None if name in ['import_receipt.json','experiment_manifest.json'] else phase)
    for path in [Path('reports/weather_ai/phase5a/phase5a_readiness_v4_20261122/handoff.md'),
            Path('reports/weather_ai/phase5a1/phase5a1_oof_v1_20261122_run01/completion.json'),
            Path('reports/weather_ai/phase5a2/phase5a2_acceptance_v1_20261123/acceptance_receipt.json'),
            Path('reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122/import_receipt.json')]:
        copy(path,'inputs/evidence/prior/'+path.parent.name+'__'+path.name)
    binding=dict(B2_heads=[],TCN_seeds=[],corrections=[],feature_names=e.feature_names(),
        transfer_aliases=e.ALIASES,base_forecast_mode='CACHED; physical units after final adapter inverse transforms; no recomputation of base models')
    for phase,path in [('p2',P2),('p3',P3)]:
        copy(path/'models/model_registry.json',f'inputs/evidence/{"phase2" if phase=="p2" else "phase3"}_registry.json',phase)
        copy(path/'models/inference_contract.json',f'inputs/evidence/{phase}_inference_contract.json',phase)
    registry=b.read(root/P2/'models/model_registry.json')
    for target in e.CHANNELS:
        record=registry['heads']['B2_selected__'+target];dest='inputs/final_models/B2/'+Path(record['artifact']).name
        copy(P2/record['artifact'],dest,'p2');binding['B2_heads'].append(dict(target=target,path=dest,record=record))
    registry=b.read(root/P3/'models/model_registry.json')
    for sid in registry['selected_seed_ids']:
        record=registry['models'][sid];dest='inputs/final_models/TCN/'+Path(record['weights']).name
        copy(P3/'models'/record['weights'],dest,'p3');binding['TCN_seeds'].append(dict(id=sid,path=dest,record=record))
    for name in ['selection_lock.json','config.json','models/selection_scales.json']:
        copy(P5/name,'inputs/correction/'+name,'p5')
    for base in e.BASES:
        for target in e.CHANNELS:
            prefix=f'models/{e.ALIASES[base]}/M3_l1/{target}'
            for name in ['model.txt','receipt.json','learning_curve.csv']:copy(P5/prefix/name,'inputs/correction/'+prefix+'/'+name,'p5')
            binding['corrections'].append(dict(base=base,target=target,path='inputs/correction/'+prefix+'/model.txt',receipt='inputs/correction/'+prefix+'/receipt.json'))
        copy(P5/f'fixtures_{e.ALIASES[base]}.npz',f'inputs/fixtures/{base}.npz','p5')
        copy(P5/f'predictions/fit/{e.ALIASES[base]}__M0.npy',f'inputs/shift/{base}.npy','p5')
    copy(P5/'predictions/fit/origin_hour.npy','inputs/shift/origin_hour.npy','p5')
    b.write(payload/'inputs/bindings.json',binding)
    cohorts={}
    for role,split in zip(e.ROLES,['validation','test']):
        h=pd.read_parquet(root/P2/f'predictions/origins_{split}.parquet').origin_hour.to_numpy(dtype=np.int64)
        if not np.array_equal(h,pd.read_parquet(root/P3/f'predictions/origins_{split}.parquet').origin_hour.to_numpy(dtype=np.int64)):raise ValueError('Final intersection differs')
        np.save(payload/f'inputs/final_{split}_origins.npy',h,allow_pickle=False)
        dest=payload/f'inputs/final/{role}';dest.mkdir(parents=True)
        (payload/f'inputs/final_{split}_origins.npy').replace(dest/'origin_hour.npy');cohorts[role]=e.identity(h)
        for source,model in [(f'B2_selected__{split}','B2_selected'),(f'reference_{split}','reference'),(f'B0_daily__{split}','DailyPersistence'),(f'B1__{split}','Climatology')]:
            copy(P2/f'predictions/{source}.npy',f'inputs/final/{role}/{model}.npy','p2')
        copy(P2/f'predictions/origins_{split}.parquet',f'inputs/evidence/origins_{split}.parquet','p2')
        copy(P3/f'predictions/TCN_ensemble__{split}.npy',f'inputs/final/{role}/TCN_ensemble.npy','p3')
        for seed in [20261122,20261123,20261124]:copy(P3/f'predictions/L28_huber_s{seed}__{split}.npy',f'inputs/final/{role}/seed_{seed}.npy','p3')
    v.save_csv(payload/'inputs/source_inventory.csv',source_rows)
    measured=sum(p.stat().st_size for p in payload.rglob('*') if p.is_file())
    output=3528*60*7*18*(10*4+8)+3528*60*7*18 # masks
    # Conservative includes shift raw arrays, bootstrap identities, staging chunks,
    # export/checkpoint duplication, reports and a 2GiB safety reserve.
    budget=dict(input_payload_bytes_before_manifest=measured,prediction_reference_mask_bytes=output,
        minimum_available_ram_gib=8,threads=4,session_hours=6,
        free_disk_after_materialization_bytes=int(3*(output+1024**3)+2*1024**3),
        estimate='3x(output+1GiB shift/bootstrap/reports) for final/staging/export-or-checkpoint +2GiB safety; NPY stored without ZIP deflate to retain strict decompression guard',
        true_peak_ram=None,true_peak_disk=None,runtime_seconds=None)
    b.write(payload/'inputs/resource_budget.json',budget)
    m=dict(phase='5C',handoff_version=2,dataset=b.DATASET,status='PREPARED_FOR_KAGGLE',cohorts=cohorts,created_utc=b.stamp(),
        files=b.files(payload),resource_budget=budget,readiness_manifest_sha256=b.sha(root/READINESS/'experiment_manifest.json'))
    b.write(payload/'dataset_upload_manifest.json',m)
    result=input_info(payload,exact=True);b.write(report/'input_verification.json',result)
    info=b.archive(payload,upload/'weather_ai_phase5c_input.zip');b.write(upload/'input_checksum.json',info)
    notebook(root,info,b.sha(payload/'dataset_upload_manifest.json'))
    b.write(report/'config.json',config(root));b.write(report/'environment.json',environment());b.write(report/'resource_budget.json',budget)
    b.write(report/'package.json',dict(**info,manifest_sha256=b.sha(payload/'dataset_upload_manifest.json')))
    v.save_csv(report/'source_inventory.csv',source_rows);v.save_csv(report/'roadmap.csv',roadmap(),['phase','content','status'])
    for name in CODE:
        dest=report/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,dest)
    for name in ['config.json','requirements_kaggle.txt','weather_ai_phase5c.ipynb','README_KAGGLE.md']:
        dest=report/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/FOLDER/name,dest)
    (report/'figures').mkdir();(report/'figures/README.md').write_text('NOT_AVAILABLE: preparation-only. Scientific PNGs are generated from actual Kaggle results, not locally.\n',encoding='utf-8')
    v.save_csv(report/'figure_index.csv',[dict(status='NOT_AVAILABLE',reason='Kaggle scientific execution has not run')])
    v.save_csv(report/'model_comparison.csv',[dict(status='NOT_AVAILABLE',reason='No Phase5C correction inference/evaluation locally')])
    v.save_csv(report/'processing_metrics.csv',[dict(metric=k,value=value,status='VERIFIED') for k,value in result.items() if isinstance(value,int)])
    (report/'methods_report.md').write_text('''# Phase5C handoff methods

**VERIFIED** preparation uses immutable source hashes, exact cache identity and
canonical QC; 237 feature probes are bitwise checked against frozen Phase5B.
No local model inference, metrics, bootstrap or scientific rendering. Run stages
on Kaggle only. Final B2 target-specific L/scalers and three TCN seed weights are
bound in inputs/bindings.json. Frozen correction M3_l1 predicts reference-minus-M0
in native units, without feature scaling. C1 projects Td/tp/SSR only. C0 is kept.
All ten streams use 1404/2124 fixed origins and exactly shared reference/masks.
Instant first four channels and trailing six-hour accumulated last three follow
canonical schema. ERA5 final initialization is retrospective with unknown latency.
No label enters features. No refit/tuning or test selection API is provided.
CI uses paired calendar blocks 30/60 days, 2000 replicates, recorded start-day
identities and stable hashed comparison seeds. Calendar gaps are empty days.
Undefined event denominators remain NA; all comparisons are nominal/unadjusted.
Shift features use four fixed lead/grid probes per origin, all target channels;
full residual diagnostics use fit2020–21 reference and final role/year/grid/groups.
This is descriptive shift, not causal proof or a newly fitted correction.
''',encoding='utf-8')
    (report/'results_report.md').write_text(f'''# Phase5C preparation results — 23/11/2026 Asia/Saigon

**VERIFIED:** {result['files']} input payload files checked; 3528 exact origins,
60 leads, 18 grid points, seven targets, ten streams, 237 native features.
Input ZIP bytes **{info['bytes']}**; SHA256 `{info['sha256']}`.
Model bindings and all copied source hashes are in source_inventory.csv and
inputs/bindings.json. Environment/source/config snapshots are retained here.

**PROPOSED:** Kaggle preflight → tests → two-origin smoke plus historical Phase5B
fixture → predict → metrics → bootstrap → shift → report/reproduction → package.
**NOT_AVAILABLE:** Kaggle smoke, transfer effects, runtime/peak resource, raw new
predictions and scientific PNGs. No training, full inference/evaluation locally.
Gate A is pending local test log/seal; Gate B/C/D have not passed.
Operational NO-GO, no promotion or MOSV14/RAG changes, no CDS resume, no soil.
''',encoding='utf-8')
    if guard(root)!=before:raise ValueError('Protected production/pilot changed')
    b.write(report/'protection_guard.json',dict(before=before,after=guard(root),status='PASS'))
    print(json.dumps(dict(package=info,verification=result,gate='PENDING_LOCAL_TEST_SEAL'),indent=2))


def verify_handoff(root):
    root=Path(root);upload=root/UPLOAD;meta=b.read(upload/'input_checksum.json');path=upload/'weather_ai_phase5c_input.zip'
    if path.stat().st_size!=meta['bytes'] or b.sha(path)!=meta['sha256']:raise ValueError('Input ZIP bytes/hash')
    m=b.read(upload/'payload/dataset_upload_manifest.json')
    checked_archive(path,set(m['files'])|{'dataset_upload_manifest.json'})
    with zipfile.ZipFile(path) as z:
        if hashlib.sha256(z.read('dataset_upload_manifest.json')).hexdigest()!=b.sha(upload/'payload/dataset_upload_manifest.json'):raise ValueError('Archive manifest')
        for name,item in m['files'].items():
            h=hashlib.sha256()
            with z.open(name) as f:
                for chunk in iter(lambda:f.read(4*1024**2),b''):h.update(chunk)
            if h.hexdigest()!=item['sha256']:raise ValueError('ZIP payload hash: '+name)
    for name in CODE+[str(FOLDER/'config.json').replace('\\','/')]:
        if b.sha(root/name)!=m['files'][name]['sha256']:raise ValueError('Trusted local code/config drift; prepare new version')
    return input_info(upload/'payload',exact=True)


def seal(root, test_log):
    root=Path(root);report=root/PREPARATION
    if (report/'experiment_manifest.json').exists():raise FileExistsError('Handoff preparation sealed')
    log=Path(test_log).read_text(encoding='utf-8')
    if not re.search(r'\d+ passed',log) or re.search(r'\d+ failed|ERROR collecting',log):raise ValueError('Passing test log required')
    verify_handoff(root);shutil.copyfile(test_log,report/'sources/test_log.txt')
    b.write(report/'gates.json',dict(A='PREPARED_FOR_KAGGLE',B='NOT_AVAILABLE; Kaggle smoke not run',
        C='NOT_AVAILABLE; no returned results',D='NOT_AVAILABLE; no transfer evaluation',operational='NO-GO'))
    text=(report/'results_report.md').read_text(encoding='utf-8').replace('Gate A is pending local test log/seal; Gate B/C/D have not passed.',
        'Gate A **PREPARED_FOR_KAGGLE**: local tests and archive verification PASS. Gate B/C/D have not passed. GO Kaggle preflight/smoke; full run only after smoke PASS.')
    (report/'results_report.md').write_text(text,encoding='utf-8');(report/'RUN_INCOMPLETE').unlink()
    b.write(report/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',utc=b.stamp(),files=b.files(report)))
    return dict(status='PREPARED_FOR_KAGGLE',verification='PASS',next='Upload Phase5C input v2 and matching notebook; no scientific result yet')


def budget(root,cfg):
    import psutil
    available=psutil.virtual_memory().available;disk=shutil.disk_usage(root).free
    required=b.read(Path(root)/'inputs/resource_budget.json')['free_disk_after_materialization_bytes']
    print(f'Available RAM {available/1024**3:.2f} GiB (need 8); free disk {disk/1024**3:.2f} GiB (reserve {required/1024**3:.2f})',flush=True)
    if available<8*1024**3 or disk<required:raise e.frozen.Pause('Insufficient measured resources; no scope reduction')
    return dict(available_ram_bytes=available,free_disk_bytes=disk,required_free_disk_bytes=required,utc=b.stamp())


def deadline():
    if time.time()>=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+3600)):raise e.frozen.Pause('Session deadline; checkpoint and resume same RUN_ID/input')


def smoke(root,out):
    scales=np.asarray(b.read(Path(root)/'inputs/correction/models/selection_scales.json')['scale'])
    tol=b.read(Path(root)/'inputs/correction/config.json')['fixture'];records=[];latency=[]
    with e.FinalTransferView(root) as view:
        for base in e.BASES:
            corrector=e.FrozenCorrector(root,base)
            # Original Phase5B fixture has genuine expected values, not self-generated truth.
            with np.load(Path(root)/f'inputs/fixtures/{base}.npz',allow_pickle=False) as old:
                oh=old['origin_hour'];m0=old['M0'];pred=corrector.predict(view,oh,m0)
                for arm,value in [('M3_l1',pred),('M4_M3_l1',e.frozen.project(pred))]:
                    expected=old[arm];err=float(np.max(np.abs(value-expected)/scales[None,None,:,None]))
                    if not np.allclose(value/scales[None,None,:,None],expected/scales[None,None,:,None],atol=tol['normalized_atol'],rtol=tol['normalized_rtol']):
                        raise ValueError('Original Phase5B frozen fixture outside unchanged tolerance')
                    records.append(dict(base=base,fixture='historical_Phase5B_'+arm,values=int(value.size),max_normalized_difference=err,status='PASS'))
            role=e.ROLES[0];h=np.array(view.origins[role][[0,-1]],dtype=np.int64);m0=np.array(view.array(role,base)[[0,-1]])
            probes=np.stack([e.probe(view,h[j],m0[j:j+1]) for j in range(2)])
            first=corrector.predict(view,h,m0);second=e.FrozenCorrector(root,base).predict(view,h,m0)
            if not np.array_equal(first,second):raise ValueError('Saved model reload/repeatability failed')
            arms=e.corrected_arms(first,m0);e.check_projection(arms['C0'],arms['C1'],arms['C2'],arms['C3'])
            if not np.array_equal(arms['C0'],m0):raise ValueError('M0 mutation')
            np.savez_compressed(Path(out)/f'smoke_{base}.npz',origin_hour=h,features=probes,raw_corrected=first,**arms)
            records.append(dict(base=base,fixture='fixed first/last2024; deterministic reload',values=int(first.size),max_normalized_difference=0,status='PASS'))
            for repeat in range(6):
                start=time.perf_counter();batch=np.array(view.array(role,base)[:1]);io=time.perf_counter()-start
                timings=[];start=time.perf_counter();corrector.predict(view,h[:1],batch,timings)
                if repeat:
                    latency.append(dict(base=base,repeat=repeat,batch_origins=1,threads=4,cache_read_seconds=io,
                        feature_seconds=sum(x['feature_seconds'] for x in timings),predict_seconds=sum(x['predict_seconds'] for x in timings),
                        total_seconds=time.perf_counter()-start+io,base_inference='CACHED; TCN mean not recomputed; warm OS cache; one warmup'))
    v.save_csv(Path(out)/'latency.csv',latency)
    b.write(Path(out)/'smoke_receipt.json',dict(status='KAGGLE_SMOKE_PASS',checks=records,fixture_tolerance=tol,
        base_inference='CACHED; preflight checked exact arithmetic mean of all three TCN seed caches; base checkpoints hashed, not recomputed',
        skill_claim=False))


def predict(root,out,cfg):
    root,out=Path(root),Path(out)
    with e.FinalTransferView(root) as view:
        for role in e.ROLES:
            folder=out/'predictions'/role;folder.mkdir(parents=True,exist_ok=True);h=view.origins[role]
            for name in ['origin_hour','reference','DailyPersistence','Climatology']:
                dest=folder/(name+'.npy');source=root/f'inputs/final/{role}/{name}.npy'
                if dest.exists():
                    if b.sha(dest)!=b.sha(source):raise ValueError('Immutable copied key/reference/baseline changed')
                else:shutil.copyfile(source,dest)
            mask=folder/'valid_mask.npy'
            if not mask.exists():np.save(mask,np.ones((len(h),60,7,18),dtype=bool),allow_pickle=False)
            for base in e.BASES:
                corrector=e.FrozenCorrector(root,base);m0=view.array(role,base);chunks=out/f'chunks/{role}/{base}';chunks.mkdir(parents=True,exist_ok=True)
                final_receipt=chunks/'consolidated.json'
                if final_receipt.exists():
                    for name,item in b.read(final_receipt)['files'].items():
                        if b.sha(folder/name)!=item['sha256']:raise ValueError('Consolidated arm changed during resume')
                    continue
                c0=folder/f'{base}__C0.npy'
                if not c0.exists():shutil.copyfile(root/f'inputs/final/{role}/{base}.npy',c0)
                if b.sha(c0)!=b.sha(root/f'inputs/final/{role}/{base}.npy'):raise ValueError('M0 cached byte identity')
                for j in range(0,len(h),16):
                    receipt=chunks/f'{j:05d}.json'
                    if receipt.exists():
                        for name,item in b.read(receipt)['files'].items():
                            if b.sha(chunks/name)!=item['sha256']:raise ValueError('Committed chunk corrupted')
                        continue
                    deadline();oh=h[j:j+16];timings=[];values=m0[j:j+len(oh)];io=time.perf_counter()
                    raw=corrector.predict(view,oh,values,timings);arms=e.corrected_arms(raw,values)
                    for arm in ['C1','C2','C3']:
                        dest=chunks/f'{j:05d}_{arm}.npy';tmp=dest.with_suffix('.partial')
                        with tmp.open('wb') as f:np.save(f,arms[arm],allow_pickle=False)
                        tmp.replace(dest)
                    names=[f'{j:05d}_{arm}.npy' for arm in ['C1','C2','C3']]
                    b.write(receipt,dict(origin_sha256=e.identity(oh),timings=timings,chunk_wall_seconds=time.perf_counter()-io,
                        files={name:dict(bytes=(chunks/name).stat().st_size,sha256=b.sha(chunks/name)) for name in names}))
                    print(f'{role} {base}: {j+len(oh)}/{len(h)} origins committed',flush=True)
                for arm in ['C1','C2','C3']:
                    dest=folder/f'{base}__{arm}.npy';tmp=dest.with_suffix('.partial')
                    a=np.lib.format.open_memmap(tmp,mode='w+',dtype=np.float32,shape=m0.shape)
                    try:
                        for j in range(0,len(h),16):
                            with e.frozen.mapped(chunks/f'{j:05d}_{arm}.npy') as part:a[j:j+len(part)]=part
                        a.flush()
                    finally:a._mmap.close()
                    tmp.replace(dest)
                b.write(final_receipt,dict(files={f'{base}__{arm}.npy':dict(sha256=b.sha(folder/f'{base}__{arm}.npy')) for arm in e.ARMS}))
                # Keep receipts/timing; remove only registered staging arrays under this resolved run directory.
                for p in chunks.glob('*.npy'):
                    if not p.resolve().is_relative_to(out.resolve()):raise ValueError('Unsafe staging cleanup')
                    p.unlink()
    records=[]
    for p in (out/'chunks').rglob('*.json'):
        r=b.read(p)
        for t in r.get('timings',[]):records.append(dict(role=p.parents[1].name,chunk=p.stem,**t))
    v.save_csv(out/'inference_runtime.csv',records)


def checkpoint(root,out):
    root,out=Path(root),Path(out);target=root.parent/'weather_ai_phase5c_checkpoint.zip'
    tmp=target.with_suffix('.partial')
    if tmp.exists():tmp.unlink()
    b.write(out/'checkpoint_identity.json',dict(input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'),run_id=out.name))
    b.write(out/'checkpoint_manifest.json',dict(files=b.files(out,exclude=('checkpoint_manifest.json',))))
    archive_outputs(out,tmp);tmp.replace(target)
    info=dict(path=str(target),bytes=target.stat().st_size,sha256=b.sha(target));b.write(target.with_suffix('.json'),info)
    print('CHECKPOINT '+json.dumps(info),flush=True)


def restore(root,out,archive):
    if out.exists():raise FileExistsError('Restore only to absent run; existing workspace resumes in place')
    checked_archive(archive,max_bytes=8*1024**3)
    with zipfile.ZipFile(archive) as z:
        r=json.loads(z.read('checkpoint_identity.json'))
        if r!=dict(input_manifest_sha256=b.sha(Path(root)/'dataset_upload_manifest.json'),run_id=out.name):raise ValueError('Checkpoint input/RUN_ID mismatch')
        manifest=json.loads(z.read('checkpoint_manifest.json'))
        checked_archive(archive,set(manifest['files'])|{'checkpoint_manifest.json'},max_bytes=8*1024**3)
    b.extract_safe(archive,out)
    b.check_files(out,manifest['files'],'checkpoint_manifest.json')


def worker(root,run_id,stage,checkpoint_path=None):
    root=Path(root).resolve();e.require_kaggle(root);out=root/'runs'/valid_id(run_id);cfg=config(root)
    if checkpoint_path:restore(root,out,checkpoint_path)
    out.mkdir(parents=True,exist_ok=True);(out/'stages').mkdir(exist_ok=True);(out/'runtime').mkdir(exist_ok=True)
    binding=dict(input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'),config_sha256=b.sha(root/FOLDER/'config.json'),run_id=run_id)
    identity=out/'run_identity.json'
    if identity.exists() and b.read(identity)!=binding:raise ValueError('Run belongs to different immutable input/config')
    b.write(identity,binding)
    for previous in STAGES[:STAGES.index(stage)]:
        marker=out/'stages'/f'{previous}.json'
        if not marker.exists():raise ValueError('Required stage not committed: '+previous)
        for name,item in b.read(marker)['files'].items():
            if b.sha(out/name)!=item['sha256']:raise ValueError('Committed stage hash changed: '+name)
    marker=out/'stages'/f'{stage}.json'
    if marker.exists():
        for name,item in b.read(marker)['files'].items():
            if b.sha(out/name)!=item['sha256']:raise ValueError('Committed result checksum')
        print('Committed stage verified; skipping: '+stage,flush=True);return
    if stage=='package':
        return export(root,out)
    if (out/'experiment_manifest.json').exists():raise ValueError('Sealed result; only immutable package rerun is allowed')
    # Conservative initial budget; later stages count already materialized predictions as consumed reserve.
    initial=b.read(root/'inputs/resource_budget.json')['free_disk_after_materialization_bytes']
    existing=sum(p.stat().st_size for p in out.rglob('*') if p.is_file())
    import psutil
    free=shutil.disk_usage(root).free
    needed=max(2*1024**3,initial-existing)
    print(f'RAM {psutil.virtual_memory().available/1024**3:.2f}GiB; disk {free/1024**3:.2f}GiB; remaining reserve {needed/1024**3:.2f}GiB',flush=True)
    if psutil.virtual_memory().available<8*1024**3 or free<needed:raise e.frozen.Pause('Resources below locked reserve; no scope reduction')
    deadline();before=b.files(out);start=time.perf_counter();stop=threading.Event();samples=[]
    def sample():
        process=psutil.Process()
        while not stop.is_set():
            samples.append(dict(elapsed_seconds=time.perf_counter()-start,rss_bytes=process.memory_info().rss,
                available_ram_bytes=psutil.virtual_memory().available,free_disk_bytes=shutil.disk_usage(root).free));stop.wait(2)
    thread=threading.Thread(target=sample,daemon=True);thread.start()
    try:
        if stage=='preflight':
            proof=input_info(root);b.write(out/'preflight.json',dict(**proof,resources=budget(root,cfg)))
            b.write(out/'environment.json',environment());shutil.copyfile(root/FOLDER/'config.json',out/'config.json')
            b.write(out/'source_manifest.json',b.read(root/'dataset_upload_manifest.json'))
            shutil.copytree(root/'inputs/evidence',out/'sources/evidence',dirs_exist_ok=True)
            shutil.copyfile(root/'inputs/bindings.json',out/'model_bindings.json')
            shutil.copytree(root/'inputs/final_models',out/'frozen_weights/final',dirs_exist_ok=True)
            shutil.copytree(root/'inputs/correction',out/'frozen_weights/correction',dirs_exist_ok=True)
            schema=b.read(root/'inputs/canonical/schema.json')
            b.write(out/'prediction_schema.json',dict(dataset=b.DATASET,channels=schema['channels'],units=schema['units'],
                latitude=schema['latitude'],longitude=schema['longitude'],lead_hours=list(range(6,361,6)),
                identity='(run, role, model/arm, origin_hour, origin_hour+lead_hours, target, lat, lon, interval)',
                interval=schema['interval'],reference_dtype='float64',prediction_dtype='float32',valid_mask_dtype='bool',
                source='ERA5 final; actual available_at NOT_AVAILABLE; cached independent final AI forecasts',
                factorization='one origin_hour.npy/reference.npy/valid_mask.npy per role, model__arm.npy [origin,60,7,18]'))
            for name in CODE:
                dest=out/'sources/code'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,dest)
            p=subprocess.run([sys.executable,'-m','pytest','-q','tests/test_weather_ai_phase5c.py'],cwd=root,capture_output=True,text=True)
            (out/'sources/test_log.txt').write_text(p.stdout+p.stderr,encoding='utf-8')
            if p.returncode:raise RuntimeError('Adapter/security/software tests failed:\n'+p.stdout[-8000:]+p.stderr[-2000:])
        elif stage=='smoke':smoke(root,out)
        elif stage=='predict':
            if b.read(out/'smoke_receipt.json')['status']!='KAGGLE_SMOKE_PASS':raise ValueError('Smoke gate missing')
            predict(root,out,cfg)
        elif stage=='metrics':v.metrics(root,out,out)
        elif stage=='bootstrap':v.bootstrap(root,out,cfg)
        elif stage=='shift':v.shift(root,out)
        elif stage=='report':
            v.render(root,out,out/'figures');v.reports(out)
            shutil.copyfile(root/'inputs/evidence/readiness/final_transfer_protocol.md',out/'methods_report.md')
            shutil.copyfile(root/'inputs/correction/models/selection_scales.json',out/'selection_scales.json')
            v.save_csv(out/'roadmap.csv',[(a,c,'EVALUATED retrospective, pending import' if a=='5C' else s) for a,c,s in roadmap()],['phase','content','status'])
            dictionary=[('MAE','mean(abs(p-y))','target','lower'),('RMSE','sqrt(mean((p-y)^2))','target','lower'),('Bias','mean(p-y)','target','zero'),
                ('skill','1-loss_model/loss_baseline','dimensionless','higher'),('POD','H/(H+M)','dimensionless','higher'),
                ('FAR','F/(H+F)','dimensionless','lower'),('CSI','H/(H+M+F)','dimensionless','higher'),
                ('ETS','(H-Hrandom)/(H+M+F-Hrandom); Hrandom=(H+M)(H+F)/N','dimensionless','higher')]
            v.save_csv(out/'metric_dictionary.csv',dictionary,['metric','formula','unit','direction'])
            with tempfile.TemporaryDirectory(dir=root) as td:
                td=Path(td);v.metrics(root,out,td)
                tables={p.name:b.sha(p)==b.sha(td/p.name) for p in td.glob('*.csv')}
                if not all(tables.values()):raise ValueError('Metric replay differs')
                v.render(root,out,td/'figures')
                figures={p.name:b.sha(p)==b.sha(td/'figures'/p.name) for p in (out/'figures').glob('*.png')}
                if not all(figures.values()):raise ValueError('Figure replay differs')
            b.write(out/'reproduction.json',dict(metric_tables=tables,figures=figures,bootstrap='raw draws/replicates retained; deterministic small software fixture tests; full bootstrap replay not repeated'))
            b.write(out/'completion.json',dict(status='SCIENTIFIC_TRANSFER_EVALUATED_PENDING_IMPORT',run_id=run_id,origins=3528,
                streams=10,roles=cfg['roles'],utc=b.stamp(),operational='NO-GO',interpretation='EXPERIMENTAL retrospective; no reselect/refit'))
    finally:
        stop.set();thread.join();v.save_csv(out/f'runtime/{stage}_{time.time_ns()}.csv',samples)
    after=b.files(out);new=after
    # Runtime logs and stage receipts are append-only and separately sealed at export.
    new={n:i for n,i in new.items() if not n.startswith(('runtime/','stages/','chunks/'))}
    b.write(marker,dict(stage=stage,seconds=time.perf_counter()-start,files=new,status='COMMITTED',binding=binding))
    print(stage+' committed',flush=True)


def export(root,out):
    root,out=Path(root),Path(out)
    if b.read(out/'completion.json')['status']!='SCIENTIFIC_TRANSFER_EVALUATED_PENDING_IMPORT':raise ValueError('Partial run cannot be exported as complete')
    if not (out/'experiment_manifest.json').exists():
        b.write(out/'experiment_manifest.json',dict(status='SCIENTIFIC_TRANSFER_EVALUATED_PENDING_IMPORT',files=b.files(out),input_sha256=b.sha(root/'dataset_upload_manifest.json')))
    b.check_files(out,b.read(out/'experiment_manifest.json')['files'],'experiment_manifest.json')
    target=root.parent/'weather_ai_phase5c_results.zip'
    if target.exists():
        info=b.read(root.parent/'weather_ai_phase5c_results_checksum.json')
        if b.sha(target)!=info['sha256']:raise ValueError('Existing immutable export corrupted')
    else:
        info=archive_outputs(out,target);b.write(root.parent/'weather_ai_phase5c_results_checksum.json',info)
    print(json.dumps(info),flush=True);return info


def validate_result(root,out):
    """Trusted structural/arithmetic checks and tiny inference; no full metric replay."""
    root,out=Path(root),Path(out);payload=root/UPLOAD/'payload';m=b.read(out/'experiment_manifest.json')
    if m['status']!='SCIENTIFIC_TRANSFER_EVALUATED_PENDING_IMPORT' or m['input_sha256']!=b.sha(payload/'dataset_upload_manifest.json'):raise ValueError('Completion/input binding')
    b.check_files(out,m['files'],'experiment_manifest.json')
    for name in CODE:
        if b.sha(out/'sources/code'/name)!=b.sha(payload/name) or b.sha(root/name)!=b.sha(payload/name):raise ValueError('Trusted source drift')
    if b.read(out/'config.json')!=config(payload) or b.read(out/'model_bindings.json')!=b.read(payload/'inputs/bindings.json'):raise ValueError('Frozen bindings changed')
    if b.files(out/'frozen_weights/final')!=b.files(payload/'inputs/final_models') or b.files(out/'frozen_weights/correction')!=b.files(payload/'inputs/correction'):
        raise ValueError('Frozen model/receipt payload mutation')
    if b.read(out/'completion.json')['status']!='SCIENTIFIC_TRANSFER_EVALUATED_PENDING_IMPORT' or b.read(out/'smoke_receipt.json')['status']!='KAGGLE_SMOKE_PASS':raise ValueError('Required completion/smoke gate')
    values=0;fixtures=0
    with e.FinalTransferView(payload) as view:
        for role in e.ROLES:
            folder=out/'predictions'/role;h=view.origins[role]
            for name in ['origin_hour','reference','DailyPersistence','Climatology']:
                if b.sha(folder/(name+'.npy'))!=b.sha(payload/f'inputs/final/{role}/{name}.npy'):raise ValueError('Keys/reference/baselines changed')
            with e.frozen.mapped(folder/'valid_mask.npy') as mask:
                if mask.dtype!=bool or mask.shape!=(len(h),60,7,18) or not mask.all():raise ValueError('Invalid/dropped mask cases')
            for base in e.BASES:
                if b.sha(folder/f'{base}__C0.npy')!=b.sha(payload/f'inputs/final/{role}/{base}.npy'):raise ValueError('M0 byte identity')
                with ExitStack() as stack:
                    arrays=[stack.enter_context(e.frozen.mapped(folder/f'{base}__{arm}.npy')) for arm in e.ARMS]
                    for a in arrays:
                        if a.shape!=(len(h),60,7,18) or a.dtype!=np.float32:raise ValueError('Arm shape/dtype')
                    for j in range(0,len(h),16):
                        parts=[a[j:j+16] for a in arrays]
                        if not all(np.isfinite(a).all() for a in parts):raise ValueError('Nonfinite/missing output')
                        e.check_projection(*parts);values+=sum(a.size for a in parts)
        scale=np.asarray(b.read(payload/'inputs/correction/models/selection_scales.json')['scale']);tol=b.read(payload/'inputs/correction/config.json')['fixture']
        for base in e.BASES:
            with np.load(out/f'smoke_{base}.npz',allow_pickle=False) as f:
                h=np.array(view.origins[e.ROLES[0]][[0,-1]])
                if not np.array_equal(f['origin_hour'],h):raise ValueError('Fixed smoke origins')
                m0=np.array(view.array(e.ROLES[0],base)[[0,-1]])
                probes=np.stack([e.probe(view,h[j],m0[j:j+1]) for j in range(2)])
                if not np.array_equal(probes,f['features']) or not np.array_equal(m0,f['C0']):raise ValueError('Full feature fixture/M0')
                pred=e.FrozenCorrector(payload,base).predict(view,h,m0)
                if not np.allclose(pred/scale[None,None,:,None],f['raw_corrected']/scale[None,None,:,None],
                    atol=tol['normalized_atol'],rtol=tol['normalized_rtol']):raise ValueError('Trusted small saved-weight roundtrip')
                arms=e.corrected_arms(f['raw_corrected'],m0)
                for arm in e.ARMS:
                    if not np.array_equal(arms[arm],f[arm]):raise ValueError('Smoke arm mismatch')
                fixtures+=pred.size
    metrics=pd.read_csv(out/'model_comparison.csv');cohorts=pd.read_csv(out/'cohort_registry.csv')
    if len(metrics)!=2*10*7*4 or len(cohorts)!=20 or metrics.duplicated(['role','model','target','lead_group']).any():raise ValueError('Metric scope/duplicates')
    for row in cohorts.itertuples():
        path=out/f'predictions/{row.role}/{row.model}.npy'
        if row.origin_sha256!=b.read(payload/'dataset_upload_manifest.json')['cohorts'][row.role] or row.prediction_sha256!=b.sha(path):raise ValueError('Cohort registry hash')
    skills=pd.read_csv(out/'skill_scores.csv')
    indexed=metrics.set_index(['role','model','target','lead_group'])
    for row in skills.itertuples():
        a=indexed.loc[(row.role,row.model,row.target,row.lead_group),row.metric]
        c=indexed.loc[(row.role,row.baseline,row.target,row.lead_group),row.metric]
        if not np.isclose(row.delta,a-c,atol=1e-4,rtol=1e-8):raise ValueError('Saved-table delta reconciliation')
    rain=pd.read_csv(out/'rain_contingency.csv')
    if len(rain)!=2*10*4*4 or not np.array_equal(rain.N,rain[['hits','misses','false_alarms','correct_negatives']].sum(axis=1)):
        raise ValueError('Event table scope/arithmetic')
    for row in rain.itertuples():
        denom={'POD':row.hits+row.misses,'FAR':row.hits+row.false_alarms,'CSI':row.hits+row.misses+row.false_alarms}
        for name,d in denom.items():
            val=getattr(row,name)
            if (not d and not pd.isna(val)) or (d and not np.isclose(val,({'POD':row.hits,'FAR':row.false_alarms,'CSI':row.hits}[name])/d)):
                raise ValueError('Event denominator/value')
    from PIL import Image
    figures=pd.read_csv(out/'figure_index.csv')
    if len(figures)!=8:raise ValueError('Required scientific figures')
    for row in figures.itertuples():
        if b.sha(out/b.safe_name(row.source_table))!=row.source_sha256:raise ValueError('Figure source hash')
        with Image.open(out/b.safe_name(row.path)) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299:raise ValueError('Figure format/DPI')
    boots=pd.read_csv(out/'bootstrap_index.csv')
    if len(boots)!=2*len(v.comparison_pairs())*4*2:raise ValueError('Bootstrap scope')
    for row in boots.itertuples():
        path=out/b.safe_name(row.path)
        if b.sha(path)!=row.sha256:raise ValueError('Bootstrap raw identities hash')
        with np.load(path,allow_pickle=False) as f:
            if f['block_start_days'].shape!=(2000,row.blocks_per_replicate):raise ValueError('Bootstrap identities shape')
            role=row.key.split('|')[0]
            if e.identity(f['origin_hours'])!=b.read(payload/'dataset_upload_manifest.json')['cohorts'][role]:raise ValueError('Bootstrap origin cohort')
    return dict(status='RESULTS_IMPORTED_AND_VERIFIED',prediction_values_verified=values,fixture_values=fixtures,
        scope='full hash/identity/finite/projection + saved-table arithmetic + two-origin saved-weight fixtures; no full metric/bootstrap replay',
        figures='8 PNG DPI/provenance checked; human visual/scientific review still required',operational='NO-GO')


def import_results(root,archive,sidecar,dry_run=True):
    root=Path(root);before=guard(root);verify_handoff(root)
    info=b.read(sidecar)
    if Path(archive).stat().st_size!=info['bytes'] or b.sha(archive)!=info['sha256']:raise ValueError('Result sidecar mismatch')
    checked_archive(archive)  # Bounds/links/counts before reading ANY untrusted JSON.
    with zipfile.ZipFile(archive) as z:
        m=json.loads(z.read('experiment_manifest.json'))
        checked_archive(archive,set(m['files'])|{'experiment_manifest.json'})
    destination=None
    with tempfile.TemporaryDirectory(prefix='phase5c_import_',dir=root/'.runtime/weather_ai_kaggle') as td:
        out=Path(td)/'result';b.extract_safe(archive,out);receipt=validate_result(root,out)
        run=valid_id(b.read(out/'completion.json')['run_id'])
        if not dry_run:
            destination=root/'reports/weather_ai/phase5c'/run
            if destination.exists():raise FileExistsError('Never overwrite accepted results')
            shutil.copytree(out,destination)
    if guard(root)!=before:raise ValueError('Protected production/pilot changed')
    receipt.update(cleanup='PASS',dry_run=dry_run,archive_sha256=info['sha256'],archive_bytes=info['bytes'],utc=b.stamp())
    if destination:b.write(destination/'import_receipt.json',receipt)
    return receipt


def notebook(root,archive,manifest_sha):
    """One configuration cell; only stdlib is imported before isolated runtime."""
    bootstrap_hash=b.sha(Path(root)/'kaggle/weather_ai/phase2/pipeline.py')
    cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},source=s.splitlines(True),execution_count=None,outputs=[]))
    md('# Phase5C — frozen final-model correction transfer\nHandoff v2 — PREPARED_FOR_KAGGLE. No fitting or winner selection. CPU / Internet ON.\nUpload the Phase5C input v2 ZIP as one private Dataset and run cells in order. ERA5 final retrospective only; operational NO-GO.')
    code(f'''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess,time
INPUT_PATH = None  # set explicitly only if automatic discovery reports ambiguity
RUN_ID = 'phase5c_transfer_v1_20261123_run01'
CHECKPOINT_PATH = None  # /kaggle/input/.../weather_ai_phase5c_checkpoint.zip
INSTALL_DEPENDENCIES = True
WORKSPACE = Path('/kaggle/working/weather_ai_phase5c_workspace_v2')
RUNTIME = Path('/kaggle/working/weather_ai_phase5c_runtime_v2')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Run on Kaggle'
if INPUT_PATH is None:
    choices = list(Path('/kaggle/input').rglob('weather_ai_phase5c_input.zip'))
    if not choices:
        choices = [p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase') == '5C']
    if len(choices) != 1: raise RuntimeError('Attach exactly one Phase5C input v2 ZIP/Dataset, or set INPUT_PATH. Found: '+str(choices))
    INPUT_PATH = choices[0]
INPUT_PATH = Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input')), 'Input must be attached on Kaggle'
def input_bytes(name):
    if INPUT_PATH.is_dir(): return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z: return z.read(name)
meta_bytes = input_bytes('dataset_upload_manifest.json')
meta = json.loads(meta_bytes)
assert (meta.get('phase'),meta.get('handoff_version')) == ('5C',2), 'Attach Phase5C handoff v2, not earlier input'
assert hashlib.sha256(meta_bytes).hexdigest() == '{manifest_sha}', 'Wrong sealed Phase5C manifest'
if INPUT_PATH.is_file():
    digest=hashlib.sha256()
    with INPUT_PATH.open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024**2),b''): digest.update(chunk)
    assert digest.hexdigest() == '{archive['sha256']}', 'Input ZIP SHA256 mismatch'
module = input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest() == '{bootstrap_hash}', 'Bootstrap source mismatch'
p = Path('/kaggle/working/phase5c_bootstrap.py'); p.write_bytes(module)
spec = importlib.util.spec_from_file_location('phase5c_bootstrap',p)
bootstrap = importlib.util.module_from_spec(spec); spec.loader.exec_module(bootstrap)
print('Attached Phase5C handoff v2; exact manifest verified. RUN_ID:', RUN_ID)
''')
    md('## Isolated binary runtime and materialization\nNo kernel package downgrade and no Torch/CUDA install. The existing bootstrap API is `install`.')
    code('''os.environ['PIP_NO_CACHE_DIR']='1'
os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
WORKER_PYTHON = bootstrap.prepare_runtime(input_bytes('kaggle/weather_ai/phase5c/requirements_kaggle.txt').decode(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
print('Worker:',WORKER_PYTHON)
print((RUNTIME/'dependency_imports.json.log').read_text())
''')
    code('''def worker(stage):
    global CHECKPOINT_PATH
    args=['worker','--root',str(WORKSPACE),'--run-id',RUN_ID,'--stage',stage]
    if CHECKPOINT_PATH is not None:
        args += ['--checkpoint',str(CHECKPOINT_PATH)]
        CHECKPOINT_PATH = None
    snippet="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";sys.argv=['transfer_worker']+"+repr(args)+";runpy.run_module('weather_ai.phase5c.pipeline',run_name='__main__')"
    cmd=[str(WORKER_PYTHON),'-I','-u','-c',snippet]
    log=Path('/kaggle/working')/('phase5c_'+stage+'.log')
    with log.open('a',encoding='utf-8') as stream:
        process=subprocess.Popen(cmd,env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout: print(line,end='');stream.write(line);stream.flush()
        rc=process.wait()
    if rc==75: raise RuntimeError('PAUSED: download printed checkpoint and checksum; resume SAME input and RUN_ID. '+str(log))
    if rc: raise RuntimeError('Stage '+stage+' failed. Read printed traceback; keep logs/checkpoint. No complete result claimed.')
worker('preflight')
''')
    for stage,desc in [('smoke','Fixed first/last2024 origins and genuine Phase5B saved-weight fixture. Must PASS before full execution.'),
            ('predict','Generate frozen C1/C2/C3 in origin chunks. C0 byte identity retained; all ten streams required.'),
            ('metrics','Same-cohort continuous, event, intensity, support, time/grid/lead/horizon and non-improvement tables.'),
            ('bootstrap','Paired calendar30/60-day blocks; 2000 replicates and raw block identities; nominal intervals.'),
            ('shift','OOF fit2020–21 reference versus final cohorts. Descriptive only; no correction refit.'),
            ('report','CSV/PNG reproduction, reports and sealed evidence. No operational approval.'),
            ('package','Immutable results ZIP and sidecar. Rerun export with the SAME RUN_ID; do not rerun training.')]:
        md('## '+stage+'\n'+desc);code("worker('"+stage+"')\n")
    md('Download exactly `weather_ai_phase5c_results.zip` and `weather_ai_phase5c_results_checksum.json` from `/kaggle/working`.\nDo not change input/RUN_ID to rerun export. Stop if any frozen fixture differs; do not loosen tolerance.')
    data=dict(cells=cells,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3'),language_info=dict(name='python',version='3.13'),kaggle=dict(isGpuEnabled=False,isInternetEnabled=True)),nbformat=4,nbformat_minor=5)
    for i,c in enumerate(cells):c['id']=f'phase5c-{i:02d}'
    b.write(Path(root)/FOLDER/'weather_ai_phase5c.ipynb',data)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['prepare','verify','seal','worker','import'])
    parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--run-id',default='phase5c_transfer_v1_20261123_run01')
    parser.add_argument('--stage',choices=STAGES);parser.add_argument('--checkpoint',type=Path);parser.add_argument('--test-log',type=Path)
    parser.add_argument('--archive',type=Path);parser.add_argument('--sidecar',type=Path);parser.add_argument('--official',action='store_true')
    a=parser.parse_args()
    if a.command=='prepare':prepare(a.root)
    elif a.command=='verify':print(json.dumps(verify_handoff(a.root),indent=2))
    elif a.command=='seal':print(json.dumps(seal(a.root,a.test_log),indent=2))
    elif a.command=='import':print(json.dumps(import_results(a.root,a.archive,a.sidecar,not a.official),indent=2))
    elif a.command=='worker':
        out=a.root/'runs'/valid_id(a.run_id)
        try:worker(a.root,a.run_id,a.stage,a.checkpoint)
        except Exception as exc:
            e.require_kaggle(a.root)
            # Never mutate sealed results on export error or rerun.
            if not (out/'experiment_manifest.json').exists():
                b.write(out/f'failures/{time.time_ns()}.json',dict(stage=a.stage,error=repr(exc),traceback=traceback.format_exc(),utc=b.stamp(),
                    status='PAUSED' if isinstance(exc,e.frozen.Pause) else 'FAILED'))
                checkpoint(a.root,out)
            traceback.print_exc();sys.exit(75 if isinstance(exc,e.frozen.Pause) else 1)


if __name__=='__main__':main()

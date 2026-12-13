"""Immutable Phase6B Kaggle handoff, guarded worker, checkpoints and trusted import."""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

ROOT=Path(__file__).resolve().parents[3]
for p in [ROOT,ROOT/'kaggle']:
    if str(p) not in sys.path:sys.path.insert(0,str(p))
from weather_ai.phase2 import pipeline as b
from training.weather_ai_probabilistic import experiment as e

FOLDER=Path('kaggle/weather_ai/phase6b')
READY=Path('reports/weather_ai/phase6a/phase6a_readiness_v4_20261123')
CANONICAL=Path('data/weather/research/era5_state/era5_surface_6h_v1_20261121')
OOF=Path('reports/weather_ai/phase5a1/phase5a1_oof_v1_20261122_run01')
UPLOAD=Path('.runtime/weather_ai_kaggle/phase6b_upload_v1_20261123')
PREP=Path('reports/weather_ai/phase6b_preparation/phase6b_handoff_v1_20261123')
DEFAULT_RUN='phase6b_probabilistic_v1_20261123_run01'
CODE=[str(FOLDER/'pipeline.py').replace('\\','/'),'training/weather_ai_probabilistic/experiment.py',
      'training/weather_ai_probabilistic/evaluation.py','tests/test_weather_ai_phase6b.py','kaggle/weather_ai/phase2/pipeline.py']
STAGES=['preflight','smoke','fit','predict_development','calibrate','policy','predict_outer','derived','metrics','bootstrap','report','package']


def valid_id(name):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,95}',name):raise ValueError('Unsafe run ID')
    return name
def config(root):return e.read(Path(root)/FOLDER/'config.json')
def output(root,run):return Path(root)/'reports/weather_ai/phase6b'/valid_id(run)
def guard(root):
    from pipelines.weather.correction_readiness import protective_snapshot
    return protective_snapshot(Path(root))
def environment():return dict(at_utc=e.stamp(),python=sys.version,executable=sys.executable,platform=platform.platform(),command=sys.argv,
    packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata['Name']})


def checked_archive(path,expected=None,max_bytes=18*1024**3):
    with zipfile.ZipFile(path) as z:
        names=set();total=0
        if len(z.infolist())>20000:raise ValueError('Archive count bound')
        for item in z.infolist():
            name=b.safe_name(item.orig_filename);mode=item.external_attr>>16
            if item.is_dir() or stat.S_ISLNK(mode) or stat.S_IFMT(mode) not in (0,stat.S_IFREG):raise ValueError('Regular files only')
            if name.casefold() in names:raise ValueError('Archive collision')
            names.add(name.casefold());total+=item.file_size
            if item.file_size>max_bytes or total>max_bytes or (item.file_size>1024**2 and item.file_size/max(1,item.compress_size)>1000):raise ValueError('Archive decompression bound')
            if name.endswith('.json') and item.file_size>32*1024**2:raise ValueError('JSON bound')
        if expected is not None and names!={b.safe_name(n).casefold() for n in expected}:raise ValueError('Archive allowlist differs')
    return total


def archive(folder,path,exclude=()):
    folder,path=Path(folder),Path(path)
    if path.exists():raise FileExistsError(path)
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4,allowZip64=True) as z:
        for n in b.files(folder):
            if n in exclude or n.endswith(('.partial','.tmp')):continue
            z.write(folder/n,n,compress_type=zipfile.ZIP_STORED if n.endswith(('.npy','.npz')) else zipfile.ZIP_DEFLATED)
    checked_archive(path)
    return dict(path=str(path),bytes=path.stat().st_size,sha256=e.sha(path))


def extract(archive_path,destination):
    checked_archive(archive_path)
    dest=Path(destination).resolve();dest.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive_path) as z:
        for item in z.infolist():
            target=dest/b.safe_name(item.orig_filename)
            if not target.resolve().is_relative_to(dest):raise ValueError('Path escape')
            target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as src,target.open('xb') as out:shutil.copyfileobj(src,out,1024**2)


def verify_manifest(folder,name='experiment_manifest.json',allow_receipt=False):
    folder=Path(folder);m=e.read(folder/name)
    for n,item in m['files'].items():
        path=folder/b.safe_name(n)
        if path.is_symlink() or path.stat().st_size!=item['bytes'] or e.sha(path)!=item['sha256']:raise ValueError('Manifest checksum '+n)
    actual={n for n in b.files(folder) if n!=name and not (allow_receipt and n=='import_receipt.json')}
    if actual!=set(m['files']):raise ValueError('Unexpected/missing payload files')
    return m


def baseline_array(root,payload,fold,model,row):
    """Pack only accepted TP cached forecasts. No loss or new inference is run."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    source=root/OOF/row['path']
    if e.sha(source)!=row['sha256']:raise ValueError('Accepted OOF Parquet checksum')
    origins=pd.read_parquet(payload/'inputs/fold_origin_indices.parquet')
    part=origins[(origins.fold==fold)&(origins.role=='outer_evaluation')].sort_values('origin_hour')
    oh=part.origin_hour.to_numpy(np.int64);oi=part.origin_index.to_numpy(np.int64);result=np.empty(len(oh)*1080,dtype=np.float32);seen=np.zeros(len(result),bool);cutoffs=set();checkpoints=set()
    with e.mapped(payload/'inputs/canonical/states.npy') as states:
        reference=np.asarray(states[oi[:,None]+np.arange(1,61),4]).reshape(-1)
    columns=['origin','valid_time','lead_hours','target','latitude','longitude','interval_start','interval_end','forecast','reference','units','valid_mask','source_cohort_hash','model_train_cutoff','checkpoint_hash']
    with source.open('rb') as stream:
        reader=pq.ParquetFile(stream)
        try:
            for batch in reader.iter_batches(batch_size=65536,columns=columns):
                f=batch.to_pandas();f=f[f.target=='tp']
                if not len(f):continue
                h=f.origin.astype('int64').to_numpy(np.int64)//3600000000000;pos=np.searchsorted(oh,h)
                lead=f.lead_hours.to_numpy(np.int64)
                if np.any(pos>=len(oh)) or not np.array_equal(oh[pos],h) or np.any((lead<6)|(lead>360)|(lead%6!=0)):raise ValueError('OOF origin/lead identity')
                lat_index=pd.Index(e.LAT[::3]).get_indexer(f.latitude);lon_index=pd.Index(e.LON[:3]).get_indexer(f.longitude)
                if np.any(lat_index<0) or np.any(lon_index<0):raise ValueError('OOF exact grid identity')
                grid=lat_index*3+lon_index
                ids=pos*1080+(lead//6-1)*18+grid
                vh=h+lead;start=f.interval_start.astype('int64').to_numpy(np.int64)//3600000000000;end=f.interval_end.astype('int64').to_numpy(np.int64)//3600000000000
                if np.any(seen[ids]) or len(np.unique(ids))!=len(ids) or not f.valid_mask.all() or set(f.units)!= {'mm/6h'} or set(f.source_cohort_hash)!={e.identity(oh)} or not np.array_equal(start,vh-6) or not np.array_equal(end,vh) or not np.array_equal(f.valid_time.astype('int64').to_numpy(np.int64)//3600000000000,vh):raise ValueError('OOF duplicate/mask/unit/interval')
                pred=f.forecast.to_numpy(np.float32)
                if not np.isfinite(pred).all() or np.any(pred<0) or not np.array_equal(f.reference.to_numpy(np.float64),reference[ids]):raise ValueError('OOF forecast/reference')
                trained=f.model_train_cutoff.astype('int64').to_numpy(np.int64)//3600000000000
                if np.any(trained>=h):raise ValueError('OOF model cutoff')
                seen[ids]=True;result[ids]=pred;cutoffs.update(map(int,np.unique(trained)));checkpoints.update(f.checkpoint_hash.unique())
        finally:reader.close()
    if not seen.all():raise ValueError('Incomplete accepted point baseline')
    dest=payload/f'inputs/baselines/{fold}/{model}.npy';e.save(dest,result.reshape(len(oh),60,18))
    return dict(fold=fold,model=model,source=str(source.relative_to(root)),source_sha256=row['sha256'],source_cohort_sha256=e.identity(oh),rows=int(seen.sum()),path=dest.relative_to(payload).as_posix(),sha256=e.sha(dest),model_train_cutoffs=sorted(cutoffs),checkpoint_hashes=sorted(checkpoints),unit='mm/6h',interval='(valid-6h,valid]',status='VERIFIED_PACKED_CACHE_NO_METRICS')


def input_info(root):
    import numpy as np
    root=Path(root);m=e.read(root/'dataset_upload_manifest.json')
    if (m['phase'],m['handoff_version'])!=('6B',1):raise ValueError('Attach Phase6B handoff v1')
    for n,item in m['files'].items():
        p=root/b.safe_name(n)
        if p.is_symlink() or p.stat().st_size!=item['bytes'] or e.sha(p)!=item['sha256']:raise ValueError('Input checksum '+n)
    cfg=config(root);locked=e.read(root/'inputs/readiness/config.json')
    if {k:cfg[k] for k in locked}!=locked or cfg['execution']['max_base_fits']!=72:raise ValueError('Locked Phase6A protocol changed')
    with e.Data(root) as data:
        for fold in cfg['outer_years']:
            h=data.part(fold,'outer_evaluation').origin_hour.to_numpy()
            for model in ['B2_OOF','TCN_mean']:
                with e.mapped(root/f'inputs/baselines/{fold}/{model}.npy') as values:
                    if values.shape!=(len(h),60,18) or values.dtype!=np.float32 or not np.isfinite(values).all():raise ValueError('Cached baseline shape/finite')
            for L in [4,28]:
                ids=np.array([0,len(h)*1080-1],dtype=np.int64);x=data.x(fold,'outer_evaluation',ids,L)
                if x.shape!=(2,len(e.names(L))):raise ValueError('Adapter probe')
    return dict(status='VERIFIED',phase='6B',handoff_version=1,files=len(m['files']),outer_origins=5604,scope='Hashes, role/window identities, cached baselines and tiny feature probes only; no fitting/loss/render')


def prepare(root):
    import pandas as pd
    root=Path(root);upload=root/UPLOAD;report=root/PREP
    if upload.exists() or report.exists():raise FileExistsError('Handoff exists; verify instead of overwriting')
    before=guard(root);report.mkdir(parents=True);upload.mkdir(parents=True);payload=upload/'payload';payload.mkdir()
    e.write(report/'RUN_INCOMPLETE.json',dict(status='PREPARATION_RUNNING',at_utc=e.stamp()))
    try:
        ready=e.read(root/READY/'experiment_manifest.json')
        for n,r in ready['files'].items():
            if e.sha(root/READY/n)!=r['sha256']:raise ValueError('Phase6A sealed artifact changed: '+n)
        for n,r in e.read(root/READY/'input_hashes.json').items():
            if r['role']!='context/code_snapshot' and e.sha(root/n)!=r['sha256']:raise ValueError('Phase6A frozen input changed: '+n)
        if e.read(root/READY/'readiness_gates.json')['phase6a']!='GO_READINESS_COMPLETED':raise ValueError('Phase6A not accepted')
        e.write(report/'protection_before.json',before);rows=[]
        def copy(source,dest,expected=None):
            source=Path(source);dest=b.safe_name(str(dest).replace('\\','/'));digest=e.sha(root/source)
            if expected and digest!=expected:raise ValueError('Source hash: '+str(source))
            target=payload/dest;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/source,target)
            rows.append(dict(source=source.as_posix(),path=dest,sha256=digest,bytes=target.stat().st_size,status='VERIFIED'))
        canon=e.read(root/CANONICAL/'manifest.json')
        for n in ['states.npy','qc.npy','valid_hour.npy','schema.json']:
            copy(CANONICAL/n,'inputs/canonical/'+n,canon['files'][n]['sha256'])
        copy(CANONICAL/'manifest.json','inputs/evidence/canonical_manifest.json')
        for n in ['config.json','handoff.md','methods_report.md','results_report.md','probabilistic_protocol.md','candidate_matrix.csv','selection_exposure.csv','fold_registry.csv','rain_support.csv','calibrator_eligibility.csv','metric_dictionary.csv','thesis_experiment_matrix.csv','resource_budget.csv','readiness_gates.json','roadmap.csv','experiment_manifest.json','input_hashes.json','frozen_stream_inventory.csv','frozen_weight_inventory.csv','frozen_array_qc.csv','conditional_amount_qc.csv']:
            copy(READY/n,'inputs/readiness/'+n)
        copy(READY/'fold_origin_indices.parquet','inputs/fold_origin_indices.parquet')
        copy(READY/'fold_registry.csv','inputs/fold_registry.csv')
        for fold in config(root)['outer_years']:copy(READY/f'sources/p0_prefix_{fold}.parquet',f'inputs/p0_prefix_{fold}.parquet')
        for n in CODE+[str(FOLDER/p).replace('\\','/') for p in ['config.json','requirements_kaggle.txt','README_KAGGLE.md','EXECUTION_CONTRACT.md']]:copy(Path(n),n)
        for n in ['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:copy(Path(n),'inputs/evidence/'+Path(n).name)
        evidence={'phase2':'phase2_kaggle_v2_20261122','phase2b':'phase2b_kaggle_v1_20261122','phase2c':'phase2c_kaggle_v1_20261122','phase3':'phase3_kaggle_v1_20261122','phase3b':'phase3b_kaggle_v1_20261122','phase5a':'phase5a_readiness_v4_20261122','phase5a1':'phase5a1_oof_v1_20261122_run01','phase5a2':'phase5a2_acceptance_v1_20261123','phase5b':'phase5b_correction_v2_20261123_run01','phase5c':'phase5c_transfer_v1_20261123_run01'}
        for phase,run in evidence.items():
            folder=Path('reports/weather_ai')/phase/run
            for n in ['experiment_manifest.json','import_receipt.json','acceptance_receipt.json','selection_lock.json','config.json']:
                if (root/folder/n).exists():copy(folder/n,f'inputs/evidence/{phase}/{n}')
            original=e.read(root/folder/'experiment_manifest.json') if (root/folder/'experiment_manifest.json').exists() else None
            if phase in ['phase2b','phase2c']:
                for f in sorted((root/folder/'models').rglob('*')):
                    if f.is_file() and f.suffix in ['.txt','.json']:
                        key=f.relative_to(root/folder).as_posix()
                        if key in original['files']:copy(folder/key,f'inputs/frozen_weights/{phase}/{key}',original['files'][key]['sha256'])
            if phase in ['phase2b','phase2c','phase3b']:
                # P1 replay remains historical evidence, never re-labelled as OOF or a new same-cohort metric.
                for f in sorted((root/folder).glob('*.csv')):
                    if f.name in original['files']:copy(folder/f.name,f'inputs/frozen_replay/{phase}/{f.name}',original['files'][f.name]['sha256'])
        registry=pd.read_csv(root/OOF/'oof_prediction_manifest.csv');baseline=[]
        for fold in config(root)['outer_years']:
            for model in ['B2_OOF','TCN_mean']:
                row=registry[(registry.fold_id==f'OOF_{fold}')&(registry.model==model)].iloc[0].to_dict()
                baseline.append(baseline_array(root,payload,fold,model,row))
        e.write(payload/'inputs/baseline_lineage.json',baseline);e.csv(report/'source_inventory.csv',rows)
        e.write(payload/'dataset_upload_manifest.json',dict(phase='6B',handoff_version=1,dataset='era5_surface_6h_v1_20261121',status='PREPARED_FOR_KAGGLE',at_utc=e.stamp(),phase6a_manifest_sha256=e.sha(root/READY/'experiment_manifest.json'),files=b.files(payload)))
        info=input_info(payload);e.write(report/'input_verification.json',info)
        zipped=archive(payload,upload/'weather_ai_phase6b_input.zip');e.write(upload/'weather_ai_phase6b_input_checksum.json',zipped)
        notebook(root,zipped,e.sha(payload/'dataset_upload_manifest.json'))
        e.write(report/'package.json',dict(**zipped,notebook=str(root/FOLDER/'weather_ai_phase6b.ipynb'),notebook_sha256=e.sha(root/FOLDER/'weather_ai_phase6b.ipynb'),manifest_sha256=e.sha(payload/'dataset_upload_manifest.json')))
        for n in ['config.json','README_KAGGLE.md','EXECUTION_CONTRACT.md','weather_ai_phase6b.ipynb']:
            target=report/'sources'/n;target.parent.mkdir(exist_ok=True);shutil.copyfile(root/FOLDER/n,target)
        for n in CODE:
            dest=report/'sources/code'/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/n,dest)
        e.write(report/'environment.json',environment());e.csv(report/'baseline_inventory.csv',baseline)
        e.write(report/'gates.json',dict(status='PREPARED_PENDING_LOCAL_SEAL',kaggle='NO_GO_UNTIL_LOCAL_TEST_SEAL_AND_KAGGLE_PREFLIGHT_SMOKE',operational='NO_GO',training_executed=False,cds='PAUSED_WAITING_FOR_CDS'))
        (report/'methods_report.md').write_text('Phase6B preparation only. Verified immutable Phase6A sources, canonical subset, exact accepted point-cache TP/reference keys, source/code/config SHA256, input allowlist and tiny feature adapters. No scientific training/evaluation/bootstrap/render. Sources and protocol are archived; ZIP private-upload only.\n',encoding='utf-8')
        (report/'results_report.md').write_text(f'# Phase6B preparation results\n\nVERIFIED: {info["files"]} input files;8 accepted rain baseline arrays;24 role cohorts;5604 outer origins. ZIP bytes={zipped["bytes"]}; SHA256={zipped["sha256"]}.\n\nNOT_AVAILABLE: new model skill, scientific learning curves, executed Kaggle peak/runtime, and operational evidence. PREPARED_FOR_KAGGLE only after local seal. Kaggle execution requires preflight and smoke PASS. No data acquisition/production/CDS/soil changes. See package.json and README_KAGGLE.md.\n',encoding='utf-8')
        e.csv(report/'processing_metrics.csv',[dict(metric='input_files',value=info['files'],unit='files',status='VERIFIED'),dict(metric='zip_bytes',value=zipped['bytes'],unit='bytes',status='VERIFIED'),dict(metric='base_fit_cap',value=72,unit='fits',status='PROPOSED'),dict(metric='new_model_skill',value=None,unit='1',status='NOT_AVAILABLE',reason='No scientific run executed')])
        shutil.copyfile(root/READY/'metric_dictionary.csv',report/'metric_dictionary.csv')
        roadmap=pd.read_csv(root/READY/'roadmap.csv',dtype=str)
        roadmap.loc[roadmap.phase=='6A','status']='COMPLETED readiness'
        roadmap.loc[roadmap.phase=='6B','status']='PREPARED_PENDING_LOCAL_SEAL; not executed'
        e.csv(report/'roadmap.csv',roadmap)
        e.csv(report/'model_comparison.csv',[dict(model=p,metric='new forecasting skill',value=None,status='NOT_AVAILABLE',reason='Kaggle experiment not executed') for p in ['P0','P1','P2','P3','P4','P5']])
        e.csv(report/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in [('Kaggle','No native Kaggle runtime measured locally'),('skill','No training/evaluation/bootstrap'),('figures','Local scientific rendering forbidden by task'),('availability','Historical final ERA5 not operational'),('independence','Retrospective periods exposed'),('coherence','Primary4 preserved; joint5 secondary contract explicitly documented')]])
        (report/'figures').mkdir();(report/'figures/README.md').write_text('NOT_AVAILABLE: no local scientific rendering; future Kaggle renderer and figure index are executable, not experimental results.\n',encoding='utf-8')
        e.csv(report/'figure_index.csv',[dict(file=None,status='NOT_AVAILABLE',reason='Scientific figures generated on Kaggle after full evaluation only')])
        if guard(root)!=before:raise ValueError('Production/CDS guard changed')
        print(json.dumps(zipped),flush=True)
    except Exception as exc:
        e.write(report/'failed_run.json',dict(status='FAILED_PREPARATION',reason=str(exc),traceback=traceback.format_exc(),at_utc=e.stamp()));raise


def seal(root):
    root=Path(root);out=root/PREP
    if (out/'experiment_manifest.json').exists():raise FileExistsError('Preparation is sealed')
    test=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q','tests/test_weather_ai_phase6b.py'],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8')
    (out/'sources/test_log.txt').write_text(test.stdout,encoding='utf-8');e.write(out/'sources/test_execution.json',dict(exit_code=test.returncode,at_utc=e.stamp(),scope='Synthetic fixtures, package/security and local guard tests; no weather-model training'))
    if test.returncode:raise RuntimeError('Local tests failed; not PREPARED')
    input_info(root/UPLOAD/'payload')
    incoming=e.read(root/UPLOAD/'payload/dataset_upload_manifest.json')
    for name in CODE+[str(FOLDER/p).replace('\\','/') for p in ['config.json','requirements_kaggle.txt','README_KAGGLE.md','EXECUTION_CONTRACT.md']]:
        if e.sha(root/name)!=incoming['files'][name]['sha256']:raise ValueError('Root source changed after packaging; do not seal')
    pkg=e.read(out/'package.json')
    if e.sha(root/UPLOAD/'weather_ai_phase6b_input.zip')!=pkg['sha256'] or e.sha(root/FOLDER/'weather_ai_phase6b.ipynb')!=pkg['notebook_sha256']:raise ValueError('Handoff changed')
    if guard(root)!=e.read(out/'protection_before.json'):raise ValueError('Production/pilot changed')
    e.write(out/'gates.json',dict(status='PREPARED_FOR_KAGGLE',kaggle_execution='GO_CONDITIONAL_ON_KAGGLE_PREFLIGHT_AND_SMOKE',operational='NO_GO',training_executed=False,full_evaluation=False,scientific_render=False,cds='PAUSED_WAITING_FOR_CDS'))
    import pandas as pd
    roadmap=pd.read_csv(out/'roadmap.csv',dtype=str);roadmap.loc[roadmap.phase=='6B','status']='PREPARED_FOR_KAGGLE; not executed';e.csv(out/'roadmap.csv',roadmap)
    (out/'RUN_INCOMPLETE.json').unlink();e.write(out/'completion.json',dict(status='PREPARED_FOR_KAGGLE',at_utc=e.stamp(),scientific_success='NOT_AVAILABLE'))
    e.write(out/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',files=b.files(out)))
    print('PREPARED_FOR_KAGGLE: verified input ZIP/notebook; no forecast skill claimed')


def resource(root,out,cfg):
    import psutil
    import pandas as pd
    registry=pd.read_csv(Path(root)/'inputs/fold_registry.csv');n=int(registry[registry.role.isin(e.ROLES[2:])].origins.sum())
    estimated=n*60*18*(50*4+16)+3*5604*60*18*4+512*1024**2
    existing=sum(p.stat().st_size for p in Path(out).rglob('*') if p.is_file())
    # Remaining arrays plus two complete copies for export/rolling checkpoint,4GiB safety.
    need=max(0,estimated-existing)+2*estimated+4*1024**3
    ram=psutil.virtual_memory().available;disk=shutil.disk_usage(root).free
    rec=dict(at_utc=e.stamp(),RAM_available=ram,disk_free=disk,required_remaining_export_checkpoint_reserve=need,estimated_final_output_bytes=estimated,measured_process_RSS=psutil.Process().memory_info().rss,actual_true_peak=None)
    print(f'RAM {ram/1024**3:.2f}GiB; free disk {disk/1024**3:.2f}GiB; remaining/export/checkpoint reserve {need/1024**3:.2f}GiB',flush=True)
    if ram<8*1024**3 or disk<need:raise e.Pause('Resource gate: keep scope; checkpoint/resume with sufficient RAM/disk')
    return rec


def checkpoint(root,out):
    out=Path(out);target=Path('/kaggle/working/weather_ai_phase6b_checkpoint.zip');temporary=target.with_suffix('.new.zip')
    if temporary.exists():temporary.unlink()  # Fixed task-owned temporary file, never a computed recursive delete.
    files={n:r for n,r in b.files(out).items() if n!='checkpoint_manifest.json' and not n.endswith(('.partial','.tmp'))}
    e.write(out/'checkpoint_manifest.json',dict(run_id=out.name,input_manifest_sha256=e.sha(Path(root)/'dataset_upload_manifest.json'),files=files,status='INCOMPLETE_CHECKPOINT'))
    result=archive(out,temporary);temporary.replace(target);result.update(path=str(target));e.write(target.with_name('weather_ai_phase6b_checkpoint_checksum.json'),result)
    print('PAUSED checkpoint:',json.dumps(result),flush=True)


def restore(root,out,path):
    out=Path(out)
    if out.exists():raise FileExistsError('Restore destination exists')
    extract(path,out);m=e.read(out/'checkpoint_manifest.json')
    if m['run_id']!=out.name or m['input_manifest_sha256']!=e.sha(Path(root)/'dataset_upload_manifest.json'):raise ValueError('Checkpoint run/input binding')
    for n,r in m['files'].items():
        if e.sha(out/b.safe_name(n))!=r['sha256']:raise ValueError('Checkpoint payload changed')
    (out/'checkpoint_manifest.json').unlink()


def smoke(root,out,cfg):
    import numpy as np
    from scipy.integrate import quad
    e.require_kaggle(root)
    with e.Data(root) as d:
        for fold in cfg['outer_years']:
            part=d.part(fold,'outer_evaluation');oi=part.origin_index.to_numpy()[[0,-1]]
            for L in [4,28]:
                x=e.features(d.flat,d.hours,oi,np.array([1,60]),np.array([0,17]),L)
                if not np.isfinite(x).all() or x.shape!=(2,len(e.names(L))):raise ValueError('Adapter smoke')
    for pi,mu,y in [(0,1,0),(1,1,0),(.2,1e-8,1e-8),(.8,1e8,1e8)]:
        # Dimensionless integration handles tiny/large mu without a false numerical zero.
        z=y/mu;value=mu*(quad(lambda t:(1-pi*np.exp(-t))**2,0,z)[0]+quad(lambda t:(pi*np.exp(-t))**2,z,np.inf)[0])
        if not np.isclose(float(e.zie(pi,mu,y=y)),value,rtol=1e-8,atol=1e-12*mu):raise ValueError('Full-CDF CRPS smoke')
    e.write(Path(out)/'smoke.json',dict(status='PASS',scope='No scientific fit; fixed history/role/math probes',at_utc=e.stamp()))


def worker(root,run_id,stage,max_new_fits=None,checkpoint_path=None):
    root=Path(root);e.require_kaggle(root);cfg=config(root);out=output(root,run_id)
    incoming=e.read(root/'dataset_upload_manifest.json')
    for name in CODE+[str(FOLDER/'config.json').replace('\\','/')]:
        if e.sha(root/name)!=incoming['files'][name]['sha256']:raise ValueError('Worker code/config differs from sealed input: '+name)
    if checkpoint_path and not out.exists():restore(root,out,checkpoint_path)
    out.mkdir(parents=True,exist_ok=True)
    if stage not in STAGES:raise ValueError('Unknown stage')
    if (out/'experiment_manifest.json').exists():
        verify_manifest(out)
        if stage=='package':return export(root,out)
        print('Completed sealed result verified; stage skipped. Use same RUN_ID for export.',flush=True);return
    e.write(out/'RUN_INCOMPLETE.json',dict(status='RUNNING_KAGGLE_EXPERIMENT',run_id=run_id,input_manifest_sha256=e.sha(root/'dataset_upload_manifest.json')))
    commit=out/f'stages/{stage}.json'
    if commit.exists():
        for n,r in e.read(commit)['files'].items():
            if e.sha(out/n)!=r['sha256']:raise ValueError('Committed stage changed '+n)
        print('Committed stage verified; skipping:',stage,flush=True);return
    if stage!='preflight' and not (out/'stages/preflight.json').exists():raise ValueError('Run preflight first')
    if stage not in ['preflight','smoke'] and not (out/'smoke.json').exists():raise ValueError('Smoke PASS required')
    requires={'predict_development':'fit','calibrate':'predict_development','policy':'calibrate','predict_outer':'policy','derived':'predict_outer','metrics':'derived','bootstrap':'metrics','report':'bootstrap'}
    if stage in requires and not (out/f'stages/{requires[stage]}.json').exists():raise ValueError('Required previous stage '+requires[stage])
    start=time.perf_counter();before=set(b.files(out));(out/'runtime').mkdir(exist_ok=True)
    try:
        e.deadline();r=resource(root,out,cfg);e.write(out/f'runtime/{stage}_start.json',r)
        if stage=='preflight':
            info=input_info(root);e.write(out/'input_verification.json',info);e.write(out/'config.json',cfg);e.write(out/'environment.json',environment())
            tests=subprocess.run([sys.executable,'-m','pytest','-q','tests/test_weather_ai_phase6b.py'],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            (out/'runtime/kaggle_tests.txt').write_text(tests.stdout,encoding='utf-8')
            if tests.returncode:raise RuntimeError('Kaggle adapter/math/security tests failed: '+tests.stdout[-7000:])
            for n in CODE:
                dest=out/'sources'/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/n,dest)
            shutil.copyfile(root/FOLDER/'EXECUTION_CONTRACT.md',out/'sources/execution_contract.md');b.capture_runtime_logs(out)
            for name in ['fold_origin_indices.parquet','fold_registry.csv','baseline_lineage.json']:
                shutil.copyfile(root/'inputs'/name,out/'sources'/name)
            for fold in cfg['outer_years']:shutil.copyfile(root/f'inputs/p0_prefix_{fold}.parquet',out/f'sources/p0_prefix_{fold}.parquet')
            for name in ['candidate_matrix.csv','selection_exposure.csv','metric_dictionary.csv','thesis_experiment_matrix.csv','rain_support.csv','calibrator_eligibility.csv','roadmap.csv']:
                shutil.copyfile(root/'inputs/readiness'/name,out/'sources'/name)
            shutil.copyfile(root/'inputs/canonical/schema.json',out/'sources/canonical_schema.json')
            shutil.copyfile(root/'dataset_upload_manifest.json',out/'sources/input_manifest.json')
            e.write(out/'prediction_schema.json',dict(identity=['experiment','model_version','origin','valid_time','lead','target','lat','lon','interval'],axis='origin,lead1..60,grid0..17,head when applicable',grid_lat=e.LAT.tolist(),grid_lon=e.LON.tolist(),target='tp',unit='mm/6h',head_names=e.HEADS,valid_time='origin+6*lead',interval='(valid_time-6h,valid_time]',reference_dtype='float64',probability_quantile_amount_dtype='float32',mask='valid_mask.npy; all required input/target QC passed; no dropped cases',available_at='NOT_AVAILABLE; historical final ERA5',primary_coherence='four thresholds PAVA; pi selected separately',joint5='secondary diagnostic, user-approved; not selection'))
        elif stage=='smoke':smoke(root,out,cfg)
        elif stage=='fit':e.train_trials(root,out,cfg,max_new_fits)
        elif stage=='predict_development':e.generate_raw(root,out,cfg)
        elif stage=='calibrate':e.select_calibration(root,out,cfg)
        elif stage=='policy':e.select_policy(root,out,cfg)
        elif stage=='predict_outer':e.generate_raw(root,out,cfg,outer=True)
        elif stage=='derived':e.finalize_predictions(root,out,cfg);e.fixtures(root,out,cfg)
        elif stage=='metrics':
            from training.weather_ai_probabilistic import evaluation as ev
            ev.metrics(root,out,cfg)
        elif stage=='bootstrap':
            from training.weather_ai_probabilistic import evaluation as ev
            ev.bootstrap(root,out,cfg)
        elif stage=='report':
            from training.weather_ai_probabilistic import evaluation as ev
            ev.reports(root,out,cfg);ev.learning_curves(out);ev.render(root,out);ev.reproduce(root,out,cfg)
            trials=[e.read(p) for p in (out/'models').glob('*/*/L*/receipt.json')]
            e.csv(out/'trial_registry.csv',[{k:v for k,v in r.items() if k not in ['artifacts','feature_names','params','fit_support','tune_support']} for r in trials])
            if len(trials)!=72:raise ValueError('All72 registered trial slots required, including fallbacks')
            import pandas as pd
            roadmap=pd.read_csv(root/'inputs/readiness/roadmap.csv',dtype=str)
            roadmap.loc[roadmap.phase=='6A','status']='COMPLETED readiness'
            roadmap.loc[roadmap.phase=='6B','status']='KAGGLE_EXECUTED_PENDING_LOCAL_IMPORT_AND_INDEPENDENT_REVIEW'
            e.csv(out/'roadmap.csv',roadmap)
            failures=[dict(file=p.relative_to(out).as_posix(),**e.read(p)) for p in sorted((out/'failures').glob('*.json'))]
            e.csv(out/'failed_attempts.csv',failures,columns=None if failures else ['file','stage','reason','at_utc'])
            e.write(out/'failure_registry_scope.json',dict(logged_markers=len(failures),unlogged_historical_attempts='NOT_AVAILABLE',meaning='No rows means no logged markers in this package; not proof of zero historical failures. Fallbacks are separate trial/lock records.'))
            e.write(out/'completion.json',dict(status='KAGGLE_EXECUTED_PENDING_LOCAL_IMPORT_AND_REVIEW',at_utc=e.stamp(),scientific_fits=sum(r['status']=='SUCCESS' for r in trials),registered_slots=72,operational='NO_GO'))
        elif stage=='package':raise ValueError('Run report to seal before package')
        files={n:r for n,r in b.files(out).items() if n not in before and not n.endswith(('.partial','.tmp')) and n!='RUN_INCOMPLETE.json'}
        e.write(commit,dict(stage=stage,seconds=time.perf_counter()-start,at_utc=e.stamp(),files=files,input_manifest_sha256=e.sha(root/'dataset_upload_manifest.json')))
        if stage=='report':
            (out/'RUN_INCOMPLETE.json').unlink();e.write(out/'experiment_manifest.json',dict(run_id=run_id,status='KAGGLE_EXECUTED_PENDING_LOCAL_IMPORT_AND_REVIEW',input_manifest_sha256=e.sha(root/'dataset_upload_manifest.json'),files=b.files(out)))
        print('Stage complete:',stage,flush=True)
    except e.Pause:
        checkpoint(root,out);raise
    except Exception as exc:
        active=e.read(out/'active_trial.json') if stage=='fit' and (out/'active_trial.json').exists() else None
        e.write(out/f'failures/{stage}_{time.time_ns()}.json',dict(stage=stage,active_trial=active,reason=str(exc),traceback=traceback.format_exc(),at_utc=e.stamp()));raise


def export(root,out):
    e.require_kaggle(root);verify_manifest(out)
    target=Path('/kaggle/working/weather_ai_phase6b_results.zip');side=target.with_name('weather_ai_phase6b_results_checksum.json')
    if target.exists():
        rec=e.read(side)
        if e.sha(target)!=rec['sha256']:raise ValueError('Existing export differs')
        print(json.dumps(rec),flush=True);return rec
    rec=archive(out,target);e.write(side,rec);print(json.dumps(rec),flush=True);return rec


def validate_locks(lock,policy,cfg):
    """Reconcile saved selection arithmetic only; never fit or select on outer data."""
    import numpy as np
    if lock['selection_role']!='calibration_selection' or lock['fit_role']!='calibration_fit' or policy['role']!='policy_selection' or lock['outer_used'] or policy['outer_used']:raise ValueError('Wrong selection roles')
    for method in e.METHODS:
        if len(lock['bank'][method])!=5:raise ValueError('Event bank schema')
        for rec in lock['bank'][method]:
            record=rec.get('fallback_record',rec)
            if record['type']=='platt' and (not np.isfinite([record['slope'],record['intercept']]).all() or record['slope']<=0):raise ValueError('Invalid Platt parameters')
            if record['type']=='isotonic':
                x,y=np.asarray(record['x']),np.asarray(record['y'])
                if x.ndim!=1 or len(x)!=len(y) or len(x)<2 or not np.isfinite(x).all() or not np.isfinite(y).all() or np.any(np.diff(x)<=0) or np.any(np.diff(y)<0) or np.any((x<0)|(x>1)|(y<0)|(y>1)):raise ValueError('Invalid isotonic knots')
            if record['type'] not in ['identity','platt','isotonic']:raise ValueError('Unknown calibrator type')
            if rec.get('fit_attempted') and not e.eligible(rec['counts'],cfg['calibration_support'][method]):raise ValueError('Ineligible calibration fit')
    if [r['method'] for r in lock['trials']]!=e.METHODS:raise ValueError('Calibration trial order')
    for row in lock['trials']:
        a,b=np.asarray(row['BS']),np.asarray(row['P0_BS'])
        if a.shape!=(5,) or b.shape!=(5,) or np.any(a<0) or np.any(b<0) or not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError('Invalid saved Brier selection loss')
        for key,ix in [('threshold_score',slice(1,5)),('positive_score',slice(0,1))]:
            expected=float(np.mean(a[ix]/b[ix])) if np.all(b[ix]>0) else None
            if (expected is None)!=(row[key] is None) or (expected is not None and not np.isclose(row[key],expected,rtol=1e-12,atol=1e-12)):raise ValueError('Bank score reconciliation')
    for key,selected in [('threshold_score','threshold_method'),('positive_score','positive_method')]:
        rows=lock['trials'];good=[r for r in rows if r[key] is not None]
        expected=next(r['method'] for r in rows if r[key]<=min(v[key] for v in good)+1e-12) if len(good)==3 else 'raw'
        if lock[selected]!=expected:raise ValueError('Bank selection differs from frozen rule')
    for i,event in enumerate(e.EVENTS[1:]):
        rows=[r for r in policy['trials'] if r['event']==event]
        if [r['cutoff'] for r in rows]!=cfg['probability_cutoffs']:raise ValueError('Unregistered policy trial')
        for row in rows:
            ct=[row[n] for n in ['hits','misses','false_alarms','correct_negatives']]
            if any(int(v)!=v or v<0 for v in ct):raise ValueError('Invalid contingency')
            for name,v in e.event_scores(ct).items():
                if (v is None)!=(row[name] is None) or (v is not None and not np.isclose(v,row[name],rtol=1e-12,atol=1e-12)):raise ValueError('Policy metric reconciliation')
        valid=e.eligible(policy['support'][i],cfg['calibration_support']['platt'])
        good=[r for r in rows if r['CSI'] is not None]
        winner=min(good,key=lambda r:(-r['CSI'],r['false_alarms'],-r['cutoff'])) if valid and good else None
        if policy['cutoffs'][i]!=(winner['cutoff'] if winner else .5):raise ValueError('Policy selection mismatch')
        for ratio in cfg['policy_cost_ratios']:
            expected=min(rows,key=lambda r:((r['hits']+r['false_alarms'])/ratio+r['misses'],-r['cutoff']))['cutoff'] if valid else .5
            if policy['cost_cutoffs'][str(ratio)][i]!=expected:raise ValueError('Cost policy selection mismatch')


def derived_float32_match(saved,expected):
    """Cross-platform derived arithmetic only; identity/reference/cache stays exact.

    NumPy/SciPy float32 log/exp can differ by ULPs across platforms. These bounds
    are tighter than the sealed reload fixture2e-5/1e-6; no data is modified.
    """
    import numpy as np
    a,c=np.asarray(saved),np.asarray(expected)
    return a.shape==c.shape and a.dtype==c.dtype==np.float32 and np.isfinite(a).all() and np.isfinite(c).all() and np.allclose(a,c,rtol=2e-6,atol=1e-7)


def validate_result(root,folder):
    """Trusted code only: hashes, complete identities/QC and bounded weight fixtures."""
    import numpy as np
    import pandas as pd
    import lightgbm as lgb
    root,folder=Path(root),Path(folder);m=verify_manifest(folder);payload=root/UPLOAD/'payload';cfg=config(root)
    if any(Path(name).suffix.lower() not in ['.npy','.npz','.json','.csv','.md','.txt','.png','.py','.log','.parquet'] for name in m['files']):raise ValueError('Unregistered result artifact extension')
    if m['input_manifest_sha256']!=e.sha(payload/'dataset_upload_manifest.json') or e.read(folder/'config.json')!=cfg or 'RUN_INCOMPLETE.json' in m['files']:raise ValueError('Result lineage/scope')
    if e.read(folder/'completion.json')['registered_slots']!=72:raise ValueError('Missing candidate slots')
    if e.read(folder/'input_verification.json')['status']!='VERIFIED' or e.read(folder/'smoke.json')['status']!='PASS':raise ValueError('Input/smoke gate evidence missing')
    for name in CODE:
        if e.sha(folder/'sources'/name)!=e.sha(payload/name):raise ValueError('Kaggle source snapshot differs from sealed handoff')
    checks=0;fixtures=0;calfits=0;derived_max_abs=0.;derived_nonidentical=0
    with e.Data(payload) as d:
        for fold in cfg['outer_years']:
            p0=e.Empirical(d,fold,cfg);lock=e.read(folder/f'locks/{fold}/calibration.json');policy=e.read(folder/f'locks/{fold}/policy.json')
            validate_locks(lock,policy,cfg)
            if lock['outer_used'] or policy['outer_used'] or policy['calibration_lock_sha256']!=e.sha(folder/f'locks/{fold}/calibration.json'):raise ValueError('Selection role lock')
            for method in ['platt','isotonic']:calfits+=sum(bool(r['fit_attempted']) for r in lock['bank'][method])
            for head in e.HEADS:
                trials=[e.read(e.trial_path(folder,fold,head,L)/'receipt.json') for L in [4,28]]
                for expected_L,rec in zip([4,28],trials):
                    if (rec['fold'],rec['head'],rec['L'])!=(fold,head,expected_L) or rec['params']!=e.parameters(cfg,fold,head,expected_L):raise ValueError('Unregistered trial settings')
                    path=e.trial_path(folder,fold,head,rec['L'])
                    if rec['input_manifest_sha256']!=m['input_manifest_sha256'] or rec['feature_names']!=e.names(rec['L']) or rec['best_iteration']>240:raise ValueError('Trial lineage/schema')
                    for role,filename,maxn in [('base_fit','fit_case_ids.npy',180000),('base_tune','tune_case_ids.npy',40000)]:
                        with e.mapped(path/filename) as ids:
                            if len(ids)>maxn or ids.dtype.kind not in 'iu' or (len(ids)>1 and np.any(np.diff(ids)<=0)):raise ValueError('Sample identity/limit')
                            oi,lead,grid=d.keys(fold,role,ids);yy=d.flat[oi+lead,4,grid]
                            if head=='mean_positive' and np.any(yy<=0):raise ValueError('Positive conditional mean sampled zero')
                            sr=e.support(yy,d.hours[oi],head if head in e.EVENTS else 'gt0')
                            if sr!=rec['fit_support' if role=='base_fit' else 'tune_support']:raise ValueError('Sample support receipt mismatch')
                    with e.mapped(path/'tune_prediction.npy') as pred,e.mapped(path/'tune_reference.npy') as ref:
                        if rec['score'] is not None and not np.isclose(e.loss(pred,ref,head),rec['score'],rtol=1e-12,atol=1e-12):raise ValueError('Saved base tune loss reconciliation')
                    if rec['train_max_label']>=d.part(fold,'base_tune').origin_hour.min() or rec['selection_max_label']>=d.part(fold,'calibration_fit').origin_hour.min():raise ValueError('Sample label purge')
                    if rec['status']=='SUCCESS':
                        text=(path/'model.txt').read_text(encoding='utf-8')
                        header=next(s for s in text.splitlines() if s.startswith('feature_names='))
                        if header.split('=',1)[1].split()!=e.names(rec['L']) or text.count('\nTree=')!=rec['best_iteration']:raise ValueError('Model text feature/tree contract')
                winner=e.choose(trials);selected=e.read(folder/f'models/{fold}/selected_{head}.json')
                if selected['L']!=winner['L'] or selected['receipt_sha256']!=e.sha(e.trial_path(folder,fold,head,winner['L'])/'receipt.json'):raise ValueError('Base selection does not match tune-only rule')
            for role in e.ROLES[2:]:
                f=folder/f'predictions/{fold}/{role}';part=d.part(fold,role);n=len(part);expected_reference=d.rain(fold,role)
                with ExitStack() as stack:
                    raw=stack.enter_context(e.mapped(f/'raw.npy'));y=stack.enter_context(e.mapped(f/'reference.npy'));hours=stack.enter_context(e.mapped(f/'origin_hour.npy'))
                    if raw.shape!=(n,60,18,9) or y.shape!=(n,60,18) or raw.dtype!=np.float32 or y.dtype!=np.float64 or not np.array_equal(hours,part.origin_hour):raise ValueError('Result identity/shape/type')
                    specs={**{f'cal_{m}':(5,np.float32) for m in ['platt','isotonic']},**{f'four_{m}':(4,np.float32) for m in e.METHODS},'selected_pi':(1,np.float32),'selected_joint_diagnostic':(5,np.float32),'quantiles_adjusted':(3,np.float32),'P3_mean':(1,np.float32),'P0_probability':(5,np.float32),'P0_amount':(1,np.float32),'P0_quantiles':(3,np.float32),'P0_CRPS':(1,np.float64)}
                    arrays={name:stack.enter_context(e.mapped(f/(name+'.npy'))) for name in specs}
                    mask=stack.enter_context(e.mapped(f/'valid_mask.npy'))
                    if mask.shape!=(n,60,18) or mask.dtype!=bool or not mask.all():raise ValueError('Incomplete result mask')
                    if any(a.shape!=(n,60,18,specs[name][0]) or a.dtype!=specs[name][1] for name,a in arrays.items()):raise ValueError('Derived array schema')
                    for j in range(0,n,16):
                        rr=raw[j:j+16]
                        if not np.isfinite(rr).all() or np.any((rr[...,:5]<0)|(rr[...,:5]>1)) or np.any(rr[...,5]<=0) or not np.array_equal(y[j:j+16],expected_reference[j:j+16]):raise ValueError('Result reference/bounds')
                        for name,a in arrays.items():
                            v=a[j:j+16]
                            if not np.isfinite(v).all() or np.any(v<0):raise ValueError('Derived bounds/finite')
                            if name.startswith(('cal_','four_','selected_','P0_probability')) and np.any(v>1):raise ValueError('Derived probability bounds')
                        banks,four,pi,selected,joint=e.bank_outputs(rr,lock)
                        for method in ['platt','isotonic']:
                            saved=arrays['cal_'+method][j:j+16];calc=banks[method]
                            if not derived_float32_match(saved,calc):raise ValueError('Calibrated bank arithmetic outside float32 tolerance')
                            derived_max_abs=max(derived_max_abs,float(np.abs(saved.astype(float)-calc.astype(float)).max()));derived_nonidentical+=int(np.count_nonzero(saved!=calc))
                        if not derived_float32_match(arrays['selected_pi'][j:j+16,...,0],pi) or not derived_float32_match(arrays['P3_mean'][j:j+16,...,0],pi*rr[...,5]):raise ValueError('Pi/mu expectation contract')
                        if np.any(np.diff(arrays['P0_probability'][j:j+16],axis=-1)>0) or np.any(np.diff(arrays['P0_quantiles'][j:j+16],axis=-1)<0):raise ValueError('P0 CDF coherence')
                        with e.mapped(f/'selected_joint_diagnostic.npy') as saved:
                            if not derived_float32_match(saved[j:j+16],joint) or np.any(np.diff(saved[j:j+16],axis=-1)>0):raise ValueError('Joint5 coherence/arithmetic')
                        for method in e.METHODS:
                            with e.mapped(f/('four_'+method+'.npy')) as saved:
                                if not derived_float32_match(saved[j:j+16],four[method]):raise ValueError('Primary4 projection arithmetic')
                        with e.mapped(f/'quantiles_adjusted.npy') as saved:
                            if not np.array_equal(saved[j:j+16],np.maximum(np.sort(rr[...,6:9],axis=-1),0)):raise ValueError('Quantile target/projection')
                        checks+=int(rr.size)
                if role=='outer_evaluation':
                    for base in ['B2_OOF','TCN_mean']:
                        if e.sha(f/(base+'.npy'))!=e.sha(payload/f'inputs/baselines/{fold}/{base}.npy'):raise ValueError('Frozen baseline altered')
                    with e.mapped(f/'DailyPersistence.npy') as saved:
                        expected=d.flat[part.origin_index.to_numpy()[:,None]+(np.arange(60)%4-3),4,:].astype(np.float32)
                        if not np.array_equal(saved,expected):raise ValueError('Daily persistence identity')
            fp=folder/f'fixtures/{fold}/reload.npz';fc=e.read(folder/f'fixtures/{fold}/contract.json')
            if e.sha(fp)!=fc['file_sha256']:raise ValueError('Fixture checksum')
            checked_archive(fp,max_bytes=16*1024**2)
            with np.load(fp,allow_pickle=False) as z:
                ids=z['case_ids'];actual=e.selected_predict(d,p0,folder,fold,'outer_evaluation',ids)
                n=len(d.part(fold,'outer_evaluation'));expected_ids=np.r_[np.arange(1080),np.arange((n-1)*1080,n*1080)].astype(np.int64)
                if not np.array_equal(ids,expected_ids) or not np.array_equal(z['reference'],d.rain(fold,'outer_evaluation').reshape(-1)[ids]):raise ValueError('Fixed fixture identity/reference')
                if not np.allclose(actual,z['raw'],rtol=2e-5,atol=1e-6):raise ValueError('Saved-weight reload fixture')
                _,_,pi,primary,joint=e.bank_outputs(actual,lock)
                if not np.allclose(e.zie(pi,actual[:,5],y=z['reference']),z['crps'],rtol=2e-5,atol=1e-6) or not np.allclose(primary,z['primary'],rtol=2e-5,atol=1e-6):raise ValueError('Calibration/CDF fixture')
                if not np.allclose(joint,z['joint'],rtol=2e-5,atol=1e-6) or not np.allclose(e.zie(pi,actual[:,5],alpha=[.1,.5,.9]),z['quantiles'],rtol=2e-5,atol=1e-6):raise ValueError('Joint/quantile inversion fixture')
                fixtures+=int(actual.size)
    if calfits>40:raise ValueError('Unregistered calibrator budget')
    # Saved-table reconciliation, not independent full forecast metric replay.
    policies=pd.read_csv(folder/'metrics/policies.csv')
    if not np.array_equal(policies[['hits','misses','false_alarms','correct_negatives']].sum(axis=1),policies.N):raise ValueError('Contingency count reconciliation')
    for row in policies.to_dict('records'):
        for metric,value in e.event_scores([row[k] for k in ['hits','misses','false_alarms','correct_negatives']]).items():
            if (value is None)!=pd.isna(row[metric]) or (value is not None and not np.isclose(value,row[metric],rtol=1e-11,atol=1e-12)):raise ValueError('Saved event metric reconciliation')
    probability=pd.read_csv(folder/'metrics/probability.csv')
    finite=probability.P0_Brier>0
    if not np.allclose(probability.loc[finite,'Brier_skill'],1-probability.loc[finite,'Brier']/probability.loc[finite,'P0_Brier'],rtol=1e-10,atol=1e-12) or probability.loc[~finite,'Brier_skill'].notna().any():raise ValueError('Saved Brier skill reconciliation')
    summary=pd.read_csv(folder/'metrics/bootstrap_summary.csv')
    if len(summary)!=160 or summary.duplicated(['fold','lead_group','metric','event','block_days']).any():raise ValueError('Primary bootstrap budget/schema')
    for row in summary.to_dict('records'):
        path=folder/b.safe_name(row['artifact']);checked_archive(path,max_bytes=8*1024**2)
        with np.load(path,allow_pickle=False) as z:
            h=z['origin_hour'];stats=z['origin_sufficient_sums'];rep=z['replicates'];starts=z['starts'];sizes=z['sizes']
            role=pd.read_parquet(payload/'inputs/fold_origin_indices.parquet');part=role[(role.fold==row['fold'])&(role.role=='outer_evaluation')].sort_values('origin_hour')
            expected_seed=e.seed(cfg,row['fold'],row['lead_group'],row['metric'],row['event'],row['block_days'],'paired_calendar')
            if not np.array_equal(h,part.origin_hour) or stats.shape!=(len(h),3) or rep.shape!=(2000,) or starts.shape[0]!=2000 or int(z['seed'])!=expected_seed or row['seed']!=expected_seed:raise ValueError('Bootstrap identity/seed/shape')
            length=int(z['calendar_length'])
            if sizes.sum()!=length or np.any(starts<0) or np.any(starts+sizes>length):raise ValueError('Calendar block bounds')
            good=rep[np.isfinite(rep)]
            if len(good)!=row['defined'] or 2000-len(good)!=row['undefined'] or stats[:,0].sum()!=row['N']:raise ValueError('Bootstrap counts')
            if len(good) and not np.allclose(np.quantile(good,[.025,.975]),[row['CI_low'],row['CI_high']],rtol=1e-10,atol=1e-12):raise ValueError('Saved percentile CI reconciliation')
            effect=(stats[:,1].sum()-stats[:,2].sum())/stats[:,0].sum()
            if not np.isclose(effect,row['point_difference'],rtol=1e-10,atol=1e-12):raise ValueError('Saved origin sums effect reconciliation')
    if e.read(folder/'reproduction.json')['status']!='PASS':raise ValueError('Kaggle metric/PNG replay failed')
    from PIL import Image
    for row in pd.read_csv(folder/'figure_index.csv').to_dict('records'):
        if e.sha(folder/b.safe_name(row['source']))!=row['source_sha256']:raise ValueError('Figure source provenance')
        with Image.open(folder/'figures'/b.safe_name(row['file'])) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299:raise ValueError('Figure format/DPI')
    return dict(status='RESULTS_IMPORTED_AND_STRUCTURALLY_VERIFIED_PENDING_INDEPENDENT_REVIEW',prediction_values=checks,fixture_values=fixtures,calibrator_fit_attempts=calfits,stored_bootstrap_checks=len(summary),calibrated_bank_max_abs_difference=derived_max_abs,calibrated_bank_nonidentical_values=derived_nonidentical,derived_float32_rtol=2e-6,derived_float32_atol=1e-7,identity_reference_frozen_cache='EXACT',full_metric_replay=False,operational=False)


def import_results(root,source,sidecar,dry_run=False):
    root=Path(root);source=Path(source);side=e.read(sidecar);before=guard(root)
    if source.stat().st_size!=side['bytes'] or e.sha(source)!=side['sha256']:raise ValueError('Results ZIP/sidecar checksum')
    runtime=root/'.runtime/weather_ai_phase6b_import';runtime.mkdir(exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='review_',dir=runtime));payload=tmp/'result'
    try:
        extract(source,payload);m=e.read(payload/'experiment_manifest.json');run=valid_id(m['run_id'])
        result=validate_result(root,payload)
        if guard(root)!=before:raise ValueError('Protected production/pilot changed')
        if not dry_run:
            dest=output(root,run)
            if dest.exists():raise FileExistsError('Accepted original destination exists')
            shutil.copytree(payload,dest)
        receipt=dict(**result,run_id=run,zip_sha256=side['sha256'],bytes=side['bytes'],dry_run=dry_run,at_utc=e.stamp(),cleanup='PENDING')
    finally:
        # Known, resolved task-only temporary tree; no mixed-shell recursive operations.
        resolved=tmp.resolve()
        if not resolved.is_relative_to(runtime.resolve()):raise ValueError('Unsafe cleanup target')
        shutil.rmtree(resolved)
    receipt['cleanup']='PASS'
    if not dry_run:e.write(output(root,run)/'import_receipt.json',receipt)
    print(json.dumps(receipt));return receipt


def notebook(root,zip_record,manifest_sha):
    cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},source=s.splitlines(True),outputs=[],execution_count=None))
    md('# Phase6B — probabilistic rainfall\nHandoff v1: PREPARED_FOR_KAGGLE, no scientific results yet. CPU / Internet ON. Upload only the prepared private input ZIP; import this notebook and Run All. No production/CDS/soil inputs. Historical2020-23 is retrospective.')
    code(f'''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess,time
INPUT_PATH = None
RUN_ID = '{DEFAULT_RUN}'
CHECKPOINT_PATH = None
MAX_NEW_FITS = None  # e.g.18 for a training slice; resume SAME input/RUN_ID
INSTALL_DEPENDENCIES = True
WORKSPACE = Path('/kaggle/working/weather_ai_phase6b_workspace_v1')
RUNTIME = Path('/kaggle/working/weather_ai_phase6b_runtime_v1')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Run on Kaggle'
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase6b_input.zip'))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase')=='6B']
    if len(choices)!=1: raise RuntimeError('Attach exactly one Phase6B input v1 Dataset, or set INPUT_PATH. Found: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input')), 'Use attached private Dataset'
def input_bytes(name):
    if INPUT_PATH.is_dir(): return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z: return z.read(name)
metadata_bytes=input_bytes('dataset_upload_manifest.json');metadata=json.loads(metadata_bytes)
assert (metadata.get('phase'),metadata.get('handoff_version'))==('6B',1), 'Attach Phase6B handoff v1'
assert hashlib.sha256(metadata_bytes).hexdigest()=='{manifest_sha}', 'Input manifest mismatch'
if INPUT_PATH.is_file():
    digest=hashlib.sha256()
    with INPUT_PATH.open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024**2),b''):digest.update(chunk)
    assert digest.hexdigest()=='{zip_record['sha256']}', 'Input ZIP checksum mismatch'
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='{e.sha(Path(root)/'kaggle/weather_ai/phase2/pipeline.py')}', 'Bootstrap source mismatch'
p=Path('/kaggle/working/phase6b_bootstrap.py');p.write_bytes(module)
spec=importlib.util.spec_from_file_location('phase6b_bootstrap',p);bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
print('Exact Phase6B input v1 verified. RUN_ID:',RUN_ID)
''')
    code('''os.environ['PIP_NO_CACHE_DIR']='1';os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
WORKER_PYTHON=bootstrap.prepare_runtime(input_bytes('kaggle/weather_ai/phase6b/requirements_kaggle.txt').decode(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
print((RUNTIME/'dependency_imports.json.log').read_text())
''')
    code('''def worker(stage):
    global CHECKPOINT_PATH
    args=['worker','--root',str(WORKSPACE),'--run-id',RUN_ID,'--stage',stage]
    if MAX_NEW_FITS is not None:args+=['--max-new-fits',str(MAX_NEW_FITS)]
    if CHECKPOINT_PATH is not None:args+=['--checkpoint',str(CHECKPOINT_PATH)];CHECKPOINT_PATH=None
    snippet="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";sys.argv=['rain_worker']+"+repr(args)+";runpy.run_module('weather_ai.phase6b.pipeline',run_name='__main__')"
    log=Path('/kaggle/working')/('phase6b_'+stage+'.log')
    with log.open('a',encoding='utf-8') as stream:
        process=subprocess.Popen([str(WORKER_PYTHON),'-I','-u','-c',snippet],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout:print(line,end='');stream.write(line);stream.flush()
        rc=process.wait()
    if rc==75:raise RuntimeError('PAUSED: download checkpoint ZIP/checksum. Resume SAME input/RUN_ID; read printed resource reason.')
    if rc:raise RuntimeError('Stage '+stage+' failed. Keep logs/checkpoint; no completed result claimed.')
worker('preflight')
''')
    descriptions={'smoke':'No scientific fit: history/role/math gates.','fit':'At most72 registered fits; no refit. Checkpoints preserve completed trial receipts.','predict_development':'Generate only calibration-fit/selection/policy roles.','calibrate':'At most40 calibration attempts, registered support and fallback.','policy':'Policy-selection-only cutoffs and hypothetical utility.','predict_outer':'Outer forecasts only after locks; historical retrospective evidence.','derived':'Raw/coherent/quantile/CDF arms and fixed reload fixtures.','metrics':'Same-cohort proper/event/amount/quantile/distribution metrics.','bootstrap':'Paired calendar30/60-day blocks,2000 replicates, nominal intervals.','report':'Reports, scientific PNG300DPI and immutable manifest.','package':'Export results ZIP and checksum. Rerun this cell with SAME RUN_ID if needed.'}
    for stage in STAGES[1:]:md('## '+stage+'\n'+descriptions[stage]);code("worker('"+stage+"')\n")
    md('Download exactly `weather_ai_phase6b_results.zip` and `weather_ai_phase6b_results_checksum.json` from `/kaggle/working`. Do not change RUN_ID merely to repeat export. Do not delete checkpoints to bypass a resource gate. Results remain pending trusted local import and independent review.')
    for i,c in enumerate(cells):c['id']=f'phase6b-{i:02d}'
    e.write(Path(root)/FOLDER/'weather_ai_phase6b.ipynb',dict(nbformat=4,nbformat_minor=5,cells=cells,metadata=dict(kernelspec=dict(name='python3',language='python',display_name='Python3'),language_info=dict(name='python',version='3.13'),kaggle=dict(isGpuEnabled=False,isInternetEnabled=True))))


def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument('command',choices=['prepare','verify','seal','worker','import']);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--run-id',default=DEFAULT_RUN);p.add_argument('--stage',choices=STAGES,default='preflight');p.add_argument('--max-new-fits',type=int);p.add_argument('--checkpoint',type=Path);p.add_argument('--archive',type=Path);p.add_argument('--sidecar',type=Path);p.add_argument('--dry-run',action='store_true');a=p.parse_args()
    if a.max_new_fits is not None and a.max_new_fits<1:raise ValueError('Positive fit slice required')
    if a.command=='prepare':prepare(a.root)
    elif a.command=='seal':seal(a.root)
    elif a.command=='verify':
        m=verify_manifest(a.root/PREP);print(input_info(a.root/UPLOAD/'payload'));print('Preparation manifest verified:',len(m['files']))
    elif a.command=='import':import_results(a.root,a.archive,a.sidecar,a.dry_run)
    else:
        try:worker(a.root,valid_id(a.run_id),a.stage,a.max_new_fits,a.checkpoint)
        except e.Pause as exc:print(str(exc),flush=True);raise SystemExit(75)


if __name__=='__main__':main()

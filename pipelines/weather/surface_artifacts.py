"""Trusted surface result inspection/import and bound checkpoint transport.

Never executes downloaded code or pickle. Import validates hashes, source/input
binding, shape/cohort metadata and a small saved-weight fixture with trusted
local architecture. It does NOT recompute scientific metrics or retrain.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path,PurePosixPath
import re
import shutil
import stat
import tempfile
import zipfile

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
MAX_BYTES=16*2**30
MAX_FILES=30000


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(2**20),b''):h.update(b)
    return h.hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,obj):
    with Path(path).open('x',encoding='utf-8') as f:json.dump(obj,f,indent=2,allow_nan=False)


def safe_name(name):
    if not isinstance(name,str) or not name or '\\' in name or ':' in name or name.startswith('/') or len(name)>512 or any(ord(c)<32 for c in name):
        raise ValueError('Unsafe archive path')
    p=PurePosixPath(name)
    if str(p)!=name or any(x in {'','..','.'} or x.endswith(('.',' ')) or re.match(r'^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)',x,re.I) for x in p.parts):raise ValueError('Unsafe archive path')
    return name


def preflight_archive(archive,*,manifest_name='experiment_manifest.json',max_bytes=MAX_BYTES):
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist();names=[i.filename for i in infos]
        if len(infos)>MAX_FILES or sum(i.file_size for i in infos)>max_bytes:raise ValueError('Archive resource bounds')
        if len({n.casefold() for n in names})!=len(names):raise ValueError('Duplicate/case-collision archive names')
        for info in infos:
            safe_name(info.filename)
            if info.is_dir() or stat.S_ISLNK(info.external_attr>>16) or info.flag_bits&1:raise ValueError('Directory/symlink/encrypted entries prohibited')
        if manifest_name not in names:raise ValueError('Required archive manifest absent')
        mi=z.getinfo(manifest_name)
        if mi.file_size>32*2**20:raise ValueError('Oversize manifest')
        manifest=json.loads(z.read(manifest_name));files=manifest['files']
        if set(names)!=set(files)|{manifest_name}:raise ValueError('Manifest extra/missing archive files')
        for name,expected in files.items():
            safe_name(name)
            if not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('Invalid manifest hash')
            h=hashlib.sha256()
            with z.open(name) as f:
                for b in iter(lambda:f.read(2**20),b''):h.update(b)
            if h.hexdigest()!=expected:raise ValueError('Archive checksum mismatch: '+name)
        return manifest


def extract_verified(archive,target,*,manifest_name='experiment_manifest.json'):
    manifest=preflight_archive(archive,manifest_name=manifest_name)
    target=Path(target);target.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            path=target/safe_name(info.filename);path.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info.filename) as src,path.open('xb') as dst:shutil.copyfileobj(src,dst,2**20)
    return manifest


def checkpoint(out,target,*,input_manifest,config):
    """Call only after worker has returned/paused; exports all committed state."""
    out=Path(out);target=Path(target)
    if not out.is_dir() or not (out/'preflight.json').is_file():raise ValueError('Checkpoint requires real initialized run')
    if target.resolve().is_relative_to(out.resolve()):raise ValueError('Checkpoint archive must be outside the run folder')
    gate=read(out/'preflight.json')
    if gate['input_sha256']!=sha(input_manifest) or gate['config_sha256']!=sha(config):raise ValueError('Checkpoint input/config mismatch')
    if target.exists():raise FileExistsError('Never overwrite checkpoint; choose a new export filename')
    paths=[p for p in out.rglob('*') if p.is_file() and p.name!='checkpoint_transport.json']
    if any(p.is_symlink() for p in out.rglob('*')):raise ValueError('Symlink checkpoint source')
    files={p.relative_to(out).as_posix():sha(p) for p in paths}
    manifest=dict(status='SURFACE_CHECKPOINT_NOT_COMPLETION',files=files,input_manifest_sha256=sha(input_manifest),config_sha256=sha(config),
        created_utc=datetime.now(timezone.utc).isoformat(),completion_claim=False)
    partial=target.with_suffix(target.suffix+'.partial')
    with zipfile.ZipFile(partial,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for name in files:z.write(out/name,name)
        z.writestr('checkpoint_transport.json',json.dumps(manifest,indent=2))
    preflight_archive(partial,manifest_name='checkpoint_transport.json')
    partial.rename(target)
    result=dict(path=str(target),sha256=sha(target),bytes=target.stat().st_size,status='CHECKPOINT_EXPORTED_NOT_COMPLETE')
    write(target.with_suffix('.checksum.json'),result);return result


def restore_checkpoint(archive,out,*,input_manifest,config):
    manifest=preflight_archive(archive,manifest_name='checkpoint_transport.json')
    if manifest['input_manifest_sha256']!=sha(input_manifest) or manifest['config_sha256']!=sha(config):raise ValueError('Checkpoint belongs to another input/config')
    if manifest['status']!='SURFACE_CHECKPOINT_NOT_COMPLETION':raise ValueError('Not a checkpoint')
    out=Path(out)
    if out.exists():
        actual={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='checkpoint_transport.json'}
        if actual!=manifest['files']:raise ValueError('Existing resume folder differs; never overwrite committed work')
        return dict(status='CHECKPOINT_ALREADY_RESTORED_IDENTICAL',out=str(out))
    extract_verified(archive,out,manifest_name='checkpoint_transport.json')
    return dict(status='CHECKPOINT_RESTORED_SAME_INPUT_RUN',out=str(out),complete=False)


def verify_result_folder(folder,*,trusted_input_dir,canonical):
    """Structural acceptance + bounded saved-weight inference, not full evaluator."""
    from training.weather_ai_surface import model as trusted_model
    from training.weather_ai_phase3 import model as base
    folder=Path(folder);trusted_input_dir=Path(trusted_input_dir);canonical=Path(canonical)
    expected=read(trusted_input_dir/'input_manifest.json');cfg=read(trusted_input_dir/'config.json')
    manifest=read(folder/'experiment_manifest.json')
    if manifest['status']!='KAGGLE_SURFACE_COMPLETE_PENDING_TRUSTED_IMPORT':raise ValueError('Incomplete/unrecognized result')
    for rel in ['input_manifest.json','config.json']:
        if manifest['input_bindings'][rel]!=sha(trusted_input_dir/rel):raise ValueError('Trusted input binding mismatch')
    if sha(folder/'sources/input_manifest.json')!=sha(trusted_input_dir/'input_manifest.json'):raise ValueError('Imported input manifest changed')
    # Verify the imported source snapshots against sealed trusted input, NEVER import them.
    for rel,h in expected['files'].items():
        if rel.endswith('.py') or rel in ['config.json','PROTOCOL.md']:
            if sha(folder/'sources'/rel)!=h:raise ValueError('Untrusted result code/config mismatch')
    for rel in ['training/weather_ai_surface/model.py','training/weather_ai_phase3/model.py']:
        if sha(ROOT/rel)!=expected['files'][rel]:raise ValueError('Trusted local architecture differs; use the sealed trusted version')
    original=read(canonical/'manifest.json')
    if sha(canonical/'manifest.json')!=expected['dataset_manifest_sha256']:raise ValueError('Canonical version changed')
    for name in ['normalization.json','valid_hour.npy','states.npy','qc.npy','windows.parquet']:
        if sha(canonical/name)!=original['files'][name]['sha256']:raise ValueError('Canonical payload hash mismatch')
    registry=read(folder/'model_registry.json');lock=read(folder/'selection_lock.json')
    if lock['registry_sha256']!=sha(folder/'model_registry.json') or lock['input_sha256']!=sha(trusted_input_dir/'input_manifest.json') or lock['test_used_for_selection']:
        raise ValueError('Selection/model binding mismatch')
    candidates={a['trial_id']:a for a in cfg['candidates']};wanted={(a,s) for a in candidates for s in cfg['seeds']}
    got={(r['trial_id'],r['seed']) for r in registry['models']}
    if got!=wanted or len(registry['models'])!=len(wanted):raise ValueError('Incomplete fits/model registry')
    norm=read(canonical/'normalization.json')['L28_H60']
    if registry['mean']!=norm['mean'] or registry['scale']!=norm['scale']:raise ValueError('Train normalization changed')
    states=np.load(canonical/'states.npy',mmap_mode='r',allow_pickle=False);qc=np.load(canonical/'qc.npy',mmap_mode='r',allow_pickle=False)
    hours=np.load(canonical/'valid_hour.npy',allow_pickle=False)
    windows=pd.read_parquet(canonical/'windows.parquet');windows=windows[(windows.L==28)&(windows.H==60)]
    fixture_values=0;differences=[];cohorts={}
    try:
        for split in ['validation','test']:
            ids=windows[windows.split==split].origin_index.to_numpy(dtype=np.int64);cohorts[split]=len(ids)
            h=np.load(folder/'predictions'/split/'origin_hours.npy',allow_pickle=False)
            if h.dtype.kind not in 'iu' or not np.array_equal(h,hours[ids]):raise ValueError('Exact origin cohort mismatch')
            for record in registry['models']:
                if record['architecture']!=candidates[record['trial_id']]:raise ValueError('Architecture/control changed')
                path=folder/'predictions'/split/(record['model_id']+'.npy')
                pred=np.load(path,mmap_mode='r',allow_pickle=False)
                try:
                    if pred.shape!=(len(ids),60,7,18) or pred.dtype!=np.float32:raise ValueError('Prediction shape/dtype contract')
                    if split=='validation':
                        import torch
                        net=trusted_model.SurfaceTCN(record['architecture'],registry['mean'],registry['scale']).eval()
                        weights=folder/safe_name(record['weights'])
                        base.load_weights(net,weights,record['weights_sha256'])
                        L=record['architecture']['L'];ix=ids[0]-np.arange(L-1,-1,-1)
                        if np.any(qc[ix]) or not np.array_equal(hours[ix],hours[ids[0]]-np.arange(L-1,-1,-1)*6):raise ValueError('Fixture history QC')
                        pa,fu=base.contexts(hours[ids[:1]],L)
                        with torch.inference_mode():
                            actual=net(torch.from_numpy(np.array(states[ix][None],dtype=np.float32)),torch.from_numpy(pa),torch.from_numpy(fu)).numpy().reshape(60,7,18)
                        expected_values=np.asarray(pred[0]);scale=np.asarray(registry['scale'])[None,:,None]
                        if not np.allclose(actual/scale,expected_values/scale,atol=1e-4,rtol=1e-4):raise ValueError('Small trusted saved-weight fixture mismatch')
                        differences.append(dict(model=record['model_id'],normalized_max_abs=float(np.max(np.abs(actual-expected_values)/scale))))
                        fixture_values+=actual.size
                finally:pred._mmap.close()
            for a in cfg['candidates']:
                path=folder/'predictions'/split/(a['trial_id']+'_mean.npy');pred=np.load(path,mmap_mode='r',allow_pickle=False)
                try:
                    if pred.shape!=(len(ids),60,7,18) or pred.dtype!=np.float32:raise ValueError('Seed mean shape')
                    seeds=[np.load(folder/'predictions'/split/(a['trial_id']+'_s'+str(s)+'.npy'),mmap_mode='r',allow_pickle=False) for s in cfg['seeds']]
                    try:
                        # Bounded first/last-origin identity checks, not full local evaluation.
                        for i in [0,len(ids)-1]:
                            mean=np.mean([p[i] for p in seeds],axis=0,dtype=np.float64).astype(np.float32)
                            if not np.array_equal(mean,pred[i]):raise ValueError('Saved seed mean identity mismatch')
                    finally:
                        for p in seeds:p._mmap.close()
                finally:pred._mmap.close()
        bindings=pd.read_csv(folder/'evaluation/cohort_bindings.csv')
        for split,n in cohorts.items():
            row=bindings[bindings.split==split]
            if len(row)!=1 or int(row.iloc[0].origins)!=n:raise ValueError('Reported cohort count mismatch')
        return dict(status='STRUCTURE_INPUT_COHORT_SMALL_FIXTURE_VERIFIED',cohorts=cohorts,fixture_values=fixture_values,
            fixture_differences=differences,full_metric_recomputation=False,full_forecast_array_recomputation=False,
            operational_approval=False,MOS_benchmark_complete=False)
    finally:states._mmap.close();qc._mmap.close()


def import_result(archive,checksum,*,trusted_input_dir,canonical,destination=None,dry_run=True):
    archive=Path(archive);pin=read(checksum)
    if pin['sha256']!=sha(archive) or pin['bytes']!=archive.stat().st_size:raise ValueError('ZIP/sidecar checksum mismatch')
    manifest=preflight_archive(archive)
    work=ROOT/'.runtime/weather_ai_surface_import';work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='checked_',dir=work) as temporary:
        folder=Path(temporary)/'result';extract_verified(archive,folder)
        result=verify_result_folder(folder,trusted_input_dir=trusted_input_dir,canonical=canonical)
        if dry_run:return dict(**result,imported=False,archive_sha256=pin['sha256'])
        if destination is None:raise ValueError('New research destination required')
        destination=Path(destination).resolve();allowed=(ROOT/'reports/weather_ai/surface_runs').resolve()
        if not destination.is_relative_to(allowed) or destination==allowed:raise ValueError('Import destination must be a new reports/weather_ai/surface_runs/<run>')
        if destination.exists():raise FileExistsError('Never overwrite a result version')
        receipt={**result,'imported':True,'status':'RESULTS_IMPORTED_STRUCTURAL_AND_SMALL_FIXTURE_VERIFIED','archive_sha256':pin['sha256'],
            'source_manifest_sha256':sha(folder/'experiment_manifest.json'),'at_utc':datetime.now(timezone.utc).isoformat(),'trusted_architecture_only':True}
        destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(folder,destination)
        write(destination/'import_receipt.json',receipt)
        return receipt


def bounded_quantile_fixture(path,feature_count):
    """Inspect NPZ headers before NumPy allocation; no pickle/object arrays."""
    expected={'case_ids':((8,),np.dtype('int64')),'origin_hours':((8,),np.dtype('int64')),
        'lead_steps':((8,),np.dtype('int64')),'grid':((8,),np.dtype('int64')),
        'features':((8,feature_count),np.dtype('float32')),'raw':((8,6,3),np.dtype('float32'))}
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())!=len(expected) or set(z.namelist())!={k+'.npy' for k in expected}:raise ValueError('Fixture NPZ members')
        for name,(shape,dtype) in expected.items():
            info=z.getinfo(name+'.npy')
            if info.file_size>2*2**20:raise ValueError('Oversize fixture array')
            with z.open(info) as stream:
                version=np.lib.format.read_magic(stream)
                if version==(1,0):actual_shape,fortran,actual_dtype=np.lib.format.read_array_header_1_0(stream)
                elif version==(2,0):actual_shape,fortran,actual_dtype=np.lib.format.read_array_header_2_0(stream)
                else:raise ValueError('Unsupported fixture NPY version')
                if actual_shape!=shape or actual_dtype!=dtype or actual_dtype.hasobject or fortran:raise ValueError('Fixture array contract')
    with np.load(path,allow_pickle=False) as arrays:return {k:arrays[k].copy() for k in expected}


def quantile_native_prediction(path,features,*,alpha,feature_names,best_iteration):
    """Native text-weight reload only; bounded file, fixed names/objective/alpha."""
    import lightgbm as lgb
    path=Path(path);x=np.asarray(features)
    if path.stat().st_size>16*2**20 or not 1<=best_iteration<=240 or x.shape[1:]!=(len(feature_names),) or not np.isfinite(x).all():raise ValueError('Native quantile reload contract')
    model=lgb.Booster(model_file=str(path))
    if model.feature_name()!=list(feature_names) or model.params.get('objective')!='quantile' or float(model.params.get('alpha',-1))!=alpha or model.num_trees()>best_iteration:
        raise ValueError('Native quantile objective/alpha/features/rounds differ')
    result=model.predict(x,num_iteration=best_iteration,num_threads=4).astype(np.float32)
    if not np.isfinite(result).all():raise ValueError('Nonfinite native quantile fixture')
    return result


def verify_quantile_folder(folder,*,trusted_input_dir):
    """Hashes/metadata + fixed native reload only; no model fit/full evaluator."""
    from contextlib import ExitStack
    from training.weather_ai_probabilistic import experiment as e
    from training.weather_ai_probabilistic import surface_extension as q
    from training.weather_ai_probabilistic import surface_extension_worker as worker
    import lightgbm as lgb
    folder=Path(folder);trusted=Path(trusted_input_dir);sealed=read(trusted/'extension_manifest.json');cfg=read(trusted/'extension_config.json')
    q.validate_protocol(cfg);manifest=read(folder/'experiment_manifest.json')
    if not cfg.get('execution_ready'):raise ValueError('Core-only config cannot claim completed execution')
    if manifest['status']!='KAGGLE_SEVEN_TARGET_QUANTILE_COMPLETE_PENDING_TRUSTED_IMPORT':raise ValueError('Not a completed quantile result')
    if manifest['input_sha256']!=sha(trusted/'extension_manifest.json') or manifest['config_sha256']!=sha(trusted/'extension_config.json'):raise ValueError('Trusted quantile input/config binding')
    if sha(folder/'sources/extension_manifest.json')!=sha(trusted/'extension_manifest.json'):raise ValueError('Saved input manifest changed')
    for rel,h in sealed['files'].items():
        if rel.endswith('.py') or rel in {'extension_config.json','PROTOCOL.md','requirements_kaggle.txt'}:
            if sha(folder/'sources'/rel)!=h:raise ValueError('Result code/config not in sealed input')
    for rel in manifest['files']:
        if Path(rel).suffix in {'.pkl','.pickle'} or Path(rel).name.startswith('.env'):raise ValueError('Executable/secret payload prohibited')
        if rel.endswith('.py') and (not rel.startswith('sources/') or rel[8:] not in sealed['files']):raise ValueError('Unbound result Python; never executed')
    if sha(Path(e.__file__))!=sealed['files']['training/weather_ai_probabilistic/experiment.py']:raise ValueError('Trusted causal feature source differs from training')
    if lgb.__version__!='4.6.0':raise ValueError('Trusted reload requires LightGBM4.6.0')
    local=read(trusted/'local_bindings.json')['files']
    def source(name):
        safe_name(name);path=Path(local[name]).resolve()
        if not path.is_relative_to(ROOT.resolve()) or sha(path)!=sealed['files'][name]:raise ValueError('Trusted local input changed/outside workspace')
        return path
    roles=pd.read_parquet(source('inputs/fold_origin_indices.parquet'))
    registry=read(folder/'model_registry.json')['models'];expected={(f,t,a) for f in cfg['outer_years'] for t in q.TARGETS for a in q.ALPHAS}
    got={(r['fold'],r['target'],r['alpha']) for r in registry}
    if got!=expected or len(registry)!=72:raise ValueError('Quantile registered model budget changed')
    bound=dict(input_manifest_sha256=manifest['input_sha256'],config_sha256=manifest['config_sha256'])
    counts={};differences=[];fixture_values=0;reference_spot_values=0
    with ExitStack() as stack:
        def mapped(path):
            a=np.load(path,mmap_mode='r',allow_pickle=False);stack.callback(a._mmap.close);return a
        states=mapped(source('inputs/canonical/states.npy'));qc=mapped(source('inputs/canonical/qc.npy'))
        hours=np.load(source('inputs/canonical/valid_hour.npy'),allow_pickle=False);flat=states.reshape(len(states),7,18)
        if states.dtype!=np.float64 or qc.dtype!=np.uint8 or states.shape!=qc.shape:raise ValueError('Canonical fixture dtype/shape')
        for fold in cfg['outer_years']:
            part=roles[(roles.fold==fold)&(roles.role=='calibration_selection')].sort_values('origin_hour')
            ids=worker.fixture_case_ids(len(part));case=bounded_quantile_fixture(folder/f'fixtures/{fold}/reload.npz',len(e.names(28)))
            if not np.array_equal(ids,case['case_ids']):raise ValueError('Fixture origins selected outside fixed protocol')
            oi=part.origin_index.to_numpy(np.int64)[ids//1080];lead=(ids//18)%60+1;grid=ids%18
            if not np.array_equal(hours[oi],case['origin_hours']) or not np.array_equal(lead,case['lead_steps']) or not np.array_equal(grid,case['grid']):raise ValueError('Fixture identity mismatch')
            history=oi[:,None]-np.arange(28)
            if np.any(qc[history]):raise ValueError('Fixture historical QC')
            x=e.features(flat,hours,oi,lead,grid,28)
            if not np.allclose(x,case['features'],rtol=2e-6,atol=1e-7):raise ValueError('Causal feature fixture differs')
            for rec in [r for r in registry if r['fold']==fold]:
                target=rec['target'];alpha=rec['alpha'];folder_model=folder/f'models/{fold}/{target}/q{alpha}'
                if read(folder_model/'receipt.json')!=rec or rec['binding']!=bound or rec['feature_names']!=e.names(28) or rec['L']!=28:raise ValueError('Trial registry/feature/binding mismatch')
                for rel,h in rec['files'].items():
                    safe_name(rel)
                    if Path(rel).name!=rel or sha(folder_model/rel)!=h:raise ValueError('Model trial artifact changed')
                params={**cfg['lightgbm'],'alpha':alpha,'seed':e.seed(cfg,fold,target,alpha,'fit')}
                if rec['params']!=params:raise ValueError('Quantile objective/seed/parameters changed')
                for role,key in [('base_fit','fit'),('base_tune','tune')]:
                    p=roles[(roles.fold==fold)&(roles.role==role)].sort_values('origin_hour')
                    if e.identity(p.origin_hour.to_numpy(np.int64))!=rec[key+'_origin_sha256']:raise ValueError('Trial fit/tune chronology changed')
                    sample=np.load(folder_model/(key+'_case_ids.npy'),allow_pickle=False)
                    budget=cfg['sample_fit_cases'] if key=='fit' else cfg['sample_tune_cases']
                    expected_sample=q.case_sample(len(p),budget,seed=e.seed(cfg,fold,target,alpha,role))
                    if sample.dtype!=np.int64 or not np.array_equal(sample,expected_sample):raise ValueError('Sampled role identities/seed differ')
                    if rec[key+'_support']!=q.support(expected_sample,p.origin_hour.to_numpy(np.int64)):raise ValueError('Sampled case/day support differs')
                if rec['status']=='FITTED':
                    actual=quantile_native_prediction(folder_model/'model.txt',x,alpha=alpha,feature_names=e.names(28),best_iteration=rec['best_iteration'])
                elif rec['status']=='PREFIX_FALLBACK':
                    prefix=pd.read_parquet(source(f'inputs/p0_prefix_{fold}.parquet')).state_index.to_numpy(np.int64)
                    fit_part=roles[(roles.fold==fold)&(roles.role=='base_fit')]
                    wanted=np.unique((fit_part.origin_index.to_numpy(np.int64)[:,None]+np.arange(1,61)).ravel())
                    if not np.array_equal(prefix,wanted):raise ValueError('Fallback prefix labels changed')
                    stamp=pd.to_datetime(hours[prefix],unit='h',utc=True);valid=pd.to_datetime(hours[oi]+lead*6,unit='h',utc=True);actual=[]
                    for i in range(8):
                        mask=(stamp.month==valid.month[i])&(stamp.hour==valid.hour[i])
                        if mask.sum()<100:mask=stamp.hour==valid.hour[i]
                        if mask.sum()<100:mask=np.ones(len(prefix),bool)
                        actual.append(np.quantile(flat[prefix[mask],e.CHANNELS.index(target),grid[i]],alpha,method='inverted_cdf'))
                    actual=np.asarray(actual,np.float32)
                else:raise ValueError('Unaccepted trial status')
                expected_prediction=case['raw'][:,q.TARGETS.index(target),q.ALPHAS.index(alpha)]
                if not np.allclose(actual,expected_prediction,rtol=2e-6,atol=1e-6):raise ValueError('Trusted small quantile reload failed')
                differences.append(dict(fold=fold,target=target,alpha=alpha,max_abs=float(np.max(np.abs(actual-expected_prediction)))))
                fixture_values+=len(actual)
            outer=roles[(roles.fold==fold)&(roles.role=='outer_evaluation')].sort_values('origin_hour');n=len(outer);h=outer.origin_hour.to_numpy(np.int64)
            counts[str(fold)]=n
            for role in [*q.DEVELOPMENT,'outer_evaluation']:
                rp=roles[(roles.fold==fold)&(roles.role==role)].sort_values('origin_hour');rn=len(rp)
                native=folder/f'predictions/{fold}/{role}'
                if not np.array_equal(np.load(native/'origin_hours.npy',allow_pickle=False),rp.origin_hour.to_numpy(np.int64)):raise ValueError('Prediction cohort changed')
                raw=mapped(native/'raw_nonrain.npy');ref=mapped(native/'reference_nonrain.npy')
                if raw.shape!=(rn,60,6,18,3) or raw.dtype!=np.float32 or ref.shape!=(rn,60,6,18) or ref.dtype!=np.float64:raise ValueError('Native prediction/reference header')
                for i in [0,rn-1]:
                    canonical=flat[int(rp.iloc[i].origin_index)+np.arange(1,61)][:,q.INDICES]
                    if not np.array_equal(canonical,ref[i]):raise ValueError('Canonical reference spot check')
                    reference_spot_values+=canonical.size
            derived=folder/f'derived/{fold}'
            if not np.array_equal(np.load(derived/'origin_hours.npy',allow_pickle=False),h):raise ValueError('Derived cohort mismatch')
            rain_name=f'frozen_rain/{fold}/quantiles_adjusted.npy'
            if sha(folder/rain_name)!=sealed['files'][rain_name]:raise ValueError('Frozen rainfall forecast changed')
            rain=mapped(folder/rain_name);lock=read(folder/f'locks/{fold}.json')
            rain_p0=mapped(source(f'frozen_rain/{fold}/P0_quantiles.npy'))
            if lock['binding']!=bound or set(lock['targets'])!=set(q.TARGETS):raise ValueError('Calibration target/binding mismatch')
            calibration_hours=roles[(roles.fold==fold)&(roles.role=='calibration_fit')].sort_values('origin_hour').origin_hour.to_numpy(np.int64)
            for target,selection in lock['targets'].items():
                if selection['target']!=target or selection['offset'].get('fit_role')!='calibration_fit' or selection['offset'].get('origin_sha256')!=e.identity(calibration_hours):
                    raise ValueError('Calibration fit role/cohort changed')
            for arm in ['Q_sorted','Q_offset','Q_selected','P0_prefix']:
                pred=mapped(derived/(arm+'.npy'))
                if pred.shape!=(n,60,7,18,3) or pred.dtype!=np.float32:raise ValueError('Seven-target shape/dtype')
                for i in [0,n-1]:
                    expected_rain=rain_p0[i] if arm=='P0_prefix' else rain[i]
                    if not np.array_equal(pred[i,:,4],expected_rain):raise ValueError('Frozen rain forecast/baseline changed')
                    if np.any(np.diff(pred[i],axis=-1)<0) or not np.isfinite(pred[i]).all():raise ValueError('Quantile fixture support/crossing')
                    if np.any(pred[i,:,[4,5]]<0):raise ValueError('Nonnegative rain/SSR support violated')
            reference=mapped(derived/'reference.npy');daily=mapped(derived/'Daily_point.npy')
            if reference.shape!=(n,60,7,18) or reference.dtype!=np.float64 or daily.shape!=reference.shape or daily.dtype!=np.float32:raise ValueError('Derived reference/daily header')
            for i in [0,n-1]:
                origin=int(outer.iloc[i].origin_index)
                if not np.array_equal(reference[i],flat[origin+np.arange(1,61)]):raise ValueError('Seven-target reference fixture changed')
                if not np.array_equal(daily[i],flat[origin+(np.arange(60)%4-3)].astype(np.float32)):raise ValueError('Daily comparator changed')
            selected=mapped(derived/'Q_selected.npy');raw=mapped(folder/f'predictions/{fold}/outer_evaluation/raw_nonrain.npy')
            sorted_=mapped(derived/'Q_sorted.npy');offset=mapped(derived/'Q_offset.npy')
            for ci,target in enumerate(q.TARGETS):
                for i in [0,n-1]:
                    actual=q.apply_bank(raw[i,:,ci],lock['targets'][target]).astype(np.float32)
                    if not np.array_equal(actual,selected[i,:,q.INDICES[ci]]):raise ValueError('Selected calibration bank fixture differs')
                    if not np.array_equal(q.projected(raw[i,:,ci],target).astype(np.float32),sorted_[i,:,q.INDICES[ci]]):raise ValueError('Sorted control fixture differs')
                    actual=q.projected(np.asarray(raw[i,:,ci],float)+lock['targets'][target]['offset']['delta'],target).astype(np.float32)
                    if not np.array_equal(actual,offset[i,:,q.INDICES[ci]]):raise ValueError('Offset control fixture differs')
    return dict(status='QUANTILE_STRUCTURE_ROLE_AND_SMALL_RELOAD_VERIFIED',cohorts=counts,fixture_values=fixture_values,
        reference_spot_values=reference_spot_values,fixture_differences=differences,
        full_metric_recomputation=False,full_prediction_recomputation=False,operational_approval=False,MOS_benchmark_complete=False)


def import_quantile_result(archive,checksum,*,trusted_input_dir,destination=None,dry_run=True):
    archive=Path(archive);pin=read(checksum)
    if pin['sha256']!=sha(archive) or pin['bytes']!=archive.stat().st_size:raise ValueError('ZIP/sidecar mismatch')
    preflight_archive(archive)
    guard_paths=[ROOT/'configs/weather_model_release.json',ROOT/'configs/weather_candidate_release.json',ROOT/'configs/weather_ai_phase4a1.json']
    before={str(p):sha(p) for p in guard_paths if p.is_file()}
    work=ROOT/'.runtime/weather_ai_quantile_import';work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='checked_',dir=work) as temporary:
        folder=Path(temporary)/'result';extract_verified(archive,folder)
        result=verify_quantile_folder(folder,trusted_input_dir=trusted_input_dir)
        if {str(p):sha(p) for p in guard_paths if p.is_file()}!=before:raise ValueError('Production/pilot guard changed')
        if dry_run:return dict(**result,imported=False,archive_sha256=pin['sha256'],production_guard='PASS')
        destination=Path(destination).resolve() if destination else None;allowed=(ROOT/'reports/weather_ai/seven_target_runs').resolve()
        if destination is None or destination==allowed or not destination.is_relative_to(allowed):raise ValueError('New seven_target_runs/<run> destination required')
        if destination.exists():raise FileExistsError('Never overwrite accepted research result')
        receipt={**result,'status':'RESULTS_IMPORTED_STRUCTURAL_AND_SMALL_RELOAD_VERIFIED','imported':True,
            'archive_sha256':pin['sha256'],'at_utc':datetime.now(timezone.utc).isoformat(),'production_guard':'PASS'}
        destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(folder,destination)
        write(destination/'import_receipt.json',receipt)
        return receipt


def verify_final_normalized_folder(folder,*,native_root,native_plan,expected_plan_sha256):
    """Independent cached-data identity check of a Kaggle-normalized input.

    Local structural data verification only: no fit/inference/error metric or
    bootstrap. Authority is the caller-pinned local native plan and accepted
    upstream archives, never a config/plan supplied by the downloaded package.
    """
    from training.weather_ai_surface import final_benchmark as b
    folder=Path(folder);native_root=Path(native_root).resolve();native_plan=Path(native_plan).resolve()
    if not b.f.valid_hash(expected_plan_sha256) or sha(native_plan)!=expected_plan_sha256:raise ValueError('Pinned local native source plan required')
    plan=read(native_plan);gate=b.source_plan_preflight(native_root,plan)
    if gate['missing']:raise ValueError('Missing accepted native sources; no normalized-input acceptance')
    manifest=read(folder/'normalized_input_manifest.json')
    if manifest.get('status')!='NORMALIZED_INPUT_NOT_A_BENCHMARK_RESULT' or manifest.get('source_plan_sha256')!=expected_plan_sha256 or manifest.get('adapter_sha256')!=sha(b.__file__):raise ValueError('Normalized input source/plan binding mismatch')
    actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    if actual!=set(manifest['files'])|{'normalized_input_manifest.json'} or 'normalization_import_receipt.json' in manifest['files']:raise ValueError('Unbound normalized input payload')
    for name,h in manifest['files'].items():
        safe_name(name)
        if not name.endswith(('.json','.npy','.csv')) or Path(name).name in {'failed_run.json','RUN_INCOMPLETE'}:raise ValueError('Only normalized data/JSON/CSV proof allowed')
        if sha(folder/name)!=h:raise ValueError('Normalized payload hash mismatch')
    if (folder/'native_source_plan.json').read_bytes()!=native_plan.read_bytes():raise ValueError('Downloaded plan cannot replace pinned local plan')
    cfg=read(folder/'benchmark_config.json');base=b.configuration(plan['role'])
    if cfg.get('execution_ready') is not True or cfg.get('source_plan_sha256')!=expected_plan_sha256:raise ValueError('Normalized config source binding mismatch')
    for key,value in base.items():
        if key not in {'status','execution_ready','streams'} and cfg.get(key)!=value:raise ValueError('Normalized protocol changed: '+key)
    if {s['model'] for s in cfg['streams']}!=set(base['required_models']) or len(cfg['streams'])!=len(base['required_models']):raise ValueError('Normalized stream set differs')
    for key,name in [('canonical_origins','canonical_origins.npy'),('canonical_reference','canonical_reference.npy')]:
        if cfg[key]['path']!=name or cfg[key]['sha256']!=sha(folder/name):raise ValueError('Normalized canonical descriptor differs')
    expected_h=b.native_hours(b._path(native_root,plan['canonical_origins']['path']),plan['canonical_origins']);b.role_axis(expected_h,plan['role'])
    N=len(expected_h);opened=[];checked=0
    def array(path,shape,dtype):
        value=np.load(path,mmap_mode='r',allow_pickle=False)
        if value.shape!=shape or value.dtype!=np.dtype(dtype):value._mmap.close();raise ValueError('Normalized array shape/dtype mismatch')
        opened.append(value);return value
    try:
        h=array(folder/'canonical_origins.npy',(N,),np.int64)
        if not np.array_equal(h,expected_h):raise ValueError('Normalized origin identity mismatch')
        canonical=array(b._path(native_root,plan['canonical_reference']['path']),(N,60,7,18),np.float64)
        reference=array(folder/'canonical_reference.npy',canonical.shape,np.float64)
        for start in range(0,N,16):
            if not np.isfinite(canonical[start:start+16]).all() or not np.array_equal(reference[start:start+16],canonical[start:start+16]):raise ValueError('Normalized canonical reference differs')
        for stream in plan['streams']:
            rec=next(r for r in cfg['streams'] if r['model']==stream['model']);key=hashlib.sha256(stream['model'].encode()).hexdigest()
            if (rec['model_version'],rec['kind'])!=(stream['model_version'],stream['kind']):raise ValueError('Normalized model/source binding differs')
            native_h=b.native_hours(b._path(native_root,stream['origins']['path']),stream['origins'])
            p=np.load(b._path(native_root,stream['prediction']['path']),mmap_mode='r',allow_pickle=False)
            y=np.load(b._path(native_root,stream['reference']['path']),mmap_mode='r',allow_pickle=False)
            try:hh,pp,yy=b.normalize_native(native_h,p,y,expected_h,canonical)
            finally:p._mmap.close();y._mmap.close()
            for name,expected in [('origins',hh),('prediction',pp),('reference',yy)]:
                relative='streams/'+key+'/'+name+'.npy'
                if rec[name]['path']!=relative or rec[name]['sha256']!=sha(folder/relative):raise ValueError('Normalized member binding differs')
                actual_values=array(folder/relative,expected.shape,expected.dtype)
                if not np.array_equal(actual_values,expected,equal_nan=True):raise ValueError('Normalized values differ from accepted native cache')
                if name=='prediction':checked+=expected.size
            for field,name in [('generation_receipt','generation.json'),('acceptance_receipt','acceptance.json')]:
                relative='streams/'+key+'/'+name
                if rec[field]['path']!=relative or rec[field]['sha256']!=sha(folder/relative):raise ValueError('Normalized receipt descriptor differs')
            gen=read(folder/rec['generation_receipt']['path']);acceptance=read(folder/rec['acceptance_receipt']['path'])
            b.generation_binding(dict(rec,prediction_sha256=rec['prediction']['sha256'],origins_sha256=rec['origins']['sha256'],reference_sha256=rec['reference']['sha256']),gen)
            bindings={k:stream[k]['sha256'] for k in ['prediction','origins','reference','upstream_manifest','upstream_import_receipt']}
            if gen.get('native_bindings')!=bindings or gen.get('source_plan_sha256')!=expected_plan_sha256 or gen.get('source_snapshot_sha256')!=sha(b.__file__) or gen.get('new_model_generation') is not False:raise ValueError('Normalized generation lineage differs')
            if stream.get('external_reference') and gen.get('external_reference_bindings')!={k:stream[k]['sha256'] for k in ['reference_manifest','reference_import_receipt','surface_cohort_bindings']}:
                raise ValueError('Normalized external reference authority differs')
            if acceptance.get('source_plan_sha256')!=expected_plan_sha256 or acceptance.get('upstream_import_receipt_sha256')!=bindings['upstream_import_receipt']:raise ValueError('Normalized acceptance upstream binding differs')
            for field in b.upstream_proof_fields(stream):
                if sha(folder/'upstream'/b.upstream_proof_name(key,field))!=stream[field]['sha256']:raise ValueError('Copied upstream proof differs')
            if stream['kind']=='MOS':
                original=read(b._path(native_root,stream['upstream_generation_receipt']['path']))
                if gen.get('upstream_generation_receipt_sha256')!=stream['upstream_generation_receipt']['sha256'] or any(gen.get(k)!=original[k] for k in ['release_manifest_sha256','replay_fixture_sha256']):raise ValueError('MOS replay proof changed during normalization')
        b.preflight(folder)
        return dict(status='NORMALIZED_INPUT_NATIVE_IDENTITIES_VERIFIED',source_plan_sha256=expected_plan_sha256,
            normalized_manifest_sha256=sha(folder/'normalized_input_manifest.json'),config_sha256=sha(folder/'benchmark_config.json'),
            origins=N,streams=len(cfg['streams']),prediction_values_compared=checked,model_inference=False,forecast_metric_evaluation=False,operational_approval=False)
    finally:
        for value in opened:value._mmap.close()


def import_final_normalized_input(archive,checksum,*,native_root,native_plan,expected_plan_sha256,destination=None,dry_run=True):
    archive=Path(archive);pin=read(checksum)
    if pin['sha256']!=sha(archive) or pin['bytes']!=archive.stat().st_size:raise ValueError('ZIP/sidecar mismatch')
    preflight_archive(archive,manifest_name='normalized_input_manifest.json')
    work=ROOT/'.runtime/weather_ai_final_input_import';work.mkdir(parents=True,exist_ok=True)
    guards=[ROOT/'configs/weather_model_release.json',ROOT/'configs/weather_candidate_release.json',ROOT/'configs/weather_ai_phase4a1.json']
    before={str(p):sha(p) for p in guards if p.is_file()}
    with tempfile.TemporaryDirectory(prefix='checked_',dir=work) as temporary:
        folder=Path(temporary)/'input';extract_verified(archive,folder,manifest_name='normalized_input_manifest.json')
        result=verify_final_normalized_folder(folder,native_root=native_root,native_plan=native_plan,expected_plan_sha256=expected_plan_sha256)
        if {str(p):sha(p) for p in guards if p.is_file()}!=before:raise ValueError('Production/pilot guard changed')
        if dry_run:return dict(**result,imported=False,archive_sha256=pin['sha256'],production_guard='PASS')
        allowed=(ROOT/'reports/weather_ai/final_benchmark_inputs').resolve();destination=Path(destination).resolve() if destination else None
        if destination is None or destination==allowed or not destination.is_relative_to(allowed):raise ValueError('New final_benchmark_inputs/<run> destination required')
        if destination.exists():raise FileExistsError('Never overwrite accepted normalized input')
        receipt={**result,'status':'NORMALIZED_INPUT_IMPORTED_NATIVE_IDENTITIES_VERIFIED','imported':True,'archive_sha256':pin['sha256'],
            'at_utc':datetime.now(timezone.utc).isoformat(),'production_guard':'PASS','scope':'Cached data identity, not scientific/model/operational approval'}
        destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(folder,destination);write(destination/'normalization_import_receipt.json',receipt)
        return receipt


def bounded_final_bootstrap(path,origins,*,days,replicates):
    from training.weather_ai_surface import final_benchmark as b
    labels=b.calendar_blocks(origins,days);K=len(np.unique(labels));R=replicates if K>=2 else 0
    expected={'labels':((len(origins),),np.dtype('int64')),'draw_counts':((R,K),np.dtype('int64')),
        'deltas':((R,3),np.dtype('float64')),'difference':((3,),np.dtype('float64')),
        'model_moments':((len(origins),4),np.dtype('float64')),'baseline_moments':((len(origins),4),np.dtype('float64'))}
    with zipfile.ZipFile(path) as archive:
        if len(archive.infolist())!=len(expected) or set(archive.namelist())!={k+'.npy' for k in expected}:raise ValueError('Bootstrap NPZ members')
        for name,(shape,dtype) in expected.items():
            info=archive.getinfo(name+'.npy')
            if info.file_size>32*2**20:raise ValueError('Bootstrap array too large')
            with archive.open(info) as stream:
                version=np.lib.format.read_magic(stream)
                if version not in {(1,0),(2,0)}:raise ValueError('Unsupported bootstrap NPY header')
                actual,fortran,kind=(np.lib.format.read_array_header_1_0(stream) if version==(1,0) else np.lib.format.read_array_header_2_0(stream))
                if actual!=shape or fortran or kind!=dtype:raise ValueError('Bootstrap header contract mismatch')
    with np.load(path,allow_pickle=False) as archive:
        values={k:archive[k] for k in expected}
    if not np.array_equal(values['labels'],labels) or np.any(values['draw_counts']<0) or np.any(values['draw_counts'].sum(axis=1)!=K):raise ValueError('Bootstrap calendar/draw identity mismatch')
    if not np.array_equal(values['model_moments'][:,0],values['baseline_moments'][:,0]):raise ValueError('Unpaired bootstrap counts')
    for key in ['model_moments','baseline_moments']:
        if not np.isfinite(values[key]).all() or np.any(values[key][:,:3]<0):raise ValueError('Invalid bootstrap moments')
    if np.isinf(values['deltas']).any():raise ValueError('Infinite bootstrap effects')
    return values


def verify_final_point_folder(folder,*,trusted_input_dir):
    """Trusted structural/identity verification, never forecast metric replay.

    Normalized inputs must already be locally trusted. This cannot accept a
    downloaded normalization config as its own authority or repair MOS lineage.
    All aligned values/masks are compared to those pinned cached inputs; no
    model is loaded, fitted or inferred and no downloaded Python is executed.
    """
    from training.weather_ai_surface import final_benchmark as b
    folder=Path(folder);trusted=Path(trusted_input_dir).resolve();cfg=read(trusted/'benchmark_config.json')
    input_receipt=read(trusted/'normalization_import_receipt.json')
    if input_receipt.get('status')!='NORMALIZED_INPUT_IMPORTED_NATIVE_IDENTITIES_VERIFIED' or input_receipt.get('config_sha256')!=sha(trusted/'benchmark_config.json') or input_receipt.get('normalized_manifest_sha256')!=sha(trusted/'normalized_input_manifest.json') or input_receipt.get('source_plan_sha256')!=cfg.get('source_plan_sha256'):
        raise ValueError('Independently accepted normalized input required; downloaded config cannot approve itself')
    gate=b.preflight(trusted)
    if gate['missing'] or cfg.get('execution_ready') is not True:raise ValueError('Complete trusted normalized input required')
    if cfg['required_models']!=b.required_model_names() or cfg['comparisons']!=b.locked_comparisons():raise ValueError('Frozen final point model set required')
    manifest=read(folder/'experiment_manifest.json')
    if manifest.get('status')!='POINT_COMPONENT_COMPLETE_PENDING_TRUSTED_REVIEW_NOT_FULL_PHASE7' or manifest.get('config_sha256')!=sha(trusted/'benchmark_config.json'):
        raise ValueError('Final point completion/config binding mismatch')
    if manifest.get('source_sha256')!=sha(b.__file__) or (folder/'benchmark_source.py').read_bytes()!=Path(b.__file__).read_bytes():raise ValueError('Trusted final point source version mismatch')
    required={'benchmark_config.json','benchmark_source.py','origin_hours.npy','reference.npy','common_mask.npy','cohort.json','metrics.csv',
        'rain_events.csv','rain_intensity.csv','physical_flags.csv','coverage.csv','uncertainty.csv','skill.csv','bootstrap_registry.csv','figure_index.csv','methods_report.md','results_report.md','limitations.csv'}
    if not required<=set(manifest['files']) or (folder/'RUN_INCOMPLETE').exists() or (folder/'failed_run.json').exists():raise ValueError('Incomplete final point payload')
    actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    if actual!=set(manifest['files'])|{'experiment_manifest.json'}:raise ValueError('Unbound final point payload')
    for name,h in manifest['files'].items():
        safe_name(name)
        if name.endswith(('.joblib','.pkl','.pickle','.env')) or name.endswith('.py') and name!='benchmark_source.py':raise ValueError('Untrusted executable final point payload')
        if sha(folder/name)!=h:raise ValueError('Final point output checksum mismatch')
        if name.endswith('.csv') and (folder/name).stat().st_size>32*2**20:raise ValueError('Final point CSV resource bound')
    if (folder/'benchmark_config.json').read_bytes()!=(trusted/'benchmark_config.json').read_bytes():raise ValueError('Result config byte identity mismatch')
    origin=np.load(folder/'origin_hours.npy',allow_pickle=False);b.role_axis(origin,cfg['role'])
    expected_h=np.load(b._path(trusted,cfg['canonical_origins']['path']),allow_pickle=False)
    if not np.array_equal(origin,expected_h):raise ValueError('Result origin identity mismatch')
    shape=(len(origin),60,7,18);opened=[];checked=0;native_counts={}
    try:
        reference=np.load(folder/'reference.npy',mmap_mode='r',allow_pickle=False);opened.append(reference)
        canonical=np.load(b._path(trusted,cfg['canonical_reference']['path']),mmap_mode='r',allow_pickle=False);opened.append(canonical)
        mask=np.load(folder/'common_mask.npy',mmap_mode='r',allow_pickle=False);opened.append(mask)
        if reference.shape!=shape or reference.dtype!=np.dtype('float64') or mask.shape!=shape or mask.dtype!=np.dtype(bool):raise ValueError('Result canonical/mask contract')
        common=np.ones(shape,dtype=bool)
        for start in range(0,len(origin),16):
            if not np.array_equal(reference[start:start+16],canonical[start:start+16]) or not np.isfinite(reference[start:start+16]).all():raise ValueError('Result reference values differ')
        for record in cfg['streams']:
            key=hashlib.sha256(record['model'].encode()).hexdigest()
            output=np.load(folder/'predictions'/(key+'.npy'),mmap_mode='r',allow_pickle=False)
            native=np.load(b._path(trusted,record['prediction']['path']),mmap_mode='r',allow_pickle=False)
            native_h=np.load(b._path(trusted,record['origins']['path']),allow_pickle=False)
            try:
                if output.shape!=shape or output.dtype!=native.dtype:raise ValueError('Aligned output dtype/shape mismatch')
                indices=np.searchsorted(native_h,origin);present=indices<len(native_h)
                present[present]&=native_h[indices[present]]==origin[present]
                count=0
                for start in range(0,len(origin),16):
                    stop=min(len(origin),start+16);part=present[start:stop]
                    expected=np.full((stop-start,60,7,18),np.nan,dtype=native.dtype)
                    expected[part]=native[indices[start:stop][part]]
                    if not np.array_equal(output[start:stop],expected,equal_nan=True):raise ValueError('Aligned prediction differs from trusted cached source')
                    valid=np.isfinite(expected);common[start:stop]&=valid;count+=int(valid.sum());checked+=expected.size
                native_counts[record['model']]=count
            finally:output._mmap.close();native._mmap.close()
            for kind in ['generation_receipt','acceptance_receipt']:
                path=folder/'stream_receipts'/(key+'.'+kind+'.json')
                if sha(path)!=record[kind]['sha256']:raise ValueError('Changed stream receipt')
        if not np.array_equal(mask,common):raise ValueError('Result common cohort mask mismatch')
        identity=b.identity_hash(origin,common);cohort=read(folder/'cohort.json')
        if cohort['sha256']!=identity or cohort['origins']!=len(origin) or cohort['cases']!=int(common.sum()):raise ValueError('Reported common cohort identity/count differs')
        coverage=pd.read_csv(folder/'coverage.csv')
        if len(coverage)!=len(cfg['required_models']) or set(coverage.model)!=set(cfg['required_models']):raise ValueError('Coverage model set mismatch')
        for row in coverage.to_dict('records'):
            if int(row['native_cases'])!=native_counts[row['model']] or int(row['common_cases'])!=int(common.sum()) or row['common_cohort_sha256']!=identity:raise ValueError('Coverage count/hash mismatch')
        metrics=pd.read_csv(folder/'metrics.csv')
        if set(metrics.model)!=set(cfg['required_models']) or set(metrics.target)!=set(b.f.TARGETS):raise ValueError('Metric axes/model set differs')
        for row in metrics.to_dict('records'):
            if row['unit']!=b.f.UNITS[b.f.TARGETS.index(row['target'])]:raise ValueError('Metric target unit mismatch')
        for (model,target),rows in metrics.groupby(['model','target']):
            if set(rows.loc[rows.axis=='lead','group'].astype(str))!={str(v) for v in b.f.LEADS} or set(rows.loc[rows.axis=='lead_group','group'])!=set(b.GROUPS):raise ValueError('Missing lead/group metric axes')
        registry=pd.read_csv(folder/'bootstrap_registry.csv');expected_keys={f'{m}|{base}|{t}|{group}|{days}'
            for m,base in cfg['comparisons'] for t in b.f.TARGETS for group in b.GROUPS for days in cfg['bootstrap']['days']}
        if len(registry)!=len(expected_keys) or set(registry.key)!=expected_keys:raise ValueError('Missing raw bootstrap comparisons')
        for row in registry.to_dict('records'):
            model,baseline,target,group,days=row['key'].split('|');days=int(days)
            name='bootstrap/'+hashlib.sha256(row['key'].encode()).hexdigest()+'.npz'
            expected_seed=(cfg['bootstrap']['seed']+int(hashlib.sha256(row['key'].encode()).hexdigest()[:16],16))%(2**31)
            if row['path']!=name or row['sha256']!=sha(folder/name) or int(row['seed'])!=expected_seed:raise ValueError('Bootstrap registry binding mismatch')
            raw=bounded_final_bootstrap(folder/name,origin,days=days,replicates=cfg['bootstrap']['replicates'])
            lo,hi=b.GROUPS[group];counts=common[:,lo:hi,b.f.TARGETS.index(target)].reshape(len(origin),-1).sum(axis=1)
            if not np.array_equal(raw['model_moments'][:,0],counts):raise ValueError('Bootstrap case counts do not match common cohort')
        figures=pd.read_csv(folder/'figure_index.csv')
        from PIL import Image
        for row in figures.to_dict('records'):
            if sha(folder/safe_name(row['source']))!=row['source_sha256']:raise ValueError('Figure source hash differs')
            with Image.open(folder/safe_name(row['figure'])) as im:
                if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299:raise ValueError('Figure format/DPI')
        return dict(status='FINAL_POINT_STRUCTURE_CACHED_IDENTITIES_VERIFIED_NOT_FULL_PHASE7',origins=len(origin),streams=len(cfg['required_models']),
            prediction_values_compared=checked,common_cases=int(common.sum()),cohort_sha256=identity,figures=len(figures),
            model_inference=False,full_metric_recomputation=False,bootstrap_resampling=False,operational_approval=False,full_phase7_complete=False)
    finally:
        for array in opened:array._mmap.close()


def import_final_point_result(archive,checksum,*,trusted_input_dir,destination=None,dry_run=True):
    archive=Path(archive);pin=read(checksum)
    if pin['sha256']!=sha(archive) or pin['bytes']!=archive.stat().st_size:raise ValueError('ZIP/sidecar mismatch')
    preflight_archive(archive)
    guards=[ROOT/'configs/weather_model_release.json',ROOT/'configs/weather_candidate_release.json',ROOT/'configs/weather_ai_phase4a1.json']
    before={str(p):sha(p) for p in guards if p.is_file()}
    work=ROOT/'.runtime/weather_ai_final_point_import';work.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='checked_',dir=work) as temporary:
        folder=Path(temporary)/'result';extract_verified(archive,folder)
        result=verify_final_point_folder(folder,trusted_input_dir=trusted_input_dir)
        if {str(p):sha(p) for p in guards if p.is_file()}!=before:raise ValueError('Production/pilot guard changed')
        if dry_run:return dict(**result,imported=False,archive_sha256=pin['sha256'],production_guard='PASS')
        allowed=(ROOT/'reports/weather_ai/final_point_runs').resolve();destination=Path(destination).resolve() if destination else None
        if destination is None or destination==allowed or not destination.is_relative_to(allowed):raise ValueError('New final_point_runs/<run> research destination required')
        if destination.exists():raise FileExistsError('Never overwrite accepted research result')
        receipt={**result,'status':'RESULTS_IMPORTED_CACHED_IDENTITY_VERIFIED_NOT_FULL_PHASE7','imported':True,
            'archive_sha256':pin['sha256'],'at_utc':datetime.now(timezone.utc).isoformat(),'production_guard':'PASS'}
        destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(folder,destination);write(destination/'import_receipt.json',receipt)
        return receipt


def bounded_mos_fixture_frame(path,*,expected_rows,expected_schema):
    """Reject impossible Parquet shapes/types/decoded sizes before allocation."""
    import pyarrow.parquet as pq
    path=Path(path);limit=32*2**20
    if type(expected_rows) is not int or not 0<expected_rows<=60*7*18 or path.stat().st_size>limit:raise ValueError('MOS fixture byte/row bound')
    reader=pq.ParquetFile(path)
    try:
        meta=reader.metadata
        if meta.num_rows!=expected_rows or meta.num_row_groups>64 or not reader.schema_arrow.equals(expected_schema,check_metadata=False):raise ValueError('MOS fixture Parquet header shape/schema bound')
        groups=[meta.row_group(i) for i in range(meta.num_row_groups)]
        if sum(g.total_byte_size for g in groups)>limit or sum(g.column(i).total_uncompressed_size for g in groups for i in range(g.num_columns))>limit:
            raise ValueError('MOS fixture decoded-byte bound')
        return reader.read().to_pandas()
    finally:reader.close()


def _mos_runtime_record(folder,trusted_input_dir):
    """Check saved isolated-runtime evidence; never import its Python/packages."""
    import math
    from packaging.requirements import Requirement
    from packaging.markers import default_environment
    folder=Path(folder);trusted_input_dir=Path(trusted_input_dir);setup=folder/'runtime_setup'
    lock=read(setup/'runtime_ready.json');requirements=trusted_input_dir/'requirements.txt'
    minor=lock.get('python_minor')
    if minor not in [[3,10],[3,11],[3,12],[3,13]] or lock.get('isolation')!='venv; system_site_packages=false' or lock.get('requirements_sha256')!=sha(requirements):
        raise ValueError('MOS isolated-runtime lock/requirements mismatch')
    probe=(setup/'dependency_imports.json.log').read_text(encoding='utf-8')
    if len(probe)>8*2**20 or 'Error in sitecustomize' in probe:raise ValueError('Invalid MOS runtime import log')
    # The pinned bootstrap logs the command as one JSON line, then the probe JSON.
    try:record=json.loads(probe.split('\n',1)[1])
    except (ValueError,IndexError) as exc:raise ValueError('MOS runtime probe JSON absent') from exc
    python=record.get('python','');prefix=record.get('prefix','');executable=record.get('executable','')
    if not python.startswith(f'{minor[0]}.{minor[1]}.') or not prefix.startswith('/kaggle/working/') or not executable.startswith(prefix+'/') or not executable.endswith('/bin/python') or prefix==record.get('base_prefix') or record.get('matplotlib_backend','').lower()!='agg':
        raise ValueError('MOS runtime is not the declared isolated headless Kaggle interpreter')
    packages={re.sub('[-_.]+','-',name).lower():version for name,version in record['packages'].items()}
    env=default_environment();env.update(python_version='.'.join(map(str,minor)),python_full_version=python.split()[0],sys_platform='linux',platform_system='Linux',implementation_name='cpython')
    for line in requirements.read_text().splitlines():
        line=line.split('#',1)[0].strip()
        if not line:continue
        req=Requirement(line)
        if req.marker is not None and not req.marker.evaluate(env):continue
        name=re.sub('[-_.]+','-',req.name).lower();version=packages.get(name)
        if version is None or not req.specifier.contains(version,prereleases=True):raise ValueError('MOS saved runtime package does not match pinned profile: '+name)
    if packages.get('scikit-learn')!='1.6.1':raise ValueError('MOS native replay requires scikit-learn1.6.1')
    if 'No broken requirements found.' not in (setup/'dependency_check.log').read_text():raise ValueError('MOS pip check success evidence absent')
    runtime=read(folder/'runtime.json')
    attempts=list((folder/'attempts').glob('*.json'));total=0.;completed=0
    for path in attempts:
        attempt=read(path);seconds=attempt.get('seconds')
        if type(seconds) not in (int,float) or not math.isfinite(seconds) or seconds<0 or attempt.get('status') not in {'COMPLETED','FAILED','PAUSED'}:raise ValueError('Invalid MOS worker attempt timing')
        completed+=attempt['status']=='COMPLETED';total+=seconds
    if completed!=1 or not math.isclose(total,runtime.get('recorded_worker_seconds',float('nan')),rel_tol=1e-12,abs_tol=1e-8):raise ValueError('MOS worker timing/attempt ledger mismatch')
    resource=runtime['resources']
    if resource['threads']!=4 or resource['minimum_available_ram']<4*2**30 or resource['available_ram']<resource['minimum_available_ram'] or resource['free_disk']<resource['required_free_disk']:raise ValueError('MOS resource gate failed')
    return dict(saved_python=python,sklearn_version=packages['scikit-learn'],runtime_evidence='KAGGLE_SAVED_RECORD_CHECKED_NOT_LOCAL_NATIVE_REPLAY',attempts=len(attempts),
        failed_attempts_logged=sum(read(p)['status']=='FAILED' for p in attempts),recorded_worker_seconds=total,independent_local_model_reload=False,true_peak_measured=False)


def verify_mos_replay_folder(folder,*,trusted_input_dir,expected_input_sha256):
    """All identity/mask/provenance checks, with NO model load or loss scoring.

    The two original native reload fixtures were produced on Kaggle. Local
    acceptance compares their exact inputs/keys/cache values; it does not claim
    independent native inference in a different scikit-learn environment.
    """
    from training.weather_ai_surface import mos_replay as m
    from training.weather_ai_surface import final_benchmark as b
    import pyarrow.parquet as pq
    import ast
    folder=Path(folder).resolve();trusted=Path(trusted_input_dir).resolve()
    doc,binding=m.verify_input(trusted,expected_input_sha256)
    if (folder/'experiment_manifest.json').stat().st_size>32*2**20:raise ValueError('Oversize MOS result manifest')
    manifest=read(folder/'experiment_manifest.json')
    if manifest.get('status')!='MOS_REPLAY_GENERATED_PENDING_TRUSTED_ACCEPTANCE' or manifest.get('version')!=m.VERSION or manifest.get('input_manifest_sha256')!=expected_input_sha256 or manifest.get('operational') is not False:
        raise ValueError('MOS completed result/input binding mismatch')
    actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    if any(p.is_symlink() for p in folder.rglob('*')) or actual!=set(manifest['files'])|{'experiment_manifest.json'}:raise ValueError('MOS unmanifested/linked result payload')
    for name,h in manifest['files'].items():
        safe_name(name)
        if Path(name).suffix.lower() in {'.pkl','.pickle','.joblib','.pyc','.pyo'} or name.endswith('.py') and name!='worker_source.py':raise ValueError('MOS result must not ship executable/model weights')
        if Path(name).suffix.lower() in {'.json','.csv','.log'} and (folder/name).stat().st_size>8*2**20:raise ValueError('MOS metadata byte bound')
        if not re.fullmatch('[0-9a-f]{64}',h) or sha(folder/name)!=h:raise ValueError('MOS result payload changed')
    if (folder/'RUN_INCOMPLETE').exists() or sha(folder/'worker_source.py')!=doc['worker_sha256'] or sha(folder/'mos_input_manifest.json')!=expected_input_sha256 or read(folder/'source_binding.json')!=binding:
        raise ValueError('MOS source/worker seal mismatch')
    preflight=read(folder/'preflight.json')
    if preflight.get('input_sha256')!=expected_input_sha256 or preflight.get('config_sha256')!=expected_input_sha256 or preflight.get('worker_sha256')!=doc['worker_sha256']:raise ValueError('MOS preflight binding mismatch')
    runtime=_mos_runtime_record(folder,trusted)
    if set(doc['roles'])!={'diagnostic_2024','historical_exploratory_2025_2026'}:raise ValueError('Both MOS retrospective roles required')
    fixtures=read(folder/'replay_fixture.json');fixture_map={r['origin_hour']:r for r in fixtures}
    expected_origins=sum(len(np.load(trusted/meta['origins'],allow_pickle=False)) for meta in doc['roles'].values())
    diagnostics=pd.read_csv(folder/'processing_metrics.csv',keep_default_na=False,nrows=expected_origins+1)
    if diagnostics.duplicated(['role','origin_hour']).any():raise ValueError('Duplicate MOS processing identity')
    cache={};checked=0;fixture_values=0;missing=0;cohorts={};commit_names=set();seen_diagnostics=set()
    for role,meta in doc['roles'].items():
        origin=np.load(trusted/meta['origins'],allow_pickle=False);b.role_axis(origin,role);cohorts[role]=len(origin)
        for key in ['origins','reference']:
            if sha(folder/role/(key+'.npy'))!=sha(trusted/meta[key]):raise ValueError('MOS canonical reference/origin bytes changed')
        reference=np.load(folder/role/'reference.npy',mmap_mode='r',allow_pickle=False)
        try:
            if reference.dtype!=np.dtype('float64') or reference.shape!=(len(origin),60,7,18) or not np.isfinite(reference).all():raise ValueError('MOS canonical reference contract')
        finally:reference._mmap.close()
        receipt=read(folder/role/'generation_receipt.json')
        expected=dict(status='PREDICTIONS_GENERATED_AND_VERIFIED',method='PINNED_RELEASE_REPLAY',model_version=binding['release_id'],
            prediction_sha256=sha(folder/role/'prediction.npy'),origins_sha256=sha(folder/role/'origins.npy'),reference_sha256=sha(folder/role/'reference.npy'),
            unit_contract_sha256=b.digest(b.unit_contract()),source_snapshot_sha256=doc['adapter_sha256'],release_manifest_sha256=doc['release_manifest_sha256'],
            replay_fixture_sha256=sha(folder/'replay_fixture.json'),input_manifest_sha256=expected_input_sha256,worker_sha256=doc['worker_sha256'],
            available_at_contract='NOT_AVAILABLE_RETROSPECTIVE',adapter_binding=binding,historical_predictions_reproduced=False,deployed_production_code_verified=False,model_fit=False,production_activation=False)
        if receipt!=expected:raise ValueError('MOS generation receipt/source/unit binding mismatch')
        prediction=np.load(folder/role/'prediction.npy',mmap_mode='r',allow_pickle=False)
        try:
            if prediction.shape!=(len(origin),60,7,18) or prediction.dtype!=np.dtype('float64'):raise ValueError('MOS prediction shape/dtype contract')
            for i,hour in enumerate(origin):
                names=meta['gold']
                if 'gold_by_month' in meta:
                    month=pd.to_datetime(int(hour),unit='h',utc=True).strftime('%Y-%m')
                    if month not in meta['gold_by_month']:raise ValueError('MOS required source month absent')
                    names=[meta['gold_by_month'][month]]
                parts=[];sources=[]
                for name in names:
                    if name not in cache:
                        reader=pq.ParquetFile(trusted/name)
                        try:frame=reader.read(columns=list(m.SOURCE_COLUMNS)).to_pandas()
                        finally:reader.close()
                        cache.clear() # bounded one source month; no entire source corpus in RAM
                        cache[name]={int(pd.Timestamp(k).timestamp()//3600):v for k,v in frame.groupby('run_time_utc',sort=False)}
                    rows=cache[name].get(int(hour))
                    if rows is not None:parts.append(rows);sources.append(dict(path=name,rows=len(rows),sha256=doc['files'][name]))
                frame=pd.concat(parts,ignore_index=True) if parts else None
                mask=np.zeros((60,7,18),dtype=bool)
                if frame is not None:
                    li=pd.Index(m.f.LEADS).get_indexer(frame.lead_time_hours);ci=pd.Index(m.f.TARGETS).get_indexer(frame.target)
                    yi=pd.Index(m.f.LATITUDE).get_indexer(frame.latitude);xi=pd.Index(m.f.LONGITUDE).get_indexer(frame.longitude)
                    if any(np.any(v<0) for v in [li,ci,yi,xi]):raise ValueError('MOS source identity outside exact contract')
                    mask[li,ci,yi*3+xi]=True
                    if int(mask.sum())!=len(frame):raise ValueError('Duplicate MOS source target identity')
                if np.isinf(prediction[i]).any() or not np.array_equal(np.isfinite(prediction[i]),mask):raise ValueError('MOS prediction support filled/dropped source cases')
                checked+=prediction[i].size;missing+=int((~mask).sum())
                commit_name=f'commits/{role}_{int(hour)}.json';commit_names.add(commit_name);commit=read(folder/commit_name)
                if commit['input_sha256']!=expected_input_sha256 or commit['worker_sha256']!=doc['worker_sha256'] or commit['slice_sha256']!=m._slice_sha(prediction[i]):raise ValueError('MOS origin commit/cache mismatch')
                d=commit['diagnostics'];row=diagnostics.loc[diagnostics.role.eq(role)&diagnostics.origin_hour.eq(hour)]
                if len(row)!=1 or d['role']!=role or d['origin_hour']!=hour or d['emitted_cases']!=int(mask.sum()) or d['original_cases']!=int(mask.sum()) or d['source_rows']!=sources:
                    raise ValueError('MOS source/diagnostic count mismatch')
                if d['status']!=('REPLAYED_NATIVE_SUPPORT' if frame is not None else 'NO_NATIVE_SOURCE_ISSUE'):raise ValueError('MOS native source status mismatch')
                if frame is not None:
                    known=len(frame.drop_duplicates(list(m.KEYS)))
                    details=dict(known_predictor_states=known,context_inference_rows=known*7,reconstructed_inference_rows=known*7-len(frame),
                        missing_predictor_states=1080-known,labels_as_inputs=False,observations_created=False,
                        emitted_support='original Gold target case keys only',historical_prediction_equivalence='NOT_AVAILABLE')
                    if any(d.get(k)!=v for k,v in details.items()):raise ValueError('MOS source context diagnostics mismatch')
                seen_diagnostics.add((role,int(hour)))
                for key in ['status','emitted_cases','original_cases']:
                    if row.iloc[0][key]!=d[key]:raise ValueError('MOS processing table differs from origin commit')
                if ast.literal_eval(row.iloc[0].source_rows)!=sources:raise ValueError('MOS processing source provenance mismatch')
                required_fixture=role=='diagnostic_2024' and i in {0,len(origin)-1}
                if required_fixture:
                    if int(hour) not in fixture_map or commit['fixture']!=fixture_map[int(hour)] or frame is None:raise ValueError('MOS fixed diagnostic reload fixture absent/substituted')
                    fixture=fixture_map[int(hour)];prepared=m.prepare_issue(frame,origin=pd.to_datetime(int(hour),unit='h',utc=True).to_pydatetime());prefix=f'fixture_{int(hour)}'
                    if fixture.get('role')!=role or fixture['values']!=len(frame) or fixture['atol']!=1e-8 or fixture['rtol']!=0:raise ValueError('MOS fixed fixture tolerance/identity mismatch')
                    for leaf,key in [('inputs.parquet','inputs_sha256'),('original_keys.parquet','original_keys_sha256'),('expected.parquet','expected_sha256')]:
                        name=prefix+'/'+leaf
                        if sha(folder/name)!=fixture[key] or commit['fixture_files'].get(name)!=fixture[key]:raise ValueError('MOS reload fixture file binding mismatch')
                    import pyarrow as pa
                    input_schema=pa.Table.from_pandas(prepared.input_frame,preserve_index=False).schema
                    key_schema=pa.Table.from_pandas(prepared.original_keys,preserve_index=False).schema
                    actual_input=bounded_mos_fixture_frame(folder/prefix/'inputs.parquet',expected_rows=len(prepared.input_frame),expected_schema=input_schema)
                    pd.testing.assert_frame_equal(actual_input,prepared.input_frame,check_exact=True)
                    keys=bounded_mos_fixture_frame(folder/prefix/'original_keys.parquet',expected_rows=len(prepared.original_keys),expected_schema=key_schema)
                    pd.testing.assert_frame_equal(keys,prepared.original_keys,check_exact=True)
                    values=bounded_mos_fixture_frame(folder/prefix/'expected.parquet',expected_rows=len(keys),expected_schema=key_schema.append(pa.field('corrected_value',pa.float64())))
                    if list(values.columns)!=[*m.KEYS,'target','corrected_value']:raise ValueError('MOS reload expected schema mismatch')
                    pd.testing.assert_frame_equal(values[[*m.KEYS,'target']],keys,check_exact=True)
                    li=pd.Index(m.f.LEADS).get_indexer(values.lead_time_hours);ci=pd.Index(m.f.TARGETS).get_indexer(values.target)
                    yi=pd.Index(m.f.LATITUDE).get_indexer(values.latitude);xi=pd.Index(m.f.LONGITUDE).get_indexer(values.longitude)
                    if not np.array_equal(values.corrected_value.to_numpy(float),prediction[i,li,ci,yi*3+xi]):raise ValueError('MOS reload fixture/cache numerical identity mismatch')
                    fixture_values+=len(values)
                elif commit.get('fixture') is not None or commit.get('fixture_files'):raise ValueError('MOS unexpected non-prespecified reload fixture')
        finally:prediction._mmap.close()
    if len(fixtures)!=2 or set(fixture_map)!={int(v) for v in np.load(trusted/doc['roles']['diagnostic_2024']['origins'],allow_pickle=False)[[0,-1]]}:raise ValueError('MOS requires exactly two fixed reload fixtures')
    if set((p.relative_to(folder).as_posix()) for p in (folder/'commits').glob('*.json'))!=commit_names or len(diagnostics)!=len(seen_diagnostics):raise ValueError('MOS extra/missing origin commit or processing row')
    return dict(status='MOS_REPLAY_INPUT_SOURCE_SUPPORT_CACHE_FIXTURES_STRUCTURALLY_VERIFIED',cohorts=cohorts,prediction_values_checked=checked,missing_target_values=missing,
        fixture_values_compared=fixture_values,model_version=binding['release_id'],input_manifest_sha256=expected_input_sha256,source_manifest_sha256=sha(folder/'experiment_manifest.json'),
        source_snapshot_sha256=doc['adapter_sha256'],release_manifest_sha256=doc['release_manifest_sha256'],
        generation_scope='NEW_PINNED_CONFIGURED_RELEASE_AND_CURRENT_ADAPTER_FORWARD_REPLAY',native_runtime=runtime,
        model_inference=False,full_metric_recomputation=False,historical_prediction_lineage_repaired=False,deployed_production_code_verified=False,operational_approval=False,full_phase7_complete=False)


def import_mos_replay_result(archive,checksum,*,trusted_input_dir,expected_input_sha256,destination=None,dry_run=True):
    import uuid
    archive=Path(archive);pin=read(checksum)
    if pin['sha256']!=sha(archive) or pin['bytes']!=archive.stat().st_size:raise ValueError('MOS ZIP/sidecar mismatch')
    preflight_archive(archive)
    guards=[ROOT/p for p in ['configs/weather_model_release.json','configs/weather_candidate_release.json','configs/weather_ai_phase4a1.json','backend/app/main.py']]
    before={str(p):sha(p) for p in guards if p.is_file()}
    work=ROOT/'.runtime/weather_ai_mos_import';work.mkdir(parents=True,exist_ok=True)
    pending=None
    try:
        # Scope closes every Parquet reader/mmap before Windows temporary cleanup.
        # Official receipt is published only AFTER that cleanup has succeeded.
        with tempfile.TemporaryDirectory(prefix='checked_',dir=work) as temporary:
            folder=Path(temporary)/'result';extract_verified(archive,folder)
            result=verify_mos_replay_folder(folder,trusted_input_dir=trusted_input_dir,expected_input_sha256=expected_input_sha256)
            if {str(p):sha(p) for p in guards if p.is_file()}!=before:raise ValueError('MOS production/pilot guard changed')
            if not dry_run:
                allowed=(ROOT/'reports/weather_ai/mos_replay_runs').resolve();destination=Path(destination).resolve() if destination else None
                if destination is None or destination==allowed or not destination.is_relative_to(allowed):raise ValueError('New mos_replay_runs/<run> research destination required')
                if destination.exists():raise FileExistsError('Never overwrite accepted MOS replay')
                destination.parent.mkdir(parents=True,exist_ok=True);pending=destination.with_name('.'+destination.name+'.pending_'+uuid.uuid4().hex)
                shutil.copytree(folder,pending)
        if {str(p):sha(p) for p in guards if p.is_file()}!=before:raise ValueError('MOS production/pilot guard changed after cleanup')
        if dry_run:return dict(**result,imported=False,archive_sha256=pin['sha256'],production_guard='PASS',cleanup='PASS')
        receipt={**result,'status':'RESULTS_IMPORTED_MOS_REPLAY_STRUCTURALLY_VERIFIED_NATIVE_RELOAD_KAGGLE_ONLY','imported':True,
            'archive_sha256':pin['sha256'],'at_utc':datetime.now(timezone.utc).isoformat(),'production_guard':'PASS','cleanup':'PASS'}
        write(pending/'import_receipt.json',receipt)
        if destination.exists():raise FileExistsError('Never overwrite accepted MOS replay')
        pending.rename(destination)
        return receipt
    except BaseException as exc:
        if pending is not None and pending.exists():
            write(pending/'FAILED_IMPORT.json',dict(status='FAILED_OR_INCOMPLETE_IMPORT_NOT_ACCEPTED',type=type(exc).__name__,archive_sha256=pin['sha256']))
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['inspect','import','import-quantile','import-final-input','import-final-point','import-mos-replay','checkpoint','restore'])
    p.add_argument('--archive',type=Path);p.add_argument('--checksum',type=Path);p.add_argument('--trusted-input-dir',type=Path)
    p.add_argument('--canonical',type=Path,default=ROOT/'data/weather/research/era5_state/era5_surface_6h_v1_20261121')
    p.add_argument('--destination',type=Path);p.add_argument('--execute-import',action='store_true');p.add_argument('--run-dir',type=Path)
    p.add_argument('--native-root',type=Path);p.add_argument('--native-plan',type=Path);p.add_argument('--native-plan-sha256')
    p.add_argument('--input-sha256')
    p.add_argument('--input-manifest',type=Path);p.add_argument('--config',type=Path);a=p.parse_args()
    if a.command=='inspect':
        manifest=preflight_archive(a.archive);result=dict(status='ARCHIVE_HASHES_PASS_NOT_SCIENTIFIC_ACCEPTANCE',files=len(manifest['files']))
    elif a.command=='import':result=import_result(a.archive,a.checksum,trusted_input_dir=a.trusted_input_dir,canonical=a.canonical,destination=a.destination,dry_run=not a.execute_import)
    elif a.command=='import-quantile':result=import_quantile_result(a.archive,a.checksum,trusted_input_dir=a.trusted_input_dir,destination=a.destination,dry_run=not a.execute_import)
    elif a.command=='import-final-input':result=import_final_normalized_input(a.archive,a.checksum,native_root=a.native_root,native_plan=a.native_plan,
        expected_plan_sha256=a.native_plan_sha256,destination=a.destination,dry_run=not a.execute_import)
    elif a.command=='import-final-point':result=import_final_point_result(a.archive,a.checksum,trusted_input_dir=a.trusted_input_dir,destination=a.destination,dry_run=not a.execute_import)
    elif a.command=='import-mos-replay':result=import_mos_replay_result(a.archive,a.checksum,trusted_input_dir=a.trusted_input_dir,expected_input_sha256=a.input_sha256,destination=a.destination,dry_run=not a.execute_import)
    else:
        from training.weather_ai_surface.experiment import require_kaggle
        require_kaggle()
        result=checkpoint(a.run_dir,a.archive,input_manifest=a.input_manifest,config=a.config) if a.command=='checkpoint' else restore_checkpoint(a.archive,a.run_dir,input_manifest=a.input_manifest,config=a.config)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

"""Fold-local ERA5 base replicas: no correction training and no test selection.

Scientific entry points are Kaggle-only. Pure chronology/features/schema helpers
support tiny local tests; importer only validates artifacts and saved fixtures.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import threading
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import psutil

from weather_ai.phase5a1 import pipeline as p

LAT=np.array([14.75,14.5,14.25,14.,13.75,13.5])
LON=np.array([108.75,109.,109.25])
VERSION='chronological_oof_replicas_v1'


class Pause(RuntimeError):
    """Budget-boundary pause. Never a scientifically complete experiment."""


class Budgets:
    def __init__(self,cfg,new_fits=None,new_epochs=None):
        if new_fits is not None and new_fits<1 or new_epochs is not None and new_epochs<1:
            raise ValueError('Session budgets must be positive or null')
        self.fits=new_fits;self.epochs=new_epochs
        self.deadline=time.monotonic()+cfg['resource']['maximum_session_hours']*3600
        if os.environ.get('WEATHER_AI_SESSION_DEADLINE'):
            self.deadline=min(self.deadline,time.monotonic()+float(os.environ['WEATHER_AI_SESSION_DEADLINE'])-time.time())

    def check(self,kind):
        if time.monotonic()>=self.deadline:raise Pause('Session walltime cap reached')
        if shutil.disk_usage('/kaggle/working').free<2*1024**3:raise Pause('Checkpoint disk reserve below2GiB')
        current=self.fits if kind=='fit' else self.epochs
        if current is not None and current<=0:raise Pause('Committed '+kind+' session budget exhausted')

    def commit(self,kind):
        if kind=='fit' and self.fits is not None:self.fits-=1
        if kind=='epoch' and self.epochs is not None:self.epochs-=1


def csv(path,rows,columns=None):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    frame=rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows,columns=columns)
    frame.to_csv(path,index=False,float_format='%.15g')
    return frame


def atomic_array(path,values):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.partial')
    with tmp.open('wb') as f:np.save(f,values,allow_pickle=False)
    tmp.replace(path)


@contextmanager
def telemetry(folder,stage):
    """Sampled process RSS/fs usage, exact Torch allocator peaks in TCN receipts."""
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);samples=[];stop=threading.Event();start=time.perf_counter()
    def take():
        samples.append(dict(elapsed_seconds=time.perf_counter()-start,process_rss_bytes=psutil.Process().memory_info().rss,
            system_ram_available=psutil.virtual_memory().available,filesystem_used_bytes=shutil.disk_usage('/kaggle/working').used,
            filesystem_free_bytes=shutil.disk_usage('/kaggle/working').free))
    def sample():
        while not stop.wait(2):take()
    take();thread=threading.Thread(target=sample,daemon=True);thread.start()
    try:yield
    finally:
        stop.set();thread.join();take();csv(folder/(stage+'.csv'),samples)
        p.b.write(folder/(stage+'.json'),dict(stage=stage,elapsed_seconds=time.perf_counter()-start,
            max_sampled_process_rss_bytes=max(r['process_rss_bytes'] for r in samples),
            max_sampled_filesystem_used_bytes=max(r['filesystem_used_bytes'] for r in samples),
            min_sampled_filesystem_free_bytes=min(r['filesystem_free_bytes'] for r in samples),samples=len(samples),interval_seconds=2,
            scope='Observed samples, not guaranteed true peak; filesystem includes other runtime files; installation excluded'))


def initialize(root,out,cfg,device):
    p.require_kaggle(root);root=Path(root);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    lock=dict(experiment_id=p.EXPERIMENT,run_id=out.name,input_manifest_sha256=p.b.sha(root/'dataset_upload_manifest.json'),
        config_sha256=p.b.sha(root/p.FOLDER/'config.json'),code_sha256={n:p.b.sha(root/n) for n in p.CODE},
        device=device,protocol_revision=cfg['protocol_revision'])
    old=out/'protocol_lock.json'
    if old.exists() and p.b.read(old)!=lock:raise ValueError('Run/source/config/device changed; new ID required')
    if (out/'experiment_manifest.json').exists():
        if p.b.read(out/'experiment_manifest.json')['status']!='OOF_GENERATED_PENDING_PHASE5A2':raise ValueError('Unknown sealed output')
        return
    p.b.write(old,lock)
    p.b.write(out/'run_identity.json',dict(experiment_id=p.EXPERIMENT,run_id=out.name,replica_version=VERSION,operational=False))
    shutil.copyfile(root/p.FOLDER/'config.json',out/'config.json')
    source=out/'sources';source.mkdir(exist_ok=True)
    shutil.copyfile(root/'dataset_upload_manifest.json',source/'input_manifest.json')
    for name in p.CODE+[str(p.FOLDER/'config.json').replace('\\','/')]:
        to=source/'code_snapshot'/name;to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,to)
    for name in ['PROTOCOL.md','ROADMAP.md']:
        shutil.copyfile(root/p.FOLDER/name,out/name)
    packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','lightgbm','torch','scipy','matplotlib','psutil']}
    if (out/'environment.json').exists():
        saved=p.b.read(out/'environment.json')
        if saved['packages']!=packages or saved['python'].split()[0]!=sys.version.split()[0]:
            raise ValueError('Resume Python/package versions changed; do not mix scientific runtimes in one run ID')
    else:
        import torch
        p.b.write(out/'environment.json',dict(at=p.stamp(),python=sys.version,OS=platform.platform(),command=sys.argv,
            packages=packages,
            device=device,device_name=torch.cuda.get_device_name(0) if device=='cuda' and torch.cuda.is_available() else platform.processor(),
            cuda=torch.version.cuda,cudnn=torch.backends.cudnn.version(),seed_policy=cfg['seeds'],
            uncertainty='Optimization seeds, not atmospheric ensemble',available_at=None))
    p.b.capture_runtime_logs(out)
    p.b.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',at=p.stamp(),phase='5A.1'))


def preflight(root,out,cfg,device):
    p.require_kaggle(root)
    import torch
    if torch.__version__.split('+')[0]!=cfg['tcn']['torch_version']:raise RuntimeError('Torch version differs from locked runtime')
    if device=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA requested but unavailable; no silent CPU fallback')
    ram=psutil.virtual_memory().available;disk=shutil.disk_usage('/kaggle/working').free
    expected=sum(cfg['expected_origins']);pointbytes=expected*60*7*18*4
    measured=dict(status='VERIFIED',available_RAM_GiB=ram/1024**3,free_disk_GiB=disk/1024**3,
        required_ram_GiB=cfg['resource']['minimum_available_ram_gib'],required_disk_GiB=cfg['resource']['minimum_free_disk_after_install_gib'],
        expected_origins=expected,point_array_bytes_per_family=pointbytes,
        raw_parquet_rows_per_model=expected*60*7*18,stored_point_models=5,
        workload=dict(lightgbm_heads=84,tcn_fits=20,tcn_epoch_upper_bound=600),
        storage_estimate='Point tensors plus float64 refs ~1.2GiB, Parquet repeated metadata+all seed rows/checkpoints/ZIP may require several GiB; measured gate10GiB+reserve, not completion guarantee',
        actual_peak_ram=None,actual_peak_disk=None,device=device)
    print('Available RAM %.2fGiB; free disk %.2fGiB; required after install %.2fGiB' % (ram/1024**3,disk/1024**3,measured['required_disk_GiB']),flush=True)
    p.b.write(out/'resource_preflight.json',measured)
    if ram<measured['required_ram_GiB']*1024**3 or disk<measured['required_disk_GiB']*1024**3:
        raise RuntimeError('Measured resources below locked gate. Retain preflight/checkpoint; fresh session or explicit protocol revision required')
    torch.set_num_threads(cfg['threads']);torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark=False;torch.backends.cudnn.deterministic=True
    torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    probe=torch.nn.Conv1d(2,4,3).to(device)
    with torch.inference_mode():
        if not torch.isfinite(probe(torch.ones(1,2,8,device=device))).all():raise RuntimeError('Device convolution smoke failed')
    p.b.write(out/'preflight_pass.json',dict(at=p.stamp(),input_hash=p.b.sha(root/'dataset_upload_manifest.json'),device=device))
    return measured


class FoldData:
    def __init__(self,root):
        self.root=Path(root)
        self.states=np.load(self.root/p.CANONICAL/'states.npy',mmap_mode='r',allow_pickle=False)
        self.flat=self.states.reshape(len(self.states),7,18)
        self.hours=np.load(self.root/p.CANONICAL/'valid_hour.npy',allow_pickle=False)
        self.qc=np.load(self.root/p.CANONICAL/'qc.npy',mmap_mode='r',allow_pickle=False)
        self.folds=pd.read_parquet(self.root/'oof_inputs/fold_origin_indices.parquet')

    def role(self,fold,role):
        h=self.folds[(self.folds.fold==fold)&(self.folds.role==role)].origin_hour.to_numpy(dtype=np.int64)
        indices=pd.Index(self.hours).get_indexer(h)
        if np.any(indices<0):raise ValueError('Unknown canonical timestamp')
        return indices

    def x(self,indices,L):
        ix=np.asarray(indices,dtype=np.int64)
        offsets=ix[:,None]-np.arange(L-1,-1,-1)[None]
        if offsets.min()<0 or np.any(self.qc[offsets]) or not np.all(self.hours[offsets]==self.hours[ix,None]-np.arange(L-1,-1,-1)*6):
            raise ValueError('Past-only input invalid')
        x=np.asarray(self.states[offsets],dtype=np.float32)
        if not np.isfinite(x).all():raise ValueError('Nonfinite inputs')
        return x

    def y(self,indices):
        ix=np.asarray(indices,dtype=np.int64)[:,None]+np.arange(1,61)[None]
        if ix.max()>=len(self.hours) or np.any(self.qc[ix]):raise ValueError('Invalid labels')
        return np.asarray(self.states[ix],dtype=np.float64)

    def close(self):
        del self.flat
        self.states._mmap.close();self.qc._mmap.close()


def unique_history_indices(origins,L):
    origins=np.asarray(origins,dtype=np.int64)
    if not len(origins) or origins.min()<L-1:raise ValueError('History indices invalid')
    return np.unique(origins[:,None]-np.arange(L)[None])


def scaler_values(states,indices):
    """Pure small-array helper; scientific scaler materialization guarded separately."""
    a=np.asarray(states[indices],dtype=np.float64).reshape(len(indices),7,-1)
    if not np.isfinite(a).all():raise ValueError('Cannot fit scaler across missing states')
    mu=a.mean(axis=(0,2));std=a.std(axis=(0,2),ddof=0)
    return dict(mean=mu.tolist(),std=std.tolist(),scale=np.where(std>0,std,1.).tolist())


def fold_scaler(data,out,fold,role,L):
    p.require_kaggle(data.root)
    directory=Path(out)/'scalers'/fold/f'{role}_L{L}';file=directory/'scaler.json'
    ix=unique_history_indices(data.role(fold,role),L)
    if file.exists():
        meta=p.b.read(file)
        if meta['state_indices_sha256']!=p.fingerprint(ix) or meta['dataset_manifest_sha256']!=p.b.DATA_HASH:
            raise ValueError('Resumed scaler identity differs')
        if not np.array_equal(np.load(directory/'state_indices.npy',allow_pickle=False),ix):raise ValueError('Scaler index payload changed')
        return meta,file
    directory.mkdir(parents=True,exist_ok=True)
    if np.any(data.qc[ix]):raise ValueError('Scaler includes QC gap')
    meta=dict(**scaler_values(data.states,ix),fold_id=fold,role=role,L=L,version=f'{VERSION}:{fold}:{role}:L{L}',
        dataset_manifest_sha256=p.b.DATA_HASH,state_indices_sha256=p.fingerprint(ix),unique_state_count=len(ix),
        max_state_hour=int(data.hours[ix].max()),min_state_hour=int(data.hours[ix].min()),
        fit_origin_cohort_hash=p.fingerprint(data.hours[data.role(fold,role)]),ddof=0,
        contract='Unique train-X states only, never inner_tune/outer outcomes; no full Phase1 scaler')
    atomic_array(directory/'state_indices.npy',ix);p.b.write(file,meta)
    return meta,file


def feature_names(L):
    return ([f'{v}_lag_{k*6}h' for k in range(L) for v in p.CHANNELS] +
            [f'{v}_{s}_past_{L}' for s in ['mean','min','max','std'] for v in p.CHANNELS] +
            ['latitude','longitude','lead_hours','log1p_lead_hours']+
            [f'{when}_{cycle}_{fn}' for when in ['origin','valid'] for cycle in ['year','day'] for fn in ['sin','cos']])


def lag_features(states,hours,origins,lead,grid,L):
    """Exact Phase2 lags/rolling/calendar contract, physically-unit input features."""
    origins=np.asarray(origins,dtype=np.int64);lead=np.asarray(lead,dtype=np.int64);grid=np.asarray(grid,dtype=np.int64)
    if not (len(origins)==len(lead)==len(grid)) or np.any(origins<L-1) or np.any((lead<1)|(lead>60)) or np.any((grid<0)|(grid>=18)):
        raise ValueError('Feature key bounds')
    offsets=np.arange(L);ix=origins[:,None]-offsets
    history=states[ix,:,grid[:,None]]
    if not np.isfinite(history).all() or not np.all(hours[ix]==hours[origins,None]-offsets*6):raise ValueError('History invalid')
    pieces=[history.reshape(len(origins),-1)]+[getattr(history,s)(axis=1) for s in ['mean','min','max','std']]
    pieces += [np.c_[np.repeat(LAT,3)[grid],np.tile(LON,6)[grid],lead*6,np.log1p(lead*6)]]
    for value in [hours[origins],hours[origins]+lead*6]:
        dt=pd.to_datetime(value*3600,unit='s',utc=True)
        year=2*np.pi*((dt.dayofyear.to_numpy()-1)+dt.hour.to_numpy()/24)/np.where(dt.is_leap_year,366,365)
        day=2*np.pi*dt.hour.to_numpy()/24
        pieces.append(np.c_[np.sin(year),np.cos(year),np.sin(day),np.cos(day)])
    result=np.concatenate(pieces,axis=1).astype(np.float32)
    if result.shape[1]!=len(feature_names(L)):raise ValueError('Feature name mismatch')
    return result


def cases(origins,budget,seed):
    total=len(origins)*1080
    keys=np.sort(np.random.default_rng(seed).choice(total,min(budget,total),replace=False))
    return pd.DataFrame(dict(case_id=keys,origin_index=np.asarray(origins)[keys//1080],lead_step=(keys//18)%60+1,grid=keys%18))


def feature_cases(data,frame,L):
    return lag_features(data.flat,data.hours,frame.origin_index,frame.lead_step,frame.grid,L)


def head_fit(data,out,cfg,fold,role,L,target,traincases,tunecases,scaler,scalerfile,budget,rounds=None):
    p.require_kaggle(data.root)
    import lightgbm as lgb
    c=p.CHANNELS.index(target);identity=f'{fold}_{role}_L{L}_{target}';folder=Path(out)/'fits'/identity
    receipt=folder/'receipt.json'
    if receipt.exists():
        record=p.b.read(receipt)
        if p.b.sha(Path(out)/record['checkpoint_path'])!=record['checkpoint_hash'] or p.b.sha(scalerfile)!=record['scaler_hash']:
            raise ValueError('Committed LightGBM model/scaler changed')
        return record
    budget.check('fit');folder.mkdir(parents=True,exist_ok=True)
    p.b.write(Path(out)/'current_job.json',dict(model_id=identity,fold_id=fold,family='LightGBM',role=role,at=p.stamp()))
    mu=scaler['mean'][c];scale=scaler['scale'][c]
    params=dict(cfg['lgb']['params'],num_threads=cfg['threads'],seed=cfg['seed'],feature_fraction_seed=cfg['seed'],bagging_seed=cfg['seed'],data_random_seed=cfg['seed'])
    start=time.perf_counter()
    with telemetry(folder,'resources'):
        xt=feature_cases(data,traincases,L)
        yt=data.flat[traincases.origin_index.to_numpy()+traincases.lead_step.to_numpy(),c,traincases.grid.to_numpy()]
        ds=lgb.Dataset(xt,label=(yt-mu)/scale,feature_name=feature_names(L),free_raw_data=True)
        history={};callbacks=[lgb.record_evaluation(history)]
        valid=[ds];names=['train']
        if tunecases is not None:
            xv=feature_cases(data,tunecases,L)
            yv=data.flat[tunecases.origin_index.to_numpy()+tunecases.lead_step.to_numpy(),c,tunecases.grid.to_numpy()]
            valid.append(lgb.Dataset(xv,label=(yv-mu)/scale,reference=ds,free_raw_data=True));names.append('inner_tune')
            callbacks.append(lgb.early_stopping(cfg['lgb']['early_stopping'],verbose=False))
        booster=lgb.train(params,ds,num_boost_round=rounds or cfg['lgb']['max_rounds'],valid_sets=valid,valid_names=names,callbacks=callbacks)
        best=booster.best_iteration or rounds or cfg['lgb']['max_rounds']
        checkpoint=folder/'model.txt';booster.save_model(str(checkpoint),num_iteration=best)
        score=None
        if tunecases is not None:
            pred=booster.predict(xv,num_iteration=best,num_threads=cfg['threads'])*scale+mu
            if target=='tp':pred=np.maximum(pred,0)
            score=float(np.mean(np.abs(pred-yv)))
        csv(folder/'learning_curves.csv',[dict(model_id=identity,role=k,iteration=i+1,MAE=float(value*scale),target=target,
            unit=p.UNITS[c],scope='sampled native MAE before tp floor',status='EXPERIMENTAL') for k,values in history.items() for i,value in enumerate(values['l1'])])
    r=dict(model_id=identity,fold_id=fold,family='LightGBM',role=role,L=L,target=target,seed=cfg['seed'],
        model_discovery_status=cfg['model_discovery_status'],
        checkpoint_path=checkpoint.relative_to(out).as_posix(),checkpoint_hash=p.b.sha(checkpoint),scaler_path=scalerfile.relative_to(out).as_posix(),scaler_hash=p.b.sha(scalerfile),
        best_iteration=int(best),inner_tune_MAE=score,seconds=time.perf_counter()-start,train_rows=len(traincases),tune_rows=0 if tunecases is None else len(tunecases),
        params=params,feature_order=feature_names(L),train_max_label_hour=int(data.hours[data.role(fold,'inner_fit' if role=='inner' else 'outer_refit')].max()+360),
        selection_max_label_hour=int(data.hours[data.role(fold,'inner_tune')].max()+360),status='COMPLETE',
        model_complexity=dict(trees=int(booster.num_trees()),feature_count=len(feature_names(L)),model_bytes=checkpoint.stat().st_size))
    p.b.write(receipt,r);budget.commit('fit');print('Committed',identity,flush=True)
    return r


def sampled_cases(data,out,fold,role,budget,seed):
    f=Path(out)/'case_indices'/fold/(role+'.parquet')
    expected=cases(data.role(fold,role),budget,seed)
    if f.exists():
        if not pd.read_parquet(f).equals(expected):raise ValueError('Sample keys changed')
    else:f.parent.mkdir(parents=True,exist_ok=True);expected.to_parquet(f,index=False)
    return expected


def smoke(root,out,cfg,budget):
    p.require_kaggle(root)
    if not (out/'preflight_pass.json').exists():raise ValueError('Preflight required')
    path=out/'smoke/verification.json'
    if path.exists():return p.b.read(path)
    import lightgbm as lgb
    data=FoldData(root);sm=cfg['smoke'];fold=sm['fold'];rows=[]
    try:
        with telemetry(out/'smoke','resources'):
            # Dedicated small engineering fit, excluded from scientific fit caps/tables.
            fit=cases(data.role(fold,'inner_fit'),sm['train_rows'],cfg['seed'])
            val=cases(data.role(fold,'inner_tune'),sm['tune_rows'],cfg['seed']+1)
            indices=unique_history_indices(data.role(fold,'inner_fit'),4)
            stats=scaler_values(data.states,indices);x=feature_cases(data,fit,4);v=feature_cases(data,val,4)
            for target in sm['targets']:
                c=p.CHANNELS.index(target);mu=stats['mean'][c];scale=stats['scale'][c]
                y=data.flat[fit.origin_index.to_numpy()+fit.lead_step.to_numpy(),c,fit.grid.to_numpy()]
                ds=lgb.Dataset(x,label=(y-mu)/scale,feature_name=feature_names(4))
                model=lgb.train(dict(cfg['lgb']['params'],min_data_in_leaf=20,num_threads=cfg['threads'],seed=cfg['seed']),ds,num_boost_round=sm['rounds'])
                prediction=model.predict(v)*scale+mu
                if not np.isfinite(prediction).all():raise ValueError('Smoke predictions nonfinite')
                rows.append(dict(target=target,train_rows=len(fit),tune_rows=len(val),feature_count=x.shape[1],finite_values=len(prediction),status='VERIFIED',scope='engineering smoke, not scientific skill'))
            csv(out/'smoke/checks.csv',rows)
        p.b.write(path,dict(status='ENGINEERING_SMOKE_PASSED',scientific_result=False,fold=fold))
        return p.b.read(path)
    finally:data.close()


def save_prediction(data,out,fold,model,values,receipt):
    p.require_kaggle(data.root)
    origins=data.role(fold,'outer_predict')
    if values.shape!=(len(origins),60,7,18) or values.dtype!=np.float32 or not np.isfinite(values).all():raise ValueError('OOF forecast axes/finite')
    path=out/'predictions'/fold/(model+'.npy');atomic_array(path,values)
    p.b.write(path.with_suffix('.json'),dict(model=model,fold_id=fold,origins=len(origins),source_cohort_hash=p.fingerprint(data.hours[origins]),
        path=path.relative_to(out).as_posix(),sha256=p.b.sha(path),receipt=receipt,status='COMPLETE'))


def lightgbm(root,out,cfg,budget):
    p.require_kaggle(root)
    if not (out/'smoke/verification.json').exists():raise ValueError('Engineering smoke required')
    data=FoldData(root)
    try:
        for year in cfg['fold_years']:
            fold=f'OOF_{year}';train=sampled_cases(data,out,fold,'inner_fit',cfg['lgb']['train_case_budget'],cfg['seed']+year)
            tune=sampled_cases(data,out,fold,'inner_tune',cfg['lgb']['tune_case_budget'],cfg['seed']+year+1)
            refit=sampled_cases(data,out,fold,'outer_refit',cfg['lgb']['train_case_budget'],cfg['seed']+year+2)
            records=[]
            for L in cfg['lgb']['histories']:
                sc,sp=fold_scaler(data,out,fold,'inner_fit',L)
                for target in p.CHANNELS:
                    records.append(head_fit(data,out,cfg,fold,'inner',L,target,train,tune,sc,sp,budget))
            selected={v:min([r for r in records if r['target']==v],key=lambda r:(r['inner_tune_MAE'],r['L'])) for v in p.CHANNELS}
            lockfile=out/'selections'/fold/'lightgbm.json';lock=dict(selected=selected,selection_role='inner_tune_only',outer_labels_used=False)
            if lockfile.exists() and p.b.read(lockfile)!=lock:raise ValueError('LGB selection changed')
            p.b.write(lockfile,lock)
            heads={}
            for target,s in selected.items():
                sc,sp=fold_scaler(data,out,fold,'outer_refit',s['L'])
                heads[target]=head_fit(data,out,cfg,fold,'refit',s['L'],target,refit,None,sc,sp,budget,rounds=s['best_iteration'])
            f=out/'predictions'/fold/'B2_OOF.json'
            if not f.exists():
                import lightgbm as lgb
                ids=data.role(fold,'outer_predict');arr=np.empty((len(ids),60,7,18),dtype=np.float32);start=time.perf_counter()
                with telemetry(out/'predictions'/fold,'lightgbm_inference'):
                    for c,target in enumerate(p.CHANNELS):
                        r=heads[target];sc=p.b.read(out/r['scaler_path']);booster=lgb.Booster(model_file=str(out/r['checkpoint_path']))
                        for j in range(0,len(ids),16):
                            selected_ids=ids[j:j+16];count=len(selected_ids);origin=np.repeat(selected_ids,1080);lead=np.tile(np.repeat(np.arange(1,61),18),count);grid=np.tile(np.arange(18),count*60)
                            x=lag_features(data.flat,data.hours,origin,lead,grid,r['L'])
                            value=booster.predict(x,num_threads=cfg['threads'])*sc['scale'][c]+sc['mean'][c]
                            if target=='tp':value=np.maximum(value,0)
                            arr[j:j+count,:,c,:]=value.reshape(count,60,18)
                    save_prediction(data,out,fold,'B2_OOF',arr,dict(heads=heads,selection_hash=p.b.sha(lockfile),inference_seconds=time.perf_counter()-start))
                    del arr
        verify_family(root,out,cfg,'LightGBM')
        p.b.write(out/'lightgbm_accepted.json',dict(status='ALL_FOLDS_COMPLETE_PREFIX_SAFE',folds=cfg['fold_years'],origins=sum(cfg['expected_origins']),not_correction_acceptance=True))
    finally:data.close()


def tcn_configure(cfg,device):
    import torch
    if torch.__version__.split('+')[0]!=cfg['tcn']['torch_version']:raise ValueError('Torch runtime differs')
    if device=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA unavailable, no silent fallback')
    os.environ['CUBLAS_WORKSPACE_CONFIG']=':4096:8';torch.set_num_threads(cfg['threads']);torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark=False;torch.backends.cudnn.deterministic=True
    torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    return torch.device(device)


def torch_batch(data,ids,L,device,targets=True):
    import torch
    from training.weather_ai_phase3.model import contexts
    x=data.x(ids,L);past,future=contexts(data.hours[ids],L)
    result=[torch.from_numpy(a).to(device) for a in [x,past,future]]
    if targets:result.append(torch.from_numpy(data.y(ids).astype(np.float32)).to(device))
    return result


def architecture(L,cfg):
    return {k:cfg['tcn'][k] for k in ['width','dilations','kernel_size','dropout','decoder_width']}|{'L':L}


def optimizer_save(optimizer,path):
    import torch
    state=optimizer.state_dict();arrays={};scalars={}
    for key,values in state['state'].items():
        scalars[str(key)]={}
        for name,value in values.items():
            if torch.is_tensor(value):arrays[f'{key}/{name}']=value.detach().cpu().numpy()
            else:scalars[str(key)][name]=value
    np.savez(path/'optimizer.npz',**arrays);p.b.write(path/'optimizer.json',dict(param_groups=state['param_groups'],scalars=scalars))


def optimizer_load(optimizer,path):
    import torch
    meta=p.b.read(path/'optimizer.json');state={int(k):v for k,v in meta['scalars'].items()}
    with np.load(path/'optimizer.npz',allow_pickle=False) as z:
        for key in z.files:
            param,name=key.split('/')
            if name not in ['exp_avg','exp_avg_sq','step'] or not np.isfinite(z[key]).all():raise ValueError('Optimizer tensor contract')
            state[int(param)][name]=torch.from_numpy(z[key].copy())
    optimizer.load_state_dict(dict(state=state,param_groups=meta['param_groups']))


def tune_score(model,data,ids,L,device,sc,cfg):
    import torch
    model.eval();total=np.zeros(7);N=0
    with torch.inference_mode():
        for k in range(0,len(ids),cfg['tcn']['predict_batch_origins']):
            x,pa,fu,y=torch_batch(data,ids[k:k+cfg['tcn']['predict_batch_origins']],L,device)
            forecast=model(x,pa,fu)
            if not torch.isfinite(forecast).all():raise ValueError('TCN nonfinite tune output')
            total+=(forecast-y).abs().double().sum(dim=(0,1,3,4)).cpu().numpy();N+=len(y)*60*18
    return float(np.mean(total/N/np.array(sc['scale'])))


def tcn_fit(data,out,cfg,fold,role,L,seed,sc,sp,budget,device,epochs=None):
    p.require_kaggle(data.root)
    import torch
    from training.weather_ai_phase3.model import ForecastTCN,loss_value,save_weights,load_weights,receptive_field
    identity=f'{fold}_{role}_L{L}_s{seed}';folder=out/'fits'/identity;folder.mkdir(parents=True,exist_ok=True)
    receipt=folder/'receipt.json'
    if receipt.exists():
        r=p.b.read(receipt)
        if p.b.sha(out/r['checkpoint_path'])!=r['checkpoint_hash'] or p.b.sha(sp)!=r['scaler_hash']:raise ValueError('Committed TCN changed')
        return r
    budget.check('fit')
    p.b.write(Path(out)/'current_job.json',dict(model_id=identity,fold_id=fold,family='TCN',role=role,at=p.stamp()))
    arch=architecture(L,cfg);torch.manual_seed(seed)
    if device.type=='cuda':torch.cuda.manual_seed_all(seed);torch.cuda.reset_peak_memory_stats()
    model=ForecastTCN(arch,sc['mean'],sc['scale']).to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=cfg['tcn']['learning_rate'],weight_decay=cfg['tcn']['weight_decay'],foreach=False)
    fingerprint=dict(architecture=arch,seed=seed,torch=torch.__version__,cuda=torch.version.cuda,device=str(device),
        device_name=torch.cuda.get_device_name(0) if device.type=='cuda' else platform.processor(),scaler_hash=p.b.sha(sp),role=role,epochs=epochs)
    commits=sorted(q for q in (folder/'epochs').glob('e[0-9][0-9][0-9][0-9]') if (q/'commit.json').exists())
    start=0;best=None;best_epoch=0;bad=0;curves=[];elapsed=0.
    if commits:
        last=commits[-1];m=p.b.read(last/'commit.json')
        if m['fingerprint']!=fingerprint:raise ValueError('Resume device/source/training contract differs')
        for n,i in m['files'].items():
            if p.b.sha(last/n)!=i['sha256']:raise ValueError('Epoch checkpoint corrupt')
        load_weights(model,last/'weights.npz');optimizer_load(opt,last)
        start=m['epoch'];best=m['best'];best_epoch=m['best_epoch'];bad=m['bad'];elapsed=m['elapsed_seconds']
        curves=[p.b.read(q/'commit.json')['curve'] for q in commits]
    train=data.role(fold,'inner_fit' if role=='inner' else 'outer_refit');tune=data.role(fold,'inner_tune') if role=='inner' else None
    maxepochs=epochs or cfg['tcn']['max_epochs']
    with telemetry(folder,'resources_session_'+str(time.time_ns())):
        for epoch in range(start+1,maxepochs+1):
            if role=='inner' and bad>=cfg['tcn']['patience']:break
            budget.check('epoch');tick=time.perf_counter();torch.manual_seed(seed+epoch)
            if device.type=='cuda':torch.cuda.manual_seed_all(seed+epoch)
            order=np.random.default_rng(seed+epoch).permutation(train);model.train();loss_sum=0.;N=0;grad_sum=0.;grad_steps=0
            for j in range(0,len(order),cfg['tcn']['batch_origins']):
                ids=order[j:j+cfg['tcn']['batch_origins']];x,pa,fu,y=torch_batch(data,ids,L,device)
                opt.zero_grad(set_to_none=True);forecast=model(x,pa,fu)
                loss=loss_value(forecast,y,model.scale,cfg['tcn']['loss'],cfg['tcn']['loss_weights'],cfg['tcn']['huber_delta'])
                if not torch.isfinite(loss):raise ValueError('TCN loss nonfinite')
                loss.backward();norm=torch.nn.utils.clip_grad_norm_(model.parameters(),cfg['tcn']['gradient_clip_norm'],error_if_nonfinite=True)
                opt.step();loss_sum+=float(loss.detach().cpu())*len(ids);N+=len(ids);grad_sum+=float(norm);grad_steps+=1
            score=tune_score(model,data,tune,L,device,sc,cfg) if tune is not None else None
            if score is not None:
                if best is None or score<best-cfg['tcn']['minimum_improvement']:best=score;best_epoch=epoch;bad=0
                else:bad+=1
            else:best_epoch=epoch
            seconds=time.perf_counter()-tick;elapsed+=seconds
            curve=dict(model_id=identity,fold_id=fold,role=role,epoch=epoch,train_scaled_huber=loss_sum/N,
                inner_tune_scaled_MAE=score,train_origins=len(train),tune_origins=0 if tune is None else len(tune),
                mean_gradient_norm=grad_sum/grad_steps,seconds=seconds,seed=seed,
                GPU_max_allocated_bytes=int(torch.cuda.max_memory_allocated()) if device.type=='cuda' else None,status='EXPERIMENTAL')
            epochsdir=folder/'epochs';epochsdir.mkdir(exist_ok=True);tmp=epochsdir/f'e{epoch:04d}.partial_{time.time_ns()}';tmp.mkdir()
            save_weights(model,tmp/'weights.npz');optimizer_save(opt,tmp)
            p.b.write(tmp/'commit.json',dict(epoch=epoch,best=best,best_epoch=best_epoch,bad=bad,fingerprint=fingerprint,
                elapsed_seconds=elapsed,curve=curve,files=p.b.files(tmp)))
            tmp.rename(epochsdir/f'e{epoch:04d}');curves.append(curve);csv(folder/'learning_curves.csv',curves);budget.commit('epoch')
            print(identity,'epoch',epoch,'tune',score,flush=True)
    if not best_epoch:raise ValueError('No epoch committed')
    weights=folder/'model.npz';shutil.copyfile(folder/f'epochs/e{best_epoch:04d}/weights.npz',weights)
    r=dict(model_id=identity,fold_id=fold,family='TCN',role=role,L=L,seed=seed,architecture=arch,loss=cfg['tcn']['loss'],
        model_discovery_status=cfg['model_discovery_status'],
        checkpoint_path=weights.relative_to(out).as_posix(),checkpoint_hash=p.b.sha(weights),scaler_path=sp.relative_to(out).as_posix(),scaler_hash=p.b.sha(sp),
        epochs=len(curves),best_epoch=best_epoch,inner_tune_scaled_MAE=best,seconds=elapsed,
        train_origins=len(train),tune_origins=0 if tune is None else len(tune),
        train_max_label_hour=int(data.hours[train].max()+360),selection_max_label_hour=int(data.hours[data.role(fold,'inner_tune')].max()+360),
        model_complexity=dict(parameters=sum(v.numel() for v in model.parameters()),receptive_field=receptive_field(arch['kernel_size'],arch['dilations']),model_bytes=weights.stat().st_size),status='COMPLETE')
    p.b.write(receipt,r);budget.commit('fit');return r


def tcn(root,out,cfg,budget,device):
    p.require_kaggle(root)
    if not (out/'lightgbm_accepted.json').exists():raise ValueError('Complete LightGBM acceptance required before TCN')
    verify_family(root,out,cfg,'LightGBM')
    import torch
    from training.weather_ai_phase3.model import ForecastTCN,load_weights
    dev=tcn_configure(cfg,device);data=FoldData(root)
    try:
        for year in cfg['fold_years']:
            fold=f'OOF_{year}';sc,sp=fold_scaler(data,out,fold,'inner_fit',28);records=[]
            for L in cfg['tcn']['histories']:records.append(tcn_fit(data,out,cfg,fold,'inner',L,cfg['seed'],sc,sp,budget,dev))
            selected=min(records,key=lambda r:(r['inner_tune_scaled_MAE'],r['L']))
            lockfile=out/'selections'/fold/'tcn.json';selection=dict(selected=selected,candidates=records,outer_labels_used=False,selection_role='inner_tune_only')
            if lockfile.exists() and p.b.read(lockfile)!=selection:raise ValueError('TCN selection changed')
            p.b.write(lockfile,selection)
            sc,sp=fold_scaler(data,out,fold,'outer_refit',28);ids=data.role(fold,'outer_predict');predictions=[];receipts=[]
            for seed in cfg['seeds']:
                r=tcn_fit(data,out,cfg,fold,'refit',selected['L'],seed,sc,sp,budget,dev,epochs=selected['best_epoch']);receipts.append(r)
                name=f'TCN_s{seed}';meta=out/'predictions'/fold/(name+'.json')
                if not meta.exists():
                    model=ForecastTCN(r['architecture'],sc['mean'],sc['scale']);load_weights(model,out/r['checkpoint_path'],r['checkpoint_hash']);model.to(dev).eval()
                    arr=np.empty((len(ids),60,7,18),np.float32);tick=time.perf_counter()
                    with telemetry(out/'predictions'/fold,name+'_inference'),torch.inference_mode():
                        for j in range(0,len(ids),cfg['tcn']['predict_batch_origins']):
                            ix=ids[j:j+cfg['tcn']['predict_batch_origins']];x,pa,fu=torch_batch(data,ix,r['L'],dev,targets=False)
                            arr[j:j+len(ix)]=model(x,pa,fu).cpu().numpy().reshape(-1,60,7,18)
                        save_prediction(data,out,fold,name,arr,dict(model=r,selection_hash=p.b.sha(lockfile),inference_seconds=time.perf_counter()-tick))
                    del model,arr
                predictions.append(out/'predictions'/fold/(name+'.npy'))
            meta=out/'predictions'/fold/'TCN_mean.json'
            if not meta.exists():
                arrays=[np.load(f,mmap_mode='r',allow_pickle=False) for f in predictions]
                try:
                    # Same explicitly fixed float32 arithmetic mean for all stages/replay.
                    mean=np.zeros(arrays[0].shape,dtype=np.float64)
                    for a in arrays:mean+=a.astype(np.float64)
                    mean=(mean/len(arrays)).astype(np.float32)
                    save_prediction(data,out,fold,'TCN_mean',mean,dict(models=receipts,aggregation='float64 arithmetic mean of3fixed seeds, castfloat32; not atmospheric distribution',selection_hash=p.b.sha(lockfile)))
                    del mean
                finally:
                    for a in arrays:a._mmap.close()
        verify_family(root,out,cfg,'TCN');p.b.write(out/'tcn_accepted.json',dict(status='ALL_FOLDS_SEEDS_COMPLETE_PREFIX_SAFE',origins=sum(cfg['expected_origins'])))
    finally:data.close()


def receipt_checks(record,outer_hours,scaler):
    if record['status']!='COMPLETE' or record['role']!='refit':raise ValueError('OOF receipt not refit model')
    first=int(np.min(outer_hours))
    if record['train_max_label_hour']>first or record['selection_max_label_hour']>first or scaler['max_state_hour']>first:
        raise ValueError('Receipt or scaler uses information beyond outer cutoff')


def verify_selection(data,out,cfg,fold,family):
    """Reconcile inner candidate receipts and selected refit identities; no fitting."""
    rolemax={role:int(data.hours[data.role(fold,role)].max()+360) for role in ['inner_fit','inner_tune','outer_refit']}
    def check_receipt(r,role):
        if r['fold_id']!=fold or r['family']!=family or r['role']!=role or r['status']!='COMPLETE':raise ValueError('Receipt identity differs')
        if r['train_max_label_hour']!=rolemax['inner_fit' if role=='inner' else 'outer_refit'] or r['selection_max_label_hour']!=rolemax['inner_tune']:
            raise ValueError('Receipt cutoff not actual canonical role maximum')
        if r['model_discovery_status']!=cfg['model_discovery_status']:raise ValueError('Family prior disclosure missing')
        for key,pathkey in [('checkpoint_hash','checkpoint_path'),('scaler_hash','scaler_path')]:
            if p.b.sha(Path(out)/p.b.safe_name(r[pathkey]))!=r[key]:raise ValueError('Candidate artifact hash mismatch')
        sc=p.b.read(Path(out)/r['scaler_path'])
        if sc['role']!=('inner_fit' if role=='inner' else 'outer_refit') or sc['fold_id']!=fold:raise ValueError('Wrong scaler temporal role')
    if family=='LightGBM':
        selected={}
        for v in p.CHANNELS:
            candidates=[p.b.read(Path(out)/'fits'/f'{fold}_inner_L{L}_{v}'/'receipt.json') for L in cfg['lgb']['histories']]
            for r in candidates:check_receipt(r,'inner')
            selected[v]=min(candidates,key=lambda r:(r['inner_tune_MAE'],r['L']))
        lock=p.b.read(Path(out)/'selections'/fold/'lightgbm.json')
        if lock['selected']!=selected or lock['outer_labels_used'] or lock['selection_role']!='inner_tune_only':raise ValueError('LGB inner selection mismatch')
        for v,r in selected.items():
            ref=p.b.read(Path(out)/'fits'/f'{fold}_refit_L{r["L"]}_{v}'/'receipt.json');check_receipt(ref,'refit')
            if ref['best_iteration']!=r['best_iteration'] or ref['target']!=v or ref['L']!=r['L']:raise ValueError('LGB fixed-round refit mismatch')
    else:
        candidates=[p.b.read(Path(out)/'fits'/f'{fold}_inner_L{L}_s{cfg["seed"]}'/'receipt.json') for L in cfg['tcn']['histories']]
        for r in candidates:
            check_receipt(r,'inner')
            if r['architecture']!=architecture(r['L'],cfg) or r['loss']!=cfg['tcn']['loss']:raise ValueError('TCN family changed')
        selected=min(candidates,key=lambda r:(r['inner_tune_scaled_MAE'],r['L']))
        lock=p.b.read(Path(out)/'selections'/fold/'tcn.json')
        if lock['selected']!=selected or lock['candidates']!=candidates or lock['outer_labels_used']:raise ValueError('TCN inner selection mismatch')
        for seed in cfg['seeds']:
            r=p.b.read(Path(out)/'fits'/f'{fold}_refit_L{selected["L"]}_s{seed}'/'receipt.json');check_receipt(r,'refit')
            if r['seed']!=seed or r['epochs']!=selected['best_epoch'] or r['best_epoch']!=selected['best_epoch'] or r['architecture']!=architecture(selected['L'],cfg):
                raise ValueError('TCN fixed-epoch/seed/architecture refit mismatch')


def verify_family(root,out,cfg,family):
    data=FoldData(root)
    try:
        for year,n in zip(cfg['fold_years'],cfg['expected_origins']):
            fold=f'OOF_{year}';ids=data.role(fold,'outer_predict');hours=data.hours[ids]
            verify_selection(data,out,cfg,fold,family)
            names=['B2_OOF'] if family=='LightGBM' else [f'TCN_s{s}' for s in cfg['seeds']]+['TCN_mean']
            for name in names:
                path=Path(out)/'predictions'/fold/(name+'.npy');meta=p.b.read(path.with_suffix('.json'))
                if p.b.sha(path)!=meta['sha256'] or meta['origins']!=n or meta['source_cohort_hash']!=p.fingerprint(hours):raise ValueError('Forecast identity/hash differs')
                arr=np.load(path,mmap_mode='r',allow_pickle=False)
                try:
                    if arr.shape!=(n,60,7,18) or arr.dtype!=np.float32:raise ValueError('OOF axes/dtype')
                    for j in range(0,n,32):
                        if not np.isfinite(arr[j:j+32]).all():raise ValueError('OOF finite mask incomplete')
                finally:arr._mmap.close()
                rec=meta['receipt'];records=list(rec['heads'].values()) if family=='LightGBM' else rec.get('models',[rec.get('model')])
                for r in records:
                    if p.b.read(Path(out)/'fits'/r['model_id']/'receipt.json')!=r:raise ValueError('Prediction metadata differs from committed fit receipt')
                    scaler=p.b.read(Path(out)/r['scaler_path']);receipt_checks(r,hours,scaler)
                    if p.b.sha(Path(out)/r['checkpoint_path'])!=r['checkpoint_hash'] or p.b.sha(Path(out)/r['scaler_path'])!=r['scaler_hash']:raise ValueError('Receipt checkpoint/scaler mismatch')
                    expected=unique_history_indices(data.role(fold,'outer_refit'),r['L'] if family=='LightGBM' else 28)
                    if scaler['state_indices_sha256']!=p.fingerprint(expected):raise ValueError('Scaler not prefix unique train-X')
                    if not np.array_equal(np.load((Path(out)/r['scaler_path']).parent/'state_indices.npy',allow_pickle=False),expected):raise ValueError('Scaler state index payload changed')
                    # Local importer verifies identity/hash only; numerical scaler
                    # recomputation stays on Kaggle per scientific execution scope.
                    if Path('/kaggle/working').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'):
                        measured=scaler_values(data.states,expected)
                        if any(scaler[k]!=measured[k] for k in ['mean','std','scale']):raise ValueError('Scaler values not exact train-X statistics')
        return dict(status='VERIFIED',family=family,origins=sum(cfg['expected_origins']))
    finally:data.close()


def prediction_frame(data,fold,model,origins,values,meta,run_id):
    """One chunk, full explicit long-form identity. Input labels fetched separately."""
    origins=np.asarray(origins);N=len(origins);total=N*60*7*18
    oh=np.repeat(data.hours[origins],60*7*18);lead=np.tile(np.repeat(np.arange(1,61)*6,7*18),N)
    channel=np.tile(np.repeat(np.arange(7),18),N*60);grid=np.tile(np.arange(18),N*60*7);valid=oh+lead
    records=meta['receipt'];hashes={};scalers={};cutoff=0
    if model=='B2_OOF':
        for c,v in enumerate(p.CHANNELS):
            r=records['heads'][v];hashes[c]=r['checkpoint_hash'];scalers[c]=r['scaler_hash'];cutoff=max(cutoff,r['train_max_label_hour'])
    else:
        rlist=records.get('models',[records.get('model')]);cutoff=max(r['train_max_label_hour'] for r in rlist)
        checkpoint=hashlib.sha256(''.join(r['checkpoint_hash'] for r in rlist).encode()).hexdigest() if len(rlist)>1 else rlist[0]['checkpoint_hash']
        hashes={c:checkpoint for c in range(7)};scalers={c:rlist[0]['scaler_hash'] for c in range(7)}
    def dt(h):return pd.to_datetime(h*3600,unit='s',utc=True)
    # Object broadcasting avoids large temporary Unicode buffers; wire values
    # and pandas column dtypes are unchanged, checked against sealed predictions.
    fixed=lambda value:np.full(total,value,dtype=object)
    return pd.DataFrame(dict(experiment_id=fixed(p.EXPERIMENT),run_id=fixed(run_id),fold_id=fixed(fold),
        replica_model_version=fixed(VERSION+':'+fold+':'+model),base_model_family=fixed('LightGBM' if model=='B2_OOF' else 'TCN'),
        model=fixed(model),origin=dt(oh),model_train_cutoff=dt(np.full(total,cutoff)),valid_time=dt(valid),lead_hours=lead,
        target=np.array(p.CHANNELS)[channel],latitude=np.repeat(LAT,3)[grid],longitude=np.tile(LON,6)[grid],
        interval_start=dt(valid-np.where(channel>=4,6,0)),interval_end=dt(valid),forecast=np.asarray(values).reshape(-1),
        reference=data.y(origins).reshape(-1),units=np.array(p.UNITS)[channel],valid_mask=np.ones(total,dtype=bool),
        input_dataset_version=fixed(p.DATASET),scaler_version=np.array([scalers[c] for c in range(7)],dtype=object)[channel],
        checkpoint_hash=np.array([hashes[c] for c in range(7)],dtype=object)[channel],source_cohort_hash=fixed(meta['source_cohort_hash'])))


def consolidate(root,out,cfg):
    p.require_kaggle(root)
    verify_family(root,out,cfg,'LightGBM');verify_family(root,out,cfg,'TCN')
    data=FoldData(root);coverage=[];manifest=[];leak=[];scalers=[];receipts=[]
    try:
        for year,n in zip(cfg['fold_years'],cfg['expected_origins']):
            fold=f'OOF_{year}';ids=data.role(fold,'outer_predict')
            for model in ['B2_OOF']+[f'TCN_s{s}' for s in cfg['seeds']]+['TCN_mean']:
                arr=np.load(out/'predictions'/fold/(model+'.npy'),mmap_mode='r',allow_pickle=False);meta=p.b.read(out/'predictions'/fold/(model+'.json'))
                path=out/'oof_raw'/fold/(model+'.parquet');path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.partial')
                if not path.exists():
                    if shutil.disk_usage('/kaggle/working').free<2*1024**3+len(ids)*7560*32:
                        raise Pause('Insufficient disk for next Parquet partition plus checkpoint reserve')
                    writer=None
                    try:
                        for j in range(0,n,16):
                            frame=prediction_frame(data,fold,model,ids[j:j+16],arr[j:j+16],meta,out.name)
                            table=pa.Table.from_pandas(frame,preserve_index=False)
                            if writer is None:writer=pq.ParquetWriter(tmp,table.schema,compression='zstd',use_dictionary=True)
                            writer.write_table(table)
                    finally:
                        if writer is not None:writer.close()
                    tmp.replace(path)
                arr._mmap.close()
                expected=n*60*7*18;rows=pq.ParquetFile(path).metadata.num_rows
                if rows!=expected:raise ValueError('Parquet OOF incomplete')
                manifest.append(dict(fold_id=fold,model=model,path=path.relative_to(out).as_posix(),rows=rows,origins=n,bytes=path.stat().st_size,
                    sha256=p.b.sha(path),source_cohort_hash=meta['source_cohort_hash'],status='VERIFIED'))
                for c,v in enumerate(p.CHANNELS):
                    for lead in range(6,361,6):
                        for grid in range(18):
                            coverage.append(dict(fold_id=fold,model=model,target=v,lead_hours=lead,latitude=float(np.repeat(LAT,3)[grid]),longitude=float(np.tile(LON,6)[grid]),
                                expected_origins=n,actual_origins=n,missing_origins=0,excluded_origins=0,status='VERIFIED',reason='Locked complete cohort; no exclusions permitted silently'))
            leak.append(dict(fold_id=fold,check='prefix_fit_selection_scaler_and_label_purge',status='VERIFIED',result='PASS',actual_origins=n,expected_origins=n))
        for path in sorted((out/'fits').glob('*/receipt.json')):
            r=p.b.read(path);receipts.append(r)
        if sum(r['family']=='LightGBM' for r in receipts)!=cfg['resource']['lgb_fit_cap'] or sum(r['family']=='TCN' for r in receipts)!=cfg['resource']['tcn_fit_cap']:
            raise ValueError('Scientific fit scope incomplete or exceeded')
        if sum(r.get('epochs',0) for r in receipts)>cfg['resource']['tcn_epoch_cap']:raise ValueError('Epoch cap exceeded')
        for path in sorted((out/'scalers').glob('*/*/scaler.json')):
            s=p.b.read(path);scalers.append(dict(fold_id=s['fold_id'],role=s['role'],L=s['L'],max_state_hour=s['max_state_hour'],unique_state_count=s['unique_state_count'],
                path=path.relative_to(out).as_posix(),sha256=p.b.sha(path),state_indices_sha256=s['state_indices_sha256'],status='VERIFIED',source='unique prefix train-X only'))
        csv(out/'oof_prediction_manifest.csv',manifest);csv(out/'oof_coverage.csv',coverage);csv(out/'leakage_verification.csv',leak);csv(out/'scaler_verification.csv',scalers)
        csv(out/'model_training_receipts.csv',[{k:json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in receipts])
        shutil.copyfile(root/'oof_inputs/oof_fold_registry.csv',out/'oof_fold_registry.csv')
        check=verify_materialized(root,out,cfg,local=False)
        p.b.write(out/'consolidation_complete.json',dict(**check,status='OOF_MATERIALIZED_PENDING_SCIENTIFIC_REPORT_AND_PHASE5A2'))
    finally:data.close()


def verify_materialized(root,out,cfg,local=False):
    """All rows exact structure/forecast/reference identity; no model metric recompute."""
    if not local:p.require_kaggle(root)
    from pipelines.weather.oof_acceptance import integer_identity, open_parquet
    data=FoldData(root);manifest=pd.read_csv(Path(out)/'oof_prediction_manifest.csv');total_rows=0;batches=0;integer_dtypes={}
    try:
        expected_models=['B2_OOF']+[f'TCN_s{s}' for s in cfg['seeds']]+['TCN_mean']
        if len(manifest)!=4*len(expected_models) or manifest.duplicated(['fold_id','model']).any():raise ValueError('Missing/duplicate OOF partitions')
        for row in manifest.itertuples():
            if row.model not in expected_models:raise ValueError('Unknown OOF model')
            ids=data.role(row.fold_id,'outer_predict');meta=p.b.read(Path(out)/'predictions'/row.fold_id/(row.model+'.json'))
            path=Path(out)/p.b.safe_name(row.path)
            if p.b.sha(path)!=row.sha256 or path.stat().st_size!=row.bytes:raise ValueError('OOF parquet checksum')
            arr=np.load(Path(out)/'predictions'/row.fold_id/(row.model+'.npy'),mmap_mode='r',allow_pickle=False)
            try:
                # Batches emitted on complete origin boundaries; compare expected flat positions across arbitrary reader batch boundaries.
                flat_position=0;columns=None
                with open_parquet(path) as reader:
                    for batch in reader.iter_batches(batch_size=16*60*7*18):
                        actual=batch.to_pandas();n=len(actual)
                        if flat_position%7560 or n%7560:raise ValueError('Unexpected partial origin parquet block')
                        start=flat_position//7560;count=n//7560
                        expected=prediction_frame(data,row.fold_id,row.model,ids[start:start+count],arr[start:start+count],meta,p.b.read(Path(out)/'run_identity.json')['run_id'])
                        if list(actual.columns)!=list(expected.columns):raise ValueError('OOF schema differs')
                        for frame,label in [(actual,'actual'),(expected,'expected')]:
                            key=label+':'+str(frame.lead_hours.dtype);integer_dtypes[key]=integer_dtypes.get(key,0)+1
                            frame['lead_hours']=integer_identity(frame.lead_hours,'int64',6,360,6)
                        for name in expected:
                            if not actual[name].equals(expected[name]):raise ValueError('OOF identity/reference/value mismatch: '+name)
                        if not actual.valid_mask.all():raise ValueError('Invalid mandatory key retained')
                        flat_position+=n;batches+=1
                        if local and batches%100==0:print('Strict OOF origin-batch comparisons:',batches,flush=True)
                if flat_position!=len(ids)*7560 or flat_position!=row.rows:raise ValueError('Expected keys not fully materialized')
                total_rows+=flat_position
            finally:arr._mmap.close()
        verify_family(root,out,cfg,'LightGBM');verify_family(root,out,cfg,'TCN')
        # Check stored seed aggregation exactly, no forecast inference.
        for year in cfg['fold_years']:
            folder=Path(out)/'predictions'/f'OOF_{year}';a=[np.load(folder/f'TCN_s{s}.npy',mmap_mode='r',allow_pickle=False) for s in cfg['seeds']];mean=np.load(folder/'TCN_mean.npy',mmap_mode='r',allow_pickle=False)
            try:
                for j in range(0,len(mean),16):
                    expected=(sum(x[j:j+16].astype(np.float64) for x in a)/3).astype(np.float32)
                    if not np.array_equal(expected,mean[j:j+16]):raise ValueError('Seed mean differs')
            finally:
                for x in a+[mean]:x._mmap.close()
        return dict(verified_partitions=len(manifest),verified_rows=total_rows,origins=sum(cfg['expected_origins']),
            schema_normalization=dict(column='lead_hours',canonical_dtype='int64',lossless=True,batches=batches,observed_dtypes=integer_dtypes,
                policy='Integer storage widths only; reject null/bool/float/overflow/out-of-domain; all values and other columns strictly equal'),
            scope='Structural identity/checksum/reference/seed aggregation and receipt validation; not independent full forecast metrics or fit history proof')
    finally:data.close()


def fixtures(root,out,cfg):
    """Kaggle-only saved fixtures: one first outer origin per fold/family/seed."""
    p.require_kaggle(root)
    data=FoldData(root);rows=[]
    try:
        for year in cfg['fold_years']:
            fold=f'OOF_{year}';i=data.role(fold,'outer_predict')[0]
            directory=out/'fixtures'/fold;directory.mkdir(parents=True,exist_ok=True)
            atomic_array(directory/'history.npy',np.array(data.states[i-27:i+1],dtype=np.float64));atomic_array(directory/'history_hours.npy',data.hours[i-27:i+1])
            for model in ['B2_OOF']+[f'TCN_s{s}' for s in cfg['seeds']]:
                a=np.load(out/'predictions'/fold/(model+'.npy'),mmap_mode='r',allow_pickle=False)
                try:atomic_array(directory/(model+'.npy'),a[0])
                finally:a._mmap.close()
                rows.append(dict(fold_id=fold,model=model,origin_hour=int(data.hours[i]),values=7560,path=(directory/(model+'.npy')).relative_to(out).as_posix(),status='VERIFIED'))
        csv(out/'fixtures/index.csv',rows)
    finally:data.close()


def _fixture_check_body(data,root,out,cfg):
    """Local safe deserialization and small inference only, no fitting or scoring."""
    import lightgbm as lgb
    import torch
    from training.weather_ai_phase3.model import ForecastTCN,load_weights,contexts
    torch.set_num_threads(cfg['threads']);results=[]
    for year in cfg['fold_years']:
        fold=f'OOF_{year}';folder=Path(out)/'fixtures'/fold
        history=np.load(folder/'history.npy',allow_pickle=False);hours=np.load(folder/'history_hours.npy',allow_pickle=False)
        if history.shape!=(28,7,6,3) or not np.isfinite(history).all() or not np.all(np.diff(hours)==6):raise ValueError('Fixture input schema')
        i=data.role(fold,'outer_predict')[0]
        if not np.array_equal(history,data.states[i-27:i+1]) or not np.array_equal(hours,data.hours[i-27:i+1]):raise ValueError('Fixture input not canonical first outer origin')
        flat=history.reshape(28,7,18);origin=np.repeat(27,1080);lead=np.repeat(np.arange(1,61),18);grid=np.tile(np.arange(18),60)
        for model in ['B2_OOF']+[f'TCN_s{s}' for s in cfg['seeds']]:
            meta=p.b.read(Path(out)/'predictions'/fold/(model+'.json'));actual=np.empty((60,7,18),np.float32);scale=np.ones(7)
            if model=='B2_OOF':
                for c,v in enumerate(p.CHANNELS):
                    r=meta['receipt']['heads'][v];s=p.b.read(Path(out)/r['scaler_path']);scale[c]=s['scale'][c]
                    booster=lgb.Booster(model_file=str(Path(out)/r['checkpoint_path']))
                    value=booster.predict(lag_features(flat,hours,origin,lead,grid,r['L']),num_threads=cfg['threads'])*scale[c]+s['mean'][c]
                    if v=='tp':value=np.maximum(value,0)
                    actual[:,c]=value.reshape(60,18)
            else:
                r=meta['receipt']['model'];s=p.b.read(Path(out)/r['scaler_path']);scale=np.array(s['scale'])
                model_obj=ForecastTCN(r['architecture'],s['mean'],s['scale']);load_weights(model_obj,Path(out)/r['checkpoint_path'],r['checkpoint_hash']);model_obj.eval()
                past,future=contexts(hours[-1:],r['L'])
                with torch.inference_mode():actual=model_obj(torch.from_numpy(history[-r['L']:][None].astype(np.float32)),torch.from_numpy(past),torch.from_numpy(future))[0].numpy().reshape(60,7,18)
            expected=np.load(folder/(model+'.npy'),allow_pickle=False)
            if expected.shape!=actual.shape or not np.isfinite(expected).all():raise ValueError('Fixture output schema')
            # Normalized native errors permit radiation scale and CPU/CUDA numerical variation.
            delta=np.abs(actual.astype(float)-expected)/scale[None,:,None]
            tolerance=cfg['tcn']['fixture_normalized_atol']+cfg['tcn']['fixture_rtol']*np.abs(expected)/scale[None,:,None]
            if np.any(delta>tolerance):raise ValueError('Saved weight fixture mismatch: '+fold+model)
            results.append(dict(fold_id=fold,model=model,values=int(actual.size),max_normalized_abs_difference=float(delta.max()),status='VERIFIED'))
    return results


def fixture_check(root,out,cfg):
    data=FoldData(root)
    try:return _fixture_check_body(data,root,out,cfg)
    finally:data.close()

"""Separate Kaggle-only controlled surface training and frozen prediction.

No network/provider operations, no Phase3/5/6 reruns, no production changes.
Local calls to all scientific stages fail before reading weather tensors.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import time
import traceback
import sys

import numpy as np
import pandas as pd
import psutil
import torch

from training.weather_ai_surface.model import SurfaceTCN,candidates,feature_contract,CHANNELS
from training.weather_ai_phase3 import model as old


def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def sha(p):return old.sha(p)
def write(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    temp=p.with_name(p.name+'.partial')
    temp.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8');temp.replace(p)


def require_kaggle():
    if not (Path('/kaggle/input').is_dir() and Path('/kaggle/working').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE')):
        raise RuntimeError('Scientific surface stages require Kaggle; local weather training/full evaluation prohibited')


def verify_input(root):
    root=Path(root);manifest=read(root/'input_manifest.json')
    for name,h in manifest['files'].items():
        p=(root/name).resolve()
        if not p.is_relative_to(root.resolve()) or sha(p)!=h:raise ValueError('Input SHA/path: '+name)
    cfg=read(root/'config.json')
    if cfg['candidates']!=candidates() or cfg['feature_contract']!=feature_contract():raise ValueError('Candidate/feature protocol changed')
    return cfg


class Data:
    def __init__(self,root):
        self.root=Path(root);p=self.root/'canonical'
        self.states=np.load(p/'states.npy',mmap_mode='r',allow_pickle=False)
        self.qc=np.load(p/'qc.npy',mmap_mode='r',allow_pickle=False)
        self.hours=np.load(p/'valid_hour.npy',allow_pickle=False)
        self.norm=read(p/'normalization.json')['L28_H60']
        table=pd.read_parquet(p/'windows.parquet');table=table[(table.L==28)&(table.H==60)]
        self.origins={s:table[table.split==s].origin_index.to_numpy(dtype=np.int64) for s in ['train','validation','test']}
        if [len(self.origins[s]) for s in ['train','validation','test']]!=[9274,1404,2124]:raise ValueError('Frozen cohort differs')
        for s,ix in self.origins.items():
            if len(set(ix))!=len(ix) or np.any(np.diff(ix)<=0):raise ValueError('Origin identity')
        for left,right in [('train','validation'),('validation','test')]:
            if self.hours[self.origins[left][-1]]+360>=self.hours[self.origins[right][0]]+6:raise ValueError('Cross-split label overlap')

    def batch(self,ids,L,device,targets=True):
        ids=np.asarray(ids,dtype=np.int64);idx=ids[:,None]-np.arange(L-1,-1,-1)[None]
        if idx.min()<0 or np.any(self.qc[idx]) or not np.all(self.hours[idx]==self.hours[ids,None]-np.arange(L-1,-1,-1)[None]*6):raise ValueError('Past QC/gap')
        a=np.array(self.states[idx],dtype=np.float32)
        if not np.isfinite(a).all():raise ValueError('Nonfinite history')
        past,future=old.contexts(self.hours[ids],L)
        batch=[torch.from_numpy(v).to(device) for v in [a,past,future]]
        if targets:
            yi=ids[:,None]+np.arange(1,61)[None]
            if yi.max()>=len(self.hours) or np.any(self.qc[yi]) or not np.all(self.hours[yi]==self.hours[ids,None]+np.arange(1,61)[None]*6):raise ValueError('Target QC/gap')
            y=np.array(self.states[yi],dtype=np.float32)
            if not np.isfinite(y).all():raise ValueError('Target nonfinite')
            batch.append(torch.from_numpy(y).to(device))
        return batch

    def close(self):
        self.states._mmap.close();self.qc._mmap.close()


def configure(cfg,device):
    require_kaggle()
    if torch.__version__.split('+')[0]!=cfg['torch_version']:raise ValueError('Pinned Torch runtime required')
    if device=='cuda' and not torch.cuda.is_available():raise ValueError('Requested CUDA unavailable')
    os.environ['CUBLAS_WORKSPACE_CONFIG']=':4096:8'
    torch.set_num_threads(cfg['threads']);torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark=False;torch.backends.cudnn.deterministic=True
    torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    return torch.device(device)


def preflight(root,out,device='cuda'):
    require_kaggle();cfg=verify_input(root);dev=configure(cfg,device);out=Path(out)
    ram=psutil.virtual_memory().available;disk=shutil.disk_usage('/kaggle/working').free
    if ram<cfg['resources']['available_ram_gib']*2**30 or disk<cfg['resources']['free_disk_gib']*2**30:raise RuntimeError('Resource gate failed; no silent scope reduction')
    if cfg['matched_evaluator_ready']:
        from training.weather_ai_surface import evaluation
        if cfg.get('evaluator_version')!=evaluation.VERSION or 'training/weather_ai_surface/evaluation.py' not in read(Path(root)/'input_manifest.json')['files']:
            raise ValueError('Evaluator source/version not sealed in input')
    data=Data(root)
    try:
        torch.manual_seed(cfg['seeds'][0]);net=SurfaceTCN(cfg['candidates'][0],data.norm['mean'],data.norm['scale']).to(dev).eval()
        with torch.inference_mode():
            x,pa,fu=data.batch(data.origins['train'][:2],4,dev,targets=False);prediction=net(x,pa,fu)
        if prediction.shape!=(2,60,7,6,3) or not torch.isfinite(prediction).all():raise ValueError('Train-input device smoke')
    finally:data.close()
    receipt=dict(status='GO_KAGGLE_CONTROLLED_TRAINING' if cfg['matched_evaluator_ready'] else 'GO_ENGINEERING_PREFLIGHT_ONLY',input_sha256=sha(Path(root)/'input_manifest.json'),config_sha256=sha(Path(root)/'config.json'),
        device=device,python=platform.python_version(),torch=torch.__version__,ram_available=ram,disk_free=disk,
        cuda=torch.version.cuda,device_name=torch.cuda.get_device_name(0) if dev.type=='cuda' else platform.processor(),
        at=datetime.now(timezone.utc).isoformat(),scope='forward only on two train origins; no skill/learning claim',
        optimizer_or_fit_executed=False)
    out.mkdir(parents=True,exist_ok=True)
    if (out/'preflight.json').exists():
        old_receipt=read(out/'preflight.json')
        if (old_receipt['input_sha256'],old_receipt['config_sha256'],old_receipt['device'])!=(receipt['input_sha256'],receipt['config_sha256'],device):raise ValueError('Preflight binding changed')
    write(out/'preflight.json',receipt);return receipt


def optimizer_save(opt,folder):
    state=opt.state_dict();tensors={};plain={}
    for i,values in state['state'].items():
        plain[str(i)]={}
        for k,v in values.items():
            if torch.is_tensor(v):tensors[f'{i}/{k}']=v.detach().cpu().numpy()
            else:plain[str(i)][k]=v
    np.savez(folder/'optimizer.npz',**tensors);write(folder/'optimizer.json',dict(param_groups=state['param_groups'],state=plain))


def optimizer_load(opt,folder):
    meta=read(folder/'optimizer.json');state={int(k):v for k,v in meta['state'].items()}
    with np.load(folder/'optimizer.npz',allow_pickle=False) as arrays:
        for name in arrays.files:
            i,k=name.split('/')
            if k not in {'step','exp_avg','exp_avg_sq'} or not np.isfinite(arrays[name]).all():raise ValueError('Optimizer contract')
            state[int(i)][k]=torch.from_numpy(arrays[name].copy())
    opt.load_state_dict(dict(param_groups=meta['param_groups'],state=state))


def score(net,data,ids,cfg,device):
    require_kaggle();net.eval();absolute=np.zeros(7);n=0
    with torch.inference_mode():
        for start in range(0,len(ids),cfg['prediction_batch_origins']):
            x,pa,fu,y=data.batch(ids[start:start+cfg['prediction_batch_origins']],net.architecture['L'],device)
            pred=net(x,pa,fu)
            if not torch.isfinite(pred).all():raise FloatingPointError('Nonfinite validation')
            absolute+=(pred-y).abs().double().sum((0,1,3,4)).cpu().numpy();n+=len(x)*60*18
    return float(np.mean(absolute/n/np.asarray(data.norm['scale']))),(absolute/n).tolist()


def train(root,out,device='cuda',max_new_epochs=None):
    require_kaggle();root=Path(root);out=Path(out);cfg=verify_input(root);dev=configure(cfg,device)
    gate=read(out/'preflight.json')
    if gate['status']!='GO_KAGGLE_CONTROLLED_TRAINING' or not cfg['matched_evaluator_ready']:
        raise RuntimeError('Training NO-GO until matched evaluator/output artifacts pass the locked gate')
    if gate['input_sha256']!=sha(root/'input_manifest.json') or gate['config_sha256']!=sha(root/'config.json') or gate['device']!=device:raise ValueError('Preflight mismatch')
    if (out/'selection_lock.json').exists():return dict(status='TRAINING_ALREADY_LOCKED')
    if max_new_epochs is not None and max_new_epochs<1:raise ValueError('Positive epoch slice required')
    data=Data(root);budget=0;records=[];started=time.time()
    write(out/'RUN_INCOMPLETE.json',dict(stage='training',status='INCOMPLETE'))
    try:
        for arm in cfg['candidates']:
            for seed in cfg['seeds']:
                name=arm['trial_id']+'_s'+str(seed);folder=out/'trials'/name;folder.mkdir(parents=True,exist_ok=True)
                status=folder/'complete.json'
                if status.exists():
                    record=read(status)
                    if sha(out/record['weights'])!=record['weights_sha256']:raise ValueError('Completed weights changed')
                    records.append(record);continue
                torch.manual_seed(seed);np.random.seed(seed)
                if dev.type=='cuda':torch.cuda.manual_seed_all(seed)
                net=SurfaceTCN(arm,data.norm['mean'],data.norm['scale']).to(dev)
                opt=torch.optim.AdamW(net.parameters(),lr=cfg['learning_rate'],weight_decay=cfg['weight_decay'],foreach=False)
                commits=sorted(folder.glob('epochs/e[0-9][0-9][0-9][0-9]/commit.json'));curves=[];best=1e30;best_epoch=0;bad=0
                for path in commits:
                    commit=read(path)
                    if commit['config_sha256']!=sha(root/'config.json'):raise ValueError('Resume config mismatch')
                    for file,h in commit['files'].items():
                        if sha(path.parent/file)!=h:raise ValueError('Epoch commit changed')
                    curves.append(commit['curve'])
                if [int(row['epoch']) for row in curves]!=list(range(1,len(curves)+1)):
                    raise ValueError('Noncontiguous committed epochs')
                # Preserve failed/uncommitted attempts; only committed epochs drive resume.
                for partial in sorted((folder/'epochs').glob('e*.partial')):
                    quarantine=folder/'failed_uncommitted';quarantine.mkdir(exist_ok=True)
                    partial.rename(quarantine/(partial.name+'_'+str(time.time_ns())))
                if commits:
                    last=read(commits[-1]);best=last['best'];best_epoch=last['best_epoch'];bad=last['bad']
                    old.load_weights(net,commits[-1].parent/'weights.npz');optimizer_load(opt,commits[-1].parent)
                for epoch in range(len(commits)+1,cfg['max_epochs']+1):
                    if bad>=cfg['early_stopping_patience']:break
                    if (max_new_epochs is not None and budget>=max_new_epochs) or time.time()-started>=cfg['session_seconds']-300:
                        return dict(status='PAUSED_AT_COMMITTED_EPOCH',out=str(out),new_epochs=budget,complete=False)
                    torch.manual_seed(seed+epoch)
                    if dev.type=='cuda':torch.cuda.manual_seed_all(seed+epoch)
                    ids=np.random.default_rng(seed+epoch).permutation(data.origins['train']);net.train();loss_sum=0.;seen=0;tick=time.perf_counter()
                    for k in range(0,len(ids),cfg['batch_origins']):
                        x,pa,fu,y=data.batch(ids[k:k+cfg['batch_origins']],arm['L'],dev);opt.zero_grad(set_to_none=True)
                        pred=net(x,pa,fu);loss=old.loss_value(pred,y,net.scale,'scaled_huber',[1]*7)
                        if not torch.isfinite(loss):raise FloatingPointError('Nonfinite loss')
                        loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1.,error_if_nonfinite=True);opt.step()
                        loss_sum+=float(loss.detach().cpu())*len(x);seen+=len(x)
                    val,mae=score(net,data,data.origins['validation'],cfg,dev)
                    if val<best-cfg['minimum_validation_improvement']:best=val;best_epoch=epoch;bad=0
                    else:bad+=1
                    curve=dict(model=name,epoch=epoch,train_scaled_huber=loss_sum/seen,validation_scaled_MAE=val,
                        validation_MAE=mae,seconds=time.perf_counter()-tick,train_origins=seen,validation_origins=len(data.origins['validation']),
                        loss_units='Huber standardized; validation score mean native MAE/train_scale',scope='EXPERIMENTAL_KAGGLE_ONLY')
                    tmp=folder/'epochs'/f'e{epoch:04d}.partial';tmp.mkdir(parents=True,exist_ok=False)
                    old.save_weights(net,tmp/'weights.npz');optimizer_save(opt,tmp)
                    write(tmp/'commit.json',dict(curve=curve,best=best,best_epoch=best_epoch,bad=bad,config_sha256=sha(root/'config.json'),
                        files={p.name:sha(p) for p in tmp.iterdir() if p.is_file()}))
                    tmp.rename(tmp.with_suffix(''));curves.append(curve);budget+=1
                    pd.DataFrame(curves).to_csv(folder/'learning_curves.csv',index=False)
                    print(name,'epoch',epoch,'validation',val,flush=True)
                best_path=folder/'epochs'/f'e{best_epoch:04d}'/'weights.npz'
                if not best_path.exists():raise ValueError('No successful epoch')
                record=dict(model_id=name,trial_id=arm['trial_id'],seed=seed,architecture=arm,validation_score=best,best_epoch=best_epoch,
                    parameters=sum(p.numel() for p in net.parameters()),weights=best_path.relative_to(out).as_posix(),weights_sha256=sha(best_path))
                write(status,record);records.append(record)
        if len(records)!=18:raise ValueError('Scientific scope incomplete')
        means={arm['trial_id']:float(np.mean([r['validation_score'] for r in records if r['trial_id']==arm['trial_id']])) for arm in cfg['candidates']}
        selected=min(means,key=lambda k:(means[k],k))
        write(out/'model_registry.json',dict(models=records,mean_seed_scores=means,mean=data.norm['mean'],scale=data.norm['scale'],feature_contract=feature_contract()))
        write(out/'selection_lock.json',dict(status='LOCKED_BEFORE_NEW_TEST_GENERATION',selected_arm=selected,validation_scores=means,
            seeds=cfg['seeds'],selection='mean three predeclared seed validation scores; lexical ties',test_used_for_selection=False,
            registry_sha256=sha(out/'model_registry.json'),input_sha256=sha(root/'input_manifest.json')))
        return dict(status='TRAINING_LOCKED',fits=len(records),selection=selected)
    except BaseException:
        write(out/'failures'/f'{time.time_ns()}.json',dict(status='FAILED',traceback=traceback.format_exc()));raise
    finally:data.close()


def predict(root,out,device='cuda'):
    require_kaggle();root=Path(root);out=Path(out);cfg=verify_input(root);dev=configure(cfg,device)
    lock=read(out/'selection_lock.json');registry=read(out/'model_registry.json')
    if lock['input_sha256']!=sha(root/'input_manifest.json') or lock['registry_sha256']!=sha(out/'model_registry.json'):raise ValueError('Locked lineage mismatch')
    data=Data(root)
    try:
        for split in ['validation','test']:
            ids=data.origins[split];target_dir=out/'predictions'/split;target_dir.mkdir(parents=True,exist_ok=True)
            for record in registry['models']:
                path=target_dir/(record['model_id']+'.npy');receipt=path.with_suffix('.json')
                if path.exists():
                    if not receipt.exists() or read(receipt)['sha256']!=sha(path):raise ValueError('Uncommitted prediction; retain, inspect manually')
                    continue
                net=SurfaceTCN(record['architecture'],registry['mean'],registry['scale'])
                old.load_weights(net,out/record['weights'],record['weights_sha256']);net.to(dev).eval()
                tmp=path.with_suffix('.partial');values=np.lib.format.open_memmap(tmp,mode='w+',dtype='float32',shape=(len(ids),60,7,18))
                with torch.inference_mode():
                    for k in range(0,len(ids),cfg['prediction_batch_origins']):
                        x,pa,fu=data.batch(ids[k:k+cfg['prediction_batch_origins']],record['architecture']['L'],dev,targets=False)
                        pred=net(x,pa,fu).cpu().numpy().reshape(-1,60,7,18)
                        if not np.isfinite(pred).all():raise FloatingPointError('Prediction nonfinite')
                        values[k:k+len(pred)]=pred
                values.flush();values._mmap.close();tmp.rename(path)
                write(receipt,dict(sha256=sha(path),selection_lock_sha256=sha(out/'selection_lock.json')))
            origin_path=target_dir/'origin_hours.npy'
            if origin_path.exists():
                if not np.array_equal(np.load(origin_path,allow_pickle=False),data.hours[ids]):raise ValueError('Origin identity changed')
            else:np.save(origin_path,data.hours[ids],allow_pickle=False)
            for arm in cfg['candidates']:
                arrays=[np.load(target_dir/(arm['trial_id']+'_s'+str(seed)+'.npy'),mmap_mode='r',allow_pickle=False) for seed in cfg['seeds']]
                path=target_dir/(arm['trial_id']+'_mean.npy')
                if path.exists():
                    if read(path.with_suffix('.json'))['sha256']!=sha(path):raise ValueError('Mean prediction changed')
                else:
                    v=np.lib.format.open_memmap(path.with_suffix('.partial'),mode='w+',dtype='float32',shape=arrays[0].shape)
                    for k in range(0,len(ids),64):v[k:k+64]=np.mean([a[k:k+64] for a in arrays],axis=0,dtype=np.float64).astype(np.float32)
                    v.flush();v._mmap.close();path.with_suffix('.partial').rename(path);write(path.with_suffix('.json'),dict(sha256=sha(path),point_seed_mean_not_probability=True))
                for a in arrays:a._mmap.close()
        write(out/'prediction_complete.json',dict(status='PREDICTIONS_GENERATED_PENDING_MATCHED_EVALUATION',test_status='historical exposed exploratory',
            full_benchmark_complete=False,operational_approval=False))
        return read(out/'prediction_complete.json')
    finally:data.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',choices=['verify','preflight','train','predict','evaluate','package','checkpoint','restore'])
    p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--device',default='cuda',choices=['cuda','cpu'])
    p.add_argument('--max-new-epochs',type=int);p.add_argument('--target',type=Path);a=p.parse_args()
    if a.stage in {'checkpoint','restore'}:
        require_kaggle()
        from pipelines.weather import surface_artifacts
        if a.target is None:p.error('--target archive required')
        args=dict(input_manifest=a.root/'input_manifest.json',config=a.root/'config.json')
        r=surface_artifacts.checkpoint(a.out,a.target,**args) if a.stage=='checkpoint' else surface_artifacts.restore_checkpoint(a.target,a.out,**args)
    elif a.stage=='verify':r=verify_input(a.root);r={'status':'INPUT_VERIFIED','experiment':r['experiment_id']}
    elif a.stage=='preflight':r=preflight(a.root,a.out,a.device)
    elif a.stage=='train':r=train(a.root,a.out,a.device,a.max_new_epochs)
    elif a.stage=='predict':r=predict(a.root,a.out,a.device)
    else:
        from training.weather_ai_surface import evaluation
        r=evaluation.evaluate(a.root,a.out) if a.stage=='evaluate' else evaluation.package(a.root,a.out,a.target)
    print(json.dumps(r,indent=2))
    if r.get('status')=='PAUSED_AT_COMMITTED_EPOCH':sys.exit(75)


if __name__=='__main__':main()

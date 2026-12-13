"""Selected Surface L8_neighbor chronological OOF handoff, not a model search.

Local: metadata/QC, packaging, fixture tests, structural acceptance only.
Kaggle: prefix-only scaler/epoch selection/refits and OOF inference. No AI-MOS
or probability fitting until the new Surface OOF has independently passed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
import traceback
import zipfile

import numpy as np
import pandas as pd

ID = 'surface_l8_ai_mos_oof_v1_20261124'
MODULE = 'training/weather_ai_surface/ai_mos_oof.py'
CANON = 'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
FOLD_SOURCE = 'reports/weather_ai/phase5a/phase5a_readiness_v4_20261122/proposed_fold_origin_indices.parquet'
SURFACE = 'reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124'
YEARS = (2020, 2021, 2022, 2023)
SEEDS = (20261124, 20261125, 20261126)
SHAPE = (60, 7, 18)
SOURCE = [MODULE, 'training/weather_ai_surface/model.py', 'training/weather_ai_surface/experiment.py',
          'training/weather_ai_phase3/model.py', 'pipelines/weather/surface_forecast.py',
          'pipelines/weather/surface_probability.py', 'pipelines/weather/surface_ai_mos.py',
          'kaggle/weather_ai/phase2/pipeline.py', 'tests/test_surface_ai_mos_oof.py']


def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(2**20), b''): h.update(b)
    return h.hexdigest()


def write(path, obj):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.partial')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    tmp.replace(path)


def save(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.partial').open('wb') as f: np.save(f, value, allow_pickle=False)
    path.with_suffix('.partial').replace(path)


def fingerprint(hours): return hashlib.sha256(np.asarray(hours, dtype='<i8').tobytes()).hexdigest()


def require_kaggle(root):
    if not (os.environ.get('KAGGLE_KERNEL_RUN_TYPE') and Path('/kaggle/input').is_dir()
            and Path(root).resolve().is_relative_to(Path('/kaggle/working'))):
        raise RuntimeError('OOF fitting/inference/scientific evaluation require Kaggle, never local')


def check_boundary(left, right):
    a, b = np.asarray(left), np.asarray(right)
    if not len(a) or not len(b) or np.max(a)+360 >= np.min(b):
        raise ValueError('Label intervals overlap or missing chronology embargo')


def check_windows(hours, qc, origins, history=8, *, require_ordered=True):
    """Metadata/QC only; no forecast values/losses are computed."""
    hours = np.asarray(hours)
    if hours.dtype.kind not in 'iu' or hours.ndim != 1 or np.any(np.diff(hours) <= 0):
        raise ValueError('Nonunique/noninteger state time axis')
    origins = np.asarray(origins, dtype=np.int64)
    if not len(origins) or len(np.unique(origins)) != len(origins) or (require_ordered and np.any(np.diff(origins) <= 0)):
        raise ValueError('Empty/duplicate/unsorted origins')
    offsets = np.arange(-(history-1), 61)
    for start in range(0, len(origins), 128):
        ids = origins[start:start+128]; ix = ids[:, None]+offsets
        if ix.min() < 0 or ix.max() >= len(hours): raise ValueError('Window bounds')
        if not np.array_equal(hours[ix], hours[ids, None]+offsets*6): raise ValueError('Window crosses a gap')
        if np.any(qc[ix]): raise ValueError('Window has missing/QC input or label')


def fold_indices(frame, hours):
    if set(frame.fold) != {f'OOF_{y}' for y in YEARS} or frame.duplicated(['fold','role','origin_hour']).any():
        raise ValueError('Expected four unique registered folds')
    result = {}
    for year, expected in zip(YEARS, [1404,1400,1400,1400]):
        name = f'OOF_{year}'; roles = {}
        for role in ['inner_fit','inner_tune','outer_refit','outer_predict']:
            h = frame[(frame.fold == name)&(frame.role == role)].origin_hour.to_numpy(dtype=np.int64)
            if not len(h) or np.any(np.diff(h) <= 0) or np.any(h % 6): raise ValueError('Invalid role hours')
            ix = pd.Index(hours).get_indexer(h)
            if np.any(ix < 0): raise ValueError('Unknown origin')
            roles[role] = ix
        for a,b in [('inner_fit','inner_tune'),('inner_tune','outer_predict'),('outer_refit','outer_predict')]:
            check_boundary(hours[roles[a]], hours[roles[b]])
        if not np.isin(np.r_[roles['inner_fit'],roles['inner_tune']],roles['outer_refit']).all():
            raise ValueError('Refit prefix excludes an inner role')
        dt = pd.to_datetime(hours[roles['outer_predict']]*3600, unit='s', utc=True)
        if len(dt) != expected or set(dt.year) != {year}: raise ValueError('Locked outer cohort differs')
        if hours[roles['outer_refit']].max() >= pd.Timestamp(f'{year}-01-01', tz='UTC').value//3_600_000_000_000:
            raise ValueError('Refit contains outer-year origins')
        result[name] = roles
    return result


def downstream_roles(hours):
    """Disjoint label intervals for future MOS/probability work, not fitted here."""
    h = np.asarray(hours, dtype=np.int64); dt = pd.to_datetime(h*3600, unit='s', utc=True)
    result = np.full(len(h), 'excluded_embargo', dtype=object)
    result[dt.year == 2020] = 'mos_fit'
    result[dt.year == 2021] = 'mos_selection'
    result[(dt.year == 2022)&(dt.month <= 6)] = 'probability_fit'
    july = pd.Timestamp('2022-07-16', tz='UTC').value//3_600_000_000_000
    result[(dt.year == 2022)&(h >= july)] = 'probability_selection'
    result[dt.year == 2023] = 'retrospective_audit'
    order = ['mos_fit','mos_selection','probability_fit','probability_selection','retrospective_audit']
    for a,b in zip(order,order[1:]): check_boundary(h[result == a],h[result == b])
    return result


def scaler(states, ids):
    """Only called on Kaggle or tiny fixture arrays; unique prefix-X states."""
    # Preserve Surface v3's common L28 normalization-support convention even
    # though the selected encoder consumes L8. These extra states are past-only.
    ix = np.unique(np.asarray(ids)[:, None]-np.arange(28))
    if ix.min() < 0: raise ValueError('Insufficient prefix scaler history')
    x = np.asarray(states[ix], dtype=np.float64)
    if ix.min() < 0 or not np.isfinite(x).all(): raise ValueError('Invalid scaler support')
    mu = x.mean((0,2,3)); sd = x.std((0,2,3))
    return dict(mean=mu.tolist(), scale=np.where(sd>0,sd,1).tolist(), state_indices_sha256=fingerprint(ix)), ix


def prepare(root, dest):
    root = Path(root).resolve(); dest = Path(dest).resolve()
    if dest.exists(): raise FileExistsError('Use a fresh handoff directory')
    from training.weather_ai_surface.model import candidates, feature_contract
    selected = read(root/SURFACE/'selection_lock.json'); receipt = read(root/SURFACE/'import_receipt.json')
    if selected['selected_arm'] != 'L8_neighbor' or not receipt['imported']: raise ValueError('Accepted selected Surface required')
    original_input=read(root/SURFACE/'sources/input_manifest.json')
    if sha(root/CANON/'manifest.json')!=original_input['dataset_manifest_sha256']:raise ValueError('Accepted Surface dataset binding differs')
    manifest = read(root/CANON/'manifest.json'); axis = np.load(root/CANON/'valid_hour.npy',allow_pickle=False)
    frame = pd.read_parquet(root/FOLD_SOURCE); folds = fold_indices(frame,axis)
    qc = np.load(root/CANON/'qc.npy',mmap_mode='r',allow_pickle=False)
    try:
        for roles in folds.values():
            for ix in roles.values(): check_windows(axis,qc,ix,history=28)
    finally: qc._mmap.close()
    outer = np.concatenate([axis[v['outer_predict']] for v in folds.values()]); meta = downstream_roles(outer)
    cfg = dict(id=ID, dataset=manifest['version'], selected_arm='L8_neighbor', architecture=next(a for a in candidates() if a['trial_id']=='L8_neighbor'),
        feature_contract=feature_contract(),seeds=list(SEEDS),inner_seed=SEEDS[0],max_epochs=30,patience=5,minimum_improvement=1e-5,
        learning_rate=.001,weight_decay=.0001,batch_origins=32,prediction_batch_origins=64,threads=4,torch_version='2.9.1',
        fit_cap=16,epoch_cap=480,folds=list(folds),expected_origins=[1404,1400,1400,1400],
        epoch_policy='One prespecified inner seed selects epoch, then three prefix refits at that fixed epoch; no history/architecture/seed search',
        scaler_policy='Unique prefix L28 history, as Surface v3 common normalization; encoder L8; separately inner_fit/outer_refit, never Phase1 full-train stats',
        ensemble='Arithmetic mean of same three seeds as selected final Surface; no atmospheric-ensemble interpretation',
        family_prior='Selected using exposed final validation2024; retrospective fixed-family cross-fitting, never historically blind discovery',
        next_gate='Surface-specific OOF acceptance before AI-MOS/probability fitting',local_training=False,operational_approval=False,
        downstream=dict(residual='reference - AI_forecast',fit='2020',selection='2021',refit='2020-2021 only after frozen MOS selection',
          probability_fit='2022 Jan16-Jun30',probability_selection='2022 Jul16-Dec31',audit='2023 exposed retrospective',
          candidates=['identity','regularized mean offset','ridge conditional residual; tune using2021 only'],
          probabilities=['P10/P50/P90 all7','P(Y>0)','P(Y>=.1/1/5/10)'], CRPS='NOT_AVAILABLE unless full distribution contract accepted',
          transfer='Prefix corrector/calibrator to final L8 weights needs a separate frozen transfer check; old Phase5/6 weights not transferable'))
    payload = dest/'input'; payload.mkdir(parents=True)
    accepted_members=read(root/SURFACE/'experiment_manifest.json')['files']
    for name in ['training/weather_ai_surface/model.py','training/weather_ai_surface/experiment.py','training/weather_ai_phase3/model.py']:
        if sha(root/name)!=accepted_members['sources/'+name]:raise ValueError('Accepted Surface code differs: '+name)
    for name in SOURCE:
        target = payload/name; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(root/name,target)
    for name in ['states.npy','qc.npy','valid_hour.npy','manifest.json','schema.json']:
        src=root/CANON/name
        if name in manifest['files'] and sha(src)!=manifest['files'][name]['sha256']: raise ValueError('Canonical hash differs')
        (payload/'canonical').mkdir(exist_ok=True);shutil.copyfile(src,payload/'canonical'/name)
    shutil.copyfile(root/FOLD_SOURCE,payload/'folds.parquet')
    evidence = [SURFACE+'/selection_lock.json',SURFACE+'/model_registry.json',SURFACE+'/import_receipt.json',
        'reports/weather_ai/phase5b/phase5b_correction_v2_20261123_run01/selection_lock.json',
        'reports/weather_ai/phase5c/phase5c_transfer_v1_20261123_run01/import_receipt.json',
        'reports/weather_ai/phase6b/phase6b_probabilistic_v1_20261123_run01/config.json',
        'reports/weather_ai/phase6c/phase6c_diagnostic_v3_20261123/results_report.md',
        'reports/weather_ai/phase7_reviews/phase7_full20_v1_20261124/completion.json']
    for name in evidence:
        to=payload/'evidence'/name;to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,to)
    # This is an index of existing accepted payload, not a new disk inventory.
    members=read(root/SURFACE/'experiment_manifest.json')['files']
    predkeys=[n for n in members if n.startswith('predictions/')]
    if {n.split('/')[1] for n in predkeys}!={'validation','test'}:raise ValueError('Unexpected Surface prediction roles; inspect before rebuilding OOF')
    write(payload/'reuse_evidence.json',dict(surface_prediction_members=predkeys,surface_OOF_available=False,
        evidence='Only validation/test caches in accepted Surface manifest; old OOF families B2_OOF/TCN_mean lack neighbor encoder',
        reusable_code='SurfaceTCN, safe NPZ, optimizer commits, probability exchange, metrics/math; weights are not calibration for this new model',
        evidence_sha256={n:sha(root/n) for n in evidence},source_manifest_sha256=sha(root/SURFACE/'experiment_manifest.json')))
    write(payload/'config.json',cfg)
    req=(root/'kaggle/weather_ai/phase5a1/requirements_kaggle.txt').read_text(encoding='utf-8')
    (payload/'requirements.txt').write_text(req+'\n--extra-index-url https://download.pytorch.org/whl/cu126\ntorch==2.9.1+cu126\n',encoding='utf-8')
    write(payload/'input_manifest.json',dict(id=ID,files={p.relative_to(payload).as_posix():sha(p) for p in payload.rglob('*') if p.is_file()}))
    archive=dest/(ID+'_input.zip');archive_tree(payload,archive)
    notebook(dest/'weather_ai_surface_ai_mos_oof.ipynb',sha(payload/'input_manifest.json'),archive.name)
    roleframe=pd.DataFrame(dict(origin_hour=outer,role=meta));roleframe.to_csv(dest/'downstream_roles.csv',index=False)
    counts=[]
    for fold,roles in folds.items():
        for role,ix in roles.items(): counts.append(dict(fold=fold,role=role,origins=len(ix),first_hour=int(axis[ix].min()),last_hour=int(axis[ix].max()),max_label_hour=int(axis[ix].max()+360),status='VERIFIED'))
    pd.DataFrame(counts).to_csv(dest/'processing_metrics.csv',index=False)
    write(dest/'handoff.json',dict(status='PREPARED_FOR_KAGGLE_SURFACE_OOF_ONLY',archive=str(archive),bytes=archive.stat().st_size,
        sha256=sha(archive),input_manifest_sha256=sha(payload/'input_manifest.json'),expected_fits=16,expected_outer_origins=len(outer),
        raw_forecast_values_per_stream=len(outer)*7560,point_bytes_per_stream=len(outer)*7560*4,
        original_artifacts_unchanged=True,AI_MOS_fitted=False,probabilistic_fitted=False))
    return read(dest/'handoff.json')


def archive_tree(folder, path):
    path=Path(path)
    with zipfile.ZipFile(path.with_suffix('.partial'),'w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(Path(folder).rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc':z.write(p,p.relative_to(folder).as_posix())
    path.with_suffix('.partial').replace(path)
    write(path.with_suffix('.checksum.json'),dict(bytes=path.stat().st_size,sha256=sha(path)))


def notebook(path, pin, archive):
    cells=[]
    def add(kind,text):
        c=dict(cell_type=kind,metadata={},source=text.splitlines(keepends=True))
        if kind=='code':c.update(execution_count=None,outputs=[])
        cells.append(c)
    add('markdown','# Selected Surface L8_neighbor → AI-MOS support\nGenerate chronological OOF only. Four folds, three-seed mean;16fits maximum. No six-arm rerun, AI-MOS fit, probability fit or final-test selection. GPU T4; Internet for binary runtime.\n')
    add('code',f'''from pathlib import Path
import os,sys,json,hashlib,zipfile,importlib.util,subprocess,time
INPUT=None
CHECKPOINT=None  # attached exported checkpoint ZIP to resume SAME input/RUN_ID
RUN_ID='{ID}_run01'
MAX_NEW_EPOCHS=None  # positive optional session slice; scope stays16fits
DEVICE='cuda'
INSTALL_DEPENDENCIES=True
ROOT=Path('/kaggle/working/{ID}_{pin[:10]}')
RUNTIME=Path('/kaggle/working/{ID}_runtime')
PIN='{pin}'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
if INPUT is None:
    choices=list(Path('/kaggle/input').rglob('{archive}'))
    if not choices:choices=[p.parent for p in Path('/kaggle/input').rglob('input_manifest.json') if digest(p)==PIN]
    if len(choices)!=1:raise RuntimeError('Attach matching ZIP or extracted Dataset: '+str(choices))
    INPUT=choices[0]
INPUT=Path(INPUT).resolve()
assert INPUT.is_relative_to(Path('/kaggle/input'))
def content(name):
    if INPUT.is_dir():return (INPUT/name).read_bytes()
    with zipfile.ZipFile(INPUT) as z:return z.read(name)
raw=content('input_manifest.json');assert hashlib.sha256(raw).hexdigest()==PIN
m=json.loads(raw);ROOT.mkdir(exist_ok=True)
for name,h in m['files'].items():
    p=(ROOT/name).resolve();assert p.is_relative_to(ROOT.resolve()) and not p.is_symlink()
    b=content(name);assert hashlib.sha256(b).hexdigest()==h
    if p.exists():assert p.read_bytes()==b,'Workspace source changed'
    else:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
(ROOT/'input_manifest.json').write_bytes(raw)
spec=importlib.util.spec_from_file_location('surface_oof_bootstrap',ROOT/'kaggle/weather_ai/phase2/pipeline.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
os.environ['PIP_NO_CACHE_DIR']='1';os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
PYTHON=bootstrap.prepare_runtime((ROOT/'requirements.txt').read_text(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
''')
    add('code',f'''def worker(stage):
    args=['worker','--root',str(ROOT),'--run-id',RUN_ID,'--stage',stage,'--device',DEVICE]
    if MAX_NEW_EPOCHS is not None:args+=['--max-new-epochs',str(MAX_NEW_EPOCHS)]
    if CHECKPOINT:args+=['--checkpoint',str(CHECKPOINT)]
    launch="import sys,runpy;sys.path.insert(0,"+repr(str(ROOT))+");sys.argv=['surface_oof']+"+repr(args)+";runpy.run_module('training.weather_ai_surface.ai_mos_oof',run_name='__main__')"
    log=Path('/kaggle/working')/('surface_oof_'+stage+'.log')
    with log.open('w') as stream:
        p=subprocess.Popen([str(PYTHON),'-I','-u','-c',launch],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in p.stdout:print(line,end='');stream.write(line);stream.flush()
        code=p.wait()
    if code:raise RuntimeError('Stage stopped, exit '+str(code)+'. Keep logs/checkpoint; no completion claimed.')
worker('preflight')
''')
    for stage in ['fit','predict','seal','package']:add('code',f"worker('{stage}')\n")
    add('markdown','Download `weather_ai_surface_ai_mos_oof_results.zip` and its `.checksum.json`. If paused, download the printed checkpoint, reattach original input/checkpoint and resume the same RUN_ID. OOF acceptance precedes correction/probability experiments. No operational approval.\n')
    Path(path).write_text(json.dumps(dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3')),cells=cells),indent=2),encoding='utf-8')


class Data:
    def __init__(self,root):
        self.root=Path(root);self.states=np.load(self.root/'canonical/states.npy',mmap_mode='r',allow_pickle=False)
        self.qc=np.load(self.root/'canonical/qc.npy',mmap_mode='r',allow_pickle=False)
        self.hours=np.load(self.root/'canonical/valid_hour.npy',allow_pickle=False)
        self.folds=fold_indices(pd.read_parquet(self.root/'folds.parquet'),self.hours);self.norm=None

    def batch(self,ids,L,device,targets=True):
        import torch
        from training.weather_ai_phase3.model import contexts
        if L!=8:raise ValueError('Selected L8 only')
        # Cohort registries are sorted; SGD batches intentionally are not.
        # Preserve caller order and validate each history/label window exactly.
        check_windows(self.hours,self.qc,ids,require_ordered=False)
        ix=np.asarray(ids)[:,None]-np.arange(7,-1,-1)
        pa,fu=contexts(self.hours[ids],8)
        values=[np.array(self.states[ix],dtype=np.float32),pa,fu]
        if targets:values.append(np.array(self.states[np.asarray(ids)[:,None]+np.arange(1,61)],dtype=np.float32))
        if not all(np.isfinite(a).all() for a in values):raise ValueError('Nonfinite batch')
        return [torch.from_numpy(a).to(device) for a in values]

    def close(self):self.states._mmap.close();self.qc._mmap.close()


def train_fit(data,out,cfg,fold,role,seed,device,budget,fixed_epochs=None):
    require_kaggle(data.root)
    import torch
    from training.weather_ai_surface import experiment as e
    from training.weather_ai_surface.model import SurfaceTCN
    from training.weather_ai_phase3 import model as old
    directory=Path(out)/'fits'/f'{fold}_{role}_s{seed}';directory.mkdir(parents=True,exist_ok=True)
    receipt=directory/'receipt.json'
    if receipt.exists():
        saved=read(receipt)
        if sha(Path(out)/saved['weights'])!=saved['weights_sha256']:raise ValueError('Committed weights changed')
        return saved
    ids=data.folds[fold][role];norm,ix=scaler(data.states,ids);data.norm=norm
    write(directory/'scaler.json',norm);save(directory/'scaler_state_indices.npy',ix)
    torch.manual_seed(seed)
    if device.type=='cuda':torch.cuda.manual_seed_all(seed)
    net=SurfaceTCN(cfg['architecture'],norm['mean'],norm['scale']).to(device)
    opt=torch.optim.AdamW(net.parameters(),lr=cfg['learning_rate'],weight_decay=cfg['weight_decay'],foreach=False)
    commits=sorted(directory.glob('epochs/e[0-9][0-9][0-9][0-9]/commit.json'))
    best=1e30;best_epoch=0;bad=0;curves=[]
    for i,p in enumerate(commits,1):
        v=read(p)
        if v['epoch']!=i:raise ValueError('Noncontiguous epoch commits')
        for name,h in v['files'].items():
            if sha(p.parent/name)!=h:raise ValueError('Epoch checksum differs')
        curves.append(v['curve']);best=v['best'];best_epoch=v['best_epoch'];bad=v['bad']
    if commits:
        old.load_weights(net,commits[-1].parent/'weights.npz');e.optimizer_load(opt,commits[-1].parent)
    cap=fixed_epochs if fixed_epochs is not None else cfg['max_epochs']
    for epoch in range(len(commits)+1,cap+1):
        if fixed_epochs is None and bad>=cfg['patience']:break
        if budget['left'] is not None and budget['left']<=0 or time.time()>budget['deadline']-180:raise Pause('Committed epoch/session boundary')
        if shutil.disk_usage(data.root).free<2*2**30:raise Pause('Checkpoint disk reserve below2GiB')
        tick=time.perf_counter();torch.manual_seed(seed+epoch)
        if device.type=='cuda':torch.cuda.manual_seed_all(seed+epoch)
        order=np.random.default_rng(seed+epoch).permutation(ids);net.train();loss_sum=0
        for start in range(0,len(order),cfg['batch_origins']):
            x,pa,fu,y=data.batch(order[start:start+cfg['batch_origins']],8,device)
            opt.zero_grad(set_to_none=True);pred=net(x,pa,fu)
            loss=old.loss_value(pred,y,net.scale,'scaled_huber',[1]*7)
            if not torch.isfinite(loss):raise FloatingPointError('Nonfinite training loss')
            loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1,error_if_nonfinite=True);opt.step()
            loss_sum+=float(loss.detach().cpu())*len(x)
        val=None
        if fixed_epochs is None:
            val,_=e.score(net,data,data.folds[fold]['inner_tune'],cfg,device)
            if val<best-cfg['minimum_improvement']:best=val;best_epoch=epoch;bad=0
            else:bad+=1
        else:best_epoch=epoch
        curve=dict(epoch=epoch,train_scaled_huber=loss_sum/len(ids),tune_scaled_MAE=val,seconds=time.perf_counter()-tick)
        dest=directory/'epochs'/f'e{epoch:04d}';temp=dest.with_suffix('.partial')
        if temp.exists():temp.rename(temp.with_name(temp.name+'.failed_'+str(time.time_ns())))
        temp.mkdir(parents=True);old.save_weights(net,temp/'weights.npz');e.optimizer_save(opt,temp)
        write(temp/'commit.json',dict(epoch=epoch,curve=curve,best=best,best_epoch=best_epoch,bad=bad,
            files={p.name:sha(p) for p in temp.iterdir() if p.is_file()}));temp.rename(dest)
        curves.append(curve);pd.DataFrame(curves).to_csv(directory/'learning_curves.csv',index=False)
        if budget['left'] is not None:budget['left']-=1
        progress=f'{fold} {role} seed={seed} epoch={epoch}/{cap} train_huber={curve["train_scaled_huber"]:.6f}'
        if val is None:
            progress+=f' fixed_refit_epochs={cap}'
        else:
            progress+=f' tune_scaled_MAE={val:.6f} best_epoch={best_epoch} patience={bad}/{cfg["patience"]}'
        print(progress,flush=True)
    weights=directory/'epochs'/f'e{best_epoch:04d}'/'weights.npz'
    result=dict(fold=fold,role=role,seed=seed,best_epoch=best_epoch,fixed_epochs=fixed_epochs,
        weights=weights.relative_to(out).as_posix(),weights_sha256=sha(weights),scaler=norm,
        origin_hash=fingerprint(data.hours[ids]),max_label_hour=int(data.hours[ids].max()+360),
        scaler_sha256=sha(directory/'scaler.json'),architecture=cfg['architecture'])
    write(receipt,result);return result


class Pause(RuntimeError):pass


def checkpoint(out, root):
    write(out/'checkpoint_manifest.json',dict(input_sha256=sha(root/'input_manifest.json'),run_id=out.name,
        files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and p.name!='checkpoint_manifest.json' and '__pycache__' not in p.parts}))
    path=Path('/kaggle/working')/(out.name+'_checkpoint.zip');archive_tree(out,path)
    print('CHECKPOINT:',path,flush=True)


def worker(root,run_id,stage,device='cuda',max_new_epochs=None,resume=None):
    require_kaggle(root);root=Path(root)
    if not run_id.startswith(ID+'_') or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in run_id):raise ValueError('Run ID')
    if max_new_epochs is not None and max_new_epochs<1:raise ValueError('Positive epoch slice required')
    out=root/'runs'/run_id
    if resume and not out.exists():
        # Existing bounded extractor; checkpoint has data-only JSON/NPZ/NPY/CSV.
        spec=importlib.util.spec_from_file_location('checkpoint_transport',root/'kaggle/weather_ai/phase2/pipeline.py')
        transport=importlib.util.module_from_spec(spec);spec.loader.exec_module(transport)
        transport.extract_safe(Path(resume),out)
        cm=read(out/'checkpoint_manifest.json')
        if cm['input_sha256']!=sha(root/'input_manifest.json') or cm['run_id']!=run_id:raise ValueError('Checkpoint lineage differs')
        for name,h in cm['files'].items():
            if sha(out/name)!=h:raise ValueError('Checkpoint checksum differs')
    out.mkdir(parents=True,exist_ok=True)
    manifest=read(root/'input_manifest.json')
    for name,h in manifest['files'].items():
        if sha(root/name)!=h:raise ValueError('Input changed: '+name)
    lock=dict(input_sha256=sha(root/'input_manifest.json'),device=device,run_id=run_id)
    if (out/'run_lock.json').exists() and read(out/'run_lock.json')!=lock:raise ValueError('Run binding differs')
    write(out/'run_lock.json',lock)
    if (out/'experiment_manifest.json').exists():
        for name,h in read(out/'experiment_manifest.json')['files'].items():
            if sha(out/name)!=h:raise ValueError('Sealed output changed')
        if stage=='package':package(out)
        else:print('Sealed OOF already complete; verified/skipped:',stage)
        return
    cfg=read(root/'config.json');data=Data(root)
    try:
        import torch
        from training.weather_ai_surface import experiment as e
        from training.weather_ai_surface.model import SurfaceTCN
        from training.weather_ai_phase3 import model as old
        if torch.__version__.split('+')[0]!=cfg['torch_version']:raise ValueError('Torch pin differs')
        if device=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA unavailable; no silent fallback')
        dev=torch.device(device);torch.set_num_threads(cfg['threads']);torch.use_deterministic_algorithms(True)
        os.environ['CUBLAS_WORKSPACE_CONFIG']=':4096:8';torch.backends.cudnn.benchmark=False;torch.backends.cudnn.deterministic=True
        torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
        if stage=='preflight':
            import psutil
            required=sum(cfg['expected_origins'])*7560*24*3+2*2**30
            measured=dict(available_ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage('/kaggle/working').free,
                required_ram=8*2**30,required_free_disk=required,fit_cap=16,epoch_cap=480,actual_peak=None)
            write(out/'resource_preflight.json',measured);print(json.dumps(measured),flush=True)
            if measured['available_ram']<measured['required_ram'] or measured['free_disk']<required:raise RuntimeError('Post-install resource gate failed; no scope reduction')
            for roles in data.folds.values():
                for ids in roles.values():check_windows(data.hours,data.qc,ids,history=28)
            # Synthetic software tests only; no pytest test accesses weather fit.
            import subprocess
            test=subprocess.run([sys.executable,'-m','pytest','-q','tests/test_surface_ai_mos_oof.py'],cwd=root,capture_output=True,text=True)
            (out/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
            print(test.stdout,flush=True)
            if test.returncode:raise RuntimeError('Fixture tests failed')
            e_meta=dict(python=sys.version,OS=platform.platform(),device=device,torch=torch.__version__,
                device_name=torch.cuda.get_device_name(0) if dev.type=='cuda' else platform.processor(),cuda=torch.version.cuda,
                packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','torch','psutil','matplotlib']},
                seeds=list(SEEDS),available_at=None,command=sys.argv,at_utc=datetime.now(timezone.utc).isoformat())
            if (out/'environment.json').exists() and read(out/'environment.json')['packages']!=e_meta['packages']:raise ValueError('Resume package versions changed')
            if not (out/'environment.json').exists():write(out/'environment.json',e_meta)
            write(out/'environment_sessions'/f'{time.time_ns()}.json',e_meta)
            shutil.copyfile(root/'config.json',out/'config.json')
            runtime=Path(os.environ.get('WEATHER_AI_RUNTIME_DIR','/kaggle/working/unavailable'))
            for name in ['requirements_selected.txt','runtime_ready.json','dependency_install.log','dependency_check.log','dependency_imports.json.log','installation_report.json']:
                if (runtime/name).is_file():
                    to=out/'sources/runtime_setup'/name;to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(runtime/name,to)
            for name in SOURCE+['input_manifest.json','reuse_evidence.json','folds.parquet']:
                to=out/'sources'/name;to.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,to)
            write(out/'preflight_pass.json',lock)
        else:
            if not (out/'preflight_pass.json').exists() or read(out/'preflight_pass.json')!=lock:raise ValueError('Run preflight first')
            write(out/'RUN_INCOMPLETE.json',dict(stage=stage,status='INCOMPLETE'))
            if stage=='fit':
                budget=dict(left=max_new_epochs,deadline=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+21600)))
                for fold in cfg['folds']:
                    inner=train_fit(data,out,cfg,fold,'inner_fit',cfg['inner_seed'],dev,budget)
                    for seed in cfg['seeds']:train_fit(data,out,cfg,fold,'outer_refit',seed,dev,budget,inner['best_epoch'])
            elif stage=='predict':
                for fold,roles in data.folds.items():
                    ids=roles['outer_predict'];directory=out/'oof'/fold;directory.mkdir(parents=True,exist_ok=True)
                    if (directory/'receipt.json').exists():
                        for n,h in read(directory/'receipt.json')['files'].items():
                            if sha(directory/n)!=h:raise ValueError('OOF cache changed')
                        continue
                    save(directory/'origin_hour.npy',data.hours[ids]);streams=[]
                    for seed in cfg['seeds']:
                        rec=read(out/'fits'/f'{fold}_outer_refit_s{seed}'/'receipt.json');check_boundary([rec['max_label_hour']-360],data.hours[ids])
                        net=SurfaceTCN(cfg['architecture'],rec['scaler']['mean'],rec['scaler']['scale'])
                        old.load_weights(net,out/rec['weights'],rec['weights_sha256']);net.to(dev).eval()
                        path=directory/f'seed_{seed}.npy';values=np.lib.format.open_memmap(path.with_suffix('.partial'),mode='w+',dtype='float32',shape=(len(ids),*SHAPE))
                        with torch.inference_mode():
                            for k in range(0,len(ids),64):
                                if time.time()>float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+21600))-180:raise Pause('Prediction session boundary')
                                x,pa,fu=data.batch(ids[k:k+64],8,dev,targets=False);values[k:k+len(x)]=net(x,pa,fu).cpu().numpy().reshape(len(x),*SHAPE)
                        values.flush();values._mmap.close();path.with_suffix('.partial').replace(path);streams.append(path)
                    mean=np.lib.format.open_memmap(directory/'mean.npy',mode='w+',dtype='float32',shape=(len(ids),*SHAPE))
                    ref=np.lib.format.open_memmap(directory/'reference.npy',mode='w+',dtype='float64',shape=mean.shape)
                    maps=[np.load(p,mmap_mode='r',allow_pickle=False) for p in streams]
                    try:
                        for k in range(0,len(ids),64):
                            mean[k:k+64]=np.mean([a[k:k+64].astype(np.float64) for a in maps],axis=0).astype(np.float32)
                            ref[k:k+64]=data.states[ids[k:k+64,None]+np.arange(1,61)].reshape(-1,*SHAPE)
                    finally:
                        for a in maps:a._mmap.close()
                        mean.flush();ref.flush();mean._mmap.close();ref._mmap.close()
                    write(directory/'receipt.json',dict(fold=fold,model_family='Surface_L8_neighbor',ensemble_seeds=cfg['seeds'],
                        origin_hash=fingerprint(data.hours[ids]),files={p.name:sha(p) for p in directory.glob('*.npy')}))
            elif stage=='seal':
                registry=[]
                for fold in cfg['folds']:
                    for role,seeds in [('inner_fit',[cfg['inner_seed']]),('outer_refit',cfg['seeds'])]:
                        for seed in seeds:registry.append(read(out/'fits'/f'{fold}_{role}_s{seed}'/'receipt.json'))
                counts=[];hh=[]
                for fold in cfg['folds']:
                    p=out/'oof'/fold;receipt=read(p/'receipt.json')
                    for n,h in receipt['files'].items():
                        if sha(p/n)!=h:raise ValueError('Output checksum differs')
                    h=np.load(p/'origin_hour.npy',allow_pickle=False);hh.extend(h.tolist())
                    arrays=[np.load(p/n,mmap_mode='r',allow_pickle=False) for n in ['mean.npy','reference.npy']+[f'seed_{s}.npy' for s in cfg['seeds']]]
                    try:
                        for a in arrays:
                            if a.shape!=(len(h),*SHAPE) or not np.isfinite(a).all():raise ValueError('Output shape/finite')
                        for k in range(0,len(h),64):
                            if not np.array_equal(arrays[0][k:k+64],np.mean([a[k:k+64].astype(float) for a in arrays[2:]],axis=0).astype('float32')):raise ValueError('Seed mean differs')
                    finally:
                        for a in arrays:a._mmap.close()
                    counts.append(dict(fold=fold,origins=len(h),target_values=len(h)*7560,status='VERIFIED',model_version=ID+'/L8_neighbor',split='OOF',unit='origins'))
                pd.DataFrame(counts).to_csv(out/'processing_metrics.csv',index=False)
                pd.DataFrame(dict(origin_hour=hh,role=downstream_roles(hh))).to_csv(out/'downstream_roles.csv',index=False)
                write(out/'model_registry.json',dict(models=registry,model_family='Surface_L8_neighbor',source_model_version=ID))
                # Independent saved-weight fixture, first/last origins per fold, all seeds.
                for fold in cfg['folds']:
                    ids=data.folds[fold]['outer_predict'][[0,-1]]
                    for seed in cfg['seeds']:
                        rec=read(out/'fits'/f'{fold}_outer_refit_s{seed}'/'receipt.json');net=SurfaceTCN(cfg['architecture'],rec['scaler']['mean'],rec['scaler']['scale'])
                        old.load_weights(net,out/rec['weights'],rec['weights_sha256']);net.to(dev).eval()
                        with torch.inference_mode():
                            x,pa,fu=data.batch(ids,8,dev,targets=False);expected=net(x,pa,fu).cpu().numpy().reshape(2,*SHAPE)
                        original=np.load(out/'oof'/fold/f'seed_{seed}.npy',mmap_mode='r',allow_pickle=False)
                        try:
                            scale=np.asarray(rec['scaler']['scale'])[None,None,:,None]
                            if not np.allclose(expected/scale,original[[0,-1]]/scale,atol=1e-4,rtol=1e-4):raise ValueError('Saved-weight fixture failed')
                        finally:original._mmap.close()
                        save(out/'fixtures'/f'{fold}_s{seed}.npy',expected)
                render_coverage(out)
                (out/'methods_report.md').write_text('Prefix-only selected L8_neighbor cross-fitting. One inner seed selects epochs;3seed refits use full safe prefix and unique train-X scaler. No old/final weights, correction fitting or forecast skill evaluation. Original final validation influenced architecture choice: exposed retrospective research.\n',encoding='utf-8')
                (out/'results_report.md').write_text('VERIFIED: Surface-specific OOF generated; counts, weights/scalers, seed/mean/reference/keys and reload fixtures retained. NOT_AVAILABLE: correction gains, probabilistic scores, independent holdout, operational availability. GO structural acceptance; NO-GO AI-MOS/probability fitting until acceptance, NO-GO operations.\n',encoding='utf-8')
                write(out/'completion.json',dict(status='SURFACE_OOF_GENERATED_PENDING_ACCEPTANCE',origins=len(hh),fits=len(registry),AI_MOS_fitted=False,probabilistic_fitted=False,operational=False))
                (out/'RUN_INCOMPLETE.json').unlink(missing_ok=True)
                write(out/'experiment_manifest.json',dict(status='SURFACE_OOF_GENERATED_PENDING_ACCEPTANCE',input_sha256=sha(root/'input_manifest.json'),
                    files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file() and '__pycache__' not in p.parts}))
            elif stage=='package':raise ValueError('Seal first; incomplete results cannot be packaged')
    except Pause as exc:
        write(out/'pause.json',dict(reason=str(exc),stage=stage));checkpoint(out,root);raise
    except BaseException:
        write(out/'failures'/f'{time.time_ns()}.json',dict(stage=stage,traceback=traceback.format_exc()));raise
    finally:data.close()


def render_coverage(out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    df=pd.read_csv(out/'processing_metrics.csv');(out/'figures').mkdir(exist_ok=True)
    fig,ax=plt.subplots(figsize=(10,4));ax.bar(df.fold,df.origins)
    ax.set(title=f'{ID} | OOF coverage | model L8_neighbor replicas',xlabel='Chronological outer fold (UTC year)',ylabel='Forecast origins (all18grid/60leads/7targets)')
    fig.text(.5,.02,'Data coverage only; no forecasting skill or independent-sample claim.',ha='center');fig.tight_layout(rect=(0,.06,1,1))
    fig.savefig(out/'figures/coverage.png',dpi=300);plt.close(fig)
    pd.DataFrame([dict(figure='figures/coverage.png',source='processing_metrics.csv',source_sha256=sha(out/'processing_metrics.csv'),split='OOF',model_version=ID,unit='origins',caption='Prefix-safe eligible generated origins; correlated target values are not independent observations.')]).to_csv(out/'figure_index.csv',index=False)


def package(out):
    archive=Path('/kaggle/working/weather_ai_surface_ai_mos_oof_results.zip');archive_tree(out,archive)
    print(json.dumps(dict(path=str(archive),bytes=archive.stat().st_size,sha256=sha(archive))),flush=True)


def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--root',type=Path,default=Path.cwd());p.add_argument('--destination',type=Path,required=True)
    p=sub.add_parser('worker');p.add_argument('--root',type=Path,required=True);p.add_argument('--run-id',required=True)
    p.add_argument('--stage',choices=['preflight','fit','predict','seal','package'],required=True);p.add_argument('--device',default='cuda')
    p.add_argument('--max-new-epochs',type=int);p.add_argument('--checkpoint',type=Path)
    a=parser.parse_args()
    if a.command=='prepare':print(json.dumps(prepare(a.root,a.destination),indent=2))
    else:
        try:worker(a.root,a.run_id,a.stage,a.device,a.max_new_epochs,a.checkpoint)
        except Pause as exc:print('PAUSED:',exc,flush=True);sys.exit(75)


if __name__=='__main__':main()

"""Chronological point correction. All fitted statistics/ML require Kaggle.

Pure identity/features/application helpers support local software tests. No final
base model training, external forecast input, soil, downloads or live deployment.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import os
import time

import numpy as np
import pandas as pd

CHANNELS = ['2t','2d','10u','10v','tp','ssr','str']
UNITS = ['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h']
BASES = ['B2_OOF','TCN_mean']
GROUPS = {'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60)}
RAW_ARMS = ['M0','M1_mean','M1_median','M2','M3_l1','M3_l2']
ARMS = RAW_ARMS + ['M4_'+x for x in RAW_ARMS]
LAT = np.repeat([14.75,14.5,14.25,14.,13.75,13.5],3)
LON = np.tile([108.75,109.,109.25],6)


class Pause(RuntimeError):pass


def execution_budget(root,cfg):
    import shutil
    if time.time()>=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+3600)):
        raise Pause('Session time boundary; resume full registered scope')
    if shutil.disk_usage(root).free<cfg['resource']['checkpoint_reserve_gib']*1024**3:
        raise Pause('Checkpoint disk reserve boundary')


def require_kaggle(root):
    if not (Path('/kaggle/input').is_dir() and Path('/kaggle/working').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE')):
        raise RuntimeError('Correction fitting/evaluation/render require Kaggle; local preparation only')
    if not Path(root).resolve().is_relative_to(Path('/kaggle/working').resolve()):
        raise RuntimeError('Worker root must be inside /kaggle/working')


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for b in iter(lambda:stream.read(4*1024**2),b''):h.update(b)
    return h.hexdigest()


def fingerprint(values):
    return hashlib.sha256(np.asarray(values,dtype='<i8').tobytes()).hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.partial')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8');tmp.replace(path)


def csv(path,values,columns=None):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    frame=values if isinstance(values,pd.DataFrame) else pd.DataFrame(values,columns=columns)
    frame.to_csv(path,index=False,float_format='%.15g');return frame


@contextmanager
def mapped(path):
    a=np.load(path,mmap_mode='r',allow_pickle=False)
    try:yield a
    finally:a._mmap.close()


def save_array(path,a):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.partial')
    with tmp.open('wb') as f:np.save(f,a,allow_pickle=False)
    tmp.replace(path)


def role_hours(frame,cfg):
    a=frame[frame.role=='outer_predict'].copy()
    if a.duplicated('origin_hour').any():raise ValueError('Duplicate OOF origin')
    result={}
    for role,years in cfg['roles'].items():
        hours=np.sort(a[a.fold.isin([f'OOF_{x}' for x in years])].origin_hour.to_numpy(dtype=np.int64))
        if len(hours)!=cfg['origins'][role] or len(set(hours))!=len(hours):raise ValueError('Chronological role count')
        result[role]=hours
    for x,y in [('fit','selection'),('selection','audit')]:
        # Labels are (valid-6h, valid] for accumulation, instantaneous otherwise.
        if int(result[x].max())+360>=int(result[y].min()):raise ValueError('Overlapping labels or missing embargo')
    return result


def cases(hours,budget,seed):
    hours=np.asarray(hours,dtype=np.int64)
    if len(np.unique(hours))!=len(hours) or not len(hours):raise ValueError('Invalid sampling universe')
    total=len(hours)*1080;n=min(int(budget),total)
    keys=np.sort(np.random.default_rng(seed).choice(total,n,replace=False))
    keys=keys.astype(np.int64)
    return pd.DataFrame(dict(case_id=keys,origin_hour=hours[keys//1080],lead_step=keys//18%60+1,grid=keys%18,
        inclusion_probability=np.full(n,n/total,dtype=np.float64),population_rows=np.full(n,total,dtype=np.int64)))


def case_keys(hours):
    h=np.asarray(hours,dtype=np.int64)
    return pd.DataFrame(dict(origin_hour=np.repeat(h,1080),lead_step=np.tile(np.repeat(np.arange(1,61),18),len(h)),grid=np.tile(np.arange(18),len(h)*60)))


def grouping(hours):
    """One origin/lead identity per group, before repeated grids/targets."""
    h=np.asarray(hours,dtype=np.int64);valid=h[:,None]+np.arange(1,61)*6
    dt=pd.to_datetime(valid.ravel()*3600,unit='s',utc=True)
    lead=np.tile(np.repeat(np.arange(4),[4,8,16,32]),len(h))
    quarter=(dt.month.to_numpy()-1)//3+1;hour=dt.hour.to_numpy()
    return lead,quarter,hour


def support(hours,minimum_origins=120,minimum_days=60):
    if not len(hours) or len(np.unique(hours))!=len(hours):raise ValueError('Support requires distinct origin identities')
    lead,q,hour=grouping(hours);oh=np.repeat(np.asarray(hours,dtype=np.int64),60)
    f=pd.DataFrame(dict(lead_group=lead,quarter=q,valid_hour=hour,origin=oh,day=oh//24))
    result=[]
    for level,keys in [('leaf',['lead_group','quarter','valid_hour']),('hour',['lead_group','valid_hour']),('lead',['lead_group']),('target',[])]:
        groups=f.groupby(keys) if len(keys)>1 else f.groupby(keys[0]) if keys else [((),f)]
        for k,g in groups:
            k=k if isinstance(k,tuple) else (k,)
            result.append(dict(level=level,key=':'.join(map(str,k)),distinct_origins=g.origin.nunique(),origin_days=g.day.nunique(),
                origin_lead_pairs=len(g),eligible=g.origin.nunique()>=minimum_origins and g.day.nunique()>=minimum_days))
    return pd.DataFrame(result)


def project(values):
    p=np.asarray(values).copy()
    if p.ndim!=4 or p.shape[2:]!=(7,18) or not np.isfinite(p).all():raise ValueError('Projection contract')
    p[:,:,1]=np.minimum(p[:,:,1],p[:,:,0]);p[:,:,4]=np.maximum(p[:,:,4],0);p[:,:,5]=np.maximum(p[:,:,5],0)
    return p


def names(L=28):
    return ['own_base_forecast']+[f'{c}_lag_{i*6}h' for i in range(L) for c in CHANNELS]+[
        f'{c}_{s}_trailing{L}' for s in ['mean','min','max','std'] for c in CHANNELS]+[
        'latitude','longitude','lead_hours','log1p_lead_hours']+[
        f'{when}_{period}_{fn}' for when in ['origin','valid'] for period in ['year','day'] for fn in ['sin','cos']]


def features(states,hours,frame,base_values,L=28):
    required={'origin_hour','lead_step','grid'}
    if not required.issubset(frame.columns) or set(frame.columns)-required-{'case_id','inclusion_probability','population_rows'}:
        raise ValueError('Unexpected feature key/observed future column')
    oh=frame.origin_hour.to_numpy(dtype=np.int64);lead=frame.lead_step.to_numpy(dtype=np.int64);grid=frame.grid.to_numpy(dtype=np.int64)
    if not np.isin(lead,np.arange(1,61)).all() or not np.isin(grid,np.arange(18)).all():raise ValueError('Feature identity bounds')
    ids=pd.Index(hours).get_indexer(oh);ix=ids[:,None]-np.arange(L)
    if np.any(ix<0) or not np.array_equal(hours[ix],oh[:,None]-np.arange(L)*6):raise ValueError('History gap or future feature')
    history=states[ix,:,grid[:,None]]
    pieces=[np.asarray(base_values).reshape(-1,1),history.reshape(len(frame),-1)]
    pieces += [getattr(history,s)(axis=1) for s in ['mean','min','max','std']]
    pieces += [np.c_[LAT[grid],LON[grid],lead*6,np.log1p(lead*6)]]
    for h in [oh,oh+lead*6]:
        t=pd.to_datetime(h*3600,unit='s',utc=True)
        year=2*np.pi*((t.dayofyear.to_numpy()-1)+t.hour.to_numpy()/24)/np.where(t.is_leap_year,366,365)
        day=2*np.pi*t.hour.to_numpy()/24;pieces += [np.c_[np.sin(year),np.cos(year),np.sin(day),np.cos(day)]]
    x=np.concatenate(pieces,axis=1).astype(np.float32)
    if x.shape!=(len(frame),len(names(L))) or not np.isfinite(x).all():raise ValueError('Feature schema/finite')
    return x


class Data:
    def __init__(self,root,cfg):
        self.root=Path(root);self.cfg=cfg;self.hours=np.load(self.root/'inputs/canonical/valid_hour.npy',allow_pickle=False)
        self.states=np.load(self.root/'inputs/canonical/states.npy',mmap_mode='r',allow_pickle=False)
        self.flat=self.states.reshape(len(self.hours),7,18)
        self.qc=np.load(self.root/'inputs/canonical/qc.npy',mmap_mode='r',allow_pickle=False)
        self.folds=pd.read_parquet(self.root/'inputs/fold_origin_indices.parquet');self.roles=role_hours(self.folds,cfg)

    def indices(self,h):
        ix=pd.Index(self.hours).get_indexer(np.asarray(h,dtype=np.int64))
        if (ix<0).any():raise ValueError('Canonical timestamp missing')
        return ix

    def check_windows(self,h):
        for j in range(0,len(h),16):
            a=np.asarray(h[j:j+16]);ix=self.indices(a)[:,None]+np.arange(-27,61)
            if ix.min()<0 or ix.max()>=len(self.hours) or not np.array_equal(self.hours[ix],a[:,None]+np.arange(-27,61)*6):raise ValueError('Window gap/bounds')
            if np.any(self.qc[ix]) or not np.isfinite(self.states[ix]).all():raise ValueError('Window mask/nonfinite')

    def labels(self,h,role):
        if role not in self.roles or not np.isin(h,self.roles[role]).all():raise ValueError('Wrong label role')
        ix=self.indices(h)[:,None]+np.arange(1,61)
        if np.any(self.qc[ix]):raise ValueError('Masked labels')
        return np.asarray(self.flat[ix],dtype=np.float64)

    def base(self,base,h):
        if base not in BASES:raise ValueError('Seed stream or external forecast prohibited')
        h=np.asarray(h,dtype=np.int64);result=np.empty((len(h),60,7,18),dtype=np.float32)
        found=np.zeros(len(h),bool)
        for year in [2020,2021,2022,2023]:
            fold=f'OOF_{year}';oh=self.folds[(self.folds.fold==fold)&(self.folds.role=='outer_predict')].origin_hour.to_numpy(dtype=np.int64)
            pos=pd.Index(oh).get_indexer(h);mask=pos>=0
            with mapped(self.root/f'inputs/base/{fold}/{base}.npy') as a:
                if a.shape!=(len(oh),60,7,18):raise ValueError('Base shape')
                result[mask]=a[pos[mask]]
            if np.any(found&mask):raise ValueError('Duplicate base identity')
            found |= mask
        if not found.all() or not np.isfinite(result).all():raise ValueError('Missing base identity')
        return result

    def close(self):
        del self.flat;self.states._mmap.close();self.qc._mmap.close()


def fit_simple(data,out,cfg,base):
    require_kaggle(data.root)
    h=data.roles['fit'];data.check_windows(h)
    r=data.labels(h,'fit')-data.base(base,h)
    if not np.isfinite(r).all():raise ValueError('Nonfinite residual')
    values=dict(M1_mean=r.mean(axis=(0,1,3)).tolist(),M1_median=np.median(r,axis=(0,1,3)).tolist())
    s=support(h,cfg['m2']['minimum_origins'],cfg['m2']['minimum_origin_days'])
    lg,q,hr=grouping(h);rf=r.transpose(0,1,3,2).reshape(-1,18,7)
    groups={}
    for row in s.itertuples():
        k=tuple(map(int,row.key.split(':'))) if row.key else ()
        mask=(lg==k[0])&(q==k[1])&(hr==k[2]) if row.level=='leaf' else (lg==k[0])&(hr==k[1]) if row.level=='hour' else lg==k[0] if row.level=='lead' else np.ones(len(lg),bool)
        groups[row.level+'|'+row.key]=dict(mean=rf[mask].mean(axis=(0,1)).tolist(),days=int(row.origin_days),origins=int(row.distinct_origins),eligible=bool(row.eligible))
    values['M2']=groups;values['fit_origin_hash']=fingerprint(h);values['residual_sign']='reference-forecast'
    values['fit_max_label_hour']=int(h.max()+360);values['base']=base;values['shrinkage_days']=cfg['m2']['shrinkage_days']
    csv(Path(out)/f'models/{base}/m2_support.csv',s)
    values['support_sha256']=sha(Path(out)/f'models/{base}/m2_support.csv')
    write(Path(out)/f'models/{base}/simple.json',values)
    return values


def conditional_offsets(model,hours):
    lg,q,hr=grouping(hours);result=np.empty((len(lg),7),dtype=np.float64);groups=model['M2'];tau=model['shrinkage_days']
    for lead in range(4):
        for quarter in range(1,5):
            for hour in [0,6,12,18]:
                value=np.zeros(7)
                keys=['target|','lead|'+str(lead),'hour|'+f'{lead}:{hour}','leaf|'+f'{lead}:{quarter}:{hour}']
                for key in keys:
                    node=groups.get(key)
                    if node and node['eligible']:
                        mean=np.asarray(node['mean']);weight=1. if key=='target|' else node['days']/(node['days']+tau)
                        value=weight*mean+(1-weight)*value
                result[(lg==lead)&(q==quarter)&(hr==hour)]=value
    return result.reshape(len(hours),60,7,1)


def apply_simple(values,model,hours,arm):
    if arm=='M0':return np.asarray(values).copy()
    if arm in ['M1_mean','M1_median']:return np.asarray(values,dtype=float)+np.asarray(model[arm])[None,None,:,None]
    if arm=='M2':return np.asarray(values,dtype=float)+conditional_offsets(model,hours)
    raise ValueError('Unknown simple arm')


def fit_climatology(data,out,cfg):
    require_kaggle(data.root);rows=[]
    for year in [2020,2021,2022,2023]:
        cutoff=int(pd.Timestamp(f'{year}-01-01',tz='UTC').timestamp()//3600)
        prefix=np.flatnonzero(data.hours<cutoff)
        valid=~np.any(data.qc[prefix].reshape(len(prefix),-1),axis=1)&np.isfinite(data.flat[prefix]).all(axis=(1,2))
        ids=prefix[valid];t=pd.to_datetime(data.hours[ids]*3600,unit='s',utc=True)
        if not len(ids):raise ValueError('No prefix climatology states')
        means=np.empty((12,4,7,18),dtype=np.float32)
        for month in range(1,13):
            for j,hour in enumerate([0,6,12,18]):
                mask=(t.month==month)&(t.hour==hour);fallback='month/hour'
                if mask.sum()<cfg['climatology']['minimum_states']:mask=t.hour==hour;fallback='hour'
                if mask.sum()<cfg['climatology']['minimum_states']:mask=np.ones(len(ids),bool);fallback='grid'
                if not np.any(mask):raise ValueError('No climatology fallback support')
                means[month-1,j]=data.flat[ids[mask]].mean(axis=0,dtype=np.float64)
                rows.append(dict(fold=year,month=month,hour=hour,unique_states=int(mask.sum()),prefix_max_hour=int(data.hours[ids[mask]].max()),cutoff_hour=cutoff,fallback=fallback))
        save_array(Path(out)/f'models/climatology/{year}.npy',means)
    csv(Path(out)/'models/climatology/support.csv',rows)


def baseline(data,out,hours,kind):
    if kind=='DailyPersistence':
        ix=data.indices(hours)[:,None]+np.arange(60)%4-3
        if not np.array_equal(data.hours[ix],np.asarray(hours)[:,None]+(np.arange(60)%4-3)*6):raise ValueError('Persistence gap')
        return np.asarray(data.flat[ix],dtype=np.float32)
    if kind!='Climatology':raise ValueError('Unknown comparator')
    result=np.empty((len(hours),60,7,18),dtype=np.float32)
    years=pd.to_datetime(np.asarray(hours)*3600,unit='s',utc=True).year
    for year in sorted(set(years)):
        mask=years==year;valid=np.asarray(hours)[mask,None]+np.arange(1,61)*6
        t=pd.to_datetime(valid.ravel()*3600,unit='s',utc=True)
        a=np.load(Path(out)/f'models/climatology/{year}.npy',allow_pickle=False)
        result[mask]=a[t.month-1,t.hour//6].reshape(mask.sum(),60,7,18)
    return result


def lookup_sample(data,base,role,frame):
    h=data.roles[role]
    if not np.isin(frame.origin_hour,h).all():raise ValueError('Sample role contamination')
    pos=pd.Index(h).get_indexer(frame.origin_hour);lead=frame.lead_step.to_numpy()-1;grid=frame.grid.to_numpy()
    a=data.base(base,h);y=data.labels(h,role)
    return a[pos,lead,:,grid],y[pos,lead,:,grid]


def train_head(data,out,cfg,base,objective,target,fitcases,tunecases):
    require_kaggle(data.root)
    import lightgbm as lgb
    directory=Path(out)/f'models/{base}/M3_{objective[-2:]}/{target}';directory.mkdir(parents=True,exist_ok=True)
    c=CHANNELS.index(target);pf,yf=lookup_sample(data,base,'fit',fitcases);pv,yv=lookup_sample(data,base,'selection',tunecases)
    xf=features(data.flat,data.hours,fitcases,pf[:,c],cfg['history']);xv=features(data.flat,data.hours,tunecases,pv[:,c],cfg['history'])
    history={};t=time.monotonic()
    params=dict(cfg['m3']['params'],objective=objective,seed=cfg['seed'],feature_fraction_seed=cfg['seed'],bagging_seed=cfg['seed'],data_random_seed=cfg['seed'])
    model=lgb.train(params,lgb.Dataset(xf,label=yf[:,c]-pf[:,c],feature_name=names(cfg['history'])),num_boost_round=cfg['m3']['max_rounds'],
        valid_sets=[lgb.Dataset(xf,label=yf[:,c]-pf[:,c]),lgb.Dataset(xv,label=yv[:,c]-pv[:,c])],valid_names=['fit','selection'],
        callbacks=[lgb.record_evaluation(history),lgb.early_stopping(cfg['m3']['early_stopping'],verbose=False)])
    model.save_model(str(directory/'model.partial'),num_iteration=model.best_iteration);(directory/'model.partial').replace(directory/'model.txt')
    csv(directory/'learning_curve.csv',[dict(dataset=s,metric=metric,iteration=j+1,value=float(v),unit=UNITS[c],base=base,target=target,objective=objective)
        for s,h in history.items() for metric,values in h.items() for j,v in enumerate(values)])
    write(directory/'receipt.json',dict(base=base,target=target,objective=objective,params=params,best_iteration=model.best_iteration,
        fit_origin_hash=fingerprint(data.roles['fit']),fit_sample_hash=fingerprint(fitcases.case_id),selection_sample_hash=fingerprint(tunecases.case_id),
        fit_max_label_hour=int(data.roles['fit'].max()+360),selection_min_origin_hour=int(data.roles['selection'].min()),
        audit_access=False,model_sha256=sha(directory/'model.txt'),features=names(cfg['history']),feature_scaler='NONE: tree native features',
        target_scale='NONE: residual native units',fit_seconds=time.monotonic()-t,learning_curve_sha256=sha(directory/'learning_curve.csv')))


def predict_m3(data,out,cfg,base,hours,arm,values):
    import lightgbm as lgb
    f=case_keys(hours);result=np.asarray(values,dtype=np.float64).copy()
    for c,target in enumerate(CHANNELS):
        directory=Path(out)/f'models/{base}/{arm}/{target}';receipt=read(directory/'receipt.json')
        if receipt['model_sha256']!=sha(directory/'model.txt') or receipt['features']!=names(cfg['history']):raise ValueError('Residual model contract')
        model=lgb.Booster(model_file=str(directory/'model.txt'));flat=values[:,:,c].reshape(-1);correction=np.empty(len(f))
        for j in range(0,len(f),cfg['resource']['row_feature_chunk']):
            b=f.iloc[j:j+cfg['resource']['row_feature_chunk']]
            correction[j:j+len(b)]=model.predict(features(data.flat,data.hours,b,flat[j:j+len(b)],cfg['history']),num_threads=cfg['resource']['threads'])
        result[:,:,c]+=correction.reshape(len(hours),60,18)
    return result


def generate(data,out,cfg,role,arms):
    require_kaggle(data.root)
    if role=='audit' and not (Path(out)/'selection_lock.json').exists():raise ValueError('Audit before selection lock')
    h=data.roles[role];folder=Path(out)/'predictions'/role;folder.mkdir(parents=True,exist_ok=True)
    for base in BASES:
        model=read(Path(out)/f'models/{base}/simple.json')
        for arm in arms:
            destination=folder/f'{base}__{arm}.npy'
            committed=Path(out)/f'prediction_receipts/{role}/{base}__{arm}.json'
            if destination.exists():
                if not committed.exists() or read(committed)['sha256']!=sha(destination):raise ValueError('Uncommitted/corrupt resumed prediction')
                continue
            tmp=destination.with_suffix('.partial');a=np.lib.format.open_memmap(tmp,mode='w+',dtype='float32',shape=(len(h),60,7,18))
            try:
                for j in range(0,len(h),cfg['resource']['origin_chunk']):
                    execution_budget(data.root,cfg)
                    oh=h[j:j+cfg['resource']['origin_chunk']];values=data.base(base,oh);parent=arm.removeprefix('M4_')
                    if arm.startswith('M4_'):
                        with mapped(folder/f'{base}__{parent}.npy') as raw:pred=project(raw[j:j+len(oh)])
                    elif parent.startswith('M3'):pred=predict_m3(data,out,cfg,base,oh,parent,values)
                    else:pred=apply_simple(values,model,oh,parent)
                    if not np.isfinite(pred).all():raise ValueError('Nonfinite prediction')
                    a[j:j+len(oh)]=pred
                a.flush()
            finally:a._mmap.close()
            write(committed,dict(sha256=sha(tmp),base=base,arm=arm,role=role,origins=fingerprint(h),shape=[len(h),60,7,18]))
            tmp.replace(destination)
    for name in ['DailyPersistence','Climatology']:
        destination=folder/(name+'.npy')
        if not destination.exists():save_array(destination,baseline(data,out,h,name))
    # Label and identity payload stored exactly once per role, shared across arms.
    if not (folder/'reference.npy').exists():save_array(folder/'reference.npy',data.labels(h,role))
    if not (folder/'origin_hour.npy').exists():save_array(folder/'origin_hour.npy',h)


def smoke(data,out,cfg):
    require_kaggle(data.root)
    # Isolated smoke statistics never become full learned artifacts.
    h=data.roles['fit'];before=fingerprint(h);data.check_windows(h[:2])
    for base in BASES:
        v=data.base(base,h[:2])
        residual=data.labels(h[:2],'fit')-v
        model=dict(M1_mean=residual.mean(axis=(0,1,3)).tolist(),M1_median=np.median(residual,axis=(0,1,3)).tolist(),
            M2={'target|':dict(mean=residual.mean(axis=(0,1,3)).tolist(),days=1,origins=2,eligible=False)},shrinkage_days=60)
        for arm in ['M0','M1_mean','M1_median','M2']:
            a=apply_simple(v,model,h[:2],arm)
            if a.shape!=(2,60,7,18) or not np.isfinite(a).all():raise ValueError('Simple application smoke')
        if not np.array_equal(project(v)[:,:,6],v[:,:,6]):raise ValueError('Signed STR projection changed')
    if fingerprint(h)!=before:raise ValueError('Smoke mutated cohort')
    write(Path(out)/'smoke.json',dict(status='PASS',fit_origin_hash=before,scope='Two-origin smoke statistics only; never reused for full fits; sparse M2 identity fallback; no skill claim'))

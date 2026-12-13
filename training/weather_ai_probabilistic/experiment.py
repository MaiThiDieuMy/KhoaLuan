"""Phase6B historical-state rainfall research. Full work is Kaggle-only.

Pure mathematical/feature functions support bounded synthetic local tests.
No Torch, production release, weather acquisition or external-service dependency.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time

import numpy as np
import pandas as pd
from scipy.optimize import isotonic_regression, minimize
from scipy.special import expit

CHANNELS=['2t','2d','10u','10v','tp','ssr','str']
EVENTS=['gt0','ge0.1','ge1','ge5','ge10']
HEADS=EVENTS+['mean_positive','q0.1','q0.5','q0.9']
ROLES=['base_fit','base_tune','calibration_fit','calibration_selection','policy_selection','outer_evaluation']
METHODS=['raw','platt','isotonic']
LAT=np.repeat([14.75,14.5,14.25,14.,13.75,13.5],3)
LON=np.tile([108.75,109.,109.25],6)
GROUPS={'6_24h':(0,4),'day2_3':(4,12),'day4_7':(12,28),'day8_15':(28,60)}


class Pause(RuntimeError): pass


def stamp(): return datetime.now(timezone.utc).isoformat()
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for x in iter(lambda:f.read(8*1024**2),b''): h.update(x)
    return h.hexdigest()
def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,record):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(record,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8');tmp.replace(path)
def csv(path,rows,columns=None):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(rows,columns=columns).to_csv(path,index=False,float_format='%.15g',lineterminator='\n')
def save(path,a):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.partial')
    with tmp.open('wb') as f: np.save(f,a,allow_pickle=False)
    tmp.replace(path)
@contextmanager
def mapped(path):
    a=np.load(path,mmap_mode='r',allow_pickle=False)
    try: yield a
    finally: a._mmap.close()
def seed(cfg,*key): return (cfg['future_seed']+int(hashlib.sha256('|'.join(map(str,key)).encode()).hexdigest()[:16],16))%(2**31)
def identity(hours):
    a=np.asarray(hours)
    if a.ndim!=1 or a.dtype.kind not in 'iu' or not len(a) or int(a.max())>np.iinfo(np.int64).max:
        raise ValueError('Integer UTC origin vector required')
    a=a.astype('<i8')
    if np.any(a%6) or np.any(np.diff(a)<=0): raise ValueError('Duplicate/off-clock/unsorted origins')
    return hashlib.sha256(a.tobytes()).hexdigest()
def require_kaggle(root):
    if not (os.environ.get('KAGGLE_KERNEL_RUN_TYPE') and Path('/kaggle/input').is_dir() and Path(root).resolve().is_relative_to(Path('/kaggle/working'))):
        raise RuntimeError('Scientific execution is Kaggle-only; local is packaging and synthetic fixtures')
def deadline():
    if time.time()>=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+3600))-120:
        raise Pause('Session deadline: checkpoint same input/RUN_ID; scope unchanged')


def names(L):
    return ([f'{v}_lag_{k*6}h' for k in range(L) for v in CHANNELS]+
            [f'{v}_{s}_past_{L}' for s in ['mean','min','max','std'] for v in CHANNELS]+
            ['latitude','longitude','lead_hours','log1p_lead_hours']+
            [f'{t}_{c}_{f}' for t in ['origin','valid'] for c in ['year','day'] for f in ['sin','cos']])


def features(states,hours,oi,lead,grid,L):
    if L not in [4,28] or any(np.asarray(a).dtype.kind not in 'iu' for a in [oi,lead,grid]):raise ValueError('Registered history and integer keys required')
    oi,lead,grid=[np.asarray(a,dtype=np.int64) for a in [oi,lead,grid]]
    if not (oi.shape==lead.shape==grid.shape) or oi.ndim!=1 or np.any(oi<L-1) or np.any((lead<1)|(lead>60)) or np.any((grid<0)|(grid>=18)):
        raise ValueError('Feature identity bounds')
    ix=oi[:,None]-np.arange(L)
    if not np.array_equal(hours[ix],hours[oi,None]-np.arange(L)*6): raise ValueError('History gap')
    x=states[ix,:,grid[:,None]]
    if not np.isfinite(x).all(): raise ValueError('Nonfinite history')
    pieces=[x.reshape(len(oi),-1)]+[fn(x,axis=1) for fn in [np.mean,np.min,np.max,np.std]]
    pieces.append(np.c_[LAT[grid],LON[grid],lead*6,np.log1p(lead*6)])
    for h in [hours[oi],hours[oi]+lead*6]:
        t=pd.to_datetime(h,unit='h',utc=True)
        a=2*np.pi*((t.dayofyear.to_numpy()-1)+t.hour.to_numpy()/24)/np.where(t.is_leap_year,366,365)
        d=2*np.pi*t.hour.to_numpy()/24
        pieces.append(np.c_[np.sin(a),np.cos(a),np.sin(d),np.cos(d)])
    result=np.concatenate(pieces,axis=1).astype(np.float32)
    if result.shape!=(len(oi),len(names(L))) or not np.isfinite(result).all(): raise ValueError('Feature shape/finite')
    return result


def event(y,key): return np.asarray(y)>0 if key=='gt0' else np.asarray(y)>=float(key[2:])
def support(y,hours,key):
    p=event(y,key);hours=np.broadcast_to(hours,np.shape(p))
    return dict(positive_cases=int(p.sum()),negative_cases=int((~p).sum()),
                positive_origin_days=int(len(np.unique(hours[p]//24))),negative_origin_days=int(len(np.unique(hours[~p]//24))))
def eligible(record,rules): return all(record.get(k,0)>=v for k,v in rules.items() if k!='unique_probabilities')


def pava(values):
    """Equal-weight decreasing isotonic projection on the last (small) event axis."""
    a=np.asarray(values,dtype=np.float64)
    if not np.isfinite(a).all() or np.any((a<0)|(a>1)): raise ValueError('Invalid probability input')
    # Vectorized min-max characterization of decreasing isotonic regression.
    n=a.shape[-1];cum=np.concatenate([np.zeros(a.shape[:-1]+(1,)),a.cumsum(axis=-1)],axis=-1)
    out=np.empty_like(a)
    for i in range(n):
        upper=[]
        for start in range(i+1):
            upper.append(np.maximum.reduce([(cum[...,end+1]-cum[...,start])/(end-start+1) for end in range(i,n)]))
        out[...,i]=np.minimum.reduce(upper)
    return out.astype(np.float32)


def zie(pi,mu,y=None,alpha=None,thresholds=None):
    pi,mu=np.broadcast_arrays(np.asarray(pi,dtype=np.float64),np.asarray(mu,dtype=np.float64))
    if not np.isfinite(pi).all() or not np.isfinite(mu).all() or np.any((pi<0)|(pi>1)) or np.any(mu<=0): raise ValueError('Invalid full-CDF parameters')
    if y is not None:
        y=np.asarray(y,dtype=np.float64)
        if not np.isfinite(y).all() or np.any(y<0): raise ValueError('Invalid rain reference')
        with np.errstate(over='ignore',under='ignore'):
            score=y+mu*(2*pi*np.expm1(-y/mu)+.5*pi*pi)
        if not np.isfinite(score).all() or np.any(score < -1e-10): raise ValueError('CRPS numerical failure')
        return np.maximum(score,0.)
    if alpha is not None:
        a=np.asarray(alpha,dtype=float)
        if np.any((a<=0)|(a>=1)): raise ValueError('Quantile alpha')
        pp=pi[...,None];mm=mu[...,None]
        with np.errstate(divide='ignore',invalid='ignore'):
            return np.where(a<=1-pp,0.,-mm*(np.log1p(-a)-np.log(pp)))
    q=np.asarray(thresholds,dtype=float)
    if np.any(q<=0): raise ValueError('Positive exceedance thresholds required; Y>0 is separate')
    return pi[...,None]*np.exp(-q/mu[...,None])


def calibrator(p,y,h,v,cfg,method):
    p=np.asarray(p,float).ravel();y=np.asarray(y,bool).ravel();h=np.asarray(h).ravel();v=np.asarray(v).ravel()
    if not (len(p)==len(y)==len(h)==len(v)) or not np.isfinite(p).all() or np.any((p<0)|(p>1)): raise ValueError('Calibration inputs')
    counts=dict(positive_cases=int(y.sum()),negative_cases=int((~y).sum()),
                positive_origin_days=len(np.unique(h[y]//24)),negative_origin_days=len(np.unique(h[~y]//24)),
                positive_valid_days=len(np.unique(v[y]//24)),negative_valid_days=len(np.unique(v[~y]//24)),unique_probabilities=len(np.unique(p)))
    record=dict(method=method,counts=counts,status='FALLBACK',type='identity',fit_attempted=False)
    if not eligible(counts,cfg['calibration_support'][method]): return dict(record,reason='insufficient_cases_or_days')
    if counts['unique_probabilities']<2: return dict(record,reason='constant_probability')
    if p[y].min()>=p[~y].max() or p[y].max()<=p[~y].min(): return dict(record,reason='complete_or_quasi_score_separation')
    if method=='isotonic':
        if counts['unique_probabilities']<cfg['calibration_support'][method]['unique_probabilities']:
            return dict(record,reason='insufficient_unique_probabilities')
        order=np.argsort(p,kind='stable');x,first,n=np.unique(p[order],return_index=True,return_counts=True)
        means=np.add.reduceat(y[order].astype(float),first)/n
        fitted=isotonic_regression(means,weights=n).x
        keep=np.r_[True,np.diff(fitted)!=0] | np.r_[np.diff(fitted)!=0,True]
        return dict(record,status='FITTED',type='isotonic',fit_attempted=True,x=x[keep].tolist(),y=fitted[keep].tolist(),reason=None)
    z=np.log(np.clip(p,1e-7,1-1e-7)/np.clip(1-p,1e-7,1-1e-7));yy=y.astype(float)
    def objective(ab):
        a,b=ab;t=a*z+b;r=expit(t)-yy
        return float(np.mean(np.logaddexp(0,t)-yy*t)),np.array([np.mean(r*z),np.mean(r)])
    fitted=minimize(objective,[1.,0.],jac=True,bounds=[(1e-8,None),(None,None)],method='L-BFGS-B')
    if not fitted.success or not np.isfinite(fitted.x).all(): return dict(record,reason='optimizer_nonconvergence',fit_attempted=True)
    return dict(record,status='FITTED',type='platt',fit_attempted=True,slope=float(fitted.x[0]),intercept=float(fitted.x[1]),reason=None)


def transform(p,record):
    if record['type']=='identity': return np.asarray(p,dtype=float)
    if record['type']=='fallback_platt': return transform(p,record['fallback_record'])
    if record['type']=='isotonic': return np.interp(p,record['x'],record['y'])
    if record['type']!='platt' or record['slope']<=0: raise ValueError('Unknown/invalid calibrator')
    p=np.clip(p,1e-7,1-1e-7)
    return expit(record['slope']*np.log(p/(1-p))+record['intercept'])


def loss(pred,y,head):
    p=np.asarray(pred,float);y=np.asarray(y,float)
    if not len(y) or not np.isfinite(p).all(): raise ValueError('Missing/nonfinite selection loss')
    if head in EVENTS:
        p=np.clip(p,1e-15,1-1e-15);return float(np.mean(-y*np.log(p)-(1-y)*np.log1p(-p)))
    if head=='mean_positive':
        if np.any(p<=0) or np.any(y<=0): raise ValueError('Positive conditional-mean semantics')
        return float(np.mean(y/p+np.log(p)))
    a=float(head[1:]);return float(np.mean((a-(y<p))*(y-p)))


def choose(records):
    good=[r for r in records if r['score'] is not None and np.isfinite(r['score'])]
    if not good: return min(records,key=lambda r:r['L'])
    best=min(r['score'] for r in good)
    return min([r for r in good if r['score']<=best+1e-12],key=lambda r:(r['L'],r['best_iteration']))


class Data:
    def __init__(self,root):
        self.root=Path(root);self.stack=ExitStack()
        self.model_cache={}
        try:self._open()
        except Exception:
            self.stack.close();raise
    def _open(self):
        self.hours=self.stack.enter_context(mapped(self.root/'inputs/canonical/valid_hour.npy'))
        self.states=self.stack.enter_context(mapped(self.root/'inputs/canonical/states.npy'))
        self.flat=self.states.reshape(len(self.states),7,18)
        self.qc=self.stack.enter_context(mapped(self.root/'inputs/canonical/qc.npy'))
        self.roles=pd.read_parquet(self.root/'inputs/fold_origin_indices.parquet')
        self.registry=pd.read_csv(self.root/'inputs/fold_registry.csv')
        schema=read(self.root/'inputs/canonical/schema.json')
        if schema['channels']!=CHANNELS or schema['units']!=['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h'] or schema['timestep_hours']!=6 or schema['shape'][1:]!=[7,6,3] or not np.array_equal(np.repeat(schema['latitude'],3),LAT) or not np.array_equal(np.tile(schema['longitude'],6),LON): raise ValueError('Canonical physical/grid contract')
        if self.hours.dtype!=np.int64 or self.states.dtype!=np.float64 or self.qc.dtype!=np.uint8 or self.qc.shape!=self.states.shape or list(self.states.shape)!=schema['shape'] or self.roles.duplicated(['fold','role','origin_hour']).any():raise ValueError('Canonical dtype/shape or duplicate role')
        for fold,f in self.registry.groupby('fold'):
            previous=None
            for role in ROLES:
                row=f[f.role==role].iloc[0];part=self.part(fold,role);h=part.origin_hour.to_numpy(np.int64)
                if identity(h)!=row.origin_sha256 or len(h)!=row.origins: raise ValueError('Role identity')
                if not np.array_equal(self.hours[part.origin_index.to_numpy(np.int64)],h):raise ValueError('Origin index/time alignment')
                if previous is not None and previous>=h[0]: raise ValueError('Purged labels overlap')
                previous=int(h[-1]+360)
                self.validate(part.origin_index.to_numpy())
    def part(self,fold,role):
        if role not in ROLES: raise ValueError('Unregistered role')
        return self.roles[(self.roles.fold==fold)&(self.roles.role==role)].sort_values('origin_hour')
    def validate(self,oi):
        for j in range(0,len(oi),32):
            ix=np.asarray(oi[j:j+32])[:,None]+np.arange(-27,61)
            if ix.min()<0 or ix.max()>=len(self.hours) or not np.array_equal(self.hours[ix],self.hours[np.asarray(oi[j:j+32]),None]+np.arange(-27,61)*6) or np.any(self.qc[ix]) or not np.isfinite(self.flat[ix]).all(): raise ValueError('Incomplete required windows')
    def rain(self,fold,role):
        oi=self.part(fold,role).origin_index.to_numpy(np.int64)
        y=np.asarray(self.flat[oi[:,None]+np.arange(1,61),4,:])
        if not np.isfinite(y).all() or np.any(y<0): raise ValueError('Invalid rain reference')
        return y
    def keys(self,fold,role,ids):
        p=self.part(fold,role);ids=np.asarray(ids,dtype=np.int64)
        if np.any((ids<0)|(ids>=len(p)*1080)): raise ValueError('Case IDs out of role')
        return p.origin_index.to_numpy()[ids//1080],(ids//18)%60+1,ids%18
    def x(self,fold,role,ids,L): return features(self.flat,self.hours,*self.keys(fold,role,ids),L)
    def samples(self,fold,role,head,L,cfg):
        if role not in ['base_fit','base_tune']: raise ValueError('Only base roles can supply fit/tune samples')
        y=self.rain(fold,role).reshape(-1)
        pool=np.flatnonzero(y>0) if head=='mean_positive' else np.arange(len(y),dtype=np.int64)
        budget=cfg['sample_fit_cases'] if role=='base_fit' else cfg['sample_tune_cases']
        ids=np.sort(np.random.default_rng(seed(cfg,fold,head,L,role)).choice(pool,min(len(pool),budget),replace=False))
        oi,lead,g=self.keys(fold,role,ids);h=self.hours[oi];yy=y[ids]
        target=event(yy,head).astype(float) if head in EVENTS else yy
        sup=support(yy,h,head if head in EVENTS else 'gt0')
        return ids,target,sup
    def close(self): self.model_cache.clear();self.stack.close()
    def __enter__(self): return self
    def __exit__(self,*a): self.close()


class Empirical:
    """Complete prefix-only empirical distributions; no three-quantile approximation."""
    def __init__(self,data,fold,cfg):
        self.data=data;self.fold=fold;self.cfg=cfg;self.cache={}
        self.indices=pd.read_parquet(data.root/f'inputs/p0_prefix_{fold}.parquet').state_index.to_numpy(np.int64)
        expected=np.unique((data.part(fold,'base_fit').origin_index.to_numpy()[:,None]+np.arange(1,61)).ravel())
        if not np.array_equal(self.indices,expected) or data.hours[self.indices].max()>=data.part(fold,'base_tune').origin_hour.min(): raise ValueError('P0 prefix identity/future labels')
        self.time=pd.to_datetime(data.hours[self.indices],unit='h',utc=True)
    def values(self,month,utc,grid,positive=False):
        key=(month,utc,grid,positive)
        if key not in self.cache:
            mask=(self.time.month==month)&(self.time.hour==utc)
            if mask.sum()<self.cfg['p0_min_unique_states']: mask=self.time.hour==utc
            if mask.sum()<self.cfg['p0_min_unique_states']: mask=np.ones(len(self.indices),bool)
            v=np.asarray(self.data.flat[self.indices[mask],4,grid],dtype=float)
            if positive: v=v[v>0]
            if not len(v) or not np.isfinite(v).all(): raise ValueError('No prefix support for fallback')
            self.cache[key]=np.sort(v)
        return self.cache[key]
    def case(self,fold,role,ids,head):
        oi,lead,g=self.data.keys(fold,role,ids);t=pd.to_datetime(self.data.hours[oi]+lead*6,unit='h',utc=True)
        out=np.empty(len(ids),dtype=float)
        codes=t.month.to_numpy()*1000+t.hour.to_numpy()*20+g
        for code in np.unique(codes):
            mask=codes==code;i=np.flatnonzero(mask)[0];v=self.values(int(t.month[i]),int(t.hour[i]),int(g[i]),head=='mean_positive')
            if head in EVENTS: out[mask]=np.mean(event(v,head))
            elif head=='mean_positive': out[mask]=v.mean()
            elif head.startswith('q'): out[mask]=np.quantile(v,float(head[1:]),method='inverted_cdf')
            else: out[mask]=v.mean()
        return out
    @staticmethod
    def crps(v,y):
        v=np.sort(np.asarray(v,float));y=np.asarray(y,float)
        n=len(v)
        if not n or np.any(v<0) or not np.isfinite(v).all(): raise ValueError('Invalid full empirical CDF')
        cum=np.r_[0.,np.cumsum(v)];k=np.searchsorted(v,y,side='right')
        half_pair=np.sum((2*np.arange(1,n+1)-n-1)*v)/n**2
        return ((2*k-n)*y+cum[-1]-2*cum[k])/n-half_pair
    def score(self,fold,role,ids,y):
        oi,lead,g=self.data.keys(fold,role,ids);t=pd.to_datetime(self.data.hours[oi]+lead*6,unit='h',utc=True)
        out=np.empty(len(ids));codes=t.month.to_numpy()*1000+t.hour.to_numpy()*20+g
        for code in np.unique(codes):
            mask=codes==code;i=np.flatnonzero(mask)[0]
            out[mask]=self.crps(self.values(int(t.month[i]),int(t.hour[i]),int(g[i])),np.asarray(y)[mask])
        return out


def trial_path(out,fold,head,L): return Path(out)/f'models/{fold}/{head}/L{L}'


def parameters(cfg,fold,head,L):
    params={**cfg['future_lightgbm']};params.pop('max_rounds');params.pop('early_stopping_rounds')
    params.update(seed=seed(cfg,fold,head,L,'fit'),feature_fraction_seed=seed(cfg,fold,head,L,'fit'),verbosity=-1,metric='None',objective='binary' if head in EVENTS else 'gamma' if head=='mean_positive' else 'quantile')
    if head.startswith('q'):params['alpha']=float(head[1:])
    return params


def train_trials(root,out,cfg,max_new_fits=None):
    require_kaggle(root)
    import lightgbm as lgb
    committed=0
    with Data(root) as d:
        for fold in cfg['outer_years']:
            p0=Empirical(d,fold,cfg)
            for head in HEADS:
                records=[]
                for L in cfg['history_candidates']:
                    deadline();folder=trial_path(out,fold,head,L);receipt=folder/'receipt.json'
                    if receipt.exists():
                        rec=read(receipt)
                        if rec['input_manifest_sha256']!=sha(Path(root)/'dataset_upload_manifest.json'): raise ValueError('Trial input differs')
                        for n,h in rec['artifacts'].items():
                            if sha(folder/n)!=h: raise ValueError('Committed trial changed')
                        records.append(rec);continue
                    if max_new_fits is not None and committed>=max_new_fits: raise Pause('Fit slice complete; resume same input and RUN_ID')
                    folder.mkdir(parents=True,exist_ok=True);started=time.perf_counter()
                    write(Path(out)/'active_trial.json',dict(status='RUNNING',fold=fold,head=head,L=L,at_utc=stamp()))
                    fits,yfit,sfit=d.samples(fold,'base_fit',head,L,cfg);tunes,ytune,stune=d.samples(fold,'base_tune',head,L,cfg)
                    save(folder/'fit_case_ids.npy',fits);save(folder/'tune_case_ids.npy',tunes)
                    fallback=None
                    if head in EVENTS and not all(eligible(s,cfg['base_support']) for s in [sfit,stune]): fallback='sampled_fit_or_tune_class_or_day_support'
                    if head=='mean_positive' and any(s['positive_cases']<100 or s['positive_origin_days']<30 for s in [sfit,stune]): fallback='sampled_positive_fit_or_tune_support'
                    if not len(tunes): fallback='no_tuning_cases'
                    curves={};best=0
                    params=parameters(cfg,fold,head,L)
                    if fallback:
                        pred=p0.case(fold,'base_tune',tunes,head) if len(tunes) else np.array([])
                    else:
                        x=d.x(fold,'base_fit',fits,L);xt=d.x(fold,'base_tune',tunes,L)
                        train=lgb.Dataset(x,label=yfit,feature_name=names(L));tune=lgb.Dataset(xt,label=ytune,reference=train,feature_name=names(L))
                        model=lgb.train(params,train,num_boost_round=cfg['future_lightgbm']['max_rounds'],valid_sets=[train,tune],valid_names=['train','tune'],
                            feval=lambda p,ds:('selection_loss',loss(p,ds.get_label(),head),False),
                            callbacks=[lgb.early_stopping(20,verbose=False),lgb.record_evaluation(curves),lgb.log_evaluation(40)])
                        best=int(model.best_iteration);model.save_model(str(folder/'model.txt'),num_iteration=best)
                        pred=model.predict(xt,num_iteration=best,num_threads=4)
                        del x,xt,train,tune,model
                    score=loss(pred,ytune,head) if len(ytune) else None
                    curve_rows=[dict(iteration=i+1,role=r,loss_name='selection_loss',value=float(v)) for r,m in curves.items() for i,v in enumerate(m['selection_loss'])]
                    csv(folder/'learning_curve.csv',curve_rows,columns=['iteration','role','loss_name','value'])
                    save(folder/'tune_reference.npy',ytune);save(folder/'tune_prediction.npy',pred)
                    rec=dict(fold=fold,head=head,L=L,status='FALLBACK' if fallback else 'SUCCESS',fallback_reason=fallback,score=score,best_iteration=best,
                             feature_names=names(L),params=params,fit_support=sfit,tune_support=stune,seconds=time.perf_counter()-started,
                             input_manifest_sha256=sha(Path(root)/'dataset_upload_manifest.json'),at_utc=stamp(),normalization='none; physical inputs/labels',
                             fit_origin_sha256=identity(d.part(fold,'base_fit').origin_hour.to_numpy()),tune_origin_sha256=identity(d.part(fold,'base_tune').origin_hour.to_numpy()),
                             train_max_label=int(d.part(fold,'base_fit').origin_hour.max()+360),selection_max_label=int(d.part(fold,'base_tune').origin_hour.max()+360))
                    rec['artifacts']={p.name:sha(p) for p in folder.iterdir() if p.is_file() and p.name!='receipt.json'}
                    write(receipt,rec);records.append(rec);committed+=int(not fallback)
                    write(Path(out)/'active_trial.json',dict(status='COMMITTED',fold=fold,head=head,L=L,receipt_sha256=sha(receipt)))
                    print(f'{fold} {head} L{L}: {rec["status"]}, tune loss={score}',flush=True)
                winner=choose(records)
                write(Path(out)/f'models/{fold}/selected_{head}.json',dict(fold=fold,head=head,L=winner['L'],receipt_sha256=sha(trial_path(out,fold,head,winner['L'])/'receipt.json'),role='base_tune',outer_used=False))


def selected_predict(d,p0,out,fold,role,ids):
    import lightgbm as lgb
    result=np.empty((len(ids),9),dtype=np.float32)
    for j,head in enumerate(HEADS):
        sel=read(Path(out)/f'models/{fold}/selected_{head}.json');folder=trial_path(out,fold,head,sel['L']);rec=read(folder/'receipt.json')
        if sha(folder/'receipt.json')!=sel['receipt_sha256']: raise ValueError('Selected trial changed')
        if rec['status']=='FALLBACK': result[:,j]=p0.case(fold,role,ids,head)
        else:
            key=(fold,head,sel['L'])
            if key not in d.model_cache: d.model_cache[key]=lgb.Booster(model_file=str(folder/'model.txt'))
            model=d.model_cache[key]
            if model.feature_name()!=names(sel['L']) or model.num_trees()>240: raise ValueError('Weight feature/round schema')
            result[:,j]=model.predict(d.x(fold,role,ids,sel['L']),num_threads=4)
    if not np.isfinite(result).all() or np.any((result[:,:5]<0)|(result[:,:5]>1)) or np.any(result[:,5]<=0): raise ValueError('Invalid head output')
    return result


def generate_raw(root,out,cfg,outer=False):
    require_kaggle(root)
    with Data(root) as d:
        for fold in cfg['outer_years']:
            p0=Empirical(d,fold,cfg)
            if outer and not (Path(out)/f'locks/{fold}/policy.json').exists(): raise ValueError('Policy lock required before outer prediction')
            roles=['outer_evaluation'] if outer else ROLES[2:5]
            for role in roles:
                folder=Path(out)/f'predictions/{fold}/{role}';receipt=folder/'raw_receipt.json'
                if receipt.exists():
                    for n,h in read(receipt)['files'].items():
                        if sha(folder/n)!=h: raise ValueError('Raw partition checksum')
                    continue
                folder.mkdir(parents=True,exist_ok=True);part=d.part(fold,role);n=len(part)
                path=folder/'raw.partial';a=np.lib.format.open_memmap(path,mode='w+',dtype=np.float32,shape=(n,60,18,9))
                try:
                    for j in range(0,n,8):
                        deadline();ids=np.arange(j*1080,min(n,j+8)*1080,dtype=np.int64)
                        a[j:min(n,j+8)]=selected_predict(d,p0,out,fold,role,ids).reshape(-1,60,18,9);a.flush()
                finally: a._mmap.close()
                reference=d.rain(fold,role)
                path.replace(folder/'raw.npy');save(folder/'origin_hour.npy',part.origin_hour.to_numpy(np.int64));save(folder/'reference.npy',reference)
                save(folder/'valid_mask.npy',np.ones(reference.shape,dtype=bool))
                for name,heads,dtype in [('P0_probability',EVENTS,np.float32),('P0_amount',['amount'],np.float32),('P0_quantiles',['q0.1','q0.5','q0.9'],np.float32),('P0_CRPS',['crps'],np.float64)]:
                    arr=np.lib.format.open_memmap(folder/(name+'.partial'),mode='w+',dtype=dtype,shape=(n,60,18,len(heads)))
                    try:
                        for j in range(0,n,16):
                            deadline();ids=np.arange(j*1080,min(n,j+16)*1080,dtype=np.int64)
                            for k,head in enumerate(heads):
                                values=p0.score(fold,role,ids,reference[j:min(n,j+16)].reshape(-1)) if head=='crps' else p0.case(fold,role,ids,head)
                                arr[j:min(n,j+16),:,:,k]=values.reshape(-1,60,18)
                            arr.flush()
                    finally: arr._mmap.close()
                    (folder/(name+'.partial')).replace(folder/(name+'.npy'))
                if outer:
                    for base in ['B2_OOF','TCN_mean']: shutil_copy(Path(root)/f'inputs/baselines/{fold}/{base}.npy',folder/(base+'.npy'))
                    oi=part.origin_index.to_numpy();daily=d.flat[oi[:,None]+(np.arange(60)%4-3),4,:].astype(np.float32);save(folder/'DailyPersistence.npy',daily)
                write(receipt,dict(origin_sha256=identity(part.origin_hour.to_numpy()),unit='mm/6h',interval='(valid-6h,valid]',axis='origin,lead1..60,grid0..17,head',head_names=HEADS,
                                  files={p.name:sha(p) for p in folder.glob('*.npy')},at_utc=stamp(),source='canonical final ERA5; available_at NOT_AVAILABLE'))
            # Full empirical values remain in sealed inputs; store support identities/counts.
            catalog=[]
            for month in range(1,13):
                for utc in [0,6,12,18]:
                    mask=(p0.time.month==month)&(p0.time.hour==utc);level='month/hour/grid'
                    if mask.sum()<cfg['p0_min_unique_states']:mask=p0.time.hour==utc;level='hour/grid'
                    if mask.sum()<cfg['p0_min_unique_states']:mask=np.ones(len(p0.indices),bool);level='grid'
                    ix=p0.indices[mask]
                    for grid in range(18):
                        values=d.flat[ix,4,grid]
                        catalog.append(dict(fold=fold,month=month,valid_utc_hour=utc,grid=grid,fallback_level=level,unique_state_times=len(ix),positive_values=int((values>0).sum()),zero_values=int((values==0).sum()),trace_values=int(((values>0)&(values<.1)).sum()),state_index_sha256=hashlib.sha256(ix.astype('<i8').tobytes()).hexdigest(),values_sha256=hashlib.sha256(np.asarray(values,dtype='<f8').tobytes()).hexdigest(),support='Complete canonical values retained in sealed input ZIP'))
            csv(Path(out)/f'sources/P0_support_{fold}.csv',catalog)


def shutil_copy(src,dst):
    import shutil
    shutil.copyfile(src,dst)


def select_calibration(root,out,cfg):
    require_kaggle(root)
    for fold in cfg['outer_years']:
        lock=Path(out)/f'locks/{fold}/calibration.json'
        if lock.exists(): continue
        folder=Path(out)/f'predictions/{fold}/calibration_fit'
        with mapped(folder/'raw.npy') as raw,mapped(folder/'reference.npy') as y,mapped(folder/'origin_hour.npy') as oh:
            h=np.broadcast_to(oh[:,None,None],y.shape).reshape(-1);v=np.broadcast_to(oh[:,None,None]+np.arange(1,61)[None,:,None]*6,y.shape).reshape(-1)
            bank={m:[] for m in METHODS}
            for i,key in enumerate(EVENTS):
                deadline();p=raw[...,i].reshape(-1);label=event(y,key).reshape(-1)
                bank['raw'].append(dict(type='identity',status='REGISTERED_UNCALIBRATED',fit_attempted=False))
                pl=calibrator(p,label,h,v,cfg,'platt');iso=calibrator(p,label,h,v,cfg,'isotonic')
                if iso['status']=='FALLBACK' and pl['status']=='FITTED': iso.update(type='fallback_platt',fallback_record=pl)
                bank['platt'].append(pl);bank['isotonic'].append(iso)
        folder=Path(out)/f'predictions/{fold}/calibration_selection'
        with mapped(folder/'raw.npy') as raw,mapped(folder/'reference.npy') as y,mapped(folder/'P0_probability.npy') as p0:
            trials=[]
            for m in METHODS:
                sums=np.zeros(5);denom=np.zeros(5);count=0
                for j in range(0,len(y),16):
                    r=np.stack([transform(raw[j:j+16,...,i],bank[m][i]) for i in range(5)],axis=-1).astype(np.float32)
                    four=pava(r[...,1:]);r[...,1:]=four
                    labels=np.stack([event(y[j:j+16],key) for key in EVENTS],axis=-1)
                    sums+=((r.astype(np.float64)-labels)**2).sum(axis=(0,1,2));denom+=((p0[j:j+16].astype(np.float64)-labels)**2).sum(axis=(0,1,2));count+=labels[...,0].size
                ratios=np.divide(sums,denom,out=np.full(5,np.nan),where=denom>0)
                trials.append(dict(method=m,BS=(sums/count).tolist(),P0_BS=(denom/count).tolist(),threshold_score=float(ratios[1:].mean()) if np.isfinite(ratios[1:]).all() else None,positive_score=float(ratios[0]) if np.isfinite(ratios[0]) else None,N=count))
            chosen=[]
            for key in ['threshold_score','positive_score']:
                good=[r for r in trials if r[key] is not None]
                if len(good)!=3: chosen.append('raw');continue
                best=min(r[key] for r in good);chosen.append(next(r['method'] for r in trials if r[key]<=best+1e-12))
        write(lock,dict(fold=fold,threshold_method=chosen[0],positive_method=chosen[1],bank=bank,trials=trials,selection_role='calibration_selection',fit_role='calibration_fit',outer_used=False,at_utc=stamp(),coherence='PAVA four thresholds primary; Y>0 selected separately. Joint5 arm is diagnostic only.'))


def bank_outputs(raw,lock):
    banks={m:np.stack([transform(raw[...,i],lock['bank'][m][i]) for i in range(5)],axis=-1).astype(np.float32) for m in METHODS}
    four={m:pava(v[...,1:]) for m,v in banks.items()}
    pi=banks[lock['positive_method']][...,0]
    selected=four[lock['threshold_method']]
    joint=pava(np.concatenate([pi[...,None],selected],axis=-1))
    return banks,four,pi,selected,joint


def contingency(d,y):
    d=np.asarray(d,bool);y=np.asarray(y,bool)
    return np.array([np.sum(d&y),np.sum(~d&y),np.sum(d&~y),np.sum(~d&~y)],dtype=np.int64)
def event_scores(counts):
    h,m,f,c=map(float,counts);n=h+m+f+c;random=(h+m)*(h+f)/n if n else np.nan
    return dict(POD=h/(h+m) if h+m else None,FAR=f/(h+f) if h+f else None,CSI=h/(h+m+f) if h+m+f else None,ETS=(h-random)/(h+m+f-random) if h+m+f-random else None)
def decisions(prob,cutoffs,nested=False):
    d=np.asarray(prob)>=np.asarray(cutoffs)
    return np.maximum.accumulate(d[...,::-1],axis=-1)[...,::-1] if nested else d


def select_policy(root,out,cfg):
    require_kaggle(root)
    for fold in cfg['outer_years']:
        lockpath=Path(out)/f'locks/{fold}/policy.json'
        if lockpath.exists(): continue
        lock=read(Path(out)/f'locks/{fold}/calibration.json');folder=Path(out)/f'predictions/{fold}/policy_selection'
        trials=[];cut=[];costcuts={str(c):[] for c in cfg['policy_cost_ratios']}
        with mapped(folder/'raw.npy') as raw,mapped(folder/'reference.npy') as y,mapped(folder/'origin_hour.npy') as oh:
            # Four globally selected event heads; no outer label or score access.
            counts=np.zeros((4,len(cfg['probability_cutoffs']),4),dtype=np.int64)
            support_records=[]
            for i,key in enumerate(EVENTS[1:]):
                label=event(y,key);h=np.broadcast_to(oh[:,None,None],y.shape);v=h+np.arange(1,61)[None,:,None]*6
                sr=support(y,h,key);sr.update(positive_valid_days=len(np.unique(v[label]//24)),negative_valid_days=len(np.unique(v[~label]//24)))
                support_records.append(sr)
            for j in range(0,len(y),16):
                deadline();_,_,_,p,_=bank_outputs(raw[j:j+16],lock)
                for i,key in enumerate(EVENTS[1:]):
                    label=event(y[j:j+16],key)
                    for k,c in enumerate(cfg['probability_cutoffs']): counts[i,k]+=contingency(p[...,i]>=c,label)
            for i,key in enumerate(EVENTS[1:]):
                valid=eligible(support_records[i],cfg['calibration_support']['platt']);rows=[]
                for c,ct in zip(cfg['probability_cutoffs'],counts[i]):
                    es=event_scores(ct);row=dict(event=key,cutoff=c,hits=int(ct[0]),misses=int(ct[1]),false_alarms=int(ct[2]),correct_negatives=int(ct[3]),**es)
                    rows.append(row);trials.append(row)
                ranked=[r for r in rows if r['CSI'] is not None]
                winner=min(ranked,key=lambda r:(-r['CSI'],r['false_alarms'],-r['cutoff'])) if valid and ranked else None
                cut.append(winner['cutoff'] if winner else .5)
                for ratio in cfg['policy_cost_ratios']:
                    best=min(rows,key=lambda r:((r['hits']+r['false_alarms'])/ratio+r['misses'],-r['cutoff']))
                    costcuts[str(ratio)].append(best['cutoff'] if valid else .5)
        write(lockpath,dict(fold=fold,cutoffs=cut,cost_cutoffs=costcuts,support=support_records,trials=trials,calibration_lock_sha256=sha(Path(out)/f'locks/{fold}/calibration.json'),role='policy_selection',outer_used=False,at_utc=stamp(),utility='Hypothetical L=1; L/C ratios, not agricultural costs'))


def finalize_predictions(root,out,cfg):
    require_kaggle(root)
    for fold in cfg['outer_years']:
        lock=read(Path(out)/f'locks/{fold}/calibration.json')
        for role in ROLES[2:]:
            folder=Path(out)/f'predictions/{fold}/{role}';receipt=folder/'derived_receipt.json'
            if receipt.exists():
                for n,h in read(receipt)['files'].items():
                    if sha(folder/n)!=h: raise ValueError('Derived partition changed')
                continue
            with mapped(folder/'raw.npy') as raw:
                shape=raw.shape[:-1];arrays={}
                specs={**{f'cal_{m}':5 for m in ['platt','isotonic']},**{f'four_{m}':4 for m in METHODS},'selected_pi':1,'selected_joint_diagnostic':5,'quantiles_adjusted':3,'P3_mean':1}
                try:
                    for name,c in specs.items(): arrays[name]=np.lib.format.open_memmap(folder/(name+'.partial'),mode='w+',dtype=np.float32,shape=shape+(c,))
                    for j in range(0,len(raw),8):
                        deadline();r=raw[j:j+8];bank,four,pi,selected,joint=bank_outputs(r,lock)
                        for m in ['platt','isotonic']: arrays['cal_'+m][j:j+8]=bank[m]
                        for m in METHODS: arrays['four_'+m][j:j+8]=four[m]
                        arrays['selected_pi'][j:j+8,...,0]=pi;arrays['selected_joint_diagnostic'][j:j+8]=joint
                        arrays['quantiles_adjusted'][j:j+8]=np.maximum(np.sort(r[...,6:9],axis=-1),0)
                        arrays['P3_mean'][j:j+8,...,0]=pi*r[...,5]
                    for a in arrays.values(): a.flush()
                finally:
                    for a in arrays.values(): a._mmap.close()
                for name in specs: (folder/(name+'.partial')).replace(folder/(name+'.npy'))
            write(receipt,dict(files={name+'.npy':sha(folder/(name+'.npy')) for name in specs},calibration_lock_sha256=sha(Path(out)/f'locks/{fold}/calibration.json'),joint5='Secondary coherence arm, never bank selection or primary winner',full_cdf='pi selected separately + positive mu in raw[...,5]; fixed exponential shape1',at_utc=stamp()))


def fixtures(root,out,cfg):
    require_kaggle(root)
    with Data(root) as d:
        for fold in cfg['outer_years']:
            p=d.part(fold,'outer_evaluation');ids=np.r_[np.arange(1080),np.arange((len(p)-1)*1080,len(p)*1080)].astype(np.int64)
            p0=Empirical(d,fold,cfg);raw=selected_predict(d,p0,out,fold,'outer_evaluation',ids)
            lock=read(Path(out)/f'locks/{fold}/calibration.json');_,_,pi,primary,joint=bank_outputs(raw,lock)
            y=d.rain(fold,'outer_evaluation').reshape(-1)[ids]
            folder=Path(out)/f'fixtures/{fold}';folder.mkdir(parents=True,exist_ok=True)
            np.savez(folder/'reload.npz',case_ids=ids,raw=raw,pi=pi,primary=primary,joint=joint,reference=y,crps=zie(pi,raw[:,5],y=y),quantiles=zie(pi,raw[:,5],alpha=[.1,.5,.9]))
            write(folder/'contract.json',dict(fold=fold,origin_policy='First and last exact outer origin; all60leads/18grid',values=int(raw.size),relative_tolerance=2e-5,absolute_tolerance=1e-6,status='SAVED_WEIGHT_FIXTURE_NOT_OPERATIONAL',file_sha256=sha(folder/'reload.npz')))


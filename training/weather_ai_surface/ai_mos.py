"""Surface L8-specific chronological correction; real fitting/evaluation is Kaggle-only.

Analytic offset/ridge, no base-model fitting and no NWP predictors. JSON weights
are portable; all old Phase5 weights remain bound to their own model families.
"""
from pathlib import Path
from contextlib import contextmanager
import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import time

import numpy as np
import pandas as pd

from training.weather_ai_correction import experiment as e
from training.weather_ai_correction import evaluation as v

ID = 'surface_l8_ai_mos_v1_20261124'
ROLES = ['mos_fit','mos_selection','probability_fit','excluded_embargo','probability_selection','retrospective_audit']
POST = ['probability_fit','probability_selection','retrospective_audit']
FEATURES = ['own_forecast','lead_fraction','log_lead','latitude','longitude',
            'origin_year_sin','origin_year_cos','origin_hour_sin','origin_hour_cos',
            'valid_year_sin','valid_year_cos','valid_hour_sin','valid_hour_cos']
SOURCE = ['training/weather_ai_surface/ai_mos.py','training/weather_ai_correction/experiment.py',
          'training/weather_ai_correction/evaluation.py','tests/test_surface_l8_ai_mos.py',
          'pipelines/weather/surface_ai_mos.py','pipelines/weather/surface_artifacts.py',
          'pipelines/weather/surface_forecast.py','pipelines/weather/surface_probability.py']
sha, read, write, csv, fingerprint = e.sha,e.read,e.write,e.csv,e.fingerprint
require_kaggle = e.require_kaggle


@contextmanager
def mapped(path):
    a=np.load(path,mmap_mode='r',allow_pickle=False)
    try:yield a
    finally:
        if getattr(a,'_mmap',None) is not None:a._mmap.close()


def save(path,a):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.with_suffix('.partial').open('wb') as f:np.save(f,a,allow_pickle=False)
    path.with_suffix('.partial').replace(path)


def config():
    return dict(id=ID,base_model='Surface_L8_neighbor_3seed_mean_OOF',
        residual_sign='reference-forecast',channels=e.CHANNELS,units=e.UNITS,
        latitude=e.LAT.tolist(),longitude=e.LON.tolist(),leads=list(range(6,361,6)),
        expected_origins=[1404,1400,1400,1400],role_counts=[1404,1400,664,60,676,1400],
        candidates=[dict(arm='M0',kind='identity',value=0)]+
          [dict(arm='OFFSET_'+str(t),kind='offset',value=t) for t in [30,120,365]]+
          [dict(arm='RIDGE_'+str(a),kind='ridge',value=a) for a in [.01,.1,1.]],
        features=FEATURES,threads=4,chunk_origins=32,seed=20261124,
        bootstrap_replicates=2000,bootstrap_days=[30,60],rain_thresholds=[.1,1,5,10],
        selection='Phase5B rain-Pareto guard, then mean7 MAE/fit-only reference std; fixed candidate order ties',
        primary_family='selected-minus-M0, retrospective_audit, 7 targets x 4 lead groups',
        intervals='paired moving calendar-origin blocks; nominal unadjusted; no confirmatory p values',
        refit='2020-2021 only after selection lock; best offset and ridge retained as controls',
        projection='none; negative tp/SSR and Td>T reported, never silently clipped',
        fit_cap=56,operational_approval=False,final_weight_transfer_accepted=False,
        probability_fitting=False,CRPS='NOT_AVAILABLE: no complete distribution fitted')


def role_table(hours):
    h=np.asarray(hours,dtype=np.int64);t=pd.to_datetime(h*3600,unit='s',utc=True)
    role=np.full(len(h),'',dtype=object)
    role[t.year==2020]='mos_fit';role[t.year==2021]='mos_selection';role[t.year==2023]='retrospective_audit'
    role[(t.year==2022)&(t.month<=6)]='probability_fit'
    role[(t.year==2022)&(t.month==7)&(t.day<=15)]='excluded_embargo'
    role[(t.year==2022)&((t.month>7)|((t.month==7)&(t.day>=16)))]='probability_selection'
    if np.any(role==''):raise ValueError('Unknown downstream year')
    return pd.DataFrame(dict(origin_hour=h,role=role))


def boundary(a,b):
    if not len(a) or not len(b) or int(max(a))+360>=int(min(b)):
        raise ValueError('Actual future label interval overlaps next role')


class Data:
    def __init__(self,root):
        self.root=Path(root);self.cfg=read(self.root/'config.json')
        arrays=[];self.p=[];self.y=[]
        try:
            for year,n in zip(range(2020,2024),self.cfg['expected_origins']):
                d=self.root/'baseline'/str(year)
                h=np.load(d/'origin_hour.npy',allow_pickle=False)
                p=np.load(d/'mean.npy',mmap_mode='r',allow_pickle=False)
                y=np.load(d/'reference.npy',mmap_mode='r',allow_pickle=False)
                self.p.append(p);self.y.append(y);arrays.append(h)
                if h.dtype!=np.int64 or len(h)!=n or np.any(np.diff(h)!=6):raise ValueError('Origin identity/cadence')
                if p.shape!=(n,60,7,18) or y.shape!=p.shape or p.dtype!=np.float32 or y.dtype!=np.float64:
                    raise ValueError('Prediction/reference shape or unit representation')
                for start in range(0,n,32):
                    if not np.isfinite(p[start:start+32]).all() or not np.isfinite(y[start:start+32]).all():raise ValueError('Missing input cannot be filled')
            self.hours=np.concatenate(arrays);self.roles=role_table(self.hours)
            given=pd.read_csv(self.root/'downstream_roles.csv')
            if not np.array_equal(given.origin_hour,self.hours) or list(given.role)!=list(self.roles.role):raise ValueError('Locked role mask differs')
            if [sum(self.roles.role==r) for r in ROLES]!=self.cfg['role_counts']:raise ValueError('Role coverage differs')
            for a,b in [('mos_fit','mos_selection'),('mos_selection','probability_fit'),('probability_fit','probability_selection'),('probability_selection','retrospective_audit')]:
                boundary(self.role_hours(a),self.role_hours(b))
        except BaseException:self.close();raise

    def role_hours(self,role):return self.hours[self.roles.role.to_numpy()==role]

    def load(self,roles):
        roles=[roles] if isinstance(roles,str) else roles
        h=self.hours[np.isin(self.roles.role,roles)];parts=[];refs=[]
        for p,y,year in zip(self.p,self.y,range(2020,2024)):
            year_h=self.hours[pd.to_datetime(self.hours*3600,unit='s',utc=True).year==year]
            keep=np.isin(year_h,h)
            if keep.any():parts.append(np.asarray(p[keep]));refs.append(np.asarray(y[keep]))
        if not parts:raise ValueError('Empty role')
        return h,np.concatenate(parts),np.concatenate(refs)

    def close(self):
        for a in self.p+self.y:
            if getattr(a,'_mmap',None) is not None:a._mmap.close()


def features(p,hours,target,cfg):
    """Exactly known-at-origin predictors; no reference argument exists."""
    n=len(hours);lead=np.arange(6,361,6)[None,:,None];valid=np.asarray(hours)[:,None,None]+lead
    def calendar(h):
        t=pd.to_datetime(np.asarray(h).ravel()*3600,unit='s',utc=True)
        year=(t.dayofyear.to_numpy()-1+t.hour.to_numpy()/24)/np.where(t.is_leap_year,366,365)
        day=t.hour.to_numpy()/24
        return [np.sin(2*np.pi*year),np.cos(2*np.pi*year),np.sin(2*np.pi*day),np.cos(2*np.pi*day)]
    origin=[a.reshape(n,1,1) for a in calendar(hours)]
    future=[a.reshape(n,60,1) for a in calendar(valid)]
    lat=np.asarray(cfg['latitude'])[None,None,:];lon=np.asarray(cfg['longitude'])[None,None,:]
    columns=[p[:,:,target,:],lead/360,np.log1p(lead)/np.log(361),
        (lat-14.125)/.625,(lon-109)/.25]+origin+future
    return np.stack([np.broadcast_to(a,(n,60,18)).ravel() for a in columns],axis=1).astype(np.float64)


def sufficient(p,y,h,cfg):
    """Streaming target-wise normal equations, natural full-role case prevalence."""
    result=[]
    for c in range(7):
        n=0;s=np.zeros(13);xx=np.zeros((13,13));xr=np.zeros(13);r=0.;ys=0.;y2=0.
        for k in range(0,len(h),cfg['chunk_origins']):
            x=features(p[k:k+cfg['chunk_origins']],h[k:k+cfg['chunk_origins']],c,cfg)
            truth=y[k:k+cfg['chunk_origins'],:,c,:].ravel();res=truth-p[k:k+cfg['chunk_origins'],:,c,:].ravel()
            n+=len(x);s+=x.sum(0);xx+=x.T@x;xr+=x.T@res;r+=res.sum();ys+=truth.sum();y2+=truth@truth
        mu=s/n;cov=xx/n-np.outer(mu,mu);scale=np.sqrt(np.maximum(np.diag(cov),0));scale=np.where(scale>1e-10,scale,1.)
        result.append(dict(n=n,mean=mu.tolist(),scale=scale.tolist(),cov=cov.tolist(),
            cov_residual=(xr/n-mu*(r/n)).tolist(),residual_mean=float(r/n),
            reference_std=float(np.sqrt(max(y2/n-(ys/n)**2,1e-20)))))
    return result


def solve(stats,h,candidate,cfg,role):
    weights=[];days=len(np.unique(np.asarray(h)//24))
    for s in stats:
        coef=np.zeros(13);delta=0.
        if candidate['kind']=='offset':delta=s['residual_mean']*days/(days+candidate['value'])
        if candidate['kind']=='ridge':
            scale=np.array(s['scale']);a=np.array(s['cov'])/scale[:,None]/scale[None,:]
            coef=np.linalg.solve(a+candidate['value']*np.eye(13),np.array(s['cov_residual'])/scale)
            delta=s['residual_mean']
        weights.append(dict(mean=s['mean'],scale=s['scale'],coef=coef.tolist(),intercept=float(delta)))
    return dict(candidate=candidate,weights=weights,features=FEATURES,fit_role=role,
        fit_origin_sha256=fingerprint(h),fit_origins=len(h),fit_origin_days=days,max_fit_label_hour=int(max(h))+360,
        base_model=cfg['base_model'],residual_sign=cfg['residual_sign'],fit_kind='accepted_chronological_OOF')


def apply(p,h,model,cfg):
    out=np.empty_like(p,dtype=np.float32)
    for k in range(0,len(h),cfg['chunk_origins']):
        end=k+cfg['chunk_origins'];part=np.asarray(p[k:end],dtype=np.float64).copy()
        for c,w in enumerate(model['weights']):
            delta=w['intercept']
            if model['candidate']['kind']=='ridge':
                x=features(p[k:end],h[k:end],c,cfg)
                delta=(((x-np.array(w['mean']))/np.array(w['scale']))@np.array(w['coef'])+delta).reshape(len(part),60,18)
            part[:,:,c,:]+=delta
        if not np.isfinite(part).all():raise ValueError('Nonfinite corrected values')
        out[k:end]=part
    return out


def candidate_record(p,y,scales,arm,order):
    metrics=[v.continuous(p[:,:,c],y[:,:,c]) for c in range(7)]
    csis=[v.rain(p[:,:,4],y[:,:,4],q)['CSI'] for q in [.1,1,5,10]]
    # Undefined CSI is unavailable, not zero; fail closed rather than rank fewer thresholds.
    if any(x is None for x in csis):raise ValueError('Selection CSI denominator unavailable')
    return dict(arm=arm,order=order,role='selection',primary_score=float(np.mean([m['MAE']/s for m,s in zip(metrics,scales)])),
        rain_MAE=metrics[4]['MAE'],rain_RMSE=metrics[4]['RMSE'],rain_mean_CSI=float(np.mean(csis)))


def fit_select(data,out,cfg):
    require_kaggle(data.root)
    h,p,y=data.load('mos_fit');stats=sufficient(p,y,h,cfg);scales=[s['reference_std'] for s in stats]
    write(out/'models/selection_scales.json',dict(scales=scales,fit_origin_sha256=fingerprint(h),feature_scaler=False))
    hv,pv,yv=data.load('mos_selection');boundary(h,hv);rows=[]
    for order,candidate in enumerate(cfg['candidates']):
        print(f"FIT/SELECT {order+1}/{len(cfg['candidates'])} {candidate['arm']} analytic targets=7 fit=2020 selection=2021",flush=True)
        model=solve(stats,h,candidate,cfg,'mos_fit');write(out/'models/prefit'/f"{candidate['arm']}.json",model)
        prediction=apply(pv,hv,model,cfg);save(out/'predictions/mos_selection'/f"{candidate['arm']}.npy",prediction)
        rows.append(candidate_record(prediction,yv,scales,candidate['arm'],order))
    family={}
    for name,prefix in [('OFFSET','OFFSET_'),('RIDGE','RIDGE_')]:
        family[name]=v.choose_candidates([r for r in rows if r['arm'].startswith(prefix)])[0]
    selected,eligible=v.choose_candidates([r for r in rows if r['arm'] in ['M0']+list(family.values())])
    csv(out/'selection_trials.csv',rows)
    write(out/'selection_lock.json',dict(status='LOCKED_BEFORE_REFIT_AND_POST_ROLES',selected=selected,controls=family,
        eligible=[r['arm'] for r in eligible],fit_origin_sha256=fingerprint(h),selection_origin_sha256=fingerprint(hv),
        selection_trials_sha256=sha(out/'selection_trials.csv'),config_sha256=sha(data.root/'config.json'),
        post_roles_used=False,rule=cfg['selection']))


def refit_predict(data,out,cfg):
    require_kaggle(data.root)
    lock=read(out/'selection_lock.json');h,p,y=data.load(['mos_fit','mos_selection']);stats=sufficient(p,y,h,cfg)
    models={};candidates={c['arm']:c for c in cfg['candidates']}
    for name,arm in {'M0':'M0',**lock['controls']}.items():
        print(f'REFIT {name} selected={arm} targets=7 fit=2020-2021; no probability/audit labels',flush=True)
        model=solve(stats,h,candidates[arm],cfg,'mos_fit+mos_selection');model['selection_lock_sha256']=sha(out/'selection_lock.json')
        write(out/'models/refit'/f'{name}.json',model);models[name]=model
    selected='M0' if lock['selected']=='M0' else lock['selected'].split('_')[0]
    for role in POST:
        hh,pp,_=data.load(role);boundary(h,hh)
        for name,model in models.items():
            print(f'PREDICT {role} {name} origins={len(hh)}; point only, calibration NOT_FITTED',flush=True)
            save(out/'predictions'/role/f'{name}.npy',apply(pp,hh,model,cfg))
    write(out/'probabilistic_binding.json',dict(status='POINT_CORRECTION_ONLY_PROBABILITY_NOT_FITTED',
        corrected_model_version=ID+'__'+selected,selected_stream=selected,
        parameters_sha256=sha(out/'models/refit'/f'{selected}.json'),selection_lock_sha256=sha(out/'selection_lock.json'),
        OOF_cohort_sha256=fingerprint(h),base_model_version=cfg['base_model'],
        probability_fit_origin_sha256=fingerprint(data.role_hours('probability_fit')),
        probability_selection_origin_sha256=fingerprint(data.role_hours('probability_selection')),
        retrospective_audit_origin_sha256=fingerprint(data.role_hours('retrospective_audit')),
        residual_sign='reference-forecast',fit_kind='accepted_chronological_OOF',
        final_weight_transfer_accepted=False,CRPS=None,operational_approval=False))


def stable_seed(cfg,key):return (cfg['seed']+int(hashlib.sha256(key.encode()).hexdigest()[:8],16))%(2**31)


def bootstrap(hours,stats,a,b,days,reps,seed):
    """Reuse Phase5B sums/contingencies; retain exact calendar block draws."""
    day=np.asarray(hours)//24
    if np.any(np.diff(np.unique(day))!=1):raise ValueError('Bootstrap role calendar gaps need explicit segmentation')
    length=int(day.max()-day.min()+1)
    draws=np.empty((0,0),dtype=np.int64)
    starts=np.arange(int(day.min()),int(day.max())-days+2,dtype=np.int64)
    if length>=2*days:draws=np.random.default_rng(seed).integers(0,length-days+1,size=(reps,int(np.ceil(length/days))))
    return v.pair_blocks(hours,stats,days,reps,seed),v.event_blocks(hours,a,b,days,reps,seed),starts,draws


def evaluate(data,out,cfg):
    require_kaggle(data.root)
    tables={k:[] for k in ['metrics_by_lead','model_comparison','metrics_by_month','metrics_by_season','metrics_by_grid',
        'rain_contingency','rain_intensity','physical_validity','paired_CI','bootstrap_index','cohort_registry','missing_metrics','non_improvements','rain_label_support']}
    selected=read(out/'probabilistic_binding.json')['selected_stream']
    for role in ['mos_selection']+POST:
        h,raw,y=data.load(role);t=pd.to_datetime(h*3600,unit='s',utc=True)
        names=[c['arm'] for c in cfg['candidates']] if role=='mos_selection' else ['M0','OFFSET','RIDGE']
        # Deduplicate physical valid-time/grid labels, separately from forecast cases.
        vh=(h[:,None]+np.arange(6,361,6)[None,:]).ravel();_,first=np.unique(vh,return_index=True)
        rain=y[:,:,4,:];physical=rain.reshape(-1,18)[first]
        for q in cfg['rain_thresholds']:
            pos=physical>=q
            tables['rain_label_support'].append(dict(role=role,q=q,forecast_cases=rain.size,positive_forecast_cases=int((rain>=q).sum()),
                physical_labels=physical.size,unique_positive_labels=int(pos.sum()),positive_valid_days=len(np.unique(np.repeat(vh[first]//24,18)[pos.ravel()]))))
        for name in names:
            print(f'EVALUATE {role} {name}; all60 leads/7 targets/18 grids',flush=True)
            with mapped(out/'predictions'/role/f'{name}.npy') as p:
                if p.shape!=y.shape or not np.isfinite(p).all():raise ValueError('Common finite support required')
                identity=dict(role=role,model=name)
                tables['cohort_registry'].append(dict(**identity,origins=len(h),origin_days=len(np.unique(h//24)),
                    values=int(p.size),missing=0,origin_sha256=fingerprint(h),prediction_sha256=sha(out/'predictions'/role/f'{name}.npy')))
                groups={**e.GROUPS,**{f'H{z}':(0,z) for z in [1,4,12,28,60]}}
                for c,target in enumerate(e.CHANNELS):
                    fields=dict(**identity,target=target,unit=e.UNITS[c])
                    for j in range(60):tables['metrics_by_lead'].append(dict(**fields,lead=(j+1)*6,**v.continuous(p[:,j,c],y[:,j,c])))
                    for group,(s,z) in groups.items():
                        score=v.continuous(p[:,s:z,c],y[:,s:z,c]);base=v.continuous(raw[:,s:z,c],y[:,s:z,c])
                        row=dict(**fields,lead_group=group,**score,MAE_delta=score['MAE']-base['MAE'],RMSE_delta=score['RMSE']-base['RMSE'])
                        tables['model_comparison'].append(row)
                        if score['MAE']>base['MAE'] or score['RMSE']>base['RMSE']:tables['non_improvements'].append(row)
                    months=t.strftime('%Y-%m').to_numpy();seasons=np.array(['DJF','MAM','JJA','SON'])[(t.month.to_numpy()%12)//3]
                    for field,labels,key in [('month',months,'metrics_by_month'),('season',seasons,'metrics_by_season')]:
                        for label in np.unique(labels):
                            keep=labels==label;tables[key].append(dict(**fields,**{field:label},**v.continuous(p[keep,:,c],y[keep,:,c])))
                    for g in range(18):tables['metrics_by_grid'].append(dict(**fields,grid=g,lat=cfg['latitude'][g],lon=cfg['longitude'][g],**v.continuous(p[:,:,c,g],y[:,:,c,g])))
                tables['physical_validity'].append(dict(**identity,negative_tp=int((p[:,:,4]<0).sum()),negative_ssr=int((p[:,:,5]<0).sum()),
                    Td_above_T=int((p[:,:,1]>p[:,:,0]).sum()),tp_min=float(p[:,:,4].min()),tp_max=float(p[:,:,4].max()),STR_signed=True))
                for group,(s,z) in e.GROUPS.items():
                    for q in cfg['rain_thresholds']:
                        event=v.rain(p[:,s:z,4],y[:,s:z,4],q);tables['rain_contingency'].append(dict(**identity,lead_group=group,q=q,**event))
                        for metric in ['POD','FAR','CSI','ETS']:
                            if event[metric] is None:tables['missing_metrics'].append(dict(**identity,metric=metric,lead_group=group,q=q,status='NOT_AVAILABLE',reason='zero contingency denominator'))
                    for lo,hi in [(0,.1),(.1,1),(1,5),(5,10),(10,np.inf)]:
                        keep=(y[:,s:z,4]>=lo)&(y[:,s:z,4]<hi)
                        tables['rain_intensity'].append(dict(**identity,lead_group=group,bin=f'[{lo},{hi})',**v.continuous(p[:,s:z,4][keep],y[:,s:z,4][keep])))
                if role=='mos_selection' or name=='M0':continue
                for group,(s,z) in e.GROUPS.items():
                    for c,target in enumerate(e.CHANNELS):
                        a=v.origin_stats(p[:,s:z,c],y[:,s:z,c]);b=v.origin_stats(raw[:,s:z,c],y[:,s:z,c]);stats=np.c_[a,b[:,1:]]
                        for days in cfg['bootstrap_days']:
                            key=f'{role}/{name}/{target}/{group}/{days}';seed=stable_seed(cfg,key)
                            delta,_,starts,draws=bootstrap(h,stats,np.zeros((len(h),4)),np.zeros((len(h),4)),days,cfg['bootstrap_replicates'],seed)
                            base=dict(**identity,target=target,lead_group=group,days=days,
                                family='primary' if role=='retrospective_audit' and name==selected else 'secondary',seed=seed,nominal_unadjusted=True)
                            record_bootstrap(out,tables,key,base,delta,['MAE','RMSE','Bias'],starts,draws)
                    for q in cfg['rain_thresholds']:
                        aa=v.origin_events(p[:,s:z,4],y[:,s:z,4],q);bb=v.origin_events(raw[:,s:z,4],y[:,s:z,4],q)
                        for days in cfg['bootstrap_days']:
                            key=f'{role}/{name}/rain{q}/{group}/{days}';seed=stable_seed(cfg,key)
                            _,delta,starts,draws=bootstrap(h,stats,aa,bb,days,cfg['bootstrap_replicates'],seed)
                            record_bootstrap(out,tables,key,dict(**identity,target='tp',q=q,lead_group=group,days=days,seed=seed,family='secondary',nominal_unadjusted=True),delta,['CSI','POD','FAR','ETS'],starts,draws)
    for key,rows in tables.items():csv(out/(key+'.csv'),rows if rows else [dict(status='NOT_AVAILABLE',reason='no rows applicable')])
    csv(out/'role_coverage.csv',[dict(role=r,origins=len(data.role_hours(r)),used_for_MOS_fit=r in ['mos_fit','mos_selection'],embargo_only=r=='excluded_embargo') for r in ROLES])
    v.dictionary(out)
    dictionary=pd.read_csv(out/'metric_dictionary.csv');dictionary['model_version']=ID;csv(out/'metric_dictionary.csv',dictionary)


def record_bootstrap(out,tables,key,base,delta,metrics,starts,draws):
    name=hashlib.sha256(key.encode()).hexdigest()[:24]+'.npz';path=out/'bootstrap'/name;path.parent.mkdir(exist_ok=True)
    np.savez_compressed(path,delta=delta,block_start_days=starts,draw_indices=draws)
    tables['bootstrap_index'].append(dict(**base,key=key,path='bootstrap/'+name,sha256=sha(path),replicates=len(delta)))
    for j,metric in enumerate(metrics):
        values=delta[:,j];finite=values[np.isfinite(values)];bounds=np.percentile(finite,[2.5,97.5]) if len(finite) else [None,None]
        tables['paired_CI'].append(dict(**base,metric=metric,lower=bounds[0],upper=bounds[1],defined=len(finite),undefined=len(values)-len(finite),
            status='EXPERIMENTAL' if len(finite) else 'NOT_AVAILABLE',reason='' if len(finite) else 'insufficient calendar span or zero denominator'))


def render(out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    frame=pd.read_csv(out/'model_comparison.csv');index=[]
    for role in POST:
        fig,axes=plt.subplots(2,4,figsize=(14,7));axes=axes.ravel()
        for c,target in enumerate(e.CHANNELS):
            ax=axes[c]
            for model in ['M0','OFFSET','RIDGE']:
                a=frame[(frame.role==role)&(frame.model==model)&(frame.target==target)&frame.lead_group.isin(e.GROUPS)]
                ax.plot(range(len(a)),a.MAE,marker='o',label=model)
            ax.set_title(target);ax.set_ylabel('MAE '+e.UNITS[c]);ax.set_xticks(range(4),list(e.GROUPS),rotation=20);ax.legend(fontsize=7)
        axes[-1].axis('off');fig.suptitle(ID+' | '+role+' | same origin/lead/grid support');fig.tight_layout()
        dest=out/'figures'/f'{role}.png';dest.parent.mkdir(exist_ok=True);fig.savefig(dest,dpi=300);plt.close(fig)
        index.append(dict(path=str(dest.relative_to(out)).replace('\\','/'),source='model_comparison.csv',source_sha256=sha(out/'model_comparison.csv'),dpi=300,
            caption='Point MAE controls; selected stream is frozen in selection_lock. Roles exposed/retrospective; no operational claim.'))
    csv(out/'figure_index.csv',index)


def verify_files(root,manifest='input_manifest.json'):
    m=read(Path(root)/manifest)
    for name,digest in m['files'].items():
        p=(Path(root)/name).resolve()
        if not p.is_relative_to(Path(root).resolve()) or not p.is_file() or sha(p)!=digest:raise ValueError('Payload mismatch: '+name)
    return m


def commit(out,stage):write(out/'commits'/f'{stage}.json',dict(files={str(p.relative_to(out)).replace('\\','/'):sha(p) for p in out.rglob('*') if p.is_file() and 'commits' not in p.relative_to(out).parts and 'failures' not in p.relative_to(out).parts}))


def check_commit(out,stage):
    p=out/'commits'/f'{stage}.json'
    if not p.exists():return False
    verify_files(out,str(p.relative_to(out)));print('Committed stage verified; skipping: '+stage,flush=True);return True


def software_tests(root):return subprocess.run([sys.executable,'-m','pytest','-q','tests/test_surface_l8_ai_mos.py'],cwd=root,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)


def worker(root,run_id,stage):
    root=Path(root).resolve();require_kaggle(root)
    if not run_id.startswith(ID+'_') or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in run_id):raise ValueError('Run ID')
    cfg=read(root/'config.json');verify_files(root)
    out=root/'runs'/run_id;out.mkdir(parents=True,exist_ok=True)
    if stage=='package':
        verify_files(out,'experiment_manifest.json')
        from training.weather_ai_surface.ai_mos_oof import archive_tree
        path=root.parent/'weather_ai_surface_ai_mos_results.zip';archive_tree(out,path)
        print(json.dumps(dict(path=str(path),bytes=path.stat().st_size,sha256=sha(path))),flush=True);return
    if (out/'experiment_manifest.json').exists():verify_files(out,'experiment_manifest.json')
    if check_commit(out,stage):return
    if (out/'experiment_manifest.json').exists():raise ValueError('Completed result sealed; verify/export existing result')
    preceding={'fit_select':'preflight','refit_predict':'fit_select','evaluate':'refit_predict','seal':'evaluate'}
    if stage in preceding and not check_commit(out,preceding[stage]):raise ValueError('Missing preceding committed stage')
    if time.time()>float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+3600)):raise e.Pause('Session deadline: resume same input/RUN_ID')
    begin=time.perf_counter();data=None
    try:
        data=Data(root)
        if stage!='preflight' and shutil.disk_usage(root).free<1024**3:raise e.Pause('Disk safety reserve: retain full run and resume')
        if stage=='preflight':
            import psutil
            required=3*sum(p.stat().st_size for p in (root/'baseline').rglob('*.npy'))+3*1024**3
            resource=dict(available_ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage(root).free,required_ram=8*1024**3,required_free_disk=required,actual_peak=None)
            print(json.dumps(resource),flush=True);write(out/'resource_preflight.json',resource)
            if resource['available_ram']<resource['required_ram'] or resource['free_disk']<required:raise e.Pause('Insufficient resources; no scope reduction')
            test=software_tests(root);(out/'test_log.txt').write_text(test.stdout,encoding='utf-8');print(test.stdout,flush=True)
            if test.returncode:raise RuntimeError('Fixture tests failed; see full printed traceback')
            for name in ['config.json','upstream_bindings.json','input_manifest.json','downstream_roles.csv','PROTOCOL.md']:
                shutil.copy2(root/name,out/name)
            for p in (root/'baseline').rglob('*'):
                if p.is_file():target=out/p.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
            for name in SOURCE+['training/weather_ai_surface/ai_mos_oof.py','requirements.txt']:
                p=root/name;target=out/'sources'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
            write(out/'environment.json',dict(python=sys.version,platform=platform.platform(),threads=cfg['threads'],seed=cfg['seed'],
                packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','matplotlib','psutil','pytest']},actual_available_at=None))
        elif stage=='fit_select':fit_select(data,out,cfg)
        elif stage=='refit_predict':refit_predict(data,out,cfg)
        elif stage=='evaluate':evaluate(data,out,cfg);render(out)
        elif stage=='seal':
            write(out/'completion.json',dict(status='SURFACE_AI_MOS_COMPLETED_PENDING_ACCEPTANCE',run_id=run_id,input_manifest_sha256=sha(root/'input_manifest.json'),
                probabilistic_fitted=False,final_weight_transfer_accepted=False,operational_approval=False))
            (out/'methods_report.md').write_text((root/'PROTOCOL.md').read_text(encoding='utf-8'),encoding='utf-8')
            (out/'results_report.md').write_text('EXPERIMENTAL: see actual CSVs, all controls, regressions and nominal paired intervals.\n'
                'GO technical post-run acceptance only. NO-GO production/final-model transfer. Probability not fitted.\n'
                'Historical family/audit exposure disclosed. ERA5 reference is not independent station verification.\n'
                'Analytic fits have no epochs/learning curves; optimizer curves NOT_APPLICABLE. Actual available_at/true peak NOT_AVAILABLE.\n'
                'No marker does not prove zero historical failures; point MAE is not extreme-rain detection.\n',encoding='utf-8')
        else:raise ValueError('Unknown stage')
        write(out/'runtime'/f'{stage}.json',dict(stage=stage,seconds=time.perf_counter()-begin,at_utc=pd.Timestamp.now(tz='UTC').isoformat()))
        commit(out,stage)
        if stage=='seal':
            write(out/'experiment_manifest.json',dict(id=ID,run_id=run_id,files={str(p.relative_to(out)).replace('\\','/'):sha(p) for p in out.rglob('*') if p.is_file()}))
    except BaseException as error:
        write(out/'failures'/f'{time.time_ns()}.json',dict(stage=stage,type=type(error).__name__,message=str(error),completed=False));raise
    finally:
        if data is not None:data.close()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--run-id',required=True)
    parser.add_argument('--stage',required=True,choices=['preflight','fit_select','refit_predict','evaluate','seal','package']);a=parser.parse_args()
    os.environ.setdefault('OMP_NUM_THREADS','4');os.environ.setdefault('OPENBLAS_NUM_THREADS','4')
    try:worker(a.root,a.run_id,a.stage)
    except e.Pause as ex:print(str(ex),flush=True);raise SystemExit(75)


if __name__=='__main__':main()

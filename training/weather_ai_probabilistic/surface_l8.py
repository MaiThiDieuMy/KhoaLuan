"""Model-bound M0 probabilistic postprocessing. Scientific work is Kaggle-only.

Empirical/conditional quantiles and guarded rain isotonic calibration, no new
base AI/correction fitting. Inadequate support abstains, never fabricates zero.
"""
from pathlib import Path
import argparse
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

from training.weather_ai_surface import ai_mos as a
from training.weather_ai_probabilistic import experiment as rain
from training.weather_ai_probabilistic import evaluation as scores
from training.weather_ai_probabilistic.surface_extension import pinball

ID='surface_l8_m0_probability_v1_20261124'
MODEL='surface_l8_ai_mos_v1_20261124__M0'
ROLES=['probability_fit','probability_selection','retrospective_audit']
EVENTS=['gt0','ge0.1','ge1','ge5','ge10']
ALPHAS=[.1,.5,.9]
SOURCE=['training/weather_ai_probabilistic/surface_l8.py','pipelines/weather/surface_l8_probability.py',
    'tests/test_surface_l8_probability.py','tests/test_surface_probability.py','training/weather_ai_surface/ai_mos.py',
    'training/weather_ai_surface/ai_mos_oof.py','training/weather_ai_correction/experiment.py',
    'training/weather_ai_correction/evaluation.py','training/weather_ai_probabilistic/experiment.py',
    'training/weather_ai_probabilistic/evaluation.py','training/weather_ai_probabilistic/surface_extension.py',
    'pipelines/weather/surface_ai_mos.py','pipelines/weather/surface_forecast.py',
    'pipelines/weather/surface_probability.py','pipelines/weather/surface_artifacts.py']
sha,read,write,csv,save,mapped=a.sha,a.read,a.write,a.csv,a.save,a.mapped
require_kaggle=a.require_kaggle


def config():
    return dict(id=ID,source_model=MODEL,channels=a.e.CHANNELS,units=a.e.UNITS,
        latitude=a.e.LAT.tolist(),longitude=a.e.LON.tolist(),leads=list(range(6,361,6)),alphas=ALPHAS,events=EVENTS,
        role_counts=[664,676,1400],seed=20261124,threads=4,
        guards=dict(cases=100,valid_days=30,occupied_30day_blocks=3,score_values=20),
        quantile_guards=dict(cases=100,origin_days=30),rain_bins=4,
        quantile_selection='mean3alpha pinball; joint normalized T/Td pair, other targets separately; tie1e-12 empirical',
        rain_selection='per-lead coherent bank mean Brier on fit-supported event subset; tie1e-12 empirical; no audit selection',
        calibration='per-lead pooled-grid isotonic of fixed score p/(1+p), fitted2022H1 only; physical-label/day/block guards; unsupported events abstain',
        bootstrap_days=[30,60],bootstrap_replicates=2000,
        CRPS='NOT_AVAILABLE: finite quantiles/exceedances do not define complete CDF',
        n_effective_independent=None,independence_claim=False,operational_approval=False,
        final_transfer_accepted=False,expected_output_bytes=1600*1024**2)


class Data:
    def __init__(self,root):
        self.root=Path(root);self.cfg=read(self.root/'config.json');self.hours={}
        for role,n in zip(ROLES,self.cfg['role_counts']):
            d=self.root/'inputs'/role;h=np.load(d/'origin_hour.npy',allow_pickle=False)
            if h.dtype!=np.int64 or len(h)!=n or np.any(np.diff(h)!=6):raise ValueError('Exact role origins/cadence')
            self.hours[role]=h
            with mapped(d/'point.npy') as p,mapped(d/'reference.npy') as y:
                if p.shape!=(n,60,7,18) or y.shape!=p.shape or p.dtype!=np.float32 or y.dtype!=np.float64:raise ValueError('Array/target/unit representation')
                for k in range(0,n,32):
                    if not np.isfinite(p[k:k+32]).all() or not np.isfinite(y[k:k+32]).all():raise ValueError('Missing source cannot be filled')
        a.boundary(self.hours[ROLES[0]],self.hours[ROLES[1]]);a.boundary(self.hours[ROLES[1]],self.hours[ROLES[2]])
        binding=read(self.root/'binding.json')
        if binding['source_model']!=MODEL or binding['selected_stream']!='M0':raise ValueError('Wrong source model')
        for role in ROLES:
            if binding['role_hashes'][role]!=a.fingerprint(self.hours[role]):raise ValueError('Role authority hash')
        t=pd.to_datetime(self.hours[ROLES[0]],unit='h',utc=True)
        if not np.all((t.year==2022)&(t.month<=6)):raise ValueError('Fit role chronology')
        t=pd.to_datetime(self.hours[ROLES[1]],unit='h',utc=True)
        if not np.all((t.year==2022)&((t.month>7)|((t.month==7)&(t.day>=16)))):raise ValueError('Selection chronology')
        if not np.all(pd.to_datetime(self.hours[ROLES[2]],unit='h',utc=True).year==2023):raise ValueError('Audit chronology')

    def load(self,role):
        d=self.root/'inputs'/role
        return self.hours[role],np.load(d/'point.npy',allow_pickle=False),np.load(d/'reference.npy',allow_pickle=False)


def event(y,key):return np.asarray(y)>0 if key=='gt0' else np.asarray(y)>=float(key[2:])


def support(p,y,h,lead,key,cfg):
    """Per-lead physical(time,grid) keys are unique; no lead replication count.

    Days/30-day block occupancy are dependence-aware support proxies, not a
    certified effective iid sample size or independent storm-event count.
    """
    if np.shape(p)!=np.shape(y) or np.shape(y)!=(len(h),18):raise ValueError('Support key alignment')
    label=event(y,key);valid=np.repeat((np.asarray(h)+lead)[:,None],18,axis=1)
    days=valid//24;positive_days=np.unique(days[label]);negative_days=np.unique(days[~label])
    record=dict(event=key,lead=lead,forecast_cases=int(label.size),physical_labels=int(label.size),
        positive_physical_labels=int(label.sum()),negative_physical_labels=int((~label).sum()),
        positive_valid_days=len(positive_days),negative_valid_days=len(negative_days),
        positive_30day_blocks=len(np.unique(positive_days//30)),negative_30day_blocks=len(np.unique(negative_days//30)),
        unique_score_values=len(np.unique(p)),n_effective_independent=None,
        positive_day_episodes=int(1+np.sum(np.diff(positive_days)>1)) if len(positive_days) else 0)
    g=cfg['guards'];reasons=[]
    if min(record['positive_physical_labels'],record['negative_physical_labels'])<g['cases']:reasons.append('class_physical_labels')
    if min(record['positive_valid_days'],record['negative_valid_days'])<g['valid_days']:reasons.append('class_valid_days')
    if min(record['positive_30day_blocks'],record['negative_30day_blocks'])<g['occupied_30day_blocks']:reasons.append('class_30day_block_occupancy')
    record.update(supported=not reasons,reason=';'.join(reasons),score_supported=record['unique_score_values']>=g['score_values'])
    return record


def input_qc(data,cfg):
    rows=[];continuous=[]
    for role in ROLES:
        h,p,y=data.load(role)
        for c,target in enumerate(cfg['channels']):
            for j in range(60):continuous.append(dict(role=role,target=target,lead=(j+1)*6,origins=len(h),values=len(h)*18,missing=int((~np.isfinite(y[:,j,c])).sum()),unique_point_values=len(np.unique(p[:,j,c]))))
        for j in range(60):
            for key in EVENTS:rows.append(dict(role=role,**support(p[:,j,4],y[:,j,4],h,(j+1)*6,key,cfg)))
    return rows,continuous


def project_quantiles(q):
    """Explicit common candidate projection: ordered marginals, not a joint CDF."""
    q=np.asarray(q,dtype=np.float32).copy()
    if np.isinf(q).any():raise ValueError('Infinite quantile')
    q=np.sort(q,axis=-1);q[:,:,4:6]=np.maximum(q[:,:,4:6],0)
    q[:,:,1]=np.minimum(q[:,:,1],q[:,:,0])
    return q


def coherent(p):
    """PAVA over available events only. Missing events stay missing."""
    p=np.asarray(p,dtype=np.float32).copy()
    for j in range(60):
        keep=np.isfinite(p[:,j]).all(axis=(0,1))
        # Advanced indexing has axis-order surprises: work through a view.
        part=p[:,j].copy()
        if keep.any():part[:,:,keep]=rain.pava(part[:,:,keep])
        if np.any(np.isfinite(part).any(axis=(0,1))!=keep):raise ValueError('Partial case missingness within a lead/event')
        p[:,j]=part
    return p


def fit(data,out,cfg):
    require_kaggle(data.root)
    h,p,y=data.load('probability_fit');sup,continuous=input_qc_fit_only(p,y,h,cfg)
    csv(out/'fit_support.csv',sup);csv(out/'quantile_fit_support.csv',continuous)
    scales=y.std(axis=(0,1,3));scales=np.where(scales>0,scales,1.)
    write(out/'fit_scales.json',dict(scale=scales.tolist(),fit_origin_sha256=a.fingerprint(h)))
    for j in range(60):
        folder=out/'models'/f'lead{(j+1)*6:03d}';receipt=folder/'receipt.json'
        if receipt.exists():a.verify_files(folder,'receipt.json');continue
        budget(data.root)
        print(f'FIT probabilistic lead={(j+1)*6}/360h; empirical/residual6 + rain bins/isotonic; fit2022H1 only',flush=True)
        record=dict(lead=(j+1)*6,fit_origin_sha256=a.fingerprint(h),source_model=MODEL,features='own M0 forecast and lead only',
            empirical=[],residual=[],rain_edges=[],rain_bins=[],events=[])
        for c in range(7):
            record['empirical'].append(np.quantile(y[:,j,c].ravel(),ALPHAS,method='inverted_cdf').tolist())
            record['residual'].append(np.quantile((y[:,j,c]-p[:,j,c]).ravel(),ALPHAS,method='inverted_cdf').tolist() if c!=4 else None)
        edges=np.unique(np.quantile(p[:,j,4].ravel(),np.linspace(0,1,cfg['rain_bins']+1)))
        # Interior edges partition all finite forecast values; no grid-wise thin fit.
        edges=edges[1:-1];record['rain_edges']=edges.tolist();bins=np.digitize(p[:,j,4],edges)
        for b in range(len(edges)+1):
            keep=bins==b;count=int(keep.sum());days=len(np.unique(np.broadcast_to((h//24)[:,None],keep.shape)[keep]))
            adequate=count>=cfg['quantile_guards']['cases'] and days>=cfg['quantile_guards']['origin_days']
            q=np.quantile(y[:,j,4][keep],ALPHAS,method='inverted_cdf').tolist() if adequate else record['empirical'][4]
            record['rain_bins'].append(dict(quantiles=q,cases=count,origin_days=days,fallback=None if adequate else 'empirical_lead'))
        for key in EVENTS:
            counts=support(p[:,j,4],y[:,j,4],h,(j+1)*6,key,cfg);lab=event(y[:,j,4],key)
            er=dict(event=key,support=counts,frequency=float(lab.mean()) if counts['supported'] else None,calibrator=None)
            if counts['supported'] and counts['score_supported']:
                score=p[:,j,4].ravel()/(1+p[:,j,4].ravel())
                ccfg=dict(calibration_support=dict(isotonic=dict(positive_cases=cfg['guards']['cases'],negative_cases=cfg['guards']['cases'],
                    positive_origin_days=1,negative_origin_days=1,positive_valid_days=cfg['guards']['valid_days'],negative_valid_days=cfg['guards']['valid_days'],unique_probabilities=cfg['guards']['score_values'])))
                er['calibrator']=rain.calibrator(score,lab.ravel(),np.repeat(h,18),np.repeat(h+(j+1)*6,18),ccfg,'isotonic')
            if er['calibrator'] is None:er['abstain_conditional_reason']=counts['reason'] or 'insufficient_score_diversity'
            elif er['calibrator']['status']!='FITTED':er['abstain_conditional_reason']=er['calibrator']['reason']
            else:er['abstain_conditional_reason']=None
            record['events'].append(er)
        folder.mkdir(parents=True,exist_ok=True);write(folder/'parameters.json',record)
        write(receipt,dict(files={'parameters.json':sha(folder/'parameters.json')}))


def input_qc_fit_only(p,y,h,cfg):
    rows=[]
    for j in range(60):
        for key in EVENTS:rows.append(support(p[:,j,4],y[:,j,4],h,(j+1)*6,key,cfg))
    continuous=[dict(target=t,lead=(j+1)*6,values=int(y[:,j,c].size),origin_days=len(np.unique(h//24)),finite=bool(np.isfinite(y[:,j,c]).all())) for c,t in enumerate(cfg['channels']) for j in range(60)]
    if len(np.unique(h//24))<cfg['quantile_guards']['origin_days'] or len(h)*18<cfg['quantile_guards']['cases']:raise ValueError('Quantile fit support insufficient')
    return rows,continuous


def predict(p,models):
    if p.ndim!=4 or p.shape[1:]!=(60,7,18) or not np.isfinite(p).all():raise ValueError('Point shape/finite')
    q0=np.empty((*p.shape,3),dtype=np.float32);q1=np.empty_like(q0)
    b0=np.full((len(p),60,18,5),np.nan,dtype=np.float32);b1=np.full_like(b0,np.nan)
    for j,record in enumerate(models):
        for c in range(7):
            q0[:,j,c]=record['empirical'][c]
            if c!=4:q1[:,j,c]=p[:,j,c,:,None]+np.array(record['residual'][c])
        bins=np.digitize(p[:,j,4],record['rain_edges'])
        q1[:,j,4]=np.array([b['quantiles'] for b in record['rain_bins']],dtype=np.float32)[bins]
        for k,event_record in enumerate(record['events']):
            if event_record['frequency'] is not None:b0[:,j,:,k]=event_record['frequency']
            cal=event_record['calibrator']
            if cal is not None and cal['status']=='FITTED':
                value=p[:,j,4]/(1+p[:,j,4]);b1[:,j,:,k]=rain.transform(value,cal)
            # Unsupported calibrator remains NaN even when climatology is supported.
    return dict(Q_empirical=project_quantiles(q0),Q_conditional_raw=q1,Q_conditional=project_quantiles(q1),
        P_empirical=coherent(b0),P_conditional_raw=b1,P_conditional=coherent(b1))


def models(out):return [read(out/'models'/f'lead{lead:03d}'/'parameters.json') for lead in range(6,361,6)]


def choose(pred,y,scales):
    losses={name:pinball(pred[name],y).mean(axis=(0,1,3,4)) for name in ['Q_empirical','Q_conditional']}
    selected=[];trials=[]
    for c in range(7):
        values={name:float(loss[c]) for name,loss in losses.items()}
        best=min(values.values());selected.append(next(name for name in values if values[name]<=best+1e-12))
        trials.extend(dict(product='quantile',target=a.e.CHANNELS[c],candidate=name,score=score,selection_role='probability_selection') for name,score in values.items())
    pair={name:float(np.mean(loss[:2]/scales[:2])) for name,loss in losses.items()};best=min(pair.values())
    selected[0]=selected[1]=next(name for name in pair if pair[name]<=best+1e-12)
    trials.extend(dict(product='quantile_T_Td_pair',target='2t+2d',candidate=name,score=score,selection_role='probability_selection') for name,score in pair.items())
    probability=[]
    for j in range(60):
        available=np.isfinite(pred['P_empirical'][:,j]).all(axis=(0,1));conditional=np.isfinite(pred['P_conditional'][:,j]).all(axis=(0,1))
        # Never compare a conditional bank on a different event subset.
        label=np.stack([event(y[:,j,4],key) for key in EVENTS],axis=-1)
        values={}
        if available.any():values['P_empirical']=float(np.mean((pred['P_empirical'][:,j][:,:,available]-label[:,:,available])**2))
        if available.any() and np.all(conditional[available]):values['P_conditional']=float(np.mean((pred['P_conditional'][:,j][:,:,available]-label[:,:,available])**2))
        chosen=next(name for name,score in values.items() if score<=min(values.values())+1e-12) if values else None
        probability.append(chosen)
        trials.extend(dict(product='rain_bank',target='tp',lead=(j+1)*6,candidate=name,score=score,event_subset=','.join(np.array(EVENTS)[available]),selection_role='probability_selection') for name,score in values.items())
    return dict(quantile_banks=selected,probability_banks=probability,selection_role='probability_selection',audit_used=False),trials


def selected(pred,lock):
    q=np.empty_like(pred['Q_empirical']);p=np.full_like(pred['P_empirical'],np.nan)
    for c,name in enumerate(lock['quantile_banks']):q[:,:,c]=pred[name][:,:,c]
    for j,name in enumerate(lock['probability_banks']):
        if name is not None:p[:,j]=pred[name][:,j]
    return q,p


def predict_roles(data,out,cfg,roles):
    fitted=models(out)
    for role in roles:
        folder=out/'predictions'/role
        if (folder/'receipt.json').exists():a.verify_files(folder,'receipt.json');continue
        budget(data.root);h,p,_=data.load(role);print(f'PREDICT {role}: {len(h)} origins,60leads,7targets; abstention masks preserved',flush=True)
        banks=predict(p,fitted)
        for name,values in banks.items():save(folder/(name+'.npy'),values)
        if (out/'selection_lock.json').exists():
            q,pp=selected(banks,read(out/'selection_lock.json'));save(folder/'Q_selected.npy',q);save(folder/'P_selected.npy',pp)
        write(folder/'receipt.json',dict(files={p.name:sha(p) for p in folder.glob('*.npy')}))


def select(data,out,cfg):
    require_kaggle(data.root);h,p,y=data.load('probability_selection')
    banks={name:np.load(out/'predictions/probability_selection'/(name+'.npy'),allow_pickle=False) for name in ['Q_empirical','Q_conditional','P_empirical','P_conditional']}
    lock,trials=choose(banks,y,np.array(read(out/'fit_scales.json')['scale']))
    lock.update(fit_origin_sha256=a.fingerprint(data.hours['probability_fit']),selection_origin_sha256=a.fingerprint(h),
        source_model=MODEL,input_manifest_sha256=sha(data.root/'input_manifest.json'),model_hashes={str(p.relative_to(out)):sha(p) for p in (out/'models').rglob('parameters.json')})
    write(out/'selection_lock.json',lock);csv(out/'selection_trials.csv',trials)
    for role in ['probability_selection']:
        q,pp=selected(banks,lock);folder=out/'predictions'/role;save(folder/'Q_selected.npy',q);save(folder/'P_selected.npy',pp)


def evaluate(data,out,cfg,roles=None,bootstrap_roles=None):
    require_kaggle(data.root)
    transfer=roles is not None
    roles=['probability_selection','retrospective_audit'] if roles is None else list(roles)
    bootstrap_roles=['retrospective_audit'] if bootstrap_roles is None else list(bootstrap_roles)
    tables={k:[] for k in ['quantile_metrics','probability_metrics','probability_comparison','reliability','point_metrics','rain_contingency','missing_metrics','physical_checks','non_improvements','paired_CI','bootstrap_index']}
    for role in roles:
        h,point,y=data.load(role);print('EVALUATE '+role+'; no selection changes',flush=True)
        folder=out/'predictions'/role
        qs={name:np.load(folder/(name+'.npy'),allow_pickle=False) for name in ['Q_empirical','Q_conditional_raw','Q_conditional','Q_selected']}
        ps={name:np.load(folder/(name+'.npy'),allow_pickle=False) for name in ['P_empirical','P_conditional_raw','P_conditional','P_selected']}
        for dimension,label,keep,ls,gs in scores.strata(h):
            for c,target in enumerate(cfg['channels']):
                yy=y[keep,ls,c,gs]
                for name,q in qs.items():
                    qq=q[keep,ls,c,gs,:];metric=scores.quantile_scores(qq,yy)
                    for field in ['pinball','strict_coverage','weak_coverage']:
                        values=metric.pop(field)
                        if field=='pinball':metric['pinball_mean']=float(np.mean(values))
                        for alpha,value in zip(ALPHAS,values):metric[field+'_'+str(alpha)]=value
                    row=dict(role=role,model=name,target=target,dimension=dimension,stratum=label,unit=cfg['units'][c],**metric)
                    tables['quantile_metrics'].append(row)
                tables['point_metrics'].append(dict(role=role,model='M0',target=target,dimension=dimension,stratum=label,**a.v.continuous(point[keep,ls,c,gs],yy)))
            for name,pp in ps.items():
                for k,key in enumerate(EVENTS):
                    prob=pp[keep,ls,gs,k];truth=event(y[keep,ls,4,gs],key);mask=np.isfinite(prob)
                    fields=dict(role=role,model=name,event=key,dimension=dimension,stratum=label,universe=int(prob.size),available=int(mask.sum()),abstained=int((~mask).sum()))
                    if mask.any():
                        metric,rel=scores.binary_scores(prob[mask],truth[mask]);tables['probability_metrics'].append(dict(**fields,**metric))
                        tables['reliability'].extend(dict(**fields,**r) for r in rel)
                        baseline=ps['P_empirical'][keep,ls,gs,k];matched=mask&np.isfinite(baseline)
                        if matched.any():
                            bs=float(np.mean((prob[matched]-truth[matched])**2));b0=float(np.mean((baseline[matched]-truth[matched])**2))
                            tables['probability_comparison'].append(dict(**fields,matched_N=int(matched.sum()),Brier=bs,baseline_Brier=b0,Brier_delta=bs-b0,
                                Brier_skill=1-bs/b0 if b0 else None,status='EXPERIMENTAL' if b0 else 'NOT_AVAILABLE_ZERO_BASELINE_DENOMINATOR'))
                            if bs>b0:tables['non_improvements'].append(dict(role=role,model=name,target=key,dimension=dimension,stratum=label,Brier_delta=bs-b0))
                        for mk in ['ROC_AUC','AP']:
                            if metric[mk] is None:tables['missing_metrics'].append(dict(**fields,metric=mk,reason='single_class/no_positive',status='NOT_AVAILABLE'))
                    else:
                        tables['probability_metrics'].append(dict(**fields,N=0,Brier=None,ROC_AUC=None,AP=None,ECE=None,status='NOT_AVAILABLE'))
                        tables['missing_metrics'].append(dict(**fields,metric='probability_scores',reason='fit_support_or_score_abstention',status='NOT_AVAILABLE'))
            for q in [.1,1,5,10]:tables['rain_contingency'].append(dict(role=role,model='M0',dimension=dimension,stratum=label,q=q,**a.v.rain(point[keep,ls,4,gs],y[keep,ls,4,gs],q)))
        for name,q in qs.items():tables['physical_checks'].append(dict(role=role,model=name,quantile_crossings=int((np.diff(q,axis=-1)<0).sum()),negative_tp=int((q[:,:,4]<0).sum()),negative_ssr=int((q[:,:,5]<0).sum()),Td_above_T=int((q[:,:,1]>q[:,:,0]).sum()),STR_signed=True))
        if role in bootstrap_roles:paired(h,y,qs,ps,out,cfg,tables,role=role if transfer else None)
    frame=pd.DataFrame(tables['quantile_metrics'])
    for target in cfg['channels']:
        sub=frame[(frame.target==target)&(frame.dimension=='lead_group')]
        for role in roles:
            b=sub[(sub.role==role)&(sub.model=='Q_empirical')].set_index('stratum')
            for _,r in sub[(sub.role==role)&(sub.model!='Q_empirical')].iterrows():
                if r.pinball_mean>b.loc[r.stratum,'pinball_mean']:tables['non_improvements'].append(dict(role=role,model=r.model,target=target,stratum=r.stratum,pinball_delta=r.pinball_mean-b.loc[r.stratum,'pinball_mean']))
    for name,rows in tables.items():csv(out/(name+'.csv'),rows if rows else [dict(status='NOT_AVAILABLE',reason='no applicable rows')])
    if transfer:
        for role in roles:render(out,cfg,role=role,append=True)
    else:render(out,cfg)


def paired(h,y,qs,ps,out,cfg,tables,role=None):
    """Origin loss sums, moving calendar blocks; no row iid or quantile CRPS."""
    for group,(s,z) in a.e.GROUPS.items():
        for c,target in enumerate(cfg['channels']):
            aa=pinball(qs['Q_selected'][:,s:z,c],y[:,s:z,c]).mean(-1);bb=pinball(qs['Q_empirical'][:,s:z,c],y[:,s:z,c]).mean(-1)
            sums=np.c_[np.full(len(h),aa.shape[1]*18),aa.sum((1,2)),bb.sum((1,2))]
            save_blocks(h,sums,out,cfg,tables,dict(**({'role':role} if role else {}),metric='pinball',target=target,group=group))
        for k,key in enumerate(EVENTS):
            p=ps['P_selected'][:,s:z,:,k];b=ps['P_empirical'][:,s:z,:,k];mask=np.isfinite(p)&np.isfinite(b);truth=event(y[:,s:z,4],key)
            aa=np.where(mask,(p-truth)**2,0);bb=np.where(mask,(b-truth)**2,0)
            sums=np.c_[mask.sum((1,2)),aa.sum((1,2)),bb.sum((1,2))]
            save_blocks(h,sums,out,cfg,tables,dict(**({'role':role} if role else {}),metric='Brier',target=key,group=group))


def save_blocks(h,sums,out,cfg,tables,fields):
    day=h//24;length=int(day.max()-day.min()+1)
    if np.any(np.diff(np.unique(day))!=1):raise ValueError('Calendar gaps: explicit segmentation needed')
    daily=np.zeros((length,3));np.add.at(daily,day-day.min(),sums)
    cum=np.vstack([np.zeros(3),daily.cumsum(0)])
    for days in cfg['bootstrap_days']:
        key='/'.join(map(str,fields.values()))+'/'+str(days);seed=a.stable_seed(cfg,key)
        starts=np.arange(int(day.min()),int(day.max())-days+2,dtype=np.int64);draws=np.empty((0,0),int);delta=np.empty(0)
        if length>=2*days:
            blocks=cum[days:]-cum[:-days];draws=np.random.default_rng(seed).integers(0,len(blocks),size=(cfg['bootstrap_replicates'],int(np.ceil(length/days))))
            total=blocks[draws].sum(1)
            with np.errstate(divide='ignore',invalid='ignore'):delta=(total[:,1]-total[:,2])/total[:,0]
        valid=delta[np.isfinite(delta)];bounds=np.percentile(valid,[2.5,97.5]) if len(valid) else [None,None]
        path=out/'bootstrap'/(a.hashlib.sha256(key.encode()).hexdigest()[:20]+'.npz');path.parent.mkdir(exist_ok=True)
        np.savez_compressed(path,delta=delta,draw_indices=draws,block_start_days=starts)
        tables['paired_CI'].append(dict(**fields,days=days,lower=bounds[0],upper=bounds[1],defined=len(valid),undefined=len(delta)-len(valid),nominal_unadjusted=True,seed=seed,status='EXPERIMENTAL' if len(valid) else 'NOT_AVAILABLE'))
        tables['bootstrap_index'].append(dict(**fields,days=days,path=str(path.relative_to(out)),sha256=sha(path)))


def render(out,cfg,role='retrospective_audit',append=False):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    frame=pd.read_csv(out/'quantile_metrics.csv');index=[]
    if append and (out/'figure_index.csv').exists():index=pd.read_csv(out/'figure_index.csv').to_dict('records')
    fig,axes=plt.subplots(2,4,figsize=(14,7));axes=axes.ravel()
    for c,target in enumerate(cfg['channels']):
        for name in ['Q_empirical','Q_conditional','Q_selected']:
            d=frame[(frame.role==role)&(frame.target==target)&(frame.model==name)&(frame.dimension=='lead')]
            axes[c].plot(d.stratum.astype(int),d.pinball_mean,label=name)
        axes[c].set(title=target,xlabel='Lead(h)',ylabel='Mean pinball '+cfg['units'][c]);axes[c].legend(fontsize=6)
    axes[-1].axis('off');fig.suptitle(cfg.get('id',ID)+' '+role+' | finite quantiles; CRPS unavailable');fig.tight_layout()
    suffix='_'+role if append else ''
    path=out/('figures/pinball'+suffix+'.png');path.parent.mkdir(exist_ok=True);fig.savefig(path,dpi=300);plt.close(fig)
    index.append(dict(path=path.relative_to(out).as_posix(),source='quantile_metrics.csv',source_sha256=sha(out/'quantile_metrics.csv'),caption='All controls and selected quantiles, exposed diagnostic/exploratory only, no operational claim',dpi=300))
    rel=pd.read_csv(out/'reliability.csv',low_memory=False);fig,axes=plt.subplots(1,5,figsize=(16,3.5))
    for k,key in enumerate(EVENTS):
        d=rel[(rel.role==role)&(rel.event==key)&(rel.dimension=='lead_group')&(rel.model=='P_selected')]
        for group,g in d.groupby('stratum'):axes[k].plot(g.mean_probability,g.event_frequency,marker='o',label=group)
        axes[k].plot([0,1],[0,1],'--',color='gray');axes[k].set(title=key,xlabel='Forecast probability',ylabel='Observed frequency');axes[k].legend(fontsize=6)
    path=out/('figures/reliability'+suffix+'.png')
    fig.suptitle('Selected rain '+role+' | supported cells only; missing events abstain');fig.tight_layout();fig.savefig(path,dpi=300);plt.close(fig)
    index.append(dict(path=path.relative_to(out).as_posix(),source='reliability.csv',source_sha256=sha(out/'reliability.csv'),caption='Fixed10-bin reliability on supported matched cells only, availability reported separately',dpi=300));csv(out/'figure_index.csv',index)


def budget(root):
    if time.time()>float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+3600)):raise a.e.Pause('Session deadline; checkpoint same run')
    if shutil.disk_usage(root).free<1024**3:raise a.e.Pause('Disk safety reserve; checkpoint same run')


def software_tests(root):return subprocess.run([sys.executable,'-m','pytest','-q','tests/test_surface_l8_probability.py','tests/test_surface_probability.py'],cwd=root,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)


def worker(root,run_id,stage,checkpoint=None):
    from pipelines.weather import surface_artifacts as transport
    root=Path(root).resolve();require_kaggle(root);a.verify_files(root);cfg=read(root/'config.json')
    if not run_id.startswith(ID+'_') or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in run_id):raise ValueError('Run identity')
    out=root/'runs'/run_id
    if stage=='restore':
        transport.restore_checkpoint(checkpoint,out,input_manifest=root/'input_manifest.json',config=root/'config.json')
        if read(out/'preflight.json')['run_id']!=run_id:raise ValueError('Checkpoint run differs')
        return
    out.mkdir(parents=True,exist_ok=True)
    if stage=='checkpoint':
        print(json.dumps(transport.checkpoint(out,checkpoint,input_manifest=root/'input_manifest.json',config=root/'config.json')));return
    if stage=='package':
        a.verify_files(out,'experiment_manifest.json')
        from training.weather_ai_surface.ai_mos_oof import archive_tree
        archive_tree(out,root.parent/'weather_ai_surface_l8_probability_results.zip');return
    if (out/'experiment_manifest.json').exists():
        a.verify_files(out,'experiment_manifest.json');print('Completed run sealed; use package, no refit',flush=True);return
    if a.check_commit(out,stage):return
    previous=dict(fit='preflight',predict_selection='fit',select='predict_selection',predict_audit='select',evaluate='predict_audit',seal='evaluate')
    if stage in previous and not a.check_commit(out,previous[stage]):raise ValueError('Preceding stage missing')
    begin=time.perf_counter()
    try:
        budget(root);data=Data(root)
        if stage=='preflight':
            import psutil
            required=3*cfg['expected_output_bytes']+2*1024**3
            resource=dict(ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage(root).free,required_ram=8*1024**3,required_free_disk=required,actual_peak=None)
            write(out/'resources.json',resource);print(json.dumps(resource),flush=True)
            if resource['ram']<resource['required_ram'] or resource['free_disk']<required:raise a.e.Pause('Insufficient measured post-install resources; no scope reduction')
            test=software_tests(root);(out/'test_log.txt').write_text(test.stdout,encoding='utf-8');print(test.stdout,flush=True)
            if test.returncode:raise RuntimeError('Fixture software tests failed')
            for name in ['config.json','binding.json','input_manifest.json','PROTOCOL.md']:
                shutil.copy2(root/name,out/name)
            shutil.copytree(root/'inputs',out/'inputs',dirs_exist_ok=True)
            for name in SOURCE+['requirements.txt']:
                dest=out/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
            write(out/'preflight.json',dict(run_id=run_id,input_sha256=sha(root/'input_manifest.json'),config_sha256=sha(root/'config.json')))
            # Fit-only support gates; audit labels never decide a fit/selection gate.
            h,p,y=data.load('probability_fit');sup,cont=input_qc_fit_only(p,y,h,cfg)
            csv(out/'fit_support.csv',sup);csv(out/'quantile_fit_support.csv',cont)
            write(out/'environment.json',dict(python=sys.version,platform=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','scipy','matplotlib']},threads=cfg['threads'],available_at=None))
        elif stage=='fit':fit(data,out,cfg)
        elif stage=='predict_selection':predict_roles(data,out,cfg,['probability_selection'])
        elif stage=='select':select(data,out,cfg)
        elif stage=='predict_audit':predict_roles(data,out,cfg,['probability_fit','retrospective_audit'])
        elif stage=='evaluate':evaluate(data,out,cfg)
        elif stage=='seal':
            lock=read(out/'selection_lock.json')
            write(out/'scientific_receipt.json',dict(status='PROBABILISTIC_COMPLETE_PENDING_ACCEPTANCE',source_model=MODEL,run_id=run_id,
                input_manifest_sha256=sha(root/'input_manifest.json'),selection_lock_sha256=sha(out/'selection_lock.json'),
                fit_origins=len(data.hours[ROLES[0]]),selection_origins=len(data.hours[ROLES[1]]),audit_origins=len(data.hours[ROLES[2]]),
                final_transfer_accepted=False,operational_approval=False,CRPS=None))
            (out/'methods_report.md').write_text((root/'PROTOCOL.md').read_text(encoding='utf-8'),encoding='utf-8')
            (out/'results_report.md').write_text('EXPERIMENTAL: actual metric CSVs and all regressions retained.\nGO offline post-run acceptance only.\n'
                'NO-GO operational/final-model transfer. Exposed retrospective2023 audit, no prospective holdout.\n'
                'Finite quantiles/exceedances: CRPS NOT_AVAILABLE. Abstention is NaN, never zero.\n'
                'Empirical/isotonic fits have no epoch learning curves; model knots/trials are archived.\n'
                'Rain days/blocks are support proxies, not certified independent samples. available_at/true peak NOT_AVAILABLE.\n',encoding='utf-8')
            write(out/'next_gate.json',dict(status='PREPARE_ONLY_AFTER_ACCEPTANCE',final_model='frozen final L8_neighbor3seed mean; no automatic prefix-to-final transfer',
                transfer_checks=['same features/units','frozen parameters','matched final diagnostic outputs','no reselection on exposed historical years'],
                operational_input=['actual available_at','8 consecutive6h state windows','units/QC/domain equivalence','abstain on missing/late states','independent prospective verification'],production_change=False))
        else:raise ValueError('Unknown stage')
        write(out/'runtime'/f'{stage}.json',dict(seconds=time.perf_counter()-begin,at_utc=pd.Timestamp.now(tz='UTC').isoformat()))
        a.commit(out,stage)
        if stage=='seal':write(out/'experiment_manifest.json',dict(id=ID,run_id=run_id,files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()}))
    except BaseException as error:
        write(out/'failures'/f'{time.time_ns()}.json',dict(stage=stage,error=type(error).__name__,message=str(error),complete=False));raise


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--run-id',required=True)
    parser.add_argument('--stage',required=True);parser.add_argument('--checkpoint',type=Path);args=parser.parse_args()
    try:worker(args.root,args.run_id,args.stage,args.checkpoint)
    except a.e.Pause as ex:print(str(ex),flush=True);raise SystemExit(75)


if __name__=='__main__':main()

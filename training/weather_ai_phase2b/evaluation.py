"""Kaggle-only evaluation, origin-block uncertainty, 300-DPI figures and export.

Every table is derived from persisted forecasts and frozen references, every
figure from CSV. Sparse quantiles are never presented as a full distribution.
"""
from __future__ import annotations
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pandas as pd

from training.weather_ai_baseline.experiment import require_kaggle, SPLITS
from training.weather_ai_baseline.evaluation import continuous, rain_scores, block_bootstrap, rain_block_comparison, GROUPS
from weather_ai.phase2 import pipeline as base
from weather_ai.phase2b.pipeline import EXPERIMENT, BASE_REL, REG_REL, FOLDER


def save(path,rows):
    df=rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows)
    df.to_csv(path,index=False,float_format='%.15g')


def reliability(y,p,bins=10):
    y=np.asarray(y,dtype=float).ravel();p=np.asarray(p,dtype=float).ravel()
    if y.shape!=p.shape or not len(y) or not np.isfinite(p).all() or np.any((p<0)|(p>1)) or not np.isin(y,[0,1]).all():
        raise ValueError('Invalid probability cohort')
    ids=np.minimum((p*bins).astype(int),bins-1);rows=[];ece=0.
    for b in range(bins):
        mask=ids==b;n=int(mask.sum());mean=float(p[mask].mean()) if n else np.nan;freq=float(y[mask].mean()) if n else np.nan
        if n:ece+=n/len(y)*abs(mean-freq)
        rows.append(dict(bin=b,bin_left=b/bins,bin_right=(b+1)/bins,N=n,mean_probability=mean,event_frequency=freq,
            events=int(y[mask].sum()),status='VERIFIED' if n else 'NOT_AVAILABLE',reason='' if n else 'empty bin'))
    return rows,ece


def event_scores(y,positive,q):
    r=rain_scores(np.asarray(y)>=q,np.asarray(positive),.5)
    r['threshold_mm_6h']=q
    r['Precision']=1-r['FAR'] if np.isfinite(r['FAR']) else np.nan
    r['Recall']=r['POD'];r['event_frequency']=r['events']/r['N'] if r['N'] else np.nan
    return r


def ssr_validity(y,p):
    a=np.asarray(p);neg=a<0;n=int(neg.sum());count=a.size
    return dict(**continuous(y,p),negative_count=n,negative_rate=n/count if count else np.nan,
        mean_negative_magnitude=float(-a[neg].mean()) if n else np.nan,
        total_negative_magnitude=float(-a[neg].sum()),minimum=float(a.min()) if count else np.nan,
        reference_negative_count=int((np.asarray(y)<0).sum()),
        negative_magnitude_status='VERIFIED' if n else 'NOT_AVAILABLE',
        negative_magnitude_reason='' if n else 'no negative forecasts; conditional mean undefined')


def load_arrays(root,out,split):
    original=Path(root)/BASE_REL/'predictions';pred=Path(out)/'predictions'
    baseline=original if original.is_dir() else Path(out)/'frozen_baseline'
    ref=np.load(baseline/f'reference_{split}.npy',mmap_mode='r',allow_pickle=False)
    point={n:np.load(baseline/f'{key}__{split}.npy',mmap_mode='r',allow_pickle=False)[:,:,4,:]
        for n,key in [('B0','B0'),('B0_daily','B0_daily'),('B1','B1'),('R0','B2_selected')]}
    point['R2']=np.load(pred/f'R2__{split}.npy',mmap_mode='r',allow_pickle=False)
    quant=np.load(pred/f'R3_quantile__{split}.npy',mmap_mode='r',allow_pickle=False)
    point['R3_median']=quant[...,1]
    ssr={'S0':np.load(baseline/f'B2_selected__{split}.npy',mmap_mode='r',allow_pickle=False)[:,:,5,:]}
    ssr['S1_clamp']=np.maximum(ssr['S0'],0)
    for name in ('S2','S3'):ssr[name]=np.load(pred/f'{name}__{split}.npy',mmap_mode='r',allow_pickle=False)
    probability={n:np.load(pred/f'{key}__{split}.npy',mmap_mode='r',allow_pickle=False)
        for n,key in [('R1_raw','R1_raw_probability'),('R1_sigmoid','R1_sigmoid_probability'),('R1','R1_probability')]}
    probability['B1_probability']=np.load(baseline/f'B1_rain_probability__{split}.npy',mmap_mode='r',allow_pickle=False)
    return ref,point,ssr,probability,quant


def aggregate(root,out,destination):
    require_kaggle()
    root=Path(root);out=Path(out);dst=Path(destination);dst.mkdir(parents=True,exist_ok=True)
    config=base.read(out/'config.json');registry=base.read(out/'models/model_registry.json')
    tables={n:[] for n in ['model_comparison','rain_event_metrics','rain_intensity_metrics','ssr_validity_metrics',
        'reliability','brier_scores','quantile_metrics','stratified_metrics','rain_distribution',
        'case_forecasts','ssr_error_distribution','probability_contract_checks','stratified_event_metrics','stratified_brier_scores']}
    moments={};prob_moments={}
    season_map={12:'DJF',1:'DJF',2:'DJF',3:'MAM',4:'MAM',5:'MAM',6:'JJA',7:'JJA',8:'JJA',9:'SON',10:'SON',11:'SON'}
    for split in SPLITS:
        ref,point,ssr,probability,quant=load_arrays(root,out,split)
        origins=pd.read_parquet(out/f'predictions/origins_{split}.parquet').origin_hour.to_numpy()
        valid=origins[:,None]+np.arange(1,61)[None,:]*6
        dates=pd.to_datetime(valid.ravel()*3600,unit='s',utc=True)
        month=dates.strftime('%Y-%m').to_numpy().reshape(len(origins),60)
        season=np.array([season_map[m] for m in dates.month]).reshape(len(origins),60)
        hour=(valid%24).astype(int)
        y=np.asarray(ref[:,:,4,:]);ys=np.asarray(ref[:,:,5,:])
        for q in config['rain_thresholds']:
            tables['rain_distribution'].append(dict(split=split,threshold_mm_6h=q,N=y.size,events=int((y>=q).sum()),
                event_frequency=float((y>=q).mean()),unit='1',status='VERIFIED'))
        for name,p in probability.items():
            if p.shape!=(*y.shape,4) or not np.isfinite(p).all() or np.any((p<0)|(p>1)):raise ValueError('Probability shape/range')
            crossing=int(np.any(np.diff(p,axis=-1)>1e-7,axis=-1).sum())
            if name in ('R1','B1_probability') and crossing:raise ValueError('Exceedance probabilities cross')
            tables['probability_contract_checks'].append(dict(split=split,model=name,N=y.size,crossing_count=crossing,
                crossing_rate=crossing/y.size,status='VERIFIED',unit='1'))
        if np.any(np.diff(quant,axis=-1)<0) or np.any(quant<0):raise ValueError('Quantile contract')
        # Individually score every lead and also the predeclared grouped leads.
        spans=[('individual_lead',k,k+1,(k+1)*6) for k in range(60)]+[(g,a,b,None) for g,(a,b) in GROUPS.items()]
        for group,a,b,lead in spans:
            common=dict(split=split,lead_group=group,lead_hours=lead,experiment_id=EXPERIMENT,dataset_version=config['dataset'])
            yg=y[:,a:b];sg=ys[:,a:b]
            for name,p in point.items():
                pg=np.asarray(p[:,a:b],dtype=float)
                tables['model_comparison'].append(dict(**common,model=name,target='tp',unit='mm/6h',**continuous(yg,pg)))
                if lead is None:
                    for lo,hi in zip([0,.1,1,5,10],[.1,1,5,10,np.inf]):
                        mask=(yg>=lo)&(yg<hi)
                        tables['rain_intensity_metrics'].append(dict(**common,model=name,target='tp',unit='mm/6h',lower_mm_6h=lo,upper_mm_6h=hi,**continuous(yg[mask],pg[mask])))
                    if split=='test':moments[('tp',name,group)]=(np.abs(pg-yg).mean(axis=(1,2)),np.square(pg-yg).mean(axis=(1,2)))
                for q in config['rain_thresholds']:
                    tables['rain_event_metrics'].append(dict(**common,model=name,probability_contract='NOT_AVAILABLE; point-threshold decision only',
                        decision_cutoff=q,**event_scores(yg,pg>=q,q)))
            for name,p in ssr.items():
                pg=np.asarray(p[:,a:b],dtype=float)
                row=dict(**common,model=name,target='ssr',unit='J m-2/6h',dimension='lead',key=lead if lead is not None else group,**ssr_validity(sg,pg))
                tables['ssr_validity_metrics'].append(row)
                tables['model_comparison'].append(dict(**common,model=name,target='ssr',unit='J m-2/6h',**continuous(sg,pg)))
                if split=='test' and lead is None:moments[('ssr',name,group)]=(np.abs(pg-sg).mean(axis=(1,2)),np.square(pg-sg).mean(axis=(1,2)))
            for name,p in probability.items():
                for qi,q in enumerate(config['rain_thresholds']):
                    pg=np.asarray(p[:,a:b,:,qi],dtype=float);obs=yg>=q
                    cutoff=registry['decision_cutoffs'][qi] if name=='R1' else .5
                    tables['rain_event_metrics'].append(dict(**common,model=name,probability_contract='exceedance probability',decision_cutoff=cutoff,
                        **event_scores(yg,pg>=cutoff,q)))
                    rel,ece=reliability(obs,pg,config['reliability_bins'])
                    clim=np.asarray(probability['B1_probability'][:,a:b,:,qi],dtype=float)
                    bs=float(np.square(pg-obs).mean());b0=float(np.square(clim-obs).mean())
                    tables['brier_scores'].append(dict(**common,model=name,threshold_mm_6h=q,Brier_Score=bs,
                        Brier_Skill_Score=1-bs/b0 if b0 else np.nan,Brier_baseline=b0,ECE=ece,N=obs.size,events=int(obs.sum()),
                        event_frequency=float(obs.mean()),unit='1',status='VERIFIED' if b0 else 'NOT_AVAILABLE',reason='' if b0 else 'zero Brier baseline'))
                    if lead is None:
                        tables['reliability'] += [dict(**common,model=name,threshold_mm_6h=q,unit='1',**r) for r in rel]
                        if split=='test':prob_moments[(name,q,group)]=np.square(pg-obs).mean(axis=(1,2))
            for qi,alpha in enumerate(config['quantiles']):
                pg=quant[:,a:b,:,qi];e=yg-pg
                tables['quantile_metrics'].append(dict(**common,model='R3',quantile=alpha,N=yg.size,
                    pinball_loss=float(np.maximum(alpha*e,(alpha-1)*e).mean()),coverage=float((yg<=pg).mean()),
                    coverage_error=float((yg<=pg).mean()-alpha),unit='mm/6h for pinball; 1 for coverage',status='VERIFIED'))
        # Temporal and spatial breakdowns; calendar bins are not local climate seasons.
        for dim,labels in [('hour',hour),('month',month),('season',season)]:
            for key in sorted(set(labels.ravel())):
                mask=labels==key
                for name,p in ssr.items():
                    tables['ssr_validity_metrics'].append(dict(split=split,model=name,target='ssr',unit='J m-2/6h',dimension=dim,key=key,
                        lead_group='all',lead_hours=None,experiment_id=EXPERIMENT,dataset_version=config['dataset'],**ssr_validity(ys[mask],p[mask])))
                for name,p in point.items():
                    tables['stratified_metrics'].append(dict(split=split,model=name,target='tp',dimension=dim,key=key,unit='mm/6h',**continuous(y[mask],p[mask])))
                for qi,q in enumerate(config['rain_thresholds']):
                    prob=probability['R1'][...,qi][mask];obs=y[mask]>=q
                    clim=probability['B1_probability'][...,qi][mask]
                    tables['stratified_event_metrics'].append(dict(split=split,model='R1',dimension=dim,key=key,
                        **event_scores(y[mask],prob>=registry['decision_cutoffs'][qi],q)))
                    tables['stratified_brier_scores'].append(dict(split=split,model='R1',dimension=dim,key=key,threshold_mm_6h=q,
                        N=obs.size,events=int(obs.sum()),Brier_Score=float(np.square(prob-obs).mean()),
                        Brier_baseline=float(np.square(clim-obs).mean()),unit='1',status='VERIFIED'))
        for grid in range(18):
            for name,p in ssr.items():
                tables['ssr_validity_metrics'].append(dict(split=split,model=name,target='ssr',unit='J m-2/6h',dimension='grid',key=grid,
                    lead_group='all',lead_hours=None,experiment_id=EXPERIMENT,dataset_version=config['dataset'],**ssr_validity(ys[:,:,grid],p[:,:,grid])))
            for name,p in point.items():
                tables['stratified_metrics'].append(dict(split=split,model=name,target='tp',dimension='grid',key=grid,unit='mm/6h',**continuous(y[:,:,grid],p[:,:,grid])))
            for qi,q in enumerate(config['rain_thresholds']):
                prob=probability['R1'][:,:,grid,qi];obs=y[:,:,grid]>=q
                clim=probability['B1_probability'][:,:,grid,qi]
                tables['stratified_event_metrics'].append(dict(split=split,model='R1',dimension='grid',key=grid,
                    **event_scores(y[:,:,grid],prob>=registry['decision_cutoffs'][qi],q)))
                tables['stratified_brier_scores'].append(dict(split=split,model='R1',dimension='grid',key=grid,threshold_mm_6h=q,
                    N=obs.size,events=int(obs.sum()),Brier_Score=float(np.square(prob-obs).mean()),
                    Brier_baseline=float(np.square(clim-obs).mean()),unit='1',status='VERIFIED'))
        if split=='test':
            for name,p in ssr.items():
                hist,edges=np.histogram((p-ys).ravel(),bins=np.linspace(-5e6,5e6,101))
                under=int(((p-ys)<edges[0]).sum());over=int(((p-ys)>edges[-1]).sum())
                tables['ssr_error_distribution'] += [dict(split=split,model=name,bin_left=lo,bin_right=hi,count=int(n),underflow=under,overflow=over,unit='J m-2/6h') for lo,hi,n in zip(edges,edges[1:],hist)]
            for name,p in point.items():
                for oi in (0,len(origins)-1):
                    for k in range(60):tables['case_forecasts'].append(dict(split=split,model=name,origin_hour=origins[oi],lead_hours=(k+1)*6,
                        valid_hour=origins[oi]+(k+1)*6,grid=0,reference=y[oi,k,0],forecast=p[oi,k,0],unit='mm/6h'))
        print('Aggregated Phase 2B',split,flush=True)
    for name,rows in tables.items():save(dst/(name+'.csv'),rows)
    # Pooled horizons from saved arrays; H metrics are not the terminal-lead metric.
    horizon=[]
    for split in SPLITS:
        ref,point,ssr,probability,quant=load_arrays(root,out,split)
        for h in (1,4,12,28,60):
            for name,p in probability.items():
                for qi,q in enumerate(config['rain_thresholds']):
                    obs=ref[:,:h,4,:]>=q
                    horizon.append(dict(split=split,model=name,H=h,threshold_mm_6h=q,N=obs.size,
                        Brier_Score=float(np.square(p[:,:h,:,qi]-obs).mean()),unit='1',status='VERIFIED'))
    save(dst/'brier_by_horizon.csv',horizon)
    # Scientific contrasts keep complete origins intact inside calendar blocks.
    stats=[];origins=pd.read_parquet(out/'predictions/origins_test.parquet').origin_hour.to_numpy()
    for target,pairs in [('tp',[('R2','R0'),('R2','B0_daily'),('R3_median','R0')]),
                         ('ssr',[('S1_clamp','S0'),('S2','S0'),('S3','S0')])]:
        for model,baseline in pairs:
            for group in GROUPS:
                a,aa=moments[(target,model,group)];b,bb=moments[(target,baseline,group)]
                for days in config['bootstrap_block_days']:
                    for row in block_bootstrap(origins,a,aa,b,bb,days,config['bootstrap_replicates'],config['seed']):
                        stats.append(dict(split='test',target=target,unit='mm/6h' if target=='tp' else 'J m-2/6h',
                            model=model,baseline=baseline,lead_group=group,threshold_mm_6h=None,
                            N=len(origins)*(GROUPS[group][1]-GROUPS[group][0])*18,**row))
    ref,point,ssr,probs,quant=load_arrays(root,out,'test')
    for group,(a,b) in GROUPS.items():
        for qi,q in enumerate(config['rain_thresholds']):
            forecast=probs['R1'][:,a:b,:,qi]>=registry['decision_cutoffs'][qi]
            for baseline in ('R0','B0_daily','B1'):
                old=point[baseline][:,a:b]>=q
                for days in config['bootstrap_block_days']:
                    for row in rain_block_comparison(origins,ref[:,a:b,4,:]>=q,forecast,old,.5,days,config['bootstrap_replicates'],config['seed']):
                        stats.append(dict(split='test',target='tp',model='R1',baseline=baseline,lead_group=group,threshold_mm_6h=q,**row))
            # Same origin-block bootstrap helper on scalar Brier losses. Rename
            # the MAE placeholder and remove the unused RMSE contrast explicitly.
            for name,baseline in [('R1_sigmoid','R1_raw'),('R1','R1_sigmoid'),('R1','R1_raw'),('R1','B1_probability')]:
                loss=prob_moments[(name,q,group)];old=prob_moments[(baseline,q,group)]
                for days in config['bootstrap_block_days']:
                    row=block_bootstrap(origins,loss,loss,old,old,days,config['bootstrap_replicates'],config['seed'])[0]
                    row['metric']='Brier_Score'
                    stats.append(dict(split='test',target='tp',model=name,baseline=baseline,lead_group=group,threshold_mm_6h=q,unit='1',
                        N=len(origins)*(b-a)*18,events=int((ref[:,a:b,4,:]>=q).sum()),**row))
    save(dst/'statistical_comparison.csv',stats)
    save(dst/'ablation_results.csv',pd.DataFrame(stats).query('block_days == 30'))
    return {name:len(rows) for name,rows in tables.items()}


METRICS=[
    ('MAE','mean(abs(forecast-reference))','target unit','lower'),('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower'),
    ('Bias','mean(forecast-reference)','target unit','signed; positive=overforecast'),('MAE_skill','1-MAE_model/MAE_baseline','1','higher'),
    ('POD','hits/(hits+misses)','1','higher'),('Recall','hits/(hits+misses)','1','higher'),
    ('Precision','hits/(hits+false_alarms)','1','higher'),('FAR','false_alarms/(hits+false_alarms)','1','lower'),
    ('CSI','hits/(hits+misses+false_alarms)','1','higher'),
    ('ETS','(hits-random)/(hits+misses+false_alarms-random); random=(hits+misses)*(hits+false_alarms)/N','1','higher'),
    ('Brier_Score','mean((p-I(reference>=q))^2)','1','lower'),('Brier_Skill_Score','1-BS_model/BS_frozen_B1_probability','1','higher'),
    ('ECE','sum_bin(N_bin/N)*abs(mean_probability_bin-event_frequency_bin); 10 equal-width bins','1','lower; bin-dependent descriptive'),
    ('negative_rate','count(forecast<0)/N','1','lower'),('mean_negative_magnitude','mean(-forecast | forecast<0)','J m-2/6h','lower; no negatives => unavailable'),
    ('total_negative_magnitude','sum(-forecast | forecast<0)','J m-2/6h over cases','lower'),
    ('pinball_loss','mean(max(alpha*(y-qhat),(alpha-1)*(y-qhat)))','mm/6h','lower'),
    ('coverage','mean(y<=qhat_alpha)','1','compare to alpha; discrete atom at zero matters'),
    ('event_frequency','count(y>=threshold)/N','1','descriptive'),('CRPS','NOT_AVAILABLE; sparse quantiles/conditional mean do not specify full predictive distribution','mm/6h','lower')]


def render(out):
    require_kaggle()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(out);config=base.read(out/'config.json');index=[]
    def table(n):return pd.read_csv(out/(n+'.csv'))
    def finish(fig,name,title,sources,caption,unit):
        fig.suptitle(title+'\nDataset: '+config['dataset']+' | Model: '+EXPERIMENT+' | Split: test',fontsize=11)
        fig.text(.5,.012,caption,ha='center',va='bottom',fontsize=7,wrap=True)
        fig.tight_layout(rect=(0,.07,1,.9));fig.savefig(out/'figures'/name,dpi=300);plt.close(fig)
        index.append(dict(figure=name,title=title,source_csv=';'.join(s+'.csv' for s in sources),
            caption=caption,unit=unit,split='test',model_version=EXPERIMENT,dataset_version=config['dataset'],dpi=300,
            script='training/weather_ai_phase2b/evaluation.py:render',status='VERIFIED'))
    d=table('rain_distribution');d=d[d.split.eq('test')]
    fig,axes=plt.subplots(1,2,figsize=(10,5));axes[0].bar(d.threshold_mm_6h.astype(str),d.event_frequency);axes[0].set(xlabel='Threshold [mm/6h]',ylabel='Reference event fraction [1]')
    distribution=table('rain_intensity_metrics');distribution=distribution[distribution.split.eq('test')&distribution.model.eq('R0')&distribution.lead_group.eq('6-24h')]
    axes[1].bar(distribution.lower_mm_6h.astype(str),distribution.N);axes[1].set(xlabel='Intensity bin lower bound [mm/6h]',ylabel='Reference short-lead case count [1]')
    finish(fig,'01_rain_frequency.png','Rain distribution and event frequency',['rain_distribution','rain_intensity_metrics'],'Common origin x lead x grid cases; correlated cases are not independent storms.','1; case count')
    events=table('rain_event_metrics');es=events[events.split.eq('test')&events.model.eq('R1')&events.lead_group.eq('6-24h')]
    fig,axes=plt.subplots(1,4,figsize=(13,4))
    for ax,row in zip(axes,es.itertuples()):
        matrix=np.array([[row.correct_negatives,row.false_alarms],[row.misses,row.hits]])
        im=ax.imshow(matrix,cmap='Blues');fig.colorbar(im,ax=ax,shrink=.6)
        for (i,j),v in np.ndenumerate(matrix):ax.text(j,i,str(int(v)),ha='center',va='center',fontsize=8)
        ax.set(title=str(row.threshold_mm_6h)+' mm/6h',xlabel='Forecast event',ylabel='Reference event',xticks=[0,1],yticks=[0,1])
    finish(fig,'02_confusion.png','R1 confusion counts, leads 6–24h',['rain_event_metrics'],'Thresholds chosen on decision validation only. Counts retain all grid and lead cases.','case count')
    fig,axes=plt.subplots(1,3,figsize=(13,4))
    for ax,metric in zip(axes,['POD','CSI','ETS']):
        for q in config['rain_thresholds']:
            t=events[events.split.eq('test')&events.model.eq('R1')&events.lead_group.eq('individual_lead')&events.threshold_mm_6h.eq(q)]
            ax.plot(t.lead_hours,t[metric],label=str(q)+' mm/6h')
        ax.set(xlabel='Lead [h]',ylabel=metric+' [1]');ax.legend(fontsize=7)
    finish(fig,'03_rain_skill.png','Rain detection at every lead',['rain_event_metrics'],'Undefined ratios remain missing; see contingency counts and denominators.','1')
    fig,axes=plt.subplots(1,4,figsize=(13,4));rel=table('reliability')
    for ax,q in zip(axes,config['rain_thresholds']):
        for model in ['B1_probability','R1_raw','R1']:
            t=rel[rel.split.eq('test')&rel.model.eq(model)&rel.threshold_mm_6h.eq(q)&rel.lead_group.eq('6-24h')&rel.N.gt(0)]
            ax.plot(t.mean_probability,t.event_frequency,'o-',label=model,ms=3)
        ax.plot([0,1],[0,1],'k--');ax.set(title=str(q)+' mm/6h',xlabel='Mean probability [1]',ylabel='Observed frequency [1]');ax.legend(fontsize=6)
    finish(fig,'04_reliability.png','Short-lead reliability, fixed bins',['reliability'],'Calibration fit on separate validation origins. Empty bins omitted; bin support saved in CSV.','1')
    fig,axes=plt.subplots(1,4,figsize=(13,4));bs=table('brier_by_horizon')
    for ax,q in zip(axes,config['rain_thresholds']):
        for model in ['B1_probability','R1_raw','R1']:
            t=bs[bs.split.eq('test')&bs.model.eq(model)&bs.threshold_mm_6h.eq(q)]
            ax.plot(t.H*6,t.Brier_Score,label=model)
        ax.set(title=str(q)+' mm/6h',xlabel='Cumulative horizon [h]',ylabel='Brier Score [1]');ax.legend(fontsize=6)
    finish(fig,'05_brier.png','Brier Score across pooled horizons',['brier_by_horizon'],'H pools leads 1…H; this differs from scoring the terminal lead alone.','1')
    fig,ax=plt.subplots(figsize=(8,5));cases=table('case_forecasts');cases=cases[cases.origin_hour.eq(cases.origin_hour.min())]
    for name,g in cases.groupby('model'):ax.plot(g.lead_hours,g.forecast,label=name)
    g=cases[cases.model.eq('R0')];ax.plot(g.lead_hours,g.reference,'k--',label='reference');ax.legend(fontsize=7);ax.set(xlabel='Lead [h]',ylabel='Rain [mm/6h]')
    finish(fig,'06_rain_trace.png','First test origin, grid 0: rain prediction and reference',['case_forecasts'],'Case identity fixed before scores; examples do not establish aggregate skill.','mm/6h')
    fig,ax=plt.subplots(figsize=(8,5));t=table('rain_intensity_metrics');t=t[t.split.eq('test')&t.lead_group.eq('6-24h')]
    for name,g in t.groupby('model'):ax.plot(g.lower_mm_6h,g.Bias,'o-',label=name)
    ax.axhline(0,color='black',lw=.5);ax.legend(fontsize=7);ax.set(xlabel='Reference intensity bin lower bound [mm/6h]',ylabel='Bias [mm/6h]')
    finish(fig,'07_rain_bias.png','Short-lead bias by observed rain intensity',['rain_intensity_metrics'],'Bins [0,.1), [.1,1), [1,5), [5,10), [10,infinity). Positive bias overforecasts.','mm/6h')
    comparison=table('model_comparison');fig,axes=plt.subplots(1,2,figsize=(12,4))
    for ax,metric in zip(axes,['MAE','RMSE']):
        t=comparison[comparison.split.eq('test')&comparison.target.eq('tp')&comparison.lead_group.eq('6-24h')]
        ax.bar(t.model,t[metric]);ax.tick_params(axis='x',rotation=30);ax.set(ylabel=metric+' [mm/6h]',xlabel='Rain model')
    finish(fig,'08_model_errors.png','Rain baseline and challenger errors, leads 6–24h',['model_comparison'],'All models share frozen test cohort and six-hour accumulation intervals.','mm/6h')
    validity=table('ssr_validity_metrics');fig,axes=plt.subplots(1,3,figsize=(13,4))
    for ax,dim in zip(axes,['lead','hour','grid']):
        t=validity[validity.split.eq('test')&validity.dimension.eq(dim)]
        if dim=='lead':t=t[t.lead_group.eq('individual_lead')]
        for name,g in t.groupby('model'):
            g=g.assign(x=pd.to_numeric(g.key)).sort_values('x');ax.plot(g.x,g.negative_rate,label=name)
        ax.set(xlabel={'lead':'Lead [h]','hour':'Valid UTC hour [h]','grid':'Grid index [1]'}[dim],ylabel='Negative forecast fraction [1]');ax.legend(fontsize=6)
    finish(fig,'09_ssr_validity.png','SSR negative rate by lead, hour and grid',['ssr_validity_metrics'],'S0 frozen raw; S1 independent clamp control; S2/S3 learned nonnegative challengers. STR is unchanged.','1')
    fig,ax=plt.subplots(figsize=(8,5));t=table('ssr_error_distribution')
    for name,g in t.groupby('model'):ax.plot((g.bin_left+g.bin_right)/2/1e6,g['count'],label=name)
    ax.legend();ax.set(xlabel='SSR forecast − reference [MJ m-2/6h]',ylabel='Case count [1]')
    finish(fig,'10_ssr_errors.png','SSR residual distribution',['ssr_error_distribution'],'Fixed [-5,5] MJ/m2 bounds; underflow/overflow counts are retained in source CSV.','MJ m-2/6h')
    fig,ax=plt.subplots(figsize=(9,5));t=table('brier_scores');t=t[t.split.eq('test')&t.lead_group.eq('6-24h')]
    for name,g in t.groupby('model'):ax.plot(g.threshold_mm_6h,g.Brier_Score,'o-',label=name)
    ax.legend(fontsize=7);ax.set(xlabel='Rain threshold [mm/6h]',ylabel='Brier Score [1]')
    finish(fig,'11_ablation.png','Raw, sigmoid and coherent calibrated probability ablations',['brier_scores'],'Raw, sigmoid and projected R1 share weights; probability post-processing remains a separate contrast.','1')
    fig,ax=plt.subplots(figsize=(10,5));t=table('statistical_comparison');t=t[t.metric.eq('MAE')&t.block_days.eq(30)&t.target.eq('tp')]
    for i,row in enumerate(t.itertuples()):
        ax.plot([row.ci_low,row.ci_high],[i,i],color='C0');ax.plot(row.difference,i,'o',color='C0')
    ax.set_yticks(range(len(t)),t.model+' vs '+t.baseline+' '+t.lead_group,fontsize=7);ax.axvline(0,color='black',lw=.6);ax.set(xlabel='Paired MAE difference [mm/6h]')
    finish(fig,'12_paired_ci.png','Exploratory paired improvement uncertainty',['statistical_comparison'],'Negative favors challenger. Nominal 95% origin-block CI, 30-day blocks; 60-day sensitivity retained in CSV. No multiplicity correction.','mm/6h')
    registry=base.read(out/'models/model_registry.json')
    curves=table('learning_curves');fig,axes=plt.subplots(3,4,figsize=(14,10))
    for ax,(key,record) in zip(axes.ravel(),registry['heads'].items()):
        t=curves[curves.trial_id.eq(record['trial_id'])]
        for split,g in t.groupby('split'):ax.plot(g.iteration,g.value,label=split)
        ax.set(title=key,xlabel='Boosting round [1]',ylabel=t.metric.iloc[0]+' ['+t.unit.iloc[0]+']');ax.legend(fontsize=6)
    axes.ravel()[-1].axis('off')
    finish(fig,'13_learning_curves.png','Actual selected-head learning curves',['learning_curves'],'Objective scales differ by head and are labelled per panel. Tuning-role loss, not calibration/decision/test loss.','objective-specific; per-panel units')
    trials=table('trial_registry');fig,axes=plt.subplots(3,4,figsize=(14,10))
    for ax,(key,record) in zip(axes.ravel(),registry['heads'].items()):
        t=trials[trials.key.eq(key)]
        unit='1' if record['kind']=='binary' else 'J m-2/6h' if key.startswith('S') else 'mm/6h'
        ax.bar(t.trial_id,t.score);ax.set(title=key,ylabel='Tuning selection loss ['+unit+']');ax.tick_params(axis='x',rotation=30,labelsize=7)
    axes.ravel()[-1].axis('off')
    finish(fig,'14_hyperparameters.png','All prespecified tuning trials',['trial_registry'],'Each panel compares same-target/loss trials; do not compare numerical loss magnitudes across panels.','per-panel selection-loss units')
    save(out/'figure_index.csv',index)


def reports(root,out):
    require_kaggle();out=Path(out);config=base.read(out/'config.json')
    save(out/'metric_dictionary.csv',[dict(metric=n,formula=f,unit=u,direction=d,aggregation='same valid cohort by split/lead/group; masks never zero-filled',
        sign_convention='forecast-reference; undefined denominators numeric blank + NOT_AVAILABLE') for n,f,u,d in METRICS])
    limitations=[('prospective_confirmatory_skill','Old historical test viewed; no new prospective labels'),
        ('upper_air_causal_ablation','Verified pressure-level states missing; RQ3 is a hypothesis, not a causal result'),
        ('CRPS','Four quantiles and conditional gamma mean do not define a complete forecast distribution'),
        ('operational_available_at','Historical ERA5 final, no real delivery logs'),('multi_seed','One prespecified seed'),
        ('ECMWF_MOS_comparison','Not included; this run compares frozen independent-state baselines'),
        ('full_training_replay','Metrics/figures rerun, not a complete second training'),
        ('R2_dry_component','Trace amount below 0.1 approximated as zero in point expectation'),
        ('temporal_generalization','Validation roles cover different calendar seasons; limited rare-event support')]
    save(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in limitations])
    shutil.copy2(Path(root)/FOLDER/'PROTOCOL.md',out/'methods_report.md')
    m=pd.read_csv(out/'model_comparison.csv');m=m[m.split.eq('test')&m.lead_group.isin(GROUPS)]
    baseline=m[m.model.isin(['R0','S0'])][['target','lead_group','MAE','RMSE']]
    comparisons=m.merge(baseline,on=['target','lead_group'],suffixes=('','_baseline'),validate='many_to_one')
    comparisons['MAE_skill']=1-comparisons.MAE/comparisons.MAE_baseline
    save(out/'comparison_summary.csv',comparisons)
    # No winner chosen from test; retain non-improvements alongside gains.
    save(out/'non_improvements.csv',comparisons[comparisons.MAE_skill.le(0)])
    rain=pd.read_csv(out/'rain_event_metrics.csv')
    a=rain[rain.split.eq('test')&rain.model.eq('R1')&rain.lead_group.isin(GROUPS)]
    b=rain[rain.split.eq('test')&rain.model.eq('R0')&rain.lead_group.isin(GROUPS)]
    rain_contrast=a.merge(b,on=['lead_group','threshold_mm_6h'],suffixes=('_R1','_R0'),validate='one_to_one')
    save(out/'rain_detection_contrasts.csv',rain_contrast)
    validity=pd.read_csv(out/'ssr_validity_metrics.csv')
    grouped=validity[validity.split.eq('test')&validity.dimension.eq('lead')&validity.lead_group.isin(GROUPS)]
    text=f'''# Phase 2B — kết quả thực nghiệm

Experiment `{EXPERIMENT}`, dataset `{config['dataset']}`, report date {config['report_date']} Asia/Saigon.
**EXPERIMENTAL**: historical exploratory ERA5-final evaluation, not blind test or operational replay.

Các số thực tế nằm trong comparison_summary.csv, rain_event_metrics.csv, brier_scores.csv,
ssr_validity_metrics.csv và statistical_comparison.csv. Không chọn một global winner bằng test.
Trial selection bằng tuning validation; sigmoid bằng calibration validation riêng; cutoff bằng decision validation.
trial_registry.csv giữ mọi fit, learning_curves.csv giữ metric thực ở transformed/objective-specific scale.

R1 classification tách xác suất khỏi lượng mưa. R2 dùng calibrated occurrence×conditional positive mean,
bỏ qua trace component <0.1 mm/6h, cần đối chiếu cả intensity bias và event detection.
L2 baseline shrinkage và calendar/surface predictability là giả thuyết giải thích, không phải kết luận nhân quả.
Missing upper-air effect **NOT_AVAILABLE**: không có upper-air ablation để trả lời nhân quả RQ3.
SSR âm của unconstrained regression có thể xuất hiện vì loss không ép support; kiểm âm theo
giờ/grid/lead/tháng cùng continuous loss để đánh giá tradeoff, không chỉ đếm giá trị bị clamp.
STR có dấu và không bị chỉnh sửa. S2 inverse-square có thể đổi estimator/bias; S3 Tweedie giả định variance-power1.5.
Xem non_improvements.csv cho tất cả cases không giảm MAE, không chỉ trình bày gains.

Trước nghiệm thu phải xem reproduction.json, verification.json, failed markers, calibration class support,
contingency denominators và nominal CIs. Không có calibrated full distribution nên CRPS **NOT_AVAILABLE**.
GO tiếp tục nghiên cứu offline chỉ khi verify/reproduce/smoke PASS; NO-GO production, cảnh báo mưa lớn
hoặc blanket 15-day skill. Prospective confirmation **NOT_AVAILABLE**. MOS V14 và Agricultural RAG giữ nguyên.
'''
    # Include actual values in plain CSV text, preserving units and negative skill.
    text+='\n## Actual comparison, same test cohort\n\n```csv\n'+comparisons[['target','model','lead_group','N','MAE','RMSE','Bias','MAE_skill','unit']].to_csv(index=False)+'```\n'
    r2=comparisons[comparisons.model.eq('R2')]
    text+=f'\n**EXPERIMENTAL:** R2 có positive MAE skill ở {int(r2.MAE_skill.gt(0).sum())}/{len(r2)} lead groups so frozen R0. '
    text+=f'R1 có CSI cao hơn R0 ở {int((rain_contrast.CSI_R1>rain_contrast.CSI_R0).sum())}/{len(rain_contrast)} threshold×group cells. '
    text+='Đây là contrasts phụ thuộc nhau, không phải independent replications. Xem nominal paired CI và non-improvements trước kết luận.\n'
    text+='\n```csv\n'+grouped[['model','lead_group','N','negative_count','negative_rate','MAE','RMSE','Bias']].to_csv(index=False)+'```\n'
    text+='\nNếu detection tăng đồng thời FAR tăng, đó là tradeoff cutoff; nếu Brier không giảm, không gọi calibration tốt hơn. '
    text+='Nếu nonnegative count tốt nhưng MAE/RMSE xấu, constraint cải thiện support nhưng chưa cải thiện predictive loss. '
    text+='Không phân biệt được missing upper-air với irreducible uncertainty chỉ từ surface-only contrasts.\n'
    (out/'results_report.md').write_text(text,encoding='utf-8')


def evaluate(root,out):
    require_kaggle();root=Path(root);out=Path(out)
    if not (out/'training_complete.json').exists():raise ValueError('Training incomplete')
    base.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',stage='evaluation'))
    aggregate(root,out,out)
    curves=pd.concat([pd.read_csv(p) for p in sorted((out/'trials').glob('*/learning_curve.csv'))],ignore_index=True)
    save(out/'learning_curves.csv',curves)
    reports(root,out);render(out)
    tests=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase2b.py','-q'],cwd=root,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (out/'sources/tests.log').write_text(tests.stdout,encoding='utf-8')
    if tests.returncode:raise RuntimeError('Unit tests failed on Kaggle')
    # Full evaluation reproduction is deliberately Kaggle-only, never local.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='reproduce_',dir=out.parent) as tmp:
        tmp=Path(tmp);(tmp/'figures').mkdir()
        shutil.copy2(out/'config.json',tmp/'config.json')
        aggregate(root,out,tmp)
        reports_from=['rain_distribution','rain_event_metrics','reliability','brier_by_horizon','case_forecasts',
            'rain_intensity_metrics','model_comparison','ssr_validity_metrics','ssr_error_distribution','brier_scores','statistical_comparison']
        for n in reports_from:
            if base.sha(tmp/(n+'.csv'))!=base.sha(out/(n+'.csv')):raise ValueError('Metric reproduction failed '+n)
        for p in tmp.glob('*.csv'):
            if base.sha(p)!=base.sha(out/p.name):raise ValueError('Table reproduction failed '+p.name)
        # Figure-only sources not regenerated by aggregate() are immutable fit
        # records, copied byte-for-byte; all numerical evaluation tables rerun.
        for n in ('learning_curves.csv','trial_registry.csv'):
            shutil.copy2(out/n,tmp/n)
        (tmp/'models').mkdir();shutil.copy2(out/'models/model_registry.json',tmp/'models/model_registry.json')
        render(tmp)
        for p in (tmp/'figures').glob('*.png'):
            if base.sha(p)!=base.sha(out/'figures'/p.name):raise ValueError('Figure reproduction failed '+p.name)
    base.write(out/'reproduction.json',dict(status='VERIFIED',metric_tables_recomputed=True,figures_regenerated=14,
        byte_identical=True,raw_predictions_used=True,full_retraining='NOT_AVAILABLE'))
    base.write(out/'verification.json',dict(status='VERIFIED',tests='sources/tests.log',scope='Kaggle evaluator + metric/figure reproduction'))
    (out/'RUN_INCOMPLETE.json').unlink()


def package(root,out):
    require_kaggle();root=Path(root);out=Path(out)
    if (out/'RUN_INCOMPLETE.json').exists() or (out/'failed_run.json').exists():raise ValueError('Incomplete/failed run')
    if base.read(out/'verification.json')['status']!='VERIFIED':raise ValueError('Evaluation not verified')
    from training.weather_ai_phase2b.experiment import smoke
    base.write(out/'models/smoke_verification.json',smoke(out))
    base.capture_runtime_logs(out)
    for folder in (FOLDER,Path('training/weather_ai_phase2b')):
        shutil.copytree(root/folder,out/'sources/code_snapshot'/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in ['training/weather_ai_baseline/experiment.py','tests/test_weather_ai_phase2b.py',
        'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','kaggle/weather_ai/phase2/requirements_kaggle.txt']:
        dest=out/'sources/code_snapshot'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
    shutil.copy2(root/REG_REL,out/'sources/baseline_registry.json')
    shutil.copy2(root/'dataset_upload_manifest.json',out/'sources/input_manifest.json')
    base.write(out/'prediction_schema.json',dict(dataset=base.DATASET,experiment_id=EXPERIMENT,reference_registry='sources/baseline_registry.json',
        identity='split + origins_<split>.origin_hour + lead(6..360h) + grid(18); valid=origin+lead; interval=(valid-6h,valid]',
        point_shape='[origin,60,18]',probability_shape='[origin,60,18,4] with thresholds [.1,1,5,10]',
        quantile_shape='[origin,60,18,4] levels [.1,.5,.9,.95]',units='rain amount mm/6h; probability 1; SSR J m-2/6h',
        reference_policy='frozen Phase 2 references, retained via input registry/hash; never changed',available_at=None))
    # Retain target references in result package, so metric reproduction does not
    # depend on an external path surviving on the original Kaggle session.
    for s in SPLITS:
        for name in [f'reference_{s}.npy',f'B0__{s}.npy',f'B0_daily__{s}.npy',f'B1__{s}.npy',f'B2_selected__{s}.npy',f'B1_rain_probability__{s}.npy']:
            dest=out/'frozen_baseline'/name;dest.parent.mkdir(exist_ok=True);shutil.copy2(root/BASE_REL/'predictions'/name,dest)
    lock=base.read(out/'protocol_lock.json')
    base.write(out/'completion.json',dict(status='PHASE2B_COMPLETED',at=base.stamp(),operational_release='NOT_AVAILABLE'))
    base.write(out/'experiment_manifest.json',dict(status='PHASE2B_COMPLETED',experiment_id=EXPERIMENT,dataset_version=base.DATASET,
        baseline_registry_sha256=base.sha(root/REG_REL),code_sha256=lock['code_sha256'],files=base.files(out,exclude=('experiment_manifest.json',)),
        scope='retrospective exploratory research only; no operational release'))
    from weather_ai.phase2b.pipeline import validate_result
    validate_result(out,root)

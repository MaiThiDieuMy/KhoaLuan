"""Phase 2: recompute verification metrics from factorized raw predictions.

evaluate -> figures/reports -> reproduce -> checksum manifest. Training/selection
is frozen in experiment.py before this module sees any test forecast scores.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import textwrap
import traceback

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from training.weather_ai_baseline.experiment import (
    CHANNELS,UNITS,THRESHOLDS,MODELS,SPLITS,DATASET,VERSION,load,dump,csv,log_command,
    sha256,protection_guard,
    require_kaggle,
)

GROUPS={'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60)}
DISPLAY={'B0':'Persistence','B0_daily':'Daily persistence','B1':'Climatology','B2_selected':'LightGBM selected'}
COLORS={'B0':'#8a9199','B0_daily':'#c77700','B1':'#27846b','B2_selected':'#2166ac'}


def continuous(y,p):
    y=np.asarray(y,dtype=float).ravel(); p=np.asarray(p,dtype=float).ravel()
    if y.shape!=p.shape or not np.isfinite(y).all() or not np.isfinite(p).all():
        raise ValueError('Predictions/references must be finite and on identical cohort')
    if not len(y): return dict(N=0,MAE=np.nan,RMSE=np.nan,Bias=np.nan,status='NOT_AVAILABLE')
    error=p-y
    return dict(N=len(y),MAE=float(np.mean(np.abs(error))),RMSE=float(np.sqrt(np.mean(error**2))),
                Bias=float(error.mean()),status='VERIFIED')


def rain_scores(y,p,threshold):
    obs=np.asarray(y)>=threshold; pred=np.asarray(p)>=threshold
    if obs.shape!=pred.shape: raise ValueError('Rain cohort mismatch')
    hits=int((obs&pred).sum()); misses=int((obs&~pred).sum())
    false=int((~obs&pred).sum()); correct=int((~obs&~pred).sum()); n=obs.size
    random=(hits+misses)*(hits+false)/n if n else np.nan
    den={'POD':hits+misses,'FAR':hits+false,'CSI':hits+misses+false,
         'ETS':hits+misses+false-random}
    num={'POD':hits,'FAR':false,'CSI':hits,'ETS':hits-random}
    result=dict(N=n,hits=hits,misses=misses,false_alarms=false,correct_negatives=correct,
                events=hits+misses,threshold_mm_6h=threshold)
    for metric in den:
        result[metric]=num[metric]/den[metric] if den[metric]!=0 else np.nan
        result[f'{metric}_denominator']=den[metric]
        result[f'{metric}_status']='VERIFIED' if den[metric]!=0 else 'NOT_AVAILABLE'
        result[f'{metric}_reason']='' if den[metric]!=0 else 'zero denominator'
    return result


def block_bootstrap(origins,a_abs,a_sq,b_abs,b_sq,block_days,replicates,seed):
    """Origins are indivisible clusters containing ALL grid cells/lead steps.

    Resample non-overlapping calendar blocks with replacement. No iid row/grid
    bootstrap. Last block size is retained through weighted sums/counts.
    """
    arrays=[np.asarray(v,dtype=float) for v in (a_abs,a_sq,b_abs,b_sq)]
    if any(v.shape!=(len(origins),) for v in arrays): raise ValueError('Paired origin shape mismatch')
    block=((np.asarray(origins)-min(origins))//(24*block_days)).astype(int)
    _,ids=np.unique(block,return_inverse=True)
    nblocks=int(ids.max()+1); counts=np.bincount(ids).astype(float)
    totals=[np.bincount(ids,weights=v) for v in arrays]
    weights=np.random.default_rng(seed+block_days).multinomial(nblocks,np.full(nblocks,1/nblocks),size=replicates)
    denominator=weights@counts
    boot=[(weights@v)/denominator for v in totals]
    output=[]
    for metric,aa,bb,ba,bc in [('MAE',arrays[0].mean(),arrays[2].mean(),boot[0],boot[2]),
                            ('RMSE',np.sqrt(arrays[1].mean()),np.sqrt(arrays[3].mean()),np.sqrt(boot[1]),np.sqrt(boot[3]))]:
        delta=ba-bc; low,high=np.quantile(delta,[.025,.975])
        output.append(dict(metric=metric,model_metric=float(aa),baseline_metric=float(bb),difference=float(aa-bb),
            relative_improvement=float(1-aa/bb) if bb else np.nan,ci_low=float(low),ci_high=float(high),
            block_days=block_days,blocks=nblocks,replicates=replicates,origins=len(origins),
            nominal_ci_supports_lower_loss=bool(high<0),status='EXPERIMENTAL',
            interpretation='nominal 95% exploratory percentile CI; not multiplicity adjusted'))
    return output


def rain_block_comparison(origins,reference,model,baseline,threshold,days,replicates,seed):
    def counts(pred):
        obs=reference>=threshold; forecast=pred>=threshold
        return np.stack([(obs&forecast).sum(axis=(1,2)),(obs&~forecast).sum(axis=(1,2)),
                         (~obs&forecast).sum(axis=(1,2)),(~obs&~forecast).sum(axis=(1,2))],axis=1)
    def rates(c):
        h,m,f,cn=c.T; n=h+m+f+cn; random=(h+m)*(h+f)/n
        divide=lambda x,y:np.divide(x,y,out=np.full(np.asarray(x).shape,np.nan),where=y!=0)
        return dict(POD=divide(h,h+m),FAR=divide(f,h+f),CSI=divide(h,h+m+f),ETS=divide(h-random,h+m+f-random))
    a,b=counts(model),counts(baseline)
    block=((origins-min(origins))//(24*days)).astype(int); _,ids=np.unique(block,return_inverse=True)
    k=ids.max()+1
    aa=np.stack([np.bincount(ids,weights=a[:,i]) for i in range(4)],axis=1)
    bb=np.stack([np.bincount(ids,weights=b[:,i]) for i in range(4)],axis=1)
    w=np.random.default_rng(seed+days).multinomial(k,np.full(k,1/k),size=replicates)
    ar,br=rates(w@aa),rates(w@bb); actual_a,actual_b=rates(a.sum(axis=0)[None,:]),rates(b.sum(axis=0)[None,:])
    rows=[]
    for metric in ar:
        delta=ar[metric]-br[metric]; finite=delta[np.isfinite(delta)]
        observed=float(actual_a[metric][0]-actual_b[metric][0])
        lo,hi=np.quantile(finite,[.025,.975]) if len(finite) else (np.nan,np.nan)
        rows.append(dict(metric=metric,difference=observed,ci_low=lo,ci_high=hi,
            model_metric=float(actual_a[metric][0]),baseline_metric=float(actual_b[metric][0]),
            block_days=days,blocks=int(k),origins=len(origins),events=int((reference>=threshold).sum()),N=reference.size,
            valid_bootstrap_replicates=len(finite),replicates=replicates,
            direction='lower' if metric=='FAR' else 'higher',unit='1',
            status='EXPERIMENTAL' if np.isfinite(observed) and len(finite) else 'NOT_AVAILABLE',
            reason='' if np.isfinite(observed) and len(finite) else 'zero denominator or no finite bootstrap replicates'))
    return rows


def aggregate(out,destination):
    require_kaggle()
    """All numerical results derive afresh from saved raw prediction arrays."""
    out=Path(out); destination=Path(destination); destination.mkdir(parents=True,exist_ok=True)
    config=load(out/'config.json'); tables={n:[] for n in ('metrics_by_target_lead','metrics_by_lead_group',
        'metrics_by_horizon','metrics_by_month','metrics_by_season','metrics_by_grid','rain_event_metrics',
        'rain_intensity_metrics','brier_climatology','residual_quantiles','residual_histograms','case_forecasts')}
    tables['forecast_ranges']=[]
    origin_moments={}; season_map={12:'DJF',1:'DJF',2:'DJF',3:'MAM',4:'MAM',5:'MAM',6:'JJA',7:'JJA',8:'JJA',9:'SON',10:'SON',11:'SON'}
    norm=load(out/'sources/config_snapshot/normalization.json')
    for split in SPLITS:
        reference=np.load(out/f'predictions/reference_{split}.npy',mmap_mode='r',allow_pickle=False)
        origins=pd.read_parquet(out/f'predictions/origins_{split}.parquet')
        stamps=pd.to_datetime((origins.origin_hour.to_numpy()[:,None]+np.arange(1,61)[None,:]*6).ravel()*3600,unit='s',utc=True)
        months=stamps.strftime('%Y-%m').to_numpy().reshape(len(origins),60)
        seasons=np.array([season_map[m] for m in stamps.month]).reshape(len(origins),60)
        for model in MODELS:
            pred=np.load(out/f'predictions/{model}__{split}.npy',mmap_mode='r',allow_pickle=False)
            if pred.shape!=reference.shape: raise ValueError('Model cohort mismatch')
            for c,target in enumerate(CHANNELS):
                y=np.asarray(reference[:,:,c,:]); p=np.asarray(pred[:,:,c,:],dtype=float)
                if not np.isfinite(p).all(): raise ValueError('Nonfinite forecast')
                err=p-y; ae=np.abs(err); sq=err**2
                if split=='test':
                    origin_moments[(model,target,'lead360h')]=(ae[:,59:60].mean(axis=(1,2)),sq[:,59:60].mean(axis=(1,2)))
                base=dict(split=split,model=model,target=target,unit=UNITS[c])
                tables['forecast_ranges'].append(dict(**base,N=p.size,minimum=float(p.min()),maximum=float(p.max()),
                    negative_count=int((p<0).sum()),reference_minimum=float(y.min()),reference_maximum=float(y.max()),
                    status='VERIFIED',postprocessing='floor 0' if target=='tp' and model.startswith('B2') else 'none'))
                for k in range(60):
                    tables['metrics_by_target_lead'].append(dict(**base,lead_hours=(k+1)*6,**continuous(y[:,k],p[:,k])))
                for h in config['horizons']:
                    tables['metrics_by_horizon'].append(dict(**base,H=h,horizon_hours=h*6,**continuous(y[:,:h],p[:,:h])))
                for group,(a,b) in GROUPS.items():
                    yg,pg=y[:,a:b],p[:,a:b]; ag=ae[:,a:b]; sg=sq[:,a:b]
                    tables['metrics_by_lead_group'].append(dict(**base,lead_group=group,**continuous(yg,pg)))
                    if split=='test': origin_moments[(model,target,group)]=(ag.mean(axis=(1,2)),sg.mean(axis=(1,2)))
                    qs=np.quantile(err[:,a:b],[.01,.05,.25,.5,.75,.95,.99])
                    tables['residual_quantiles'].append(dict(**base,lead_group=group,N=yg.size,
                        **dict(zip(['q01','q05','q25','q50','q75','q95','q99'],qs))))
                    for g in range(18):
                        tables['metrics_by_grid'].append(dict(**base,lead_group=group,grid=g,latitude=float(np.repeat([14.75,14.5,14.25,14,13.75,13.5],3)[g]),
                            longitude=float(np.tile([108.75,109,109.25],6)[g]),**continuous(yg[:,:,g],pg[:,:,g])))
                    for name,labels,keys in [('month',months,sorted(set(months[:,a:b].ravel()))),
                                              ('season',seasons,['DJF','MAM','JJA','SON'])]:
                        for key in keys:
                            mask=labels[:,a:b]==key
                            if mask.any():
                                tables[f'metrics_by_{name}'].append(dict(**base,lead_group=group,**{name:key},**continuous(yg[mask],pg[mask])))
                    if target=='tp':
                        for threshold in THRESHOLDS:
                            tables['rain_event_metrics'].append(dict(split=split,model=model,lead_group=group,lead_hours=None,
                                **rain_scores(yg,pg,threshold)))
                        bounds=[0,.1,1,5,10,np.inf]
                        for lo,hi in zip(bounds,bounds[1:]):
                            mask=(yg>=lo)&(yg<hi)
                            tables['rain_intensity_metrics'].append(dict(**base,lead_group=group,lower_mm_6h=lo,upper_mm_6h=hi,
                                **continuous(yg[mask],pg[mask])))
                if target=='tp':
                    for k in range(60):
                        for threshold in THRESHOLDS:
                            tables['rain_event_metrics'].append(dict(split=split,model=model,lead_group='individual_lead',lead_hours=(k+1)*6,
                                **rain_scores(y[:,k],p[:,k],threshold)))
                scale=norm['L28_H60']['scale'][c]
                edges=np.linspace(-5*scale,5*scale,61)
                hist,_=np.histogram(err,bins=edges)
                underflow=int((err<edges[0]).sum()); overflow=int((err>edges[-1]).sum())
                for lo,hi,n in zip(edges,edges[1:],hist):
                    tables['residual_histograms'].append(dict(**base,bin_left=lo,bin_right=hi,count=int(n),
                        underflow=underflow,overflow=overflow))
                if split=='test':
                    for oi in (0,len(origins)-1):
                        for k in range(60):
                            tables['case_forecasts'].append(dict(**base,origin_hour=int(origins.origin_hour.iloc[oi]),
                                valid_hour=int(origins.origin_hour.iloc[oi]+(k+1)*6),lead_hours=(k+1)*6,grid=0,
                                reference=float(y[oi,k,0]),forecast=float(p[oi,k,0])))
            if model=='B1':
                probabilities=np.load(out/f'predictions/B1_rain_probability__{split}.npy',mmap_mode='r',allow_pickle=False)
                for group,(a,b) in GROUPS.items():
                    for ti,threshold in enumerate(THRESHOLDS):
                        obs=reference[:,a:b,4,:]>=threshold
                        score=float(np.mean((probabilities[:,a:b,:,ti]-obs)**2))
                        tables['brier_climatology'].append(dict(split=split,model=model,lead_group=group,threshold_mm_6h=threshold,
                            Brier_Score=score,N=obs.size,events=int(obs.sum()),unit='1',status='VERIFIED'))
        print(f'Aggregated raw predictions: {split}',flush=True)
    for name,rows in tables.items(): csv(destination/f'{name}.csv',rows)
    grouped=pd.DataFrame(tables['metrics_by_lead_group'])
    skills=[]
    for row in grouped.itertuples():
        for baseline in ('B0','B0_daily','B1'):
            base=grouped[(grouped.split==row.split)&(grouped.model==baseline)&(grouped.target==row.target)&(grouped.lead_group==row.lead_group)].iloc[0]
            skills.append(dict(split=row.split,model=row.model,baseline=baseline,target=row.target,lead_group=row.lead_group,
                MAE_skill=1-row.MAE/base.MAE if base.MAE else np.nan,
                MSE_skill=1-row.RMSE**2/base.RMSE**2 if base.RMSE else np.nan,
                N=row.N,unit='1',status='VERIFIED'))
    csv(destination/'skill_scores.csv',skills)
    lead_table=pd.DataFrame(tables['metrics_by_target_lead'])
    lead_skills=[]
    for split in SPLITS:
        for target in CHANNELS:
            for model in ('B2_selected','B0_daily'):
                a=lead_table[(lead_table.split==split)&(lead_table.target==target)&(lead_table.model==model)].set_index('lead_hours')
                for baseline in ('B0','B1'):
                    b=lead_table[(lead_table.split==split)&(lead_table.target==target)&(lead_table.model==baseline)].set_index('lead_hours')
                    for k in a.index:
                        lead_skills.append(dict(split=split,target=target,model=model,baseline=baseline,lead_hours=k,
                            MAE_skill=1-a.loc[k,'MAE']/b.loc[k,'MAE'] if b.loc[k,'MAE'] else np.nan,
                            MSE_skill=1-a.loc[k,'RMSE']**2/b.loc[k,'RMSE']**2 if b.loc[k,'RMSE'] else np.nan,unit='1'))
    csv(destination/'skill_by_lead.csv',lead_skills)
    paired=[]
    pairs=[('B2_selected','B0'),('B2_selected','B0_daily'),('B2_selected','B1'),
           ('B2_L8','B2_L4'),('B2_L28','B2_L4'),('B2_selected','B2_lag_only'),
           ('B2_selected','B2_no_calendar'),('B0_daily','B0')]
    test_origins=pd.read_parquet(out/'predictions/origins_test.parquet').origin_hour.to_numpy()
    test_reference=np.load(out/'predictions/reference_test.npy',mmap_mode='r')
    for model,baseline in pairs:
        for c,target in enumerate(CHANNELS):
            for group,(a,b) in {**GROUPS,'lead360h':(59,60)}.items():
                am,asq=origin_moments[(model,target,group)]; bm,bsq=origin_moments[(baseline,target,group)]
                for days in config['bootstrap_block_days']:
                    for result in block_bootstrap(test_origins,am,asq,bm,bsq,days,config['bootstrap_replicates'],config['seed']):
                        paired.append(dict(split='test',model=model,baseline=baseline,target=target,unit=UNITS[c],lead_group=group,
                            N=len(test_origins)*(b-a)*18,events=int((test_reference[:,a:b,4,:]>=.1).sum()) if target=='tp' else None,
                            **result))
    paired=pd.DataFrame(paired); csv(destination/'paired_comparison.csv',paired)
    rain_paired=[]
    point=np.load(out/'predictions/B2_selected__test.npy',mmap_mode='r')[:,:,4,:]
    reference=test_reference[:,:,4,:]
    for baseline in ('B0','B1'):
        base=np.load(out/f'predictions/{baseline}__test.npy',mmap_mode='r')[:,:,4,:]
        for group,(a,b) in GROUPS.items():
            for threshold in THRESHOLDS:
                for days in config['bootstrap_block_days']:
                    for result in rain_block_comparison(test_origins,reference[:,a:b],point[:,a:b],base[:,a:b],threshold,days,config['bootstrap_replicates'],config['seed']):
                        rain_paired.append(dict(split='test',target='tp',model='B2_selected',baseline=baseline,
                            lead_group=group,threshold_mm_6h=threshold,**result))
    csv(destination/'paired_rain_comparison.csv',rain_paired)
    ablation=paired[paired.block_days.eq(30)].copy()
    ablation['ablation']=ablation.model+' vs '+ablation.baseline
    ablation['experiment_id']=config['experiment_id']+'__'+ablation.model
    csv(destination/'ablation_results.csv',ablation)
    return {name:len(rows) for name,rows in tables.items()}


def render(out):
    require_kaggle()
    """Publication PNGs use CSVs only. No model/data fitting is performed."""
    out=Path(out); figures=out/'figures'; figures.mkdir(exist_ok=True)
    config=load(out/'config.json'); index=[]
    read=lambda n:pd.read_csv(out/'metrics'/n)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False})
    main=('B0','B0_daily','B1','B2_selected')
    def panels():
        fig,axes=plt.subplots(2,4,figsize=(15,10)); axes.flat[-1].axis('off'); return fig,list(axes.flat)[:7]
    def save(fig,name,title,sources,caption,split='test',left=.08,top=.84):
        source_paths=[]
        for source in sources:
            path=(out/'metrics'/source).resolve()
            if not path.is_file(): raise FileNotFoundError(f'Figure source CSV missing: {path}')
            source_paths.append(path.relative_to(out.resolve()).as_posix())
        fig.suptitle(title,fontsize=14,y=.985)
        fig.text(.5,.943,f'Dataset: {DATASET}    Model: {out.name}    Split: {split}',ha='center',fontsize=8)
        cohort_note=('Common test cohort: 2,124 origins x 18 grid points; leads/cases as labelled'
                     if split=='test' else ('Fit: 180,000 train cases; 40,000 validation cases; full validation selects history'
                     if split.startswith('fit') else 'Common origins: train 9,274; validation 1,404; test 2,124; native coverage is labelled separately'))
        fig.text(.5,.906,cohort_note,ha='center',fontsize=8)
        fig.text(.5,.015,textwrap.fill(caption,155),ha='center',va='bottom',fontsize=8)
        fig.subplots_adjust(left=left,right=.95,top=top,bottom=.17,hspace=.55,wspace=.38)
        fig.canvas.draw(); renderer=fig.canvas.get_renderer()
        for ax in fig.axes:
            bb=ax.get_tightbbox(renderer)
            if bb.x0<0 or bb.y0<0 or bb.x1>fig.bbox.width or bb.y1>fig.bbox.height:
                raise ValueError(f'Clipped chart content: {name}')
        fig.savefig(figures/name,dpi=300,metadata={'Software':VERSION}); plt.close(fig)
        index.append(dict(figure=name,title=title,source_csv=';'.join(source_paths),script='training/weather_ai_baseline/evaluation.py:render',
            caption=caption,split=split,model_version=out.name,dataset_version=DATASET,cohort=cohort_note,dpi=300,status='VERIFIED'))
    a=pd.read_csv(out/'configuration_comparison.csv')
    fig,axes=plt.subplots(1,3,figsize=(13,5))
    for ax,split in zip(axes,('train','validation','test')):
        for l in (4,8,28):
            g=a[(a.L==l)&a.split.eq(split)].sort_values('H'); ax.plot(g.H,g.native_samples,'o-',label=f'L={l}')
        ax.set_title(split); ax.set_xlabel('Horizon [6-hour steps]'); ax.set_ylabel('Native eligible origins [count]'); ax.legend()
    save(fig,'01_sample_counts.png','Dataset coverage before the common-cohort restriction',['../configuration_comparison.csv'],
        'Native eligibility by L/H; every forecast comparison uses the same intersection cohort, not these differing native counts. See processing_metrics.csv for actual evaluation origin counts.',split='train / validation / test')
    a=read('target_distribution.csv'); fig,axes=panels()
    for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
        boxes=[]
        for split in ('train','validation','test'):
            r=a[(a.target==target)&a.split.eq(split)].iloc[0]
            scale=1e-6 if c>=5 else 1.; offset=273.15 if c<2 else 0.
            boxes.append(dict(label=split,q1=(r.q25-offset)*scale,med=(r.q50-offset)*scale,q3=(r.q75-offset)*scale,
                              whislo=(r.q01-offset)*scale,whishi=(r.q99-offset)*scale,fliers=[]))
        ax.bxp(boxes,showfliers=False); ax.set_title(target)
        ax.set_ylabel('deg C' if c<2 else ('MJ m-2 / 6h' if c>=5 else UNITS[c])); ax.tick_params(axis='x',labelrotation=20)
    save(fig,'02_target_distribution.png','Reference distributions on common origin/lead/grid cases',['target_distribution.csv'],
        'Boxes show 25/50/75 percentiles; whiskers 1/99 percentiles. Extremes remain in source CSV. Train uses all common train origins; overlapping verifying states are repeated cases, not independent observations.',split='train / validation / test')
    a=read('preflight_rain_distribution.csv'); fig,ax=plt.subplots(figsize=(11,5))
    for split in ('train','validation','test'):
        g=a[a.split.eq(split)]; ax.plot(g.threshold_mm_6h,g.event_fraction,'o-',label=split)
    ax.set_xlabel('Rain threshold [mm per 6h]'); ax.set_ylabel('Observed event fraction [1]'); ax.legend()
    save(fig,'03_rain_occurrence.png','Rain occurrence measured before model fitting',['preflight_rain_distribution.csv'],
        'Reference event is tp >= threshold on all common origins x 60 leads x 18 grid cells; descriptive test-label counts were not used for tuning.',split='train / validation / test')
    lead=read('metrics_by_target_lead.csv')
    for number,metric in [(4,'MAE'),(5,'RMSE'),(6,'Bias')]:
        fig,axes=panels()
        for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
            for model in main:
                g=lead[(lead.split=='test')&(lead.target==target)&(lead.model==model)].sort_values('lead_hours')
                ax.plot(g.lead_hours,g[metric]*(1e-6 if c>=5 else 1),label=DISPLAY[model],color=COLORS[model])
            if metric=='Bias': ax.axhline(0,color='black',lw=.6)
            ax.set_title(target); ax.set_xlabel('Lead [hours]'); ax.set_ylabel(f'{metric} [{"MJ m-2 / 6h" if c>=5 else UNITS[c]}]')
        axes[0].legend(fontsize=7)
        save(fig,f'{number:02d}_{metric.lower()}_by_lead.png',f'{metric} at every six-hour lead for all seven targets',['metrics_by_target_lead.csv'],
            'All models share 2,124 test origins and 18 cells at each lead. Error = forecast - reference. Radiation errors are displayed in MJ m-2 per 6h; source CSV uses J m-2 per 6h.')
    a=read('skill_by_lead.csv'); fig,axes=panels()
    for ax,target in zip(axes,CHANNELS):
        for baseline in ('B0','B1'):
            g=a[(a.split=='test')&(a.target==target)&a.model.eq('B2_selected')&a.baseline.eq(baseline)].sort_values('lead_hours')
            ax.plot(g.lead_hours,g.MAE_skill,label=f'vs {DISPLAY[baseline]}')
        ax.axhline(0,color='black',lw=.6); ax.set_title(target); ax.set_xlabel('Lead [hours]'); ax.set_ylabel('MAE skill [1]')
    axes[0].legend(fontsize=7)
    save(fig,'07_skill_by_lead.png','LightGBM skill relative to Persistence and Climatology',['skill_by_lead.csv'],
        'Skill = 1 - MAE_model / MAE_baseline. Positive means lower MAE on the common cohort. Numerical skill is not an operational or confirmatory significance claim.')
    a=read('metrics_by_horizon.csv'); fig,axes=panels()
    for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
        g=a[(a.split=='test')&(a.target==target)&(a.H==60)].set_index('model')
        ax.bar(range(4),[g.loc[m,'MAE']*(1e-6 if c>=5 else 1) for m in main],color=[COLORS[m] for m in main])
        ax.set_xticks(range(4),['Persist','Daily','Clim','LGB'],rotation=25); ax.set_title(target)
        ax.set_ylabel(f'MAE [{"MJ m-2 / 6h" if c>=5 else UNITS[c]}]')
    save(fig,'08_model_comparison.png','All-lead mean absolute error within each target',['metrics_by_horizon.csv'],
        'Each bar aggregates leads 6-360h within one physical variable on identical cases. No errors with different physical units are averaged together.')
    a=read('case_forecasts.csv'); cases=sorted(a.origin_hour.unique())
    for j,case in enumerate(cases):
        fig,axes=panels()
        for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
            g=a[(a.target==target)&(a.origin_hour==case)]
            ref=g[g.model=='B0'].sort_values('lead_hours')
            scale=1e-6 if c>=5 else 1.; offset=273.15 if c<2 else 0.
            ax.plot(ref.lead_hours,(ref.reference-offset)*scale,'k-',lw=1.7,label='ERA5 reference')
            for model in main:
                v=g[g.model==model].sort_values('lead_hours'); ax.plot(v.lead_hours,(v.forecast-offset)*scale,label=DISPLAY[model],color=COLORS[model],alpha=.8)
            ax.set_title(target); ax.set_xlabel('Lead [hours]'); ax.set_ylabel('deg C' if c<2 else ('MJ m-2 / 6h' if c>=5 else UNITS[c]))
        axes[0].legend(fontsize=6)
        date=pd.Timestamp(int(case)*3600,unit='s',tz='UTC').isoformat()
        save(fig,f'09_{j+1}_case_forecast.png',f'Forecast traces at fixed origin {date}',['case_forecasts.csv'],
            'First/last common test origin and grid 0 were predeclared before test scores. Cases are illustrations of actual forecasts, not selected for high skill.')
    a=read('residual_histograms.csv'); fig,axes=panels()
    for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
        for model in ('B1','B2_selected'):
            g=a[(a.split=='test')&(a.target==target)&a.model.eq(model)]
            ax.plot((g.bin_left+g.bin_right)/2*(1e-6 if c>=5 else 1),g['count']/g['count'].sum(),label=DISPLAY[model],color=COLORS[model])
        ax.set_title(target); ax.set_xlabel(f'Forecast - reference [{"MJ m-2 / 6h" if c>=5 else UNITS[c]}]'); ax.set_ylabel('Fraction in displayed bins [1]')
    axes[0].legend(fontsize=7)
    save(fig,'10_error_distribution.png','Residual distributions for LightGBM and Climatology',['residual_histograms.csv','residual_quantiles.csv'],
        'Bins fixed to +/-5 train standard deviations; underflow/overflow counts and full residual quantiles are preserved in CSV. Display normalization conditions on values inside the plotted range.')
    rain=read('rain_event_metrics.csv')
    for ti,threshold in enumerate(THRESHOLDS):
        fig,axes=plt.subplots(2,2,figsize=(12,8))
        for ax,metric in zip(axes.flat,('POD','FAR','CSI','ETS')):
            for model in main:
                g=rain[(rain.split=='test')&rain.model.eq(model)&(rain.threshold_mm_6h==threshold)&rain.lead_group.isin(GROUPS)].set_index('lead_group').reindex(GROUPS)
                ax.plot(range(4),g[metric],'o-',label=DISPLAY[model],color=COLORS[model])
            ax.set_xticks(range(4),list(GROUPS),rotation=15); ax.set_ylabel(f'{metric} [1]'); ax.set_xlabel('Lead group'); ax.set_title(metric)
        axes.flat[0].legend(fontsize=7)
        save(fig,f'11_{ti+1}_rain_events.png',f'Rain-event detection at threshold {threshold:g} mm per 6h',['rain_event_metrics.csv'],
            'Point predictions and references use the same >= threshold rule. FAR is false alarms / (hits + false alarms). Zero denominators remain unavailable; contingency counts are in CSV.')
    a=read('ablation_results.csv'); a=a[(a.metric=='MAE')&(a.lead_group=='6-24h')]
    pairs=[('B2_L8','B2_L4'),('B2_L28','B2_L4'),('B2_selected','B2_lag_only'),('B2_selected','B2_no_calendar'),('B0_daily','B0'),('B2_selected','B1')]
    matrix=np.array([[a[(a.model==m)&(a.baseline==b)&(a.target==v)].relative_improvement.iloc[0]*100 for v in CHANNELS] for m,b in pairs])
    fig,ax=plt.subplots(figsize=(13,7)); limit=max(1,float(np.max(np.abs(matrix))))
    im=ax.imshow(matrix,cmap='RdBu',vmin=-limit,vmax=limit,aspect='auto')
    ax.set_xticks(range(7),CHANNELS); ax.set_yticks(range(len(pairs)),[f'{m} vs {b}' for m,b in pairs]); ax.set_xlabel('Target'); ax.set_ylabel('Paired experiment contrast')
    for (i,j),value in np.ndenumerate(matrix): ax.text(j,i,f'{value:.1f}',ha='center',va='center',fontsize=9)
    fig.colorbar(im,ax=ax,label='Relative MAE improvement [%]')
    save(fig,'12_ablation.png','Short-lead ablations on the identical test cohort',['ablation_results.csv'],
        'Lead group 6-24h. Positive = first model has lower MAE. L/parameters were selected only using validation; test ablations diagnose feature dependence, not feature selection.',left=.26)
    a=pd.read_csv(out/'artifacts/feature_importance.csv'); selected=load(out/'selection_lock.json')['selected']; fig,axes=panels()
    for ax,target in zip(axes,CHANNELS):
        model=f'B2_L{selected[target]["L"]}'
        g=a[(a.target==target)&a.model.eq(model)].sort_values('gain').tail(7)
        total=a[(a.target==target)&a.model.eq(model)].gain.sum()
        ax.barh([n.replace('_lag_','@') for n in g.feature],100*g.gain/total)
        ax.set_title(target); ax.set_xlabel('Within-head split gain [%]'); ax.tick_params(axis='y',labelsize=7)
    save(fig,'13_feature_importance.png','Largest split-gain associations in validation-selected heads',['../artifacts/feature_importance.csv'],
        'Gain fractions are descriptive associations within each fitted head, affected by correlated features. They do not establish causality or justify test-based feature selection.',left=.12,split='fit train; validation-selected heads')
    curves=read('learning_curves.csv'); fig,axes=panels()
    for ax,target in zip(axes,CHANNELS):
        chosen=selected[target]; a=curves[curves.trial_id.eq(chosen['trial_id'])]
        c=CHANNELS.index(target)
        for split in ('train','validation'):
            g=a[a.split.eq(split)]; ax.plot(g.iteration,g.MAE*(1e-6 if c>=5 else 1),label=split)
        ax.axvline(chosen['best_iteration'],color='grey',ls='--',lw=.8); ax.set_title(target)
        ax.set_xlabel('Boosting iteration'); ax.set_ylabel(f'MAE [{"MJ m-2 / 6h" if c>=5 else UNITS[c]}]')
    axes[0].legend(fontsize=7)
    save(fig,'14_learning_curves.png','Recorded boosting learning curves for selected LightGBM heads',['learning_curves.csv'],
        'Actual train/validation-case MAE per boosting round in native units (radiation displayed in MJ). Curves precede the tp prediction floor; dashed line is the validation-selected best round. No test curve.',split='fit train / fixed validation cases')
    ci=read('paired_comparison.csv'); fig,axes=panels()
    for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
        for delta,days in [(-.09,30),(.09,60)]:
            g=ci[(ci.target==target)&ci.model.eq('B2_selected')&ci.baseline.eq('B1')&ci.metric.eq('MAE')&(ci.block_days==days)&ci.lead_group.isin(GROUPS)].set_index('lead_group').reindex(GROUPS)
            scale=1e-6 if c>=5 else 1
            x=np.arange(4)+delta
            ax.vlines(x,g.ci_low*scale,g.ci_high*scale,color='C0' if days==30 else 'C1')
            ax.plot(x,g.difference*scale,'o',ms=3,label=f'{days}-day blocks',color='C0' if days==30 else 'C1')
        ax.axhline(0,color='black',lw=.7); ax.set_title(target); ax.set_xticks(range(4),list(GROUPS),rotation=30,fontsize=7)
        ax.set_ylabel(f'Delta MAE [{"MJ m-2 / 6h" if c>=5 else UNITS[c]}]')
    axes[0].legend(fontsize=7)
    save(fig,'15_paired_confidence_intervals.png','Paired LightGBM - Climatology uncertainty',['paired_comparison.csv'],
        'Negative delta favors LightGBM. Nominal exploratory 95% percentile intervals, 1,000 resamples of 30/60-day origin blocks; all grid/lead cases stay together. No multiplicity-adjusted confirmatory claim.')
    a=read('paired_rain_comparison.csv'); fig,axes=plt.subplots(2,2,figsize=(12,8))
    for ax,threshold in zip(axes.flat,THRESHOLDS):
        for delta,days in [(-.08,30),(.08,60)]:
            g=a[(a.threshold_mm_6h==threshold)&a.baseline.eq('B1')&a.metric.eq('CSI')&(a.block_days==days)].set_index('lead_group').reindex(GROUPS)
            x=np.arange(4)+delta; color='C0' if days==30 else 'C1'
            ax.vlines(x,g.ci_low,g.ci_high,color=color); ax.plot(x,g.difference,'o',label=f'{days}-day blocks',color=color)
        ax.axhline(0,color='black',lw=.7); ax.set_title(f'tp >= {threshold:g} mm / 6h')
        ax.set_xticks(range(4),list(GROUPS),rotation=20); ax.set_ylabel('Delta CSI [1]'); ax.set_xlabel('Lead group')
    axes.flat[0].legend(fontsize=7)
    save(fig,'16_rain_paired_confidence.png','Rain detection: LightGBM - Climatology paired intervals',['paired_rain_comparison.csv'],
        'Positive CSI difference favors LightGBM. Nominal exploratory 95% origin-block bootstrap intervals. Valid replicate counts and undefined denominators are preserved; no iid event bootstrap or multiplicity-adjusted claim.')
    trials=read('hyperparameter_comparison.csv'); fig,axes=panels()
    for c,(ax,target) in enumerate(zip(axes,CHANNELS)):
        a=trials[trials.target.eq(target)&trials.variant.eq('full')].copy()
        labels=a.trial_id.tolist(); values=a.validation_case_MAE.to_numpy()*(1e-6 if c>=5 else 1)
        ax.bar(range(len(a)),values,color='#2166ac'); ax.set_xticks(range(len(a)),labels,rotation=75,fontsize=6)
        ax.set_title(target); ax.set_ylabel(f'Validation MAE [{"MJ m-2 / 6h" if c>=5 else UNITS[c]}]')
    save(fig,'17_hyperparameter_trials.png','All prespecified LightGBM tuning challengers',['hyperparameter_comparison.csv'],
        'Both trials for each history and target; lower fixed-validation-case MAE selects a trial. Full validation then selects history; test scores never select parameters.',split='fixed validation cases',top=.81)
    csv(out/'figure_index.csv',index)
    return index


def model_summaries(out):
    metrics=pd.read_csv(out/'metrics/metrics_by_lead_group.csv')
    csv(out/'model_comparison.csv',metrics)
    trials=pd.read_csv(out/'trials/trial_registry.csv')
    csv(out/'metrics/hyperparameter_comparison.csv',trials)
    registry=load(out/'artifacts/model_registry.json')
    experiments=[]
    for model in MODELS:
        heads={v:registry[f'{model}__{v}'] for v in CHANNELS} if model.startswith('B2') else {}
        dump(out/f'artifacts/experiment_{model}.json',dict(experiment_id=out.name+'__'+model,dataset=DATASET,
            config_sha256=sha256(out/'config.json'),cohort='artifacts/cohort.parquet',
            heads=heads,raw_predictions=[f'predictions/{model}__{s}.npy' for s in SPLITS]))
        experiments.append(dict(experiment_id=out.name+'__'+model,model=model,status='SUCCESS',
            head_count=7 if heads else 0,new_fits=7 if model in ('B2_L4','B2_L8','B2_L28','B2_lag_only','B2_no_calendar') else 0,
            note='Full trial registry additionally retains 21 non-selected tuning heads; selected composite does not refit'))
    csv(out/'experiments.csv',experiments)
    curves=[]
    for path in sorted((out/'trials').glob('*/learning_curve.csv')):
        data=pd.read_csv(path); trial=load(path.parent/'result.json')
        data['target']=next(v for v in CHANNELS if f'_{v}_' in trial['trial_id'] or trial['trial_id'].endswith('_'+v))
        curves.append(data)
    csv(out/'metrics/learning_curves.csv',pd.concat(curves,ignore_index=True))
    prior=[]
    for path in sorted(out.parent.glob('*/failed_run.json')):
        if path.parent==out: continue
        record=load(path)
        failed_files={p.relative_to(path.parent).as_posix():dict(bytes=p.stat().st_size,sha256=sha256(p))
                      for p in sorted(path.parent.rglob('*')) if p.is_file() and p.name!='failed_experiment_manifest.json'}
        dump(path.parent/'failed_experiment_manifest.json',dict(status='FAILED',reason=record,
            files=failed_files,note='Incomplete prediction arrays are not valid evaluation results; completed trials retained for provenance'))
        fitlog=path.parent/'trials/trial_registry.csv'
        prior.append(dict(experiment_id=path.parent.name,status='FAILED',stage=record.get('stage'),
            reason=record.get('reason',record.get('exception','NOT_AVAILABLE')),
            successful_heads_before_stop=len(pd.read_csv(fitlog)) if fitlog.exists() else 0,
            provenance=str(path)))
    csv(out/'metrics/prior_failed_experiments.csv',pd.DataFrame(prior,columns=['experiment_id','status','stage','reason','successful_heads_before_stop','provenance']))


def distribution_table(out,root):
    data=root/'data/weather/research/era5_state'/DATASET
    states=np.load(data/'states.npy',mmap_mode='r').reshape(-1,7,18)
    cohort=pd.read_parquet(out/'artifacts/cohort.parquet')
    rows=[]
    for split,group in cohort.groupby('split'):
        idx=group.origin_index.to_numpy()
        for c,target in enumerate(CHANNELS):
            v=states[idx[:,None]+np.arange(1,61)[None,:],c,:].ravel()
            qs=np.quantile(v,[.01,.25,.5,.75,.99])
            rows.append(dict(split=split,target=target,unit=UNITS[c],N=len(v),minimum=float(v.min()),maximum=float(v.max()),
                mean=float(v.mean()),**dict(zip(['q01','q25','q50','q75','q99'],qs))))
    csv(out/'metrics/target_distribution.csv',rows)


def write_reports(out):
    cfg=load(out/'config.json'); selection=load(out/'selection_lock.json')['selected']
    group=pd.read_csv(out/'metrics/metrics_by_lead_group.csv')
    test=group[group.split.eq('test')]
    paired=pd.read_csv(out/'metrics/paired_comparison.csv')
    skills=pd.read_csv(out/'metrics/skill_scores.csv')
    registry=pd.read_csv(out/'trials/trial_registry.csv')
    prior=pd.read_csv(out/'metrics/prior_failed_experiments.csv')
    claims=[]
    for row in test[test.model.eq('B2_selected')].itertuples():
        b0=test[(test.model=='B0')&(test.target==row.target)&(test.lead_group==row.lead_group)].iloc[0]
        b1=test[(test.model=='B1')&(test.target==row.target)&(test.lead_group==row.lead_group)].iloc[0]
        claims.append(dict(target=row.target,lead_group=row.lead_group,unit=row.unit,N=row.N,L=selection[row.target]['L'],
            MAE=row.MAE,RMSE=row.RMSE,Bias=row.Bias,Persistence_MAE=b0.MAE,Climatology_MAE=b1.MAE,
            MAE_skill_vs_Persistence=1-row.MAE/b0.MAE,MAE_skill_vs_Climatology=1-row.MAE/b1.MAE,
            status='EXPERIMENTAL',source='metrics/metrics_by_lead_group.csv',model='B2_selected',split='test'))
    claims=pd.DataFrame(claims); csv(out/'metrics/report_claims.csv',claims)
    row_text='\n'.join(f'| {r.target} | {r.lead_group} | {r.MAE:.6g} | {r.RMSE:.6g} | {r.Bias:.6g} | {r.MAE_skill_vs_Persistence:.4f} | {r.MAE_skill_vs_Climatology:.4f} | {r.unit} |' for r in claims.itertuples())
    short=claims[claims.lead_group=='6-24h']; long=claims[claims.lead_group=='day8-15']
    wins0=int((claims.MAE_skill_vs_Persistence>0).sum()); wins1=int((claims.MAE_skill_vs_Climatology>0).sum())
    short_win=list(short[short.MAE_skill_vs_Climatology>0].target)
    long_win=list(long[long.MAE_skill_vs_Climatology>0].target)
    day15=pd.read_csv(out/'metrics/skill_by_lead.csv')
    day15=day15[(day15.split=='test')&day15.model.eq('B2_selected')&day15.baseline.eq('B1')&(day15.lead_hours==360)]
    ci=paired[paired.model.eq('B2_selected')&paired.baseline.eq('B1')&paired.metric.eq('MAE')&paired.lead_group.isin(GROUPS)]
    support=ci.groupby(['target','lead_group']).nominal_ci_supports_lower_loss.all()
    supported=int(support.sum())
    rain=pd.read_csv(out/'metrics/rain_event_metrics.csv')
    rain_summary=rain[(rain.split=='test')&rain.lead_group.isin(GROUPS)&rain.model.isin(['B0','B0_daily','B1','B2_selected'])]
    csv(out/'metrics/report_rain_summary.csv',rain_summary)
    rain_cases=[]
    for threshold in THRESHOLDS:
        a=rain_summary[(rain_summary.model=='B2_selected')&(rain_summary.threshold_mm_6h==threshold)].set_index('lead_group')
        b=rain_summary[(rain_summary.model=='B1')&(rain_summary.threshold_mm_6h==threshold)].set_index('lead_group')
        rain_cases.append(dict(threshold=threshold,groups_CSI_better_than_climatology=int((a.CSI>b.CSI).sum()),
            total_groups=4,short_CSI=float(a.loc['6-24h','CSI']),short_POD=float(a.loc['6-24h','POD']),
            short_FAR=float(a.loc['6-24h','FAR']),short_ETS=float(a.loc['6-24h','ETS'])))
    csv(out/'metrics/rain_conclusion.csv',rain_cases)
    consistency=[]
    for dimension in ('month','grid'):
        values=pd.read_csv(out/f'metrics/metrics_by_{dimension}.csv')
        values=values[values.split.eq('test')]
        keys=['target','lead_group',dimension]
        a=values[values.model.eq('B2_selected')][keys+['MAE','N']]
        b=values[values.model.eq('B1')][keys+['MAE','N']]
        merged=a.merge(b,on=keys,validate='one_to_one',suffixes=('_model','_baseline'))
        assert (merged.N_model==merged.N_baseline).all()
        merged['MAE_skill']=1-merged.MAE_model/merged.MAE_baseline
        merged['status']='EXPERIMENTAL'
        csv(out/f'metrics/stability_by_{dimension}.csv',merged)
        for (target,lead_group),g in merged.groupby(['target','lead_group']):
            consistency.append(dict(target=target,lead_group=lead_group,dimension=dimension,
                positive_cells=int((g.MAE_skill>0).sum()),total_cells=len(g),
                minimum_MAE_skill=g.MAE_skill.min(),maximum_MAE_skill=g.MAE_skill.max(),
                all_cells_positive=bool((g.MAE_skill>0).all()),status='EXPERIMENTAL'))
    consistency=pd.DataFrame(consistency); csv(out/'metrics/stability_summary.csv',consistency)
    monthly_consistent=int(consistency[consistency.dimension.eq('month')].all_cells_positive.sum())
    grid_consistent=int(consistency[consistency.dimension.eq('grid')].all_cells_positive.sum())
    tradeoffs=[]
    for baseline in ('B0','B1'):
        for group_name in GROUPS:
            q=claims[claims.lead_group.eq(group_name)&claims.target.eq('tp')].iloc[0]
            mae_improves=q.MAE<(q.Persistence_MAE if baseline=='B0' else q.Climatology_MAE)
            for threshold in THRESHOLDS:
                a=rain_summary[(rain_summary.model=='B2_selected')&(rain_summary.lead_group==group_name)&(rain_summary.threshold_mm_6h==threshold)].iloc[0]
                b=rain_summary[(rain_summary.model==baseline)&(rain_summary.lead_group==group_name)&(rain_summary.threshold_mm_6h==threshold)].iloc[0]
                tradeoffs.append(dict(baseline=baseline,lead_group=group_name,threshold_mm_6h=threshold,
                    MAE_improves=bool(mae_improves),CSI_improves=bool(a.CSI>b.CSI),
                    MAE_better_but_CSI_not_better=bool(mae_improves and not a.CSI>b.CSI),
                    CSI_model=a.CSI,CSI_baseline=b.CSI,status='EXPERIMENTAL'))
    tradeoffs=pd.DataFrame(tradeoffs); csv(out/'metrics/H4_rain_tradeoffs.csv',tradeoffs)
    h4_count=int(tradeoffs.MAE_better_but_CSI_not_better.sum())
    history_counts=pd.Series({v:selection[v]['L'] for v in CHANNELS}).value_counts().to_dict()
    head_rows=[]
    for target,record in selection.items():
        curve=pd.read_csv(out/'trials'/record['trial_id']/'learning_curve.csv')
        current=curve[curve.iteration==record['best_iteration']].set_index('split')
        head_rows.append(dict(target=target,L=record['L'],trial_id=record['trial_id'],best_iteration=record['best_iteration'],
            fit_train_MAE=current.loc['train','MAE'],validation_case_MAE_unclipped=current.loc['validation','MAE'],
            validation_to_train_ratio=current.loc['validation','MAE']/current.loc['train','MAE'],
            hit_boosting_cap=record['best_iteration']==cfg['max_rounds']))
    csv(out/'metrics/overfitting_diagnostics.csv',head_rows)
    ablation=pd.read_csv(out/'metrics/ablation_results.csv')
    failed_contrasts=ablation[(ablation.metric=='MAE')&(ablation.relative_improvement<=0)]
    csv(out/'metrics/non_improving_contrasts.csv',failed_contrasts)
    rolling_benefit=int(((ablation.model=='B2_selected')&(ablation.baseline=='B2_lag_only')&(ablation.metric=='MAE')&ablation.lead_group.isin(GROUPS)&(ablation.relative_improvement>0)).sum())
    calendar_benefit=int(((ablation.model=='B2_selected')&(ablation.baseline=='B2_no_calendar')&(ablation.metric=='MAE')&ablation.lead_group.isin(GROUPS)&(ablation.relative_improvement>0)).sum())
    methods=f"""# PHASE 2 — Phương pháp baseline forecasting

Ngày báo cáo: **22/11/2026, Asia/Saigon**. Experiment `{out.name}`; dataset `{DATASET}`. **EXPERIMENTAL**: retrospective perfect-initial-condition, final ERA5, available_at thực **NOT_AVAILABLE**. Model tự tính từ historical surface states nhưng vẫn cần nguồn state ban đầu; không suy thành operational independence.

## Khóa contract trước test

`protocol_lock.json` khóa config trước fit; `preflight_complete.json` ghi kiểm dataset, rainfall distribution, runtime LightGBM và resource trước fit. `selection_lock.json` chỉ được tạo sau khi mọi trial/ablation đã fit và chọn bằng validation, trước khi tạo test forecasts. `dataset_integrity_report.json`, input SHA256, code snapshot và production guard lưu provenance. Phase 1 verify: 193.860 sample/configuration pairs, 13.247 complete states; chúng chồng lấn, không iid.

Temporal splits giữ nguyên Phase 1: train origin <2024-01-01, validation [2024-01-16,2025-01-01), test [2025-01-16,2026-07-01), UTC; fixed embargo 360h. Label intervals của splits không chồng. History đã quan trắc có thể thuộc thời kỳ trước split. Scaler chỉ từ train X của Phase 1. Không random split, centered rolling, Gold future fields, TIGGE forecasts hoặc MOS outputs làm input.

## Cohort và ngân sách

Common cohort giữa mọi 15 L/H: train 9.274, validation 1.404, test 2.124 origins; tất cả 18 grid, bảy biến, toàn bộ 60 lead 6–360h. Native eligibility vẫn xuất riêng. Mọi model/ablation dùng cùng evaluation cohort. Train diagnostic dùng 512 train origins lấy mẫu bằng seed đã khóa, **không** gọi đó là toàn train. Evaluation test có 2.124×60×18 = 2.293.920 cases/target; mỗi lead có 38.232 cases. Horizon H=1/4/12/28/60 chấm chuỗi lead 1…H từ cùng model, không fit lại 15 bộ model.

LightGBM fit **180.000** cases lấy mẫu uniform without replacement từ 9.274×60×18 train combinations, seed 20261122; fixed validation-case set **40.000** cases, seed+1. Toàn bộ keys được lưu tại artifacts/fit_cases_*.parquet, dùng giống nhau giữa các heads/trials/ablations. Đây là thí nghiệm với ngân sách compute giới hạn, không phải fit toàn bộ Cartesian training rows. Validation/test scoring cuối dùng đủ common origins, grid, leads. Không dùng test để điều chỉnh ngân sách hoặc parameters.

## Models và features

**B0**: giữ last observed instantaneous state hoặc **lượng 6h hoàn chỉnh** gần nhất cho mỗi lead; không giữ cumulative counter. **B0_daily**: lặp bốn observed states/intervals cuối theo UTC hour, lead 1 dùng t−18h, lead 4 dùng t, lặp qua 15 ngày; không lấy quan trắc tương lai.

**B1**: month×UTC hour×grid mean trên unique complete canonical states có valid_time trước 2024-01-01. Group ít hơn 20 timestamps fallback hour×grid rồi grid; group/used counts, bounds và fallback được lưu. Rain occurrence probability theo bốn ngưỡng cũng chỉ fit từ train. Mean climatology không tối ưu MAE như median; đó là estimator được định nghĩa trước, phù hợp mean-square baseline. Không thay estimator sau khi xem test.

Cutoff fit cần phân biệt: B2 dùng train windows theo **origin**, nên train labels có thể kết thúc trong embargo tới15/01/2024; B1 dùng historical states theo **valid time <01/01/2024**. Cả hai choices đã định trước và không chạm validation labels, nhưng fit information support không hoàn toàn giống nhau. Kết quả H2 chỉ so với B1 đã định nghĩa; matched-label-support/median-climatology challenger chưa chạy, không khẳng định vượt mọi climatology estimator.

**B2**: một lead-conditioned direct LightGBM regressor/target/L, dùng own-grid lags của bảy biến; pooled model qua 18 grid với latitude/longitude, không flatten toàn spatial field. Rolling mean/min/max/population std chỉ trên L states đã kết thúc ở origin. Calendar sin/cos day-of-year và UTC hour cho origin/valid time là biến lịch tính được trước, không phải future observation. Lead và log1p lead đi kèm. Feature contract lưu tên/thứ tự mỗi L. Không teacher-forcing nhãn tương lai. Input features giữ physical units; y chuẩn hóa bằng train-only Phase1 mean/scale. Objective L2, selection MAE từng target ở unit gốc; tp inverse-transform rồi floor 0, không clip biến khác.

Hai trials/head: leaves 15/depth6/L2=1 và leaves31/depth8/L2=5; learning rate .05, max160 rounds, min leaf200, feature fraction .9, bagging off, L1=0, max_bin127, seed20261122, CPU4 threads, deterministic + force_col_wise. Early stopping patience20 trên fixed validation cases. Chọn trial bằng validation-case MAE rồi chọn L riêng từng target bằng **full validation MAE**. Không cộng RMSE các biến khác unit. Không refit selected heads với validation.

42 main trial heads +14 feature-ablation heads = **56 fitted heads** trong run hoàn chỉnh; 21 main winners, 21 nonselected trials và 14 ablation heads được giữ. B2_selected là composite tham chiếu bảy heads đã chọn, không fit thêm. Lag-only bỏ rolling; no-calendar bỏ cyclic features; cùng cases/params và số rounds của selected main head, không early-stop/tune lại trong ablation. Persistence/day-cycle, history L4/L8/L28, Climatology và short/long lead đều được chấm. Occurrence/amount challenger **NOT_AVAILABLE**: không triển khai trong run regression này; cần ID riêng, không dựng kết quả.

## Verification và uncertainty

Error=forecast−reference. MAE/RMSE/Bias ở unit target; Bias dương overforecast. MAE skill=1−MAE_model/MAE_baseline; MSE skill=1−MSE_model/MSE_baseline. Skill denominator0 → unavailable. Rain event >=0.1/1/5/10 mm trên interval6h; POD/FAR/CSI/ETS và đầy đủ contingency/denominators. FAR=false alarms/(hits+false alarms), không phải probability of false detection. Brier chỉ cho empirical occurrence probability B1; calibrated B2 probabilities và CRPS **NOT_AVAILABLE**, không gán pseudo-ensemble cho point regressors.

Lead groups: 6–24h (steps1–4), day2–3 (30–72h), day4–7 (78–168h), day8–15 (174–360h), thêm paired check riêng 360h. Month/season là **valid-time** groups; DJF/MAM/JJA/SON chỉ calendar bins. Grid metrics chấm từng cell. Rain-intensity bins theo reference, không chọn case theo forecast quality. Traces chọn origin đầu/cuối test, grid0 trước khi có test scores.

Paired block bootstrap 1.000 replicates, seed cố định, primary30day blocks và sensitivity60day blocks. Mỗi origin giữ toàn bộ grid/leads, rồi resample calendar blocks với replacement; retained last block weighted theo số origin. Xuất difference=model−baseline (âm tốt), relative improvement, nominal95% percentile CI, N/origins/blocks/events. CIs **thăm dò, chưa điều chỉnh multiple comparisons**, chỉ 18/9 test blocks tương ứng; không dùng từ significant improvement như kết luận xác nhận. Quantiles forecast residual không phải CI của skill.

## Artifacts và tái lập

Raw predictions là factorized arrays `[origin,60,7,18]` float32, references float64; origins/lead/grid/channel/unit/interval identity và source/model hashes trong prediction_schema.json, model registry và manifest. Không mất identity khi không ghi hàng trăm triệu long-format rows lặp tọa độ. Tất cả models dùng chung reference/cohort tables. Full trial models/curves/validation predictions/params và failed attempts được giữ. Code/config/environment/packages/hardware/commands/tests được snapshot, không lưu secrets.

Metrics tái tính từ raw predictions bằng aggregate(); figures chỉ dùng CSV. Verify kiểm input/output SHA256 và contract; reproduce tái tính mọi metric table và PNG rồi đối chiếu. Chưa khẳng định đã retrain lại toàn bộ56 heads trên máy khác. LightGBM API/version: [train 4.6.0](https://lightgbm.readthedocs.io/en/v4.6.0/pythonapi/lightgbm.train.html), [parameters/determinism](https://lightgbm.readthedocs.io/en/v4.6.0/Parameters.html).

Tài liệu nền: [Ke et al., LightGBM, NeurIPS 2017](https://proceedings.neurips.cc/paper/2017/hash/6449f44a102fde848669bdd9eb6b76fa-Abstract.html); [Künsch, The Jackknife and the Bootstrap for General Stationary Observations, 1989](https://doi.org/10.1214/aos/1176347265). Implementation hiện tại dùng **non-overlapping calendar blocks**, không đồng nhất với mọi biến thể moving/stationary bootstrap trong lý thuyết. Stationarity/mixing của loss thời tiết theo mùa chưa được chứng minh, là một giới hạn của diễn giải CI thăm dò.
"""
    rain_lines='\n'.join(f"| {r['threshold']:g} | {r['short_POD']:.5g} | {r['short_FAR']:.5g} | {r['short_CSI']:.5g} | {r['short_ETS']:.5g} | {r['groups_CSI_better_than_climatology']}/4 |" for r in rain_cases)
    selected_text=', '.join(f'{v}: L{selection[v]["L"]}/{selection[v]["trial_id"]}' for v in CHANNELS)
    results=f"""# PHASE 2 — Kết quả thực nghiệm

Experiment `{out.name}`, dataset `{DATASET}`, ngày **22/11/2026 Asia/Saigon**. **EXPERIMENTAL**, retrospective ERA5 final; không operational replay. Mọi số dưới lấy từ CSV/raw predictions thực.

## Kết quả chính

**VERIFIED**: 56 fitted LightGBM heads trong run này; {len(prior)} prior failed/superseded experiment(s), xem prior_failed_experiments.csv. 9 forecast variants có predictions trên cùng cohort. Trial thất bại nếu có giữ failed marker; nonselected/non-improving trial không bị xóa. Prior attempts, if any, are described only by the archived registry; local superseded attempts are excluded from this Kaggle package.

Selected by validation: {selected_text}. Counts history: {history_counts}. Trên test, B2_selected giảm MAE so Persistence ở **{wins0}/28** target×lead groups và so Climatology ở **{wins1}/28**. Đây là **thắng số học**, không phải 28 kết luận significant độc lập. Nominal CI favors LightGBM vs Climatology ở cả30/60day sensitivity cho **{supported}/28** groups; chưa điều chỉnh multiple comparisons, không suy thành confirmatory significance.

| Target | Lead group | MAE | RMSE | Bias | MAE skill vs Persistence | MAE skill vs Climatology | Unit |
|---|---|---:|---:|---:|---:|---:|---|
{row_text}

Nguồn mọi ô: metrics/report_claims.csv và metrics_by_lead_group.csv. N mỗi group có trong CSV; không cộng unit giữa variables. Short-lead targets có positive MAE skill vs Climatology: **{short_win}**. Day8–15: **{long_win}**. Riêng360h có {int((day15.MAE_skill>0).sum())}/7 targets positive numerical MAE skill vs Climatology; paired360h trong paired_comparison.csv. H=60 hoặc thắng Persistence dài hạn không chứng minh vượt climatology hoặc đủ forecast vận hành.

## Mưa và H4

Short lead6–24h, LightGBM:

| Threshold mm/6h | POD | FAR | CSI | ETS | Lead groups CSI > Climatology |
|---:|---:|---:|---:|---:|---:|
{rain_lines}

Xem report_rain_summary.csv, rain_intensity_metrics.csv, rain_event_metrics.csv cho hits/misses/false alarms/correct negatives, N và denominator. Low MAE có thể đi cùng loss of heavy-rain detections: L2 point regression có xu hướng shrink về conditional mean trong dataset nhiều khoảng mưa thấp; đây là giải thích mô hình phù hợp objective, chưa chứng minh causal meteorology. Kiểm H4 bằng so cả continuous loss và CSI/POD/ETS từng threshold/lead, không gán rain skill từ MAE. Brier B1 là empirical train occurrence climatology; probabilistic LightGBM/CRPS chưa được thực hiện.

**EXPERIMENTAL — H4 định lượng**: có **{h4_count}/{len(tradeoffs)}** baseline×threshold×lead-group contrasts mà MAE tốt hơn nhưng CSI không tốt hơn; H4_rain_tradeoffs.csv lưu đầy đủ cả trường hợp ngược lại. Đây là contrasts phụ thuộc nhau, không phải số sự kiện độc lập hoặc phép kiểm logic phổ quát. paired_rain_comparison.csv bổ sung uncertainty theo origin blocks cho POD/FAR/CSI/ETS; undefined ratios giữ NOT_AVAILABLE.

## Diễn giải H1–H3, ablation và generalization

Persistence mất khả năng theo dõi thay đổi state khi lead tăng; daily persistence chỉ lặp chu kỳ quan trắc cuối, giữ được giờ ngày nhưng không tự dự báo hệ thời tiết mới. Climatology có mean theo month/hour/grid nên đã thể hiện annual/diurnal cycle. LightGBM phải cải thiện phần biến thiên vượt các chu kỳ đó; so với Persistence đơn thuần thường là baseline dễ hơn ở lead dài. Bảng/figures ghi cả trường hợp không vượt Climatology, không chọn baseline có lợi để tuyên bố cải thiện.

metrics_by_month/season/grid.csv cho stability theo thời gian/địa điểm. Các splits không phủ cùng số năm/tháng; test kết thúc origin tháng6/2026, nên pooled distribution khác có thể phản ánh seasonal mix. Không gọi sự khác đó là causal drift, không coi18cells hoặc các horizons chồng lấn là các lần lặp độc lập. Feature importances là association trong cây, không chứng minh nhân quả.

**EXPERIMENTAL — consistency mô tả**: positive MAE skill vs Climatology ở mọi month cell được quan sát trong **{monthly_consistent}/28** target×lead groups, và ở mọi grid trong **{grid_consistent}/28** groups. stability_by_month/grid.csv lưu count và cả skill âm, không thay bằng một điểm trung bình. Không diễn giải các tỷ lệ này thành prospective stability.

L/rolling/calendar contrasts và nominal CIs ở ablation_results.csv, non_improving_contrasts.csv. B2_selected vs ablation dùng đúng selected L/params/rounds/cases; không dùng test để chọn lại features. Các contrasts thua/không cải thiện đều được giữ. Gain của calendar/lag là lời giải thích thống kê có điều kiện, không đảm bảo TCN sẽ tốt hơn.

Rolling features có positive numerical MAE benefit ở **{rolling_benefit}/28** target×group contrasts; calendar features ở **{calendar_benefit}/28**. Đây là ablation trong một seed/ngân sách, không phải cơ chế nhân quả; không dùng các kết quả test này để refit/chọn lại model trong Phase 2.

Learning curves thật và overfitting_diagnostics.csv tách fit train vs validation. Validation-to-train gap và các head chạm max160rounds phải được xem cùng với full validation/test; hit cap không tự chứng minh đã hội tụ, gap không tự tách overfit khỏi distribution change. Ngân sách hai trial,180k train cases, own-grid features và single seed là giới hạn thực nghiệm; chưa có seed-sensitivity study hoặc exhaustive tuning.

## Figures, failures và giới hạn

figure_index.csv ánh xạ từng PNG300DPI tới CSV/script/caption/version/split. Không có learning curves minh họa. Raw predictions, selected weights và mọi trial đã fit được giữ local và khóa checksum, không promote. Failed/superseded first attempt có artifact/source riêng. Các NOT_AVAILABLE: operational available_at feed, upper-air inputs, occurrence/amount challenger, calibrated B2 probabilities, full-distribution CRPS, prospective confirmation, multi-seed robustness và full training bitwise replay trên máy khác.

## Gate

**GO hoàn thành Phase 2 chỉ khi** tests, metric/figure reproduction và manifest verification đều PASS; kết quả thực lưu ở reproduction.json/verification.json. **GO có điều kiện cho Phase 3 TCN pilot surface offline** để kiểm tra temporal representation trên cùng protocol và budget; không có bằng chứng TCN đã tốt hơn. **NO-GO cho tuyên bố skill15ngày nói chung**: phải xem từng target, lead và baseline/CI, không thay bằng việc model xuất60steps. **NO-GO operational deployment** do retrospective initialization, unavailable_at archive và chưa có prospective operational validation. MOS V14/RAG/release giữ nguyên.
"""
    answers=[
        ('H1 / thắng Persistence',f'{wins0}/28 target/group cells có positive numerical MAE skill; xem CI theo cell.'),
        ('H2 / thắng Climatology',f'{wins1}/28 cells có positive numerical MAE skill; {supported} có nominal CI thuận ở cả2block lengths; exploratory.'),
        ('Target nào thắng/thua',f'Short positive vs Climatology: {short_win}; day8-15: {long_win}; report_claims.csv chứa cả âm.'),
        ('Skill theo lead','skill_by_lead.csv và metrics_by_target_lead.csv có đủ60lead, không gộp mọi lead thành một kết luận.'),
        ('Mưa có cải thiện','rain_conclusion.csv và rain_event_metrics.csv tách từng ngưỡng và lead; không suy từ MAE.'),
        ('Skill15ngày',f'Ở360h {int((day15.MAE_skill>0).sum())}/7 targets positive numerical MAE skill vs Climatology; không đồng nghĩa operational15day.'),
        ('Ổn định tháng/grid',f'Mọi month cell positive ở {monthly_consistent}/28 groups, mọi grid positive ở {grid_consistent}/28; mô tả trong test period, chưa có prospective/multi-seed confirmation.'),
        ('History/features hữu ích',f'Rolling benefit {rolling_benefit}/28, calendar benefit {calendar_benefit}/28 numerical MAE contrasts; L khóa theo validation; không reselect bằng test.'),
        ('Overfitting','learning_curves.csv và overfitting_diagnostics.csv; phân biệt train-validation gap, round cap và source/time shift.'),
        ('Thử nghiệm không cải thiện',f'{len(failed_contrasts)} exploratory MAE contrast cells không có relative improvement dương; bảng non_improving_contrasts.csv.'),
        ('Phase3TCN','GO có điều kiện pilot surface offline sau khi nghiệm thu reproduction, giữ baseline/cohort; không train TCN ở Phase2.'),
        ('Operational còn thiếu','available_at state feed thật, upper-air nếu kiến trúc cần, latency/drift và prospective verification; NO-GO deployment.'),
    ]
    csv(out/'metrics/conclusion_answers.csv',[dict(question=q,answer=a,status='EXPERIMENTAL',evidence='metrics/report_claims.csv;paired_comparison.csv;rain_conclusion.csv;selection_lock.json') for q,a in answers])
    (out/'methods_report.md').write_text(methods,encoding='utf-8')
    (out/'results_report.md').write_text(results,encoding='utf-8')
    (out/'phase2_conclusion.md').write_text('# PHASE 2 — Kết luận nghiên cứu\n\n'+'\n\n'.join(f'**{q} — EXPERIMENTAL**: {a}' for q,a in answers)+
        '\n\nGO Phase2 completion khi verification/reproduction PASS. GO có điều kiện Phase3TCN pilot offline. NO-GO blanket15day skill / operational deployment.\n',encoding='utf-8')
    csv(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in [
        ('operational_available_at','No historical operational delivery log; retrospective final ERA5'),
        ('upper_air','Missing verified ERA5 pressure levels'),('occurrence_amount_challenger','Not executed in regression experiment; separate ID required'),
        ('B2_probabilistic_CRPS','No calibrated probabilistic head or full predictive distribution'),
        ('multi_seed','One prespecified random seed; no seed robustness study'),
        ('prospective','Historical period already viewed in MOS research; not a blind operational trial'),
        ('full_training_replay','Metrics/figures are rerun; all56heads not retrained on another machine'),
        ('matched_climatology_support','B1 uses pre2024 valid states; B2 origin-split labels may enter embargo. Matched-label-support and median-climatology challengers not run'),
    ]])


def snapshot(out,root):
    for name in ('training/weather_ai_baseline/evaluation.py','training/weather_ai_baseline/experiment.py','tests/test_weather_ai_phase2.py',
                 'pipelines/weather/research_reporting.py'):
        dest=out/'sources/code_snapshot'/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(root/name,dest)
    from pipelines.weather.research_reporting import metric_definitions
    csv(out/'metric_dictionary.csv',metric_definitions())
    import importlib.metadata
    dump(out/'sources/environment_evaluation.json',dict(captured_at=datetime.now(timezone.utc).isoformat(),
        scope='evaluation execution; original training core environment preserved separately',python=sys.version,
        packages=dict(sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions() if d.metadata['Name']))))


def check_contract(out):
    cfg=load(out/'config.json'); lock=load(out/'selection_lock.json')
    if sha256(out/'config.json')!=load(out/'protocol_lock.json')['config_sha256']:
        raise ValueError('Protocol config changed after lock')
    if not lock['selection_only_validation'] or lock['test_scores_accessed']:
        raise ValueError('Invalid model selection contract')
    rows=[]
    for split in SPLITS:
        origins=pd.read_parquet(out/f'predictions/origins_{split}.parquet')
        if origins.origin_hour.duplicated().any(): raise ValueError('Duplicate origin identity')
        reference=np.load(out/f'predictions/reference_{split}.npy',mmap_mode='r')
        expected=(len(origins),60,7,18)
        if reference.shape!=expected or not np.isfinite(reference).all(): raise ValueError('Reference shape/completeness')
        for model in MODELS:
            pred=np.load(out/f'predictions/{model}__{split}.npy',mmap_mode='r')
            if pred.shape!=expected or not np.isfinite(pred).all() or (pred[:,:,4]<0).any():
                raise ValueError('Prediction contract/precipitation nonnegativity')
            rows.append(dict(split=split,model=model,origins=len(origins),values=int(pred.size),status='VERIFIED'))
    return rows


def check_model_roundtrip(out,root):
    from training.weather_ai_baseline.experiment import features
    import lightgbm as lgb
    data=root/'data/weather/research/era5_state'/DATASET
    states=np.load(data/'states.npy',mmap_mode='r').reshape(-1,7,18)
    times=np.load(data/'valid_hour.npy',allow_pickle=False)
    origins=pd.read_parquet(out/'predictions/origins_validation.parquet')
    positions=np.array([0,0,0,len(origins)-1,len(origins)-1,len(origins)-1])
    idx=origins.origin_index.to_numpy()[positions]; leads=np.array([1,4,60,1,28,60]); grids=np.array([0,8,17,0,8,17])
    registry=load(out/'artifacts/model_registry.json'); norm=load(out/'sources/config_snapshot/normalization.json')
    rows=[]
    for model in MODELS[3:]:
        pred=np.load(out/f'predictions/{model}__validation.npy',mmap_mode='r')
        for c,target in enumerate(CHANNELS):
            record=registry[f'{model}__{target}']; l=record['L']
            booster=lgb.Booster(model_file=str(out/record['artifact']))
            x=features(states,times,idx,leads,grids,l,record.get('rolling',True),record.get('calendar',True))
            if booster.feature_name()!=list(features_names(record,l)):
                raise ValueError('Saved model feature-name contract mismatch')
            scale=norm[f'L{l}_H60']['scale'][c]; mean=norm[f'L{l}_H60']['mean'][c]
            values=booster.predict(x,num_threads=4)*scale+mean
            if c==4: values=np.maximum(values,0)
            values=values.astype(np.float32)
            saved=pred[positions,leads-1,c,grids]
            if not np.array_equal(values,saved): raise ValueError('Saved weights do not reproduce raw predictions')
            rows.append(dict(model=model,target=target,cases=len(values),max_abs_difference=float(np.max(np.abs(values-saved))),status='VERIFIED'))
    csv(out/'metrics/artifact_prediction_roundtrip.csv',rows)


def features_names(record,l):
    from training.weather_ai_baseline.experiment import feature_names
    return feature_names(l,record.get('rolling',True),record.get('calendar',True))


def reproduce(out,root):
    import tempfile
    parent=root/'.runtime/weather_ai_phase2_reproduce'; parent.mkdir(parents=True,exist_ok=True)
    scratch=Path(tempfile.mkdtemp(prefix=out.name+'_',dir=parent))
    rows=aggregate(out,scratch/'metrics')
    compared=[]
    for path in sorted((scratch/'metrics').glob('*.csv')):
        original=out/'metrics'/path.name
        if sha256(path)!=sha256(original):
            raise ValueError(f'Metric reproduction mismatch: {path.name}')
        compared.append(path.name)
    old={p.name:sha256(p) for p in (out/'figures').glob('*.png')}
    old_index=sha256(out/'figure_index.csv'); render(out)
    if old!={p.name:sha256(p) for p in (out/'figures').glob('*.png')} or old_index!=sha256(out/'figure_index.csv'):
        raise ValueError('Figure reproduction mismatch')
    result=dict(status='VERIFIED',metric_tables_recomputed=compared,metric_tables_byte_identical=True,
                figures_regenerated=len(old),figures_byte_identical=True,raw_predictions_used=True,
                full_model_retraining='NOT_AVAILABLE; not asserted',scratch=str(scratch))
    dump(out/'reproduction.json',result)
    return result


def seal(out):
    files={p.relative_to(out).as_posix():dict(bytes=p.stat().st_size,sha256=sha256(p)) for p in sorted(out.rglob('*'))
           if p.is_file() and p.name not in ('experiment_manifest.json','RUN_INCOMPLETE.json')}
    dump(out/'experiment_manifest.json',dict(experiment=out.name,status='VERIFIED',version=VERSION,dataset=DATASET,
        created_at=datetime.now(timezone.utc).isoformat(),inputs=load(out/'sources/input_hashes.json'),files=files,
        seed=load(out/'config.json')['seed'],selection_lock_sha256=sha256(out/'selection_lock.json'),
        training_complete=load(out/'training_complete.json'),scope='offline retrospective; not operational',
        prediction_identity='prediction_schema.json and common origins/lead/channel/grid arrays'))


def verify(out,root):
    out=Path(out); root=Path(root)
    manifest=load(out/'experiment_manifest.json')
    for name,info in manifest['files'].items():
        if sha256(out/name)!=info['sha256']: raise ValueError(f'Artifact checksum mismatch: {name}')
    for name,digest in manifest['inputs'].items():
        if sha256(root/name)!=digest: raise ValueError(f'Input checksum mismatch: {name}')
    check_contract(out)
    if load(out/'sources/production_guard_before.json')!=protection_guard(root): raise ValueError('Production guard mismatch')
    return dict(status='VERIFIED',files=len(manifest['files']),inputs=len(manifest['inputs']),
        predictions_common_cohort=True,reproduction=load(out/'reproduction.json')['status'])


def evaluate(out,root):
    require_kaggle()
    out=Path(out).resolve(); root=Path(root).resolve()
    if not (out/'training_complete.json').exists(): raise ValueError('Training stage not complete')
    if (out/'experiment_manifest.json').exists(): raise FileExistsError('Experiment already sealed')
    log_command(out); snapshot(out,root)
    lock=load(out/'selection_lock.json')
    if lock['training_code_sha256']!=sha256(root/'training/weather_ai_baseline/experiment.py'):
        raise ValueError('Training code changed since selection lock')
    dump(out/'evaluation_started.json',dict(timestamp=datetime.now(timezone.utc).isoformat(),
        selection_lock_sha256=sha256(out/'selection_lock.json'),metric_code_sha256=sha256(Path(__file__)),
        test_tuning=False))
    csv(out/'metrics/prediction_contract_checks.csv',check_contract(out))
    check_model_roundtrip(out,root)
    distribution_table(out,root)
    aggregate(out,out/'metrics'); model_summaries(out)
    render(out); write_reports(out)
    cmd=[sys.executable,'-m','pytest','tests/test_weather_ai_phase2.py','tests/test_era5_state_dataset.py','tests/test_weather_research_reporting.py','-q']
    result=subprocess.run(cmd,cwd=root,capture_output=True,text=True,encoding='utf-8')
    (out/'sources/tests.log').write_text('COMMAND '+json.dumps(cmd)+'\nEXIT '+str(result.returncode)+'\n'+result.stdout+result.stderr,encoding='utf-8')
    if result.returncode: raise ValueError('Tests failed; see sources/tests.log')
    reproduce(out,root)
    summary=dict(status='VERIFIED',csv_tables=len(list(out.rglob('*.csv'))),png_figures=len(list((out/'figures').glob('*.png'))),
        success_heads=load(out/'training_complete.json')['successful'],failed_heads=load(out/'training_complete.json')['failed'],
        tests=result.stdout.strip(),prediction_variants=len(MODELS))
    dump(out/'run_summary.json',summary)
    seal(out)
    checked=verify(out,root); dump(out/'verification.json',checked); seal(out)
    acceptance='\n\n**VERIFIED — nghiệm thu cuối**: tests PASS, tái tính metric từ raw predictions khớp byte, tái tạo PNG khớp SHA256, input/output checksum và production guard PASS. **GO hoàn thành Phase 2**. **GO có điều kiện Phase 3 TCN pilot offline**; **NO-GO blanket 15-day skill / operational deployment**.\n'
    for name in ('results_report.md','phase2_conclusion.md'):
        with (out/name).open('a',encoding='utf-8') as f: f.write(acceptance)
    seal(out)
    if (out/'RUN_INCOMPLETE.json').exists(): (out/'RUN_INCOMPLETE.json').unlink()
    print(json.dumps(summary,indent=2),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['evaluate','verify','render'])
    p.add_argument('--experiment',type=Path,required=True); p.add_argument('--root',type=Path,default=Path('.'))
    args=p.parse_args()
    try:
        if args.command=='evaluate': evaluate(args.experiment,args.root)
        elif args.command=='verify': print(json.dumps(verify(args.experiment,args.root),indent=2))
        else: print(f'Rendered {len(render(args.experiment))} figures')
    except Exception as exc:
        if args.command=='evaluate': dump(args.experiment/'evaluation_failed.json',dict(status='FAILED',exception=str(exc),traceback=traceback.format_exc()))
        raise


if __name__=='__main__': main()

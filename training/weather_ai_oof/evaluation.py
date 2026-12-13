"""Kaggle-only OOF diagnostics, time-block uncertainty and reproducible PNG reports.

This module evaluates base replicas and data support. It never fits correction,
selects models using outer scores, or calls forecasts operationally available.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
import pandas as pd

from weather_ai.phase5a1 import pipeline as p
from training.weather_ai_oof import experiment as e

GROUPS={'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60)}
TABLES=['metrics_by_fold_target_lead','model_comparison','oof_residual_diagnostics','residual_histogram',
        'metrics_by_month','metrics_by_season','metrics_by_grid','error_by_origin','rain_intensity_diagnostics',
        'rain_event_metrics','physical_validity','multi_seed_stability','learning_curves','paired_block_CI',
        'bootstrap_replicates','coverage_summary','missing_rejection_summary','model_complexity','failed_trials','limitations']


def continuous(forecast,reference):
    forecast=np.asarray(forecast,dtype=np.float64);reference=np.asarray(reference,dtype=np.float64)
    if forecast.shape!=reference.shape or not np.isfinite(forecast).all() or not np.isfinite(reference).all():raise ValueError('Invalid metric cohort')
    error=forecast-reference
    if not error.size:return dict(N=0,MAE=None,RMSE=None,Bias=None)
    return dict(N=int(error.size),MAE=float(np.mean(np.abs(error))),RMSE=float(np.sqrt(np.mean(error**2))),Bias=float(np.mean(error)))


def rain_scores(forecast,reference,q):
    f=np.asarray(forecast)>=q;y=np.asarray(reference)>=q
    hit=int(np.sum(f&y));miss=int(np.sum(~f&y));fa=int(np.sum(f&~y));cn=int(np.sum(~f&~y));N=hit+miss+fa+cn
    div=lambda a,b:None if b==0 else a/b
    hr=(hit+miss)*(hit+fa)/N if N else None
    return dict(hits=hit,misses=miss,false_alarms=fa,correct_negatives=cn,N=N,POD=div(hit,hit+miss),FAR=div(fa,hit+fa),
        CSI=div(hit,hit+miss+fa),ETS=None if hr is None else div(hit-hr,hit+miss+fa-hr))


def block_bootstrap(hours,deltas,block_days,replicates,seed):
    """Daily-origin aggregates with calendar gaps preserved, all lead/grid together."""
    hours=np.asarray(hours,dtype=np.int64);deltas=np.asarray(deltas,dtype=float)
    days=hours//24;lo=int(days.min());length=int(days.max()-lo+1)
    daily_sum=np.bincount(days-lo,weights=deltas,minlength=length)
    daily_count=np.bincount(days-lo,minlength=length)
    if length<2*block_days:return None,None,np.array([],dtype=float)
    sum_c=np.r_[0,np.cumsum(daily_sum)];n_c=np.r_[0,np.cumsum(daily_count)]
    sums=sum_c[block_days:]-sum_c[:-block_days];counts=n_c[block_days:]-n_c[:-block_days]
    rng=np.random.default_rng(seed);out=[];blocks=int(np.ceil(length/block_days))
    for _ in range(replicates):
        ix=rng.integers(0,len(sums),size=blocks);den=int(counts[ix].sum())
        if den:out.append(float(sums[ix].sum()/den))
    values=np.array(out);return float(np.quantile(values,.025)),float(np.quantile(values,.975)),values


def metric_tables(root,out,cfg,dest):
    p.require_kaggle(root);dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    data=e.FoldData(root);tables={k:[] for k in TABLES};failures=[]
    try:
        for year,n in zip(cfg['fold_years'],cfg['expected_origins']):
            fold=f'OOF_{year}';ids=data.role(fold,'outer_predict');hours=data.hours[ids]
            y=data.y(ids).reshape(n,60,7,18);stamp=pd.to_datetime(hours*3600,unit='s',utc=True)
            models={name:np.load(out/'predictions'/fold/(name+'.npy'),mmap_mode='r',allow_pickle=False)
                    for name in ['B2_OOF']+[f'TCN_s{s}' for s in cfg['seeds']]+['TCN_mean']}
            # Simple meteorological baselines are deterministic past-only comparators.
            for name,daily in [('Persistence',False),('DailyPersistence',True)]:
                offsets=(np.arange(60)%4)-3 if daily else np.zeros(60,dtype=int)
                values=data.states[ids[:,None]+offsets].reshape(n,60,7,18).astype(np.float32)
                models[name]=values
                target=out/'diagnostic_baselines'/fold/(name+'.npy')
                if not target.exists():e.atomic_array(target,values)
            try:
                for name,a in models.items():
                    for c,v in enumerate(p.CHANNELS):
                        unit=p.UNITS[c];err=a[:,:,c].astype(np.float64)-y[:,:,c]
                        for step in range(60):
                            tables['metrics_by_fold_target_lead'].append(dict(fold_id=fold,model=name,target=v,lead_hours=(step+1)*6,unit=unit,
                                **continuous(a[:,step,c],y[:,step,c]),split='outer_OOF',model_version=e.VERSION,status='EXPERIMENTAL'))
                        for group,(start,end) in GROUPS.items():
                            m=continuous(a[:,start:end,c],y[:,start:end,c]);m0=continuous(models['B2_OOF'][:,start:end,c],y[:,start:end,c]);dp=continuous(models['DailyPersistence'][:,start:end,c],y[:,start:end,c])
                            tables['model_comparison'].append(dict(fold_id=fold,model=name,target=v,lead_group=group,unit=unit,**m,
                                MAE_skill_vs_B2=None if not m0['MAE'] else 1-m['MAE']/m0['MAE'],
                                MAE_skill_vs_daily=None if not dp['MAE'] else 1-m['MAE']/dp['MAE'],
                                split='outer_OOF',status='EXPERIMENTAL',meaning='Prefix replica validation, not correction improvement'))
                            if name in ['B2_OOF','TCN_mean']:
                                r=-err[:,start:end]
                                tables['oof_residual_diagnostics'].append(dict(fold_id=fold,model=name,target=v,lead_group=group,unit=unit,
                                    mean_residual=float(r.mean()),median_residual=float(np.median(r)),q05=float(np.quantile(r,.05)),q95=float(np.quantile(r,.95)),
                                    min_residual=float(r.min()),max_residual=float(r.max()),N=int(r.size),residual_sign='reference-forecast',status='EXPERIMENTAL'))
                                for month in sorted(set(stamp.month)):
                                    mask=stamp.month==month
                                    tables['metrics_by_month'].append(dict(fold_id=fold,model=name,target=v,lead_group=group,origin_month=f'{year}-{month:02d}',unit=unit,
                                        **continuous(a[mask,start:end,c],y[mask,start:end,c]),status='EXPERIMENTAL'))
                                for season,months in [('DJF',[12,1,2]),('MAM',[3,4,5]),('JJA',[6,7,8]),('SON',[9,10,11])]:
                                    mask=np.isin(stamp.month,months)
                                    tables['metrics_by_season'].append(dict(fold_id=fold,model=name,target=v,lead_group=group,season=season,unit=unit,
                                        **continuous(a[mask,start:end,c],y[mask,start:end,c]),status='EXPERIMENTAL',meaning='Calendar bins, not local climatic seasons'))
                                for g in range(18):
                                    tables['metrics_by_grid'].append(dict(fold_id=fold,model=name,target=v,lead_group=group,grid=g,
                                        latitude=float(np.repeat(e.LAT,3)[g]),longitude=float(np.tile(e.LON,6)[g]),unit=unit,
                                        **continuous(a[:,start:end,c,g],y[:,start:end,c,g]),status='EXPERIMENTAL'))
                        if name in ['B2_OOF','TCN_mean']:
                            r=-err.ravel();low,high=np.quantile(r,[.005,.995])
                            if low==high:low-=.5;high+=.5
                            edges=np.linspace(low,high,61);hist,bins=np.histogram(r,bins=edges)
                            for j,count in enumerate(hist):
                                tables['residual_histogram'].append(dict(fold_id=fold,model=name,target=v,unit=unit,bin_left=float(bins[j]),bin_right=float(bins[j+1]),count=int(count),
                                    below_histogram=int((r<low).sum()),above_histogram=int((r>high).sum()),total_values=len(r),status='EXPERIMENTAL'))
                            for j,value in enumerate(np.mean(np.abs(err),axis=(1,2))):
                                tables['error_by_origin'].append(dict(fold_id=fold,model=name,target=v,origin=stamp[j].isoformat(),MAE=float(value),unit=unit,leads=60,grid=18,status='EXPERIMENTAL'))
                            tables['physical_validity'].append(dict(fold_id=fold,model=name,target=v,unit=unit,
                                minimum=float(a[:,:,c].min()),maximum=float(a[:,:,c].max()),negative_count=int((a[:,:,c]<0).sum()),
                                total_values=int(a[:,:,c].size),dewpoint_above_temperature=int((a[:,:,1]>a[:,:,0]).sum()) if c==1 else None,
                                rule='Nonnegative support for tp/SSR only; STR signed, no new projection',status='EXPERIMENTAL'))
                    if name in ['B2_OOF','TCN_mean','Persistence','DailyPersistence']:
                        for group,(start,end) in GROUPS.items():
                            rain=a[:,start:end,4];ref=y[:,start:end,4]
                            for q in cfg['rain_thresholds']:
                                tables['rain_event_metrics'].append(dict(fold_id=fold,model=name,lead_group=group,threshold_mm_6h=q,**rain_scores(rain,ref,q),
                                    status='EXPERIMENTAL',denominator_zero='numeric blank=NOT_AVAILABLE; no fabricated zero FAR'))
                            for lower,upper in [(0,.1),(.1,1),(1,5),(5,10),(10,None)]:
                                mask=(ref>=lower)&((ref<upper) if upper is not None else True)
                                tables['rain_intensity_diagnostics'].append(dict(fold_id=fold,model=name,lead_group=group,lower_mm_6h=lower,upper_mm_6h=upper,
                                    **continuous(rain[mask],ref[mask]),unit='mm/6h',status='EXPERIMENTAL' if mask.any() else 'NOT_AVAILABLE',
                                    reason='Same observed intensity bin; dependent origin-lead-grid cases' if mask.any() else 'No reference cases in bin'))
                # Seed variation is descriptive, not calibrated forecast uncertainty.
                seeds=np.stack([np.asarray(models[f'TCN_s{s}']) for s in cfg['seeds']])
                spread=seeds.astype(np.float64).std(axis=0,ddof=0)
                for c,v in enumerate(p.CHANNELS):
                    for group,(start,end) in GROUPS.items():
                        tables['multi_seed_stability'].append(dict(fold_id=fold,target=v,lead_group=group,unit=p.UNITS[c],seed_count=3,
                            mean_optimization_std=float(spread[:,start:end,c].mean()),max_optimization_std=float(spread[:,start:end,c].max()),
                            status='EXPERIMENTAL',meaning='Optimization variation only, not atmospheric uncertainty/CRPS'))
                        delta=np.mean(np.abs(models['TCN_mean'][:,start:end,c].astype(float)-y[:,start:end,c])-np.abs(models['B2_OOF'][:,start:end,c].astype(float)-y[:,start:end,c]),axis=(1,2))
                        for block in cfg['bootstrap']['calendar_block_days']:
                            seed=cfg['bootstrap']['seed']+year*100+c*10+start+block
                            low,high,rep=block_bootstrap(hours,delta,block,cfg['bootstrap']['replicates'],seed)
                            identity=f'{fold}_{v}_{group}_b{block}'
                            tables['paired_block_CI'].append(dict(comparison_id=identity,fold_id=fold,target=v,lead_group=group,unit=p.UNITS[c],
                                model='TCN_mean',baseline='B2_OOF',delta_MAE=float(delta.mean()),CI_low=low,CI_high=high,block_days=block,
                                replicates=len(rep),origins=n,status='EXPERIMENTAL' if len(rep) else 'NOT_AVAILABLE',
                                interpretation='Nominal exploratory CI; same full-origin block; no multiple-testing adjustment or OOF model selection'))
                            tables['bootstrap_replicates'].extend(dict(comparison_id=identity,replicate=j,delta_MAE=float(x)) for j,x in enumerate(rep))
                tables['coverage_summary'].append(dict(fold_id=fold,expected_origins=n,actual_origins=len(ids),models=5,targets=7,leads=60,grid=18,
                    primary_values_per_model=n*7560,status='VERIFIED'))
                tables['missing_rejection_summary'].append(dict(fold_id=fold,expected_origins=n,accepted_origins=n,missing_origins=0,rejected_origins=0,
                    reason='Fixed audited complete cohort, no new exclusions; original ERA5 gaps already excluded in Phase1',status='VERIFIED'))
            finally:
                for a in models.values():
                    if getattr(a,'_mmap',None) is not None:a._mmap.close()
        for file in sorted((out/'fits').glob('*/receipt.json')):
            r=p.b.read(file)
            tables['model_complexity'].append(dict(model_id=r['model_id'],fold_id=r['fold_id'],family=r['family'],role=r['role'],L=r['L'],
                seed=r['seed'],fit_seconds=r['seconds'],**r['model_complexity'],status='VERIFIED'))
            curve=pd.read_csv(file.parent/'learning_curves.csv')
            if r['family']=='LightGBM':
                for row in curve.itertuples():tables['learning_curves'].append(dict(model_id=row.model_id,fold_id=r['fold_id'],family='LightGBM',role=r['role'],
                    step=row.iteration,split=row.role,metric='sampled_native_MAE_before_tp_floor',value=row.MAE,unit=row.unit,target=row.target,status='EXPERIMENTAL'))
            else:
                for row in curve.itertuples():
                    tables['learning_curves'].append(dict(model_id=row.model_id,fold_id=r['fold_id'],family='TCN',role=r['role'],step=row.epoch,split='train',
                        metric='scaled_Huber',value=row.train_scaled_huber,unit='1',target='all7',status='EXPERIMENTAL'))
                    if pd.notna(row.inner_tune_scaled_MAE):tables['learning_curves'].append(dict(model_id=row.model_id,fold_id=r['fold_id'],family='TCN',role=r['role'],step=row.epoch,
                        split='inner_tune',metric='scaled_MAE',value=row.inner_tune_scaled_MAE,unit='1',target='all7',status='EXPERIMENTAL'))
        for file in sorted((out/'failures').glob('*.json')):
            r=p.b.read(file);job=r.get('current_job') or {}
            tables['failed_trials'].append(dict(path=file.relative_to(out).as_posix(),stage=r['stage'],model_id=job.get('model_id'),
                at=r['at'],status='FAILED',traceback=r['traceback'],meaning='Recorded attempt; no inferred unlogged failure count'))
        tables['limitations']=[dict(item=k,status=s,reason=v) for k,s,v in [
            ('Correction skill','NOT_AVAILABLE','No correction model or bias parameter fit; OOF error is not correction improvement'),
            ('Operational availability','NOT_AVAILABLE','FinalERA5, no actual_available_at/live initialization source/independent station/prospective test'),
            ('Frozen final comparison','NOT_AVAILABLE','Different fit history/architecture selection/cohort; no direct frozen-vs-OOF ranking'),
            ('Historical model-family choice','EXPERIMENTAL',cfg['lineage_interpretation']),
            ('Atmospheric uncertainty','NOT_AVAILABLE','Three optimization seeds do not define calibrated atmospheric ensemble'),
            ('Unlogged historical attempts','NOT_AVAILABLE','Only current failure markers counted; no inferred zero'),
            ('True RAM/disk peak','NOT_AVAILABLE','Resource sampler gives observed maxima; GPU allocator peak separately measured when available'),
            ('Statistical significance','EXPERIMENTAL','Paired calendar30/60day blocks, nominal intervals with no multiplicity adjustment; not IID cases'),
            ('Independent Phase5A.2 acceptance','PROPOSED','Must audit materialized support before Phase5B correction'),
            ('Learning loss comparison','EXPERIMENTAL','Train scaled Huber differs from tune scaled MAE; distinct axes/legend, not overfitting ratio of same loss')]]
        for name,rows in tables.items():
            columns=['path','stage','model_id','at','status','traceback','meaning'] if name=='failed_trials' and not rows else None
            e.csv(dest/(name+'.csv'),rows,columns=columns)
    finally:data.close()


def render(root,out,cfg,tables_dir,figure_dir):
    p.require_kaggle(root)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import dates as mdates
    plt.rcParams.update({'font.size':9,'axes.titlesize':10,'axes.labelsize':9,'legend.fontsize':7,'savefig.dpi':300})
    tables_dir=Path(tables_dir);figure_dir=Path(figure_dir);figure_dir.mkdir(parents=True,exist_ok=True)
    frames={n:pd.read_csv(tables_dir/(n+'.csv')) for n in TABLES}
    index=[];colors={'B2_OOF':'#2563a6','TCN_mean':'#cf6122'}

    def finish(fig,name,source,caption,unit):
        fig.suptitle(name.replace('_',' ')+'\n'+p.DATASET+' | '+e.VERSION+' | outer OOF2020–2023',fontsize=10)
        target=figure_dir/(name+'.png');fig.savefig(target,dpi=300,metadata={'Software':'Weather AI Phase5A1 locked renderer'})
        plt.close(fig)
        index.append(dict(figure=name,path='figures/'+target.name,source_csv=source+'.csv',source_sha256=p.b.sha(tables_dir/(source+'.csv')),
            caption=caption,units=unit,split='outer_OOF',dataset_version=p.DATASET,model_version=e.VERSION,dpi=300,status='VERIFIED',
            visual_QA='NOT_AVAILABLE pending displayed full-size review; format/source provenance verified'))

    fig,ax=plt.subplots(figsize=(11,5),layout='constrained')
    registry=pd.read_csv(out/'oof_fold_registry.csv')
    for j,fold in enumerate(registry.fold_id.unique()):
        for role,color,offset in [('inner_fit','#4078a5',-.2),('inner_tune','#e6a23c',0),('outer_refit','#8eb7c4',.2),('outer_predict','#3b9466',.4)]:
            r=registry[(registry.fold_id==fold)&(registry.role==role)].iloc[0]
            start=mdates.date2num(pd.Timestamp(r.first_hour*3600,unit='s').to_pydatetime());end=mdates.date2num(pd.Timestamp((r.last_hour+6)*3600,unit='s').to_pydatetime())
            ax.broken_barh([(start,end-start)],(j+offset,.16),facecolors=color,label=role if j==0 else None)
        boundary=registry[(registry.fold_id==fold)&(registry.role=='outer_refit')].iloc[0].max_label_hour
        ax.plot([mdates.date2num(pd.Timestamp(boundary*3600,unit='s').to_pydatetime())]*2,[j-.25,j+.6],':',color='black',lw=1)
    ax.set(yticks=np.arange(4)+.15,yticklabels=registry.fold_id.unique(),xlabel='UTC calendar time; dotted line=last refit label',ylabel='Fold and temporal role')
    ax.xaxis_date();ax.xaxis.set_major_locator(mdates.YearLocator(2));ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'));ax.legend(ncol=4,loc='upper left')
    # Explicit separate timeline source CSV copied so figure is reproducible independently.
    shutil.copyfile(out/'oof_fold_registry.csv',tables_dir/'fold_timeline.csv')
    finish(fig,'01_fold_timeline','fold_timeline','Locked prefix/tune/refit/prediction windows. Gaps inside early fit coverage are shown in source indices; bars indicate extent only. Purge boundaries not new data.','UTC')

    fig,ax=plt.subplots(figsize=(10,4.5),layout='constrained');d=frames['coverage_summary']
    x=np.arange(len(d));ax.bar(x-.17,d.expected_origins,.34,label='Expected');ax.bar(x+.17,d.actual_origins,.34,label='Materialized')
    ax.set(xticks=x,xticklabels=d.fold_id,xlabel='Outer fold',ylabel='Distinct forecast origins');ax.legend()
    finish(fig,'02_coverage','coverage_summary','Expected and produced origin counts; each origin contains all7targets/60leads/18grid. Counts are not IID cases.','origins')

    fig,axes=plt.subplots(4,2,figsize=(11,13),layout='constrained');hist=frames['residual_histogram']
    for ax,target in zip(axes.flat,p.CHANNELS):
        for model,color in colors.items():
            # Individual fold bins differ; draw each as light trace, never sum misaligned bins.
            for j,(_,g) in enumerate(hist[(hist.target==target)&(hist.model==model)].groupby('fold_id')):
                ax.plot((g.bin_left+g.bin_right)/2,g['count']/g.total_values,color=color,alpha=.45,label=model if j==0 else None)
        ax.set(title=target,xlabel='Residual reference−forecast ['+p.UNITS[p.CHANNELS.index(target)]+']',ylabel='Bin count / all values');ax.legend()
    axes.flat[-1].axis('off');finish(fig,'03_residual_distributions','residual_histogram','Per-fold binned residuals; central0.5–99.5% displayed, tail counts retained in CSV; no Gaussian assumption.','native target units')

    fig,axes=plt.subplots(4,2,figsize=(11,13),layout='constrained');d=frames['metrics_by_fold_target_lead']
    for ax,target in zip(axes.flat,p.CHANNELS):
        for model,color in colors.items():
            # Fold sizes differ slightly; use explicit weighted aggregation independent of pandas API version.
            subset=d[(d.target==target)&(d.model==model)]
            g=subset.assign(weighted=subset.Bias*subset.N).groupby('lead_hours').agg(weighted=('weighted','sum'),N=('N','sum'));ax.plot(g.index,g.weighted/g.N,color=color,label=model)
        ax.axhline(0,color='black',lw=.7);ax.set(title=target,xlabel='Lead [hours]',ylabel='Bias forecast−reference ['+p.UNITS[p.CHANNELS.index(target)]+']');ax.legend()
    axes.flat[-1].axis('off');finish(fig,'04_bias_by_lead','metrics_by_fold_target_lead','Count-weighted OOF Bias by lead; positive means forecast above reference; no operational claim.','native target units')

    fig,axes=plt.subplots(4,2,figsize=(11,13),layout='constrained');d=frames['model_comparison']
    for ax,target in zip(axes.flat,p.CHANNELS):
        subset=d[(d.target==target)&d.model.isin(colors)]
        for model,color in colors.items():
            g=subset[subset.model==model].copy();g['sabs']=g.MAE*g.N;g['ssq']=g.RMSE**2*g.N
            g=g.groupby('fold_id').agg(sabs=('sabs','sum'),ssq=('ssq','sum'),N=('N','sum'));x=np.arange(len(g))
            ax.plot(x,g.sabs/g.N,'o-',color=color,label=model+' MAE');ax.plot(x,np.sqrt(g.ssq/g.N),'s--',color=color,label=model+' RMSE')
        ax.set(title=target,xticks=x,xticklabels=['2020','2021','2022','2023'],xlabel='Outer prediction year',ylabel='Error ['+p.UNITS[p.CHANNELS.index(target)]+']');ax.legend()
    axes.flat[-1].axis('off');finish(fig,'05_fold_MAE_RMSE','model_comparison','OOF error across expanding-prefix years; changing weather/training support prevents architecture-only causal interpretation.','native target units')

    fig,axes=plt.subplots(4,2,figsize=(11,13),layout='constrained');d=frames['error_by_origin']
    for ax,target in zip(axes.flat,p.CHANNELS):
        for model,color in colors.items():
            g=d[(d.target==target)&(d.model==model)].copy();g['date']=pd.to_datetime(g.origin,utc=True).dt.floor('D');g=g.groupby('date').MAE.mean()
            ax.plot(g.index,g.values,color=color,lw=.6,label=model)
        ax.set(title=target,xlabel='Origin date [UTC]',ylabel='Daily mean origin MAE ['+p.UNITS[p.CHANNELS.index(target)]+']');ax.legend()
    axes.flat[-1].axis('off');finish(fig,'06_error_over_time','error_by_origin','Daily averages of each origin’s full60lead/18grid MAE; calendar gaps retained; no smoothing across fold gaps.','native target units')

    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout='constrained');d=frames['rain_intensity_diagnostics']
    for ax,metric in zip(axes,['Bias','RMSE']):
        for model,color in colors.items():
            subset=d[d.model==model].copy();subset['value']=subset[metric]*subset.N if metric=='Bias' else subset[metric]**2*subset.N
            g=subset.groupby('lower_mm_6h').agg(value=('value','sum'),N=('N','sum'));val=g.value/g.N
            if metric=='RMSE':val=np.sqrt(val)
            ax.plot(np.arange(len(g)),val,'o-',color=color,label=model)
        ax.set(xticks=np.arange(5),xticklabels=['[0,.1)','[.1,1)','[1,5)','[5,10)','≥10'],xlabel='Observed rain bin [mm/6h]',ylabel=metric+' [mm/6h]');ax.legend()
    finish(fig,'07_rain_intensity','rain_intensity_diagnostics','Rain Bias/RMSE within observed amount bins, full OOF; different losses and event detection reported separately.','mm/6h')

    fig,axes=plt.subplots(2,2,figsize=(12,8),layout='constrained');d=frames['learning_curves']
    for ax,(family,split) in zip(axes.flat,[('LightGBM','train'),('LightGBM','inner_tune'),('TCN','train'),('TCN','inner_tune')]):
        subset=d[(d.family==family)&(d.split==split)&(d.role=='inner')]
        # TCN scaled aggregate; LGB display2t only to preserve unit on the axis.
        if family=='LightGBM':subset=subset[subset.target=='2t']
        for model,g in subset.groupby('model_id'):ax.plot(g.step,g.value,label=model.replace('OOF_','').replace('inner_',''),alpha=.8,lw=.8)
        ax.set(title=family+' '+split,xlabel='Round' if family=='LightGBM' else 'Epoch',ylabel='2t sampled MAE [K]' if family=='LightGBM' else 'Scaled Huber [1]' if split=='train' else 'Scaled MAE [1]')
        ax.legend(fontsize=5,ncol=2)
    finish(fig,'08_learning_curves','learning_curves','Actual inner-model curves. TCN train Huber and tune MAE differ; no direct overfit ratio. Full per-target and refit traces in CSV.','K / dimensionless as panel labels')

    fig,axes=plt.subplots(4,2,figsize=(11,13),layout='constrained');d=frames['multi_seed_stability']
    for ax,target in zip(axes.flat,p.CHANNELS):
        subset=d[d.target==target]
        for fold,g in subset.groupby('fold_id'):
            g=g.set_index('lead_group').reindex(GROUPS);ax.plot(np.arange(4),g.mean_optimization_std,'o-',label=fold)
        ax.set(title=target,xticks=np.arange(4),xticklabels=['6–24h','2–3d','4–7d','8–15d'],xlabel='Lead group',ylabel='Mean seed std ['+p.UNITS[p.CHANNELS.index(target)]+']');ax.legend()
    axes.flat[-1].axis('off');finish(fig,'09_seed_variation','multi_seed_stability','Three fixed optimization seeds, population std; not calibrated atmospheric uncertainty or prediction intervals.','native target units')

    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout='constrained');d=frames['missing_rejection_summary'];x=np.arange(len(d))
    axes[0].bar(x,d.accepted_origins,label='Accepted');axes[0].set(xticks=x,xticklabels=d.fold_id,xlabel='Outer fold',ylabel='Distinct origins');axes[0].legend()
    axes[1].bar(x-.15,d.missing_origins,.3,label='Missing');axes[1].bar(x+.15,d.rejected_origins,.3,label='New rejections');axes[1].set(xticks=x,xticklabels=d.fold_id,xlabel='Outer fold',ylabel='Missing/rejected origins');axes[1].legend();axes[1].set_ylim(0,max(1,float(d.missing_origins.max()),float(d.rejected_origins.max()))*1.1)
    finish(fig,'10_missing_rejections','missing_rejection_summary','No missing keys is measured only on locked eligible cohort; original ERA5 gaps are outside it, not evidence archive is continuous.','origins')
    e.csv(tables_dir/'figure_index.csv',index)
    return index


def write_reports(root,out,cfg):
    copy=(root/p.FOLDER/'PROTOCOL.md').read_text(encoding='utf-8')
    (out/'methods_report.md').write_text(copy,encoding='utf-8')
    comparison=pd.read_csv(out/'model_comparison.csv')
    # Results are explained as observed tradeoffs, not a new correction claim.
    summary=[]
    for target,g in comparison[comparison.model.isin(['B2_OOF','TCN_mean'])].groupby('target'):
        for model,z in g.groupby('model'):
            summary.append(dict(target=target,model=model,N=int(z.N.sum()),MAE=float(np.average(z.MAE,weights=z.N)),
                RMSE=float(np.sqrt(np.average(z.RMSE**2,weights=z.N))),Bias=float(np.average(z.Bias,weights=z.N)),unit=z.unit.iloc[0]))
    e.csv(out/'results_summary.csv',summary)
    ranges=pd.read_csv(out/'physical_validity.csv');rain=pd.read_csv(out/'rain_intensity_diagnostics.csv')
    counts=pd.read_csv(out/'coverage_summary.csv')
    text=['# Phase5A.1 — kết quả OOF từ Kaggle','',f'Experiment {p.EXPERIMENT}; run {out.name}; dataset {p.DATASET}.',
        '', '**VERIFIED:** '+str(int(counts.actual_origins.sum()))+' unique outer origins,4folds,all7targets/60leads/18grid; identity/reference/receipts verified in consolidation.',
        '', '**EXPERIMENTAL:** results_summary.csv/model_comparison.csv show measured losses, not correction skill. Per-fold MAE/RMSE/Bias and residual median/tails remain in detailed tables.']
    for r in summary:
        text.append(f"- {r['target']} {r['model']}: MAE={r['MAE']:.8g}, RMSE={r['RMSE']:.8g}, Bias={r['Bias']:.8g} {r['unit']} (N={r['N']} correlated values).")
    text += ['', '**EXPERIMENTAL — interpretation:** compare fold/month/grid/lead tables before generalizing. Longer training prefix, different verification year and selected history change simultaneously; year-to-year differences cannot identify a single causal mechanism. Negative/positive Bias indicates under/overprediction of ERA5, not independent station truth. Low rainfall MAE can coexist with large heavy-rain errors; read intensity and contingency tables, do not infer alert quality from amount loss alone.']
    for model in ['B2_OOF','TCN_mean']:
        cells=comparison[comparison.model==model]
        text.append(f"- {model} numerical MAE gains vs daily persistence: {int((cells.MAE_skill_vs_daily>0).sum())}/{len(cells)} fold×target×lead-group cells; not independent tests or a correction result. Inspect season/lead differences; daily persistence retains diurnal state without estimating dynamics.")
        heavy=rain[(rain.model==model)&(rain.lower_mm_6h==10)&(rain.N>0)]
        if heavy.N.sum():text.append(f"- {model} heavy-rain bins: N={int(heavy.N.sum())}, pooled Bias={np.average(heavy.Bias,weights=heavy.N):.8g}mm/6h. Mean regression/robust-loss shrinkage is a hypothesis; no causal ablation of upper air here.")
        ssr=ranges[(ranges.model==model)&(ranges.target=='ssr')]
        text.append(f"- {model}: SSR negatives {int(ssr.negative_count.sum())}/{int(ssr.total_values.sum())}; support validity and error loss are distinct checks. STR remains signed.")
    text += ['', '**NOT_AVAILABLE:** operational initial-state availability, independent station/prospective confirmation, correction improvement, calibrated probabilities/full CRPS, RAW/MOSV14 joint OOF comparison. No soil inputs.',
        '', '**EXPERIMENTAL:** paired block30/60day nominal CIs are descriptive, no multiplicity correction.3seeds measure optimization variation. Model-family/loss prior inherited from already-viewed research; actual fits/selection/scalers are nested prefix-only, not historically blind discovery.',
        '', '**VERIFIED:** raw Parquet/NPY/checkpoints/selection/scalers/source snapshots retained. Reported failure markers are logged attempts only; missing history not inferred zero. Actual resource sampler values are observed maxima, not guaranteed true peak.',
        '', '**GO:** materialized OOF for independent Phase5A.2 audit, conditional on imported checksum/receipt/fixtures acceptance. **NO-GO Phase5B** until Phase5A.2 accepts residual support; **NO-GO operational/promote**. No M1/M2/M3 fit or production/RAG/CDS changes.']
    (out/'results_report.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    (out/'phase5a1_conclusion.md').write_text('OOF_GENERATED_PENDING_PHASE5A2. Base OOF generation is not correction fitting or operational approval. Independent Phase5A.2 acceptance required; Phase5B BLOCKED; CDS PAUSED_WAITING_FOR_CDS; no MOSV14/RAG changes.\n',encoding='utf-8')
    dictionary=[('MAE','mean(abs(forecast-reference))','target unit','lower'),('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower'),
        ('Bias','mean(forecast-reference)','target unit','signed positive=forecast high'),('residual','reference-forecast','target unit','target for later Phase5B only, not fit here'),
        ('POD','hits/(hits+misses)','1','higher'),('FAR','false_alarms/(hits+false_alarms)','1','lower; no-alert undefined'),
        ('CSI','hits/(hits+misses+false_alarms)','1','higher'),('ETS','(hits-hr)/(hits+misses+false_alarms-hr); hr=(hits+misses)*(hits+false_alarms)/N','1','higher'),
        ('MAE_skill','1-MAE_model/MAE_named_baseline','1','higher'),('paired_delta','MAE_TCNmean-MAE_B2','target unit','negative favors TCN'),
        ('optimization_std','std(seed_predictions,ddof=0)','target unit','descriptive, not atmospheric spread'),('coverage','produced unique origins/expected locked origins','1','data availability not skill')]
    e.csv(out/'metric_dictionary.csv',[dict(metric=n,formula=f,unit=u,direction=d,aggregation='declared fold/target/lead/origin-month/grid; same cohort',zero_denominator='NOT_AVAILABLE numeric blank + reason') for n,f,u,d in dictionary])
    e.csv(out/'missing_metrics.csv',[dict(table='rain_event_metrics.csv',fold_id=r.fold_id,model=r.model,lead_group=r.lead_group,threshold=r.threshold_mm_6h,
        metric=k,status='NOT_AVAILABLE',reason='Zero denominator; missing is not zero') for r in pd.read_csv(out/'rain_event_metrics.csv').itertuples() for k in ['POD','FAR','CSI','ETS'] if pd.isna(getattr(r,k))],
        columns=['table','fold_id','model','lead_group','threshold','metric','status','reason'])


def evaluate(root,out,cfg):
    p.require_kaggle(root)
    if not (out/'consolidation_complete.json').exists():raise ValueError('Consolidation required before diagnostics')
    with e.telemetry(out/'telemetry','evaluation'):
        metric_tables(root,out,cfg,out)
        render(root,out,cfg,out,out/'figures')
        e.fixtures(root,out,cfg)
        fixture=e.fixture_check(root,out,cfg);p.b.write(out/'fixtures/kaggle_fixture_check.json',fixture)
        write_reports(root,out,cfg)
    p.b.write(out/'evaluation_complete.json',dict(status='EXPERIMENTAL_OOF_DIAGNOSTICS_COMPLETE',correction_fitted=False))


def package(root,out,cfg):
    p.require_kaggle(root)
    if not (out/'evaluation_complete.json').exists():raise ValueError('Evaluation required before export')
    # Regenerate full diagnostics and PNG from numeric intermediates on Kaggle only.
    with tempfile.TemporaryDirectory(prefix='phase5a1_replay_',dir='/kaggle/working') as tmp:
        temp=Path(tmp);metric_tables(root,out,cfg,temp);render(root,out,cfg,temp,temp/'figures')
        csv_names=TABLES+['figure_index','fold_timeline']
        tables_equal=all(p.b.sha(out/(n+'.csv'))==p.b.sha(temp/(n+'.csv')) for n in csv_names)
        pngs=sorted((out/'figures').glob('*.png'));png_equal=len(pngs)==10 and all(p.b.sha(x)==p.b.sha(temp/'figures'/x.name) for x in pngs)
        p.b.write(out/'reproduction.json',dict(status='VERIFIED' if tables_equal and png_equal else 'FAILED',tables_equal=tables_equal,png_equal=png_equal,
            tables=len(csv_names),PNG=len(pngs),scope='Full metric tables recomputed from saved forecast arrays/canonical references; PNG rendered again on same Kaggle runtime; not independent retraining'))
        if not tables_equal or not png_equal:raise ValueError('Kaggle diagnostic/render replay differs')
    e.verify_materialized(root,out,cfg,local=False)
    if (out/'RUN_INCOMPLETE.json').exists():(out/'RUN_INCOMPLETE.json').unlink()
    # Runtime attempts may have retained stale temporary artifacts after hard interrupts.
    if any('.partial' in part for path in out.rglob('*') for part in path.relative_to(out).parts):
        raise ValueError('Uncommitted partial artifacts retained; inspect checkpoint and explicit recovery before export')
    p.b.write(out/'completion.json',dict(status='OOF_GENERATED_PENDING_PHASE5A2',experiment_id=p.EXPERIMENT,run_id=out.name,
        origins=sum(cfg['expected_origins']),correction_training=False,operational=False))
    p.b.write(out/'experiment_manifest.json',dict(status='OOF_GENERATED_PENDING_PHASE5A2',experiment_id=p.EXPERIMENT,run_id=out.name,
        dataset=p.DATASET,input_manifest_sha256=p.b.sha(root/'dataset_upload_manifest.json'),files=p.b.files(out),
        scope='Kaggle base OOF generation, no correction. Local import integrity/fixture is not Phase5A.2 scientific acceptance'))

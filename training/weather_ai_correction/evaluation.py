"""Kaggle point-correction verification, paired calendar blocks and PNG evidence.

Predictions and factorized identity/reference payloads are the primary evidence.
No model fitting or model selection is performed by the final evaluator.
"""
from pathlib import Path
import hashlib
import shutil
import tempfile

import numpy as np
import pandas as pd

from training.weather_ai_correction import experiment as e


def continuous(p,y):
    p=np.asarray(p,dtype=float);y=np.asarray(y,dtype=float)
    if p.shape!=y.shape or not np.isfinite(p).all() or not np.isfinite(y).all():raise ValueError('Invalid matched metric cohort')
    d=p-y
    return dict(N=int(d.size),MAE=float(np.abs(d).mean()) if d.size else None,
        RMSE=float(np.sqrt((d*d).mean())) if d.size else None,Bias=float(d.mean()) if d.size else None)


def rain(p,y,q):
    p=np.asarray(p)>=q;y=np.asarray(y)>=q
    h=int(np.sum(p&y));m=int(np.sum(~p&y));f=int(np.sum(p&~y));c=int(np.sum(~p&~y));n=h+m+f+c
    div=lambda a,b:None if not b else a/b
    hr=(h+m)*(h+f)/n if n else 0
    return dict(N=n,hits=h,misses=m,false_alarms=f,correct_negatives=c,POD=div(h,h+m),FAR=div(f,h+f),CSI=div(h,h+m+f),ETS=div(h-hr,h+m+f-hr))


def pair_blocks(hours,stats,days,reps,seed):
    """Sufficient sums/counts; retain calendar gaps, all lead/grid of origin together.

    stats columns: count,abs_A,sq_A,err_A,abs_B,sq_B,err_B. RMSE is
    recomputed from resampled sums, never bootstrapped from origin-RMSE deltas.
    """
    hours=np.asarray(hours,dtype=np.int64);stats=np.asarray(stats,dtype=float)
    if stats.shape!=(len(hours),7) or not np.isfinite(stats).all():raise ValueError('Paired sufficient-stat contract')
    day=hours//24;lo=int(day.min());length=int(day.max()-lo+1)
    if length<2*days:return np.empty((0,3))
    daily=np.zeros((length,7));np.add.at(daily,day-lo,stats)
    cum=np.vstack([np.zeros(7),np.cumsum(daily,axis=0)]);blocks=cum[days:]-cum[:-days]
    rng=np.random.default_rng(seed);ix=rng.integers(0,len(blocks),size=(reps,int(np.ceil(length/days))))
    sums=blocks[ix].sum(axis=1);sums=sums[sums[:,0]>0];n=sums[:,0]
    return np.c_[(sums[:,1]-sums[:,4])/n,np.sqrt(sums[:,2]/n)-np.sqrt(sums[:,5]/n),(sums[:,3]-sums[:,6])/n]


def event_blocks(hours,a,b,days,reps,seed):
    """Paired H/M/F/C counts per origin. Return metric deltas; NaN if undefined."""
    day=np.asarray(hours,dtype=np.int64)//24;lo=int(day.min());length=int(day.max()-lo+1)
    if length<2*days:return np.empty((0,4))
    daily=np.zeros((length,8));np.add.at(daily,day-lo,np.c_[a,b])
    cum=np.vstack([np.zeros(8),np.cumsum(daily,axis=0)]);blocks=cum[days:]-cum[:-days]
    rng=np.random.default_rng(seed);ix=rng.integers(0,len(blocks),size=(reps,int(np.ceil(length/days))))
    v=blocks[ix].sum(axis=1)
    def scores(x):
        h,m,f,c=x.T;n=h+m+f+c
        with np.errstate(divide='ignore',invalid='ignore'):
            hr=(h+m)*(h+f)/n
            return np.c_[h/(h+m+f),h/(h+m),f/(h+f),(h-hr)/(h+m+f-hr)]
    return scores(v[:,:4])-scores(v[:,4:])


def origin_stats(p,y):
    d=np.asarray(p,dtype=float)-y
    return np.c_[np.full(len(d),d.shape[1]*d.shape[2]),np.abs(d).sum(axis=(1,2)),(d*d).sum(axis=(1,2)),d.sum(axis=(1,2))]


def origin_events(p,y,q):
    a=p>=q;b=y>=q
    return np.stack([np.sum(z,axis=(1,2)) for z in [a&b,~a&b,a&~b,~a&~b]],axis=1)


def metrics_for(values,y,thresholds):
    rows=[]
    for c,target in enumerate(e.CHANNELS):
        rows.append(dict(target=target,unit=e.UNITS[c],**continuous(values[:,:,c],y[:,:,c])))
    r=[rain(values[:,:,4],y[:,:,4],q) for q in thresholds]
    return rows,r


def choose_candidates(records):
    """Rain Pareto guard then Phase5A primary score. No audit labels accepted."""
    if not records or any(x.get('role')!='selection' for x in records):raise ValueError('Selection-only records required')
    if any(not np.isfinite([r[k] for k in ['primary_score','rain_MAE','rain_RMSE','rain_mean_CSI']]).all() for r in records):raise ValueError('Undefined selection statistic')
    eligible=[]
    for i,a in enumerate(records):
        va=np.array([a['rain_MAE'],a['rain_RMSE'],-a['rain_mean_CSI']])
        dominated=False
        for j,b in enumerate(records):
            vb=np.array([b['rain_MAE'],b['rain_RMSE'],-b['rain_mean_CSI']])
            if i!=j and np.all(vb<=va) and np.any(vb<va):dominated=True
        if not dominated:eligible.append(a)
    return min(eligible,key=lambda a:(a['primary_score'],a['order']))['arm'],eligible


def lock_selection(data,out,cfg):
    e.require_kaggle(data.root);out=Path(out)
    if (out/'selection_lock.json').exists():raise FileExistsError('Selection already locked')
    # Fit-only reference scales are used for dimensionless multi-target selection,
    # not for features, offsets or test normalization.
    fit=data.labels(data.roles['fit'],'fit');scales=fit.std(axis=(0,1,3));scales=np.where(scales>0,scales,1.)
    e.write(out/'models/selection_scales.json',dict(scale=scales.tolist(),ddof=0,fit_origin_hash=e.fingerprint(data.roles['fit']),source='fit-only labels',feature_scaling=False))
    y=data.labels(data.roles['selection'],'selection');rows=[];locked={}
    for base in e.BASES:
        records=[]
        for order,arm in enumerate(e.ARMS):
            with e.mapped(out/f'predictions/selection/{base}__{arm}.npy') as a:
                m,r=metrics_for(a,y,cfg['rain_thresholds'])
            record=dict(base=base,arm=arm,role='selection',order=order,primary_score=float(np.mean([x['MAE']/s for x,s in zip(m,scales)])),
                rain_MAE=m[4]['MAE'],rain_RMSE=m[4]['RMSE'],rain_mean_CSI=float(np.mean([x['CSI'] for x in r])))
            records.append(record)
        m3,eligible=choose_candidates([r for r in records if r['arm'] in ['M3_l1','M3_l2']])
        pool=[r for r in records if not r['arm'].removeprefix('M4_').startswith('M3') or r['arm'].removeprefix('M4_')==m3]
        selected,eligible=choose_candidates(pool);locked[base]=dict(M3_selected=m3,selected=selected,eligible=[x['arm'] for x in eligible])
        rows.extend(records)
    e.csv(out/'selection_trials.csv',rows)
    lock=dict(status='LOCKED_BEFORE_AUDIT',models=locked,selection_origin_hash=e.fingerprint(data.roles['selection']),
        fit_origin_hash=e.fingerprint(data.roles['fit']),config_sha256=e.sha(data.root/'kaggle/weather_ai/phase5b/config.json'),
        scales_sha256=e.sha(out/'models/selection_scales.json'),rule=cfg['selection'],audit_used=False)
    e.write(out/'selection_lock.json',lock)
    return lock


def development_scores(data,out,cfg,arms,stage):
    e.require_kaggle(data.root);rows=[];events=[]
    for role in ['fit','selection']:
        y=data.labels(data.roles[role],role)
        for base in e.BASES:
            for arm in arms:
                with e.mapped(Path(out)/f'predictions/{role}/{base}__{arm}.npy') as p:
                    for group,(s,z) in e.GROUPS.items():
                        for c,target in enumerate(e.CHANNELS):rows.append(dict(role=role,base=base,arm=arm,target=target,lead_group=group,unit=e.UNITS[c],**continuous(p[:,s:z,c],y[:,s:z,c])))
                        for q in cfg['rain_thresholds']:events.append(dict(role=role,base=base,arm=arm,lead_group=group,q=q,**rain(p[:,s:z,4],y[:,s:z,4],q)))
    e.csv(Path(out)/f'development/{stage}_metrics.csv',rows);e.csv(Path(out)/f'development/{stage}_rain.csv',events)


def tables(data,out,cfg,dest,roles=('fit','selection','audit'),bootstrap=True):
    e.require_kaggle(data.root);out=Path(out);dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    store={k:[] for k in ['metrics_by_lead','model_comparison','metrics_by_month','metrics_by_season','metrics_by_grid',
        'rain_contingency','rain_intensity','physical_validity','paired_CI','bootstrap_index','cohort_registry','missing_metrics','non_improvements']}
    for role in roles:
        h=data.roles[role];folder=out/'predictions'/role;y=data.labels(h,role)
        if not np.array_equal(np.load(folder/'origin_hour.npy',allow_pickle=False),h):raise ValueError('Metric origin identity')
        if not np.array_equal(np.load(folder/'reference.npy',allow_pickle=False),y):raise ValueError('Metric reference identity')
        t=pd.to_datetime(h*3600,unit='s',utc=True);months=t.strftime('%Y-%m').to_numpy()
        names=[f'{b}__{a}' for b in e.BASES for a in e.ARMS]+['DailyPersistence','Climatology']
        for name in names:
            e.execution_budget(data.root,cfg)
            path=folder/(name+'.npy')
            if not path.exists():raise ValueError('Required scientific arm missing: '+name)
            with e.mapped(path) as p:
                if p.shape!=y.shape or not np.isfinite(p).all():raise ValueError('Common cohort shape/finite failed')
                store['cohort_registry'].append(dict(role=role,model=name,origins=len(h),origin_days=len(set(h//24)),values=int(p.size),
                    origin_sha256=e.fingerprint(h),reference_sha256=e.sha(folder/'reference.npy'),prediction_sha256=e.sha(path),
                    identity='role/model/origin/lead1..60/target7/grid18; interval=0h instantaneous or6h accumulation',missing=0,excluded=0))
                base=name.split('__')[0] if '__' in name else None
                comparators=[base+'__M0','DailyPersistence','Climatology'] if base else []
                if base:
                    arm=name.split('__')[1]
                    parent=arm[3:] if arm.startswith('M4_') else 'M1_mean' if arm=='M2' else 'M2' if arm.startswith('M3') else 'M0'
                    comparators=list(dict.fromkeys(comparators+[base+'__'+parent]))
                for c,target in enumerate(e.CHANNELS):
                    for step in range(60):
                        store['metrics_by_lead'].append(dict(role=role,model=name,target=target,lead_hours=(step+1)*6,unit=e.UNITS[c],**continuous(p[:,step,c],y[:,step,c])))
                    store['physical_validity'].append(dict(role=role,model=name,target=target,unit=e.UNITS[c],N=int(p[:,:,c].size),
                        minimum=float(p[:,:,c].min()),maximum=float(p[:,:,c].max()),negative_count=int((p[:,:,c]<0).sum()),
                        dewpoint_above_temperature=int((p[:,:,1]>p[:,:,0]).sum()) if c==1 else None,signed_STR_unchanged='Projection never clips STR'))
                    for group,(s,z) in e.GROUPS.items():
                        a=p[:,s:z,c];ref=y[:,s:z,c];m=continuous(a,ref);identity=dict(role=role,model=name,target=target,lead_group=group,unit=e.UNITS[c])
                        store['model_comparison'].append(dict(**identity,**m,status='EXPERIMENTAL',time_basis='origin'))
                        for month in sorted(set(months)):
                            mask=months==month
                            store['metrics_by_month'].append(dict(**identity,origin_month=month,**continuous(a[mask],ref[mask])))
                        for season,mm in [('DJF',[12,1,2]),('MAM',[3,4,5]),('JJA',[6,7,8]),('SON',[9,10,11])]:
                            mask=np.isin(t.month,mm)
                            store['metrics_by_season'].append(dict(**identity,calendar_season=season,**continuous(a[mask],ref[mask])))
                        for g in range(18):store['metrics_by_grid'].append(dict(**identity,grid=g,lat=e.LAT[g],lon=e.LON[g],**continuous(a[:,:,g],ref[:,:,g])))
                        for comparator in comparators:
                            if comparator==name:continue
                            with e.mapped(folder/(comparator+'.npy')) as b:
                                bm=continuous(b[:,s:z,c],ref)
                                row=dict(**identity,baseline=comparator,delta_MAE=m['MAE']-bm['MAE'],delta_RMSE=m['RMSE']-bm['RMSE'],delta_Bias=m['Bias']-bm['Bias'],
                                    MAE_skill=None if bm['MAE']==0 else 1-m['MAE']/bm['MAE'],RMSE_skill=None if bm['RMSE']==0 else 1-m['RMSE']/bm['RMSE'])
                                store['non_improvements'].append(dict(**row,MAE_improved=row['delta_MAE']<0,RMSE_improved=row['delta_RMSE']<0))
                                if bootstrap and role in ['selection','audit']:
                                    x=origin_stats(a,ref);bstat=origin_stats(b[:,s:z,c],ref);stats=np.c_[x,bstat[:,1:]]
                                    for days in cfg['bootstrap']['calendar_block_days']:
                                        key=f'{role}_{name}_{comparator}_{target}_{group}_{days}'
                                        seed=cfg['bootstrap']['seed']+int(hashlib.sha256(key.encode()).hexdigest()[:8],16)
                                        reps=pair_blocks(h,stats,days,cfg['bootstrap']['replicates'],seed)
                                        file=dest/'bootstrap'/f'{key}.npz';file.parent.mkdir(exist_ok=True);np.savez_compressed(file,replicates=reps)
                                        store['bootstrap_index'].append(dict(comparison=key,path=file.relative_to(dest).as_posix(),columns='delta_MAE,delta_RMSE,delta_Bias',sha256=e.sha(file),replicates=len(reps)))
                                        for j,metric in enumerate(['MAE','RMSE','Bias']):
                                            v=reps[:,j];store['paired_CI'].append(dict(**row,metric=metric,block_days=days,
                                                CI_low=float(np.quantile(v,.025)) if len(v) else None,CI_high=float(np.quantile(v,.975)) if len(v) else None,
                                                replicates=len(v),status='EXPERIMENTAL' if len(v) else 'NOT_AVAILABLE',interpretation='Nominal paired calendar-block CI, dependent grid/leads, no multiplicity correction'))
                for group,(s,z) in e.GROUPS.items():
                    a=p[:,s:z,4];ref=y[:,s:z,4]
                    for q in cfg['rain_thresholds']:
                        event=rain(a,ref,q);identity=dict(role=role,model=name,lead_group=group,threshold_mm_6h=q)
                        store['rain_contingency'].append(dict(**identity,**event))
                        for metric in ['POD','FAR','CSI','ETS']:
                            if event[metric] is None:store['missing_metrics'].append(dict(**identity,metric=metric,status='NOT_AVAILABLE',reason='Zero metric denominator',value=None))
                        if bootstrap and role in ['selection','audit']:
                            for comparator in comparators:
                                if comparator==name:continue
                                with e.mapped(folder/(comparator+'.npy')) as b:
                                    aa=origin_events(a,ref,q);bb=origin_events(b[:,s:z,4],ref,q)
                                    for days in cfg['bootstrap']['calendar_block_days']:
                                        key=f'{role}_{name}_{comparator}_rain_q{q}_{group}_{days}'
                                        seed=cfg['bootstrap']['seed']+int(hashlib.sha256(key.encode()).hexdigest()[:8],16)
                                        reps=event_blocks(h,aa,bb,days,cfg['bootstrap']['replicates'],seed)
                                        file=dest/'bootstrap'/f'{key}.npz';file.parent.mkdir(exist_ok=True);np.savez_compressed(file,replicates=reps)
                                        store['bootstrap_index'].append(dict(comparison=key,path=file.relative_to(dest).as_posix(),columns='delta_CSI,delta_POD,delta_FAR,delta_ETS',sha256=e.sha(file),replicates=len(reps)))
                                        for j,metric in enumerate(['CSI','POD','FAR','ETS']):
                                            v=reps[:,j];v=v[np.isfinite(v)]
                                            store['paired_CI'].append(dict(role=role,model=name,baseline=comparator,target='tp',lead_group=group,threshold_mm_6h=q,
                                                metric=metric,unit='1',block_days=days,CI_low=float(np.quantile(v,.025)) if len(v) else None,
                                                CI_high=float(np.quantile(v,.975)) if len(v) else None,replicates=len(v),status='EXPERIMENTAL' if len(v) else 'NOT_AVAILABLE',
                                                interpretation='Paired contingency block CI; undefined replicates excluded and count reported; nominal exploratory'))
                    for lower,upper in [(0,.1),(.1,1),(1,5),(5,10),(10,None)]:
                        mask=(ref>=lower)&((ref<upper) if upper is not None else True)
                        store['rain_intensity'].append(dict(role=role,model=name,lead_group=group,lower=lower,upper=upper,unit='mm/6h',**continuous(a[mask],ref[mask])))
    for key,rows in store.items():
        e.csv(dest/(key+'.csv'),rows,columns=None if rows else ['status','reason'])
    return store


def dictionary(dest):
    rows=[('MAE','mean(abs(p-y))','target unit','lower'),('RMSE','sqrt(mean((p-y)^2))','target unit','lower'),
        ('Bias','mean(p-y)','target unit','positive=overforecast; zero desired'),('MAE_skill','1-MAE_model/MAE_baseline','1','higher'),
        ('RMSE_skill','1-RMSE_model/RMSE_baseline','1','higher'),('POD','H/(H+M)','1','higher'),('FAR','F/(H+F)','1','lower'),
        ('CSI','H/(H+M+F)','1','higher'),('ETS','(H-Hr)/(H+M+F-Hr); Hr=(H+M)(H+F)/N','1','higher'),
        ('residual','y-p','target unit','correction label; opposite sign to Bias'),('CI_delta','metric_model-metric_baseline','metric unit','loss<0 favorable; CSI/POD/ETS>0 favorable')]
    e.csv(Path(dest)/'metric_dictionary.csv',[dict(metric=n,formula=f,unit=u,direction=d,aggregation='same role/origin/target/lead/group/grid/interval; calendar origin blocks',zero_denominator='NOT_AVAILABLE numeric blank',model_version='phase5b_v2') for n,f,u,d in rows])


def render(root,out,cfg,dest):
    e.require_kaggle(root)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    dest=Path(dest);figdir=dest/'figures';figdir.mkdir(exist_ok=True);index=[]
    lead=pd.read_csv(dest/'metrics_by_lead.csv');comparison=pd.read_csv(dest/'model_comparison.csv')
    audit=lead[lead.role=='audit'];lock=e.read(Path(out)/'selection_lock.json')
    def save(fig,name,source,caption,unit):
        fig.savefig(figdir/(name+'.png'),dpi=300,metadata={'Software':'Weather AI Phase5B v2'});plt.close(fig)
        index.append(dict(path=f'figures/{name}.png',source_csv=source,source_sha256=e.sha(dest/source),caption=caption,
            split='locked retrospective2023',dataset=cfg['dataset'],model_version=cfg['experiment_id'],unit=unit,status='VERIFIED',dpi=300))
    selected=[f'{b}__{lock["models"][b]["selected"]}' for b in e.BASES]
    display=[b+'__M0' for b in e.BASES]+selected+['DailyPersistence','Climatology'];display=list(dict.fromkeys(display))
    for c,target in enumerate(e.CHANNELS):
        fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
        sub=audit[(audit.target==target)&audit.model.isin(display)]
        for model,g in sub.groupby('model'):
            for ax,metric in zip(axes,['MAE','RMSE']):ax.plot(g.lead_hours,g[metric],label=model,lw=1.3);ax.set(xlabel='Lead (h)',ylabel=f'{metric} ({e.UNITS[c]})',title=metric)
        handles,labels=axes[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=2,fontsize=8)
        fig.suptitle(f'{target} — retrospective2023 | {cfg["dataset"]}\n{cfg["experiment_id"]}',fontsize=10)
        save(fig,f'lead_{target}','metrics_by_lead.csv','Same complete audit cohort; selected on2022 only. Point error does not establish operational skill.',e.UNITS[c])
    rainframe=pd.read_csv(dest/'rain_contingency.csv')
    for metric in ['POD','FAR','CSI','ETS']:
        fig,axes=plt.subplots(2,2,figsize=(13,9),layout='constrained')
        for ax,q in zip(axes.ravel(),cfg['rain_thresholds']):
            sub=rainframe[(rainframe.role=='audit')&(rainframe.threshold_mm_6h==q)&rainframe.model.isin(display)]
            for model,g in sub.groupby('model'):
                g=g.set_index('lead_group').reindex(e.GROUPS);ax.plot(range(4),g[metric],marker='o',label=model,lw=1)
            ax.set(title=f'q ≥ {q} mm/6h',ylabel=f'{metric} (1)',xlabel='Lead group');ax.set_xticks(range(4),list(e.GROUPS),rotation=15)
        handles,labels=axes[0,0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=2,fontsize=8)
        fig.suptitle(f'Rain {metric} — retrospective2023\n{cfg["dataset"]} | {cfg["experiment_id"]}',fontsize=10)
        save(fig,'rain_'+metric,'rain_contingency.csv','Numeric blanks mark undefined metrics; grid/lead cases are dependent. No probability interpretation.','1')
    for base in e.BASES:
        paths=list((Path(out)/f'models/{base}').glob('M3_*/*/learning_curve.csv'))
        curves=pd.concat([pd.read_csv(x) for x in paths],ignore_index=True);source=f'learning_curves_{base}.csv';e.csv(dest/source,curves)
        fig,axes=plt.subplots(4,2,figsize=(12,13),layout='constrained')
        for ax,target,unit in zip(axes.ravel(),e.CHANNELS,e.UNITS):
            for (objective,split),g in curves[curves.target==target].groupby(['objective','dataset']):ax.plot(g.iteration,g.value,label=objective+'/'+split,lw=1)
            ax.set(title=target,xlabel='Iteration',ylabel=f'Residual MAE ({unit})')
        axes.ravel()[-1].axis('off');handles,labels=axes.ravel()[0].get_legend_handles_labels();axes.ravel()[-1].legend(handles,labels,loc='center',fontsize=8)
        fig.suptitle(f'{base} correction learning curves — fit2020–21 / selection2022\n{cfg["dataset"]} | {cfg["experiment_id"]}',fontsize=10)
        save(fig,'learning_'+base,source,'Training/selection curves; early-stopping diagnostics, no2023 selection.','per-target native unit')
    e.csv(dest/'figure_index.csv',index)


def reports(out,cfg):
    out=Path(out);m=pd.read_csv(out/'model_comparison.csv');loss=pd.read_csv(out/'non_improvements.csv');rainframe=pd.read_csv(out/'rain_contingency.csv')
    # Report empirical gains/regressions with counts; never replace tables with claims.
    audit=loss[loss.role=='audit'];summary=audit.groupby(['model','baseline']).agg(cells=('MAE_improved','size'),MAE_improved=('MAE_improved','sum'),RMSE_improved=('RMSE_improved','sum')).reset_index()
    e.csv(out/'results_summary.csv',summary)
    comparisons=m[m.role=='audit'];observed=[]
    selected=e.read(out/'selection_lock.json')['models']
    for base,choice in selected.items():
        model=base+'__'+choice['selected'];b=base+'__M0'
        for group in e.GROUPS:
            a=comparisons[(comparisons.model==model)&(comparisons.target=='tp')&(comparisons.lead_group==group)].iloc[0]
            ref=comparisons[(comparisons.model==b)&(comparisons.target=='tp')&(comparisons.lead_group==group)].iloc[0]
            observed.append(dict(base=base,selected=choice['selected'],lead_group=group,MAE_before=ref.MAE,MAE_after=a.MAE,
                RMSE_before=ref.RMSE,RMSE_after=a.RMSE,Bias_before=ref.Bias,Bias_after=a.Bias,unit='mm/6h'))
    e.csv(out/'rain_tradeoffs.csv',observed)
    stability=[]
    for table,key in [('metrics_by_month','origin_month'),('metrics_by_season','calendar_season'),('metrics_by_grid','grid')]:
        f=pd.read_csv(out/(table+'.csv'));f=f[f.role=='audit']
        for base,choice in selected.items():
            a=f[f.model==base+'__'+choice['selected']];b=f[f.model==base+'__M0']
            join=a.merge(b,on=['role','target','lead_group',key],suffixes=('_model','_base'))
            for (target,group),g in join.groupby(['target','lead_group']):stability.append(dict(base=base,selected=choice['selected'],target=target,lead_group=group,dimension=key,cells=len(g),MAE_improved=int((g.MAE_model<g.MAE_base).sum()),all_improved=bool((g.MAE_model<g.MAE_base).all())))
    e.csv(out/'stability_summary.csv',stability)
    limitations=[dict(item=k,status=s,reason=r) for k,s,r in [
        ('2023 holdout','EXPERIMENTAL','Retrospective, base errors already inspected; no retuning allowed'),
        ('Final model transfer','NOT_AVAILABLE','Prefix OOF replicas differ from frozen final models; no2024 stream in package'),
        ('Operational forecasting','NOT_AVAILABLE','FinalERA5 init has unknown actual available_at; no prospective/independent station evidence'),
        ('Independent sample size','EXPERIMENTAL','Grid/leads/horizons correlated; nominal30/60day blocks, no multiple-testing adjustment'),
        ('Model discovery','EXPERIMENTAL','Inherited model-family prior; actual correction fit/selection chronology locked'),
        ('Probabilities/quantiles/CRPS','NOT_AVAILABLE','Point-only OOF; no matching chronological R1/Phase2C/quantile stream'),
        ('RAW/MOSV14','NOT_AVAILABLE','RAW matched development lineage unavailable; MOSV14 generation receipt BLOCKED')]]
    e.csv(out/'limitations.csv',limitations)
    (out/'results_report.md').write_text('# Phase5B — kết quả Kaggle\n\n**EXPERIMENTAL**, retrospective2023; selection2022 đã khóa trước audit.\n\n'+summary.to_csv(index=False)+
        '\nCác số là target×lead-group cells, không độc lập. Xem non_improvements.csv và paired_CI.csv; CI nominal, không chứng minh operational skill.\n\n'
        'Rain tradeoffs thực đo (mm/6h), không chọn lại winner theo các kết quả này:\n\n'+pd.DataFrame(observed).to_csv(index=False)+'\n\n'
        'Diễn giải: mean offset sửa first moment, median tối ưu loss khác; conditional shrinkage đánh đổi variance/bias. Các cơ chế này là giả thuyết khi chưa có đối chứng. '
        'Đối chiếu MAE cùng RMSE/Bias và rain contingency/intensity; gain MAE không đủ chứng minh extreme detection. '
        'M4 chỉ là support projection, không phải dynamics mới. Kiểm bảng theo tháng/grid trước khi khái quát.\n\n'
        '**GO** lưu bằng chứng offline khi verification PASS. **NO-GO** promote/vận hành. Transfer final weights NOT_AVAILABLE.\n',encoding='utf-8')


def evaluate(data,out,cfg):
    e.require_kaggle(data.root);out=Path(out)
    tables(data,out,cfg,out);dictionary(out);render(data.root,out,cfg,out);reports(out,cfg)
    # Actual deterministic table/figure replay from saved predictions, not refitting.
    with tempfile.TemporaryDirectory(prefix='reproduce_',dir=out.parent) as tmp:
        tmp=Path(tmp);tables(data,out,cfg,tmp);dictionary(tmp);render(data.root,out,cfg,tmp)
        names=sorted(x.relative_to(tmp).as_posix() for x in tmp.rglob('*') if x.is_file() and x.suffix in ['.csv','.png'])
        # NPZ ZIP headers can carry creation times; bootstrap arrays are compared directly.
        for name in names:
            if name=='bootstrap_index.csv':continue
            if e.sha(tmp/name)!=e.sha(out/name):raise ValueError('Metric/PNG reproduction mismatch: '+name)
        for path in (tmp/'bootstrap').glob('*.npz'):
            with np.load(path,allow_pickle=False) as a,np.load(out/'bootstrap'/path.name,allow_pickle=False) as b:
                if not np.array_equal(a['replicates'],b['replicates'],equal_nan=True):raise ValueError('Bootstrap array reproduction')
    e.write(out/'reproduction.json',dict(status='VERIFIED',tables_equal=True,png_equal=True,bootstrap_arrays_equal=True,
        scope='Same-runtime deterministic replay from saved predictions; not independent training reproduction'))

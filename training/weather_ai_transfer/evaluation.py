"""Kaggle-only retrospective scoring, paired calendar blocks and reproducible PNGs."""
from pathlib import Path
import hashlib
import json

import numpy as np
import pandas as pd

from training.weather_ai_transfer import experiment as e
from training.weather_ai_correction.evaluation import continuous, rain, origin_stats, origin_events


def save_csv(path, rows, columns=None):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=columns).to_csv(path, index=False, float_format='%.12g', lineterminator='\n')


def block_draws(hours, days, reps, seed):
    """Calendar coordinates retain gaps as empty days, never concatenate across them."""
    h = np.asarray(hours, dtype=np.int64); e.identity(h)
    lo, hi = int(h.min()//24), int(h.max()//24)
    length = hi-lo+1
    if length < 2*days:
        raise ValueError('Not enough calendar extent for declared block sensitivity')
    starts = np.random.default_rng(seed).integers(0, length-days+1, size=(reps, int(np.ceil(length/days))), dtype=np.int32)
    return starts, lo, length


def resample_sums(hours, values, days, starts, lo, length):
    v = np.asarray(values, dtype=np.float64)
    if v.ndim != 2 or len(v) != len(hours) or not np.isfinite(v).all():
        raise ValueError('Origin sufficient sums')
    daily = np.zeros((length, v.shape[1]), dtype=np.float64)
    np.add.at(daily, np.asarray(hours)//24-lo, v)
    cum = np.vstack([np.zeros((1, v.shape[1])), daily.cumsum(axis=0)])
    blocks = cum[days:]-cum[:-days]
    return blocks[starts].sum(axis=1)


def loss_delta(s):
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.c_[(s[:,1]-s[:,4])/s[:,0], np.sqrt(s[:,2]/s[:,0])-np.sqrt(s[:,5]/s[:,0]), (s[:,3]-s[:,6])/s[:,0]]


def event_scores(s):
    h, m, f, c = s.T
    with np.errstate(divide='ignore', invalid='ignore'):
        random = (h+m)*(h+f)/(h+m+f+c)
        return np.c_[h/(h+m), f/(h+f), h/(h+m+f), (h-random)/(h+m+f-random)]


def paired_replicates(hours, a, b, days, starts, lo, length, event=False):
    if event:
        sums = resample_sums(hours, np.c_[a,b], days, starts, lo, length)
        return event_scores(sums[:,:4])-event_scores(sums[:,4:])
    return loss_delta(resample_sums(hours, np.c_[a,b[:,1:]], days, starts, lo, length))


def comparison_pairs():
    result = []
    for base in e.BASES:
        c = lambda arm: base+'__'+arm
        result += [(c('C1'),c('C0'),'primary'), (c('C1'),c('C2'),'projection_ablation'),
                   (c('C1'),c('C3'),'support_control')]
        result += [(c(a),b,'meteorological_baseline') for a in ['C0','C1'] for b in ['DailyPersistence','Climatology']]
    return result


def metrics(root, out, dest):
    e.require_kaggle(root)
    out, dest = Path(out), Path(dest); dest.mkdir(parents=True, exist_ok=True)
    store = {k: [] for k in ['metrics_by_lead','model_comparison','metrics_by_horizon','metrics_by_month',
        'metrics_by_season','metrics_by_grid','rain_contingency','rain_intensity','physical_validity','cohort_registry',
        'skill_scores','missing_metrics','non_improvements']}
    for role in e.ROLES:
        print('Scoring matched streams: '+role,flush=True)
        folder = out/'predictions'/role
        with e.frozen.mapped(folder/'origin_hour.npy') as hours, e.frozen.mapped(folder/'reference.npy') as y:
            dt = pd.to_datetime(hours*3600, unit='s', utc=True)
            month = dt.strftime('%Y-%m').to_numpy()
            season = np.array(['DJF','MAM','JJA','SON'])[(dt.month.to_numpy()%12)//3]
            for name in e.STREAMS:
                e.execution_budget()
                with e.frozen.mapped(folder/(name+'.npy')) as p:
                    if p.shape != y.shape or p.dtype != np.float32 or not np.isfinite(p).all():
                        raise ValueError('Missing mandatory stream/cohort/finite')
                    store['cohort_registry'].append(dict(role=role,model=name,origins=len(hours),values=int(p.size),
                        origin_sha256=e.identity(hours),prediction_sha256=e.frozen.sha(folder/(name+'.npy')),
                        reference_sha256=e.frozen.sha(folder/'reference.npy'),grid=18,leads=60,targets=7,missing=0,excluded=0))
                    for c, target in enumerate(e.CHANNELS):
                        common = dict(role=role,model=name,target=target,unit=e.UNITS[c],status='EXPERIMENTAL',time_basis='origin UTC')
                        for lead in range(60):
                            store['metrics_by_lead'].append(dict(**common,lead_hours=(lead+1)*6,**continuous(p[:,lead,c],y[:,lead,c])))
                        for h in [1,4,12,28,60]:
                            store['metrics_by_horizon'].append(dict(**common,H=h,**continuous(p[:,:h,c],y[:,:h,c])))
                        for group,(s,z) in e.GROUPS.items():
                            a, b = p[:,s:z,c], y[:,s:z,c]
                            store['model_comparison'].append(dict(**common,lead_group=group,**continuous(a,b)))
                            for label, table, vals in [('month','metrics_by_month',month),('season','metrics_by_season',season)]:
                                for value in sorted(set(vals)):
                                    mask = vals == value
                                    store[table].append(dict(**common,lead_group=group,**{label:value},**continuous(a[mask],b[mask])))
                            for grid in range(18):
                                store['metrics_by_grid'].append(dict(**common,lead_group=group,grid=grid,
                                    latitude=e.frozen.LAT[grid],longitude=e.frozen.LON[grid],**continuous(a[:,:,grid],b[:,:,grid])))
                        store['physical_validity'].append(dict(**common,N=int(p[:,:,c].size),minimum=float(p[:,:,c].min()),
                            maximum=float(p[:,:,c].max()),negative_count=int((p[:,:,c]<0).sum()),
                            dewpoint_above_temperature=int((p[:,:,1]>p[:,:,0]).sum()) if c==1 else None,
                            negative_is_violation=c in [4,5],signed_STR=True))
                    for group,(s,z) in e.GROUPS.items():
                        for q in [.1,1.,5.,10.]:
                            record = dict(role=role,model=name,lead_group=group,threshold_mm_6h=q,unit='mm/6h',**rain(p[:,s:z,4],y[:,s:z,4],q))
                            store['rain_contingency'].append(record)
                            for metric in ['POD','FAR','CSI','ETS']:
                                if record[metric] is None:
                                    store['missing_metrics'].append(dict(role=role,model=name,lead_group=group,metric=metric,threshold=q,
                                        value=None,status='NOT_AVAILABLE',reason='Zero event denominator; contingency counts retained'))
                        for low,high in [(0,.1),(.1,1),(1,5),(5,10),(10,np.inf)]:
                            b = y[:,s:z,4]; a = p[:,s:z,4]; mask = (b>=low)&(b<high)
                            store['rain_intensity'].append(dict(role=role,model=name,lead_group=group,lower=low,upper=high if np.isfinite(high) else None,
                                unit='mm/6h',**continuous(a[mask],b[mask])))
    frame = pd.DataFrame(store['model_comparison'])
    for role in e.ROLES:
        for a,b,family in comparison_pairs():
            aa = frame[(frame.role==role)&(frame.model==a)].set_index(['target','lead_group'])
            bb = frame[(frame.role==role)&(frame.model==b)].set_index(['target','lead_group'])
            for key,r in aa.iterrows():
                for metric in ['MAE','RMSE','Bias']:
                    base = float(bb.loc[key,metric]); delta = float(r[metric]-base)
                    skill = 1-float(r[metric])/base if base and metric!='Bias' else None
                    row = dict(role=role,model=a,baseline=b,family=family,target=key[0],lead_group=key[1],metric=metric,
                        unit=r.unit,N=int(r.N),model_value=float(r[metric]),baseline_value=base,delta=delta,skill=skill,
                        status='EXPERIMENTAL' if skill is not None or metric=='Bias' else 'NOT_AVAILABLE')
                    store['skill_scores'].append(row)
                    if metric!='Bias' and delta>=0:store['non_improvements'].append(row)
                    if metric!='Bias' and skill is None:
                        store['missing_metrics'].append(dict(role=role,model=a,metric=metric+'_skill',value=None,status='NOT_AVAILABLE',reason='Baseline loss zero'))
    for name,rows in store.items():
        save_csv(dest/(name+'.csv'),rows,columns=None if rows else ['role','model','metric','status','reason'])


def bootstrap(root, out, cfg):
    e.require_kaggle(root); out = Path(out); rows, index = [], []
    folder = out/'bootstrap'; folder.mkdir(exist_ok=True)
    for role in e.ROLES:
        basefolder = out/'predictions'/role
        with e.frozen.mapped(basefolder/'origin_hour.npy') as hours, e.frozen.mapped(basefolder/'reference.npy') as y:
            for a,b,family in comparison_pairs():
                print(f'Bootstrap {role}: {a} minus {b}',flush=True)
                with e.frozen.mapped(basefolder/(a+'.npy')) as p, e.frozen.mapped(basefolder/(b+'.npy')) as q:
                    for group,(s,z) in e.GROUPS.items():
                        for days in cfg['bootstrap']['days']:
                            e.execution_budget()
                            key = f'{role}|{a}|{b}|{group}|{days}'
                            seed = cfg['seed']+int(hashlib.sha256(key.encode()).hexdigest()[:8],16)
                            starts,lo,length = block_draws(hours,days,cfg['bootstrap']['replicates'],seed)
                            file = folder/(hashlib.sha256(key.encode()).hexdigest()[:24]+'.npz')
                            arrays = dict(block_start_days=starts+lo,origin_hours=np.array(hours,dtype='<i8'))
                            for c,target in enumerate(e.CHANNELS):
                                boot = paired_replicates(hours,origin_stats(p[:,s:z,c],y[:,s:z,c]),
                                    origin_stats(q[:,s:z,c],y[:,s:z,c]),days,starts,lo,length)
                                arrays[target] = boot
                                for col,metric in enumerate(['MAE','RMSE','Bias']):
                                    finite = boot[:,col][np.isfinite(boot[:,col])]
                                    bound = np.quantile(finite,[.025,.975]) if len(finite) else [None,None]
                                    rows.append(dict(role=role,model=a,baseline=b,family=family,lead_group=group,target=target,
                                        metric=metric,unit=e.UNITS[c],block_days=days,seed=seed,replicates=len(boot),defined=len(finite),
                                        undefined=len(boot)-len(finite),lower=bound[0],upper=bound[1],status='EXPERIMENTAL',
                                        interval='nominal95 percentile; unadjusted multiple comparisons; delta=model-baseline'))
                            for threshold in [.1,1.,5.,10.]:
                                boot = paired_replicates(hours,origin_events(p[:,s:z,4],y[:,s:z,4],threshold),
                                    origin_events(q[:,s:z,4],y[:,s:z,4],threshold),days,starts,lo,length,event=True)
                                arrays[f'rain_{threshold}'] = boot
                                for col,metric in enumerate(['POD','FAR','CSI','ETS']):
                                    finite = boot[:,col][np.isfinite(boot[:,col])]
                                    bound = np.quantile(finite,[.025,.975]) if len(finite) else [None,None]
                                    rows.append(dict(role=role,model=a,baseline=b,family=family,lead_group=group,target='tp',threshold=threshold,
                                        metric=metric,unit='dimensionless',block_days=days,seed=seed,replicates=len(boot),defined=len(finite),
                                        undefined=len(boot)-len(finite),lower=bound[0],upper=bound[1],status='EXPERIMENTAL' if len(finite) else 'NOT_AVAILABLE',
                                        interval='nominal95 percentile; zero denominators kept NaN; no Holm-adjusted p-values'))
                            np.savez_compressed(file,**arrays)
                            index.append(dict(key=key,path=file.relative_to(out).as_posix(),sha256=e.frozen.sha(file),seed=seed,
                                first_day=lo,calendar_days=length,block_days=days,replicates=len(starts),blocks_per_replicate=starts.shape[1],
                                identity='Each row stores absolute UTC calendar start days; [start,start+block_days); repeated blocks allowed; empty days remain empty'))
    save_csv(out/'paired_CI.csv',rows);save_csv(out/'bootstrap_index.csv',index)
    missing=[dict(**r,reason='All bootstrap event replicates have undefined denominators') for r in rows if r['status']=='NOT_AVAILABLE']
    save_csv(out/'bootstrap_missing_metrics.csv',missing,columns=None if missing else ['role','model','metric','status','reason'])


def summary(x):
    x=np.asarray(x,dtype=float)
    return dict(N=int(x.size),mean=float(x.mean()),std=float(x.std()),minimum=float(x.min()),maximum=float(x.max()),
        q01=float(np.quantile(x,.01)),q10=float(np.quantile(x,.1)),q50=float(np.quantile(x,.5)),q90=float(np.quantile(x,.9)),q99=float(np.quantile(x,.99)))


def shift(root,out):
    """Prespecified four lead/grid probes per origin; no iid tests or correction fit."""
    e.require_kaggle(root); out=Path(out); rows=[];residual=[]
    (out/'shift').mkdir(exist_ok=True)
    with e.FinalTransferView(root) as view:
        for base in e.BASES:
            fit_h=np.load(Path(root)/'inputs/shift/origin_hour.npy',allow_pickle=False)
            contexts=[('OOF_fit_2020_2021',fit_h,Path(root)/f'inputs/shift/{base}.npy')]
            contexts += [(r,view.origins[r],out/f'predictions/{r}/{base}__C0.npy') for r in e.ROLES]
            for role,h,path in contexts:
                print(f'Shift diagnostics {role}: {base}',flush=True)
                probes=[];res=[]
                with e.frozen.mapped(path) as p:
                    for j in range(0,len(h),16):
                        e.execution_budget()
                        oh=h[j:j+16];values=p[j:j+len(oh)]
                        for oi,origin in enumerate(oh):
                            probes.append(e.probe(view,origin,values[oi:oi+1]))
                        res.append((view.reference(oh)-values).astype(np.float32))
                features=np.stack(probes)  # origin,target,4 probes,237
                np.save(out/f'shift/{role}__{base}__features.npy',features,allow_pickle=False)
                np.save(out/f'shift/{role}__{base}__origin_hour.npy',h,allow_pickle=False)
                # Full residuals retained to reproduce diagnostics; labels not feature inputs.
                rr=np.concatenate(res);np.save(out/f'shift/{role}__{base}__residual.npy',rr,allow_pickle=False)
                years=pd.to_datetime(h*3600,unit='s',utc=True).year.to_numpy()
                for c,target in enumerate(e.CHANNELS):
                    for fi,name in enumerate(e.feature_names()):
                        rows.append(dict(role=role,base=base,target=target,feature=name,feature_dtype='float32',
                            scope='four fixed lead/grid probes per origin, no iid p-value; fit reference OOF2020-21 only',**summary(features[:,c,:,fi])))
                    for year in sorted(set(years)):
                        for group,(s,z) in e.GROUPS.items():
                            for grid in range(18):
                                residual.append(dict(role=role,base=base,target=target,unit=e.UNITS[c],year=int(year),lead_group=group,grid=grid,
                                    residual_sign='reference minus C0; diagnostic only',**summary(rr[years==year,s:z,c,grid])))
    save_csv(out/'feature_shift.csv',rows);save_csv(out/'residual_shift.csv',residual)
    f=pd.DataFrame(rows);reference=f[f.role=='OOF_fit_2020_2021'].set_index(['base','target','feature'])
    comparisons=[]
    for r in f[f.role!='OOF_fit_2020_2021'].to_dict('records'):
        ref=reference.loc[(r['base'],r['target'],r['feature'])]
        comparisons.append(dict(role=r['role'],base=r['base'],target=r['target'],feature=r['feature'],
            mean_shift=r['mean']-ref['mean'],std_ratio=r['std']/ref['std'] if ref['std'] else None,
            q10_shift=r['q10']-ref['q10'],q50_shift=r['q50']-ref['q50'],q90_shift=r['q90']-ref['q90'],
            reference='frozen OOF fit2020-21',status='EXPERIMENTAL',reason='Descriptive sampled feature shift; no iid p-value or causal identification'))
    save_csv(out/'feature_shift_comparison.csv',comparisons)


def render(root,out,dest):
    e.require_kaggle(root)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out,dest=Path(out),Path(dest);dest.mkdir(parents=True,exist_ok=True)
    index=[]
    def save(fig,name,table,caption,role,unit):
        fig.text(.01,.01,caption,fontsize=8,wrap=True)
        fig.savefig(dest/(name+'.png'),dpi=300,bbox_inches='tight',metadata={'Software':'WeatherAI Phase5C frozen transfer v1'})
        plt.close(fig)
        index.append(dict(path='figures/'+name+'.png',source_table=table,source_sha256=e.frozen.sha(out/table),
            role=role,dataset='era5_surface_6h_v1_20261121',model_version='Phase5C v1 frozen B2/TCN + Phase5B M3_l1',
            unit=unit,caption=caption,dpi=300,status='EXPERIMENTAL; visual QA required at import'))
    for ri,role in enumerate(e.ROLES):
        f=pd.read_csv(out/'metrics_by_lead.csv');f=f[f.role==role]
        fig,axes=plt.subplots(4,2,figsize=(15,15));axes=axes.ravel()
        for c,target in enumerate(e.CHANNELS):
            ax=axes[c]
            for base in e.BASES:
                for arm,style in [('C0','--'),('C1','-')]:
                    a=f[(f.target==target)&(f.model==base+'__'+arm)]
                    ax.plot(a.lead_hours,a.MAE,label=base+' '+arm,linestyle=style)
            for model in ['DailyPersistence','Climatology']:
                a=f[(f.target==target)&(f.model==model)];ax.plot(a.lead_hours,a.MAE,label=model,alpha=.6)
            ax.set(title=target,xlabel='Lead (hours)',ylabel='MAE ('+e.UNITS[c]+')');ax.grid(alpha=.2)
        axes[7].axis('off');handles,labels=axes[0].get_legend_handles_labels();axes[7].legend(handles,labels,loc='center')
        fig.suptitle('Frozen final transfer | '+role+'\nERA5 surface v1; B2/TCN + frozen Phase5B correction | retrospective',fontsize=13)
        fig.tight_layout(rect=(0,.04,1,.95))
        save(fig,f'{ri+1:02d}_mae_lead','metrics_by_lead.csv','C1 is the frozen primary; C0 and both meteorological baselines remain on exactly the same cohort.',role,'target units')
        f=pd.read_csv(out/'skill_scores.csv');f=f[(f.role==role)&(f.metric=='MAE')&(f.family=='primary')]
        fig,axes=plt.subplots(1,2,figsize=(14,6))
        for ax,base in zip(axes,e.BASES):
            a=f[f.model==base+'__C1'].pivot(index='target',columns='lead_group',values='skill').reindex(e.CHANNELS)[list(e.GROUPS)]*100
            limit=max(1,float(np.nanmax(np.abs(a.to_numpy()))));im=ax.imshow(a,vmin=-limit,vmax=limit,cmap='RdBu')
            ax.set(title=base,xlabel='Lead group',ylabel='Target');ax.set_xticks(range(4),a.columns);ax.set_yticks(range(7),a.index)
            for y in range(7):
                for x in range(4):ax.text(x,y,f'{a.iloc[y,x]:.2f}',ha='center',va='center',fontsize=9)
            fig.colorbar(im,ax=ax,label='MAE skill vs C0 (%)')
        fig.suptitle('C1 vs C0 | '+role+'\nDataset ERA5 surface v1; frozen final-model transfer v1')
        fig.tight_layout(rect=(0,.05,1,.9))
        save(fig,f'{ri+1:02d}_skill','skill_scores.csv','Positive reduces MAE; negative is retained. Numerical gains do not imply confirmatory significance or operational skill.',role,'%')
        r=pd.read_csv(out/'rain_contingency.csv');r=r[(r.role==role)&(r.threshold_mm_6h==10)]
        fig,axes=plt.subplots(1,3,figsize=(16,6))
        for ax,metric in zip(axes,['POD','FAR','CSI']):
            for model in [b+'__'+a for b in e.BASES for a in ['C0','C1']]+['DailyPersistence','Climatology']:
                a=r[r.model==model].set_index('lead_group').reindex(list(e.GROUPS));ax.plot(range(4),a[metric],marker='o',label=model)
            ax.set(title=metric,xlabel='Lead group',ylabel=metric+' (dimensionless)');ax.set_xticks(range(4),list(e.GROUPS),rotation=20);ax.grid(alpha=.2)
        axes[-1].legend(fontsize=8);fig.suptitle('Rain >=10 mm/6h | '+role+'\nERA5 surface v1; Phase5C frozen transfer v1')
        fig.tight_layout(rect=(0,.06,1,.9))
        save(fig,f'{ri+1:02d}_rain','rain_contingency.csv','Undefined FAR remains missing when no alerts occur. These are correlated origin/lead/grid cases, not independent storms.',role,'dimensionless')
        ci=pd.read_csv(out/'paired_CI.csv');ci=ci[(ci.role==role)&(ci.family=='primary')&(ci.metric=='MAE')]
        fig,axes=plt.subplots(4,2,figsize=(15,15));axes=axes.ravel()
        for c,target in enumerate(e.CHANNELS):
            ax=axes[c]
            for k,(base,days) in enumerate([(b,d) for b in e.BASES for d in [30,60]]):
                a=ci[(ci.target==target)&(ci.model==base+'__C1')&(ci.block_days==days)].set_index('lead_group').reindex(list(e.GROUPS))
                mid=(a.lower+a.upper)/2;ax.errorbar(np.arange(4)+(k-1.5)*.12,mid,yerr=(a.upper-a.lower)/2,fmt='o',label=f'{base}, {days}d')
            ax.axhline(0,color='black',lw=.8);ax.set(title=target,ylabel='Delta MAE ('+e.UNITS[c]+')',xlabel='Lead group');ax.set_xticks(range(4),list(e.GROUPS))
        axes[7].axis('off');axes[7].legend(*axes[0].get_legend_handles_labels(),loc='center')
        fig.suptitle('Nominal paired 95% intervals | '+role+'\nERA5 surface v1; C1 minus C0; Phase5C frozen transfer v1');fig.tight_layout(rect=(0,.04,1,.95))
        save(fig,f'{ri+1:02d}_paired_ci','paired_CI.csv','Intervals are nominal, unadjusted; markers show interval midpoints, not point estimates. Both calendar block sensitivities retained.',role,'target units')
    save_csv(out/'figure_index.csv',index)


def reports(out):
    out=Path(out);scores=pd.read_csv(out/'skill_scores.csv');primary=scores[(scores.family=='primary')&(scores.metric.isin(['MAE','RMSE']))]
    rows=[]
    for (role,model,metric),a in primary.groupby(['role','model','metric']):
        rows.append(f'| {role} | {model} | {metric} | {int((a.delta<0).sum())}/{len(a)} |')
    rainrows=[]
    amount=pd.read_csv(out/'model_comparison.csv')
    for role in e.ROLES:
        for base in e.BASES:
            a=amount[(amount.role==role)&(amount.target=='tp')&(amount.lead_group=='6-24h')].set_index('model')
            old=a.loc[base+'__C0'];new=a.loc[base+'__C1']
            rainrows.append(f'| {role} | {base} | {old.MAE:.6f} → {new.MAE:.6f} | {old.RMSE:.6f} → {new.RMSE:.6f} | {old.Bias:.6f} → {new.Bias:.6f} |')
    text='''# Phase5C — frozen final-model transfer results

**EXPERIMENTAL / RETROSPECTIVE.** No refit, tuning or winner selection took place.
2024 was used for original final-model selection; historical 2025–26 results were
already viewed. Reference is final ERA5, not independent station observations.

| Role | Frozen stream | Loss | Cells with lower loss vs C0 |
|---|---|---|---|
'''+ '\n'.join(rows)+'''

Rain amount, 6–24h, all values mm/6h (C0 → C1):

| Role | Base | MAE | RMSE | Bias forecast−reference |
|---|---|---|---|---|
'''+ '\n'.join(rainrows)+'''

Each denominator is seven targets × four lead groups, with correlated cases.
Read `skill_scores.csv`, `paired_CI.csv`, `non_improvements.csv`, stratified tables
and rainfall intensity/contingency together. A lower MAE can accompany higher
RMSE, underforecast bias or reduced event detection. C1−C2 isolates support
projection; C1−C3 examines correction beyond support alone. Projection can remove
negative SSR/tp or Td>T without demonstrating improved atmospheric dynamics.
Feature/residual shift is descriptive: year, meteorology and base training prefix
change together, so no causal attribution is established. Narrow point forecasts
do not constitute calibrated probabilities or a full predictive distribution.

**GO:** scientific transfer evaluation completed on frozen retrospective cohorts,
pending trusted import and human scientific review. No automatic model promotion.
**NO-GO:** operational deployment, replacing MOSV14/RAG, heavy-rain warnings or
blanket 15-day skill. **NOT_AVAILABLE:** actual available_at, prospective holdout,
independent observations, full-distribution CRPS and multiplicity-adjusted tests.
'''
    (out/'results_report.md').write_text(text,encoding='utf-8')
    (out/'limitations.md').write_text('''# Limits and unavailable evidence

Nominal block intervals are not adjusted for multiple comparisons; no p-values
are claimed. No architecture/correction was selected using these scores. Frozen
prefix-to-final transfer is a new binding, not evidence that correction was fit
on final-model residuals. TCN mean uses three optimization seeds from cache;
it is not an atmospheric ensemble. Cached inference timings exclude base-model
recomputation. Monthly/seasonal labels use origin UTC; DJF/MAM/JJA/SON do not
define local climatic seasons. Learning curves/training trials are NOT_AVAILABLE
for this inference-only run. Historical unlogged attempts are NOT_AVAILABLE;
only recorded runtime failures can be counted. Scientific figures require visual
QA at import; source/DPI/reproduction checks alone cannot certify typography.
''',encoding='utf-8')

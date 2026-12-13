"""Kaggle-only same-cohort surface verification, paired uncertainty and export.

Pure metric/block helpers are testable on software fixtures. Scientific entry
points reject local execution before reading real forecast tensors.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

import numpy as np
import pandas as pd

from training.weather_ai_surface import experiment as e
from training.weather_ai_phase3.model import CHANNELS,UNITS,LAT,LON

VERSION='surface18_matched_evaluation_v1'
GROUPS={'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60),'lead360h':(59,60)}
BASELINES=('B0','B0_daily','B1','B2_selected','TCN_frozen')


def continuous(y,p):
    y=np.asarray(y,dtype=np.float64);p=np.asarray(p,dtype=np.float64)
    if y.shape!=p.shape or not np.isfinite(y).all() or not np.isfinite(p).all():raise ValueError('Exact finite metric cohort required')
    if not y.size:return dict(N=0,MAE=None,RMSE=None,Bias=None,status='NOT_AVAILABLE',reason='empty cohort')
    err=p-y
    return dict(N=int(y.size),MAE=float(np.abs(err).mean()),RMSE=float(np.sqrt(np.square(err).mean())),
        Bias=float(err.mean()),status='EXPERIMENTAL',reason='')


def contingency(y,p,q):
    y=np.asarray(y);p=np.asarray(p)
    if y.shape!=p.shape or not np.isfinite(y).all() or not np.isfinite(p).all():raise ValueError('Rain cohort/finite mismatch')
    a=y>=q;b=p>=q
    return np.array([(a&b).sum(),(a&~b).sum(),(~a&b).sum(),(~a&~b).sum()],dtype=np.int64)


def event_rates(counts):
    h,m,f,c=map(float,counts);n=h+m+f+c;random=(h+m)*(h+f)/n if n else 0.
    nums={'POD':h,'FAR':f,'CSI':h,'ETS':h-random};den={'POD':h+m,'FAR':h+f,'CSI':h+m+f,'ETS':h+m+f-random}
    result=dict(hits=int(h),misses=int(m),false_alarms=int(f),correct_negatives=int(c),N=int(n))
    for k in nums:
        result[k]=nums[k]/den[k] if den[k] else None
        result[k+'_denominator']=den[k];result[k+'_status']='EXPERIMENTAL' if den[k] else 'NOT_AVAILABLE'
        result[k+'_reason']='' if den[k] else 'zero denominator'
    return result


def calendar_blocks(origins,days):
    """Non-overlapping UTC calendar-origin blocks, split on any missing 6h cycle.

    All leads/grid of an origin stay together. Partial blocks retain true counts.
    This is not iid row bootstrap and not a meteorological storm catalogue.
    """
    h=np.asarray(origins)
    if h.dtype.kind not in 'iu' or h.ndim!=1 or not len(h) or np.any(np.diff(h)<=0) or np.any(h%6):raise ValueError('Ordered six-hour UTC origins required')
    if not isinstance(days,int) or days<1:raise ValueError('Positive calendar block length required')
    result=np.empty(len(h),dtype=np.int64);segment_start=0;offset=0
    for i in range(len(h)):
        if i and h[i]-h[i-1]!=6:
            offset=int(result[i-1])+1;segment_start=i
        result[i]=offset+(int(h[i])-int(h[segment_start])//24*24)//(24*days)
    return result


def bootstrap_moments(origins,model,baseline,days,replicates,seed):
    """Per-origin [mean abs error, mean squared error, mean signed error]."""
    a=np.asarray(model,dtype=float);b=np.asarray(baseline,dtype=float)
    if a.shape!=b.shape or a.shape!=(len(origins),3) or not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError('Paired origin moments required')
    if np.any(a[:,:2]<0) or np.any(b[:,:2]<0):raise ValueError('Negative loss moments')
    block=calendar_blocks(origins,days);ids,reverse=np.unique(block,return_inverse=True);K=len(ids)
    actual_a=a.mean(axis=0);actual_b=b.mean(axis=0);actual_a[1]=np.sqrt(actual_a[1]);actual_b[1]=np.sqrt(actual_b[1])
    if K<2:return dict(status='NOT_AVAILABLE',reason='fewer than two calendar blocks',blocks=block,draw_counts=np.empty((0,K),dtype=np.int64),deltas=np.empty((0,3)),
        model_metric=actual_a,baseline_metric=actual_b,difference=actual_a-actual_b)
    if replicates<2:raise ValueError('At least two bootstrap replicates')
    weights=np.random.default_rng(seed).multinomial(K,np.full(K,1/K),size=replicates)
    sizes=np.bincount(reverse).astype(float);n=weights@sizes
    pooled=[]
    for z in [a,b]:
        sums=np.stack([np.bincount(reverse,weights=z[:,c]) for c in range(3)],axis=1)
        values=(weights@sums)/n[:,None];values[:,1]=np.sqrt(np.maximum(values[:,1],0));pooled.append(values)
    return dict(status='EXPERIMENTAL',reason='',blocks=block,draw_counts=weights,deltas=pooled[0]-pooled[1],
        model_metric=actual_a,baseline_metric=actual_b,difference=actual_a-actual_b)


def stable_seed(base,key):return (int(base)+int(hashlib.sha256(key.encode()).hexdigest()[:16],16))%(2**31)


def metric_dictionary():
    return [dict(metric=k,formula=f,unit=u,direction=d,sign=s) for k,f,u,d,s in [
        ('MAE','mean(abs(forecast-reference))','target unit','lower','nonnegative'),
        ('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower','nonnegative'),
        ('Bias','mean(forecast-reference)','target unit','near zero','positive = forecast higher'),
        ('skill','1-loss_model/loss_baseline','1','higher','positive = lower chosen loss; denominator0 unavailable'),
        ('POD','hits/(hits+misses)','1','higher','denominator0 unavailable'),
        ('FAR','false_alarms/(hits+false_alarms)','1','lower','not probability of false detection'),
        ('CSI','hits/(hits+misses+false_alarms)','1','higher','denominator0 unavailable'),
        ('ETS','(hits-random)/(hits+misses+false_alarms-random)','1','higher','random=(hits+misses)*(hits+false_alarms)/N')]]


def _csv(path,rows,columns=None):
    pd.DataFrame(rows,columns=columns).to_csv(path,index=False,float_format='%.15g')


def _checked_array(path,shape):
    a=np.load(path,mmap_mode='r',allow_pickle=False)
    if a.shape!=shape:
        a._mmap.close();raise ValueError('Prediction shape mismatch: '+str(path))
    return a


def _finite_forecasts(a):
    for k in range(0,len(a),64):
        if not np.isfinite(a[k:k+64]).all():raise ValueError('Nonfinite forecast; no error-based cohort drop')


def evaluate(root,out,destination=None):
    e.require_kaggle();root=Path(root);out=Path(out);cfg=e.verify_input(root)
    if not cfg['matched_evaluator_ready']:raise ValueError('Locked evaluator gate not ready')
    if not (out/'prediction_complete.json').is_file():raise ValueError('Complete locked predictions required')
    selection=e.read(out/'selection_lock.json');registry=e.read(out/'model_registry.json')
    if selection['registry_sha256']!=e.sha(out/'model_registry.json') or selection['input_sha256']!=e.sha(root/'input_manifest.json'):raise ValueError('Selection/input binding changed')
    dst=Path(destination) if destination is not None else out/'evaluation'
    if (dst/'evaluation_manifest.json').is_file():
        saved=e.read(dst/'evaluation_manifest.json')
        for name,h in saved['files'].items():
            if e.sha(dst/name)!=h:raise ValueError('Committed evaluation changed')
        source=e.read(dst/'source_bindings.json')
        if source['selection_lock_sha256']!=e.sha(out/'selection_lock.json') or source['evaluation_source_sha256']!=e.sha(__file__):raise ValueError('Committed evaluation source changed')
        return dict(status='MATCHED_EVALUATION_ALREADY_COMMITTED',destination=str(dst))
    dst.mkdir(parents=True,exist_ok=False);(dst/'RUN_INCOMPLETE').write_text('Kaggle matched verification running\n')
    data=e.Data(root);opened=[]
    try:
        tables=defaultdict(list);moments={};cases=[];bind=[]
        for split in ['validation','test']:
            ids=data.origins[split];origins=data.hours[ids];shape=(len(ids),60,7,18)
            reference=_checked_array(root/'frozen'/f'reference_{split}.npy',shape);opened.append(reference)
            original_origins=pd.read_parquet(root/'frozen'/f'origins_{split}.parquet')
            if not np.array_equal(original_origins.origin_hour.to_numpy(dtype=np.int64),origins):raise ValueError('Frozen baseline origin identity differs')
            for k in range(0,len(ids),64):
                iy=ids[k:k+64,None]+np.arange(1,61)[None]
                if np.any(data.qc[iy]) or not np.array_equal(data.states[iy].reshape(-1,60,7,18),reference[k:k+64]):raise ValueError('Reference/canonical exact identity differs')
            native=np.load(out/'predictions'/split/'origin_hours.npy',allow_pickle=False)
            if not np.array_equal(native,origins):raise ValueError('New prediction origin mismatch')
            arrays={name:_checked_array(root/'frozen'/f'{name}__{split}.npy',shape) for name in BASELINES}
            for record in registry['models']:
                path=out/'predictions'/split/(record['model_id']+'.npy')
                receipt=e.read(path.with_suffix('.json'))
                if e.sha(path)!=receipt['sha256'] or receipt['selection_lock_sha256']!=e.sha(out/'selection_lock.json'):raise ValueError('Prediction receipt changed')
                arrays[record['model_id']]=_checked_array(path,shape)
            primary=[a['trial_id']+'_mean' for a in cfg['candidates']]
            for name in primary:
                path=out/'predictions'/split/(name+'.npy')
                if e.sha(path)!=e.read(path.with_suffix('.json'))['sha256']:raise ValueError('Mean receipt changed')
                arrays[name]=_checked_array(path,shape)
                seed_arrays=[arrays[name.removesuffix('_mean')+'_s'+str(seed)] for seed in cfg['seeds']]
                for start in range(0,len(ids),64):
                    expected=np.mean([a[start:start+64] for a in seed_arrays],axis=0,dtype=np.float64).astype(np.float32)
                    if not np.array_equal(arrays[name][start:start+64],expected):raise ValueError('Frozen arithmetic seed mean mismatch')
            opened.extend(arrays.values())
            bind.append(dict(split=split,origins=len(origins),origin_hours_sha256=hashlib.sha256(origins.astype('<i8').tobytes()).hexdigest(),
                reference_sha256=e.sha(root/'frozen'/f'reference_{split}.npy'),values_per_target=len(origins)*60*18,
                cohort='exact common all18grid/all60leads/all7targets; no error filtering',test_status=cfg['test_status']))
            dates=pd.to_datetime(origins*3600,unit='s',utc=True)
            month=dates.strftime('%Y-%m').to_numpy();seasons=np.array([('DJF' if m in [12,1,2] else 'MAM' if m in [3,4,5] else 'JJA' if m in [6,7,8] else 'SON') for m in dates.month])
            for name,pred in arrays.items():
                _finite_forecasts(pred)
                tables['physical_validity'].append(dict(split=split,model=name,N_origin_grid_lead=len(origins)*60*18,
                    tp_negative=int((pred[:,:,4]<0).sum()),ssr_negative=int((pred[:,:,5]<0).sum()),
                    dewpoint_above_temperature=int((pred[:,:,1]>pred[:,:,0]).sum()),postprocessing='unchanged saved forecasts'))
                for c,target in enumerate(CHANNELS):
                    y=np.asarray(reference[:,:,c],dtype=float);p=np.asarray(pred[:,:,c],dtype=float);err=p-y
                    common=dict(split=split,model=name,target=target,unit=UNITS[c],model_version=name,experiment_id=cfg['experiment_id'],dataset=cfg['dataset'])
                    tables['forecast_ranges'].append(dict(**common,N=p.size,minimum=float(p.min()),maximum=float(p.max()),reference_minimum=float(y.min()),reference_maximum=float(y.max())))
                    for lead in range(60):tables['metrics_by_lead'].append(dict(**common,lead_hours=(lead+1)*6,**continuous(y[:,lead],p[:,lead])))
                    for H in [1,4,12,28,60]:tables['metrics_by_horizon'].append(dict(**common,H=H,**continuous(y[:,:H],p[:,:H])))
                    for group,(lo,hi) in GROUPS.items():
                        yy=y[:,lo:hi];pp=p[:,lo:hi];ee=err[:,lo:hi]
                        tables['model_comparison'].append(dict(**common,lead_group=group,**continuous(yy,pp)))
                        moments[split,name,target,group]=np.stack([np.abs(ee).mean((1,2)),np.square(ee).mean((1,2)),ee.mean((1,2))],axis=1)
                        if name in primary or name in BASELINES:
                            for g in range(18):tables['metrics_by_grid'].append(dict(**common,lead_group=group,grid=g,latitude=float(np.repeat(LAT,3)[g]),longitude=float(np.tile(LON,6)[g]),**continuous(yy[:,:,g],pp[:,:,g])))
                            for dim,labels in [('month',month),('season',seasons)]:
                                for value in sorted(set(labels)):
                                    mask=labels==value
                                    tables['metrics_by_'+dim].append(dict(**common,lead_group=group,**{dim:value},time_basis='origin UTC',**continuous(yy[mask],pp[mask])))
                    if name in primary or name in BASELINES:
                        for i in [0,len(origins)-1]:
                            for lead in range(60):cases.append(dict(**common,origin_hour=int(origins[i]),valid_hour=int(origins[i]+(lead+1)*6),lead_hours=(lead+1)*6,grid=0,reference=float(y[i,lead,0]),forecast=float(p[i,lead,0])))
                rain_y=reference[:,:,4];rain_p=pred[:,:,4]
                for group,(lo,hi) in GROUPS.items():
                    for q in cfg['rain_thresholds_mm_6h']:
                        tables['rain_event_metrics'].append(dict(split=split,model=name,target='tp',lead_group=group,threshold_mm_6h=q,forecast_type='point_amount_threshold',**event_rates(contingency(rain_y[:,lo:hi],rain_p[:,lo:hi],q))))
                    for a,b in zip([0,.1,1,5,10],[.1,1,5,10,np.inf]):
                        yy=rain_y[:,lo:hi];pp=rain_p[:,lo:hi];mask=(yy>=a)&(yy<b)
                        tables['rain_intensity_metrics'].append(dict(split=split,model=name,lead_group=group,lower_mm_6h=a,upper_mm_6h=b if np.isfinite(b) else None,unit='mm/6h',**continuous(yy[mask],pp[mask])))
            for a in arrays.values():a._mmap.close()
            reference._mmap.close()
        # Bootstrap keeps only per-origin sufficient moments in RAM, not all forecasts.
        raw=dst/'bootstrap';raw.mkdir()
        comparison_pairs=[]
        for arm in cfg['candidates']:
            name=arm['trial_id']+'_mean'
            comparison_pairs.extend((name,b,'baseline') for b in ['B0_daily','B1','B2_selected','TCN_frozen'])
        comparison_pairs += [(f'L{L}_neighbor_mean',f'L{L}_own_mean','spatial') for L in [4,8,28]]
        comparison_pairs += [(f'L{L}_{spatial}_mean',f'L28_{spatial}_mean','history') for L in [4,8] for spatial in ['own','neighbor']]
        for split in ['validation','test']:
            origins=data.hours[data.origins[split]]
            for name,baseline,kind in comparison_pairs:
                for target in CHANNELS:
                    for group in GROUPS:
                        a=moments[split,name,target,group];b=moments[split,baseline,target,group]
                        for days in cfg['bootstrap']['block_days']:
                            key='|'.join(map(str,[split,name,baseline,target,group,days]));seed=stable_seed(cfg['seeds'][0],key)
                            result=bootstrap_moments(origins,a,b,days,cfg['bootstrap']['replicates'],seed)
                            filename=hashlib.sha256(key.encode()).hexdigest()+'.npz'
                            np.savez(raw/filename,origin_hours=origins,block_id=result['blocks'],draw_counts=result['draw_counts'],deltas=result['deltas'],seed=np.array(seed,dtype=np.int64))
                            for ci,metric in enumerate(['MAE','RMSE','Bias']):
                                available=result['status']=='EXPERIMENTAL'
                                aa=float(result['model_metric'][ci]);bb=float(result['baseline_metric'][ci])
                                lo,hi=np.quantile(result['deltas'][:,ci],[.025,.975]) if available else (None,None)
                                tables['statistical_comparison'].append(dict(split=split,model=name,baseline=baseline,comparison=kind,target=target,lead_group=group,metric=metric,unit=UNITS[CHANNELS.index(target)],
                                    model_metric=aa,baseline_metric=bb,difference=float(result['difference'][ci]),
                                    skill=1-aa/bb if metric!='Bias' and bb else None,ci_low=lo,ci_high=hi,block_days=days,
                                    blocks=len(np.unique(result['blocks'])),replicates=cfg['bootstrap']['replicates'] if available else 0,
                                    undefined_replicates=0 if available else cfg['bootstrap']['replicates'],seed=seed,raw_replicates='bootstrap/'+filename,status=result['status'],
                                    reason=result['reason'],interpretation='paired nominal95% unadjusted; cross-model/group/seed dependence; exposed historical test exploratory'))
        rows=pd.DataFrame(tables['model_comparison'])
        for arm in cfg['candidates']:
            for split in ['validation','test']:
                for target in CHANNELS:
                    for group in GROUPS:
                        v=rows[(rows.split==split)&(rows.target==target)&(rows.lead_group==group)&(rows.model.isin([arm['trial_id']+'_s'+str(s) for s in cfg['seeds']]))]
                        for metric in ['MAE','RMSE','Bias']:
                            tables['multi_seed_summary'].append(dict(split=split,arm=arm['trial_id'],target=target,lead_group=group,metric=metric,seed_count=len(v),mean=float(v[metric].mean()),std=float(v[metric].std(ddof=1)),meaning='optimization variation, not atmospheric probability'))
        for name,table in tables.items():_csv(dst/(name+'.csv'),table)
        _csv(dst/'case_forecasts.csv',cases);_csv(dst/'cohort_bindings.csv',bind);_csv(dst/'metric_dictionary.csv',metric_dictionary())
        missing=[]
        for name,table in tables.items():
            for i,row in enumerate(table):
                for metric in ['MAE','RMSE','Bias','POD','FAR','CSI','ETS','skill','ci_low','ci_high']:
                    if metric in row and (row[metric] is None or not np.isfinite(row[metric])):
                        missing.append(dict(table=name,row=i,metric=metric,status='NOT_AVAILABLE',reason=row.get(metric+'_reason') or row.get('reason') or 'undefined/zero baseline loss or Bias skill not defined'))
        _csv(dst/'missing_metrics.csv',missing,['table','row','metric','status','reason'])
        curves=[]
        for record in registry['models']:
            curves.append(pd.read_csv(out/'trials'/record['model_id']/'learning_curves.csv'))
        pd.concat(curves,ignore_index=True).to_csv(dst/'learning_curves.csv',index=False)
        _csv(dst/'trial_registry.csv',registry['models'])
        e.write(dst/'config.json',cfg);e.write(dst/'environment.json',dict(python=platform_python(),numpy=np.__version__,pandas=pd.__version__,evaluated_at=datetime.now(timezone.utc).isoformat()))
        render(dst,cfg)
        (dst/'methods_report.md').write_text(METHODS,encoding='utf-8')
        (dst/'results_report.md').write_text(results_report(dst,selection),encoding='utf-8')
        e.write(dst/'source_bindings.json',dict(input_manifest_sha256=e.sha(root/'input_manifest.json'),registry_sha256=e.sha(out/'model_registry.json'),selection_lock_sha256=e.sha(out/'selection_lock.json'),prediction_complete_sha256=e.sha(out/'prediction_complete.json'),evaluation_source_sha256=e.sha(__file__)))
        (dst/'RUN_INCOMPLETE').unlink()
        e.write(dst/'evaluation_manifest.json',dict(version=VERSION,status='EVALUATED_KAGGLE_PENDING_ACCEPTANCE',files={p.relative_to(dst).as_posix():e.sha(p) for p in dst.rglob('*') if p.is_file()}))
        return dict(status='MATCHED_EVALUATION_COMPLETE_PENDING_LOCAL_ACCEPTANCE',destination=str(dst),operational_approval=False)
    except BaseException:
        import traceback
        e.write(dst/'failed_run.json',dict(status='FAILED_EVALUATION',traceback=traceback.format_exc()));raise
    finally:
        for a in opened:
            if getattr(a,'_mmap',None) is not None and not a._mmap.closed:a._mmap.close()
        data.close()


def platform_python():
    import platform
    return platform.python_version()


def render(dst,cfg):
    e.require_kaggle()
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    dst=Path(dst);folder=dst/'figures';folder.mkdir(exist_ok=True)
    table=pd.read_csv(dst/'metrics_by_lead.csv');table=table[table.split=='test'];index=[]
    models=['B0_daily','B1','B2_selected','TCN_frozen']+[a['trial_id']+'_mean' for a in cfg['candidates']]
    for target in CHANNELS:
        fig,ax=plt.subplots(figsize=(11,6),layout='constrained')
        for name in models:
            x=table[(table.target==target)&(table.model==name)].sort_values('lead_hours');ax.plot(x.lead_hours,x.MAE,label=name)
        ax.set(xlabel='Lead (hours)',ylabel='MAE ('+UNITS[CHANNELS.index(target)]+')',title=f'{target}: same-cohort MAE | historical test (exposed)\n{cfg["dataset"]} | {cfg["experiment_id"]}')
        ax.legend(ncol=2,fontsize=8);filename=f'MAE_{target}.png';fig.savefig(folder/filename,dpi=300);plt.close(fig)
        index.append(dict(figure='figures/'+filename,source='metrics_by_lead.csv',source_sha256=e.sha(dst/'metrics_by_lead.csv'),split='historical test exposed',unit=UNITS[CHANNELS.index(target)],caption='All models on exact same cases; curves do not imply skill at all leads; no model reselection from test.',DPI=300))
    curves=pd.read_csv(dst/'learning_curves.csv');fig,axes=plt.subplots(1,2,figsize=(12,6),layout='constrained')
    for name,part in curves.groupby('model'):
        axes[0].plot(part.epoch,part.train_scaled_huber,label=name);axes[1].plot(part.epoch,part.validation_scaled_MAE,label=name)
    axes[0].set(xlabel='Epoch',ylabel='Train scaled Huber',title='Train objective');axes[1].set(xlabel='Epoch',ylabel='Validation scaled MAE',title='Validation selection score')
    axes[1].legend(loc='upper left',bbox_to_anchor=(1.02,1),fontsize=5)
    fig.suptitle(cfg['experiment_id']+' | '+cfg['dataset']+' | all18fits; different losses, do not divide curves',fontsize=10)
    fig.savefig(folder/'learning_curves.png',dpi=300);plt.close(fig)
    index.append(dict(figure='figures/learning_curves.png',source='learning_curves.csv',source_sha256=e.sha(dst/'learning_curves.csv'),split='train/validation',unit='standardized distinct objectives',caption='Every fit including non-improvements; train Huber differs from validation MAE. Trial IDs/curves in source CSV; no severe-overfit claim from ratio.',DPI=300))
    rain=pd.read_csv(dst/'rain_event_metrics.csv');fig,axes=plt.subplots(1,3,figsize=(12,5),layout='constrained')
    for name in models:
        x=rain[(rain.split=='test')&(rain.model==name)&(rain.threshold_mm_6h==10)&(rain.lead_group!='lead360h')]
        x=x.set_index('lead_group').reindex(list(GROUPS)[:4])
        for ax,metric in zip(axes,['POD','FAR','CSI']):ax.plot(range(4),x[metric],marker='o',label=name);ax.set_xticks(range(4),['6–24h','d2–3','d4–7','d8–15'],rotation=25);ax.set_ylabel(metric+' (1)')
    axes[0].legend(fontsize=6,ncol=2);fig.suptitle('10mm/6h point detection | historical test exposed\n'+cfg['experiment_id']+' | '+cfg['dataset'],fontsize=10)
    fig.savefig(folder/'rain_10mm.png',dpi=300);plt.close(fig)
    index.append(dict(figure='figures/rain_10mm.png',source='rain_event_metrics.csv',source_sha256=e.sha(dst/'rain_event_metrics.csv'),split='historical test exposed',unit='1',caption='NA FAR remains gaps when no forecasts exceed threshold; points are correlated grid/lead cases, not independent storms.',DPI=300))
    _csv(dst/'figure_index.csv',index)


def results_report(dst,selection):
    frame=pd.read_csv(dst/'statistical_comparison.csv');primary=frame[(frame.split=='test')&(frame.comparison=='spatial')&(frame.metric=='MAE')]
    gains=int((primary.difference<0).sum());losses=int((primary.difference>0).sum())
    # Counts include block sensitivity copies: disclose rather than double-count as discoveries.
    return f'''# Matched surface verification results

EXPERIMENTAL, ERA5 final retrospective. Validation-selected arm: {selection['selected_arm']}.
Primary spatial MAE summary contains {gains} negative and {losses} positive differences
across block-sensitivity rows; these are NOT independent discoveries. Tables retain
all leads/variables/months/grids, seed variation, physical failures and non-improvements.
Do not select a new winner from these test cells. No operational or rainfall-warning
approval. Far-horizon output availability is not demonstrated blanket15day skill.
Seed variation is optimization variation, not calibrated atmospheric probabilities.
GO technical artifact acceptance review; NO-GO production before source/lineage,
prospective/independent reference and selection gates. MOS V14 comparison remains
NOT_AVAILABLE here; this surface study does not complete the final full benchmark.
'''


METHODS='''# Matched surface evaluation methods

Exact same frozen origins/reference/grid/unit/6h intervals and all60leads. Canonical
float64 labels are byte/equality checked against frozen references. Native predictions
are kept; no clipping or error-based case dropping. e=forecast-reference. Denominator0
is numeric blank + NOT_AVAILABLE reason. Metrics by individual lead, H prefixes,
lead groups, origin UTC month/calendar DJF/MAM/JJA/SON (not local climate seasons),
grid, rain threshold and reference intensity. No likelihood/calibration/CRPS is
fabricated for point forecasts. Frozen B0/Daily/B1/B2/TCN are not retrained.

Paired non-overlapping UTC calendar-origin blocks30/60days, gap-separated,1000
replicates as locked. Keep all grid/lead within an origin together; partial block
counts weight pooled losses. Save block identities, multinomial draw counts, seed
and every raw delta. RMSE is root of pooled squared errors, not average per-origin
RMSE. Nominal95% intervals unadjusted; multiple comparisons, cross-fold/lead/grid
dependence and historical test exposure prevent confirmatory significance claims.
Rain event confidence intervals are NOT_AVAILABLE in this output version: point
amount MAE/RMSE/Bias CIs do not establish CSI/POD/FAR/ETS significance.
'''


def package(root,out,target):
    e.require_kaggle();root=Path(root);out=Path(out);target=Path(target)
    if target.exists():
        pin=target.with_suffix('.checksum.json')
        if not pin.is_file() or e.read(pin)['sha256']!=e.sha(target):raise ValueError('Existing package has no matching checksum')
        return e.read(pin)
    dst=out/'evaluation';manifest=e.read(dst/'evaluation_manifest.json')
    for name,h in manifest['files'].items():
        if e.sha(dst/name)!=h:raise ValueError('Evaluated artifact changed')
    source=out/'sources';source.mkdir(exist_ok=True)
    for rel in e.read(root/'input_manifest.json')['files']:
        if rel.endswith('.py') or rel in ['config.json','PROTOCOL.md']:
            p=source/rel;p.parent.mkdir(parents=True,exist_ok=True)
            if p.exists() and e.sha(p)!=e.sha(root/rel):raise ValueError('Source snapshot changed')
            if not p.exists():shutil.copyfile(root/rel,p)
    bindings={str(k):e.sha(root/k) for k in ['input_manifest.json','config.json']}
    for name in ['input_manifest.json']:
        if not (source/name).exists():shutil.copyfile(root/name,source/name)
    files={p.relative_to(out).as_posix():e.sha(p) for p in out.rglob('*') if p.is_file() and p.name not in ['experiment_manifest.json','RUN_INCOMPLETE.json']}
    e.write(out/'experiment_manifest.json',dict(status='KAGGLE_SURFACE_COMPLETE_PENDING_TRUSTED_IMPORT',files=files,input_bindings=bindings,
        initial_state='ERA5 final, not operational',operational_approval=False,full_phase7_benchmark=False))
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for name in files:z.write(out/name,name)
        z.write(out/'experiment_manifest.json','experiment_manifest.json')
    checksum=dict(path=str(target),bytes=target.stat().st_size,sha256=e.sha(target),experiment='surface18 controlled research')
    e.write(target.with_suffix('.checksum.json'),checksum);return checksum

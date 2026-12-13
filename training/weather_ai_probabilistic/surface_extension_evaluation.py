"""Matched seven-target quantile scoring, origin-block uncertainty and figures.

Scientific entry points are Kaggle-only. Pure helpers use small software tests.
Finite quantiles do not identify CRPS/a complete CDF. Rainfall remains frozen.
"""
from __future__ import annotations
from contextlib import ExitStack
from pathlib import Path
import hashlib

import numpy as np
import pandas as pd

from training.weather_ai_probabilistic import surface_extension as q
from training.weather_ai_probabilistic import experiment as e

VERSION='seven_target_quantile_evaluator_v1'
CHANNELS=tuple(e.CHANNELS)
UNITS=('K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h')
ARMS=('Q_raw','Q_sorted','Q_offset','Q_selected','P0_prefix','Daily_degenerate')
GROUPS={'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60)}


def quantile_metrics(prediction,reference):
    a=np.asarray(prediction,dtype=np.float64);y=np.asarray(reference,dtype=np.float64)
    loss=q.pinball(a,y);axes=tuple(range(y.ndim))
    crossing=np.any(np.diff(a,axis=-1)<0,axis=-1)
    reversed_interval=a[...,0]>a[...,2];point=a[...,1]-y
    result=dict(N=int(y.size),mean_pinball=float(loss.mean()),median_MAE=float(np.abs(point).mean()),
        median_RMSE=float(np.sqrt(np.square(point).mean())),median_Bias=float(point.mean()),
        crossing_cases=int(crossing.sum()),reversed_intervals=int(reversed_interval.sum()),
        signed_endpoint_spread=float((a[...,2]-a[...,0]).mean()),
        interval_coverage=None if reversed_interval.any() else float(((y>=a[...,0])&(y<=a[...,2])).mean()),
        interval_width=None if reversed_interval.any() else float((a[...,2]-a[...,0]).mean()),
        interval_status='NOT_AVAILABLE' if reversed_interval.any() else 'EXPERIMENTAL',
        interval_reason='reversed endpoint interval in raw bank; no case dropping' if reversed_interval.any() else '',
        status='EXPERIMENTAL',CRPS=None,CRPS_status='NOT_AVAILABLE',CRPS_reason='finite three quantiles do not identify full CDF')
    for j,alpha in enumerate(q.ALPHAS):
        result.update({f'pinball_{alpha}':float(loss[...,j].mean()),
            f'strict_coverage_{alpha}':float((y<a[...,j]).mean()),f'weak_coverage_{alpha}':float((y<=a[...,j]).mean())})
    return result


def skill(model_loss,reference_loss):
    if not np.isfinite([model_loss,reference_loss]).all() or model_loss<0 or reference_loss<0:raise ValueError('Nonnegative finite comparable losses')
    return dict(value=1-model_loss/reference_loss if reference_loss else None,
        status='EXPERIMENTAL' if reference_loss else 'NOT_AVAILABLE',reason='' if reference_loss else 'zero baseline loss')


def calendar_blocks(origins,days):
    """Same locked gap-separated non-overlapping UTC origin-block policy."""
    h=np.asarray(origins);e.identity(h)
    if not isinstance(days,int) or days<1:raise ValueError('Positive calendar block length')
    result=np.empty(len(h),np.int64);start=0;offset=0
    for i in range(len(h)):
        if i and h[i]-h[i-1]!=6:offset=int(result[i-1])+1;start=i
        result[i]=offset+(int(h[i])-int(h[start])//24*24)//(24*days)
    return result


def paired_blocks(origins,model,baseline,*,days,replicates,seed):
    """Per-origin mean losses; all lead/grid/alpha values stay in their origin."""
    a=np.asarray(model,dtype=float);b=np.asarray(baseline,dtype=float)
    if a.shape!=b.shape or a.ndim!=2 or a.shape[0]!=len(origins) or not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError('Paired finite origin-loss matrix')
    if (a<0).any() or (b<0).any():raise ValueError('Nonnegative pinball losses')
    if not isinstance(replicates,int) or replicates<2:raise ValueError('At least two replicates')
    block=calendar_blocks(origins,days);ids,reverse=np.unique(block,return_inverse=True);K=len(ids)
    if K<2:return dict(status='NOT_AVAILABLE',reason='fewer than two calendar blocks',blocks=block,
        draw_counts=np.empty((0,K),np.int64),deltas=np.empty((0,a.shape[1])),point=(a-b).mean(0))
    weights=np.random.default_rng(seed).multinomial(K,np.full(K,1/K),size=replicates)
    counts=np.bincount(reverse);den=weights@counts
    sums=np.stack([np.bincount(reverse,weights=(a-b)[:,j]) for j in range(a.shape[1])],axis=-1)
    return dict(status='EXPERIMENTAL',reason='',blocks=block,draw_counts=weights,deltas=(weights@sums)/den[:,None],point=(a-b).mean(0))


def strata(origins):
    t=pd.to_datetime(origins,unit='h',utc=True);all_=np.ones(len(t),bool)
    result=[('lead_group',name,all_,slice(lo,hi),slice(None)) for name,(lo,hi) in GROUPS.items()]
    result += [('lead',str(i*6),all_,slice(i-1,i),slice(None)) for i in range(1,61)]
    result += [('horizon_prefix',str(H),all_,slice(0,H),slice(None)) for H in [1,4,12,28,60]]
    result += [('origin_year',str(year),t.year==year,slice(None),slice(None)) for year in np.unique(t.year)]
    result += [('origin_month',str(month),t.strftime('%Y-%m')==month,slice(None),slice(None)) for month in np.unique(t.strftime('%Y-%m'))]
    season=np.array(['DJF' if m in [12,1,2] else 'MAM' if m<6 else 'JJA' if m<9 else 'SON' for m in t.month])
    result += [('calendar_season',name,season==name,slice(None),slice(None)) for name in ['DJF','MAM','JJA','SON'] if (season==name).any()]
    result += [('grid',str(g),all_,slice(None),slice(g,g+1)) for g in range(18)]
    return result


def bootstrap_protocol():
    return dict(block_days=[30,60],replicates=2000,confidence=.95,seed=20261124,
        policy='gap-separated non-overlapping UTC calendar-origin blocks; keep all leads/grid/alphas together',
        primary='Q_selected minus P0_prefix mean3-alpha pinball; 4folds x7targets x4groups; rain frozen-control rows',
        secondary=['Q_selected minus Q_sorted','Q_offset minus Q_sorted','Q_sorted minus Q_raw'],
        multiplicity='nominal unadjusted; no p-values/confirmatory significance; exposed historical outer and cross-fold dependence')


def verify_part(folder,bound):
    saved=e.read(Path(folder)/'receipt.json')
    if saved['binding']!=bound:raise ValueError('Partition run binding changed')
    for name,h in saved['files'].items():
        if e.sha(Path(folder)/name)!=h:raise ValueError('Committed partition changed')
    return saved


def derive(root,out):
    """Exact canonical labels + frozen rain, no fitting or error-based filtering."""
    e.require_kaggle(root);root=Path(root);out=Path(out);cfg=q.verify_input(root);bound=q.binding(root,out)
    calibration=e.read(out/'calibration_complete.json')
    if calibration['binding']!=bound:raise ValueError('Calibration input binding')
    from numpy.lib.format import open_memmap
    with e.Data(root) as data:
        for fold in cfg['outer_years']:
            lock_path=out/f'locks/{fold}.json'
            if e.sha(lock_path)!=calibration['locks'][str(fold)]:raise ValueError('Calibration lock changed')
            locks=e.read(lock_path)['targets'];folder=out/f'derived/{fold}'
            if (folder/'receipt.json').exists():verify_part(folder,bound);continue
            q.preserve_uncommitted(folder,out);folder.mkdir(parents=True,exist_ok=False)
            native=out/f'predictions/{fold}/outer_evaluation';verify_part(native,bound)
            part=data.part(fold,'outer_evaluation');hours=part.origin_hour.to_numpy(np.int64);N=len(part);prefix=q.PrefixQuantiles(data,fold)
            with ExitStack() as stack:
                raw=stack.enter_context(e.mapped(native/'raw_nonrain.npy'));oldref=stack.enter_context(e.mapped(native/'reference_nonrain.npy'))
                rain=stack.enter_context(e.mapped(root/f'frozen_rain/{fold}/quantiles_adjusted.npy'))
                rain_ref=stack.enter_context(e.mapped(root/f'frozen_rain/{fold}/reference.npy'))
                rain_p0=stack.enter_context(e.mapped(root/f'frozen_rain/{fold}/P0_quantiles.npy'))
                rain_h=np.load(root/f'frozen_rain/{fold}/origin_hour.npy',allow_pickle=False)
                if not np.array_equal(hours,rain_h) or not np.array_equal(hours,np.load(native/'origin_hours.npy',allow_pickle=False)):raise ValueError('Exact outer/rain origins differ')
                if raw.shape!=(N,60,6,18,3) or oldref.shape!=(N,60,6,18) or rain.shape!=(N,60,18,3) or rain_ref.shape!=(N,60,18) or rain_p0.shape!=rain.shape:raise ValueError('Outer product shape')
                arrays={name:open_memmap(folder/(name+'.partial.npy'),mode='w+',dtype='float32',shape=(N,60,7,18,3)) for name in ['Q_sorted','Q_offset','Q_selected','P0_prefix']}
                reference=open_memmap(folder/'reference.partial.npy',mode='w+',dtype='float64',shape=(N,60,7,18))
                daily=open_memmap(folder/'Daily_point.partial.npy',mode='w+',dtype='float32',shape=(N,60,7,18))
                try:
                    for start in range(0,N,cfg['batch_origins']):
                        e.deadline();stop=min(start+cfg['batch_origins'],N);indices=part.origin_index.to_numpy(np.int64)[start:stop]
                        y=np.asarray(data.flat[indices[:,None]+np.arange(1,61)],dtype=np.float64)
                        if not np.array_equal(y[:,:,q.INDICES],oldref[start:stop]) or not np.array_equal(y[:,:,4],rain_ref[start:stop]):raise ValueError('Reference is not exact canonical float64')
                        reference[start:stop]=y
                        daily[start:stop]=data.flat[indices[:,None]+(np.arange(60)%4-3)]
                        ids=np.arange(start*1080,stop*1080,dtype=np.int64);banks={k:np.empty((stop-start,60,6,18,3),np.float32) for k in ['Q_sorted','Q_offset','Q_selected','P0_prefix']}
                        for ci,target in enumerate(q.TARGETS):
                            values=raw[start:stop,:,ci]
                            banks['Q_sorted'][:,:,ci]=q.projected(values,target)
                            banks['Q_offset'][:,:,ci]=q.projected(np.asarray(values,dtype=float)+locks[target]['offset']['delta'],target)
                            banks['Q_selected'][:,:,ci]=q.apply_bank(values,locks[target])
                            banks['P0_prefix'][:,:,ci]=prefix.predict(fold,'outer_evaluation',ids,target).reshape(stop-start,60,18,3)
                        for name,a in arrays.items():a[start:stop]=q.assemble_quantiles(banks[name],rain_p0[start:stop] if name=='P0_prefix' else rain[start:stop]);a.flush()
                        reference.flush();daily.flush()
                finally:
                    for a in [*arrays.values(),reference,daily]:a._mmap.close()
            for path in folder.glob('*.partial.npy'):path.rename(path.with_name(path.name.replace('.partial','')))
            e.save(folder/'origin_hours.npy',hours)
            e.csv(folder/'prefix_support.csv',[dict(target=t,month=m,valid_utc_hour=h,grid=g,N=v[1],fallback=v[2],quantiles=v[0].tolist()) for (t,m,h,g),v in prefix.cache.items()])
            e.write(folder/'receipt.json',dict(binding=bound,fold=fold,origins=N,cohort_sha256=e.identity(hours),
                calibration_sha256=e.sha(lock_path),raw_partition_receipt_sha256=e.sha(native/'receipt.json'),
                raw_arm='raw six non-rain channels + frozen adjusted rain; no new raw rainfall fit',
                files={p.name:e.sha(p) for p in folder.iterdir() if p.is_file()},reference='exact canonical float64',rain_unchanged=True))
    return dict(status='SEVEN_TARGET_PRODUCTS_DERIVED',folds=len(cfg['outer_years']),operational=False)


def _arm_arrays(root,out,fold,stack):
    folder=Path(out)/f'derived/{fold}'
    arrays={name:stack.enter_context(e.mapped(folder/(name+'.npy'))) for name in ['Q_sorted','Q_offset','Q_selected','P0_prefix']}
    arrays['Q_raw_nonrain']=stack.enter_context(e.mapped(Path(out)/f'predictions/{fold}/outer_evaluation/raw_nonrain.npy'))
    arrays['frozen_rain']=stack.enter_context(e.mapped(Path(root)/f'frozen_rain/{fold}/quantiles_adjusted.npy'))
    arrays['Daily_point']=stack.enter_context(e.mapped(folder/'Daily_point.npy'))
    return arrays


def target_array(arrays,arm,ci):
    if arm=='Q_raw':return arrays['frozen_rain'] if ci==4 else arrays['Q_raw_nonrain'][:,:,q.INDICES.index(ci)]
    if arm=='Daily_degenerate':return np.broadcast_to(arrays['Daily_point'][:,:,ci][...,None],(*arrays['Daily_point'][:,:,ci].shape,3))
    return arrays[arm][:,:,ci]


def _checksums(folder,skip):return {p.relative_to(folder).as_posix():e.sha(p) for p in folder.rglob('*') if p.is_file() and p.name not in skip}


def verify_derived_lineage(out,fold,bound):
    out=Path(out);receipt=verify_part(out/f'derived/{fold}',bound)
    native=out/f'predictions/{fold}/outer_evaluation';verify_part(native,bound)
    if receipt['raw_partition_receipt_sha256']!=e.sha(native/'receipt.json') or receipt['calibration_sha256']!=e.sha(out/f'locks/{fold}.json'):
        raise ValueError('Derived raw/calibration lineage changed')
    return receipt


def evaluate(root,out,destination=None):
    e.require_kaggle(root);root=Path(root);out=Path(out);cfg=q.verify_input(root);bound=q.binding(root,out)
    dst=Path(destination) if destination is not None else out/'evaluation'
    if not dst.resolve().is_relative_to(out.resolve()) or dst.resolve()==out.resolve():raise ValueError('Evaluation destination must be a separate run subfolder')
    commit=dst/'evaluation_manifest.json'
    if commit.exists():
        old=e.read(commit)
        if old['binding']!=bound or old['source_sha256']!=e.sha(__file__):raise ValueError('Evaluation binding/source changed')
        for fold in cfg['outer_years']:verify_derived_lineage(out,fold,bound)
        for rel,h in old['files'].items():
            if e.sha(dst/rel)!=h:raise ValueError('Evaluation artifact changed')
        return dict(status='QUANTILE_EVALUATION_ALREADY_COMMITTED')
    q.preserve_uncommitted(dst,out);dst.mkdir(parents=True,exist_ok=False)
    rows=[];missing=[];physical=[];comparisons=[];bindings=[];(dst/'bootstrap').mkdir()
    boot=bootstrap_protocol()
    for fold in cfg['outer_years']:
        receipt=verify_derived_lineage(out,fold,bound)
        hours=np.load(out/f'derived/{fold}/origin_hours.npy',allow_pickle=False)
        if e.identity(hours)!=receipt['cohort_sha256']:raise ValueError('Evaluation cohort changed')
        bindings.append(dict(fold=fold,origins=len(hours),cohort_sha256=e.identity(hours),derived_receipt_sha256=e.sha(out/f'derived/{fold}/receipt.json')))
        with ExitStack() as stack:
            reference=stack.enter_context(e.mapped(out/f'derived/{fold}/reference.npy'))
            arrays=_arm_arrays(root,out,fold,stack)
            for ci,target in enumerate(CHANNELS):
                y=reference[:,:,ci];moments={}
                for arm in ARMS:
                    forecast=target_array(arrays,arm,ci)
                    if forecast.shape!=(*y.shape,3) or not np.isfinite(forecast).all() or not np.isfinite(y).all():raise ValueError('Full common quantile cohort required; no dropping')
                    physical.append(dict(fold=fold,target=target,arm=arm,quantile_values=forecast.size,
                        negative_quantile_values=int((forecast<0).sum()),nonnegative_required=target in {'tp','ssr'},minimum=float(forecast.min()),maximum=float(forecast.max()),
                        crossing_cases=int(np.any(np.diff(forecast,axis=-1)<0,axis=-1).sum()),
                        dewpoint_above_temperature_quantile_values=int((forecast>target_array(arrays,arm,0)).sum()) if ci==1 else None,
                        new_target_fit=target!='tp'))
                    for kind,label,mask,leads,grid in strata(hours):
                        metrics=quantile_metrics(forecast[mask,leads,grid],y[mask,leads,grid])
                        record=dict(fold=fold,target=target,unit=UNITS[ci],arm=arm,stratum=kind,label=label,
                            origin_count=int(mask.sum()),cohort_sha256=e.identity(hours[mask]),new_target_fit=target!='tp',**metrics)
                        rows.append(record)
                        for name in ['CRPS','interval_coverage','interval_width']:
                            if record[name] is None:missing.append(dict(fold=fold,target=target,arm=arm,stratum=kind,label=label,metric=name,value=None,status='NOT_AVAILABLE',reason=record['CRPS_reason'] if name=='CRPS' else record['interval_reason']))
                    for name,(lo,hi) in GROUPS.items():
                        loss=q.pinball(forecast[:,lo:hi],y[:,lo:hi]).mean(axis=(1,2)) # origin x alpha, not iid rows
                        moments[arm,name]=np.c_[loss,loss.mean(axis=-1)]
                for model,baseline in [('Q_selected','P0_prefix'),('Q_selected','Q_sorted'),('Q_offset','Q_sorted'),('Q_sorted','Q_raw')]:
                    for group in GROUPS:
                        for days in boot['block_days']:
                            key=f'{fold}|{target}|{model}|{baseline}|{group}|{days}'
                            seed=e.seed({'future_seed':boot['seed']},key)
                            result=paired_blocks(hours,moments[model,group],moments[baseline,group],days=days,replicates=boot['replicates'],seed=seed)
                            filename=hashlib.sha256(key.encode()).hexdigest()+'.npz'
                            np.savez_compressed(dst/'bootstrap'/filename,origin_hours=hours,blocks=result['blocks'],draw_counts=result['draw_counts'],deltas=result['deltas'],point=result['point'],seed=np.array(seed,np.int64))
                            for j,metric in enumerate(['pinball_0.1','pinball_0.5','pinball_0.9','mean_pinball']):
                                limits=np.quantile(result['deltas'][:,j],[.025,.975]) if len(result['deltas']) else [None,None]
                                m=float(moments[model,group][:,j].mean());b=float(moments[baseline,group][:,j].mean());s=skill(m,b)
                                comparisons.append(dict(fold=fold,target=target,unit=UNITS[ci],model=model,baseline=baseline,lead_group=group,metric=metric,
                                    block_days=days,model_loss=m,baseline_loss=b,difference=m-b,CI_lower=limits[0],CI_upper=limits[1],skill=s['value'],skill_status=s['status'],skill_reason=s['reason'],
                                    status=result['status'],reason=result['reason'],seed=seed,replicates=len(result['deltas']),raw_file='bootstrap/'+filename,
                                    cohort_sha256=e.identity(hours),new_target_fit=target!='tp',multiplicity='nominal unadjusted; exposed outer; correlated cells'))
    frame=pd.DataFrame(rows);e.csv(dst/'quantile_metrics.csv',rows);e.csv(dst/'statistical_comparison.csv',comparisons)
    e.csv(dst/'missing_metrics.csv',missing);e.csv(dst/'physical_support.csv',physical);e.csv(dst/'cohort_bindings.csv',bindings)
    e.csv(dst/'non_improvements.csv',[r for r in comparisons if r['difference']>=0])
    # No global average of incompatible target units. Every contrast stays per target/fold/cohort.
    group=frame[frame.stratum=='lead_group'];score=[]
    for (fold,target,label),part in group.groupby(['fold','target','label']):
        reference=part[part.arm=='P0_prefix'].iloc[0]
        for _,row in part.iterrows():score.append(dict(fold=fold,target=target,lead_group=label,arm=row.arm,
            mean_pinball=row.mean_pinball,baseline_loss=reference.mean_pinball,**skill(row.mean_pinball,reference.mean_pinball)))
    e.csv(dst/'skill_scores.csv',score)
    curves=[];registry=[]
    for fold in cfg['outer_years']:
        for target in q.TARGETS:
            for alpha in q.ALPHAS:
                folder=q.trial_folder(out,fold,target,alpha);rec=e.read(folder/'receipt.json')
                registry.append({k:rec[k] for k in ['fold','target','alpha','L','status','fallback_reason','best_iteration','tune_pinball','seconds']})
                c=pd.read_csv(folder/'learning_curve.csv')
                curves.extend(dict(fold=fold,target=target,alpha=alpha,**r) for r in c.to_dict('records'))
    e.csv(dst/'trial_registry.csv',registry);e.csv(dst/'learning_curves.csv',curves,columns=['fold','target','alpha','iteration','role','loss_name','value'])
    e.csv(dst/'metric_dictionary.csv',metric_dictionary());render(dst,cfg)
    e.write(dst/'evaluation_manifest.json',dict(status='KAGGLE_QUANTILE_EVALUATED_PENDING_TRUSTED_ACCEPTANCE',binding=bound,source_sha256=e.sha(__file__),
        files=_checksums(dst,{'evaluation_manifest.json'}),full_CDF_CRPS=False,rain_refit=False,operational=False))
    return dict(status='QUANTILE_EVALUATED',tables=len(list(dst.glob('*.csv'))),figures=len(list((dst/'figures').glob('*.png'))))


def metric_dictionary():
    return [dict(metric=m,formula=f,unit=u,direction=d) for m,f,u,d in [
        ('pinball_alpha','mean(max(alpha*(y-q),(alpha-1)*(y-q)))','target native unit','lower'),
        ('mean_pinball','mean pinball over exactly0.1/0.5/0.9','target native unit','lower'),
        ('strict_coverage_alpha','mean(y<Qalpha)','1','diagnostic; zero atom can span alpha'),
        ('weak_coverage_alpha','mean(y<=Qalpha)','1','diagnostic; zero atom can span alpha'),
        ('interval_coverage','mean(Q0.1<=y<=Q0.9); NA if reversed endpoints present','1','coverage diagnostic'),
        ('interval_width','mean(Q0.9-Q0.1); NA if reversed endpoints present','target native unit','interpret jointly with coverage'),
        ('median_Bias','mean(Q0.5-y)','target native unit','positive = forecast higher'),
        ('skill','1-model_loss/baseline_loss; zero denominator NA','1','higher'),
        ('CRPS','NOT_AVAILABLE: complete CDF not identified by three quantiles','target native unit','not computed')]]


def render(dst,cfg):
    # This is a scientific result renderer; do not render real forecast tables locally.
    e.require_kaggle(dst);dst=Path(dst)
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    folder=dst/'figures';folder.mkdir(exist_ok=True);table=pd.read_csv(dst/'quantile_metrics.csv');index=[]
    for target in CHANNELS:
        fig,axes=plt.subplots(2,2,figsize=(12,8),layout='constrained')
        for ax,fold in zip(axes.flat,cfg['outer_years']):
            for arm in ['Q_raw','Q_sorted','Q_offset','Q_selected','P0_prefix','Daily_degenerate']:
                part=table[(table.fold==fold)&(table.target==target)&(table.stratum=='lead')&(table.arm==arm)].copy()
                part['hours']=part.label.astype(int);part=part.sort_values('hours');ax.plot(part.hours,part.mean_pinball,label=arm)
            ax.set(xlabel='Lead (hours)',ylabel='Mean3-alpha pinball ('+UNITS[CHANNELS.index(target)]+')',title=f'Exposed outer{fold}')
        axes.flat[0].legend(fontsize=7,ncol=2)
        fig.suptitle(f'{target}: common-cohort quantile loss\n{VERSION}; ERA5 surface v1; frozen rain / new non-rain heads',fontsize=11)
        name=f'pinball_{target}.png';fig.savefig(folder/name,dpi=300);plt.close(fig)
        index.append(dict(figure='figures/'+name,source='quantile_metrics.csv',source_sha256=e.sha(dst/'quantile_metrics.csv'),DPI=300,
            caption='Exact same origins/reference/units and60leads. Exposed retrospective outer; no test reselection or guaranteed15day skill. Rain curves are frozen controls.'))
    fig,axes=plt.subplots(2,3,figsize=(13,8),layout='constrained');curves=pd.read_csv(dst/'learning_curves.csv')
    for ax,target in zip(axes.flat,q.TARGETS):
        for (fold,alpha,role),part in curves[curves.target==target].groupby(['fold','alpha','role']):
            ax.plot(part.iteration,part.value,label=f'{fold} q{alpha} {role}',alpha=.7)
        ax.set(xlabel='Boosting round',ylabel='Pinball ('+UNITS[CHANNELS.index(target)]+')',title=target)
    handles,labels=axes.flat[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=6,fontsize=6)
    fig.suptitle('All registered quantile learning curves\nTrain/base_tune only; no new rainfall fits; '+VERSION,fontsize=11)
    fig.savefig(folder/'learning_curves.png',dpi=300);plt.close(fig)
    index.append(dict(figure='figures/learning_curves.png',source='learning_curves.csv',source_sha256=e.sha(dst/'learning_curves.csv'),DPI=300,
        caption='Every fitted head/fold, train and early-stopping tune pinball in target units. Prefix fallback has no fabricated curve; missing/failures reported separately.'))
    e.csv(dst/'figure_index.csv',index)
    (dst/'methods_report.md').write_text('''# Seven-target quantile evaluation methods\n\nExact canonical float64 reference, all60leads,18grid; no case dropping/regrid/fill.
Raw non-rain, sorted/support, offset/support and calibration-selected arms are retained.
Rain forecasts, probabilities and decisions are frozen; no new rainfall training or selection.
P0 prefix quantiles and daily-degenerate comparator on exactly the same identities.
No averaging incompatible target units. Pinball, strict/weak coverage, inclusive interval
coverage/width, median point errors by lead/Hprefix/group/origin-month/calendar-season/grid.
Calendar DJF/MAM/JJA/SON are not local climate-season labels. No complete-CDF CRPS fabricated.
Paired non-overlapping calendar-origin30/60day blocks, gap-separated,2000replicates;
all lead/grid/alpha values stay within origin. Save block IDs, seed, multinomial counts
and raw per-alpha/mean-pinball deltas. Nominal95%, unadjusted; exposed periods and
cross-fold/lead/grid dependence prevent confirmatory significance claims. No p-values.
''',encoding='utf-8')
    (dst/'results_report.md').write_text('''# Seven-target quantile results\n\nEXPERIMENTAL. Actual tables retain every non-improvement, crossing/support flag,
NA reason and all frozen controls. New six-variable heads selected only with base_tune
and calibration_selection; no outer reselection. Rain cells are reused frozen outputs,
not newly trained improvements. Use per-target/fold effects and both block sensitivities;
do not equate output availability, coverage or a few nominal CI signs with operational
skill or blanket15day skill. Full CDF CRPS is NOT_AVAILABLE for finite quantiles.
GO technical artifact review only; NO-GO production, rain warnings or agricultural use.
''',encoding='utf-8')

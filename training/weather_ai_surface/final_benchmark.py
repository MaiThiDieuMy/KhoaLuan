"""Final matched point benchmark core: exact support, lineage and paired losses.

Scientific execution is Kaggle-only. Helpers operate on small test fixtures too.
Probability/quantile OOF is a different cohort/task; no pseudo-CRPS or ranking
across those tasks is manufactured. This does not rerun any frozen model fit.
"""
from __future__ import annotations
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import argparse
import shutil
import sys
import platform

import numpy as np
from pipelines.weather import surface_forecast as f

VERSION='final_surface_matched_core_v1'
GROUPS={'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60),'360h':(59,60)}
METRICS=('MAE','RMSE','Bias')


def required_model_names():
    return ['B0','B0_daily','B1','B2_selected','TCN_frozen','RAW_deaccumulated','RAW_processed','MOS_V14']+[
        f'Surface_L{L}_{spatial}' for L in (4,8,28) for spatial in ('own','neighbor')]+[
        f'{base}__C{arm}' for base in ('B2_selected','TCN_ensemble') for arm in (1,2,3)]


def locked_comparisons():
    controls=required_model_names()[8:]
    return [[name,baseline] for name in ['B2_selected','TCN_frozen',*controls] for baseline in ('B1','RAW_deaccumulated','MOS_V14')]


def configuration(role):
    if role not in {'diagnostic_2024','historical_exploratory_2025_2026'}:raise ValueError('Unknown final benchmark role')
    return dict(version=VERSION,status='CORE_PREPARATION_NOT_SEALED_SCIENTIFIC_INPUT',execution_ready=False,
        dataset='era5_surface_6h_v1_20261121',experiment_id='phase7_full20_v1_20261124_'+role,
        role=role,cadence_hours=24,targets=list(f.TARGETS),lead_hours=list(f.LEADS),required_models=required_model_names(),streams=[],
        comparisons=locked_comparisons(),bootstrap=dict(days=[30,60],replicates=2000,seed=20261124),
        plot_models=['B1','RAW_deaccumulated','MOS_V14','B2_selected','TCN_frozen','Surface_L28_neighbor','B2_selected__C1','TCN_ensemble__C1'],
        probability_role='SEPARATE_PREFIX_OOF_2020_2023; no shared ranking with historical final point cohort',operational=False)


def unit_contract():
    return dict(targets=list(f.TARGETS),units=list(f.UNITS),latitude=list(f.LATITUDE),longitude=list(f.LONGITUDE),
        leads=list(f.LEADS),accumulation_hours=6,layout='N,lead,target,latitude-major-grid',reference_dtype='float64')


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(2**20),b''):h.update(block)
    return h.hexdigest()


def origin_axis(hours,*,cadence=24):
    h=np.asarray(hours)
    if h.ndim!=1 or h.dtype.kind not in 'iu' or not len(h) or np.any(np.diff(h.astype(np.int64))<=0):
        raise ValueError('Unique sorted integer UTC origin hours required')
    if cadence not in (6,24) or np.any(h%cadence):raise ValueError('Declared six-hour/00Z origin cycle required')
    return h.astype(np.int64)


def role_axis(hours,role):
    h=origin_axis(hours)
    if role not in {'diagnostic_2024','historical_exploratory_2025_2026'}:raise ValueError('Unknown historical role')
    N=351 if role=='diagnostic_2024' else 531
    start='2024-01-16' if N==351 else '2025-01-16';end='2025-01-01' if N==351 else '2026-07-01'
    start_h=int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp()//3600)
    end_h=int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp()//3600)
    if not np.array_equal(h,np.arange(start_h,end_h,24,dtype=np.int64)) or len(h)!=N:raise ValueError('Frozen historical00Z universe identity mismatch')
    return h


def align_points(native_origins,values,reference,universe_origins,universe_reference):
    """Exact subset join; absent origin stays NaN, no rounding/regrid/filling.

    Reference must match canonical float64 exactly, not merely target names or
    a plausible numeric range. This is an adapter, not a meteorological score.
    """
    native=origin_axis(native_origins);universe=origin_axis(universe_origins)
    p=np.asarray(values);y=np.asarray(reference);canonical=np.asarray(universe_reference)
    if p.shape!=(len(native),60,7,18) or y.shape!=p.shape or canonical.shape!=(len(universe),60,7,18):
        raise ValueError('Exact N x60 x7 x18 point/reference shape required')
    if p.dtype.kind!='f' or y.dtype!=np.dtype('float64') or canonical.dtype!=np.dtype('float64'):
        raise ValueError('Physical floating predictions and exact float64 reference required')
    ix=np.searchsorted(universe,native)
    if np.any(ix>=len(universe)) or not np.array_equal(universe[ix],native):raise ValueError('Native origin outside locked universe')
    if not np.isfinite(y).all() or not np.array_equal(y,canonical[ix]):raise ValueError('Canonical reference identity mismatch')
    if np.isinf(p).any():raise ValueError('Infinite prediction; missing support must use NaN')
    result=np.full(canonical.shape,np.nan,dtype=p.dtype);result[ix]=p
    return result


def common_support(reference,points,*,required_models):
    y=np.asarray(reference)
    if y.ndim!=4 or y.shape[1:]!=(60,7,18) or not np.isfinite(y).all():raise ValueError('Complete canonical reference required')
    if len(required_models)!=len(set(required_models)) or set(required_models)!=set(points) or not required_models:
        raise ValueError('Every locked model required; never silently score a smaller model set')
    masks={}
    for name in required_models:
        p=np.asarray(points[name])
        if p.shape!=y.shape or p.dtype.kind!='f' or np.isinf(p).any():raise ValueError('Point bank shape/type/finite support mismatch')
        masks[name]=np.isfinite(p)
    common=np.logical_and.reduce(list(masks.values()))
    if not common.any():raise ValueError('Empty all-model common cohort; no fallback to pairwise ranking')
    return common,masks


def identity_hash(origins,mask):
    h=origin_axis(origins);m=np.asarray(mask)
    if m.shape!=(len(h),60,7,18) or m.dtype!=np.dtype(bool):raise ValueError('Identity mask shape/type')
    out=hashlib.sha256(h.astype('<i8').tobytes())
    out.update(np.flatnonzero(m).astype('<i8').tobytes())
    return out.hexdigest()


def origin_moments(reference,prediction,mask):
    """Per-origin [count, absolute-error sum, squared-error sum, signed-error sum]."""
    y=np.asarray(reference,dtype=np.float64);p=np.asarray(prediction,dtype=np.float64);m=np.asarray(mask)
    if y.shape!=p.shape or m.shape!=y.shape or m.dtype!=np.dtype(bool) or y.ndim<2:raise ValueError('Exact paired shape/mask required')
    if not np.isfinite(y[m]).all() or not np.isfinite(p[m]).all():raise ValueError('Nonfinite selected cases')
    err=np.where(m,p-y,0).reshape(len(y),-1)
    return np.stack([m.reshape(len(y),-1).sum(axis=1),np.abs(err).sum(axis=1),np.square(err).sum(axis=1),err.sum(axis=1)],axis=1)


def moment_metrics(moments):
    a=np.asarray(moments,dtype=float)
    if a.ndim!=2 or a.shape[1]!=4 or not np.isfinite(a).all() or np.any(a[:,:3]<0):raise ValueError('Invalid sufficient sums')
    count,absolute,squared,signed=a.sum(axis=0)
    if not count:return dict(N=0,MAE=None,RMSE=None,Bias=None,status='NOT_AVAILABLE',reason='empty selected cohort')
    return dict(N=int(count),MAE=float(absolute/count),RMSE=float(np.sqrt(squared/count)),Bias=float(signed/count),
        status='EXPERIMENTAL',reason='')


def calendar_blocks(origins,days,*,cadence=24):
    """Gap-separated non-overlapping UTC calendar blocks for the declared cycle.

    00Z daily origins are NOT treated as six-hour gaps. Missing prediction cases
    have zero counts, not imputed weather. All grid/lead cases stay with origin.
    """
    h=origin_axis(origins,cadence=cadence)
    if type(days) is not int or days<1:raise ValueError('Positive integer block days')
    labels=np.empty(len(h),dtype=np.int64);offset=0;start=int(h[0]//24*24)
    for i,hour in enumerate(h):
        if i and hour-h[i-1]!=cadence:offset=int(labels[i-1])+1;start=int(hour//24*24)
        labels[i]=offset+(hour-start)//(days*24)
    return labels


def paired_bootstrap(origins,model,baseline,*,days,replicates,seed,cadence=24):
    a=np.asarray(model,dtype=np.float64);b=np.asarray(baseline,dtype=np.float64)
    moment_metrics(a);moment_metrics(b)
    if a.shape!=b.shape or a.shape!=(len(origins),4) or not np.array_equal(a[:,0],b[:,0]):raise ValueError('Same per-origin paired case counts required')
    if type(replicates) is not int or replicates<2:raise ValueError('At least two replicates required')
    labels=calendar_blocks(origins,days,cadence=cadence);_,inverse=np.unique(labels,return_inverse=True);K=int(inverse.max()+1)
    observed_a=moment_metrics(a);observed_b=moment_metrics(b)
    effect=np.array([observed_a[k]-observed_b[k] if observed_a[k] is not None and observed_b[k] is not None else np.nan for k in METRICS])
    if K<2:return dict(status='NOT_AVAILABLE',reason='fewer than two blocks',labels=labels,draw_counts=np.empty((0,K),dtype=np.int64),
        deltas=np.empty((0,3)),difference=effect,low=np.full(3,np.nan),high=np.full(3,np.nan),undefined_replicates=replicates)
    weights=np.random.default_rng(seed).multinomial(K,np.full(K,1/K),size=replicates)
    pools=[]
    for data in (a,b):
        sums=np.stack([np.bincount(inverse,weights=data[:,j],minlength=K) for j in range(4)],axis=1)
        total=weights@sums;metrics=np.full((replicates,3),np.nan);valid=total[:,0]>0
        metrics[valid,0]=total[valid,1]/total[valid,0]
        metrics[valid,1]=np.sqrt(total[valid,2]/total[valid,0]);metrics[valid,2]=total[valid,3]/total[valid,0];pools.append(metrics)
    delta=pools[0]-pools[1];valid=np.isfinite(delta).all(axis=1)
    low,high=np.quantile(delta[valid],[.025,.975],axis=0) if valid.any() else (np.full(3,np.nan),np.full(3,np.nan))
    return dict(status='EXPERIMENTAL' if valid.any() else 'NOT_AVAILABLE',reason='' if valid.any() else 'all replicate denominators zero',
        labels=labels,draw_counts=weights,deltas=delta,difference=effect,low=low,high=high,undefined_replicates=int((~valid).sum()))


def _path(root,name):
    if not isinstance(name,str) or '\\' in name or ':' in name or any(x in {'','.','..'} for x in name.split('/')):raise ValueError('Unsafe benchmark path')
    p=(root/name).resolve()
    if not p.is_relative_to(root):raise ValueError('Benchmark path escapes root')
    return p


def generation_binding(record,receipt):
    """Receipt structure/identity gate, not independent proof of historical truth.

    MOS specifically requires generation/replay evidence; weight identity alone
    is rejected. Caller also pins this receipt and upstream acceptance SHA.
    """
    if record.get('kind') not in {'AI','BASELINE','CONTROL','RAW','MOS'} or record.get('model')=='MOS_V14' and record['kind']!='MOS':
        raise ValueError('Declared source kind cannot bypass MOS lineage')
    if record.get('unit_contract_sha256')!=digest(unit_contract()):raise ValueError('Physical unit/grid/interval contract mismatch')
    expected={k:record[k] for k in ['model_version','prediction_sha256','origins_sha256','reference_sha256','unit_contract_sha256']}
    if any(receipt.get(k)!=v for k,v in expected.items()):raise ValueError('Prediction generation receipt identity mismatch')
    if receipt.get('status') not in {'PREDICTIONS_GENERATED_AND_VERIFIED','NORMALIZED_ACCEPTED_PREDICTIONS_VERIFIED'} or not f.valid_hash(receipt.get('source_snapshot_sha256')):
        raise ValueError('Verified source/generation receipt required')
    if receipt['status']=='NORMALIZED_ACCEPTED_PREDICTIONS_VERIFIED' and not all(f.valid_hash(receipt.get(k)) for k in ['upstream_manifest_sha256','upstream_import_receipt_sha256','source_plan_sha256']):
        raise ValueError('Normalized stream requires accepted upstream lineage')
    if record['kind']=='MOS' and (receipt.get('method')!='PINNED_RELEASE_REPLAY' or not f.valid_hash(receipt.get('release_manifest_sha256')) or not f.valid_hash(receipt.get('replay_fixture_sha256'))):
        raise ValueError('MOS requires pinned-release replay/fixture receipt, not matching weights alone')
    if record['kind']=='MOS' and receipt['release_manifest_sha256']!=record.get('release_manifest_sha256'):
        raise ValueError('MOS release manifest binding mismatch')
    if receipt.get('available_at_contract')!='NOT_AVAILABLE_RETROSPECTIVE':
        raise ValueError('Current benchmark is retrospective, not operational replay')
    return True


def preflight(root):
    """Metadata/hash/header checks only. Does not score or load weather values."""
    root=Path(root).resolve();cfg=json.loads((root/'benchmark_config.json').read_text(encoding='utf-8'))
    if cfg.get('version')!=VERSION or cfg.get('cadence_hours')!=24 or cfg.get('targets')!=list(f.TARGETS) or cfg.get('lead_hours')!=list(f.LEADS):
        raise ValueError('Locked 00Z/60lead/seven-target config required')
    required=cfg['required_models']
    if not required or len(required)!=len(set(required)):raise ValueError('Required model set invalid')
    records=cfg['streams'];missing=[];seen=set();bound=[]
    for key in ['canonical_reference','canonical_origins']:
        record=cfg.get(key)
        if record is None:missing.append(dict(model='canonical',item=key,path=None));continue
        path=_path(root,record['path'])
        if not path.is_file():missing.append(dict(model='canonical',item=key,path=str(path)));continue
        if sha(path)!=record['sha256']:raise ValueError('Changed canonical benchmark binding')
        array=np.load(path,mmap_mode='r',allow_pickle=False)
        try:
            if key=='canonical_origins':origin_axis(array)
            elif array.ndim!=4 or array.shape[1:]!=(60,7,18) or array.dtype!=np.dtype('float64'):raise ValueError('Canonical reference header mismatch')
        finally:array._mmap.close()
        bound.append(dict(model='canonical',item=key,path=str(path),sha256=record['sha256'],bytes=path.stat().st_size))
    for record in records:
        name=record['model']
        if name not in required or name in seen:raise ValueError('Unexpected/duplicate model stream')
        seen.add(name)
        for key in ['prediction','origins','reference','generation_receipt','acceptance_receipt']:
            p=_path(root,record[key]['path'])
            if not p.is_file():missing.append(dict(model=name,item=key,path=str(p)));continue
            if not f.valid_hash(record[key]['sha256']) or sha(p)!=record[key]['sha256']:raise ValueError('Changed pinned benchmark input: '+name+'/'+key)
            bound.append(dict(model=name,item=key,path=str(p),sha256=record[key]['sha256'],bytes=p.stat().st_size))
        if all(_path(root,record[k]['path']).is_file() for k in ['prediction','origins','reference','generation_receipt','acceptance_receipt']):
            a=json.loads(_path(root,record['acceptance_receipt']['path']).read_text(encoding='utf-8'))
            if a.get('status')!='BENCHMARK_STREAM_ACCEPTED' or a.get('model_version')!=record['model_version'] or a.get('generation_receipt_sha256')!=record['generation_receipt']['sha256']:
                raise ValueError('Trusted stream acceptance binding mismatch')
            generation_binding(dict(record,prediction_sha256=record['prediction']['sha256'],origins_sha256=record['origins']['sha256'],reference_sha256=record['reference']['sha256']),
                json.loads(_path(root,record['generation_receipt']['path']).read_text(encoding='utf-8')))
            shapes={}
            for key in ['prediction','reference','origins']:
                ar=np.load(_path(root,record[key]['path']),mmap_mode='r',allow_pickle=False)
                try:
                    shapes[key]=ar.shape
                    if key=='origins':origin_axis(ar)
                    elif ar.dtype.kind!='f' or key=='reference' and ar.dtype!=np.dtype('float64'):raise ValueError('Wrong benchmark array dtype')
                finally:ar._mmap.close()
            if shapes['prediction']!=shapes['reference'] or shapes['prediction']!=(shapes['origins'][0],60,7,18):raise ValueError('Stream shape mismatch')
    for name in sorted(set(required)-seen):missing.append(dict(model=name,item='stream_registration',path=None))
    return dict(status='BLOCKED_MISSING_REQUIRED_STREAMS' if missing else 'READY_FOR_KAGGLE_NUMERIC_ALIGNMENT',missing=missing,bound_files=bound,
        required_models=required,scientific_execution=False,provider_calls=0,operational=False)


def require_kaggle():
    if not Path('/kaggle/working').is_dir() or not os.environ.get('KAGGLE_KERNEL_RUN_TYPE'):
        raise RuntimeError('Full real forecast alignment/evaluation only on Kaggle')


def evaluate_point_arrays(origins,reference,points,*,required_models,comparisons,days=(30,60),replicates=2000,seed=20261124):
    """Numerical evaluator; caller scientific entry guards before loading data.

    Only small explicitly synthetic fixtures may call this helper locally.
    No per-test model selection; fixed comparison list and all non-improvements.
    """
    hours=origin_axis(origins);mask,masks=common_support(reference,points,required_models=required_models)
    metrics=[];coverage=[];raw={};ci=[];rain=[];physical=[];intensity=[];identity=identity_hash(hours,mask)
    months=np.array([datetime.fromtimestamp(int(h)*3600,timezone.utc).strftime('%Y-%m') for h in hours])
    seasons=np.array([('DJF' if int(m[-2:]) in (12,1,2) else 'MAM' if int(m[-2:]) in (3,4,5) else 'JJA' if int(m[-2:]) in (6,7,8) else 'SON') for m in months])
    for name in required_models:
        coverage.append(dict(model=name,native_cases=int(masks[name].sum()),common_cases=int(mask.sum()),universe_cases=int(mask.size),
            native_cohort_sha256=identity_hash(hours,masks[name]),common_cohort_sha256=identity,cycle='00Z',independent_sample_count=None))
        for scope,support in [('native',masks[name]),('common',mask)]:
            for flag,c,invalid in [('negative_tp',4,points[name][:,:,4]<0),('negative_SSR',5,points[name][:,:,5]<0),
                ('Td_above_T',1,points[name][:,:,1]>points[name][:,:,0])]:
                selected=support[:,:,c] if c!=1 else support[:,:,1]&support[:,:,0]
                denominator=int(selected.sum())
                physical.append(dict(model=name,scope=scope,flag=flag,flagged=int((selected&invalid).sum()),denominator=denominator,
                    rate=float((selected&invalid).sum()/denominator) if denominator else None,values_changed=False))
        for ci_,target in enumerate(f.TARGETS):
            for group,(lo,hi) in GROUPS.items():
                mom=origin_moments(reference[:,lo:hi,ci_],points[name][:,lo:hi,ci_],mask[:,lo:hi,ci_])
                metrics.append(dict(model=name,target=target,axis='lead_group',group=group,unit=f.UNITS[ci_],interval_hours=0 if ci_<4 else 6,**moment_metrics(mom)))
            for H in (1,4,12,28,60):
                metrics.append(dict(model=name,target=target,axis='horizon',group=str(H),unit=f.UNITS[ci_],interval_hours=0 if ci_<4 else 6,
                    **moment_metrics(origin_moments(reference[:,:H,ci_],points[name][:,:H,ci_],mask[:,:H,ci_]))))
            for axis,value,selector in [('lead',str(lead),np.s_[:,i:i+1,ci_]) for i,lead in enumerate(f.LEADS)]+[
                ('grid',str(grid),np.s_[:,:,ci_,grid:grid+1]) for grid in range(18)]+[
                ('origin_month',m,np.s_[months==m,:,ci_]) for m in np.unique(months)]+[
                ('origin_year',year,np.s_[np.array([m[:4] for m in months])==year,:,ci_]) for year in np.unique([m[:4] for m in months])]+[
                ('calendar_season',s,np.s_[seasons==s,:,ci_]) for s in np.unique(seasons)]:
                metrics.append(dict(model=name,target=target,axis=axis,group=value,unit=f.UNITS[ci_],interval_hours=0 if ci_<4 else 6,
                    **moment_metrics(origin_moments(reference[selector],points[name][selector],mask[selector]))))
        for group,(lo,hi) in GROUPS.items():
            valid=mask[:,lo:hi,4];y=reference[:,lo:hi,4][valid];p=points[name][:,lo:hi,4][valid]
            for lower,upper,label in [(0,.1,'[0,.1)'),(.1,1,'[.1,1)'),(1,5,'[1,5)'),(5,10,'[5,10)'),(10,np.inf,'>=10')]:
                selected=(y>=lower)&(y<upper)
                values=moment_metrics(origin_moments(y[None],p[None],selected[None]))
                intensity.append(dict(model=name,group=group,observed_bin=label,unit='mm/6h',**values))
            for threshold in (.1,1,5,10):
                event=y>=threshold;decision=p>=threshold
                h=int((event&decision).sum());m=int((event&~decision).sum());a=int((~event&decision).sum());c=int((~event&~decision).sum())
                N=h+m+a+c;random=(h+m)*(h+a)/N if N else 0
                row=dict(model=name,group=group,threshold_mm_6h=threshold,N=N,hits=h,misses=m,false_alarms=a,correct_negatives=c)
                for metric,num,den in [('POD',h,h+m),('FAR',a,h+a),('CSI',h,h+m+a),('ETS',h-random,h+m+a-random)]:
                    row[metric]=num/den if den else None;row[metric+'_denominator']=den
                    row[metric+'_status']='EXPERIMENTAL' if den else 'NOT_AVAILABLE';row[metric+'_reason']='' if den else 'zero denominator'
                rain.append(row)
    for model,baseline in comparisons:
        if model not in points or baseline not in points or model==baseline:raise ValueError('Invalid locked model/baseline comparison')
        for ci_,target in enumerate(f.TARGETS):
            for group,(lo,hi) in GROUPS.items():
                sl=np.s_[:,lo:hi,ci_]
                a=origin_moments(reference[sl],points[model][sl],mask[sl]);b=origin_moments(reference[sl],points[baseline][sl],mask[sl])
                for block in days:
                    key=f'{model}|{baseline}|{target}|{group}|{block}'
                    key_seed=(seed+int(hashlib.sha256(key.encode()).hexdigest()[:16],16))%(2**31)
                    result=paired_bootstrap(hours,a,b,days=block,replicates=replicates,seed=key_seed)
                    raw[key]=dict(**result,seed=key_seed,model_moments=a,baseline_moments=b)
                    for j,metric in enumerate(METRICS):
                        ci.append(dict(model=model,baseline=baseline,target=target,group=group,metric=metric,unit=f.UNITS[ci_],block_days=block,
                            difference=float(result['difference'][j]),low=float(result['low'][j]) if np.isfinite(result['low'][j]) else None,
                            high=float(result['high'][j]) if np.isfinite(result['high'][j]) else None,undefined_replicates=result['undefined_replicates'],
                            status=result['status'],reason=result['reason'],seed=key_seed,adjustment='NONE; nominal exploratory, dependent cells',cohort_sha256=identity))
    return dict(metrics=metrics,rain=rain,physical=physical,intensity=intensity,coverage=coverage,uncertainty=ci,raw_bootstrap=raw,mask=mask,native_masks=masks,origins=hours,cohort_sha256=identity)


def scientific_gate(root):
    # Guard BEFORE opening config or tensors; no hidden local bypass in worker.
    require_kaggle()
    result=preflight(root)
    if result['missing']:raise RuntimeError('Missing required streams/receipts; no partial final benchmark')
    return result


def native_hours(path,record):
    """Read only a small origin identity vector, never infer it from filenames."""
    if record['format']=='npy':
        h=np.load(path,allow_pickle=False)
    elif record['format']=='parquet':
        import pandas as pd
        h=pd.read_parquet(path,columns=[record['column']])[record['column']].to_numpy()
    else:raise ValueError('Unsupported explicit native origin format')
    return origin_axis(h,cadence=6)


def normalize_native(hours,prediction,reference,universe,canonical):
    """Preserve source bytes in a native dtype; subset only, never score or fill.

    Four-cycle source arrays may have grid shape6x3 or flattened18. Canonical
    target order and exact coordinate contract are bound by the source plan.
    Output stores only source origins present in the locked00Z universe, so an
    absent RAW issue is not fabricated as a forecast. Common alignment is later.
    """
    h=origin_axis(hours,cadence=6);u=origin_axis(universe)
    p=np.asarray(prediction);y=np.asarray(reference)
    if p.shape==(len(h),60,7,6,3):p=p.reshape(len(h),60,7,18)
    if y.shape==(len(h),60,7,6,3):y=y.reshape(len(h),60,7,18)
    if p.shape!=(len(h),60,7,18) or y.shape!=p.shape:raise ValueError('Native prediction/reference shape mismatch')
    keep=(h%24==0)&np.isin(h,u);selected=h[keep]
    if not len(selected):raise ValueError('No native00Z origin in locked universe')
    # Reuse exact reference/unit/shape checks, but do not retain a synthetic full
    # universe bank in this stage. Source gaps remain absent native origins.
    align_points(selected,p[keep],y[keep],u,canonical)
    return selected,p[keep].copy(),y[keep].copy()


def _native_acceptance(stream,receipt,manifest_path,generation=None):
    """Typed MOS acceptance preserves the distinction from local native reload."""
    if receipt.get('status')=='RESULTS_IMPORTED_AND_VERIFIED':return
    if receipt.get('status')=='RESULTS_IMPORTED_STRUCTURAL_AND_SMALL_FIXTURE_VERIFIED':
        if stream.get('kind')!='AI' or stream.get('model') not in required_model_names()[8:14] or not stream.get('external_reference'):
            raise ValueError('Typed surface receipt is restricted to controlled surface streams with external reference')
        if receipt.get('imported') is not True or receipt.get('trusted_architecture_only') is not True or receipt.get('operational_approval') is not False or receipt.get('full_metric_recomputation') is not False or receipt.get('fixture_values',0)<=0 or receipt.get('source_manifest_sha256')!=sha(manifest_path):
            raise ValueError('Typed surface acceptance source/fixture/claim mismatch')
        if receipt.get('cohorts')!={'validation':1404,'test':2124}:raise ValueError('Typed surface acceptance cohort mismatch')
        return
    accepted='RESULTS_IMPORTED_MOS_REPLAY_STRUCTURALLY_VERIFIED_NATIVE_RELOAD_KAGGLE_ONLY'
    if receipt.get('status')!=accepted or stream.get('kind')!='MOS' or stream.get('model')!='MOS_V14':raise ValueError('Native upstream archive not accepted')
    native=receipt.get('native_runtime',{})
    if receipt.get('cleanup')!='PASS' or receipt.get('production_guard')!='PASS' or receipt.get('imported') is not True or receipt.get('model_inference') is not False or receipt.get('operational_approval') is not False or receipt.get('historical_prediction_lineage_repaired') is not False or receipt.get('deployed_production_code_verified') is not False:
        raise ValueError('MOS typed acceptance guard/claim mismatch')
    if receipt.get('source_manifest_sha256')!=sha(manifest_path) or receipt.get('model_version')!=stream['model_version'] or native.get('sklearn_version')!='1.6.1' or native.get('independent_local_model_reload') is not False or native.get('runtime_evidence')!='KAGGLE_SAVED_RECORD_CHECKED_NOT_LOCAL_NATIVE_REPLAY':
        raise ValueError('MOS typed acceptance source/runtime binding mismatch')
    if generation is None or any(receipt.get(key)!=generation.get(key) for key in ['input_manifest_sha256','release_manifest_sha256','source_snapshot_sha256']) or not f.valid_hash(receipt.get('input_manifest_sha256')) or receipt.get('fixture_values_compared',0)<=0:
        raise ValueError('MOS typed acceptance requires verified input/fixture/generation bindings')


def mos_native_stream(root,accepted_folder,role,*,expected_import_receipt_sha256):
    """Pin an actually accepted NEW replay; never manufacture a generation receipt.

    Does not write a complete plan or normalize/score predictions. Existing
    accepted source plans stay immutable; the returned record can enter a NEW
    plan only after the other required streams are available.
    """
    root=Path(root).resolve();folder=Path(accepted_folder).resolve()
    if role not in {'diagnostic_2024','historical_exploratory_2025_2026'} or not folder.is_relative_to(root/'reports/weather_ai/mos_replay_runs'):
        raise ValueError('Accepted MOS research run/role path required')
    path=folder/'import_receipt.json'
    if not f.valid_hash(expected_import_receipt_sha256) or sha(path)!=expected_import_receipt_sha256:raise ValueError('Pinned trusted MOS import receipt required')
    receipt=json.loads(path.read_text());manifest_path=folder/'experiment_manifest.json';manifest=json.loads(manifest_path.read_text())
    generation_path=folder/role/'generation_receipt.json';generation=json.loads(generation_path.read_text())
    def descriptor(path,*,member=None,format=None):
        if not path.resolve().is_relative_to(folder) or path.is_symlink():raise ValueError('MOS member escaped accepted run')
        value=dict(path=path.relative_to(root).as_posix(),sha256=sha(path))
        if member is not None:
            if manifest['files'].get(member)!=value['sha256']:raise ValueError('MOS member not pinned to accepted original manifest')
            value['manifest_member']=member
        if format:value['format']=format
        return value
    stream=dict(model='MOS_V14',model_version=receipt['model_version'],kind='MOS',release_manifest_sha256=receipt['release_manifest_sha256'],
        prediction=descriptor(folder/role/'prediction.npy',member=role+'/prediction.npy'),
        reference=descriptor(folder/role/'reference.npy',member=role+'/reference.npy'),
        origins=descriptor(folder/role/'origins.npy',member=role+'/origins.npy',format='npy'),
        upstream_manifest=descriptor(manifest_path),upstream_import_receipt=descriptor(path),
        upstream_generation_receipt=descriptor(generation_path,member=role+'/generation_receipt.json'),
        source_claim='NEW configured-weight/current-repository-adapter replay; external deployed code and historical generation NOT_AVAILABLE')
    _native_acceptance(stream,receipt,manifest_path,generation)
    hours=np.load(folder/role/'origins.npy',allow_pickle=False);role_axis(hours,role)
    if receipt.get('cohorts',{}).get(role)!=len(hours):raise ValueError('MOS accepted role count differs from origin axis')
    generation_binding(dict(stream,prediction_sha256=stream['prediction']['sha256'],reference_sha256=stream['reference']['sha256'],
        origins_sha256=stream['origins']['sha256'],unit_contract_sha256=digest(unit_contract())),generation)
    return stream


def upstream_proof_fields(stream):
    fields=['upstream_manifest','upstream_import_receipt']
    if stream['kind']=='MOS':fields.append('upstream_generation_receipt')
    if stream.get('external_reference'):
        fields+=['reference_manifest','reference_import_receipt','surface_cohort_bindings']
    return fields


def upstream_proof_name(key,field):
    return key+'.'+field+('.csv' if field=='surface_cohort_bindings' else '.json')


def canonical_authority(root,plan):
    """Exact identity QC, not forecast scoring; optional for legacy tiny fixtures."""
    authority=plan.get('canonical_authority')
    if authority is None:return
    root=Path(root)
    for key in ['reference','origins','upstream_manifest','upstream_import_receipt']:
        record=authority[key]
        if sha(_path(root,record['path']))!=record['sha256']:raise ValueError('Canonical authority hash mismatch')
    manifest=json.loads(_path(root,authority['upstream_manifest']['path']).read_text())
    receipt=json.loads(_path(root,authority['upstream_import_receipt']['path']).read_text())
    if receipt.get('status')!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Canonical reference authority not accepted')
    for key in ['reference','origins']:
        entry=manifest['files'][authority[key]['manifest_member']]
        if (entry['sha256'] if isinstance(entry,dict) else entry)!=authority[key]['sha256']:raise ValueError('Canonical authority manifest member mismatch')
    h=native_hours(_path(root,plan['canonical_origins']['path']),plan['canonical_origins'])
    ah=native_hours(_path(root,authority['origins']['path']),authority['origins'])
    ref=np.load(_path(root,authority['reference']['path']),mmap_mode='r',allow_pickle=False)
    canonical=np.load(_path(root,plan['canonical_reference']['path']),mmap_mode='r',allow_pickle=False)
    try:
        ix=np.searchsorted(ah,h)
        if np.any(ix>=len(ah)) or not np.array_equal(ah[ix],h) or ref.dtype!=np.float64 or not np.array_equal(ref[ix],canonical):
            raise ValueError('Canonical view differs from accepted external reference authority')
    finally:ref._mmap.close();canonical._mmap.close()


def source_plan_preflight(root,plan):
    """No numerical forecast evaluation; pinned paths/archives/receipts only."""
    root=Path(root).resolve()
    if plan.get('version')!='final_benchmark_native_sources_v1' or plan.get('unit_contract_sha256')!=digest(unit_contract()):raise ValueError('Native source contract mismatch')
    role=plan['role'];cfg=configuration(role);missing=[];known=set()
    for key in ['canonical_reference','canonical_origins']:
        if key not in plan:missing.append(dict(model='canonical',item=key));continue
        record=plan[key];p=_path(root,record['path'])
        if not p.is_file():missing.append(dict(model='canonical',item=key));continue
        if sha(p)!=record['sha256']:raise ValueError('Canonical source plan hash mismatch')
    if not missing:canonical_authority(root,plan)
    for stream in plan['streams']:
        if stream['model'] not in cfg['required_models'] or stream['model'] in known:raise ValueError('Unexpected/duplicate native source')
        known.add(stream['model'])
        keys=['prediction','reference','origins']+upstream_proof_fields(stream)
        found={}
        for key in keys:
            if key not in stream:missing.append(dict(model=stream['model'],item=key));continue
            record=stream[key];p=_path(root,record['path'])
            if not p.is_file():missing.append(dict(model=stream['model'],item=key));continue
            if not f.valid_hash(record['sha256']) or sha(p)!=record['sha256']:raise ValueError('Changed pinned native source')
            found[key]=p
        if set(keys)!=set(found):continue
        manifest=json.loads(found['upstream_manifest'].read_text(encoding='utf-8'));receipt=json.loads(found['upstream_import_receipt'].read_text(encoding='utf-8'))
        generation=json.loads(found['upstream_generation_receipt'].read_text(encoding='utf-8')) if 'upstream_generation_receipt' in found else None
        _native_acceptance(stream,receipt,found['upstream_manifest'],generation)
        reference_manifest=manifest
        if stream.get('external_reference'):
            if receipt.get('status')!='RESULTS_IMPORTED_STRUCTURAL_AND_SMALL_FIXTURE_VERIFIED':raise ValueError('External reference only supported for typed surface result')
            reference_manifest=json.loads(found['reference_manifest'].read_text())
            reference_receipt=json.loads(found['reference_import_receipt'].read_text())
            if reference_receipt.get('status')!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Surface external reference not accepted')
            import csv
            binding=stream['surface_cohort_bindings']
            if manifest['files'].get(binding['manifest_member'])!=binding['sha256']:raise ValueError('Surface cohort table not bound to original result')
            with found['surface_cohort_bindings'].open(newline='',encoding='utf-8') as src:
                rows=[r for r in csv.DictReader(src) if r['split']==stream['native_split']]
            native_origin_hash=hashlib.sha256(native_hours(found['origins'],stream['origins']).astype('<i8').tobytes()).hexdigest()
            if len(rows)!=1 or rows[0]['reference_sha256']!=stream['reference']['sha256'] or rows[0]['origin_hours_sha256']!=native_origin_hash or int(rows[0]['origins'])!=receipt['cohorts'][stream['native_split']]:
                raise ValueError('Surface declared reference/origin binding mismatch')
        for key in ['prediction','reference','origins']:
            entry=(reference_manifest if key=='reference' else manifest)['files'][stream[key]['manifest_member']]
            expected=entry['sha256'] if isinstance(entry,dict) else entry
            if expected!=stream[key]['sha256']:raise ValueError('Native member not bound to accepted manifest')
        if stream['model']=='MOS_V14' or stream['kind']=='MOS':
            record=dict(stream,prediction_sha256=stream['prediction']['sha256'],origins_sha256=stream['origins']['sha256'],reference_sha256=stream['reference']['sha256'],unit_contract_sha256=plan['unit_contract_sha256'])
            generation_binding(record,json.loads(found['upstream_generation_receipt'].read_text(encoding='utf-8')))
    for name in cfg['required_models']:
        if name not in known:missing.append(dict(model=name,item='accepted_native_stream'))
    return dict(status='BLOCKED_MISSING_ACCEPTED_NATIVE_SOURCES' if missing else 'READY_FOR_KAGGLE_NORMALIZATION',missing=missing,
        source_streams=len(known),required_streams=len(cfg['required_models']),provider_calls=0,scientific_evaluation=False)


def stage_sources(root,plan_path,output,*,expected_plan_sha256):
    """Kaggle-only no-score normalization; all required sources or fail closed.

    Generated receipts describe a performed subset transform of an accepted
    archive. MOS replay proof must already exist; this stage cannot issue it.
    Input/source/role hashes are preserved, not laundered into an expert approval.
    """
    require_kaggle();root=Path(root).resolve();plan_path=Path(plan_path).resolve();out=Path(output).resolve()
    if not f.valid_hash(expected_plan_sha256) or sha(plan_path)!=expected_plan_sha256:raise ValueError('Pinned native source plan SHA required')
    plan=json.loads(plan_path.read_text(encoding='utf-8'));gate=source_plan_preflight(root,plan)
    if gate['missing']:raise ValueError('Missing required native sources; cannot seal final benchmark input')
    if out.is_relative_to(root) or root.is_relative_to(out):raise ValueError('Normalization output must be separate from native input')
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Normalization not accepted until sealed manifest\n')
    opened=[]
    try:
        canonical=np.load(_path(root,plan['canonical_reference']['path']),mmap_mode='r',allow_pickle=False);opened.append(canonical)
        h=native_hours(_path(root,plan['canonical_origins']['path']),plan['canonical_origins']);role_axis(h,plan['role'])
        np.save(out/'canonical_reference.npy',canonical,allow_pickle=False);np.save(out/'canonical_origins.npy',h,allow_pickle=False)
        item=lambda path:dict(path=path,sha256=sha(out/path))
        cfg=configuration(plan['role']);cfg.update(canonical_reference=item('canonical_reference.npy'),canonical_origins=item('canonical_origins.npy'))
        receipts=out/'upstream';receipts.mkdir()
        for stream in plan['streams']:
            name=stream['model'];key=hashlib.sha256(name.encode()).hexdigest();folder=out/'streams'/key;folder.mkdir(parents=True)
            native=native_hours(_path(root,stream['origins']['path']),stream['origins'])
            p=np.load(_path(root,stream['prediction']['path']),mmap_mode='r',allow_pickle=False);y=np.load(_path(root,stream['reference']['path']),mmap_mode='r',allow_pickle=False);opened.extend([p,y])
            hh,pp,yy=normalize_native(native,p,y,h,canonical)
            for filename,values in [('origins.npy',hh),('prediction.npy',pp),('reference.npy',yy)]:np.save(folder/filename,values,allow_pickle=False)
            rec=dict(model=name,model_version=stream['model_version'],kind=stream['kind'],unit_contract_sha256=plan['unit_contract_sha256'],
                **{k:item('streams/'+key+'/'+k+'.npy') for k in ['origins','prediction','reference']})
            original={k:stream[k]['sha256'] for k in ['prediction','origins','reference','upstream_manifest','upstream_import_receipt']}
            for field in upstream_proof_fields(stream):
                dest=receipts/upstream_proof_name(key,field);shutil.copyfile(_path(root,stream[field]['path']),dest)
            generation=dict(status='NORMALIZED_ACCEPTED_PREDICTIONS_VERIFIED',method='ACCEPTED_NATIVE_EXACT00Z_SUBSET',
                model_version=stream['model_version'],prediction_sha256=rec['prediction']['sha256'],origins_sha256=rec['origins']['sha256'],reference_sha256=rec['reference']['sha256'],
                source_snapshot_sha256=sha(__file__),source_plan_sha256=expected_plan_sha256,unit_contract_sha256=plan['unit_contract_sha256'],
                upstream_manifest_sha256=original['upstream_manifest'],upstream_import_receipt_sha256=original['upstream_import_receipt'],
                native_bindings=original,available_at_contract='NOT_AVAILABLE_RETROSPECTIVE',new_model_generation=False)
            if stream.get('external_reference'):
                generation['external_reference_bindings']={k:stream[k]['sha256'] for k in ['reference_manifest','reference_import_receipt','surface_cohort_bindings']}
            if stream['kind']=='MOS':
                upstream=json.loads(_path(root,stream['upstream_generation_receipt']['path']).read_text())
                generation.update(method='PINNED_RELEASE_REPLAY',release_manifest_sha256=upstream['release_manifest_sha256'],replay_fixture_sha256=upstream['replay_fixture_sha256'],
                    upstream_generation_receipt_sha256=stream['upstream_generation_receipt']['sha256'])
                rec['release_manifest_sha256']=upstream['release_manifest_sha256']
            gen_path=folder/'generation.json';gen_path.write_text(json.dumps(generation,indent=2),encoding='utf-8');rec['generation_receipt']=item('streams/'+key+'/generation.json')
            acceptance=dict(status='BENCHMARK_STREAM_ACCEPTED',method='DETERMINISTIC_NORMALIZATION_OF_PINNED_ACCEPTED_ARCHIVE',
                model_version=stream['model_version'],generation_receipt_sha256=rec['generation_receipt']['sha256'],source_plan_sha256=expected_plan_sha256,
                upstream_import_receipt_sha256=original['upstream_import_receipt'],scope='Structural transform acceptance only; no expert, model-selection or operational approval')
            (folder/'acceptance.json').write_text(json.dumps(acceptance,indent=2),encoding='utf-8');rec['acceptance_receipt']=item('streams/'+key+'/acceptance.json');cfg['streams'].append(rec)
        cfg.update(execution_ready=True,status='NORMALIZED_ALL_SOURCES_PENDING_KAGGLE_RESOURCE_AND_SCIENTIFIC_GATE',source_plan_sha256=expected_plan_sha256)
        shutil.copyfile(plan_path,out/'native_source_plan.json')
        (out/'benchmark_config.json').write_text(json.dumps(cfg,indent=2),encoding='utf-8')
        preflight(out)
        (out/'RUN_INCOMPLETE').unlink()
        manifest=dict(status='NORMALIZED_INPUT_NOT_A_BENCHMARK_RESULT',source_plan_sha256=expected_plan_sha256,adapter_sha256=sha(__file__),
            files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()})
        (out/'normalized_input_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        return dict(status=manifest['status'],streams=len(cfg['streams']),config_sha256=sha(out/'benchmark_config.json'))
    except BaseException as exc:
        (out/'failed_run.json').write_text(json.dumps(dict(status='FAILED_NORMALIZATION',type=type(exc).__name__)),encoding='utf-8');raise
    finally:
        for array in opened:array._mmap.close()


def render_tables(directory):
    """Reproducible scientific renderer; invoked by Kaggle worker only."""
    require_kaggle()
    import pandas as pd
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    folder=Path(directory);cfg=json.loads((folder/'benchmark_config.json').read_text())
    metrics=pd.read_csv(folder/'metrics.csv');rain=pd.read_csv(folder/'rain_events.csv');coverage=pd.read_csv(folder/'coverage.csv')
    models=cfg['plot_models'];palette={n:plt.get_cmap('tab10')(i%10) for i,n in enumerate(models)}
    figures=folder/'figures';figures.mkdir(exist_ok=False);index=[]
    def save(fig,name,source,caption):
        fig.savefig(figures/name,dpi=300);plt.close(fig)
        index.append(dict(figure='figures/'+name,source=source,source_sha256=sha(folder/source),DPI=300,
            role=cfg['role'],dataset=cfg['dataset'],experiment_id=cfg['experiment_id'],model_versions=';'.join(n+'='+next(s['model_version'] for s in cfg['streams'] if s['model']==n) for n in models),caption=caption))
    fig,axes=plt.subplots(4,2,figsize=(13,15));axes=axes.ravel()
    for j,target in enumerate(f.TARGETS):
        ax=axes[j]
        for model in models:
            rows=metrics[(metrics.model==model)&(metrics.target==target)&(metrics.axis=='lead')].sort_values('group',key=lambda z:z.astype(int))
            ax.plot(rows['group'].astype(int),rows.MAE,label=model,color=palette[model])
        ax.set(title=target,xlabel='Lead (hours)',ylabel='MAE ('+f.UNITS[j]+')');ax.grid(alpha=.2)
    axes[-1].axis('off');handles,labels=axes[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='lower center',ncol=3,fontsize=9)
    fig.suptitle('Final point component; same all-model 00Z cohort\n'+cfg['role']+' | ERA5 surface v1; retrospective/exploratory',fontsize=12)
    fig.subplots_adjust(top=.92,bottom=.1,hspace=.45,wspace=.28)
    save(fig,'01_lead_MAE.png','metrics.csv','Predeclared display models only; every model remains in CSV. Each target retains its own units; no cross-unit ranking.')
    fig,axes=plt.subplots(2,2,figsize=(12,8))
    for ax,q in zip(axes.ravel(),(.1,1,5,10)):
        for model in models:
            rows=rain[(rain.model==model)&(rain.threshold_mm_6h==q)].set_index('group').reindex(list(GROUPS)[:4])
            ax.plot(np.arange(4),rows.CSI,marker='o',label=model,color=palette[model])
        ax.set(title=f'Rain >= {q:g} mm /6h',ylabel='CSI (1)',xlabel='Lead group',xticks=np.arange(4),xticklabels=list(GROUPS)[:4]);ax.grid(alpha=.2)
    handles,labels=axes[0,0].get_legend_handles_labels();fig.legend(handles,labels,loc='lower center',ncol=3,fontsize=9)
    fig.suptitle('Point-threshold decisions; common cohort | '+cfg['role']+'\nERA5 surface v1; no probability/operational warning claim',fontsize=11)
    fig.subplots_adjust(top=.86,bottom=.17,hspace=.45,wspace=.25)
    save(fig,'02_rain_CSI.png','rain_events.csv','All H/M/F/C and zero-denominator NA reasons remain in source CSV. Correlated cases are not independent storms.')
    fig,ax=plt.subplots(figsize=(12,max(6,len(coverage)*.32)))
    pos=np.arange(len(coverage));ax.barh(pos-.16,coverage.native_cases,height=.3,label='Native finite support');ax.barh(pos+.16,coverage.common_cases,height=.3,label='All-model common support')
    ax.set(yticks=pos,yticklabels=coverage.model,xlabel='Origin x lead x target x grid cases (count)',ylabel='Locked model stream')
    ax.legend(loc='lower right');ax.set_title('Coverage, not independent sample counts | '+cfg['role']+'\nERA5 surface v1; all60leads /7targets /18grid',fontsize=11)
    fig.tight_layout();save(fig,'03_coverage.png','coverage.csv','Native and common coverage separate. Missing source support is not filled and models are not silently omitted.')
    pd.DataFrame(index).to_csv(folder/'figure_index.csv',index=False)
    return index


def resource_budget(origins,model_count,comparison_count,*,replicates=2000,days=(30,60)):
    h=origin_axis(origins);N=len(h)
    aligned=N*60*7*18*8*model_count
    raw=sum(comparison_count*7*len(GROUPS)*(replicates*(len(np.unique(calendar_blocks(h,d)))*8+3*8)+2*N*4*8) for d in days)
    # Numerical output estimate plus 256MiB table/figure/source allowance.
    output=aligned+N*60*7*18*9+raw+256*1024**2
    return dict(aligned_float64_upper_bound_bytes=aligned,raw_bootstrap_uncompressed_bytes=raw,estimated_output_bytes=output,
        required_free_disk_bytes=2*output+2*1024**3,minimum_available_ram_bytes=8*1024**3,
        formula='aligned banks + ref/mask + all raw weights/deltas/moments +256MiB metadata; double outputs for export +2GiB safety',
        actual_runtime=None,actual_peak=None,status='PROPOSED_BYTE_ARITHMETIC_NOT_MEASUREMENT')


def run(root,output,*,expected_config_sha256):
    """Kaggle-only point component; complete model set or fail closed.

    Probability OOF and trusted final result importer remain separate gates.
    No model fit/reselection/inference, no replacement of archived experiments.
    """
    import time
    started=time.perf_counter()
    require_kaggle();root=Path(root).resolve();out=Path(output).resolve()
    if not f.valid_hash(expected_config_sha256) or sha(root/'benchmark_config.json')!=expected_config_sha256:
        raise ValueError('Pinned benchmark config SHA required')
    gate=scientific_gate(root);cfg=json.loads((root/'benchmark_config.json').read_text())
    if cfg.get('execution_ready') is not True:raise ValueError('Core preparation is not a sealed execution handoff')
    if cfg['required_models']!=required_model_names() or cfg['comparisons']!=locked_comparisons():raise ValueError('Complete frozen final point candidates/comparisons required')
    if cfg.get('role') not in {'diagnostic_2024','historical_exploratory_2025_2026'}:raise ValueError('Declared exposed historical role required')
    if cfg.get('bootstrap')!={'days':[30,60],'replicates':2000,'seed':20261124}:raise ValueError('Locked bootstrap budget required')
    comparisons=cfg['comparisons']
    if len({tuple(p) for p in comparisons})!=len(comparisons):raise ValueError('Duplicate comparisons')
    if not set(cfg['plot_models'])<=set(cfg['required_models']):raise ValueError('Unknown predeclared plot model')
    h=np.load(_path(root,cfg['canonical_origins']['path']),allow_pickle=False);origin_axis(h)
    role_axis(h,cfg['role'])
    budget=resource_budget(h,len(cfg['required_models']),len(comparisons))
    import psutil
    anchor=out
    while not anchor.exists():anchor=anchor.parent
    measured=dict(available_ram_bytes=psutil.virtual_memory().available,free_disk_bytes=shutil.disk_usage(anchor).free)
    if measured['available_ram_bytes']<budget['minimum_available_ram_bytes'] or measured['free_disk_bytes']<budget['required_free_disk_bytes']:
        raise RuntimeError('Insufficient post-install RAM/disk for complete benchmark; no scope reduction')
    if out.is_relative_to(root) or root.is_relative_to(out):raise ValueError('Separate read-only input and output trees required')
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('No complete benchmark until sealed manifest\n')
    opened=[]
    try:
        import pandas as pd
        y=np.load(_path(root,cfg['canonical_reference']['path']),mmap_mode='r',allow_pickle=False);opened.append(y)
        points={};saved=out/'predictions';saved.mkdir();receipt_dir=out/'stream_receipts';receipt_dir.mkdir()
        for record in cfg['streams']:
            arrays={}
            for key in ['prediction','reference','origins']:
                arrays[key]=np.load(_path(root,record[key]['path']),mmap_mode='r',allow_pickle=False);opened.append(arrays[key])
            points[record['model']]=align_points(arrays['origins'],arrays['prediction'],arrays['reference'],h,y)
            # Preserve intermediate banks needed to recompute all metrics after Kaggle.
            np.save(saved/(hashlib.sha256(record['model'].encode()).hexdigest()+'.npy'),points[record['model']],allow_pickle=False)
            for kind in ['generation_receipt','acceptance_receipt']:
                shutil.copyfile(_path(root,record[kind]['path']),receipt_dir/(hashlib.sha256(record['model'].encode()).hexdigest()+'.'+kind+'.json'))
        result=evaluate_point_arrays(h,y,points,required_models=cfg['required_models'],comparisons=comparisons)
        for name,key in [('metrics.csv','metrics'),('rain_events.csv','rain'),('rain_intensity.csv','intensity'),('physical_flags.csv','physical'),('coverage.csv','coverage'),('uncertainty.csv','uncertainty')]:
            pd.DataFrame(result[key]).to_csv(out/name,index=False,float_format='%.15g')
        np.save(out/'origin_hours.npy',h,allow_pickle=False);np.save(out/'reference.npy',y,allow_pickle=False);np.save(out/'common_mask.npy',result['mask'],allow_pickle=False)
        np.savez_compressed(out/'native_masks.npz',**result['native_masks'])
        origin_coverage=[]
        for name,valid in result['native_masks'].items():
            for i,hour in enumerate(h):
                origin_coverage.append(dict(model=name,origin_hour=int(hour),universe_cases=7560,native_cases=int(valid[i].sum()),
                    native_missing=int((~valid[i]).sum()),common_cases=int(result['mask'][i].sum())))
        pd.DataFrame(origin_coverage).to_csv(out/'coverage_by_origin.csv',index=False)
        pair_coverage=[]
        for model,baseline in comparisons:
            pair=result['native_masks'][model]&result['native_masks'][baseline]
            pair_coverage.append(dict(model=model,baseline=baseline,pair_native_cases=int(pair.sum()),
                evaluated_shared_cases=int(result['mask'].sum()),common_cohort_sha256=result['cohort_sha256'],
                policy='ALL20_INTERSECTION_PRIMARY; native pair support reported separately, not a different ranking cohort'))
        pd.DataFrame(pair_coverage).to_csv(out/'comparison_coverage.csv',index=False)
        missing=np.argwhere(~result['native_masks']['MOS_V14'])
        missing_keys=pd.DataFrame(missing,columns=['origin_index','lead_index','target_index','grid_index'])
        missing_keys['origin_hour']=h[missing_keys.origin_index];missing_keys['lead_hours']=np.asarray(f.LEADS)[missing_keys.lead_index]
        missing_keys['valid_hour']=missing_keys.origin_hour+missing_keys.lead_hours
        missing_keys['target']=np.asarray(f.TARGETS)[missing_keys.target_index]
        missing_keys['latitude']=np.asarray(f.LATITUDE)[missing_keys.grid_index//3];missing_keys['longitude']=np.asarray(f.LONGITUDE)[missing_keys.grid_index%3]
        missing_keys['interval_hours']=np.where(missing_keys.target_index<4,0,6)
        missing_keys['reason']='SOURCE_MISSING_RETAINED_NAN_NEVER_ZERO'
        missing_keys.to_csv(out/'MOS_missing_keys.csv',index=False)
        pd.DataFrame([dict(metric=k,formula=formula,unit=unit,direction=direction) for k,formula,unit,direction in [
            ('MAE','mean(abs(forecast-reference))','target unit','lower'),('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower'),
            ('Bias','mean(forecast-reference)','target unit','positive=overprediction'),('skill','1-loss_model/loss_baseline','1','higher'),
            ('POD','H/(H+M)','1','higher'),('FAR','F/(H+F)','1','lower'),('CSI','H/(H+M+F)','1','higher'),
            ('ETS','(H-Hrandom)/(H+M+F-Hrandom); Hrandom=(H+M)*(H+F)/N','1','higher')]]).to_csv(out/'metric_dictionary.csv',index=False)
        bootstrap=out/'bootstrap';bootstrap.mkdir();registry=[]
        for key,record in result['raw_bootstrap'].items():
            name=hashlib.sha256(key.encode()).hexdigest()+'.npz'
            np.savez_compressed(bootstrap/name,**{k:record[k] for k in ['labels','draw_counts','deltas','difference','model_moments','baseline_moments']})
            registry.append(dict(key=key,path='bootstrap/'+name,sha256=sha(bootstrap/name),seed=record['seed'],status=record['status'],reason=record['reason']))
        pd.DataFrame(registry).to_csv(out/'bootstrap_registry.csv',index=False)
        lookup={(r['model'],r['target'],r['group']):r for r in result['metrics'] if r['axis']=='lead_group'}
        skill=[]
        for model,baseline in comparisons:
            for target in f.TARGETS:
                for group in GROUPS:
                    a=lookup[model,target,group];b=lookup[baseline,target,group]
                    for loss in ['MAE','RMSE']:
                        good=b[loss] is not None and b[loss]>0
                        skill.append(dict(model=model,baseline=baseline,target=target,group=group,loss=loss,skill=1-a[loss]/b[loss] if good else None,
                            unit='1',N=a['N'],status='EXPERIMENTAL' if good else 'NOT_AVAILABLE',reason='' if good else 'zero/undefined baseline loss',cohort_sha256=result['cohort_sha256']))
        pd.DataFrame(skill).to_csv(out/'skill.csv',index=False)
        shutil.copyfile(root/'benchmark_config.json',out/'benchmark_config.json');shutil.copyfile(Path(__file__),out/'benchmark_source.py')
        for name,data in [('input_gate.json',gate),('resource_preflight.json',dict(budget=budget,measured=measured)),
            ('environment.json',dict(python=sys.version,OS=platform.platform(),numpy=np.__version__,pandas=pd.__version__,utc=datetime.now(timezone.utc).isoformat(),
                packages={name:__import__('importlib.metadata',fromlist=['version']).version(name) for name in ['numpy','pandas','pyarrow','matplotlib','Pillow','scipy','psutil']})),
            ('cohort.json',dict(sha256=result['cohort_sha256'],origins=len(h),cases=int(result['mask'].sum()),identity='origin,lead,target,latitude-major-grid',cycle='00Z'))]:
            (out/name).write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8')
        render_tables(out)
        (out/'methods_report.md').write_text('Point component only. Same all-model common 00Z cohort, exact canonical reference, native coverage separate. '
            'MAE/RMSE/Bias and paired non-overlapping calendar-origin30/60day bootstrap,2000replicates, raw weights/deltas retained. '
            'No iid grid resampling, p-values, confirmatory significance or selection from exposed test. Bias=forecast-reference. '
            'Rain thresholds .1/1/5/10mm per6h; zero denominator unavailable. Probabilistic OOF is separate.\n',encoding='utf-8')
        (out/'results_report.md').write_text(f"EXPERIMENTAL point-component benchmark: {len(h)}00Z origins, {int(result['mask'].sum())} common target values, "
            f"{len(points)} required models retained. Counts are correlated cases. All non-improvements/NA and raw banks are saved. "
            'This is not full Phase7 completion, new model selection, independent observation verification or operational approval. '
            'Variable-specific loss/physical/rain tradeoffs require post-run scientific review; no causal architecture conclusion follows from rankings.\n',encoding='utf-8')
        (out/'limitations.csv').write_text('status,item\nNOT_AVAILABLE,Probability OOF task is separate; no probability score for deterministic RAW/MOS\n'
            'NOT_AVAILABLE,No prospective unseen holdout or actual available_at/shared operational cutoff\n'
            'NOT_AVAILABLE,No adjusted p-values or confirmatory significance; nominal dependent comparisons\n'
            'NOT_AVAILABLE,Event CI and intensity-bin uncertainty not implemented in this point core\n',encoding='utf-8')
        (out/'execution_receipt.json').write_text(json.dumps(dict(status='FULL20_POINT_EVALUATION_COMPLETED_PENDING_TRUSTED_IMPORT',role=cfg['role'],
            config_sha256=expected_config_sha256,source_sha256=sha(__file__),cohort_sha256=result['cohort_sha256'],origins=len(h),streams=len(points),
            MOS_missing=int((~result['native_masks']['MOS_V14']).sum()),elapsed_worker_seconds=time.perf_counter()-started,
            model_fit=False,model_inference=False,selection=False,full_phase7_complete=False,operational=False,actual_peak=None),indent=2),encoding='utf-8')
        (out/'RUN_INCOMPLETE').unlink()
        manifest=dict(status='POINT_COMPONENT_COMPLETE_PENDING_TRUSTED_REVIEW_NOT_FULL_PHASE7',version=VERSION,config_sha256=expected_config_sha256,
            source_sha256=sha(__file__),files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},operational=False)
        (out/'experiment_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        return dict(status=manifest['status'],outputs=len(manifest['files']),cohort_sha256=result['cohort_sha256'])
    except BaseException as exc:
        (out/'failed_run.json').write_text(json.dumps(dict(status='FAILED_OR_INCOMPLETE',error_type=type(exc).__name__)),encoding='utf-8')
        raise
    finally:
        for array in opened:array._mmap.close()


def partial_existing(root,output,*,allow_local_partial=False):
    """User-authorized Phase7 descriptive subset, never the guarded full worker.

    Fixed14 accepted point streams; no training/inference/bootstrap/model choice.
    Six controlled arms remain missing and the full20-stream gate stays closed.
    """
    if allow_local_partial is not True:raise RuntimeError('Explicit --allow-local-partial required for the requested descriptive subset')
    import pandas as pd
    import importlib.metadata
    import time
    import ast
    root=Path(root).resolve();out=Path(output).resolve()
    if not out.is_relative_to(root/'reports/weather_ai/phase7'):raise ValueError('New Phase7 research output path required')
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Partial14-stream descriptive benchmark; not final Phase7\n')
    start=time.perf_counter();source=out/'sources';source.mkdir();inputs={};gates=[];coverage=[];point_rows=[];lead_rows=[];strata=[];rain=[];physical=[];intensity=[];origin_counts=[];spot=[]
    guards=[root/p for p in ['configs/weather_model_release.json','configs/weather_candidate_release.json','configs/weather_ai_phase4a1.json','backend/app/main.py']]
    before={p.relative_to(root).as_posix():sha(p) for p in guards if p.is_file()}
    parent=root/'reports/weather_ai/implementation/final_benchmark_transport_v2_20261124'
    mos=root/'reports/weather_ai/mos_replay_runs/configured_mos_replay_v1_20261124_run01'
    missing_arms=[n for n in required_model_names() if n.startswith('Surface_')];selected=[n for n in required_model_names() if n not in missing_arms]
    comparisons=[[m,b] for m in selected for b in ['B1','RAW_deaccumulated','MOS_V14'] if m!=b]
    def write(name,obj):
        (out/name).write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
    def table(name,rows):pd.DataFrame(rows).to_csv(out/name,index=False)
    try:
        import subprocess
        test_command=[sys.executable,'-X','utf8','-m','pytest','-q','tests/test_surface_final_benchmark.py','-k','exact_subset_alignment or common_cohort or weighted_moments']
        tests=subprocess.run(test_command,cwd=root,capture_output=True,text=True,encoding='utf-8')
        (source/'test_log.txt').write_text(tests.stdout+tests.stderr,encoding='utf-8')
        if tests.returncode:raise RuntimeError('Existing exact alignment/common-mask/loss arithmetic tests failed')
        cfg_path=root/'reports/weather_ai/implementation/surface15d_implementation_v3_20261124/config.json'
        handoff_path=cfg_path.parent/'handoff_manifest.json';cfg=json.loads(cfg_path.read_text());handoff=json.loads(handoff_path.read_text())
        checked_roots=[root/'reports/weather_ai/surface_runs',root/'.runtime/weather_ai_surface18']
        found=[]
        for folder in checked_roots:
            if folder.exists():found.extend(p for p in folder.rglob('*_mean.npy') if any(p.name==a['trial_id']+'_mean.npy' for a in cfg['candidates']))
        downloads=Path.home()/'Downloads'
        result_zips=[p for p in downloads.glob('*.zip') if any(s in p.name.lower() for s in ['surface','phase4b']) and 'input' not in p.name.lower()] if downloads.exists() else []
        inventory=[]
        for a in cfg['candidates']:
            matches=[p for p in found if p.name==a['trial_id']+'_mean.npy']
            inventory.append(dict(model='Surface_'+a['trial_id'],trial_id=a['trial_id'],L=a['L'],spatial=a['spatial'],loss=a['loss'],width=a['width'],dilations=json.dumps(a['dilations']),
                seeds=json.dumps(cfg['seeds']),architecture_json=json.dumps(a),expected_mean=f"predictions/{{validation,test}}/{a['trial_id']}_mean.npy",
                expected_seed_weights=';'.join(f"trials/{a['trial_id']}_s{s}/epochs/e<best_epoch:04d>/weights.npz" for s in cfg['seeds']),
                required_registry='model_registry.json;selection_lock.json;experiment_manifest.json;import_receipt.json',
                native_origins_train=9274,native_origins_validation=1404,native_origins_test=2124,matched_00Z_validation=351,matched_00Z_test=531,
                shape='N,60,7,18',grid='6lat x3lon exact .25degree',status='NOT_AVAILABLE' if not matches else 'FOUND_REQUIRES_EXISTING_IMPORTER',
                matched_files=';'.join(str(p.relative_to(root)) for p in matches),expected_accepted_root='reports/weather_ai/surface_runs/<accepted_run>',
                reason='No exact controlled-arm mean cache/accepted registry at checked paths; old Phase3 architecture is different' if not matches else 'Do not retrain; inspect/accept existing result first'))
        table('surface_artifact_inventory.csv',inventory)
        write('surface_search_scope.json',dict(checked_roots=[dict(path=str(p),exists=p.is_dir()) for p in checked_roots],matching_result_zips=[dict(path=str(p),bytes=p.stat().st_size) for p in result_zips],
            scope='exact controlled mean filenames and declared import/runtime paths; not a new raw weather inventory; absent here is not proof an unprovided remote run never occurred'))
        if found or result_zips:raise ValueError('Possible controlled surface results found; inspect/accept them before declaring those experiments missing')
        if sha(handoff['archive'])!=handoff['sha256'] or Path(handoff['archive']).stat().st_size!=handoff['bytes']:raise ValueError('Existing controlled-surface handoff changed')
        notebook=root/'kaggle/weather_ai/surface_v3/weather_ai_surface18.ipynb'
        for cell in json.loads(notebook.read_text())['cells']:
            if cell['cell_type']=='code':ast.parse(''.join(cell['source']))
        write('surface_handoff_reuse.json',dict(**handoff,notebook=str(notebook.relative_to(root)),notebook_sha256=sha(notebook),
            action='REUSE_EXISTING_V3_NO_REBUILD; six controlled arms x3seeds=18new fits only; no rerun Phase3/MOS/5B/5C/6B',actual_new_training=False))
        write('config.json',dict(status='PARTIAL_EXISTING14_DESCRIPTIVE_NOT_FINAL',models=selected,missing_full_models=missing_arms,comparisons=comparisons,
            user_authorization='2026-11-24 request: calculate partial benchmark on existing real data; no local training or full20-stream evaluation',
            local_descriptive_subset=True,bootstrap=False,selection=False,roles=['diagnostic_2024','historical_exploratory_2025_2026'],units=unit_contract(),seed=None,
            seed_reason='deterministic cached-loss calculations; no fit/resampling',exposed_retrospective=True,full_phase7_complete=False))
        for role in ['diagnostic_2024','historical_exploratory_2025_2026']:
            folder=out/role;folder.mkdir();plan=json.loads((parent/f'native_sources_{role}.json').read_text())
            plan['streams'].append(mos_native_stream(root,mos,role,expected_import_receipt_sha256=sha(mos/'import_receipt.json')))
            plan['status']='PARTIAL14_ACCEPTED_SOURCES_NOT_FINAL20';gate=source_plan_preflight(root,plan)
            if {r['model'] for r in gate['missing']}!=set(missing_arms) or set(s['model'] for s in plan['streams'])!=set(selected):raise ValueError('Actual partial source set differs from declared14 streams')
            gates.append(dict(role=role,**gate));write(f'native_sources_{role}.json',plan)
            h=native_hours(_path(root,plan['canonical_origins']['path']),plan['canonical_origins']);role_axis(h,role)
            canonical=np.load(_path(root,plan['canonical_reference']['path']),mmap_mode='r',allow_pickle=False)
            points={};source_records=[]
            try:
                for stream in plan['streams']:
                    p=np.load(_path(root,stream['prediction']['path']),mmap_mode='r',allow_pickle=False)
                    y=np.load(_path(root,stream['reference']['path']),mmap_mode='r',allow_pickle=False)
                    try:
                        nh=native_hours(_path(root,stream['origins']['path']),stream['origins'])
                        hours,values,reference=normalize_native(nh,p,y,h,canonical)
                        points[stream['model']]=align_points(hours,values,reference,h,canonical)
                        source_records.append(dict(role=role,model=stream['model'],model_version=stream['model_version'],native_origins=len(nh),matched_00Z_origins=len(hours),
                            native_shape=json.dumps(list(p.shape)),dtype=str(p.dtype),prediction=stream['prediction']['path'],prediction_sha256=stream['prediction']['sha256'],
                            reference_sha256=stream['reference']['sha256'],exact_canonical_reference=True,unit_contract_sha256=plan['unit_contract_sha256'],status='VERIFIED_EXACT_MATCH'))
                    finally:p._mmap.close();y._mmap.close()
                    for key in ['prediction','reference','origins','upstream_manifest','upstream_import_receipt','upstream_generation_receipt']:
                        if key in stream:inputs[stream[key]['path']]=stream[key]['sha256']
                table(role+'/source_alignment.csv',source_records)
                mask,masks=common_support(canonical,points,required_models=selected);identity=identity_hash(h,mask)
                np.save(folder/'origin_hours.npy',h);np.save(folder/'common_mask.npy',mask)
                np.savez_compressed(folder/'native_masks.npz',**masks)
                months=np.array(pd.to_datetime(h,unit='h',utc=True).strftime('%Y-%m'));seasons=np.array([('DJF' if int(m[-2:]) in (12,1,2) else 'MAM' if int(m[-2:]) in (3,4,5) else 'JJA' if int(m[-2:]) in (6,7,8) else 'SON') for m in months])
                for name in selected:
                    coverage.append(dict(role=role,model=name,universe_origins=len(h),origins_with_native_cases=int(masks[name].any(axis=(1,2,3)).sum()),
                        universe_target_values=mask.size,native_target_values=int(masks[name].sum()),native_missing=int((~masks[name]).sum()),common_target_values=int(mask.sum()),
                        native_excluded_from_common=int((masks[name]&~mask).sum()),common_cohort_sha256=identity,native_cohort_sha256=identity_hash(h,masks[name]),status='VERIFIED_COUNTS_NOT_IID_SAMPLES'))
                for i,hour in enumerate(h):origin_counts.append(dict(role=role,origin_hour=int(hour),origin_UTC=pd.to_datetime(int(hour),unit='h',utc=True).isoformat(),
                    common_cases=int(mask[i].sum()),universe_cases=7560,MOS_missing=int((~masks['MOS_V14'][i]).sum()),RAW_missing=int((~masks['RAW_deaccumulated'][i]).sum())))
                missing=np.argwhere(~masks['MOS_V14']);keys=pd.DataFrame(missing,columns=['origin_index','lead_index','target_index','grid_index'])
                keys['role']=role;keys['origin_hour']=h[keys.origin_index];keys['lead_hours']=np.asarray(f.LEADS)[keys.lead_index]
                keys['valid_hour']=keys.origin_hour+keys.lead_hours;keys['target']=np.asarray(f.TARGETS)[keys.target_index]
                keys['latitude']=np.asarray(f.LATITUDE)[keys.grid_index//3];keys['longitude']=np.asarray(f.LONGITUDE)[keys.grid_index%3]
                keys['unit']=np.asarray(f.UNITS)[keys.target_index];keys['interval_hours']=np.where(keys.target_index<4,0,6)
                keys['reason']='SOURCE_MISSING_RETAINED_NAN_NEVER_ZERO';keys.to_csv(folder/'missing_MOS_target_keys.csv',index=False)
                moments={}
                for name in selected:
                    p=points[name]
                    for c,target in enumerate(f.TARGETS):
                        for group,(lo,hi) in GROUPS.items():
                            mom=origin_moments(canonical[:,lo:hi,c],p[:,lo:hi,c],mask[:,lo:hi,c]);moments[name+'__'+target+'__'+group]=mom
                            point_rows.append(dict(role=role,model=name,target=target,group=group,unit=f.UNITS[c],interval_hours=0 if c<4 else 6,cohort_sha256=identity,**moment_metrics(mom)))
                        for j,lead in enumerate(f.LEADS):lead_rows.append(dict(role=role,model=name,target=target,lead_hours=lead,unit=f.UNITS[c],**moment_metrics(origin_moments(canonical[:,j:j+1,c],p[:,j:j+1,c],mask[:,j:j+1,c]))))
                        for axis,labels in [('origin_month',months),('origin_year',np.array([m[:4] for m in months])),('calendar_season',seasons)]:
                            for value in np.unique(labels):
                                choose=labels==value;strata.append(dict(role=role,model=name,target=target,axis=axis,value=value,pooled_leads='6..360h',unit=f.UNITS[c],**moment_metrics(origin_moments(canonical[choose,:,c],p[choose,:,c],mask[choose,:,c]))))
                        for g in range(18):strata.append(dict(role=role,model=name,target=target,axis='grid',value=str(g),latitude=f.LATITUDE[g//3],longitude=f.LONGITUDE[g%3],pooled_leads='6..360h',unit=f.UNITS[c],
                            **moment_metrics(origin_moments(canonical[:,:,c,g:g+1],p[:,:,c,g:g+1],mask[:,:,c,g:g+1]))))
                    for group,(lo,hi) in GROUPS.items():
                        valid=mask[:,lo:hi,4];yr=canonical[:,lo:hi,4][valid];pr=p[:,lo:hi,4][valid]
                        for q in [.1,1,5,10]:
                            event=yr>=q;decision=pr>=q;hits=int((event&decision).sum());miss=int((event&~decision).sum());false=int((~event&decision).sum());negative=int((~event&~decision).sum());N=len(yr);random=(hits+miss)*(hits+false)/N if N else 0
                            row=dict(role=role,model=name,group=group,threshold_mm_6h=q,N=N,hits=hits,misses=miss,false_alarms=false,correct_negatives=negative,cohort_sha256=identity)
                            for metric,num,den in [('POD',hits,hits+miss),('FAR',false,hits+false),('CSI',hits,hits+miss+false),('ETS',hits-random,hits+miss+false-random)]:
                                row[metric]=num/den if den else None;row[metric+'_status']='EXPERIMENTAL_DESCRIPTIVE' if den else 'NOT_AVAILABLE';row[metric+'_reason']='' if den else 'zero denominator'
                            rain.append(row)
                        for lower,upper,label in [(0,.1,'[0,.1)'),(.1,1,'[.1,1)'),(1,5,'[1,5)'),(5,10,'[5,10)'),(10,np.inf,'>=10')]:
                            m=(yr>=lower)&(yr<upper);intensity.append(dict(role=role,model=name,group=group,observed_bin=label,unit='mm/6h',**moment_metrics(origin_moments(yr[None],pr[None],m[None]))))
                    for scope,support in [('native',masks[name]),('common',mask)]:
                        for flag,c,invalid in [('negative_tp',4,p[:,:,4]<0),('negative_SSR',5,p[:,:,5]<0),('Td_above_T',1,p[:,:,1]>p[:,:,0])]:
                            valid=support[:,:,c] if c!=1 else support[:,:,1]&support[:,:,0]
                            physical.append(dict(role=role,model=name,scope=scope,flag=flag,flagged=int((valid&invalid).sum()),denominator=int(valid.sum()),values_changed=False))
                np.savez_compressed(folder/'origin_loss_moments.npz',**moments)
                # Prespecified direct arithmetic checks; no model inference or selection.
                for name in ['MOS_V14','RAW_deaccumulated','B2_selected','TCN_frozen']:
                    for c in [0,4]:
                        valid=mask[:,:4,c];err=points[name][:,:4,c][valid].astype(np.float64)-canonical[:,:4,c][valid]
                        actual=moment_metrics(moments[name+'__'+f.TARGETS[c]+'__6-24h'])
                        expected=dict(MAE=float(np.mean(np.abs(err))),RMSE=float(np.sqrt(np.mean(err**2))),Bias=float(np.mean(err)))
                        if any(not np.isclose(actual[k],v,rtol=1e-12,atol=1e-10) for k,v in expected.items()):raise ValueError('Independent direct-loss arithmetic reconciliation failed')
                        spot.append(dict(role=role,model=name,target=f.TARGETS[c],group='6-24h',status='PASS_DIRECT_ARRAY_VS_ORIGIN_SUMS',N=len(err)))
            finally:canonical._mmap.close()
            print(f'{role}: {len(h)}origins; {int(mask.sum()):,}/{mask.size:,}common cases; MOS missing {len(keys):,}',flush=True)
        for filename,rows in [('coverage.csv',coverage),('point_metrics.csv',point_rows),('lead_metrics.csv',lead_rows),('stratified_metrics.csv',strata),('rain_event_metrics.csv',rain),('rain_intensity_metrics.csv',intensity),('physical_validity.csv',physical),('coverage_by_origin.csv',origin_counts),('arithmetic_checks.csv',spot)]:table(filename,rows)
        scores=pd.DataFrame(point_rows);skills=[]
        for role in ['diagnostic_2024','historical_exploratory_2025_2026']:
            for model,base in comparisons:
                a=scores[(scores.role==role)&(scores.model==model)];bb=scores[(scores.role==role)&(scores.model==base)]
                matched=a.merge(bb,on=['role','target','group','unit'],suffixes=('_model','_baseline'),validate='one_to_one')
                for r in matched.to_dict('records'):
                    for metric in ['MAE','RMSE']:
                        den=r[metric+'_baseline'];skills.append(dict(role=role,model=model,baseline=base,target=r['target'],group=r['group'],metric=metric,unit=r['unit'],N=r['N_model'],
                            model_loss=r[metric+'_model'],baseline_loss=den,difference=r[metric+'_model']-den,skill=1-r[metric+'_model']/den if den else None,
                            status='EXPERIMENTAL_DESCRIPTIVE_NO_CI' if den else 'NOT_AVAILABLE',reason='' if den else 'zero baseline denominator'))
        table('skill_scores.csv',skills);write('full_source_gates.json',gates)
        table('metric_dictionary.csv',[dict(metric=k,formula=formula,unit=u,direction=direction) for k,formula,u,direction in [
            ('MAE','mean(abs(forecast-reference))','target unit','lower'),('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower'),('Bias','mean(forecast-reference)','target unit','positive=overprediction'),
            ('skill','1-loss_model/loss_baseline','1','positive=lower loss'),('POD','H/(H+M)','1','higher'),('FAR','F/(H+F)','1','lower'),('CSI','H/(H+M+F)','1','higher'),('ETS','(H-Hrandom)/(H+M+F-Hrandom); Hrandom=(H+M)*(H+F)/N','1','higher')]])
        table('limitations.csv',[dict(status='NOT_AVAILABLE',item=x,reason=y) for x,y in [
            ('six controlled surface arms','Not found at declared result/cache/import paths; existing v3 handoff retained'),('paired CI/significance','Not computed in this descriptive partial; full statistical evaluation remains Kaggle-only'),
            ('probability/quantile/CRPS comparison','Separate OOF2020–23 task; deterministic RAW/MOS point values do not define probability distributions'),('blind/prospective/station verification','Both historical roles exposed; ERA5 final reference'),
            ('external deployed production byte identity','New configured-weight/current-adapter replay accepted; not retrospective repair of deployed/historical provenance')]])
        write('environment.json',dict(python=sys.version,OS=platform.platform(),packages={p:importlib.metadata.version(p) for p in ['numpy','pandas','matplotlib']},utc=datetime.now(timezone.utc).isoformat(),
            seconds=time.perf_counter()-start,command='python -X utf8 -m training.weather_ai_surface.final_benchmark partial-existing --root . --output '+str(out.relative_to(root))+' --allow-local-partial',model_fit=False,model_inference=False))
        partial_existing_render(out)
        (out/'methods_report.md').write_text('''# Phase7 partial existing-stream benchmark methods

Fourteen accepted cached point streams, all60six-hour leads,7surface targets,
18exact grids. Independent roles:35100Z diagnostic2024 and53100Z historical
exploratory2025–26. Both are exposed retrospective periods, never blind tests.
Exact original manifest/import/generation hashes, source origins, grid/unit/
interval contract and float64 canonical references precede subset alignment.
Four-cycle AI caches are subset to00Z; no pooled4cycle versus RAW00Z ranking.

Primary cohort is the all14 finite intersection; native coverage and every missing
MOS target identity are saved separately, with NaN retained and no silent zero
or origin removal. Same cases for all fourteen models. Losses are case-weighted
via origin-level sufficient sums, not means of varying-denominator means. Original
prediction/reference files stay immutable and hash-bound in source plans. Masks,
origins and raw origin-level moments permit metric/figure reproduction.

New request explicitly authorizes this LOCAL DESCRIPTIVE PARTIAL; the guarded
full20-stream worker is unchanged, not bypassed or executed. No models fit/run,
bootstrap, calibration, selection or operational claims. Nominal/adjusted CI and
full statistical evaluation remain NOT_AVAILABLE pending locked Kaggle evaluation.
Pooled month/calendar-season/grid diagnostics use origin time; DJF/MAM/JJA/SON
are calendar categories. Exact360h is already within days8–15. All cases are
correlated across origin/grid/lead; values counts are not iid sample sizes.

Rain point amount thresholds .1/1/5/10mm per6h; full H/M/F/C and NA reasons saved.
This does not score native MOS event probabilities or turn amount into a fullCDF.
Zero denominators stay unavailable. STR remains signed; no new clipping/regrid/
fill or retuning. All non-improvements retained; no winner chosen from these data.
''',encoding='utf-8')
        _partial_existing_results(out)
        (out/'roadmap.md').write_text('''# Weather AI roadmap — Phase7 current

0–3B completed offline.4A/4A.1 archived, no acquisition.4B controlled surface-only
experiments pending genuine results; reuse sealed v3six-arm18-fit handoff.4C Aurora
removed.5A–5C completed offline, mixed correction outcomes retained.6A–6C completed
with weak rainfall skill;6DNO-GO. All-seven-target probabilistic evidence incomplete,
existing separate handoff retained; do not mix OOF2020–23 with final point2024–26.
7CURRENT: accepted MOS +13existing streams support descriptive PARTIAL14, not final20.
8operational pending; actual initial-state/available_at/prospective approval required.
Agro-RAG/Decision Engine final independent evaluation pending. Horizon15days,
7targets, MOS, correction, probabilistic and agricultural goals remain required.
No soil, production change, acquisition or old experiment rerun.
''',encoding='utf-8')
        source_files=[Path(__file__),root/'pipelines/weather/surface_forecast.py',cfg_path,handoff_path,notebook,
            root/'training/weather_ai_surface/model.py',root/'training/weather_ai_surface/experiment.py',root/'tests/test_surface_final_benchmark.py',
            root/'reports/weather_ai/phase3/phase3_kaggle_v1_20261122/architecture_table.csv',root/'reports/weather_ai/phase3/phase3_kaggle_v1_20261122/trial_registry.csv']
        for path in source_files:
            rel=path.relative_to(root);target=source/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target);inputs[rel.as_posix()]=sha(path)
        after={p.relative_to(root).as_posix():sha(p) for p in guards if p.is_file()}
        if before!=after:raise ValueError('Production/pilot guard changed')
        write('production_guard.json',dict(before=before,after=after,status='PASS'))
        write('completion.json',dict(status='PARTIAL14_DESCRIPTIVE_COMPLETED_NOT_FINAL',full_phase7_complete=False,models=14,missing_models=missing_arms,model_fit=False,model_inference=False,operational=False))
        (out/'RUN_INCOMPLETE').unlink()
        write('experiment_manifest.json',dict(status='PARTIAL14_DESCRIPTIVE_COMPLETED_NOT_FINAL',files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},inputs=inputs,full_phase7_complete=False))
        return dict(status='PARTIAL14_DESCRIPTIVE_COMPLETED_NOT_FINAL',models=14,missing_models=missing_arms,roles=[351,531],model_fit=False,model_inference=False,full_phase7_complete=False,output=str(out))
    except BaseException as exc:
        write('failed_run.json',dict(status='FAILED_OR_INCOMPLETE_PARTIAL',type=type(exc).__name__));raise


def partial_existing_render(directory,*,output_directory=None):
    """Actual descriptive CSV figures; no forecast evaluation in rendering."""
    import pandas as pd
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(directory);figures=Path(output_directory) if output_directory is not None else out/'figures';figures.mkdir(parents=True,exist_ok=True)
    skill=pd.read_csv(out/'skill_scores.csv');rain=pd.read_csv(out/'rain_event_metrics.csv');index=[]
    names=['MOS_V14','B2_selected','TCN_frozen','B2_selected__C1','TCN_ensemble__C1'];rain_names=['RAW_deaccumulated',*names]
    groups=list(GROUPS)[:4]
    for role in ['diagnostic_2024','historical_exploratory_2025_2026']:
        subset=skill[(skill.role==role)&(skill.baseline=='RAW_deaccumulated')&(skill.metric=='MAE')&skill.model.isin(names)]
        bound=max(1.,float(np.nanmax(np.abs(subset.skill)))*100)
        fig,axes=plt.subplots(2,2,figsize=(14,8),layout='constrained')
        for ax,group in zip(axes.ravel(),groups):
            values=subset[subset.group==group].pivot(index='model',columns='target',values='skill').reindex(index=names,columns=list(f.TARGETS)).to_numpy()*100
            im=ax.imshow(values,cmap='RdBu',vmin=-bound,vmax=bound,aspect='auto')
            ax.set_xticks(range(7),f.TARGETS);ax.set_yticks(range(len(names)),names,fontsize=8);ax.set_title(group);ax.set_xlabel('Surface target');ax.set_ylabel('Cached point model')
            for y in range(len(names)):
                for x in range(7):ax.text(x,y,f'{values[y,x]:.1f}',ha='center',va='center',fontsize=8,color='black' if abs(values[y,x])<bound*.65 else 'white')
        fig.colorbar(im,ax=axes.ravel().tolist(),label='MAE reduction versus RAW (%) — positive is lower loss',shrink=.85)
        fig.suptitle(f'PARTIAL14 point benchmark | {role}\nExact common00Z cases; ERA5 surface6h v1; native MOS V14 + frozen AI | descriptive, no CI',fontsize=11)
        path=figures/f'{role}_MAE_vs_RAW.png'
        if path.exists():plt.close(fig);raise FileExistsError('Never overwrite archived partial figure')
        fig.savefig(path,dpi=300);plt.close(fig)
        index.append(dict(figure=path.name if output_directory is not None else path.relative_to(out).as_posix(),source='skill_scores.csv',source_sha256=sha(out/'skill_scores.csv'),DPI=300,role=role,unit='%',models=';'.join(names),
            caption='Actual same-cohort MAE skill,1-MAE_model/MAE_RAW. Common color scale within figure; all losses/non-improvements in CSV. Exposed retrospective roles, no CI/significance or final benchmark claim.'))
        fig,axes=plt.subplots(1,3,figsize=(14,5),layout='constrained')
        for ax,metric in zip(axes,['POD','FAR','CSI']):
            for name in rain_names:
                rows=rain[(rain.role==role)&(rain.model==name)&(rain.threshold_mm_6h==10)].set_index('group').reindex(groups)
                ax.plot(range(4),rows[metric],marker='o',label=name,linewidth=1.2,markersize=3)
            ax.set_xticks(range(4),groups,rotation=25,ha='right');ax.set(ylabel=metric+' (fraction)',xlabel='Forecast lead group',ylim=(-.02,1.02));ax.grid(alpha=.2)
        axes[-1].legend(fontsize=7,loc='best')
        fig.suptitle(f'PARTIAL14 | {role} | rain amount threshold10mm/6h\nERA5 surface6h v1; configured MOS V14 + frozen point AI; no event CI',fontsize=10)
        path=figures/f'{role}_rain10mm.png'
        if path.exists():plt.close(fig);raise FileExistsError('Never overwrite archived partial figure')
        fig.savefig(path,dpi=300);plt.close(fig)
        index.append(dict(figure=path.name if output_directory is not None else path.relative_to(out).as_posix(),source='rain_event_metrics.csv',source_sha256=sha(out/'rain_event_metrics.csv'),DPI=300,role=role,unit='fraction',models=';'.join(rain_names),
            caption='Actual point-amount threshold detection on identical cases. Undefined FAR remains a gap, never zero. Cases are correlated origin×lead×grid, not independent storms. No operational warning or probability skill claim.'))
    pd.DataFrame(index).to_csv((figures if output_directory is not None else out)/'figure_index.csv',index=False)


def _partial_existing_results(out):
    import pandas as pd
    out=Path(out);metrics=pd.read_csv(out/'point_metrics.csv');skills=pd.read_csv(out/'skill_scores.csv');coverage=pd.read_csv(out/'coverage.csv');rain=pd.read_csv(out/'rain_event_metrics.csv')
    key=metrics[metrics.model.isin(['MOS_V14','RAW_deaccumulated','B2_selected','TCN_frozen','B2_selected__C1','TCN_ensemble__C1'])].copy();key.to_csv(out/'key_comparisons.csv',index=False)
    metrics.to_csv(out/'model_comparison.csv',index=False)
    summary=[]
    for role in coverage.role.unique():
        for model,base in [('MOS_V14','RAW_deaccumulated'),('B2_selected','MOS_V14'),('TCN_frozen','MOS_V14')]:
            rows=skills[(skills.role==role)&(skills.model==model)&(skills.baseline==base)&(skills.metric=='MAE')&skills.group.ne('360h')]
            summary.append(dict(role=role,model=model,baseline=base,cells=len(rows),lower_MAE_cells=int((rows.skill>0).sum()),higher_MAE_cells=int((rows.skill<0).sum()),
                status='EXPERIMENTAL_DESCRIPTIVE_NO_CI',independent_tests=False))
    pd.DataFrame(summary).to_csv(out/'comparison_summary.csv',index=False)
    report=['# Phase7 — partial benchmark of14existing point streams','',
        'Ngày24/11/2026. **EXPERIMENTAL descriptive PARTIAL**, not final Phase7. No training/inference, model selection or statistical significance claim.',
        'Native configured MOS replay has new provenance; external deployed production source/historical generation remain NOT_AVAILABLE.','',
        '| Role | Universe origins | Origins with any common case | Common target-values | MOS missing target-values |',
        '|---|---:|---:|---:|---:|']
    for role in coverage.role.unique():
        row=coverage[(coverage.role==role)&coverage.model.eq('MOS_V14')].iloc[0];orig=pd.read_csv(out/'coverage_by_origin.csv');orig=orig[orig.role==role]
        report.append(f"|{role}|{int(row.universe_origins)}|{int((orig.common_cases>0).sum())}|{int(row.common_target_values)}|{int(row.native_missing)}|")
    total_missing=int(coverage.loc[coverage.model.eq('MOS_V14'),'native_missing'].sum())
    receipt=json.loads((Path(__file__).resolve().parents[2]/'reports/weather_ai/mos_replay_runs/configured_mos_replay_v1_20261124_run01/import_receipt.json').read_text())
    if total_missing!=receipt['missing_target_values']:raise ValueError('MOS missing count does not reconcile with accepted receipt')
    report+=['',f'**VERIFIED:** {total_missing:,}MOS missing target values remain NaN and are explicitly listed by role/identity. Origins with zero support remain in stored universe; common-case exclusions and native masks are saved. No zero filling or silent row removal.',
        'All figures/tables use the same14-stream intersection within each role. Counts are correlated target-values, not iid observations.','',
        '| Role | Model | Baseline | Lower MAE cells /28 | Higher MAE cells /28 |','|---|---|---|---:|---:|']
    for r in summary:report.append(f"|{r['role']}|{r['model']}|{r['baseline']}|{r['lower_MAE_cells']}|{r['higher_MAE_cells']}|")
    report+=['','These cell counts are descriptive dependent comparisons, not28independent tests. No CI/p-value/confirmatory significance. Do not select or combine winning cells from exposed periods.','',
        '| Role | Model | Target |6–24h MAE| RMSE| Bias| Unit|','|---|---|---|---:|---:|---:|---|']
    for role in coverage.role.unique():
        for target in ['2t','tp']:
            for name in ['RAW_deaccumulated','MOS_V14','B2_selected','TCN_frozen']:
                r=key[(key.role==role)&(key.model==name)&(key.target==target)&(key.group=='6-24h')].iloc[0]
                report.append(f"|{role}|{name}|{target}|{r.MAE:.6f}|{r.RMSE:.6f}|{r.Bias:.6f}|{r.unit}|")
    report+=['','Full7targets×60leads, month/calendar-season/grid diagnostics, correction controls, physical flags, amount bins, H/M/F/C and all non-improvements are in CSV. Rain amount MAE alone cannot establish extreme-event detection. K error equals the same number of°C error;10u/10v are components, not speed/direction. SSR/STR are6h energy totals; STR signed.','',
        '| Role | Model |q10mm/6h short hits| misses| false alarms|POD|FAR|CSI|','|---|---|---:|---:|---:|---:|---:|---:|']
    for role in coverage.role.unique():
        for name in ['RAW_deaccumulated','MOS_V14','B2_selected','TCN_frozen']:
            r=rain[(rain.role==role)&(rain.model==name)&(rain.group=='6-24h')&(rain.threshold_mm_6h==10)].iloc[0]
            far='NOT_AVAILABLE' if pd.isna(r.FAR) else f'{r.FAR:.6f}'
            report.append(f"|{role}|{name}|{int(r.hits)}|{int(r.misses)}|{int(r.false_alarms)}|{r.POD:.6f}|{far}|{r.CSI:.6f}|")
    report+=['','Mechanism/limits: any apparent benefit is relative to ERA5 final on source-complete Gold support. Shared reanalysis targets, model objective/shrinkage, native MOS constraints/calibration and calendar/meteorology may contribute; this comparison is not a causal ablation. Reduced MAE with worse RMSE/Bias or missed rain remains a tradeoff, not general superiority. Old RAW/AI values can repeat Phase3B because cached forecasts/cohorts are reused; they are not new model improvements. No native MOS probability or full-distribution score is invented.','',
        '**GO:** this14-stream retrospective descriptive partial and reuse of sealed v3handoff for six genuinely missing controlled surface arms (18fits). One experiment produces all six means; do not substitute old Phase3models or rerun MOS/5B/5C/6B.',
        '**NO-GO final Phase7:** six controlled surface result streams and task-matched all-seven probabilistic/statistical evidence still incomplete. Existing full20gate is preserved. No prospective/station/shared-available_at operational acceptance or agricultural end-to-end confirmation.','',
        'Next executable: upload existing phase4b_surface18_v3_20261124_input.zip privately, import kaggle/weather_ai/surface_v3/weather_ai_surface18.ipynb, attach ZIP, GPU/Internet and Run All. After true completion use existing trusted surface importer; do not retrain completed legacy baselines. See surface_handoff_reuse.json for exact pins.','',
        'No new research phase, acquisition, local training, full20-stream evaluator/bootstrap or production MOS/RAG change.']
    (out/'results_report.md').write_text('\n'.join(report)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['preflight','native-preflight','mos-native-record','partial-existing','render-partial','stage','run','render'])
    parser.add_argument('--root',type=Path);parser.add_argument('--output',type=Path);parser.add_argument('--config-sha256')
    parser.add_argument('--plan',type=Path);parser.add_argument('--plan-sha256')
    parser.add_argument('--accepted-run',type=Path);parser.add_argument('--receipt-sha256');parser.add_argument('--role')
    parser.add_argument('--allow-local-partial',action='store_true')
    args=parser.parse_args()
    if args.command=='preflight':result=preflight(args.root)
    elif args.command=='native-preflight':result=source_plan_preflight(args.root,json.loads(args.plan.read_text(encoding='utf-8')))
    elif args.command=='partial-existing':result=partial_existing(args.root,args.output,allow_local_partial=args.allow_local_partial)
    elif args.command=='render-partial':
        partial_existing_render(args.root,output_directory=args.output);result=dict(status='PARTIAL_CSV_FIGURES_RENDERED_ONLY',forecast_evaluation=False)
    elif args.command=='mos-native-record':
        result=mos_native_stream(args.root,args.accepted_run,args.role,expected_import_receipt_sha256=args.receipt_sha256)
        if args.output is not None:
            path=args.output.resolve();base=args.root.resolve()
            if not path.is_relative_to(base/'.runtime') and not path.is_relative_to(base/'reports/weather_ai/final_benchmark_sources'):
                raise ValueError('New research source record path required')
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2)
    elif args.command=='stage':result=stage_sources(args.root,args.plan,args.output,expected_plan_sha256=args.plan_sha256)
    elif args.command=='run':result=run(args.root,args.output,expected_config_sha256=args.config_sha256)
    else:result=render_tables(args.output)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

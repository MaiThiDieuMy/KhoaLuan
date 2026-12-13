"""Phase 2 ERA5-only forecasting: immutable protocol, features, fit, predictions.

python -m training.weather_ai_baseline.experiment train --experiment-id ID
Evaluation is a separate reproducible stage; no test scores enter selection.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import time
import traceback

import lightgbm as lgb
import numpy as np
import pandas as pd
import psutil

from pipelines.weather.era5_state_dataset import CHANNELS, UNITS, LAT, LON, sha256, verify_dataset, protection_guard
from pipelines.weather.research_reporting import common_cohort, fingerprint_origins

VERSION='era5_phase2_kaggle_v1'
DATASET='era5_surface_6h_v1_20261121'
THRESHOLDS=(.1,1.,5.,10.)
MODELS=('B0','B0_daily','B1','B2_L4','B2_L8','B2_L28','B2_selected','B2_lag_only','B2_no_calendar')
SPLITS=('train_diagnostic','validation','test')


def require_kaggle():
    if not (Path('/kaggle/input').is_dir() and Path('/kaggle/working').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE')):
        raise RuntimeError('Kaggle execution required. Local training/full evaluation/rendering is disabled.')


class CheckpointPause(RuntimeError):
    """Planned compute slice; incomplete experiments cannot be imported."""


NEW_HEADS = 0
MAX_NEW_HEADS = None


def dump(path,value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def csv(path,rows):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    (rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows)).to_csv(path,index=False,float_format='%.15g')


def default_config(experiment_id):
    return dict(experiment_id=experiment_id,version=VERSION,dataset=DATASET,report_date='2026-11-22',
        seed=20261122,threads=4,train_case_budget=180000,validation_case_budget=40000,
        train_diagnostic_origin_budget=512,max_rounds=160,early_stopping=20,
        histories=[4,8,28],horizons=[1,4,12,28,60],leads=list(range(1,61)),
        rain_thresholds=list(THRESHOLDS),climatology_min_count=20,
        bootstrap_replicates=1000,bootstrap_block_days=[30,60],confidence_level=.95,
        bootstrap_interpretation='exploratory nominal CIs, no multiplicity adjustment; no confirmatory significance claim',
        cohort='intersection of all 15 Phase1 configurations; all 18 grid cells',
        training_sampling='uniform without replacement from origin x all 60 leads x all 18 grids; archived case keys; same cases for all heads/ablations',
        selection='per-target trial chosen by fixed validation-case MAE; L chosen by full validation MAE; no test access for selection',
        strategy='one direct lead-conditioned regressor per target/history; 7 heads, shared across all leads; no recursive teacher forcing',
        objective='L2 regression on train-only standardized labels; validation selection uses native-unit MAE',
        postprocessing='tp predicted amount floored at zero; no other clipping',
        feature_contract='own-grid historical seven-variable lags; past-only rolling mean/min/max/population std; lat/lon; lead/log1p lead; origin and valid calendar sin/cos; no future measured fields',
        normalization='frozen Phase1 train-X scaler L/H60; B2 trees use physical input features and standardized labels',
        seasonal_persistence='repeat last observed complete four 6-hour intervals by matching UTC hour; all variables',
        climatology='unique complete states with valid_time <2024-01-01; month x UTC hour x grid mean; sparse fallback UTC hour x grid then grid',
        test_case_selection='first and last common test origin, grid index 0; fixed before test scores',
        trials=[dict(name='t0',num_leaves=15,max_depth=6,lambda_l2=1.),
                dict(name='t1',num_leaves=31,max_depth=8,lambda_l2=5.)],
        fixed_params=dict(objective='regression',metric='l1',learning_rate=.05,min_data_in_leaf=200,
            feature_fraction=.9,bagging_fraction=1.,bagging_freq=0,lambda_l1=0.,max_bin=127,
            deterministic=True,force_col_wise=True,verbosity=-1),
        ablation='lag-only removes rolling; no-calendar removes origin/valid cycles; use selected L/params/rounds, no re-tuning',
        experimental_mode='retrospective perfect-initial-condition; final ERA5; available_at unknown; not operational replay')


def atomic_save(path,values):
    path=Path(path); temporary=path.with_name(path.name+'.partial')
    with temporary.open('wb') as stream: np.save(stream,values,allow_pickle=False)
    temporary.replace(path)


def feature_names(l,rolling=True,calendar=True):
    names=[f'{v}_lag_{k*6}h' for k in range(l) for v in CHANNELS]
    if rolling:
        names += [f'{v}_{stat}_past_{l}' for stat in ('mean','min','max','std') for v in CHANNELS]
    names += ['latitude','longitude','lead_hours','log1p_lead_hours']
    if calendar:
        names += [f'{when}_{cycle}_{fn}' for when in ('origin','valid') for cycle in ('year','day') for fn in ('sin','cos')]
    return names


def features(states,times,origins,lead,grid,l,rolling=True,calendar=True):
    origins=np.asarray(origins,dtype=np.int64); lead=np.asarray(lead,dtype=np.int64); grid=np.asarray(grid,dtype=np.int64)
    if not (np.all((lead>=1)&(lead<=60)) and np.all(origins>=l-1)):
        raise ValueError('Invalid history or forecast lead')
    offsets=np.arange(l)
    history=states[origins[:,None]-offsets[None,:],:,grid[:,None]]
    if not np.isfinite(history).all() or not np.all(times[origins[:,None]-offsets[None,:]]==times[origins,None]-offsets*6):
        raise ValueError('History missing or non-contiguous')
    pieces=[history.reshape(len(origins),-1)]
    if rolling:
        pieces += [getattr(history,stat)(axis=1) for stat in ('mean','min','max','std')]
    lat=np.repeat(LAT,3)[grid]; lon=np.tile(LON,6)[grid]
    pieces += [np.c_[lat,lon,lead*6,np.log1p(lead*6)]]
    if calendar:
        for hours in (times[origins],times[origins]+lead*6):
            stamp=pd.to_datetime(hours*3600,unit='s',utc=True)
            year_phase=2*np.pi*((stamp.dayofyear.to_numpy()-1)+stamp.hour.to_numpy()/24)/np.where(stamp.is_leap_year,366,365)
            day_phase=2*np.pi*stamp.hour.to_numpy()/24
            pieces += [np.c_[np.sin(year_phase),np.cos(year_phase),np.sin(day_phase),np.cos(day_phase)]]
    x=np.concatenate(pieces,axis=1).astype(np.float32)
    if x.shape[1]!=len(feature_names(l,rolling,calendar)):
        raise ValueError('Feature contract dimension mismatch')
    return x


def case_table(origins,budget,seed):
    total=len(origins)*60*18
    ids=np.sort(np.random.default_rng(seed).choice(total,min(total,budget),replace=False))
    return pd.DataFrame(dict(case_id=ids,origin_index=origins[ids//1080],lead_step=(ids//18)%60+1,grid=ids%18))


def persistence(states,origins,daily=False):
    origins=np.asarray(origins)
    steps=np.arange(1,61)
    offsets=(steps-1)%4-3 if daily else np.zeros(60,dtype=int)
    return states[origins[:,None]+offsets[None,:]].astype(np.float32)


def fit_climatology(states,times,min_count=20):
    cutoff=int(pd.Timestamp('2024-01-01',tz='UTC').timestamp()//3600)
    good=np.isfinite(states).all(axis=(1,2))&(times<cutoff)
    stamps=pd.to_datetime(times*3600,unit='s',utc=True)
    means=np.empty((12,4,7,18)); probs=np.empty((12,4,18,4)); counts=np.empty((12,4),dtype=int)
    rows=[]
    for month in range(1,13):
        for hour_slot in range(4):
            ids=np.flatnonzero(good&(stamps.month==month)&(stamps.hour==hour_slot*6))
            counts[month-1,hour_slot]=len(ids)
            fallback='month_hour_grid'
            if len(ids)<min_count:
                ids=np.flatnonzero(good&(stamps.hour==hour_slot*6)); fallback='hour_grid'
            if len(ids)<min_count:
                ids=np.flatnonzero(good); fallback='grid'
            if not len(ids): raise ValueError('No train data for climatology')
            means[month-1,hour_slot]=states[ids].mean(axis=0)
            probs[month-1,hour_slot]=(states[ids,4,:,None]>=np.array(THRESHOLDS)).mean(axis=0)
            for g in range(18):
                for c,var in enumerate(CHANNELS):
                    rows.append(dict(month=month,utc_hour=hour_slot*6,grid=g,target=var,unit=UNITS[c],
                        group_count=int(counts[month-1,hour_slot]),used_count=len(ids),fallback=fallback,
                        mean=means[month-1,hour_slot,c,g],fit_first_hour=int(times[ids.min()]),fit_last_hour=int(times[ids.max()])))
    return means,probs,pd.DataFrame(rows)


def climatology_predictions(means,probs,times,origins):
    valid=times[origins,None]+np.arange(1,61)[None,:]*6
    stamp=pd.to_datetime(valid.ravel()*3600,unit='s',utc=True)
    month=stamp.month.to_numpy()-1; slot=stamp.hour.to_numpy()//6
    return means[month,slot].reshape(len(origins),60,7,18).astype(np.float32),probs[month,slot].reshape(len(origins),60,18,4).astype(np.float32)


def runtime_environment():
    return dict(created_at=datetime.now(timezone.utc).isoformat(),python=sys.version,platform=platform.platform(),
        cpu_logical=os.cpu_count(),ram_total=psutil.virtual_memory().total,ram_available=psutil.virtual_memory().available,
        packages={n:importlib.metadata.version(n) for n in ('lightgbm','numpy','pandas','pyarrow','matplotlib','scipy','psutil')},
        executable=sys.executable,command=sys.argv,random_seed=20261122)


def log_command(out):
    path=out/'sources/commands.log'; path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a',encoding='utf-8') as f:
        f.write(datetime.now(timezone.utc).isoformat()+' '+json.dumps(sys.argv,ensure_ascii=False)+'\n')


def predict_target(booster,states,times,origins,l,c,mean,scale,rolling=True,calendar=True):
    output=np.empty((len(origins),60,18),dtype=np.float32)
    for start in range(0,len(origins),64):
        batch=origins[start:start+64]
        oi=np.repeat(batch,1080); leads=np.tile(np.repeat(np.arange(1,61),18),len(batch)); grids=np.tile(np.arange(18),len(batch)*60)
        x=features(states,times,oi,leads,grids,l,rolling,calendar)
        v=booster.predict(x,num_threads=4)*scale+mean
        if c==4: v=np.maximum(v,0)
        output[start:start+len(batch)]=v.reshape(len(batch),60,18)
    if not np.isfinite(output).all(): raise ValueError('Nonfinite prediction')
    return output


def train(root,experiment_id):
    require_kaggle()
    root=Path(root).resolve()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,90}',experiment_id): raise ValueError('Invalid ID')
    out=root/'reports/weather_ai/phase2'/experiment_id
    if out.exists():
        lock=load(out/'protocol_lock.json')
        if lock.get('training_code_sha256')!=sha256(Path(__file__)):
            raise ValueError('Checkpoint training source differs; start a new experiment')
        if sha256(out/'config.json')!=lock['config_sha256']:
            raise ValueError('Checkpoint configuration changed')
        if (out/'training_complete.json').exists(): return out
    else:
        out.mkdir(parents=True)
    for name in ('predictions','trials','artifacts','metrics','sources/code_snapshot','sources/config_snapshot'):
        (out/name).mkdir(parents=True,exist_ok=True)
    dump(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',stage='verification'))
    log_command(out)
    template=root/'kaggle/weather_ai/phase2/config.json'
    config=load(template) if template.exists() else default_config(experiment_id)
    config['experiment_id']=experiment_id
    if (out/'config.json').exists() and load(out/'config.json')!=config:
        raise ValueError('Checkpoint protocol differs from packaged config')
    dump(out/'config.json',config)
    if not (out/'protocol_lock.json').exists():
        dump(out/'protocol_lock.json',dict(config_sha256=sha256(out/'config.json'),training_code_sha256=sha256(Path(__file__)),locked_at=datetime.now(timezone.utc).isoformat(),
            test_scores_accessed=False,selection_metric='validation MAE per target in native unit',
            official_references=['https://lightgbm.readthedocs.io/en/v4.6.0/pythonapi/lightgbm.train.html',
                'https://lightgbm.readthedocs.io/en/v4.6.0/Parameters.html']))
    environment=runtime_environment()
    if not (out/'environment.json').exists(): dump(out/'environment.json',environment)
    dump(out/'sources/session_environments'/f'{time.time_ns()}.json',environment)
    guard=protection_guard(root); dump(out/'sources/production_guard_before.json',guard)
    dataset=root/'data/weather/research/era5_state'/DATASET
    original_manifest=load(dataset/'manifest.json')
    verified=verify_dataset(dataset)
    windows=pd.read_parquet(dataset/'windows.parquet')
    states=np.load(dataset/'states.npy',allow_pickle=False).reshape(-1,7,18)
    times=np.load(dataset/'valid_hour.npy',allow_pickle=False)
    qc=np.load(dataset/'qc.npy',allow_pickle=False)
    assert len(windows)==193860 and np.isfinite(states).all(axis=(1,2)).sum()==13247
    assert load(dataset/'schema.json')['channels']==list(CHANNELS)
    assert (windows.origin_hour.to_numpy()==times[windows.origin_index]).all()
    assert (times[windows.y_start_index]-windows.origin_hour.to_numpy()==6).all()
    assert (times[windows.y_end_index]==windows.target_end_hour).all()
    cohort=common_cohort(windows)
    cohort['origin_index']=np.searchsorted(times,cohort.origin_hour)
    cohort.to_parquet(out/'artifacts/cohort.parquet',index=False)
    split_origins={s:g.origin_index.to_numpy() for s,g in cohort.groupby('split')}
    selected=np.sort(np.random.default_rng(config['seed']).choice(split_origins['train'],config['train_diagnostic_origin_budget'],replace=False))
    eval_origins=dict(train_diagnostic=selected,validation=split_origins['validation'],test=split_origins['test'])
    counts=[]
    for s,idx in eval_origins.items():
        pd.DataFrame(dict(origin_index=idx,origin_hour=times[idx],origin_utc=pd.to_datetime(times[idx]*3600,unit='s',utc=True))).to_parquet(out/f'predictions/origins_{s}.parquet',index=False)
        counts.append(dict(split=s,origins=len(idx),grid_points=18,leads=60,targets=7,
            reference_values=len(idx)*60*7*18,origin_start_hour=int(times[idx].min()),origin_end_hour=int(times[idx].max()),
            target_end_min_hour=int(times[idx].min()+360),target_end_max_hour=int(times[idx].max()+360),
            cohort_sha256=fingerprint_origins(times[idx])))
        np.save(out/f'predictions/reference_{s}.npy',states[idx[:,None]+np.arange(1,61)[None,:]],allow_pickle=False)
    csv(out/'processing_metrics.csv',counts)
    csv(out/'configuration_comparison.csv',windows.groupby(['L','H','split']).size().rename('native_samples').reset_index())
    shutil.copy2(root/f'reports/weather_ai/phase1/{DATASET}/rejected_samples.csv',out/'metrics/phase1_rejected_samples.csv')
    shutil.copy2(dataset/'manifest.json',out/'sources/config_snapshot/dataset_manifest.json')
    shutil.copy2(dataset/'schema.json',out/'sources/config_snapshot/dataset_schema.json')
    shutil.copy2(dataset/'normalization.json',out/'sources/config_snapshot/normalization.json')
    for source in ['training/weather_ai_baseline/experiment.py','pipelines/weather/era5_state_dataset.py','tests/test_era5_state_dataset.py']:
        dest=out/'sources/code_snapshot'/source; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(root/source,dest)
    input_hashes={f'data/weather/research/era5_state/{DATASET}/{n}':r['sha256'] for n,r in original_manifest['files'].items()}
    input_hashes[f'data/weather/research/era5_state/{DATASET}/manifest.json']=sha256(dataset/'manifest.json')
    for name in ['AGENTS.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',*[f'reports/weather_ai/{n}' for n in ('data_readiness_audit.md','model_feasibility.md','research_plan.md')],f'reports/weather_ai/phase1/{DATASET}/dataset_report.md']:
        input_hashes[name]=sha256(root/name)
        dest=out/'sources/config_snapshot'/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(root/name,dest)
    dump(out/'sources/input_hashes.json',input_hashes)
    dump(out/'dataset_integrity_report.json',dict(phase1_verification=verified,dataset_manifest_sha256=sha256(dataset/'manifest.json'),
        canonical_shape=list(qc.shape),complete_states=int((qc==0).all(axis=(1,2,3)).sum()),sample_configuration_pairs=len(windows),
        input_end_at_origin=True,target_starts_after_origin=True,split_label_intervals_disjoint=True,
        actual_available_at='NOT_AVAILABLE',operational_replay=False))
    # Persist the required pre-fit rainfall distribution for every split. These
    # are target descriptive counts, never test forecasting scores or tuning.
    rain_distribution=[]
    for split,idx in split_origins.items():
        rain=states[idx[:,None]+np.arange(1,61)[None,:],4,:]
        for threshold in THRESHOLDS:
            rain_distribution.append(dict(split=split,threshold_mm_6h=threshold,
                origin_count=len(idx),case_count=rain.size,event_count=int((rain>=threshold).sum()),
                event_fraction=float((rain>=threshold).mean()),mean_mm_6h=float(rain.mean()),
                maximum_mm_6h=float(rain.max()),status='VERIFIED',
                population='common origins x 60 leads x 18 grid; verifying states repeat, not iid'))
    csv(out/'metrics/preflight_rain_distribution.csv',rain_distribution)
    dump(out/'preflight_complete.json',dict(status='VERIFIED',completed_at=datetime.now(timezone.utc).isoformat(),
        before_any_fit=True,dataset_verification_sha256=sha256(out/'dataset_integrity_report.json'),
        rain_distribution_sha256=sha256(out/'metrics/preflight_rain_distribution.csv'),
        protocol_sha256=sha256(out/'protocol_lock.json'),lightgbm_version=lgb.__version__,
        ram_available_bytes=psutil.virtual_memory().available,cpu_count=os.cpu_count(),threads=config['threads']))
    means,probs,clim_groups=fit_climatology(states,times,config['climatology_min_count'])
    np.savez(out/'artifacts/climatology.npz',mean=means,probabilities=probs)
    csv(out/'artifacts/climatology_groups.csv',clim_groups)
    for split in ('train_diagnostic','validation'):
        idx=eval_origins[split]
        for name,daily in [('B0',False),('B0_daily',True)]:
            np.save(out/f'predictions/{name}__{split}.npy',persistence(states,idx,daily),allow_pickle=False)
        cp,prob=climatology_predictions(means,probs,times,idx)
        np.save(out/f'predictions/B1__{split}.npy',cp,allow_pickle=False)
        np.save(out/f'predictions/B1_rain_probability__{split}.npy',prob,allow_pickle=False)
    dump(out/'prediction_schema.json',dict(shape='[origin,lead_step,target,grid]',dtype='float32 predictions, float64 references',
        dataset=DATASET,experiment=experiment_id,models=list(MODELS),channels=list(CHANNELS),units=list(UNITS),leads_hours=list(range(6,361,6)),
        latitude=np.repeat(LAT,3).tolist(),longitude=np.tile(LON,6).tolist(),
        identity='(experiment, model/version, split, origins_<split>.origin_hour, lead, target, grid); valid=origin+lead; interval=(valid-6h,valid] for tp/ssr/str, instant for others',
        provenance='dataset manifest SHA + reference indices + model_registry.json/artifact hashes; no future forecast predictors',
        available_at=None))
    train_cases=case_table(split_origins['train'],config['train_case_budget'],config['seed'])
    val_cases=case_table(split_origins['validation'],config['validation_case_budget'],config['seed']+1)
    for s,cases in [('train',train_cases),('validation',val_cases)]:
        cases.to_parquet(out/f'artifacts/fit_cases_{s}.parquet',index=False)
    norm=load(dataset/'normalization.json')
    registry={}; trial_rows=[]; importance=[]
    best_by_l={}
    for l in config['histories']:
        xtrain=features(states,times,train_cases.origin_index,train_cases.lead_step,train_cases.grid,l)
        xval=features(states,times,val_cases.origin_index,val_cases.lead_step,val_cases.grid,l)
        names=feature_names(l)
        dump(out/f'artifacts/feature_contract_L{l}.json',dict(features=names,L=l,rolling=True,calendar=True))
        predictions=np.lib.format.open_memmap(out/f'predictions/B2_L{l}__validation.npy',mode='w+',dtype='float32',shape=(len(eval_origins['validation']),60,7,18))
        best_by_l[l]={}
        for c,target in enumerate(CHANNELS):
            mu=norm[f'L{l}_H60']['mean'][c]; scale=norm[f'L{l}_H60']['scale'][c]
            ytrain=states[train_cases.origin_index.to_numpy()+train_cases.lead_step.to_numpy(),c,train_cases.grid.to_numpy()]
            yval=states[val_cases.origin_index.to_numpy()+val_cases.lead_step.to_numpy(),c,val_cases.grid.to_numpy()]
            records=[]
            for trial in config['trials']:
                trial_id=f'B2_L{l}_{target}_{trial["name"]}'
                params={**config['fixed_params'],**{k:v for k,v in trial.items() if k!='name'},'num_threads':config['threads'],'seed':config['seed'],
                    'feature_fraction_seed':config['seed'],'bagging_seed':config['seed'],'data_random_seed':config['seed']}
                record=fit_head(out,trial_id,params,xtrain,xval,ytrain,yval,mu,scale,names,config['max_rounds'],config['early_stopping'])
                record.update(L=l,target=target,variant='full',seed=config['seed'])
                records.append(record); trial_rows.append(record)
                csv(out/'trials/trial_registry.csv',trial_rows)
            best=min((r for r in records if r['status']=='SUCCESS'),key=lambda r:r['validation_case_MAE'])
            best_by_l[l][target]=best
            booster=lgb.Booster(model_file=str(out/best['artifact']))
            cache=out/'trials'/best['trial_id']/'full_validation.npy'
            if cache.exists():
                pred=np.load(cache,allow_pickle=False)
            else:
                pred=predict_target(booster,states,times,eval_origins['validation'],l,c,mu,scale)
                atomic_save(cache,pred)
            predictions[:,:,c]=pred
            ref=np.load(out/'predictions/reference_validation.npy',mmap_mode='r')[:,:,c]
            best['full_validation_MAE']=float(np.mean(np.abs(pred.astype(float)-ref)))
            registry[f'B2_L{l}__{target}']=best.copy()
            for name,gain,splits in zip(names,booster.feature_importance('gain'),booster.feature_importance('split')):
                importance.append(dict(model=f'B2_L{l}',target=target,feature=name,gain=gain,splits=splits))
            print(f'Validated L={l} target={target} MAE={best["full_validation_MAE"]:.7g}',flush=True)
        predictions.flush(); del predictions,xtrain,xval
    selected={target:min([registry[f'B2_L{l}__{target}'] for l in config['histories']],key=lambda r:r['full_validation_MAE']) for target in CHANNELS}
    for variant,rolling,calendar in [('B2_lag_only',False,True),('B2_no_calendar',True,False)]:
        for c,target in enumerate(CHANNELS):
            best=selected[target]; l=best['L']; mu=norm[f'L{l}_H60']['mean'][c]; scale=norm[f'L{l}_H60']['scale'][c]
            xt=features(states,times,train_cases.origin_index,train_cases.lead_step,train_cases.grid,l,rolling,calendar)
            xv=features(states,times,val_cases.origin_index,val_cases.lead_step,val_cases.grid,l,rolling,calendar)
            yt=states[train_cases.origin_index.to_numpy()+train_cases.lead_step.to_numpy(),c,train_cases.grid.to_numpy()]
            yv=states[val_cases.origin_index.to_numpy()+val_cases.lead_step.to_numpy(),c,val_cases.grid.to_numpy()]
            record=fit_head(out,f'{variant}_{target}',best['params'],xt,xv,yt,yv,mu,scale,feature_names(l,rolling,calendar),best['best_iteration'],0)
            record.update(L=l,target=target,variant=variant,seed=config['seed'],rolling=rolling,calendar=calendar)
            trial_rows.append(record); registry[f'{variant}__{target}']=record
            csv(out/'trials/trial_registry.csv',trial_rows)
            del xt,xv
    for target,record in selected.items(): registry[f'B2_selected__{target}']=record
    dump(out/'artifacts/model_registry.json',registry)
    csv(out/'artifacts/feature_importance.csv',importance)
    selection_lock=dict(selected=selected,locked_at=datetime.now(timezone.utc).isoformat(),
        protocol_sha256=sha256(out/'protocol_lock.json'),training_code_sha256=sha256(Path(__file__)),
        test_scores_accessed=False,selection_only_validation=True,
        trained_heads=len([r for r in trial_rows if r['status']=='SUCCESS']))
    if not (out/'selection_lock.json').exists(): dump(out/'selection_lock.json',selection_lock)
    # Every fit/selection has finished. Test forecasts may now be produced.
    for split,idx in eval_origins.items():
        if (out/f'predictions/{split}_complete.json').exists(): continue
        for name,daily in [('B0',False),('B0_daily',True)]:
            np.save(out/f'predictions/{name}__{split}.npy',persistence(states,idx,daily),allow_pickle=False)
        cp,prob=climatology_predictions(means,probs,times,idx)
        np.save(out/f'predictions/B1__{split}.npy',cp,allow_pickle=False)
        np.save(out/f'predictions/B1_rain_probability__{split}.npy',prob,allow_pickle=False)
        for model in MODELS[3:]:
            if split=='validation' and model in ('B2_L4','B2_L8','B2_L28'): continue
            arr=np.lib.format.open_memmap(out/f'predictions/{model}__{split}.npy',mode='w+',dtype='float32',shape=(len(idx),60,7,18))
            for c,target in enumerate(CHANNELS):
                record=registry[f'{model}__{target}']; l=record['L']
                booster=lgb.Booster(model_file=str(out/record['artifact']))
                cache=out/'trials'/record['trial_id']/f'prediction_{split}.npy'
                if cache.exists():
                    arr[:,:,c]=np.load(cache,allow_pickle=False)
                else:
                    prediction=predict_target(booster,states,times,idx,l,c,norm[f'L{l}_H60']['mean'][c],norm[f'L{l}_H60']['scale'][c],record.get('rolling',True),record.get('calendar',True))
                    atomic_save(cache,prediction); arr[:,:,c]=prediction
            arr.flush(); del arr
        dump(out/f'predictions/{split}_complete.json',dict(status='VERIFIED'))
        print(f'Predictions completed: {split}, {len(idx)} origins, all 60 leads and 7 targets',flush=True)
    if protection_guard(root)!=guard: raise ValueError('Production guard changed')
    for path,expected in input_hashes.items():
        if sha256(root/path)!=expected: raise ValueError(f'Input modified: {path}')
    dump(out/'training_complete.json',dict(status='VERIFIED',heads=len(trial_rows),successful=sum(r['status']=='SUCCESS' for r in trial_rows),
        failed=sum(r['status']=='FAILED' for r in trial_rows),test_selection_leakage=False,
        artifacts={p.relative_to(out).as_posix():sha256(p) for p in (out/'artifacts').rglob('*') if p.is_file()}))
    return out


def fit_head(out,trial_id,params,xt,xv,yt,yv,mu,scale,names,rounds,patience):
    require_kaggle()
    global NEW_HEADS
    path=out/'trials'/trial_id
    contract=dict(params=params,rounds=rounds,patience=patience,mean=mu,scale=scale,features=names)
    if (path/'result.json').exists():
        record=load(path/'result.json')
        if load(path/'config.json')!=contract or sha256(out/record['artifact'])!=record['artifact_sha256']:
            raise ValueError('Trial checkpoint mismatch')
        return record
    if MAX_NEW_HEADS is not None and NEW_HEADS>=MAX_NEW_HEADS:
        raise CheckpointPause('New-head budget reached; resume this checkpoint on Kaggle')
    NEW_HEADS+=1
    path.mkdir(exist_ok=True)
    dump(path/'config.json',dict(params=params,rounds=rounds,patience=patience,mean=mu,scale=scale,features=names))
    started=time.perf_counter()
    try:
        callbacks=[]; history={}
        callbacks.append(lgb.record_evaluation(history))
        if patience: callbacks.append(lgb.early_stopping(patience,verbose=False))
        a=lgb.Dataset(xt,label=(yt-mu)/scale,feature_name=names,free_raw_data=True)
        b=lgb.Dataset(xv,label=(yv-mu)/scale,reference=a,feature_name=names,free_raw_data=True)
        booster=lgb.train(params,a,num_boost_round=rounds,valid_sets=[a,b],valid_names=['train','validation'],callbacks=callbacks)
        best=booster.best_iteration or rounds
        artifact=path/'model.txt'; booster.save_model(str(artifact),num_iteration=best)
        pred=booster.predict(xv,num_threads=params['num_threads'])*scale+mu
        if '_tp_' in trial_id or trial_id.endswith('_tp'): pred=np.maximum(pred,0)
        pred=pred.astype(np.float32)
        np.save(path/'validation_predictions.npy',pred,allow_pickle=False)
        curves=[]
        for split,values in history.items():
            for iteration,value in enumerate(values['l1'],1):
                curves.append(dict(trial_id=trial_id,split=split,iteration=iteration,MAE=value*scale,
                    metric='MAE before tp floor; native target unit',selected_iteration=best))
        csv(path/'learning_curve.csv',curves)
        record=dict(trial_id=trial_id,status='SUCCESS',artifact=artifact.relative_to(out).as_posix(),
            artifact_sha256=sha256(artifact),validation_case_MAE=float(np.mean(np.abs(pred.astype(float)-yv))),
            best_iteration=int(best),rounds_executed=len(history['train']['l1']),params=params,features=len(names),
            train_rows=len(yt),validation_rows=len(yv),seconds=time.perf_counter()-started)
        dump(path/'result.json',record)
        print(f'{trial_id}: {record["seconds"]:.1f}s, best_round={best}, validation MAE={record["validation_case_MAE"]:.7g}',flush=True)
        return record
    except Exception as exc:
        dump(path/'failed.json',dict(status='FAILED',exception=str(exc),traceback=traceback.format_exc(),seconds=time.perf_counter()-started))
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['train'])
    p.add_argument('--root',type=Path,default=Path('.')); p.add_argument('--experiment-id',required=True)
    args=p.parse_args()
    try:
        out=train(args.root,args.experiment_id); print(f'TRAINING STAGE COMPLETE: {out}',flush=True)
    except Exception as exc:
        out=args.root/'reports/weather_ai/phase2'/args.experiment_id
        if (out/'RUN_INCOMPLETE.json').exists():
            dump(out/'failed_run.json',dict(status='FAILED',stage='train',exception=str(exc),traceback=traceback.format_exc()))
        raise


if __name__=='__main__': main()

"""Kaggle-only Phase 2B fitting; trusted saved-weight adapter and pure helpers.

No test data enters model/threshold/calibration selection. Pure helpers may be
unit tested with explicitly synthetic fixtures; those are not research results.
"""
from __future__ import annotations
import hashlib
import importlib.metadata
from pathlib import Path
import shutil
import time
import traceback

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit

from training.weather_ai_baseline.experiment import (
    require_kaggle, CheckpointPause, features, feature_names, case_table,
    runtime_environment, CHANNELS, UNITS, LAT, LON, DATASET, SPLITS)
from weather_ai.phase2 import pipeline as base
from weather_ai.phase2b.pipeline import EXPERIMENT, BASE_REL, REG_REL, FOLDER


def project_exceedance(probabilities):
    """Exact equal-weight isotonic L2 projection onto p(q1)>=...>=p(q4)."""
    p=np.asarray(probabilities,dtype=float)
    if p.shape[-1]!=4 or not np.isfinite(p).all() or np.any((p<0)|(p>1)):
        raise ValueError('Expected four finite probabilities in [0,1]')
    # Four thresholds permit vectorized enumeration of every contiguous block
    # partition. Each active partition yields a feasible constant-block vector;
    # the minimum SSE partition is the unique isotonic projection.
    flat=p.reshape(-1,4); best=np.zeros_like(flat); error=np.full(len(flat),np.inf)
    for cut in range(8):
        bounds=[0]+[j for j in range(1,4) if cut & (1<<(j-1))]+[4]
        candidate=np.empty_like(flat)
        for a,b in zip(bounds,bounds[1:]):candidate[:,a:b]=flat[:,a:b].mean(axis=1,keepdims=True)
        feasible=np.all(np.diff(candidate,axis=1)<=1e-14,axis=1)
        loss=np.square(candidate-flat).sum(axis=1); use=feasible&(loss<error)
        best[use]=candidate[use];error[use]=loss[use]
    return best.reshape(p.shape)


def calibrated(p, parameters):
    x=logit(np.clip(p,1e-7,1-1e-7))
    return expit(parameters['slope']*x+parameters['intercept'])


def fit_calibrator(p,y):
    p=np.asarray(p,dtype=float); y=np.asarray(y,dtype=float)
    if p.shape!=y.shape or not np.isfinite(p).all() or not np.isin(y,[0,1]).all():
        raise ValueError('Calibration shape/labels')
    if not y.any() or y.all():
        return dict(slope=1.,intercept=0.,status='NOT_AVAILABLE',reason='single-class calibration; identity fallback',N=len(y),events=int(y.sum()))
    x=logit(np.clip(p,1e-7,1-1e-7))
    def loss(z):
        s,b=z; v=s*x+b
        return np.mean(np.logaddexp(0,v)-y*v)+1e-4*((s-1)**2+b*b)
    result=minimize(loss,[1.,0.],method='L-BFGS-B',bounds=[(1e-6,100),(-30,30)])
    if not result.success: raise RuntimeError('Calibration optimization failed: '+str(result.message))
    return dict(slope=float(result.x[0]),intercept=float(result.x[1]),status='VERIFIED',N=len(y),events=int(y.sum()),loss=float(result.fun))


def choose_cutoff(y,p,candidates):
    y=np.asarray(y,dtype=bool); p=np.asarray(p,dtype=float)
    if y.shape!=p.shape or not np.isfinite(p).all(): raise ValueError('Decision inputs')
    trials=[]
    for c in candidates:
        positive=p>=c; h=int((positive&y).sum());m=int((~positive&y).sum());f=int((positive&~y).sum())
        d=h+m+f;trials.append(dict(cutoff=c,hits=h,misses=m,false_alarms=f,CSI=h/d if d else None))
    defined=[r for r in trials if r['CSI'] is not None]
    best=max(defined,key=lambda r:(r['CSI'],r['cutoff'])) if defined else dict(cutoff=.5,CSI=None)
    return best['cutoff'],trials


def validation_roles(hours,config):
    hours=np.asarray(hours); result={}
    for name,(start,end) in config['validation_roles'].items():
        a=int(pd.Timestamp(start,tz='UTC').timestamp()//3600);b=int(pd.Timestamp(end,tz='UTC').timestamp()//3600)
        result[name]=np.flatnonzero((hours>=a)&(hours<b))
        if not len(result[name]):raise ValueError('Empty validation role '+name)
    groups=list(result.values())
    for first,second in zip(groups,groups[1:]):
        if hours[first].max()+360>=hours[second].min()+6:raise ValueError('Validation role labels overlap')
    return result


def inverse_prediction(raw,kind):
    raw=np.asarray(raw,dtype=float)
    if not np.isfinite(raw).all():raise ValueError('Nonfinite model output')
    if kind=='sqrt':return np.square(raw)*1e6
    if kind=='tweedie':return raw*1e6
    if kind=='quantile':return np.maximum(raw,0)
    return raw


def job_specs(config):
    jobs=[dict(key='R1_q'+str(i),kind='binary',threshold=q) for i,q in enumerate(config['rain_thresholds'])]
    jobs += [dict(key='R2_amount',kind='gamma')]
    jobs += [dict(key='R3_q'+str(i),kind='quantile',alpha=q) for i,q in enumerate(config['quantiles'])]
    jobs += [dict(key='S2',kind='sqrt'),dict(key='S3',kind='tweedie')]
    return jobs


def target(y,job):
    k=job['kind']
    if k=='binary':return (y>=job['threshold']).astype(int)
    if k in ('sqrt','tweedie'):
        if np.any(y<0):raise ValueError('Negative SSR labels: investigate contract; never silently clip')
        return np.sqrt(y/1e6) if k=='sqrt' else y/1e6
    return y


def validation_loss(y,p,job):
    if job['kind']=='binary':
        p=np.clip(p,1e-7,1-1e-7);z=y>=job['threshold']
        return float(-np.mean(z*np.log(p)+(1-z)*np.log1p(-p)))
    if job['kind']=='quantile':
        e=y-p;a=job['alpha'];return float(np.maximum(a*e,(a-1)*e).mean())
    return float(np.mean(np.abs(p-y)))


def predict_origins(record,out,states,times,origins):
    model=lgb.Booster(model_file=str(Path(out)/record['artifact']))
    result=np.empty((len(origins),60,18),dtype=np.float32)
    for start in range(0,len(origins),64):
        batch=origins[start:start+64];oi=np.repeat(batch,1080)
        lead=np.tile(np.repeat(np.arange(1,61),18),len(batch));grid=np.tile(np.arange(18),len(batch)*60)
        x=features(states,times,oi,lead,grid,4)
        result[start:start+len(batch)]=inverse_prediction(model.predict(x,num_threads=4),record['kind']).reshape(len(batch),60,18)
    if not np.isfinite(result).all():raise ValueError('Prediction invalid')
    return result


def train(root,max_new_heads=None):
    require_kaggle()
    root=Path(root);out=root/'reports/weather_ai/phase2b'/EXPERIMENT
    config=base.read(root/FOLDER/'config.json')
    if max_new_heads is not None and max_new_heads<1:raise ValueError('Head budget must be >=1')
    if (out/'training_complete.json').exists():return out
    out.mkdir(parents=True,exist_ok=True)
    source_hash=base.sha(Path(__file__))
    code_hashes={n:base.sha(root/n) for n in ['training/weather_ai_phase2b/experiment.py',
        'training/weather_ai_phase2b/evaluation.py','training/weather_ai_baseline/experiment.py','kaggle/weather_ai/phase2b/pipeline.py']}
    lock=dict(config_sha256=base.sha(root/FOLDER/'config.json'),code_sha256=code_hashes,
        baseline_registry_sha256=base.sha(root/REG_REL),test_used_for_selection=False)
    if (out/'protocol_lock.json').exists():
        if base.read(out/'protocol_lock.json')!=lock:raise ValueError('Checkpoint source/config/baseline differs')
    else:base.write(out/'protocol_lock.json',lock)
    for name in ('predictions','trials','models','sources','figures'):(out/name).mkdir(exist_ok=True)
    base.write(out/'RUN_INCOMPLETE.json',dict(stage='training',status='INCOMPLETE'))
    shutil.copy2(root/FOLDER/'config.json',out/'config.json')
    if not (out/'environment.json').exists():base.write(out/'environment.json',runtime_environment())
    baseline=root/BASE_REL;data=root/f'data/weather/research/era5_state/{DATASET}'
    states=np.load(data/'states.npy',mmap_mode='r',allow_pickle=False).reshape(-1,7,18)
    times=np.load(data/'valid_hour.npy',allow_pickle=False)
    origins={s:pd.read_parquet(baseline/f'predictions/origins_{s}.parquet') for s in SPLITS}
    for s in SPLITS:shutil.copy2(baseline/f'predictions/origins_{s}.parquet',out/f'predictions/origins_{s}.parquet')
    roles=validation_roles(origins['validation'].origin_hour,config)
    base.write(out/'validation_roles.json',{name:dict(origins=len(ids),first_hour=int(origins['validation'].origin_hour.iloc[ids[0]]),
        last_hour=int(origins['validation'].origin_hour.iloc[ids[-1]]),purge_hours=360) for name,ids in roles.items()})
    train_cases=pd.read_parquet(baseline/'artifacts/fit_cases_train.parquet')
    all_cases={'train':train_cases}
    for offset,(name,ids) in enumerate(roles.items(),1):
        all_cases[name]=case_table(origins['validation'].origin_index.to_numpy()[ids],config['validation_case_budget'],config['seed']+offset)
    for name,t in all_cases.items():t.to_parquet(out/f'sources/{name}_cases.parquet',index=False)
    base.write(out/'sampling_contract.json',dict(weighting='none',oversampling=False,seed=config['seed'],
        train_sampling='exact frozen Phase 2 uniform cases, same for every candidate; gamma filters positives',
        counts={k:len(t) for k,t in all_cases.items()}))
    matrices={k:features(states,times,t.origin_index,t.lead_step,t.grid,4) for k,t in all_cases.items() if k!='decision'}
    def observed(cases,ch):return states[cases.origin_index.to_numpy()+cases.lead_step.to_numpy(),ch,cases.grid.to_numpy()]
    registry={};rows=[];new=0;sampling=[]
    for job in job_specs(config):
        ch=5 if job['key'].startswith('S') else 4
        yt=observed(train_cases,ch);yv=observed(all_cases['tuning'],ch)
        keep_t=yt>=.1 if job['kind']=='gamma' else np.ones(len(yt),dtype=bool)
        keep_v=yv>=.1 if job['kind']=='gamma' else np.ones(len(yv),dtype=bool)
        if not keep_t.any() or not keep_v.any():raise ValueError('No conditional positive support')
        event_threshold=job.get('threshold',.1)
        for name,values,mask in [('train',yt,keep_t),('tuning',yv,keep_v)]:
            sampling.append(dict(job=job['key'],split=name,threshold_mm_6h=event_threshold if ch==4 else None,
                population_N=len(values),population_events=int((values>=event_threshold).sum()) if ch==4 else None,
                used_N=int(mask.sum()),used_events=int((values[mask]>=event_threshold).sum()) if ch==4 else None,
                class_weight='none',oversampling=False,unit='case count',status='VERIFIED'))
        pd.DataFrame(sampling).to_csv(out/'sampling_metrics.csv',index=False)
        candidates=[]
        for trial in config['trials']:
            trial_id=job['key']+'_'+trial['name'];path=out/'trials'/trial_id;path.mkdir(exist_ok=True)
            record_path=path/'result.json'
            if record_path.exists():
                record=base.read(record_path)
                if base.sha(out/record['artifact'])!=record['sha256']:raise ValueError('Trial weight changed')
            else:
                if max_new_heads is not None and new>=max_new_heads:raise CheckpointPause('Save checkpoint and resume; do not evaluate incomplete trials')
                new+=1;started=time.perf_counter()
                params=dict(objective={'sqrt':'regression','binary':'binary','gamma':'gamma','quantile':'quantile','tweedie':'tweedie'}[job['kind']],
                    metric='binary_logloss' if job['kind']=='binary' else 'quantile' if job['kind']=='quantile' else 'l1',
                    learning_rate=.05,min_data_in_leaf=200,feature_fraction=.9,max_bin=127,
                    num_threads=config['threads'],seed=config['seed'],feature_fraction_seed=config['seed'],
                    deterministic=True,force_col_wise=True,verbosity=-1,
                    **{k:v for k,v in trial.items() if k!='name'})
                if job['kind']=='quantile':params['alpha']=job['alpha']
                if job['kind']=='tweedie':params['tweedie_variance_power']=1.5
                base.write(path/'config.json',dict(job=job,params=params,feature_order=feature_names(4),
                    training_count=int(keep_t.sum()),training_events=int((yt>=event_threshold).sum()) if ch==4 else None,
                    event_threshold_mm_6h=event_threshold if ch==4 else None,natural_sampling=True))
                try:
                    a=lgb.Dataset(matrices['train'][keep_t],label=target(yt[keep_t],job),feature_name=feature_names(4))
                    b=lgb.Dataset(matrices['tuning'][keep_v],label=target(yv[keep_v],job),reference=a)
                    history={}
                    model=lgb.train(params,a,num_boost_round=config['max_rounds'],valid_sets=[a,b],valid_names=['train','tuning'],
                        callbacks=[lgb.record_evaluation(history),lgb.early_stopping(config['early_stopping'],verbose=False)])
                    artifact=path/'model.txt';model.save_model(str(artifact))
                    pred=inverse_prediction(model.predict(matrices['tuning'][keep_v],num_threads=4),job['kind'])
                    np.save(path/'tuning_predictions.npy',pred,allow_pickle=False)
                    record=dict(**job,trial_id=trial_id,artifact=artifact.relative_to(out).as_posix(),sha256=base.sha(artifact),
                        score=validation_loss(yv[keep_v],pred,job),best_iteration=model.best_iteration,
                        seconds=time.perf_counter()-started,status='SUCCESS',params=params,train_count=int(keep_t.sum()),
                        tuning_count=int(keep_v.sum()),feature_order=feature_names(4),seed=config['seed'])
                    curve_unit={'binary':'1','gamma':'mm/6h','quantile':'mm/6h','sqrt':'sqrt(MJ m-2/6h)','tweedie':'MJ m-2/6h'}[job['kind']]
                    curves=[dict(trial_id=trial_id,split=s,iteration=i+1,metric=metric,value=value,unit=curve_unit,
                                 kind=job['kind']) for s,metrics in history.items() for metric,values in metrics.items() for i,value in enumerate(values)]
                    pd.DataFrame(curves).to_csv(path/'learning_curve.csv',index=False)
                    base.write(record_path,record)
                except BaseException:
                    base.write(path/'failed.json',dict(status='FAILED',traceback=traceback.format_exc(),at=base.stamp()))
                    raise
            rows.append(record);candidates.append(record)
            pd.DataFrame(rows).to_csv(out/'trial_registry.csv',index=False)
            print('Completed',trial_id,'tuning score',record['score'],flush=True)
        registry[job['key']]=min(candidates,key=lambda r:(r['score'],r['trial_id']))
    if len(rows)!=config['max_expected_fits']:raise ValueError('Unexpected completed candidate count')
    xc=matrices['calibration'];yc=observed(all_cases['calibration'],4)
    calibrators=[]
    for i,q in enumerate(config['rain_thresholds']):
        record=registry['R1_q'+str(i)]
        p=lgb.Booster(model_file=str(out/record['artifact'])).predict(xc,num_threads=4)
        calibrators.append(fit_calibrator(p,yc>=q))
    decision_ids=roles['decision'];di=origins['validation'].origin_index.to_numpy()[decision_ids]
    probabilities=np.stack([predict_origins(registry['R1_q'+str(i)],out,states,times,di) for i in range(4)],axis=-1)
    for i in range(4):probabilities[...,i]=calibrated(probabilities[...,i],calibrators[i])
    probabilities=project_exceedance(probabilities)
    y=states[di[:,None]+np.arange(1,61)[None,:],4,:]
    cutoff=[];threshold_trials=[]
    for i,q in enumerate(config['rain_thresholds']):
        c,trials=choose_cutoff((y>=q).ravel(),probabilities[...,i].ravel(),config['probability_cutoffs']);cutoff.append(c)
        threshold_trials += [dict(threshold_mm_6h=q,**r) for r in trials]
    cutoff=np.maximum.accumulate(cutoff).tolist()
    pd.DataFrame(threshold_trials).to_csv(out/'threshold_trials.csv',index=False)
    # Selected weights are self-contained under models/, separate from retained
    # challenger trial trees. Copy, never mutate or delete trial artifacts.
    registry={k:dict(r) for k,r in registry.items()}
    for key,r in registry.items():
        dest=out/'models/weights'/(key+'.txt');dest.parent.mkdir(exist_ok=True)
        shutil.copy2(out/r['artifact'],dest)
        r['artifact']=dest.relative_to(out).as_posix()
    base.write(out/'models/model_registry.json',dict(heads=registry,calibrators=calibrators,decision_cutoffs=cutoff,
        feature_source_sha256=base.sha(root/'training/weather_ai_baseline/experiment.py'),experiment_id=EXPERIMENT))
    selection=dict(status='LOCKED_BEFORE_TEST_PREDICTIONS',test_used_for_selection=False,at=base.stamp(),
        config_sha256=base.sha(out/'config.json'),registry_sha256=base.sha(out/'models/model_registry.json'),
        selected={k:r['trial_id'] for k,r in registry.items()},decision_cutoffs=cutoff,
        calibration=calibrators,validation_roles_sha256=base.sha(out/'validation_roles.json'))
    if (out/'selection_lock.json').exists():
        old=base.read(out/'selection_lock.json')
        if old['registry_sha256']!=selection['registry_sha256']:raise ValueError('Selection changed on resume')
    else:base.write(out/'selection_lock.json',selection)
    for split in SPLITS:
        idx=origins[split].origin_index.to_numpy()
        raw=np.stack([predict_origins(registry['R1_q'+str(i)],out,states,times,idx) for i in range(4)],axis=-1)
        sigmoid=np.stack([calibrated(raw[...,i],calibrators[i]) for i in range(4)],axis=-1)
        final=project_exceedance(sigmoid).astype(np.float32)
        amount=predict_origins(registry['R2_amount'],out,states,times,idx)
        quant=np.stack([predict_origins(registry['R3_q'+str(i)],out,states,times,idx) for i in range(4)],axis=-1)
        outputs=dict(R1_raw_probability=raw,R1_sigmoid_probability=sigmoid,R1_probability=final,
            R2=final[...,0]*amount,R2_conditional_amount=amount,R3_raw_quantile=quant,R3_quantile=np.sort(quant,axis=-1))
        for key in ('S2','S3'):outputs[key]=predict_origins(registry[key],out,states,times,idx)
        for key,value in outputs.items():np.save(out/f'predictions/{key}__{split}.npy',np.asarray(value,dtype=np.float32),allow_pickle=False)
        print('Predicted',split,'after selection lock',flush=True)
    oi=int(origins['validation'].origin_index.iloc[0])
    np.savez(out/'models/smoke_input.npz',states=states[oi-3:oi+1].reshape(4,7,6,3),valid_hours=times[oi-3:oi+1],
        qc=np.load(data/'qc.npy',mmap_mode='r')[oi-3:oi+1])
    np.savez(out/'models/smoke_expected.npz',**{k:np.load(out/f'predictions/{k}__validation.npy',mmap_mode='r')[0]
        for k in ('R1_probability','R2','R3_quantile','S2','S3')})
    base.write(out/'models/inference_contract.json',dict(experiment_id=EXPERIMENT,dataset=DATASET,channels=list(CHANNELS),units=list(UNITS),
        latitude=LAT.tolist(),longitude=LON.tolist(),input_shape=[4,7,6,3],timestep_hours=6,lead_hours=list(range(6,361,6)),
        interval='instant first four; last three complete (valid-6h,valid]; no cumulative counters',
        probability_thresholds=config['rain_thresholds'],quantile_levels=config['quantiles'],decision_cutoffs=cutoff,
        rain_amount_unit='mm/6h',ssr_unit='J m-2/6h',conditional_amount_contract=config['conditional_amount'],
        quantile_contract=config['quantile_contract'],library_versions=runtime_environment()['packages'],
        feature_source_sha256=base.sha(root/'training/weather_ai_baseline/experiment.py'),adapter_sha256=source_hash,
        operational_compatibility='NOT_AVAILABLE',input_source='ERA5_final_compatible_6h',
        preprocessing='physical historical features; SSR internally MJ/m2 then inverse; sqrt inverse square or Tweedie log-link',
        fixture_origin='first common validation origin; expected from exported raw validation predictions',
        smoke_tolerance=dict(atol=1e-5,rtol=1e-6)))
    base.write(out/'models/smoke_verification.json',smoke(out))
    base.write(out/'training_complete.json',dict(status='VERIFIED',fits=len(rows),test_used_for_selection=False))
    return out


class ResearchPredictor:
    """Trusted local adapter. No fit calls; no archive module execution."""
    def __init__(self,package):
        self.root=Path(package);self.models=self.root/'models' if (self.root/'models/inference_contract.json').is_file() else self.root
        self.contract=base.read(self.models/'inference_contract.json')
        self.registry=base.read(self.models/'model_registry.json')
        if self.contract['operational_compatibility']!='NOT_AVAILABLE':raise ValueError('Unexpected release assertion')
        if importlib.metadata.version('lightgbm')!=self.contract['library_versions']['lightgbm']:raise ValueError('LightGBM version mismatch')
        if base.sha(Path(__file__))!=self.contract['adapter_sha256']:raise ValueError('Trusted adapter differs')

    def predict(self,states,valid_hours,*,channels,units,latitude,longitude,qc,source):
        import inspect
        c=self.contract;x=np.asarray(states);h=np.asarray(valid_hours)
        if (list(channels)!=c['channels'] or list(units)!=c['units'] or list(latitude)!=c['latitude'] or list(longitude)!=c['longitude']):raise ValueError('Grid/unit/channel mismatch')
        if source!=c['input_source']:raise ValueError('Input source not verified')
        if x.shape!=(4,7,6,3) or np.asarray(qc).shape!=x.shape or np.any(qc) or not np.isfinite(x).all():raise ValueError('Input shape/QC')
        if h.shape!=(4,) or h.dtype.kind not in 'iu' or np.any(h%6) or not np.all(np.diff(h)==6):raise ValueError('History must be contiguous integer UTC hours')
        if base.sha(inspect.getfile(features))!=c['feature_source_sha256']:raise ValueError('Trusted feature source differs')
        z=features(x.reshape(4,7,18),h,np.full(1080,3),np.repeat(np.arange(1,61),18),np.tile(np.arange(18),60),4)
        pred={}
        for key,r in self.registry['heads'].items():
            relative=Path(base.safe_name(r['artifact']))
            if relative.parts[0]!='models':raise ValueError('Invalid model artifact namespace')
            path=(self.models/Path(*relative.parts[1:])).resolve()
            if not path.is_relative_to(self.models.resolve()) or base.sha(path)!=r['sha256']:raise ValueError('Model hash/path')
            model=lgb.Booster(model_file=str(path))
            if model.feature_name()!=r['feature_order'] or r['feature_order']!=feature_names(4):raise ValueError('Feature order')
            pred[key]=inverse_prediction(model.predict(z,num_threads=1),r['kind']).reshape(60,18)
        p=np.stack([calibrated(pred['R1_q'+str(i)],self.registry['calibrators'][i]) for i in range(4)],axis=-1)
        p=project_exceedance(p)
        return dict(R1_probability=p.astype(np.float32),R2=(p[...,0]*pred['R2_amount']).astype(np.float32),
            R3_quantile=np.sort(np.stack([pred['R3_q'+str(i)] for i in range(4)],axis=-1),axis=-1).astype(np.float32),
            S2=pred['S2'].astype(np.float32),S3=pred['S3'].astype(np.float32))


def smoke(package):
    p=Path(package);a=ResearchPredictor(p);c=a.contract
    with np.load(a.models/'smoke_input.npz',allow_pickle=False) as f:
        actual=a.predict(f['states'],f['valid_hours'],channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],qc=f['qc'],source=c['input_source'])
    with np.load(a.models/'smoke_expected.npz',allow_pickle=False) as f:
        differences={}
        for k,v in actual.items():
            if v.shape!=f[k].shape or not np.allclose(v,f[k],**c['smoke_tolerance']):raise ValueError('Inference fixture differs: '+k)
            differences[k]=float(np.abs(v-f[k]).max())
    return dict(status='VERIFIED',values=sum(v.size for v in actual.values()),max_abs_differences=differences,
                scope='one validation-origin saved-weight fixture; not operational verification')

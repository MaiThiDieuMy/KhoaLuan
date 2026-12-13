"""Frozen-classifier calibration and policy experiment, Kaggle only.

Pure helpers are tested on tiny software fixtures; no classifier is retrained.
"""
from __future__ import annotations
from pathlib import Path
import shutil
import time
import traceback
import importlib.metadata

import numpy as np
import pandas as pd
from scipy.optimize import isotonic_regression

from weather_ai.phase2 import pipeline as base
from weather_ai.phase2c.pipeline import EXPERIMENT,DATASET,FOLDER,P2,P2B,REGISTRY,CODE
from training.weather_ai_baseline.experiment import require_kaggle,CheckpointPause,runtime_environment,feature_names,features,CHANNELS,UNITS,LAT,LON
from training.weather_ai_phase2b.experiment import project_exceedance,fit_calibrator,calibrated,choose_cutoff

VARIANTS=['C0_raw','C1_frozen','C2_sigmoid','C3_isotonic','C4_project_then_sigmoid',
    'C5_sigmoid_then_project','C6_isotonic_then_project','C7_horizon_sigmoid_project','C8_project_raw']
COHERENT=['C1_frozen','C5_sigmoid_then_project','C6_isotonic_then_project','C7_horizon_sigmoid_project','C8_project_raw']
GROUPS={'6-24h':(0,4),'day2-3':(4,12),'day4-7':(12,28),'day8-15':(28,60)}
SPLITS=('train_diagnostic','validation','test')


def roles(hours,config):
    hours=np.asarray(hours,dtype=np.int64);groups={}
    for k,(a,b) in config['validation_roles'].items():
        start=int(pd.Timestamp(a,tz='UTC').timestamp()//3600);end=int(pd.Timestamp(b,tz='UTC').timestamp()//3600)
        groups[k]=np.flatnonzero((hours>=start)&(hours<end))
        if not len(groups[k]):raise ValueError('Empty validation role '+k)
    ids=list(groups.values())
    for a,b in zip(ids,ids[1:]):
        if hours[a].max()+config['purge_hours']>=hours[b].min()+6:raise ValueError('Role labels overlap')
    return groups


def fit_calibration(p,y,method,minimum_positive=100,minimum_negative=100):
    p=np.asarray(p,dtype=float).ravel();y=np.asarray(y,dtype=int).ravel()
    if p.shape!=y.shape or not np.isfinite(p).all() or np.any((p<0)|(p>1)) or not np.isin(y,[0,1]).all():raise ValueError('Calibration data')
    n=len(y);events=int(y.sum());support=dict(N=n,events=events,negatives=n-events,method=method)
    if events<minimum_positive or n-events<minimum_negative:
        return dict(type='identity',status='NOT_AVAILABLE',reason='insufficient positive/negative support; identity fallback',**support)
    if method=='sigmoid':return dict(type='sigmoid',parameters=fit_calibrator(p,y),status='VERIFIED',**support)
    if method!='isotonic':raise ValueError('Unknown calibration method')
    x,ids,counts=np.unique(p,return_inverse=True,return_counts=True)
    means=np.bincount(ids,weights=y)/counts
    fit=isotonic_regression(means,weights=counts.astype(float),increasing=True).x
    return dict(type='isotonic',x=x.tolist(),y=fit.tolist(),status='VERIFIED',interpolation='piecewise linear; clip to endpoint; ties aggregated with original case counts',**support)


def transform(p,record,calibrators=None):
    p=np.asarray(p,dtype=float)
    kind=record['type']
    if kind=='identity':return p.copy()
    if kind=='reference':return transform(p,calibrators[record['reference']],calibrators)
    if kind=='sigmoid':return calibrated(p,record['parameters'])
    if kind=='isotonic':return np.interp(p,np.asarray(record['x']),np.asarray(record['y']))
    raise ValueError('Unknown calibrator type')


def apply_variant(raw,frozen,variant,bank):
    raw=np.asarray(raw,dtype=float);frozen=np.asarray(frozen,dtype=float)
    if raw.shape!=frozen.shape or raw.shape[-3:]!=(60,18,4) or not np.isfinite(raw).all() or not np.isfinite(frozen).all() or np.any((raw<0)|(raw>1)) or np.any((frozen<0)|(frozen>1)):
        raise ValueError('Probability contract')
    if variant=='C_selected':variant=bank['selected_variant']
    if variant=='C0_raw':return raw.copy()
    if variant=='C1_frozen':return frozen.copy()
    if variant=='C8_project_raw':return project_exceedance(raw)
    c=bank['calibrators'];result=np.empty_like(raw)
    if variant=='C4_project_then_sigmoid':
        projected=project_exceedance(raw)
        for i in range(4):result[...,i]=transform(projected[...,i],c['project_sig_'+str(i)],c)
        return result
    if variant=='C7_horizon_sigmoid_project':
        for gi,(a,b) in enumerate(GROUPS.values()):
            for i in range(4):result[...,a:b,:,i]=transform(raw[...,a:b,:,i],c[f'h{gi}_{i}'],c)
        return project_exceedance(result)
    prefix='iso_' if variant in ('C3_isotonic','C6_isotonic_then_project') else 'sig_'
    if variant not in ('C2_sigmoid','C3_isotonic','C5_sigmoid_then_project','C6_isotonic_then_project'):raise ValueError('Unknown probability variant')
    for i in range(4):result[...,i]=transform(raw[...,i],c[prefix+str(i)],c)
    return project_exceedance(result) if variant in ('C5_sigmoid_then_project','C6_isotonic_then_project') else result


def decide(probabilities,policy):
    p=np.asarray(probabilities,dtype=float);cut=np.asarray(policy['cutoffs'],dtype=float)
    if p.shape[-1]!=4 or cut.shape!=(4,) or not np.isfinite(p).all() or np.any((p<0)|(p>1)) or np.any((cut<0)|(cut>1)):raise ValueError('Policy contract')
    result=p>=cut
    if policy['rule']=='nested_or':return np.logical_or.accumulate(result[...,::-1],axis=-1)[...,::-1]
    if policy['rule']!='threshold':raise ValueError('Unknown decision rule')
    return result


def cost_cutoff(false_alarm,miss):
    if not np.isfinite([false_alarm,miss]).all() or false_alarm<=0 or miss<=0:raise ValueError('Costs must be positive dimensionless scenarios')
    return false_alarm/(false_alarm+miss)


def validate_bank(bank):
    if bank['experiment_id']!=EXPERIMENT or bank['thresholds']!=[.1,1,5,10] or bank['selected_variant'] not in COHERENT:raise ValueError('Policy bank identity')
    if bank['coherent_variants']!=COHERENT:raise ValueError('Coherent variants')
    required={prefix+str(i) for prefix in ('sig_','iso_','project_sig_') for i in range(4)}|{f'h{g}_{i}' for g in range(4) for i in range(4)}
    if set(bank['calibrators'])!=required:raise ValueError('Calibrator job coverage')
    for k,r in bank['calibrators'].items():
        if r['type']=='reference':
            if not r['reference'].startswith('sig_') or bank['calibrators'][r['reference']]['type']=='reference':raise ValueError('Unsafe calibrator reference')
        elif r['type']=='isotonic':
            x=np.asarray(r['x']);y=np.asarray(r['y'])
            if not len(x) or x.shape!=y.shape or not np.isfinite(x).all() or not np.isfinite(y).all() or np.any(np.diff(x)<=0) or np.any(np.diff(y)<-1e-12) or np.any((y<0)|(y>1)):raise ValueError('Isotonic knots')
        elif r['type']=='sigmoid':
            if r['parameters']['slope']<=0 or not np.isfinite([r['parameters']['slope'],r['parameters']['intercept']]).all():raise ValueError('Sigmoid parameters')
        elif r['type']!='identity':raise ValueError('Calibrator schema')
    expected={f'{p}_{source}' for p in ('P1','P3') for source in ('frozen','selected')}|{'P0','P1_replay','P0_reselected'}|{f'P2_{s}_{i}' for s in ('frozen','selected') for i in range(4)}
    if set(bank['policies'])!=expected:raise ValueError('Policy coverage')
    for name,r in bank['policies'].items():
        cuts=np.asarray(r['cutoffs'])
        if cuts.shape!=(4,) or not np.isfinite(cuts).all() or np.any((cuts<0)|(cuts>1)) or r['probability_variant'] not in ('C1_frozen','C_selected'):raise ValueError('Policy parameters')
        if r['rule'] not in ('threshold','nested_or'):raise ValueError('Policy rule')
        if r['nested'] and r['rule']=='threshold' and np.any(np.diff(cuts)<0):raise ValueError('Invalid nested threshold assertion')
    return True


def fit(root,max_new_fits=None):
    require_kaggle();root=Path(root);out=root/'reports/weather_ai/phase2c'/EXPERIMENT
    cfg=base.read(root/FOLDER/'config.json');out.mkdir(parents=True,exist_ok=True)
    if max_new_fits is not None and max_new_fits<1:raise ValueError('Fit budget must be >=1')
    lock=dict(config_sha256=base.sha(root/FOLDER/'config.json'),code_sha256={n:base.sha(root/n) for n in CODE},
        frozen_registry_sha256=base.sha(root/REGISTRY),test_used_for_selection=False)
    if (out/'protocol_lock.json').exists():
        if base.read(out/'protocol_lock.json')!=lock:raise ValueError('Checkpoint source/config/input differs')
    else:base.write(out/'protocol_lock.json',lock)
    if (out/'fit_complete.json').exists():return out
    for n in ('models/calibrators','probabilities','decisions','predictions','sources','trials','figures'):(out/n).mkdir(parents=True,exist_ok=True)
    shutil.copy2(root/FOLDER/'config.json',out/'config.json')
    if not (out/'environment.json').exists():base.write(out/'environment.json',runtime_environment())
    base.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',stage='calibration_and_policy_fit'))
    source=root/P2B
    origins=pd.read_parquet(source/'predictions/origins_validation.parquet');groups=roles(origins.origin_hour.to_numpy(),cfg)
    base.write(out/'validation_roles.json',{k:dict(origins=len(v),first_hour=int(origins.origin_hour.iloc[v[0]]),last_hour=int(origins.origin_hour.iloc[v[-1]]),purge_hours=360) for k,v in groups.items()})
    raw=np.load(source/'predictions/R1_raw_probability__validation.npy',mmap_mode='r',allow_pickle=False)
    frozen=np.load(source/'predictions/R1_probability__validation.npy',mmap_mode='r',allow_pickle=False)
    y=np.load(root/P2/f'predictions/reference_validation.npy',mmap_mode='r',allow_pickle=False)[:,:,4,:]
    cases=pd.read_parquet(source/'sources/calibration_cases.parquet')
    pos=np.searchsorted(origins.origin_index.to_numpy(),cases.origin_index.to_numpy())
    if np.any(pos>=len(origins)) or not np.array_equal(origins.origin_index.to_numpy()[pos],cases.origin_index) or not np.isin(pos,groups['calibration_fit']).all():raise ValueError('Calibration case origin mismatch/leakage')
    lead=cases.lead_step.to_numpy()-1;grid=cases.grid.to_numpy();cp=np.asarray(raw[pos,lead,grid],dtype=float);cy=y[pos,lead,grid]
    cases.to_parquet(out/'sources/calibration_cases.parquet',index=False)
    projected=project_exceedance(cp);calibrators={};rows=[];new=0
    jobs=[(prefix+str(i),method,cp[:,i] if prefix!='project_sig_' else projected[:,i],cy>=q,None)
          for prefix,method in [('sig_','sigmoid'),('iso_','isotonic'),('project_sig_','sigmoid')] for i,q in enumerate(cfg['rain_thresholds'])]
    for gi,(a,b) in enumerate(GROUPS.values()):
        mask=(lead>=a)&(lead<b)
        jobs += [(f'h{gi}_{i}','sigmoid',cp[mask,i],cy[mask]>=q,'sig_'+str(i)) for i,q in enumerate(cfg['rain_thresholds'])]
    for key,method,p,z,fallback in jobs:
        path=out/'models/calibrators'/(key+'.json')
        if path.exists():record=base.read(path)
        else:
            if max_new_fits is not None and new>=max_new_fits:raise CheckpointPause('Calibration slice complete; resume all fits before evaluation')
            new+=1;started=time.perf_counter()
            try:
                record=fit_calibration(p,z,method,cfg['minimum_positive_events'],cfg['minimum_negative_events'])
                if record['status']=='NOT_AVAILABLE' and fallback:
                    record.update(type='reference',reference=fallback,reason='insufficient horizon support; predeclared global sigmoid fallback')
                record.update(seconds=time.perf_counter()-started,trial_id=key)
                base.write(path,record)
            except BaseException:
                fail=dict(trial_id=key,status='FAILED',reason=traceback.format_exc(),N=len(z),events=int(np.sum(z)))
                base.write(out/'trials'/(key+'_failed.json'),fail);rows.append(fail);pd.DataFrame(rows).to_csv(out/'trial_registry.csv',index=False)
                raise
        calibrators[key]=record
        rows.append({k:v for k,v in record.items() if k not in ('x','y','parameters')})
        pd.DataFrame(rows).to_csv(out/'trial_registry.csv',index=False)
        print('Calibration',key,record['status'],'N',record['N'],'events',record['events'],flush=True)
    bank=dict(experiment_id=EXPERIMENT,thresholds=cfg['rain_thresholds'],calibrators=calibrators,selected_variant='C1_frozen',coherent_variants=COHERENT,policies={},
        frozen_calibrators=base.read(source/'selection_lock.json')['calibration'])
    selection_ids=groups['calibration_selection'];r=np.asarray(raw[selection_ids]);f=np.asarray(frozen[selection_ids]);obs=y[selection_ids,...,None]>=np.array(cfg['rain_thresholds'])
    clim=np.load(root/P2/'predictions/B1_rain_probability__validation.npy',mmap_mode='r')[selection_ids]
    bs_base=np.square(np.asarray(clim,dtype=float)-obs).mean(axis=(0,1,2));scores=[]
    for variant in VARIANTS:
        p=apply_variant(r,f,variant,bank);loss=np.square(p-obs).mean(axis=(0,1,2))
        support=obs.sum(axis=(0,1,2));eligible=variant in cfg['calibration_selection_eligible']
        available=bool(np.all(bs_base>0) and np.all(support>=cfg['minimum_positive_events']) and np.all(obs.size//4-support>=cfg['minimum_negative_events']))
        score=float(np.mean(loss/bs_base)) if available else None
        scores.append(dict(variant=variant,selection_role='calibration_selection',macro_Brier_ratio=score,eligible=eligible,status='VERIFIED' if available else 'NOT_AVAILABLE',reason='' if available else 'insufficient class support or zero Brier baseline'))
    valid=[x for x in scores if x['eligible'] and x['macro_Brier_ratio'] is not None]
    bank['selected_variant']=min(valid,key=lambda r:(r['macro_Brier_ratio'],r['variant']))['variant'] if valid else 'C1_frozen'
    pd.DataFrame(scores).to_csv(out/'calibration_selection.csv',index=False)
    old_trials=pd.read_csv(source/'threshold_trials.csv').sort_values(['CSI','cutoff'],ascending=False)
    replay=old_trials.groupby('threshold_mm_6h',sort=True).first().cutoff.to_list()
    old=base.read(source/'selection_lock.json')['decision_cutoffs']
    bank['policies']['P0']=dict(probability_variant='C1_frozen',cutoffs=old,rule='threshold',nested=True,selection='frozen Phase2B')
    bank['policies']['P1_replay']=dict(probability_variant='C1_frozen',cutoffs=replay,rule='threshold',nested=False,selection='frozen original decision-validation optima before cumulative-max; isolates old rule')
    trials=[];ids=groups['policy_selection'];yp=y[ids]
    for source_name,variant in [('frozen','C1_frozen'),('selected','C_selected')]:
        probs=apply_variant(raw[ids],frozen[ids],variant,bank);cuts=[]
        for i,q in enumerate(cfg['rain_thresholds']):
            target=yp>=q;events=int(target.sum());available=events>=cfg['minimum_positive_events'] and target.size-events>=cfg['minimum_negative_events']
            cut,rr=choose_cutoff(target.ravel(),probs[...,i].ravel(),cfg['probability_cutoffs'])
            if not available:cut=.5
            cuts.append(cut)
            trials += [dict(probability_variant=variant,threshold_mm_6h=q,selection_role='policy_selection',events=events,N=target.size,
                status='VERIFIED' if available else 'NOT_AVAILABLE',reason='' if available else 'insufficient support; cutoff0.5 fallback',**row) for row in rr]
        bank['policies']['P1_'+source_name]=dict(probability_variant=variant,cutoffs=cuts,rule='threshold',nested=False,selection='policy_selection CSI')
        bank['policies']['P3_'+source_name]=dict(probability_variant=variant,cutoffs=cuts,rule='nested_or',nested=True,selection='same independent cutoffs; upward OR closure')
        if source_name=='frozen':bank['policies']['P0_reselected']=dict(probability_variant=variant,cutoffs=np.maximum.accumulate(cuts).tolist(),rule='threshold',nested=True,selection='same Phase2C validation as P1_frozen; cumulative-max only contrast')
        for i,cost in enumerate(cfg['cost_scenarios']):
            bank['policies'][f'P2_{source_name}_{i}']=dict(probability_variant=variant,cutoffs=[cost_cutoff(cost['false_alarm'],cost['miss'])]*4,
                rule='threshold',nested=True,cost=cost,selection='predeclared hypothetical dimensionless costs; no optimization using test')
    pd.DataFrame(trials).to_csv(out/'threshold_trials.csv',index=False)
    validate_bank(bank);base.write(out/'models/policy_calibration_registry.json',bank)
    selected_lock=dict(status='LOCKED_BEFORE_TEST',at=base.stamp(),test_used_for_selection=False,
        config_sha256=base.sha(out/'config.json'),registry_sha256=base.sha(out/'models/policy_calibration_registry.json'),
        selected_variant=bank['selected_variant'],calibration_selection_status='VERIFIED' if valid else 'NOT_AVAILABLE; frozen fallback',
        validation_roles_sha256=base.sha(out/'validation_roles.json'))
    if (out/'selection_lock.json').exists():
        if base.read(out/'selection_lock.json')['registry_sha256']!=selected_lock['registry_sha256']:raise ValueError('Selection changed on resume')
    else:base.write(out/'selection_lock.json',selected_lock)
    for split in SPLITS:
        raw_s=np.load(source/f'predictions/R1_raw_probability__{split}.npy',mmap_mode='r');old_s=np.load(source/f'predictions/R1_probability__{split}.npy',mmap_mode='r')
        shutil.copy2(source/f'predictions/origins_{split}.parquet',out/f'predictions/origins_{split}.parquet')
        for variant in VARIANTS+['C_selected']:
            dst=out/f'probabilities/{variant}__{split}.npy'
            if variant in ('C0_raw','C1_frozen'):shutil.copy2(source/f'predictions/{"R1_raw_probability" if variant=="C0_raw" else "R1_probability"}__{split}.npy',dst)
            else:np.save(dst,apply_variant(raw_s,old_s,variant,bank).astype(np.float32),allow_pickle=False)
        for name,policy in bank['policies'].items():
            probs=np.load(out/f'probabilities/{policy["probability_variant"]}__{split}.npy',mmap_mode='r')
            np.save(out/f'decisions/{name}__{split}.npy',decide(probs,policy),allow_pickle=False)
        print('Locked predictions and decisions',split,flush=True)
    export_models(root,out,bank)
    base.write(out/'fit_complete.json',dict(status='VERIFIED',calibration_trials=len(jobs),classifier_fits=0,
        note='No classifier refit; no iterative learning curves invented',test_used_for_selection=False))
    return out


def export_models(root,out,bank):
    root=Path(root);out=Path(out);frozen=base.read(root/P2B/'models/model_registry.json');heads={}
    for i in range(4):
        r=frozen['heads']['R1_q'+str(i)];target=out/f'models/frozen_classifier_weights/q{i}.txt';target.parent.mkdir(exist_ok=True)
        shutil.copy2(root/P2B/r['artifact'],target)
        heads[str(i)]=dict(path=target.relative_to(out/'models').as_posix(),sha256=base.sha(target),feature_order=r['feature_order'])
    contract=dict(experiment_id=EXPERIMENT,dataset=DATASET,channels=list(CHANNELS),units=list(UNITS),latitude=LAT.tolist(),longitude=LON.tolist(),
        input_shape=[4,7,6,3],raw_probability_shape=[60,18,4],thresholds=bank['thresholds'],target_unit='mm/6h',probability_unit='1',
        interval='(valid-6h,valid]',history='oldest to origin, integer UTC epoch hours, 6h contiguous',
        feature_source_sha256=base.sha(root/'training/weather_ai_baseline/experiment.py'),adapter_sha256=base.sha(Path(__file__)),
        classifier_heads=heads,classifier_version='phase2b_kaggle_v1_20261122_R1_raw',
        library_versions=runtime_environment()['packages'],operational_compatibility='NOT_AVAILABLE',
        scope='research saved-weight raw probabilities and saved-policy replay; no production initialization guarantee')
    base.write(out/'models/inference_contract.json',contract)
    shutil.copy2(root/P2B/'models/smoke_input.npz',out/'models/smoke_history.npz')
    raw=np.load(root/P2B/'predictions/R1_raw_probability__validation.npy',mmap_mode='r')[0]
    old=np.load(root/P2B/'predictions/R1_probability__validation.npy',mmap_mode='r')[0]
    np.savez(out/'models/smoke_input.npz',raw_probability=raw,frozen_probability=old)
    products={'C_selected':np.load(out/'probabilities/C_selected__validation.npy',mmap_mode='r')[0]}
    products.update({name:np.load(out/f'decisions/{name}__validation.npy',mmap_mode='r')[0] for name in bank['policies']})
    np.savez(out/'models/smoke_expected.npz',**products)
    base.write(out/'models/smoke_verification.json',smoke(out))


class ResearchPolicyPredictor:
    """Stateless calibrator/policy adapter; frozen probability replay or weights."""
    def __init__(self,path):
        p=Path(path);self.models=p/'models' if (p/'models/inference_contract.json').is_file() else p
        self.bank=base.read(self.models/'policy_calibration_registry.json');validate_bank(self.bank)
        self.contract=base.read(self.models/'inference_contract.json')
        if self.contract['operational_compatibility']!='NOT_AVAILABLE' or self.contract['adapter_sha256']!=base.sha(Path(__file__)):raise ValueError('Adapter contract/source')

    def replay(self,raw,frozen):
        selected=apply_variant(raw,frozen,'C_selected',self.bank).astype(np.float32)
        probs={'C_selected':selected,'C1_frozen':np.asarray(frozen,dtype=np.float32)}
        return dict(C_selected=selected,**{k:decide(probs[r['probability_variant']],r) for k,r in self.bank['policies'].items()})

    def raw_from_history(self,states,hours,*,channels,units,latitude,longitude,qc,source):
        import lightgbm as lgb
        import inspect
        c=self.contract;s=np.asarray(states);h=np.asarray(hours)
        if source!='ERA5_final_compatible_6h' or list(channels)!=c['channels'] or list(units)!=c['units'] or list(latitude)!=c['latitude'] or list(longitude)!=c['longitude']:raise ValueError('Input source/unit/grid')
        if s.shape!=(4,7,6,3) or np.asarray(qc).shape!=s.shape or np.any(qc) or not np.isfinite(s).all():raise ValueError('History QC')
        if h.shape!=(4,) or h.dtype.kind not in 'iu' or np.any(h%6) or not np.all(np.diff(h)==6):raise ValueError('History time')
        if base.sha(inspect.getfile(features))!=c['feature_source_sha256'] or importlib.metadata.version('lightgbm')!=c['library_versions']['lightgbm']:raise ValueError('Feature/library source')
        x=features(s.reshape(4,7,18),h,np.full(1080,3),np.repeat(np.arange(1,61),18),np.tile(np.arange(18),60),4)
        result=[]
        for i in range(4):
            r=c['classifier_heads'][str(i)];f=(self.models/base.safe_name(r['path'])).resolve()
            if not f.is_relative_to(self.models.resolve()) or base.sha(f)!=r['sha256']:raise ValueError('Classifier weight path/hash')
            model=lgb.Booster(model_file=str(f))
            if model.feature_name()!=r['feature_order'] or r['feature_order']!=feature_names(4):raise ValueError('Feature order')
            result.append(model.predict(x,num_threads=1).reshape(60,18).astype(np.float32))
        return np.stack(result,axis=-1)

    def predict_history(self,states,hours,**schema):
        raw=self.raw_from_history(states,hours,**schema)
        # Match original float32 probability input to the Phase2B sigmoid. The
        # weight fixture and exact replay fixture intentionally remain separate.
        prior=np.stack([calibrated(raw[...,i],r) for i,r in enumerate(self.bank['frozen_calibrators'])],axis=-1)
        frozen=project_exceedance(prior).astype(np.float32)
        return dict(raw_probability=raw,frozen_probability=frozen,**self.replay(raw,frozen))


def smoke(out):
    a=ResearchPolicyPredictor(out)
    with np.load(a.models/'smoke_input.npz',allow_pickle=False) as f:
        raw=f['raw_probability'];products=a.replay(raw,f['frozen_probability'])
    with np.load(a.models/'smoke_expected.npz',allow_pickle=False) as f:
        for k,v in products.items():
            if v.shape!=f[k].shape:raise ValueError('Policy fixture shape')
            if v.dtype==bool:
                if not np.array_equal(v,f[k]):raise ValueError('Policy decisions differ: '+k)
            elif not np.allclose(v,f[k],atol=1e-6,rtol=1e-6):raise ValueError('Calibration fixture differs')
    c=a.contract
    with np.load(a.models/'smoke_history.npz',allow_pickle=False) as f:
        actual=a.raw_from_history(f['states'],f['valid_hours'],channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],qc=f['qc'],source='ERA5_final_compatible_6h')
    if not np.allclose(actual,raw,atol=1e-6,rtol=1e-6):raise ValueError('Frozen weight fixture differs')
    return dict(status='VERIFIED',policy_values=sum(v.size for v in products.values()),raw_weight_values=actual.size,
        raw_max_abs_difference=float(np.max(np.abs(actual-raw))),scope='weight numerical fixture + exact policies on saved raw/frozen probabilities; not operational E2E')

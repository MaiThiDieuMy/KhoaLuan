"""Six non-rain quantile extension on frozen Phase6B chronological roles.

Scientific stages are Kaggle-only. Existing rainfall predictions/locks are read
unchanged; no rainfall fit, warning policy, point-model refit or provider calls.
Pure helpers support bounded software fixtures only, not local weather training.
"""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
import time

import numpy as np
import pandas as pd

from training.weather_ai_probabilistic import experiment as e

VERSION='seven_target_quantile_extension_v1'
TARGETS=('2t','2d','10u','10v','ssr','str')
INDICES=(0,1,2,3,5,6)
ALPHAS=(.1,.5,.9)
DEVELOPMENT=('calibration_fit','calibration_selection')


def protocol():
    """One registered history/model family; no architecture or rainfall search."""
    return dict(version=VERSION,report_date='2026-11-24',future_seed=20261124,
        outer_years=[2020,2021,2022,2023],history=28,alphas=list(ALPHAS),targets=list(TARGETS),
        scientific_fits=72,max_rounds_total=17280,sample_fit_cases=180000,sample_tune_cases=40000,
        calibration_cases=40000,minimum_cases=100,minimum_origin_days=30,batch_origins=8,
        max_rounds=240,early_stopping_rounds=20,threads=4,
        lightgbm=dict(learning_rate=.05,num_leaves=15,max_depth=6,lambda_l2=5,min_data_in_leaf=200,
            max_bin=127,feature_fraction=1.,deterministic=True,force_col_wise=True,num_threads=4,
            verbosity=-1,objective='quantile',metric='None'),
        calibration='global empirical residual offsets per target/alpha on calibration_fit; sorted and SSR-clamped arms; no coverage guarantee',
        selection='mean three-alpha pinball on calibration_selection, per target; tie1e-12 prefers raw_sorted',
        outer_status='historical exposed2020-2023; locked retrospective, not blind',
        rain='frozen Phase6B adjusted quantiles, primary four-event bank, separate pi and joint5 diagnostic; no refit/reselection',
        train_role='base_fit',tune_role='base_tune',available_at='NOT_AVAILABLE: final ERA5 retrospective',
        execution_ready=False,reason='Evaluator/bootstrap/report/importer and sealed runnable input not yet accepted',
        resources=dict(ram_gib=8,threads=4,session_seconds=21600,actual_runtime=None,actual_peak=None),
        CRPS='NOT_AVAILABLE for finite P10/P50/P90; no invented full CDF',operational_approval=False)


def validate_protocol(cfg):
    fixed=protocol()
    # Resource gate may advance only in a new sealed executable version.
    for key in ['version','future_seed','outer_years','history','alphas','targets','scientific_fits','max_rounds_total',
                'sample_fit_cases','sample_tune_cases','calibration_cases','minimum_cases','minimum_origin_days',
                'max_rounds','early_stopping_rounds','threads','lightgbm','train_role','tune_role']:
        if cfg.get(key)!=fixed[key]:raise ValueError('Unregistered extension protocol: '+key)
    return cfg


def case_sample(n_origins,budget,*,seed):
    if not isinstance(n_origins,int) or n_origins<1 or not isinstance(budget,int) or budget<1:
        raise ValueError('Positive origin count and sample budget')
    return np.sort(np.random.default_rng(seed).choice(n_origins*1080,min(n_origins*1080,budget),replace=False)).astype(np.int64)


def pinball(prediction,reference,alphas=ALPHAS):
    q=np.asarray(prediction,dtype=float);y=np.asarray(reference,dtype=float)
    if q.shape!=(*y.shape,len(alphas)) or not y.size or not np.isfinite(q).all() or not np.isfinite(y).all():
        raise ValueError('Finite aligned quantile/reference arrays')
    a=np.asarray(alphas,dtype=float)
    if np.any((a<=0)|(a>=1)) or np.any(np.diff(a)<=0):raise ValueError('Ordered quantile alphas')
    error=y[...,None]-q
    return np.maximum(a*error,(a-1)*error)


def support(ids,origin_hours):
    ids=np.asarray(ids);hours=np.asarray(origin_hours)
    if ids.dtype.kind not in 'iu' or ids.ndim!=1 or len(np.unique(ids))!=len(ids) or np.any(ids<0) or np.any(ids>=len(hours)*1080):
        raise ValueError('Unique sampled case identities')
    e.identity(hours)
    return dict(cases=len(ids),distinct_origins=len(np.unique(ids//1080)),
        origin_days=len(np.unique(hours[ids//1080]//24)))


def projected(q,target):
    if target not in TARGETS:raise ValueError('No rainfall training/adjustment in extension')
    q=np.asarray(q,dtype=float)
    if q.shape[-1]!=3 or not np.isfinite(q).all():raise ValueError('Complete finite quantile triplets')
    result=np.sort(q,axis=-1)
    return np.maximum(result,0.) if target=='ssr' else result


def fit_offset(q,y,ids,origin_hours,*,role,cfg):
    """Global empirical residual quantile, not a distribution/coverage proof."""
    if role!='calibration_fit':raise ValueError('Offsets require calibration_fit, never outer labels')
    validate_protocol(cfg);pinball(q,y);counts=support(ids,origin_hours)
    if len(ids)!=len(y):raise ValueError('Calibration sample count mismatch')
    eligible=counts['cases']>=cfg['minimum_cases'] and counts['origin_days']>=cfg['minimum_origin_days']
    delta=[float(np.quantile(np.asarray(y)-np.asarray(q)[:,j],alpha,method='inverted_cdf')) for j,alpha in enumerate(ALPHAS)] if eligible else [0.,0.,0.]
    return dict(method='empirical_residual_offset',delta=delta,status='FITTED_SOFTWARE_PARAMETERS' if eligible else 'IDENTITY_FALLBACK',
        reason=None if eligible else 'insufficient_sampled_cases_or_origin_days',fit_role=role,support=counts,
        origin_sha256=e.identity(origin_hours),coverage_guarantee=False)


def select_bank(raw,y,record,target,*,role):
    if role!='calibration_selection':raise ValueError('Bank selection requires calibration_selection')
    if record['fit_role']!='calibration_fit' or not np.isfinite(record['delta']).all():raise ValueError('Wrong offset provenance')
    banks={'raw_sorted':projected(raw,target),'offset_sorted':projected(np.asarray(raw)+record['delta'],target)}
    scores={k:float(pinball(q,y).mean()) for k,q in banks.items()}
    best=min(scores.values());chosen=next(k for k in banks if scores[k]<=best+1e-12)
    return dict(selected_bank=chosen,scores=scores,selection_role=role,outer_used=False,
        target=target,offset=record,calibration_claim='EXPERIMENTAL; empirical adjustment, no independent coverage guarantee')


def apply_bank(raw,lock):
    if lock.get('selection_role')!='calibration_selection' or lock.get('outer_used') is not False:raise ValueError('Invalid selection lock')
    if lock['selected_bank'] not in {'raw_sorted','offset_sorted'}:raise ValueError('Unknown bank')
    offset=lock['offset']['delta'] if lock['selected_bank']=='offset_sorted' else np.zeros(3)
    return projected(np.asarray(raw)+offset,lock['target'])


def assemble_quantiles(nonrain,rain):
    """Preserve rainfall bytes; new bank axes = origin,lead,target,grid,alpha."""
    a=np.asarray(nonrain);r=np.asarray(rain)
    if a.ndim!=5 or a.shape[1:]!=(60,6,18,3) or r.shape!=(len(a),60,18,3):raise ValueError('Exact seven-target shapes')
    if a.dtype!=np.float32 or r.dtype!=np.float32 or not np.isfinite(a).all() or not np.isfinite(r).all():raise ValueError('Float32 finite products')
    if np.any(np.diff(a,axis=-1)<0) or np.any(np.diff(r,axis=-1)<0) or np.any(r<0) or np.any(a[:,:,4]<0):raise ValueError('Quantile support/crossing')
    result=np.empty((len(a),60,7,18,3),dtype=np.float32)
    result[:,:,INDICES]=a;result[:,:,4]=r
    if not np.array_equal(result[:,:,4],r):raise ValueError('Frozen rain bank changed')
    return result


class PrefixQuantiles:
    """Unique base-fit label states, month/UTC/grid fallback, no outer fit."""
    def __init__(self,data,fold):
        self.data=data;self.fold=fold;self.cache={}
        self.indices=pd.read_parquet(data.root/f'inputs/p0_prefix_{fold}.parquet').state_index.to_numpy(np.int64)
        fit=data.part(fold,'base_fit');expected=np.unique((fit.origin_index.to_numpy()[:,None]+np.arange(1,61)).ravel())
        if not np.array_equal(self.indices,expected) or data.hours[self.indices].max()>=data.part(fold,'base_tune').origin_hour.min():
            raise ValueError('Prefix climatology identity/chronology')
        self.time=pd.to_datetime(data.hours[self.indices],unit='h',utc=True)
    def values(self,target,month,hour,grid):
        key=(target,month,hour,grid)
        if key not in self.cache:
            if target not in TARGETS:raise ValueError('Non-rain target required')
            mask=(self.time.month==month)&(self.time.hour==hour)
            fallback='month_valid_hour_grid'
            if mask.sum()<100:mask=self.time.hour==hour;fallback='valid_hour_grid'
            if mask.sum()<100:mask=np.ones(len(self.indices),bool);fallback='prefix_grid'
            values=np.asarray(self.data.flat[self.indices[mask],e.CHANNELS.index(target),grid],dtype=float)
            if not len(values) or not np.isfinite(values).all():raise ValueError('No finite prefix support')
            self.cache[key]=(np.quantile(values,ALPHAS,method='inverted_cdf'),len(values),fallback)
        return self.cache[key]
    def predict(self,fold,role,ids,target):
        if fold!=self.fold:raise ValueError('Prefix fold mismatch')
        oi,lead,g=self.data.keys(fold,role,ids);t=pd.to_datetime(self.data.hours[oi]+lead*6,unit='h',utc=True)
        result=np.empty((len(ids),3),dtype=float);codes=t.month.to_numpy()*1000+t.hour.to_numpy()*20+g
        for code in np.unique(codes):
            mask=codes==code;i=np.flatnonzero(mask)[0]
            result[mask]=self.values(target,int(t.month[i]),int(t.hour[i]),int(g[i]))[0]
        return result


def verify_input(root):
    from pipelines.weather.surface_artifacts import safe_name
    root=Path(root);manifest=e.read(root/'extension_manifest.json')
    if manifest.get('version')!=VERSION:raise ValueError('Wrong extension input version')
    for rel,h in manifest['files'].items():
        safe_name(rel);path=root/rel
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or e.sha(path)!=h:raise ValueError('Extension input hash/path')
    return validate_protocol(e.read(root/'extension_config.json'))


def binding(root,out):
    expected=dict(input_manifest_sha256=e.sha(Path(root)/'extension_manifest.json'),config_sha256=e.sha(Path(root)/'extension_config.json'))
    if (Path(out)/'run_binding.json').exists():
        if e.read(Path(out)/'run_binding.json')!=expected:raise ValueError('Run input/config changed')
    else:e.write(Path(out)/'run_binding.json',expected)
    return expected


def trial_folder(out,fold,target,alpha):return Path(out)/f'models/{fold}/{target}/q{alpha}'


def preserve_uncommitted(folder,out):
    """Resume recomputes only uncommitted work, retaining every old attempt."""
    folder=Path(folder);out=Path(out)
    if folder.exists():
        if (folder/'receipt.json').exists():raise ValueError('Never quarantine a committed partition')
        quarantine=out/'failed_uncommitted';quarantine.mkdir(parents=True,exist_ok=True)
        folder.rename(quarantine/('_'.join(folder.relative_to(out).parts)+'_'+str(time.time_ns())))


def samples(data,fold,role,target,alpha,cfg):
    if role not in {'base_fit','base_tune'}:raise ValueError('Model samples require base fit/tune')
    if target not in TARGETS or alpha not in ALPHAS:raise ValueError('Unregistered target/alpha')
    part=data.part(fold,role);ids=case_sample(len(part),cfg['sample_fit_cases'] if role=='base_fit' else cfg['sample_tune_cases'],
        seed=e.seed(cfg,fold,target,alpha,role))
    oi,lead,grid=data.keys(fold,role,ids);y=np.asarray(data.flat[oi+lead,e.CHANNELS.index(target),grid],dtype=np.float64)
    if not np.isfinite(y).all():raise ValueError('Nonfinite sampled labels')
    return ids,y,support(ids,part.origin_hour.to_numpy(np.int64))


def fit(root,out,*,max_new_fits=None):
    e.require_kaggle(root);cfg=verify_input(root);out=Path(out);bound=binding(root,out)
    gate=e.read(out/'preflight.json')
    if not cfg.get('execution_ready') or gate.get('status')!='GO_QUANTILE_EXECUTION':raise ValueError('Quantile execution gate not accepted')
    if gate['input_sha256']!=bound['input_manifest_sha256'] or gate['config_sha256']!=bound['config_sha256']:raise ValueError('Preflight binding')
    if max_new_fits is not None and max_new_fits<1:raise ValueError('Positive fit slice')
    import lightgbm as lgb
    committed=0
    with e.Data(root) as data:
        for fold in cfg['outer_years']:
            prefix=PrefixQuantiles(data,fold)
            for target in TARGETS:
                for alpha in ALPHAS:
                    e.deadline();folder=trial_folder(out,fold,target,alpha);receipt=folder/'receipt.json'
                    if receipt.exists():
                        record=e.read(receipt)
                        if record['binding']!=bound:raise ValueError('Committed fit binding changed')
                        for name,h in record['files'].items():
                            if e.sha(folder/name)!=h:raise ValueError('Committed trial changed')
                        continue
                    if max_new_fits is not None and committed>=max_new_fits:raise e.Pause('Fit slice complete; same input/run, no scope reduction')
                    preserve_uncommitted(folder,out)
                    folder.mkdir(parents=True,exist_ok=False);e.write(folder/'RUN_INCOMPLETE.json',dict(fold=fold,target=target,alpha=alpha,binding=bound))
                    try:
                        started=time.perf_counter();fit_ids,y,fs=samples(data,fold,'base_fit',target,alpha,cfg)
                        tune_ids,yt,ts=samples(data,fold,'base_tune',target,alpha,cfg)
                        for name,a in [('fit_case_ids',fit_ids),('tune_case_ids',tune_ids),('tune_reference',yt)]:e.save(folder/(name+'.npy'),a)
                        fallback=any(s['cases']<cfg['minimum_cases'] or s['origin_days']<cfg['minimum_origin_days'] for s in [fs,ts])
                        curves={};best=0;params={**cfg['lightgbm'], 'alpha':alpha,'seed':e.seed(cfg,fold,target,alpha,'fit')}
                        if fallback:prediction=prefix.predict(fold,'base_tune',tune_ids,target)[:,ALPHAS.index(alpha)]
                        else:
                            x=data.x(fold,'base_fit',fit_ids,28);xt=data.x(fold,'base_tune',tune_ids,28)
                            train=lgb.Dataset(x,label=y,feature_name=e.names(28));tune=lgb.Dataset(xt,label=yt,reference=train,feature_name=e.names(28))
                            model=lgb.train(params,train,num_boost_round=cfg['max_rounds'],valid_sets=[train,tune],valid_names=['train','tune'],
                                feval=lambda p,ds:('pinball',float(pinball(np.asarray(p)[:,None],ds.get_label(),[alpha]).mean()),False),
                                callbacks=[lgb.early_stopping(cfg['early_stopping_rounds'],verbose=False),lgb.record_evaluation(curves),lgb.log_evaluation(40)])
                            best=int(model.best_iteration);model.save_model(str(folder/'model.txt'),num_iteration=best)
                            prediction=model.predict(xt,num_iteration=best,num_threads=cfg['threads'])
                            del x,xt,train,tune,model
                        e.save(folder/'tune_prediction.npy',np.asarray(prediction,dtype=np.float64))
                        e.csv(folder/'learning_curve.csv',[dict(iteration=i+1,role=r,loss_name='pinball',value=float(v)) for r,bank in curves.items() for i,v in enumerate(bank['pinball'])],columns=['iteration','role','loss_name','value'])
                        record=dict(binding=bound,fold=fold,target=target,alpha=alpha,L=28,status='PREFIX_FALLBACK' if fallback else 'FITTED',
                            fallback_reason='sampled_case_or_day_support' if fallback else None,fit_support=fs,tune_support=ts,best_iteration=best,
                            tune_pinball=float(pinball(np.asarray(prediction)[:,None],yt,[alpha]).mean()),feature_names=e.names(28),params=params,
                            fit_origin_sha256=e.identity(data.part(fold,'base_fit').origin_hour.to_numpy(np.int64)),
                            tune_origin_sha256=e.identity(data.part(fold,'base_tune').origin_hour.to_numpy(np.int64)),
                            seconds=time.perf_counter()-started,normalization='none; physical inputs and target units; no fit on outer')
                        (folder/'RUN_INCOMPLETE.json').unlink()
                        record['files']={p.name:e.sha(p) for p in folder.iterdir() if p.is_file()}
                        e.write(receipt,record);committed+=1
                    except Exception as exc:
                        e.write(folder/'failed_trial.json',dict(status='FAILED_UNCOMMITTED',type=type(exc).__name__,at=e.stamp()));raise
    return dict(status='QUANTILE_FITS_COMMITTED',new_trials=committed,registered_slots=72,operational=False)


def raw_prediction(data,prefix,out,fold,role,ids,target,cfg):
    import lightgbm as lgb
    result=np.empty((len(ids),3),np.float32);x=None
    for j,alpha in enumerate(ALPHAS):
        key=(VERSION,fold,target,alpha);folder=trial_folder(out,fold,target,alpha)
        if key not in data.model_cache:
            rec=e.read(folder/'receipt.json')
            if rec['binding']!=e.read(Path(out)/'run_binding.json'):raise ValueError('Reload input/config binding changed')
            for name,h in rec['files'].items():
                if e.sha(folder/name)!=h:raise ValueError('Reload source changed')
            model=lgb.Booster(model_file=str(folder/'model.txt')) if rec['status']=='FITTED' else None
            if model is not None and model.feature_name()!=e.names(28):raise ValueError('Quantile feature order changed')
            if rec['status'] not in {'FITTED','PREFIX_FALLBACK'}:raise ValueError('Unaccepted model status')
            data.model_cache[key]=(rec,model)
        rec,model=data.model_cache[key]
        if rec['status']=='PREFIX_FALLBACK':result[:,j]=prefix.predict(fold,role,ids,target)[:,j]
        else:
            if x is None:x=data.x(fold,role,ids,28)
            result[:,j]=model.predict(x,num_iteration=rec['best_iteration'],num_threads=cfg['threads'])
    if not np.isfinite(result).all():raise ValueError('Nonfinite quantile forecasts')
    return result


def predict_role(root,out,role):
    e.require_kaggle(root);cfg=verify_input(root);out=Path(out);bound=binding(root,out)
    if role not in (*DEVELOPMENT,'outer_evaluation'):raise ValueError('Unregistered quantile prediction role')
    if role=='outer_evaluation':
        complete=e.read(out/'calibration_complete.json')
        if complete['binding']!=bound:raise ValueError('Lock all calibrations before outer inference')
        for fold,h in complete['locks'].items():
            if e.sha(out/f'locks/{fold}.json')!=h:raise ValueError('Calibration lock changed')
    from numpy.lib.format import open_memmap
    with e.Data(root) as data:
        for fold in cfg['outer_years']:
            folder=out/f'predictions/{fold}/{role}';commit=folder/'receipt.json'
            if commit.exists():
                saved=e.read(commit)
                if saved['binding']!=bound:raise ValueError('Prediction binding changed')
                for name,h in saved['files'].items():
                    if e.sha(folder/name)!=h:raise ValueError('Committed prediction changed')
                continue
            preserve_uncommitted(folder,out)
            folder.mkdir(parents=True,exist_ok=False);prefix=PrefixQuantiles(data,fold);part=data.part(fold,role);N=len(part)
            # An interrupted partition is retained; operator may quarantine it,
            # never silently overwrite partial numerical evidence on resume.
            raw=open_memmap(folder/'raw_nonrain.partial.npy',mode='w+',dtype='float32',shape=(N,60,6,18,3))
            ref=open_memmap(folder/'reference_nonrain.partial.npy',mode='w+',dtype='float64',shape=(N,60,6,18))
            try:
                for start in range(0,N,cfg['batch_origins']):
                    e.deadline();stop=min(start+cfg['batch_origins'],N);ids=np.arange(start*1080,stop*1080,dtype=np.int64)
                    oi,lead,g=data.keys(fold,role,ids)
                    for ci,target in enumerate(TARGETS):
                        raw[start:stop,:,ci]=raw_prediction(data,prefix,out,fold,role,ids,target,cfg).reshape(stop-start,60,18,3)
                        ref[start:stop,:,ci]=data.flat[oi+lead,e.CHANNELS.index(target),g].reshape(stop-start,60,18)
                    raw.flush();ref.flush()
            finally:raw._mmap.close();ref._mmap.close()
            for name in ['raw_nonrain','reference_nonrain']:(folder/(name+'.partial.npy')).rename(folder/(name+'.npy'))
            e.save(folder/'origin_hours.npy',part.origin_hour.to_numpy(np.int64))
            e.write(commit,dict(binding=bound,fold=fold,role=role,shape=[N,60,6,18,3],files={p.name:e.sha(p) for p in folder.iterdir() if p.is_file()},
                units='K,K,m s-1,m s-1,J m-2/6h,J m-2/6h',at=e.stamp()))
    return dict(status='QUANTILE_ROLE_PREDICTED',role=role)


def calibrate(root,out):
    e.require_kaggle(root);cfg=verify_input(root);out=Path(out);bound=binding(root,out)
    with e.Data(root) as data,ExitStack() as stack:
        for fold in cfg['outer_years']:
            path=out/f'locks/{fold}.json'
            if path.exists():
                if e.read(path)['binding']!=bound:raise ValueError('Calibration binding changed')
                continue
            banks={}
            for role in DEVELOPMENT:
                folder=out/f'predictions/{fold}/{role}';receipt=e.read(folder/'receipt.json')
                if receipt['binding']!=bound:raise ValueError('Development binding changed')
                for name,h in receipt['files'].items():
                    if e.sha(folder/name)!=h:raise ValueError('Development partition changed')
                banks[role]=(stack.enter_context(e.mapped(folder/'raw_nonrain.npy')),stack.enter_context(e.mapped(folder/'reference_nonrain.npy')))
            locks={}
            for ci,target in enumerate(TARGETS):
                sampled={}
                for role in DEVELOPMENT:
                    part=data.part(fold,role);ids=case_sample(len(part),cfg['calibration_cases'],seed=e.seed(cfg,fold,target,role))
                    # Explicit target channel before flatten: no transposed case identities.
                    raw,ref=banks[role];sampled[role]=(raw[:,:,ci].reshape(-1,3)[ids],ref[:,:,ci].reshape(-1)[ids],ids,part.origin_hour.to_numpy(np.int64))
                    e.save(out/f'calibration_samples/{fold}_{target}_{role}.npy',ids)
                q,y,ids,h=sampled['calibration_fit'];offset=fit_offset(q,y,ids,h,role='calibration_fit',cfg=cfg)
                q,y,_,_=sampled['calibration_selection'];locks[target]=select_bank(q,y,offset,target,role='calibration_selection')
            e.write(path,dict(binding=bound,fold=fold,targets=locks,outer_used=False))
    e.write(out/'calibration_complete.json',dict(binding=bound,locks={str(f):e.sha(out/f'locks/{f}.json') for f in cfg['outer_years']}))
    return dict(status='CALIBRATION_LOCKED_BEFORE_OUTER',folds=4,targets=6)

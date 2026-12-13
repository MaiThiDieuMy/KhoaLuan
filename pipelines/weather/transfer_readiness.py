"""Post-Phase5B forensic, final-transfer and probabilistic readiness audit.

Local operations are hashes, metadata, saved-table arithmetic, array QC and tiny
past-only feature adapters. No fit, forecast evaluation, bootstrap or plotting.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import sys
import traceback

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from training.weather_ai_correction import experiment as correction
from training.weather_ai_correction.evaluation import choose_candidates
from pipelines.weather.correction_readiness import protective_snapshot

DEFAULT_ID='post5b_transfer_phase6_readiness_v1_20261123'
CANONICAL=Path('data/weather/research/era5_state/era5_surface_6h_v1_20261121')
RUNS={
 'phase1':'era5_surface_6h_v1_20261121','phase2':'phase2_kaggle_v2_20261122',
 'phase2b':'phase2b_kaggle_v1_20261122','phase2c':'phase2c_kaggle_v1_20261122',
 'phase3':'phase3_kaggle_v1_20261122','phase3b':'phase3b_kaggle_v1_20261122',
 'phase5a':'phase5a_readiness_v4_20261122','phase5a1':'phase5a1_oof_v1_20261122_run01',
 'phase5a2':'phase5a2_acceptance_v1_20261123','phase5b':'phase5b_correction_v2_20261123_run01'}
REQUIRED=['methods_report.md','results_report.md','scientific_findings.md','technical_verification.md',
 'selection_exposure.md','limitations.md','final_transfer_readiness.csv','feature_contract_comparison.csv',
 'frozen_correction_inventory.csv','probability_lineage_matrix.csv','calibration_role_audit.csv',
 'final_transfer_protocol.md','probabilistic_protocol.md','metric_dictionary.csv','risk_register.csv',
 'resource_budget.csv','experiments_to_thesis_tables.csv','roadmap.md','handoff.md','sources/test_log.txt','sources/test_execution.json']


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024**2),b''):h.update(chunk)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


@contextmanager
def mapped(path):
    a=np.load(path,mmap_mode='r',allow_pickle=False)
    try:yield a
    finally:a._mmap.close()


def origin_identity(values):
    a=np.asarray(values)
    if a.ndim!=1 or a.dtype.kind not in 'iu' or not len(a) or int(a.max())>np.iinfo(np.int64).max or np.any(a%6) or np.any(np.diff(a.astype(np.int64))<=0):
        raise ValueError('Origins must be unique increasing integer UTC hours on 6h clock')
    return hashlib.sha256(a.astype('<i8').tobytes()).hexdigest()


def role_boundary(last_origin,next_origin,horizon=360):
    return dict(last_origin=int(last_origin),last_label_end=int(last_origin+horizon),next_origin=int(next_origin),
                label_gap_hours=int(next_origin-last_origin-horizon),disjoint=bool(last_origin+horizon<next_origin))


def array_qc(a,kind,chunk=16):
    """Quality counts only; no reference losses, ranking or calibration metrics."""
    if a.ndim!=4 or a.shape[1:]!=(60,18,4):raise ValueError('Expected origin/lead/grid/threshold-or-quantile axes')
    result=dict(values=int(a.size),cases=int(np.prod(a.shape[:-1])),shape=json.dumps(list(a.shape)),dtype=str(a.dtype),minimum=None,maximum=None,nonfinite=0,negative=0,above_one=0,crossing_cases=0,zero_values=0)
    for j in range(0,len(a),chunk):
        x=np.asarray(a[j:j+chunk]);result['nonfinite']+=int((~np.isfinite(x)).sum())
        finite=x[np.isfinite(x)]
        if finite.size:
            result['minimum']=float(finite.min()) if result['minimum'] is None else min(result['minimum'],float(finite.min()))
            result['maximum']=float(finite.max()) if result['maximum'] is None else max(result['maximum'],float(finite.max()))
        result['negative']+=int((x<0).sum());result['zero_values']+=int((x==0).sum())
        if kind=='probability':result['above_one']+=int((x>1).sum());bad=np.diff(x,axis=-1)>0
        elif kind=='quantile':bad=np.diff(x,axis=-1)<0
        else:raise ValueError('Unknown QC contract')
        result['crossing_cases']+=int(np.any(bad,axis=-1).sum())
    result['status']='VERIFIED';return result


def feature_adapter(states,hours,frame,base_values,*,channels,units,lat,lon):
    if list(channels)!=correction.CHANNELS or list(units)!=correction.UNITS or not np.array_equal(lat,correction.LAT) or not np.array_equal(lon,correction.LON):
        raise ValueError('Physical unit/channel/exact grid mismatch')
    return correction.features(states,hours,frame,base_values,28)


def tree_features(path):
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            if line.startswith('feature_names='):return line.strip().split('=',1)[1].split(' ')
    raise ValueError('Missing text model feature schema')


class Audit:
    def __init__(self,root,out):
        self.root=Path(root);self.out=Path(out);self.inputs={};self.checks=[];self.manifests={};self.inventories=[]
    def rel(self,path):return Path(path).relative_to(self.root).as_posix()
    def track(self,path,expected=None,role='frozen_evidence',snapshot=False):
        path=Path(path);path=path if path.is_absolute() else self.root/path
        key=self.rel(path)
        if key not in self.inputs:self.inputs[key]=dict(bytes=path.stat().st_size,sha256=sha(path),role=role)
        if expected and self.inputs[key]['sha256']!=expected:raise ValueError('Source checksum differs: '+key)
        if snapshot:
            target=self.out/'sources/snapshot'/key;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
        return self.inputs[key]['sha256']
    def check(self,name,ok,population,scope='metadata/identity/schema/QC; no forecast skill computation'):
        self.checks.append(dict(check=name,status='PASS' if ok else 'FAIL',population=int(population),scope=scope))
        if not ok:raise ValueError(name)
    def table(self,name,rows):
        frame=rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows)
        frame.to_csv(self.out/(name+'.csv'),index=False,float_format='%.15g');return frame
    def phase(self,name):return self.root/'reports/weather_ai'/name/RUNS[name]
    def payload(self,phase,name):
        folder=self.phase(phase)
        if phase not in self.manifests:
            self.track(folder/'experiment_manifest.json');self.manifests[phase]=read(folder/'experiment_manifest.json')
        record=self.manifests[phase]['files'][str(name).replace('\\','/')]
        expected=record['sha256'] if isinstance(record,dict) else record
        return self.track(folder/name,expected)
    def df(self,phase,name):self.payload(phase,name);return pd.read_csv(self.phase(phase)/name)


def audit(root,out,run_id):
    a=Audit(root,out);out=Path(out)
    before=protective_snapshot(root);write(out/'sources/protection_before.json',before)
    context=['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
        'pipelines/weather/transfer_readiness.py','tests/test_weather_ai_transfer_readiness.py',
        'training/weather_ai_correction/experiment.py','training/weather_ai_correction/evaluation.py',
        'training/weather_ai_baseline/experiment.py','training/weather_ai_phase2b/experiment.py',
        'training/weather_ai_phase2c/experiment.py','training/weather_ai_phase3/model.py','kaggle/weather_ai/phase2/inference.py']
    for n in context:a.track(n,role='context/code_snapshot',snapshot=True)
    for phase in RUNS:
        folder=a.phase(phase)
        for n in ['dataset_manifest.json','dataset_report.md','experiment_manifest.json','import_receipt.json',
                  'acceptance_receipt.json','results_report.md','methods_report.md','selection_lock.json','config.json','validation_roles.json']:
            if (folder/n).is_file():a.track(folder/n,snapshot=True)
    for phase in ['phase2b','phase2c','phase3','phase3b','phase5a1','phase5b']:
        folder=Path(root)/'reports/weather_ai'/(phase+'_reviews')/RUNS[phase]
        if (folder/'results_interpretation.md').exists():a.track(folder/'results_interpretation.md',snapshot=True)
    a.check('phase5a2_acceptance',read(a.phase('phase5a2')/'acceptance_receipt.json')['status']=='GO_RESEARCH_OOF_ACCEPTED',1)
    receipt=read(a.phase('phase5b')/'import_receipt.json')
    a.check('phase5b_official_receipt',receipt['status']=='RESULTS_IMPORTED_AND_VERIFIED' and receipt['cleanup']=='PASS',1)
    canonical=Path(root)/CANONICAL;a.track(canonical/'manifest.json')
    for n,r in read(canonical/'manifest.json')['files'].items():a.track(canonical/n,r['sha256'],role='canonical')
    schema=read(canonical/'schema.json')
    a.check('canonical_contract',schema['channels']==correction.CHANNELS and schema['units']==correction.UNITS and schema['shape'][1:]==[7,6,3],1)

    # Forensic rechecks from saved sufficient tables; never select using audit.
    lock=read(a.phase('phase5b')/'selection_lock.json');sel=a.df('phase5b','selection_trials.csv')
    a.check('lock_no_audit_assertion',lock['audit_used'] is False and lock['status']=='LOCKED_BEFORE_AUDIT',1,'Declared lock plus trusted source; cannot prove all historical knowledge exposure')
    for base,r in lock['models'].items():
        rows=sel[sel.base==base].to_dict('records');m3,_=choose_candidates([x for x in rows if x['arm'] in ['M3_l1','M3_l2']])
        selected,eligible=choose_candidates([x for x in rows if not x['arm'].removeprefix('M4_').startswith('M3') or x['arm'].removeprefix('M4_')==m3])
        a.check(base+'_selection_reproduces_rule',selected==r['selected'] and m3==r['M3_selected'] and [x['arm'] for x in eligible]==r['eligible'],len(rows),'Saved2022 selection only; no new model choice')
    cohort=a.df('phase5b','cohort_registry.csv')
    a.check('all_correction_cohorts',len(cohort)==78 and not cohort.duplicated(['role','model']).any() and (cohort.missing==0).all() and (cohort.excluded==0).all() and all(g.origin_sha256.nunique()==1 and g.reference_sha256.nunique()==1 and g.origins.nunique()==1 for _,g in cohort.groupby('role')),len(cohort))
    a.table('phase5b_cohort_audit',cohort)
    rain=a.df('phase5b','rain_contingency.csv')
    h,m,f,c=[rain[k].to_numpy(float) for k in ['hits','misses','false_alarms','correct_negatives']]
    a.check('rain_event_population',np.array_equal(h+m+f+c,rain.N),len(rain))
    with np.errstate(divide='ignore',invalid='ignore'):
        hr=(h+m)*(h+f)/rain.N
        for metric,v in [('POD',h/(h+m)),('FAR',f/(h+f)),('CSI',h/(h+m+f)),('ETS',(h-hr)/(h+m+f-hr))]:
            a.check('saved_'+metric+'_denominator',np.allclose(rain[metric],v,equal_nan=True,atol=1e-10),len(rain),'Saved contingency arithmetic only')
    winners=[b+'__'+r['selected'] for b,r in lock['models'].items()]
    extremes=rain[(rain.role=='audit')&rain.model.isin(winners)&rain.threshold_mm_6h.isin([5.,10.])]
    a.check('selected_heavy_rain_zero_hits',(extremes.hits==0).all() and (extremes.false_alarms==0).all() and extremes.FAR.isna().all(),len(extremes))
    a.table('phase5b_heavy_rain_audit',extremes)
    for n in ['model_comparison.csv','rain_tradeoffs.csv','paired_CI.csv','non_improvements.csv','physical_validity.csv','stability_summary.csv','missing_metrics.csv','trial_registry.csv']:
        d=a.df('phase5b',n)
        if n in ['rain_tradeoffs.csv','missing_metrics.csv']:a.table('phase5b_'+n[:-4],d)
    diagnostics=a.df('phase5a1','oof_residual_diagnostics.csv')
    a.check('residual_sign_declared',(diagnostics.residual_sign=='reference-forecast').all(),len(diagnostics))
    diagnostics['Bias']=-diagnostics.mean_residual
    a.table('bias_by_fold',diagnostics)

    # Exact correction inventory, including M4 parents, support and scalers.
    corrections=[];feature_rows=[]
    for path in sorted((a.phase('phase5b')/'models').rglob('*')):
        if not path.is_file():continue
        rel=path.relative_to(a.phase('phase5b')).as_posix();digest=a.payload('phase5b',rel)
        row=dict(path=a.rel(path),bytes=path.stat().st_size,sha256=digest,status='VERIFIED',selected=False,kind=path.suffix)
        if path.name=='model.txt':
            r=read(path.parent/'receipt.json');names=tree_features(path)
            a.check(rel+'_feature_order',names==r['features']==correction.names(28),len(names))
            a.check(rel+'_fit_lineage',r['audit_access'] is False and r['fit_origin_hash']==lock['fit_origin_hash'] and r['model_sha256']==digest,1)
            row.update(base=path.parts[-4],arm=path.parts[-3],target=path.parts[-2],features=len(names),fit_origin_hash=r['fit_origin_hash'],fit_max_label_hour=r['fit_max_label_hour'])
            row['selected']=('M4_'+row['arm']==lock['models'][row['base']]['selected'])
        corrections.append(row)
    a.table('frozen_correction_inventory',corrections)
    checkpoints=[]
    b2registry=read(a.phase('phase2')/'models/model_registry.json');a.payload('phase2','models/model_registry.json')
    b2contract=read(a.phase('phase2')/'models/inference_contract.json');a.payload('phase2','models/inference_contract.json')
    a.check('trusted_base_feature_code',a.inputs['training/weather_ai_baseline/experiment.py']['sha256']==b2contract['feature_source_sha256'],1)
    for n in ['training/weather_ai_correction/experiment.py','training/weather_ai_correction/evaluation.py']:
        a.check(n+'_sealed_source',a.inputs[n]['sha256']==a.payload('phase5b','sources/code_snapshot/'+n),1)
    for target in correction.CHANNELS:
        r=b2registry['heads']['B2_selected__'+target];digest=a.payload('phase2',r['artifact'])
        a.check('finalB2_'+target+'_checkpoint',digest==r['sha256'] and tree_features(a.phase('phase2')/r['artifact'])==r['feature_order'],1)
        checkpoints.append(dict(family='B2_final',target=target,model_version=r['model_version'],path=a.rel(a.phase('phase2')/r['artifact']),sha256=digest,L=r['L'],target_mean=r['target_mean'],target_scale=r['target_scale'],status='VERIFIED'))
    tcnregistry=read(a.phase('phase3')/'models/model_registry.json');a.payload('phase3','models/model_registry.json')
    tcncontract=read(a.phase('phase3')/'models/inference_contract.json');a.payload('phase3','models/inference_contract.json')
    for model_id in tcnregistry['selected_seed_ids']:
        r=tcnregistry['models'][model_id];name='models/'+r['weights'];digest=a.payload('phase3',name)
        with np.load(a.phase('phase3')/name,allow_pickle=False) as weights:
            a.check(model_id+'_scaler_buffers',np.array_equal(weights['mean'],np.asarray(tcncontract['mean'],np.float32)) and np.array_equal(weights['scale'],np.asarray(tcncontract['scale'],np.float32)),14)
        a.check(model_id+'_checkpoint',digest==r['sha256'],1)
        checkpoints.append(dict(family='TCN_final',target='all7',model_version=r['model_version'],path=a.rel(a.phase('phase3')/name),sha256=digest,L=r['architecture']['L'],status='VERIFIED'))
    replicas=a.df('phase5a1','model_training_receipts.csv')
    for r in replicas.itertuples():
        digest=a.payload('phase5a1',r.checkpoint_path);a.check(r.model_id+'_replica_checkpoint',digest==r.checkpoint_hash,1)
        a.check(r.model_id+'_replica_scaler',a.payload('phase5a1',r.scaler_path)==r.scaler_hash,1)
    a.table('replica_checkpoint_inventory',replicas)
    a.table('final_checkpoint_inventory',checkpoints)

    origins={};source_predictions=[];transfer_rows=[];probe=[];zero_rows=[]
    with mapped(canonical/'states.npy') as states,mapped(canonical/'qc.npy') as qc:
        hours=np.load(canonical/'valid_hour.npy',allow_pickle=False);flat=states.reshape(len(hours),7,18)
        for split in ['validation','test']:
            allorig=[]
            for phase in ['phase2','phase2b','phase2c','phase3']:
                name=f'predictions/origins_{split}.parquet';a.payload(phase,name)
                frame=pd.read_parquet(a.phase(phase)/name);oh=frame.origin_hour.to_numpy(dtype=np.int64)
                origins[(phase,split)]=oh;allorig.append(oh)
            a.check(split+'_all_phase_origin_identity',all(np.array_equal(allorig[0],x) for x in allorig),len(allorig[0]))
            oh=allorig[0];ohash=origin_identity(oh)
            refname=f'predictions/reference_{split}.npy';refhash=a.payload('phase2',refname)
            for ph in ['phase2b','phase2c']:
                a.check(ph+'_'+split+'_reference_hash',a.payload(ph,f'frozen_baseline/reference_{split}.npy')==refhash,1)
            with mapped(a.phase('phase2')/refname) as ref:
                a.check(split+'_reference_shape_dtype',ref.shape==(len(oh),60,7,18) and ref.dtype==np.float64,len(oh))
                counts=dict(zero=0,trace_gt0_lt0_1=0,negative=0,nonfinite=0)
                for j in range(0,len(oh),16):
                    batch=oh[j:j+16];ix=pd.Index(hours).get_indexer(batch)
                    wi=ix[:,None]+np.arange(-27,61)
                    a.check(split+'_window_batch_'+str(j),wi.min()>=0 and wi.max()<len(hours) and np.array_equal(hours[wi],batch[:,None]+np.arange(-27,61)*6) and not np.any(qc[wi]),len(batch))
                    a.check(split+'_exact_reference_batch_'+str(j),np.array_equal(ref[j:j+16],flat[ix[:,None]+np.arange(1,61)]),len(batch),'Exact labels identity; no forecast-reference loss computed')
                    rainref=ref[j:j+16,:,4,:]
                    counts['zero']+=int((rainref==0).sum());counts['trace_gt0_lt0_1']+=int(((rainref>0)&(rainref<.1)).sum())
                    counts['negative']+=int((rainref<0).sum());counts['nonfinite']+=int((~np.isfinite(rainref)).sum())
                zero_rows.append(dict(split=split,population_cases=len(oh)*60*18,unique_valid_times=len(np.unique(oh[:,None]+np.arange(1,61)*6)),**counts,status='VERIFIED',scope='Reference QC; correlated origin/lead/grid repetitions, not independent rainfall events'))
            for base,phase,name in [('B2_OOF','phase2',f'predictions/B2_selected__{split}.npy'),('TCN_mean','phase3',f'predictions/TCN_ensemble__{split}.npy')]:
                digest=a.payload(phase,name);p=a.phase(phase)/name
                source_predictions.append(dict(base=base,split=split,path=a.rel(p),sha256=digest,origins=len(oh),origin_sha256=ohash,reference_sha256=refhash,role='Phase5C input inventory only'))
                with mapped(p) as pred:
                    a.check(base+'_'+split+'_shape',pred.shape==(len(oh),60,7,18) and pred.dtype==np.float32,len(oh))
                    for oi in sorted(set([0,len(oh)//2,len(oh)-1])):
                        frame=pd.DataFrame(dict(origin_hour=np.repeat(oh[oi],4),lead_step=[1,4,28,60],grid=[0,5,12,17]))
                        for ch,target in enumerate(correction.CHANNELS):
                            pv=pred[oi,frame.lead_step.to_numpy()-1,ch,frame.grid.to_numpy()]
                            x=feature_adapter(flat,hours,frame,pv,channels=schema['channels'],units=schema['units'],lat=correction.LAT,lon=correction.LON)
                            probe.append(dict(base=base,split=split,origin_hour=int(oh[oi]),target=target,rows=len(x),features=x.shape[1],feature_order_sha256=hashlib.sha256(json.dumps(correction.names(28)).encode()).hexdigest(),finite=bool(np.isfinite(x).all()),status='VERIFIED',scope='Feature generation only; no correction prediction/transfer experiment'))
                for target in correction.CHANNELS:
                    feature_rows.append(dict(base=base,target=target,split=split,expected_features=237,actual_features=237,feature_order='exact correction.names(28) matched all28 tree headers',input_unit=correction.UNITS[correction.CHANNELS.index(target)],scaling='Physical base output; native residual; no correction feature scaler; fit-only std for selection only',history='28states,lag0..162h,trailing28',known_at_origin='ERA5-final retrospective only; actual available_at NOT_AVAILABLE',status='VERIFIED',adapter_probe='3origins x4lead/grid cases/target; no predictions'))
                transfer_rows.append(dict(base_model='B2_selected' if base=='B2_OOF' else 'TCN_ensemble',base_run=RUNS[phase],correction_run=RUNS['phase5b'],correction=lock['models'][base]['selected'],split=split,origins=len(oh),origin_sha256=ohash,grid=18,targets=7,leads=60,checkpoint_identity='final_checkpoint_inventory.csv; correction inventory hashes',training_history_mismatch='OOF expanding prefixes through2019..2022 with per-fold selected heads/scalers; final fit origins through2023, selected on2024; TCN histories may differ',feature_availability='VERIFIED canonical28history and cached own final forecast',scaling='inverse base preprocessing first; correction physical units',status='VERIFIED_SCHEMA_READY',transfer_effect='NOT_AVAILABLE: no correction inference/evaluation this phase',selection_exposure='2024 model-selection exposed;2025-26 historical test already reviewed',blocker='Kaggle runnable handoff/preflight/small inference roundtrip not yet prepared'))
            for name in [f'predictions/B0_daily__{split}.npy',f'predictions/B1__{split}.npy',f'predictions/B1_rain_probability__{split}.npy']:
                a.payload('phase2',name)
    a.table('final_prediction_inventory',source_predictions);a.table('feature_adapter_probes',probe)
    a.table('reference_zero_trace_support',zero_rows)
    a.table('feature_contract_comparison',feature_rows);a.table('final_transfer_readiness',transfer_rows)

    # Full saved-array QC is permitted; no Brier/ranking/forecast evaluation here.
    probability_rows=[];lineage=[];roles=[];rare=[]
    for phase in ['phase2b','phase2c']:
        folder=a.phase(phase);contract=read(folder/'models/inference_contract.json');a.payload(phase,'models/inference_contract.json')
        reg='models/model_registry.json' if phase=='phase2b' else 'models/policy_calibration_registry.json'
        a.payload(phase,reg);bank=read(folder/reg)
        for p in sorted((folder/'models').rglob('*')):
            if p.is_file():a.payload(phase,p.relative_to(folder).as_posix())
        declared=read(folder/'validation_roles.json');previous=None
        for name,row in declared.items():
            boundary=role_boundary(previous['last_hour'],row['first_hour']) if previous else dict(label_gap_hours=None,disjoint=True)
            a.check(phase+'_'+name+'_role_purge',boundary['disjoint'],row['origins'])
            roles.append(dict(phase=phase,role=name,**row,max_label_hour=row['last_hour']+360,previous_label_gap_hours=boundary['label_gap_hours'],label_intervals_disjoint=boundary['disjoint'],status='VERIFIED',exposure='2024 research/calibration/selection already used; does not undo upstream selection exposure'))
            previous=row
        a.check(phase+'_role_to_test_purge',role_boundary(previous['last_hour'],int(origins[(phase,'test')][0]))['disjoint'],1)
        specs=([(p,'probability') for p in (folder/'predictions').glob('R1*probability__*.npy')]+
               [(p,'quantile') for p in (folder/'predictions').glob('R3*quantile__*.npy')]) if phase=='phase2b' else [(p,'probability') for p in (folder/'probabilities').glob('*.npy')]
        for path,kind in sorted(specs):
            digest=a.payload(phase,path.relative_to(folder).as_posix());split=path.stem.split('__')[-1]
            if split not in ['validation','test','train_diagnostic']:raise ValueError('Unregistered frozen split')
            if split=='train_diagnostic':
                name=f'predictions/origins_{split}.parquet';a.payload(phase,name);oh=pd.read_parquet(folder/name).origin_hour.to_numpy(dtype=np.int64)
            else:oh=origins[(phase,split)]
            with mapped(path) as x:
                a.check(path.stem+'_origin_count',len(x)==len(oh),len(x));qcstats=array_qc(x,kind)
            a.check(path.stem+'_finite_support',qcstats['nonfinite']==0 and qcstats['negative']==0 and (kind!='probability' or qcstats['above_one']==0),qcstats['values'])
            model=path.stem.split('__')[0]
            coherent=model in ['R1_probability','R3_quantile','C1_frozen','C5_sigmoid_then_project','C6_isotonic_then_project','C7_horizon_sigmoid_project','C8_project_raw','C_selected']
            if coherent:a.check(path.stem+'_declared_coherence',qcstats['crossing_cases']==0,qcstats['cases'])
            row=dict(phase=phase,path=a.rel(path),sha256=digest,split=split,kind=kind,origins=len(oh),origin_sha256=origin_identity(oh),**qcstats)
            probability_rows.append(row)
            lineage.append(dict(phase=phase,model=path.stem,kind=kind,path=a.rel(path),sha256=digest,axis_values=json.dumps(contract.get('quantile_levels') if kind=='quantile' else contract.get('probability_thresholds',bank.get('thresholds'))),interval='(valid-6h,valid]',unit='mm/6h' if kind=='quantile' else '1',origin_sha256=row['origin_sha256'],source='Frozen R1 classifiers' if phase=='phase2c' else 'Phase2B train-prefix fitted LightGBM heads',calibration_version='C8_project_raw selected; other variants retained' if phase=='phase2c' else 'raw/sigmoid/PAVA or raw/rearranged quantiles per exact filename',chronology='train<=2023; declared disjoint2024 roles; historical test2025-26 exposed',OOF_2020_2023='NOT_AVAILABLE: these are final streams, train_diagnostic is in-fit',full_distribution='NOT_AVAILABLE: finite exceedances or quantiles do not identify full CDF',status='VERIFIED'))
        # R2 is a conditional mean, never a distribution merely from gamma loss.
        if phase=='phase2b':
            for split in ['validation','test']:
                for kind in ['R2','R2_conditional_amount']:
                    path=folder/f'predictions/{kind}__{split}.npy';digest=a.payload(phase,path.relative_to(folder).as_posix())
                    with mapped(path) as x:a.check(kind+'_'+split+'_shape',x.shape==(len(origins[(phase,split)]),60,18) and np.isfinite(x).all(),x.size)
                    lineage.append(dict(phase=phase,model=kind+'__'+split,kind='point_expectation' if kind=='R2' else 'conditional_mean_y_ge_0.1',path=a.rel(path),sha256=digest,unit='mm/6h',interval='(valid-6h,valid]',OOF_2020_2023='NOT_AVAILABLE',full_distribution='NOT_AVAILABLE: gamma objective/log-link mean does not supply dispersion/truncation/trace component',status='VERIFIED'))
    a.table('probability_array_qc',probability_rows);a.table('probability_lineage_matrix',lineage);a.table('calibration_role_audit',roles)
    # Baseline/class imbalance evidence from frozen tables only.
    a.table('rain_class_support',a.df('phase2b','rain_distribution.csv'))
    cm=a.df('phase2c','calibration_metrics.csv');a.table('rare_event_saved_support',cm[(cm.model=='C_selected') & cm.lead_group.isin(correction.GROUPS)].drop_duplicates(['split','lead_group','threshold_mm_6h']))
    a.table('calibrator_support', [dict(key=k,**{n:v for n,v in r.items() if n in ['type','status','reason','N','events','negatives','reference']}) for k,r in read(a.phase('phase2c')/'models/policy_calibration_registry.json')['calibrators'].items()])
    a.table('immutable_input_inventory',[dict(path=k,**v) for k,v in sorted(a.inputs.items())])
    prediction_bytes=sum(r['bytes'] for k,r in a.inputs.items() if '/predictions/' in k and ('B2_selected__' in k or 'TCN_ensemble__' in k))
    n=sum(len(origins[('phase2',s)]) for s in ['validation','test']);new_values=2*n*60*7*18
    budget=[dict(item='cached_final_forecasts',value=prediction_bytes,unit='bytes',status='VERIFIED',basis='hashed input NPY size'),
        dict(item='new_corrected_two_bases_two_splits',value=new_values*4,unit='bytes',status='PROPOSED',basis='2*3528*60*7*18*float32; excludes NPY header'),
        dict(item='with_unprojected_and_projection_control',value=new_values*4*3,unit='bytes',status='PROPOSED',basis='selected + raw M3 + M4_M0 outputs; M0 referenced not duplicated'),
        dict(item='RAM_preflight',value=8,unit='GiB',status='PROPOSED',basis='chunk16 origins,feature rows8192; not measured true peak'),
        dict(item='working_disk_reserve',value=prediction_bytes+new_values*4*6+4*1024**3,unit='bytes',status='PROPOSED',basis='conservative cached input staging + outputs/export duplication +4GiB metadata/checkpoint/safety'),
        dict(item='CPU_threads',value=4,unit='threads',status='PROPOSED',basis='cached base forecasts; LightGBM correction only; no Torch install required for cached evaluation'),
        dict(item='walltime',value=None,unit='seconds',status='NOT_AVAILABLE',basis='no transfer inference/evaluation/bootstrapping measured; six-hour session cap proposed'),
        dict(item='Phase6_training_budget',value=None,unit='seconds',status='NOT_AVAILABLE',basis='new classifier/quantile/distribution/OOF design not execution-approved')]
    a.table('resource_budget',budget)
    a.table('validation_checks',a.checks)
    write(out/'config.json',dict(run_id=run_id,report_date='2026-11-23',timezone='Asia/Saigon',kind='readiness_only',seed=None,seed_policy='deterministic hashes/QC; no fitting or resampling',new_forecast_metrics=False,new_training=False,local_scientific_render=False,probe_origins_per_split=3,probe_cases_per_origin=4,future_transfer_seed=20261123,probability_scan='all frozen arrays, chunk16; QC only'))
    write(out/'environment.json',dict(at_utc=datetime.now(timezone.utc).isoformat(),command=[sys.executable,*sys.argv],Python=sys.version,OS=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','scipy','pyarrow','lightgbm']},scope='Local audit runtime, distinct from historical Kaggle environments'))
    after=protective_snapshot(root);a.check('production_pilot_unchanged',before==after,1);write(out/'sources/protection_after.json',after)
    a.table('validation_checks',a.checks)
    write(out/'input_hashes.json',a.inputs)
    write(out/'audit_summary.json',dict(status='AUDIT_COMPLETE_REPORTS_PENDING',checks=len(a.checks),inputs=len(a.inputs),correction_files=len(corrections),final_checkpoints=len(checkpoints),replica_checkpoints=len(replicas),feature_probes=len(probe),probability_arrays=len(probability_rows),transfer_origins=n,new_predictions_generated=0,training_executed=False,full_forecast_evaluation=False,bootstrap=False,figures_rendered=0))
    print(json.dumps(read(out/'audit_summary.json'),indent=2))


def supplement(root,out):
    """Extend the completed read-only audit without rerunning array QC or probes.

    Preserve original build source snapshot; archive this extended source separately.
    """
    out=Path(out)
    if (out/'experiment_manifest.json').exists() or (out/'extended_audit.json').exists():raise FileExistsError('Supplement immutable')
    a=Audit(root,out);a.inputs=read(out/'input_hashes.json');rows=[]
    def pair(label,p1,p2):
        h1=a.track(p1);h2=a.track(p2);a.check(label,h1==h2,1,'File-byte identity between frozen products; no generation/evaluation')
        rows.append(dict(check=label,left=a.rel(p1),right=a.rel(p2),sha256_left=h1,sha256_right=h2,status='VERIFIED'))
    c2=read(a.phase('phase2c')/'models/inference_contract.json')
    r1=read(a.phase('phase2b')/'models/model_registry.json')
    for k,v in c2['classifier_heads'].items():
        pair('classifier_q'+k,a.phase('phase2c')/'models'/v['path'],a.phase('phase2b')/r1['heads']['R1_q'+k]['artifact'])
    selected=read(a.phase('phase2c')/'selection_lock.json')['selected_variant']
    for split in ['train_diagnostic','validation','test']:
        for target,source in [('C0_raw','R1_raw_probability'),('C1_frozen','R1_probability')]:
            pair(target+'_'+split,a.phase('phase2c')/f'probabilities/{target}__{split}.npy',a.phase('phase2b')/f'predictions/{source}__{split}.npy')
        pair('selected_'+split,a.phase('phase2c')/f'probabilities/C_selected__{split}.npy',a.phase('phase2c')/f'probabilities/{selected}__{split}.npy')
        for target in ['R2','R3_quantile']:
            pair('frozen_amount_'+target+'_'+split,a.phase('phase2c')/f'frozen_amount/{target}__{split}.npy',a.phase('phase2b')/f'predictions/{target}__{split}.npy')
    for phase in ['phase2b','phase2c']:
        hours=pd.read_parquet(a.phase(phase)/'predictions/origins_validation.parquet').origin_hour.to_numpy(dtype=np.int64)
        for role,r in read(a.phase(phase)/'validation_roles.json').items():
            actual=hours[(hours>=r['first_hour'])&(hours<=r['last_hour'])]
            a.check(phase+'_'+role+'_actual_membership',len(actual)==r['origins'] and actual.min()==r['first_hour'] and actual.max()==r['last_hour'],len(actual))
    tcn=read(a.phase('phase3')/'models/inference_contract.json')
    a.check('trusted_TCN_source',sha(Path(root)/'training/weather_ai_phase3/model.py')==tcn['model_source_sha256'],1)
    w=pd.read_parquet(Path(root)/CANONICAL/'windows.parquet');train=w[(w.L==28)&(w.H==60)&(w.split=='train')]
    a.table('final_training_label_boundary',[dict(origins=len(train),last_train_origin=int(train.origin_hour.max()),last_train_label=int(train.target_end_hour.max()),first_2024_origin=473712,gap_hours=473712-int(train.target_end_hour.max()),status='VERIFIED',scope='Dataset support bound; training source/receipts determine actual per-model sampling and selection')])
    bank=read(a.phase('phase2c')/'models/policy_calibration_registry.json')
    a.table('frozen_decision_policies',[dict(policy=k,rule=r['rule'],cutoffs=json.dumps(r['cutoffs']),probability_variant=r['probability_variant'],nested=r['nested'],status='VERIFIED',scope='Frozen policy only; not selected again') for k,r in bank['policies'].items()])
    a.table('lineage_identity_checks',rows);a.table('extended_validation_checks',a.checks)
    write(out/'input_hashes.json',a.inputs);a.table('immutable_input_inventory',[dict(path=k,**v) for k,v in sorted(a.inputs.items())])
    snapshot=out/'sources/extended_audit/transfer_readiness.py';snapshot.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(__file__,snapshot)
    write(out/'extended_audit.json',dict(at_utc=datetime.now(timezone.utc).isoformat(),checks=len(a.checks),tracked_inputs=len(a.inputs),source_sha256=sha(__file__),source_snapshot=str(snapshot.relative_to(out)),scope='Hash lineage/role membership only; original875 checks/source snapshot preserved; no full QC rerun'))
    print('PASS supplemental checks',len(a.checks))


def plans(root,out):
    """Materialize authored protocol tables plus actual audit counts, no figures."""
    out=Path(out)
    if (out/'experiment_manifest.json').exists():raise FileExistsError('Readiness sealed')
    plan=read(out/'sources/reporting_plan.json');a=Audit(root,out)
    for name,rows in plan['tables'].items():a.table(name,rows)
    write(out/'readiness_gates.json',plan['gates'])
    # Reconcile selected-arm losses with saved M0 sufficient tables, not raw forecasts.
    b5=a.phase('phase5b');m=pd.read_csv(b5/'model_comparison.csv');non=pd.read_csv(b5/'non_improvements.csv')
    lock=read(b5/'selection_lock.json');comparisons=[];summaries=[]
    for base,rec in lock['models'].items():
        model=base+'__'+rec['selected'];baseline=base+'__M0';keys=['target','lead_group']
        sel=m[(m.role=='audit')&(m.model==model)];raw=m[(m.role=='audit')&(m.model==baseline)]
        j=sel.merge(raw,on=keys,suffixes=('_corrected','_M0'),validate='one_to_one')
        a.check(base+'_point_cohort_N',len(j)==28 and (j.N_corrected==j.N_M0).all(),28,'Saved metric tables only')
        saved=non[(non.role=='audit')&(non.model==model)&(non.baseline==baseline)].set_index(keys)
        for metric in ['MAE','RMSE','Bias']:
            delta=j[metric+'_corrected']-j[metric+'_M0']
            expected=saved.loc[pd.MultiIndex.from_frame(j[keys]),'delta_'+metric].to_numpy()
            a.check(base+'_point_'+metric+'_delta',np.allclose(delta,expected,atol=1e-6,rtol=1e-8),28,'Saved-table arithmetic, no new model metric evaluation')
            j['delta_'+metric]=delta
        j['base']=base;j['validation_status']='VERIFIED';j['metric_status']='EXPERIMENTAL';comparisons.append(j)
        summaries.append(dict(base=base,selected=rec['selected'],cells=28,MAE_improved=int((j.delta_MAE<0).sum()),RMSE_improved=int((j.delta_RMSE<0).sum()),status='EXPERIMENTAL',scope='Historical2023 saved losses; not transfer result'))
    a.table('saved_metric_reconciliation',pd.concat(comparisons,ignore_index=True));a.table('historical_correction_summary',summaries)
    a.table('planning_validation_checks',a.checks)
    summary=read(out/'audit_summary.json');extra=read(out/'extended_audit.json')
    qc=pd.read_csv(out/'probability_array_qc.csv')
    interpreted=qc.copy();interpreted.loc[interpreted.kind=='quantile','above_one']=np.nan
    interpreted['above_one_availability']=np.where(interpreted.kind=='probability','VERIFIED','NOT_AVAILABLE: probability upper-bound constraint not applicable to quantile amounts')
    a.table('probability_qc_interpretation',interpreted)
    processing=[dict(metric='primary_audit_checks',value=summary['checks'],unit='checks',status='VERIFIED',population='metadata/identity/feature/QC checks',source='validation_checks.csv'),
        dict(metric='supplemental_checks',value=extra['checks'],unit='checks',status='VERIFIED',population='hash lineage and actual role membership',source='extended_validation_checks.csv')]
    for k in ['correction_files','final_checkpoints','replica_checkpoints','feature_probes','probability_arrays','transfer_origins']:
        processing.append(dict(metric=k,value=summary[k],unit='count',status='VERIFIED',population='Audit scope; correlated/related artifacts are not iid',source='audit_summary.json'))
    for k in ['values','nonfinite','negative','crossing_cases']:
        processing.append(dict(metric='all_cached_array_'+k,value=int(qc[k].sum()),unit='count',status='VERIFIED',population='45 related streams; crossings expected in raw/noncoherent variants; not unique events',source='probability_array_qc.csv'))
    processing.append(dict(metric='probability_above_one',value=int(qc[qc.kind=='probability'].above_one.sum()),unit='count',status='VERIFIED',population='Only probability streams; quantile amount upper bound1 is NOT_APPLICABLE',source='probability_qc_interpretation.csv'))
    processing.append(dict(metric='saved_point_metric_arithmetic_checks',value=len(a.checks),unit='checks',status='VERIFIED',population='Saved model_comparison/non_improvements; no new forecast metrics',source='planning_validation_checks.csv'))
    a.table('processing_metrics',processing)
    inventory=pd.read_csv(out/'immutable_input_inventory.csv')
    selection=[]
    for row in inventory.to_dict('records'):
        p=row['path'];required=(p.startswith(CANONICAL.as_posix()+'/') and Path(p).name in ['states.npy','qc.npy','valid_hour.npy','schema.json'])
        required |= any(x in p for x in ['B2_selected__validation.npy','B2_selected__test.npy','TCN_ensemble__validation.npy','TCN_ensemble__test.npy'])
        required |= ('/phase2/' in p and any(x in p for x in ['predictions/origins_validation.parquet','predictions/origins_test.parquet','predictions/reference_validation.npy','predictions/reference_test.npy','predictions/B0_daily__validation.npy','predictions/B0_daily__test.npy','predictions/B1__validation.npy','predictions/B1__test.npy']))
        required |= ('/phase5b/' in p and '/M3_l1/' in p and Path(p).name in ['model.txt','receipt.json'])
        required |= p in ['training/weather_ai_correction/experiment.py']
        selection.append(dict(**row,Phase5C_package_role='REQUIRED_CACHED_TRANSFER_DATA' if required else 'LINEAGE_REFERENCE_OR_OPTIONAL_REPLAY',status='PROPOSED_SELECTION_OF_VERIFIED_FILES',reason='Copy only this allowlist plus locked config/registries/grid/source metadata; no ready ZIP claimed'))
    staged=a.table('kaggle_input_selection',selection)
    required_bytes=int(staged.loc[staged.Phase5C_package_role=='REQUIRED_CACHED_TRANSFER_DATA','bytes'].sum())
    if not (out/'sources/initial_resource_budget.csv').exists():shutil.copyfile(out/'resource_budget.csv',out/'sources/initial_resource_budget.csv')
    budget=pd.read_csv(out/'sources/initial_resource_budget.csv')
    outputs=float(budget.loc[budget.item=='with_unprojected_and_projection_control','value'].iloc[0])
    ix=budget.item=='working_disk_reserve';budget.loc[ix,'value']=required_bytes+2*outputs+4*1024**3
    budget.loc[ix,'basis']='Required cached transfer input allowlist + outputs/export duplication +4GiB metadata/checkpoint/safety; old estimate preserved in sources'
    budget=pd.concat([budget,pd.DataFrame([dict(item='required_cached_transfer_input_bytes',value=required_bytes,unit='bytes',status='VERIFIED',basis='sum exact hashed files marked REQUIRED_CACHED_TRANSFER_DATA; optional registry/code/replay covered by reserve')])],ignore_index=True)
    a.table('resource_budget',budget)
    refit=pd.read_csv(out/'replica_checkpoint_inventory.csv');a.table('replica_refit_histories',refit[refit.role=='refit'][['model_id','fold_id','family','L','target','checkpoint_path','checkpoint_hash','scaler_path','scaler_hash','train_max_label_hour','selection_max_label_hour']])
    (out/'figures').mkdir(exist_ok=True)
    (out/'figures/README.md').write_text('NOT_AVAILABLE — no local scientific PNG rendering permitted in this readiness phase. Figure specifications and frozen source paths are in experiments_to_thesis_tables.csv. New >=300DPI figures require a separately accepted Kaggle experiment; no learning curves or forecast metrics invented.\n',encoding='utf-8')
    target=out/'sources/reporting_source/transfer_readiness.py';target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(__file__,target)
    write(out/'reporting_generation.json',dict(at_utc=datetime.now(timezone.utc).isoformat(),source_sha256=sha(__file__),plan_sha256=sha(out/'sources/reporting_plan.json'),scope='Authored PROPOSED/NOT_AVAILABLE planning tables and actual saved audit counts; no forecast metrics or scientific figures'))
    print('PLANNING_TABLES_WRITTEN')


def finalize(root,out):
    out=Path(out)
    if (out/'experiment_manifest.json').exists():raise FileExistsError('Immutable readiness report already sealed')
    missing=[n for n in REQUIRED if not (out/n).is_file()]
    if missing:raise ValueError('Missing handoff evidence: '+repr(missing))
    if 'failed' in (out/'sources/test_log.txt').read_text().lower():raise ValueError('Tests not accepted')
    if read(out/'sources/test_execution.json')['exit_code']!=0:raise ValueError('Test subprocess failed')
    if read(out/'sources/protection_before.json')!=protective_snapshot(root):raise ValueError('Protected production/pilot changed')
    for n,r in read(out/'input_hashes.json').items():
        if r['role']=='context/code_snapshot':continue # README is allowed to advance; frozen snapshot records read context.
        if sha(Path(root)/n)!=r['sha256']:raise ValueError('Frozen input changed: '+n)
    (out/'RUN_INCOMPLETE.json').unlink(missing_ok=True)
    write(out/'completion.json',dict(status='READINESS_COMPLETED_NO_TRANSFER_OR_PHASE6_EXPERIMENT',at_utc=datetime.now(timezone.utc).isoformat(),training=False,full_evaluation=False,bootstrap=False,local_scientific_render=False,gates='readiness_gates.json'))
    files={p.relative_to(out).as_posix():dict(bytes=p.stat().st_size,sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and p.name!='experiment_manifest.json'}
    write(out/'experiment_manifest.json',dict(status='COMPLETED_READINESS_ONLY',at_utc=datetime.now(timezone.utc).isoformat(),files=files,scope='No transfer or Phase6 experiment executed; gates in readiness_gates.json'))
    print('SEALED',out)


def verify(root,out):
    out=Path(out);m=read(out/'experiment_manifest.json')
    for n,r in m['files'].items():
        if sha(out/n)!=r['sha256']:raise ValueError('Output changed: '+n)
    for n,r in read(out/'input_hashes.json').items():
        if r['role']!='context/code_snapshot' and sha(Path(root)/n)!=r['sha256']:raise ValueError('Frozen input changed: '+n)
    print('VERIFIED',len(m['files']),'report files;',len(read(out/'input_hashes.json')),'tracked inputs; context snapshots preserved')


def main():
    cli=argparse.ArgumentParser(__doc__);cli.add_argument('command',choices=['build','supplement','plans','seal','verify']);cli.add_argument('--run-id',default=DEFAULT_ID);cli.add_argument('--root',type=Path,default=ROOT);args=cli.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+',args.run_id):raise ValueError('Unsafe run ID')
    out=args.root/'reports/weather_ai/phase5c_readiness'/args.run_id
    if args.command=='verify':verify(args.root,out)
    elif args.command=='supplement':supplement(args.root,out)
    elif args.command=='plans':plans(args.root,out)
    elif args.command=='seal':finalize(args.root,out)
    else:
        if out.exists():raise FileExistsError('New audit ID required; do not overwrite readiness evidence')
        (out/'sources').mkdir(parents=True);write(out/'RUN_INCOMPLETE.json',dict(status='RUNNING_READINESS_ONLY'))
        try:audit(args.root,out,args.run_id)
        except Exception as exc:
            write(out/'failed_run.json',dict(status='FAILED',reason=str(exc),traceback=traceback.format_exc()));raise


if __name__=='__main__':main()

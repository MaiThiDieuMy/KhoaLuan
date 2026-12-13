"""Frozen final L8+identity+probability transfer. No fitting or live providers.

Local: trusted binding, cached forward application and contract/QC only.
Kaggle: unchanged registered metrics/bootstrap on two separate exposed roles.
"""
from pathlib import Path
import argparse
import json
import platform
import shutil
import sys
import tempfile
import time

import numpy as np
import pandas as pd

from training.weather_ai_probabilistic import surface_l8 as s
from pipelines.weather import surface_ai_mos as mos

ROOT=Path(__file__).resolve().parents[2]
ID='surface_l8_frozen_final_transfer_v1_20261124'
FINAL='phase4b_surface18_v3_20261124/L8_neighbor_mean'
FINAL_M0=FINAL+'__M0'
ROLES=['diagnostic_2024','historical_exploratory_2025_2026']
SURFACE=ROOT/'reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124'
PROB=ROOT/'reports/weather_ai/probabilistic_runs/surface_l8_m0_probability_v1_20261124_run01'
SOURCE=['pipelines/weather/surface_l8_transfer.py','training/weather_ai_probabilistic/final_transfer.py',
    *s.SOURCE,'tests/test_surface_l8_transfer.py','kaggle/weather_ai/phase2/pipeline.py']
SOURCE=list(dict.fromkeys(SOURCE))
PROTOCOL='''# Frozen final-model transfer, no new model experiment

Apply accepted Surface L8_neighbor final three-seed mean checkpoints (selected
epochs12/19/18,seeds20261124/25/26) to identity M0 and frozen probability run01
parameters. Use accepted final caches, never regenerate base forecasts here.
M0 adds exactly zero; no physical point projection or scaler reinversion.
Bind original prefix source model separately from the new final target. This
is explicit frozen transfer, not relabelling a corrector/calibrator fitted final.

Primary cohorts: all4cycles diagnostic2024=1404origins and historical2025-26=
2124origins. Exact Phase5C float64 reference authority, original native origins,
7targets x60leads6..360h x18grids. Do not reduce to Phase7's00Z351/531cohort.
No error-based dropping/regridding/filling; all raw masks retained. First4fields
instantaneous,last3complete6h energy/amount; STRsigned,windcomponents.

Use every frozen quantile/probability bank and selection lock. No training,
recalibration,tune,bank/cutoff reselection or new hyperparameters. Preserve
≥10probability NaN at6..300h; availability306..360h is not whole day8-15 support.
All selected marginal quantiles noncrossing,tp/SSR>=0,Td<=T at equal alpha.
Preserve raw banks and all physical flags. Finite products do not define a joint
distribution,CRPS or operational warning. M0 point remains byte-identical.

Local execution is cache-only frozen forward plus shape/hash/finite/mask/physical
checks and small reload fixtures. Full metrics/bootstrap/scientific rendering
run on Kaggle only,per user's scope. Reuse accepted probabilistic evaluator:
pinball eachalpha,strict/weak coverage,inclusive interval coverage/width,Brier/
reliability/ECE/AP/AUC,pointMAE/RMSE/Bias,registered rain contingency,allleads,
4groups,month,calendarseason,grid. Shared finite probability masks and explicit
counts/abstention. Report all regressions versus frozen empirical controls.
Calendar moving-origin blocks30/60days,2000replicates,stable role-specific seeds,
nominal unadjusted. Keep each role separate,never pool into a blind test. No
significance claim from interval sign. Fit/selection2022parameters remain frozen.

Freeze source/config/hash before execution. Compare cache output shapes/units,
checkpoint scaler buffers against final registry,three-seed cache mean identity,
and exact origin/reference binding. Prefix and final scalers differ legitimately;
postprocessor consumes physical units and does not use prefix normalization.
Sparse/overconfident rain and exposed-period limitations remain even if transfer
is structurally compatible. Quantile improvement != calibration != point skill.

Operational adapter accepts only exact8x7x6x3history with explicit available_at,
6hcadence,channel/unit/grid contract,QC and source delivery. Missing/late/gapped
input => unavailable. Retrospective ERA5final does not imply valid live delivery.
No remote provider calls/downloads,base inference,production routing or release.
Full-chain inference latency,actual initial-state source/domain equivalence,
prospective/station confirmation and Agro-RAG final integration remain gates.
'''


def _verify(folder,names):
    m=s.read(Path(folder)/'experiment_manifest.json')
    for name in names:
        if name not in m['files'] or s.sha(Path(folder)/name)!=m['files'][name]:raise ValueError('Frozen authority changed: '+str(folder/name))
    return {name:m['files'][name] for name in names}


def bind():
    mos.check_production_guard();sr=s.read(SURFACE/'import_receipt.json');pr=s.read(PROB/'import_receipt.json')
    if not sr['imported'] or not pr['imported'] or pr['cleanup']!='PASS':raise ValueError('Accepted result authority absent')
    _verify(PROB,['selection_lock.json','config.json','binding.json','scientific_receipt.json'])
    _verify(SURFACE,['model_registry.json','selection_lock.json','sources/config.json','evaluation/cohort_bindings.csv'])
    registry=s.read(SURFACE/'model_registry.json');cfg=s.read(SURFACE/'sources/config.json')
    if s.read(SURFACE/'selection_lock.json')['selected_arm']!='L8_neighbor':raise ValueError('Wrong final arm')
    selected=[m for m in registry['models'] if m['trial_id']=='L8_neighbor']
    if [r['seed'] for r in selected]!=[20261124,20261125,20261126]:raise ValueError('Final3seed binding')
    if [r['best_epoch'] for r in selected]!=[12,19,18]:raise ValueError('Final epoch binding changed')
    pcfg=s.read(PROB/'config.json');native=registry['feature_contract'];prefix=s.read(mos.ROOT/mos.ACCEPTED/'config.json')
    if native!=prefix['feature_contract'] or cfg['targets']!=pcfg['channels'] or cfg['lead_hours']!=pcfg['leads']:
        raise ValueError('Final/prefix feature,channel or lead contract')
    if list(np.repeat(native['latitude'],3))!=pcfg['latitude'] or list(np.tile(native['longitude'],6))!=pcfg['longitude']:raise ValueError('Grid order')
    scalers=[]
    for record in selected:
        if record['architecture']!=prefix['architecture']:raise ValueError('Final architecture differs from fixed family')
        _verify(SURFACE,[record['weights']])
        if s.sha(SURFACE/record['weights'])!=record['weights_sha256']:raise ValueError('Checkpoint hash')
        with np.load(SURFACE/record['weights'],allow_pickle=False) as weights:
            for key in ['mean','scale']:
                if not np.array_equal(weights[key],np.array(registry[key],dtype=np.float32)):raise ValueError('Checkpoint scaler differs from final registry')
            if not np.isfinite(weights['scale']).all() or np.any(weights['scale']<=0):raise ValueError('Invalid final scale')
        scalers.append(dict(seed=record['seed'],epoch=record['best_epoch'],path=(SURFACE/record['weights']).relative_to(ROOT).as_posix(),sha256=record['weights_sha256']))
    lock=s.read(PROB/'selection_lock.json')
    if lock['source_model']!=s.MODEL or lock['audit_used']:raise ValueError('Probability lock lineage')
    _verify(PROB,list(lock['model_hashes']))
    for name,digest in lock['model_hashes'].items():
        if s.sha(PROB/name)!=digest:raise ValueError('Frozen probability parameters changed')
    identity=mos.ROOT/'reports/weather_ai/ai_mos_runs/surface_l8_ai_mos_v1_20261124_run01'
    m0=s.read(identity/'models/refit/M0.json');m0binding=s.read(PROB/'binding.json')['AI_MOS_binding']
    if s.sha(identity/'models/refit/M0.json')!=m0binding['parameters_sha256'] or m0['candidate']['kind']!='identity':raise ValueError('M0 weights binding')
    if any(w['intercept']!=0 or np.any(w['coef']) for w in m0['weights']):raise ValueError('M0 must add exactly zero')
    return dict(id=ID,status='FROZEN_TRANSFER_BINDING_NOT_OPERATIONAL_APPROVAL',source_probability_model=s.MODEL,
        target_final_model=FINAL,target_final_M0_model=FINAL_M0,checkpoints=scalers,
        final_mean=registry['mean'],final_scale=registry['scale'],feature_contract=native,channels=pcfg['channels'],units=pcfg['units'],
        latitude=pcfg['latitude'],longitude=pcfg['longitude'],leads=pcfg['leads'],
        surface_receipt_sha256=s.sha(SURFACE/'import_receipt.json'),surface_manifest_sha256=s.sha(SURFACE/'experiment_manifest.json'),
        probability_receipt_sha256=s.sha(PROB/'import_receipt.json'),probability_manifest_sha256=s.sha(PROB/'experiment_manifest.json'),
        selection_lock_sha256=s.sha(PROB/'selection_lock.json'),parameter_hashes=lock['model_hashes'],
        identity_parameters_sha256=s.sha(identity/'models/refit/M0.json'),base_inference=False,fitting=False,
        prefix_final_scaler_equality_required=False,postprocessor_input='physical-unit final cached forecast; no normalization/inverse transform',
        operational_approval=False,CRPS=None)


def cached_sources():
    result={}
    for role,split,count in zip(ROLES,['validation','test'],[1404,2124]):
        directory=ROOT/'reports/weather_ai/final_benchmark_inputs'/('phase7_full20_v1_20261124_'+role)
        plan=s.read(directory/'native_source_plan.json')
        stream=next(x for x in plan['streams'] if x['model']=='Surface_L8_neighbor')
        if stream['model_version']!=FINAL or stream['native_split']!=split or not stream['external_reference']:raise ValueError('Native source mapping')
        for key in ['upstream_manifest','upstream_import_receipt','reference_manifest','reference_import_receipt','surface_cohort_bindings']:
            p=ROOT/stream[key]['path']
            if s.sha(p)!=stream[key]['sha256']:raise ValueError('Accepted native source receipt/binding changed')
        for key in ['prediction','reference','origins']:
            if s.sha(ROOT/stream[key]['path'])!=stream[key]['sha256']:raise ValueError('Native array hash')
        h=np.load(ROOT/stream['origins']['path'],allow_pickle=False)
        reference_folder=(ROOT/stream['reference']['path']).parent
        if len(h)!=count or h.dtype!=np.int64 or np.any(np.diff(h)!=6) or not np.array_equal(h,np.load(reference_folder/'origin_hour.npy',allow_pickle=False)):raise ValueError('Exact origin/reference match')
        _verify(SURFACE,[f'predictions/{split}/origin_hours.npy',f'predictions/{split}/L8_neighbor_mean.npy'])
        # Existing saved seed caches, not model inference. Preserve arithmetic mean identity.
        with s.mapped(ROOT/stream['prediction']['path']) as mean:
            if mean.dtype!=np.float32 or mean.shape!=(count,60,7,18):raise ValueError('Native final prediction shape/dtype')
            arrays=[]
            try:
                for seed in [20261124,20261125,20261126]:
                    name=f'predictions/{split}/L8_neighbor_s{seed}.npy';_verify(SURFACE,[name]);arrays.append(np.load(SURFACE/name,mmap_mode='r',allow_pickle=False))
                for start in range(0,len(h),32):
                    expected=np.mean(np.stack([m[start:start+32] for m in arrays]),axis=0,dtype=np.float64).astype(np.float32)
                    # Original Surface worker accumulates float64 seed predictions then float32 mean.
                    if not np.array_equal(expected,mean[start:start+32]):raise ValueError('Final cached3seed mean identity')
                    if not np.isfinite(expected).all():raise ValueError('Missing final source cannot be filled')
            finally:
                for arr in arrays:arr._mmap.close()
        with s.mapped(ROOT/stream['reference']['path']) as ref:
            if ref.dtype!=np.float64 or ref.shape!=(count,60,7,18):raise ValueError('Reference authority shape/dtype')
            for start in range(0,count,32):
                if not np.isfinite(ref[start:start+32]).all():raise ValueError('Canonical reference missing mask changed')
        result[role]=dict(origins=count,origin_sha256=s.a.fingerprint(h),source=stream)
    return result


def contract(q,p):
    if q.ndim!=5 or q.shape[1:]!=(60,7,18,3) or p.shape!=(len(q),60,18,5):raise ValueError('Transferred product shape')
    if not np.isfinite(q).all() or np.any(np.diff(q,axis=-1)<0) or np.any(q[:,:,4:6]<0) or np.any(q[:,:,1]>q[:,:,0]):raise ValueError('Quantile noncrossing/physical contract')
    values=p[np.isfinite(p)]
    if np.isinf(p).any() or np.any((values<0)|(values>1)):raise ValueError('Invalid probability')
    if not np.isnan(p[:,:50,:,4]).all() or not np.isfinite(p[:,50:,:,4]).all():raise ValueError('Frozen ge10abstention mask changed')
    if not np.array_equal(s.coherent(p),p,equal_nan=True):raise ValueError('Probability coherence/mask changed')


def forward(folder):
    """Full cached forward is explicitly allowed; no losses/calibration/selection here."""
    folder=Path(folder);cfg=s.read(folder/'config.json');lock=s.read(folder/'selection_lock.json');records=s.models(folder)
    rows=[]
    for role in ROLES:
        source=folder/'inputs'/role;dest=folder/'predictions'/role;dest.mkdir(parents=True,exist_ok=True)
        if (dest/'receipt.json').exists():
            s.a.verify_files(dest,'receipt.json')
            rows.append(s.read(dest/'receipt.json')['checks']);continue
        with s.mapped(source/'point.npy') as point:
            output={}
            try:
                for name in ['Q_empirical','Q_conditional_raw','Q_conditional','Q_selected','P_empirical','P_conditional_raw','P_conditional','P_selected']:
                    shape=(*point.shape,3) if name.startswith('Q') else (len(point),60,18,5)
                    output[name]=np.lib.format.open_memmap(dest/(name+'.partial'),mode='w+',dtype=np.float32,shape=shape)
                for start in range(0,len(point),32):
                    bank=s.predict(point[start:start+32],records);q,p=s.selected(bank,lock);contract(q,p)
                    bank.update(Q_selected=q,P_selected=p)
                    for name,array in bank.items():output[name][start:start+32]=array
                for name,array in output.items():array.flush();array._mmap.close();(dest/(name+'.partial')).replace(dest/(name+'.npy'))
                output.clear()
            finally:
                for array in output.values():
                    if not array._mmap.closed:array._mmap.close()
            rows.append(dict(role=role,origins=len(point),point_values=int(point.size),selected_quantile_values=int(point.size*3),
                selected_probability_values=len(point)*60*18*5,ge10_abstained_values=len(point)*50*18,
                ge10_available_values=len(point)*10*18,noncrossing='PASS',physical='PASS',masks='PASS',M0='IDENTITY_BYTE_UNCHANGED'))
        s.write(dest/'receipt.json',dict(files={p.name:s.sha(p) for p in dest.glob('*.npy')},checks=rows[-1],source_model=FINAL_M0,selection_lock_sha256=s.sha(folder/'selection_lock.json')))
    s.csv(folder/'forward_contract_checks.csv',rows)
    s.write(folder/'forward_receipt.json',dict(status='REAL_CACHED_FORWARD_CONTRACT_VERIFIED_PENDING_KAGGLE_EVALUATION',
        id=ID,roles={r:s.read(folder/'binding.json')['cohorts'][r]['origins'] for r in ROLES},binding_sha256=s.sha(folder/'binding.json'),
        local_fitting=False,base_model_inference=False,local_full_evaluation=False,bootstrap=False,operational=False))


def prepare(destination):
    destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Fresh transfer workspace required')
    binding=bind();binding['cohorts']=cached_sources();folder=destination/'input';folder.mkdir(parents=True)
    cfg=s.read(PROB/'config.json');cfg.update(id=ID,source_model=FINAL_M0,role_counts=[1404,2124],expected_output_bytes=2400*1024**2)
    s.write(folder/'config.json',cfg);s.write(folder/'binding.json',binding)
    shutil.copy2(PROB/'selection_lock.json',folder/'selection_lock.json');shutil.copytree(PROB/'models',folder/'models')
    shutil.copy2(ROOT/'reports/weather_ai/ai_mos_runs/surface_l8_ai_mos_v1_20261124_run01/models/refit/M0.json',folder/'models/AI_MOS_M0.json')
    for role,info in binding['cohorts'].items():
        dest=folder/'inputs'/role;dest.mkdir(parents=True)
        for key,name in [('origins','origin_hour.npy'),('reference','reference.npy')]:shutil.copy2(ROOT/info['source'][key]['path'],dest/name)
        with s.mapped(ROOT/info['source']['prediction']['path']) as p:s.save(dest/'point.npy',p.reshape(len(p),60,7,18))
    for name in SOURCE:
        dest=folder/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,dest)
    shutil.copy2(ROOT/'.runtime/weather_ai_surface_l8_probability/handoff_v1_20261124_final/input/requirements.txt',folder/'requirements.txt')
    (folder/'PROTOCOL.md').write_text(PROTOCOL,encoding='utf-8')
    started=time.perf_counter();forward(folder)
    s.write(destination/'local_forward_runtime.json',dict(seconds=time.perf_counter()-started,scope='cached forward and contract checks only;no losses or bootstrap'))
    s.write(folder/'local_environment.json',dict(python=sys.version,platform=platform.platform(),numpy=np.__version__,pandas=pd.__version__,
        timestamp_utc=pd.Timestamp.now(tz='UTC').isoformat(),execution='cached forward and contracts only; full scientific evaluation on Kaggle'))
    (folder/'methods_report.md').write_text(PROTOCOL,encoding='utf-8')
    (folder/'results_report.md').write_text('VERIFIED: real frozen cache forward completed for 1404 diagnostic2024 and 2124 historical2025-26 origins.\n'
        'See forward_contract_checks.csv for actual processing counts. M0 is identity; selected quantile and probability contracts PASS.\n'
        'NOT_AVAILABLE: transfer forecast/calibration scores and paired intervals, pending Kaggle full evaluation. No scientific improvement claimed.\n'
        'GO cached-forward technical compatibility and Kaggle evaluation; NO-GO operational approval.\n',encoding='utf-8')
    s.write(folder/'input_manifest.json',dict(id=ID,status='FROZEN_FORWARD_INPUT_PENDING_KAGGLE_EVALUATION',files={p.relative_to(folder).as_posix():s.sha(p) for p in folder.rglob('*') if p.is_file()}))
    from training.weather_ai_surface.ai_mos_oof import archive_tree
    archive=destination/(ID+'_input.zip');archive_tree(folder,archive)
    pin=s.sha(folder/'input_manifest.json');notebook=ROOT/'kaggle/weather_ai/surface_l8_transfer/v1/weather_ai_surface_l8_transfer.ipynb';notebook.parent.mkdir(parents=True,exist_ok=True)
    notebook.write_text(json.dumps(notebook_content(pin,archive.name),indent=1),encoding='utf-8')
    result=dict(status='FROZEN_FORWARD_EXECUTED_EVALUATION_PREPARED_FOR_KAGGLE',input_zip=str(archive),input_dir=str(folder),notebook=str(notebook),
        input_manifest_sha256=pin,archive_bytes=archive.stat().st_size,archive_sha256=s.sha(archive),Kaggle_evaluated=False,
        frozen_forward=True,local_fitting=False,operational_approval=False)
    s.write(destination/'preparation_receipt.json',result);return result


def notebook_content(pin,name):
    from pipelines.weather.surface_l8_probability import make_notebook
    nb=make_notebook(pin,name)
    for cell in nb['cells']:
        source=''.join(cell['source']).replace(s.ID,ID).replace('training.weather_ai_probabilistic.surface_l8','training.weather_ai_probabilistic.final_transfer')
        cell['source']=source.splitlines(True)
    nb['cells']=nb['cells'][:3]
    nb['cells'][0]['source']=['# Frozen final L8 transfer — evaluation only\nNo fit,retrain,selection or base inference. Cached real forward outputs supplied. Roles remain separate.']
    for stage in ['evaluate','seal','package']:nb['cells'].append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=[f"worker('{stage}')"]))
    nb['cells'].append(dict(cell_type='markdown',metadata={},source=['Download weather_ai_surface_l8_transfer_results.zip and weather_ai_surface_l8_transfer_results.checksum.json. To pause after a worker returns: `worker("checkpoint", ROOT.parent/("surface_l8_transfer_checkpoint_"+str(time.time_ns())+".zip"))`. Download checkpoint; set CHECKPOINT to its attached path and resume the same input/RUN_ID. No operational approval.']))
    return nb


def initial_state(states,valid_hours,available_hours,cutoff_hour,*,origin_hour,channels,units,latitude,longitude,qc,source,binding):
    """Validate a supplied delivery only; no provider/default available_at is invented."""
    if not source or available_hours is None:raise ValueError('Actual state source and available_at required')
    if channels!=binding['channels'] or units!=binding['units'] or latitude!=binding['feature_contract']['latitude'] or longitude!=binding['feature_contract']['longitude']:
        raise ValueError('Initial-state feature/unit/grid mismatch')
    x=np.asarray(states);quality=np.asarray(qc)
    if x.shape!=(8,7,6,3) or quality.shape!=x.shape or not np.isfinite(x).all():raise ValueError('Eight complete native history states/QC required')
    if np.asarray(valid_hours)[-1]!=origin_hour:raise ValueError('Last state must equal forecast origin')
    result=mos.require_operational_history(valid_hours,available_hours,cutoff_hour,quality)
    return dict(**result,source=source,origin_hour=int(origin_hour),state_shape=list(x.shape),
        final_model=FINAL,normalization='final checkpoint scaler,never prefix scaler',domain_equivalence_verified=False,inference_executed=False)


def forecast(point,records,lock,binding):
    """Explicit target/source transfer binding; original prefix parameters unchanged."""
    from pipelines.weather.surface_probability import ProbabilityForecast,Calibration
    if point.provenance.model_version!=FINAL or binding['target_final_model']!=FINAL or binding['source_probability_model']!=s.MODEL or lock['source_model']!=s.MODEL:
        raise ValueError('Final/prefix source compatibility binding required')
    correction=dict(base_model_version=FINAL,parameters_sha256=binding['identity_parameters_sha256'],
        OOF_cohort_sha256=lock['fit_origin_sha256'],selection_lock_sha256=binding['selection_lock_sha256'],residual_sign='reference-forecast',fit_kind='accepted_chronological_OOF')
    corrected=mos.corrected_forecast(point,np.zeros_like(point.values),binding=correction,model_version=FINAL_M0)
    bank=s.predict(corrected.values.reshape(1,60,7,18).astype(np.float32),records);q,p=s.selected(bank,lock);contract(q,p)
    metadata={f'quantile:{t}':Calibration('other_frozen','calibration_fit',FINAL_M0,lock['fit_origin_sha256'],binding['selection_lock_sha256']) for t in binding['channels']}
    for key in ['rain_occurrence_gt0','rain_exceedance']:metadata[key]=Calibration('other_frozen','calibration_fit',FINAL_M0,lock['fit_origin_sha256'],binding['selection_lock_sha256'])
    return ProbabilityForecast.create(point=corrected,quantiles=q[0].reshape(60,7,6,3,3),rain_occurrence=p[0,:,:,0].reshape(60,6,3),
        rain_exceedance=p[0,:,:,1:].reshape(60,6,3,4),calibration=metadata,model_version=ID,raw_prediction_sha256=point.sha256(),
        uncertainty_flags=('EXPERIMENTAL','NO_OPERATIONAL_WARNING_APPROVAL','PARTIAL_RAIN_ABSTENTION','FROZEN_PREFIX_TO_FINAL_TRANSFER'))


def import_result(archive,checksum,trusted_input_dir,input_sha256,destination=None,execute=False):
    """Trusted transport + unchanged-cache checks; never execute result code or losses."""
    from pipelines.weather.surface_artifacts import extract_verified
    archive=Path(archive);trusted=Path(trusted_input_dir);side=s.read(checksum)
    if s.sha(archive)!=side['sha256'] or archive.stat().st_size!=side['bytes']:raise ValueError('ZIP checksum')
    if s.sha(trusted/'input_manifest.json')!=input_sha256:raise ValueError('Trusted input pin')
    s.a.verify_files(trusted);mos.check_production_guard();fixtures=0
    with tempfile.TemporaryDirectory(prefix='surface_l8_transfer_import_') as tmp:
        folder=Path(tmp)/'result';extract_verified(archive,folder)
        s.a.verify_files(folder,'experiment_manifest.json');receipt=s.read(folder/'scientific_receipt.json')
        if (receipt['status']!='FROZEN_FINAL_TRANSFER_EVALUATED_PENDING_TRUSTED_IMPORT' or receipt['input_manifest_sha256']!=input_sha256
            or receipt['target_model']!=FINAL_M0 or any(receipt[k] for k in ['fitting','selection_changed','base_inference','operational_approval'])):raise ValueError('Transfer result binding')
        for name in ['input_manifest.json','config.json','binding.json','selection_lock.json','forward_receipt.json','forward_contract_checks.csv','PROTOCOL.md']:
            if s.sha(folder/name)!=s.sha(trusted/name):raise ValueError('Frozen input changed: '+name)
        for name in SOURCE+['requirements.txt']:
            if s.sha(folder/'sources'/name)!=s.sha(trusted/name):raise ValueError('Source snapshot changed: '+name)
        # Full byte identity of cached arrays, models, masks and canonical reference.
        for dirname in ['inputs','predictions','models']:
            for path in (trusted/dirname).rglob('*'):
                if path.is_file() and s.sha(path)!=s.sha(folder/path.relative_to(trusted)):raise ValueError('Frozen payload changed: '+str(path))
        records=s.models(folder);lock=s.read(folder/'selection_lock.json')
        for role in ROLES:
            with s.mapped(folder/'inputs'/role/'point.npy') as point:
                if receipt['cohorts'][role]!=len(point):raise ValueError('Cohort count')
                ix=np.unique([0,len(point)-1]);banks=s.predict(point[ix],records);q,p=s.selected(banks,lock);contract(q,p)
                for name,expected in [('Q_selected',q),('P_selected',p)]:
                    with s.mapped(folder/'predictions'/role/(name+'.npy')) as saved:
                        if not np.allclose(saved[ix],expected,rtol=1e-5,atol=1e-4,equal_nan=True):raise ValueError('Small frozen reload fixture')
                    fixtures+=expected.size
        mos.check_production_guard()
        if execute:
            if destination is None or Path(destination).exists():raise ValueError('Fresh explicit destination required')
            Path(destination).parent.mkdir(parents=True,exist_ok=True);shutil.copytree(folder,destination)
    result=dict(status='FROZEN_FINAL_TRANSFER_IMPORTED_UNCHANGED_CACHE_SMALL_RELOAD' if execute else 'DRY_RUN_PASS',
        imported=execute,fixture_values=int(fixtures),input_manifest_sha256=input_sha256,archive_sha256=s.sha(archive),
        cleanup='PASS',production_guard='PASS',local_fitting=False,full_metric_recomputation=False,operational_approval=False)
    if execute:s.write(Path(destination)/'import_receipt.json',result)
    return result


def main():
    parser=argparse.ArgumentParser();subs=parser.add_subparsers(dest='command',required=True)
    p=subs.add_parser('prepare');p.add_argument('--destination',type=Path,required=True)
    p=subs.add_parser('import');p.add_argument('--archive',type=Path,required=True);p.add_argument('--checksum',type=Path,required=True)
    p.add_argument('--trusted-input-dir',type=Path,required=True);p.add_argument('--input-sha256',required=True)
    p.add_argument('--destination',type=Path);p.add_argument('--execute-import',action='store_true');args=parser.parse_args()
    result=prepare(args.destination) if args.command=='prepare' else import_result(args.archive,args.checksum,args.trusted_input_dir,args.input_sha256,args.destination,args.execute_import)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

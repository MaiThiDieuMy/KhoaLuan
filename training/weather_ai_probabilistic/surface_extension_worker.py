"""Staged Kaggle-only quantile extension worker. No acquisition or production.

A complete handoff/importer acceptance gate is required before execution_ready.
Checkpoint transport reuses the tested bounded surface archive implementation.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
from datetime import datetime,timezone
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import time
import zipfile

import numpy as np
import psutil

from training.weather_ai_probabilistic import experiment as e
from training.weather_ai_probabilistic import surface_extension as q
from training.weather_ai_probabilistic import surface_extension_evaluation as v
from pipelines.weather import surface_artifacts as transport

STAGES=('preflight','fit','predict_development','calibrate','predict_outer','derive','fixtures','evaluate','reproduce','package','checkpoint','restore')
VERSION='seven_target_quantile_worker_v1'


def run_id(value):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,100}',value) or '..' in value:raise ValueError('Safe experiment ID required')
    return value


def output_folder(root,identity):return Path(root)/'runs'/run_id(identity)


def resource_status(cfg,out,*,ram=None,free=None):
    """Actual free resources, explicit remaining arrays plus one export copy."""
    out=Path(out);used=sum(p.stat().st_size for p in out.rglob('*') if p.is_file()) if out.exists() else 0
    planned=int(cfg['planned_output_bytes']);remaining=max(0,planned-used)
    required=used+2*remaining+2*2**30
    ram=psutil.virtual_memory().available if ram is None else ram
    free=shutil.disk_usage('/kaggle/working').free if free is None else free
    return dict(ram_available_bytes=int(ram),disk_free_bytes=int(free),used_output_bytes=used,
        proposed_remaining_output_bytes=remaining,required_disk_bytes=required,
        formula='existing output +2*remaining proposed output +2GiB safety; input/runtime already staged',
        sufficient=bool(ram>=cfg['resources']['ram_gib']*2**30 and free>=required),
        actual_peak=None,scope_reduced=False)


def require_gate(root,out):
    e.require_kaggle(root);cfg=q.verify_input(root);bound=q.binding(root,out)
    gate=e.read(Path(out)/'preflight.json')
    if not cfg.get('execution_ready') or gate['status']!='GO_QUANTILE_EXECUTION' or cfg.get('evaluator_version')!=v.VERSION or cfg.get('worker_version')!=VERSION:
        raise ValueError('Sealed execution/evaluator/worker gate required')
    if gate['input_sha256']!=bound['input_manifest_sha256'] or gate['config_sha256']!=bound['config_sha256']:raise ValueError('Preflight input/config changed')
    resources=resource_status(cfg,out)
    if not resources['sufficient']:raise e.Pause('Resource reserve insufficient; keep same run and full scope')
    return cfg,bound


def preflight(root,out):
    e.require_kaggle(root);root=Path(root);out=Path(out);cfg=q.verify_input(root);bound=q.binding(root,out)
    if not cfg.get('execution_ready') or cfg.get('evaluator_version')!=v.VERSION or cfg.get('worker_version')!=VERSION:
        raise ValueError('Core-only input is not an accepted executable handoff')
    versions={name:importlib.metadata.version(name) for name in ['numpy','pandas','scipy','lightgbm','pyarrow','matplotlib','psutil','pytest']}
    if versions['lightgbm']!='4.6.0':raise ValueError('Pinned LightGBM4.6.0 required')
    tests=cfg['preflight_tests']
    for rel in tests:transport.safe_name(rel)
    test=subprocess.run([sys.executable,'-I','-c',"import sys,pytest;sys.path.insert(0,"+repr(str(root))+");raise SystemExit(pytest.main("+repr(['-q']+tests)+"))"],
        cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace')
    (out/'preflight_tests.log').write_text(test.stdout+test.stderr,encoding='utf-8')
    if test.returncode:raise ValueError('Kaggle software tests failed: '+test.stdout[-2000:])
    with e.Data(root) as data:
        part=data.part(2020,'base_fit');ids=np.array([0,17,1079,1080],np.int64)
        x=data.x(2020,'base_fit',ids,28)
        if x.shape!=(4,len(e.names(28))) or not np.isfinite(x).all():raise ValueError('Train-input feature smoke')
        cohort={str(fold):e.identity(data.part(fold,'outer_evaluation').origin_hour.to_numpy(np.int64)) for fold in cfg['outer_years']}
    resources=resource_status(cfg,out)
    if not resources['sufficient']:raise e.Pause('Post-install resources insufficient; no scope reduction')
    receipt=dict(status='GO_QUANTILE_EXECUTION',input_sha256=bound['input_manifest_sha256'],config_sha256=bound['config_sha256'],
        versions=versions,resources=resources,outer_cohort_hashes=cohort,python=sys.version,OS=platform.platform(),
        at_utc=e.stamp(),smoke='4 train-case causal feature rows only; no model fit or forecast score')
    e.write(out/'preflight.json',receipt);return receipt


def fixture_case_ids(n):
    if not isinstance(n,int) or n<2:raise ValueError('At least two origins for reload fixture')
    return np.array([0,17,18,1079,(n-1)*1080,(n-1)*1080+17,n*1080-18,n*1080-1],np.int64)


def fixtures(root,out):
    cfg,bound=require_gate(root,out);out=Path(out)
    with e.Data(root) as data:
        for fold in cfg['outer_years']:
            folder=out/f'fixtures/{fold}';commit=folder/'receipt.json'
            if commit.exists():v.verify_part(folder,bound);continue
            q.preserve_uncommitted(folder,out);folder.mkdir(parents=True,exist_ok=False)
            part=data.part(fold,'calibration_selection');ids=fixture_case_ids(len(part));prefix=q.PrefixQuantiles(data,fold)
            raw=np.stack([q.raw_prediction(data,prefix,out,fold,'calibration_selection',ids,t,cfg) for t in q.TARGETS],axis=1)
            oi,lead,grid=data.keys(fold,'calibration_selection',ids)
            np.savez(folder/'reload.npz',case_ids=ids,origin_hours=data.hours[oi],lead_steps=lead,grid=grid,
                features=data.x(fold,'calibration_selection',ids,28),raw=raw)
            e.write(commit,dict(binding=bound,role='calibration_selection',fold=fold,cases=len(ids),fixture_values=raw.size,
                selection='first/last fixed case identities, never selected by error',rtol=2e-6,atol=1e-6,
                files={'reload.npz':e.sha(folder/'reload.npz')}))
    return dict(status='FIXED_RELOAD_FIXTURES_SAVED',prediction_values=4*8*6*3)


def verify_sealed(out,root):
    out=Path(out);root=Path(root);manifest=e.read(out/'experiment_manifest.json')
    if manifest['status']!='KAGGLE_SEVEN_TARGET_QUANTILE_COMPLETE_PENDING_TRUSTED_IMPORT':raise ValueError('Unrecognized completed result')
    if manifest['input_sha256']!=e.sha(root/'extension_manifest.json') or manifest['config_sha256']!=e.sha(root/'extension_config.json'):raise ValueError('Sealed input/config binding')
    for rel,h in manifest['files'].items():
        transport.safe_name(rel)
        if e.sha(out/rel)!=h:raise ValueError('Sealed output changed: '+rel)
    return manifest


def reproduce(root,out):
    cfg,bound=require_gate(root,out);out=Path(out)
    original=e.read(out/'evaluation/evaluation_manifest.json')
    if original['binding']!=bound:raise ValueError('Original evaluation input changed')
    dst=out/'reproduction';v.evaluate(root,out,destination=dst)
    comparisons=[]
    for rel,h in original['files'].items():
        if Path(rel).suffix in {'.csv','.png'}:
            if e.sha(out/'evaluation'/rel)!=h or e.sha(dst/rel)!=h:raise ValueError('Metric/figure reproduction differs: '+rel)
            comparisons.append(dict(file=rel,sha256=h,status='BYTE_IDENTICAL'))
    result=dict(status='SAME_RUNTIME_REPRODUCTION_PASS_NOT_INDEPENDENT_CONFIRMATION',files=comparisons,
        full_bootstrap_replayed=True,retraining=False,at_utc=e.stamp())
    e.write(out/'reproduction.json',result);return result


def package(root,out,target):
    e.require_kaggle(root);root=Path(root);out=Path(out);target=Path(target)
    if target.resolve().is_relative_to(out.resolve()):raise ValueError('Export must be outside run folder')
    if target.exists():
        verify_sealed(out,root);pin=e.read(target.with_suffix('.checksum.json'))
        if pin['sha256']!=e.sha(target) or pin['bytes']!=target.stat().st_size:raise ValueError('Existing result ZIP changed')
        return pin
    if (out/'experiment_manifest.json').exists():manifest=verify_sealed(out,root)
    else:
        cfg,bound=require_gate(root,out);evaluation=e.read(out/'evaluation/evaluation_manifest.json')
        if evaluation['binding']!=bound or evaluation['source_sha256']!=e.sha(Path(v.__file__)):raise ValueError('Evaluation source/binding changed')
        for rel,h in evaluation['files'].items():
            if e.sha(out/'evaluation'/rel)!=h:raise ValueError('Evaluation changed')
        for fold in cfg['outer_years']:
            v.verify_derived_lineage(out,fold,bound);v.verify_part(out/f'fixtures/{fold}',bound)
        if e.read(out/'reproduction.json')['status']!='SAME_RUNTIME_REPRODUCTION_PASS_NOT_INDEPENDENT_CONFIRMATION':raise ValueError('Reproduction gate missing')
        sources=out/'sources';sources.mkdir(exist_ok=True)
        input_manifest=e.read(root/'extension_manifest.json')
        for rel,h in input_manifest['files'].items():
            if rel.endswith('.py') or rel in {'extension_config.json','PROTOCOL.md','requirements_kaggle.txt'}:
                p=sources/rel;p.parent.mkdir(parents=True,exist_ok=True)
                if p.exists() and e.sha(p)!=h:raise ValueError('Source snapshot changed')
                if not p.exists():shutil.copyfile(root/rel,p)
        shutil.copyfile(root/'extension_manifest.json',sources/'extension_manifest.json')
        # Rain quantile bytes are needed to reconstruct the shared raw/control arm.
        for fold in cfg['outer_years']:
            p=out/f'frozen_rain/{fold}/quantiles_adjusted.npy';p.parent.mkdir(parents=True,exist_ok=True)
            if not p.exists():shutil.copyfile(root/f'frozen_rain/{fold}/quantiles_adjusted.npy',p)
            if e.sha(p)!=input_manifest['files'][f'frozen_rain/{fold}/quantiles_adjusted.npy']:raise ValueError('Frozen rain changed during export')
        e.write(out/'prediction_schema.json',dict(axes=['origin','lead','target','grid','alpha'],shape_tail=[60,7,18,3],
            leads_hours=list(range(6,361,6)),targets=list(v.CHANNELS),units=list(v.UNITS),alphas=list(q.ALPHAS),
            origin='int64 UTC hours',valid_time='origin+lead',interval='tp/ssr/str:(valid-6h,valid]; others instantaneous',
            raw_nonrain='predictions/<fold>/outer_evaluation/raw_nonrain.npy + frozen_rain/<fold>/quantiles_adjusted.npy',
            point_baseline='Daily_point.npy, a degenerate quantile comparator, not calibrated uncertainty',
            masks='all required canonical values finite/QC valid; fail closed, no hidden case dropping',available_at=None,operational=False))
        registry=pd_registry(out,cfg)
        e.write(out/'completion.json',dict(status='KAGGLE_QUANTILE_COMPLETE_PENDING_TRUSTED_IMPORT',registered_slots=len(registry),
            fitted_heads=sum(r['status']=='FITTED' for r in registry),prefix_fallback_heads=sum(r['status']=='PREFIX_FALLBACK' for r in registry),
            rain_refits=0,forecast_shape=[60,7,18,3],full_CDF_CRPS=False,operational=False))
        files={p.relative_to(out).as_posix():e.sha(p) for p in out.rglob('*') if p.is_file() and p.name not in {'experiment_manifest.json','RUN_INCOMPLETE.json'}}
        manifest=dict(status='KAGGLE_SEVEN_TARGET_QUANTILE_COMPLETE_PENDING_TRUSTED_IMPORT',files=files,
            run_id=e.read(out/'run_identity.json')['run_id'],input_sha256=bound['input_manifest_sha256'],config_sha256=bound['config_sha256'],
            operational=False,full_goal_complete=False,full_phase7_benchmark=False)
        e.write(out/'experiment_manifest.json',manifest)
    target.parent.mkdir(parents=True,exist_ok=True);partial=target.with_suffix('.'+str(time.time_ns())+'.partial')
    with zipfile.ZipFile(partial,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as archive:
        for rel in manifest['files']:archive.write(out/rel,rel)
        archive.write(out/'experiment_manifest.json','experiment_manifest.json')
    transport.preflight_archive(partial);partial.rename(target)
    result=dict(path=str(target),bytes=target.stat().st_size,sha256=e.sha(target),run_id=manifest['run_id'],status='EXPORTED_PENDING_TRUSTED_IMPORT')
    transport.write(target.with_suffix('.checksum.json'),result)
    return result


def pd_registry(out,cfg):
    registry=[]
    for fold in cfg['outer_years']:
        for target in q.TARGETS:
            for alpha in q.ALPHAS:
                folder=q.trial_folder(out,fold,target,alpha);record=e.read(folder/'receipt.json')
                for rel,h in record['files'].items():
                    if e.sha(folder/rel)!=h:raise ValueError('Model trial changed')
                registry.append(record)
    if len(registry)!=72:raise ValueError('Incomplete registered model budget')
    e.write(Path(out)/'model_registry.json',dict(models=registry,selection='base_tune early stopping; no after-tuning refit',rain_fit=False))
    return registry


def _worker_locked(root,identity,stage,*,max_new_fits=None,target=None):
    e.require_kaggle(root);root=Path(root);identity=run_id(identity)
    if stage not in STAGES:raise ValueError('Unknown stage')
    if stage in {'checkpoint','restore','package'} and target is None:raise ValueError('Explicit checkpoint/export target required')
    cfg=q.verify_input(root);out=output_folder(root,identity)
    if stage=='restore':
        result=transport.restore_checkpoint(target,out,input_manifest=root/'extension_manifest.json',config=root/'extension_config.json')
        if e.read(out/'run_identity.json')['run_id']!=identity:raise ValueError('Checkpoint belongs to another RUN_ID')
        return result
    if (out/'experiment_manifest.json').exists():
        verify_sealed(out,root)
        if stage=='package':return package(root,out,target)
        if stage!='checkpoint':return dict(status='SEALED_RESULT_VERIFIED_NO_REEXECUTION',stage=stage)
    out.mkdir(parents=True,exist_ok=True)
    expected=dict(run_id=identity,input_sha256=e.sha(root/'extension_manifest.json'),config_sha256=e.sha(root/'extension_config.json'))
    if (out/'run_identity.json').exists() and e.read(out/'run_identity.json')!=expected:raise ValueError('Run identity changed')
    if not (out/'run_identity.json').exists():e.write(out/'run_identity.json',expected)
    try:
        if stage=='checkpoint':return transport.checkpoint(out,target,input_manifest=root/'extension_manifest.json',config=root/'extension_config.json')
        if stage=='package':return package(root,out,target)
        if stage!='preflight':require_gate(root,out)
        started=time.perf_counter()
        if stage=='preflight':result=preflight(root,out)
        elif stage=='fit':result=q.fit(root,out,max_new_fits=max_new_fits)
        elif stage=='predict_development':result=[q.predict_role(root,out,role) for role in q.DEVELOPMENT]
        elif stage=='calibrate':result=q.calibrate(root,out)
        elif stage=='predict_outer':result=q.predict_role(root,out,'outer_evaluation')
        elif stage=='derive':result=v.derive(root,out)
        elif stage=='fixtures':result=fixtures(root,out)
        elif stage=='evaluate':result=v.evaluate(root,out)
        elif stage=='reproduce':result=reproduce(root,out)
        e.write(out/f'stages/{stage}.json',dict(stage=stage,seconds=time.perf_counter()-started,at_utc=e.stamp(),
            end_resources=resource_status(cfg,out),actual_peak=None,result=result))
        return result
    except Exception as exc:
        e.write(out/f'failures/{stage}_{time.time_ns()}.json',dict(type=type(exc).__name__,status='PAUSED' if isinstance(exc,e.Pause) else 'FAILED_OR_UNCOMMITTED',at=e.stamp()))
        raise


def worker(root,identity,stage,*,max_new_fits=None,target=None):
    e.require_kaggle(root);root=Path(root);identity=run_id(identity)
    lock=root/('.'+identity+'.worker.lock')
    # Lock lives outside output, so exported checkpoints never restore a stale
    # lock. Sealed export/restore paths use the same exclusive protection.
    with lock.open('x') as f:f.write(str(os.getpid()))
    try:return _worker_locked(root,identity,stage,max_new_fits=max_new_fits,target=target)
    finally:lock.unlink()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('stage',choices=STAGES)
    parser.add_argument('--root',type=Path,required=True);parser.add_argument('--run-id',required=True)
    parser.add_argument('--max-new-fits',type=int);parser.add_argument('--target',type=Path);args=parser.parse_args()
    try:result=worker(args.root,args.run_id,args.stage,max_new_fits=args.max_new_fits,target=args.target)
    except e.Pause as exc:print('PAUSED:',str(exc),flush=True);raise SystemExit(75)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

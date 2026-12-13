"""Frozen L8/M0 experimental IFS forecasts and delayed, matched verification.

This collection experiment does not grant InitialStateApproval or use serving
registries. Original operational/shadow acceptance gates remain unchanged.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
import uuid

import numpy as np

from pipelines.weather import surface_forecast as f
from pipelines.weather import surface_initial_state as d
from pipelines.weather import surface_source_comparison as ref

ROOT=d.ROOT
CONFIG=ROOT/'configs/weather_ai_prospective.json'
OUTPUT=ROOT/'.runtime/weather_ai_prospective'
REFERENCE=ROOT/'.runtime/weather_ai_prospective_reference'
MODEL='phase4b_surface18_v3_20261124/L8_neighbor_mean__M0'


def checked(base, name, expected):
    path=(Path(base)/name).resolve()
    if not path.is_relative_to(Path(base).resolve()) or not f.valid_hash(expected) or d.sha(path)!=expected:
        raise ValueError('Pinned experiment artifact/code changed')
    return path


def bind(path=CONFIG):
    cfg=ref.acquisition.read(path)
    if cfg.get('schema')!='surface_ifs_experiment_v1' or cfg.get('enabled') is not True or cfg.get('scope')!='experimental_collection_only':
        raise ValueError('Explicit experimental collection configuration required')
    if cfg.get('source_approved') is not False or cfg.get('production_approval') is not False or cfg.get('model_version')!=MODEL:
        raise ValueError('No source or production approval in this experiment')
    if cfg['device']!='cpu' or cfg['threads']!=1:raise ValueError('Frozen CPU inference configuration required')
    for name,sha in (cfg['trusted_code']|cfg['protected_files']).items():checked(ROOT,name,sha)
    folder=(ROOT/cfg['model_root']).resolve()
    if not folder.is_relative_to(ROOT):raise ValueError('Model directory outside workspace')
    paths={name:checked(folder,name,sha) for name,sha in cfg['model_files'].items()}
    registry=ref.acquisition.read(paths['model_registry.json'])
    lock=ref.acquisition.read(paths['selection_lock.json'])
    receipt=ref.acquisition.read(paths['import_receipt.json'])
    manifest=ref.acquisition.read(paths['experiment_manifest.json'])
    if receipt.get('imported') is not True or lock['selected_arm']!='L8_neighbor' or lock['test_used_for_selection'] is not False or lock['registry_sha256']!=cfg['model_files']['model_registry.json']:
        raise ValueError('Accepted validation-locked L8 model required')
    records=[r for r in registry['models'] if r['trial_id']=='L8_neighbor']
    if [r['seed'] for r in records]!=cfg['seeds'] or [r['best_epoch'] for r in records]!=cfg['epochs'] or len(records)!=3:
        raise ValueError('Frozen three-seed/epoch binding mismatch')
    for record in records:
        if record['architecture']['L']!=8 or record['architecture']['spatial'] is not True:
            raise ValueError('L8 native-neighbour architecture required')
        if manifest['files'].get(record['weights'])!=record['weights_sha256']:
            raise ValueError('Checkpoint differs from imported manifest')
        checked(folder,record['weights'],record['weights_sha256'])
    identity=cfg['identity_parameters']
    m0=ref.acquisition.read(checked(ROOT,identity['path'],identity['sha256']))
    if m0['candidate']['kind']!='identity' or any(w['intercept']!=0 or np.any(w['coef']) for w in m0['weights']):
        raise ValueError('M0 must be exact identity, no newly fitted correction')
    from training.weather_ai_surface.model import feature_contract
    if registry['feature_contract']!=feature_contract():raise ValueError('Native feature contract changed')
    return cfg,registry,records,folder


def predict(arrays, binding):
    cfg,registry,records,folder=binding
    import torch
    from training.weather_ai_surface.model import SurfaceTCN
    from training.weather_ai_phase3 import model as native
    torch.set_num_threads(cfg['threads'])
    x=torch.from_numpy(np.array(arrays['values'][None],dtype=np.float32))
    past,future=native.contexts(arrays['valid_hours'][-1:],8)
    past=torch.from_numpy(past);future=torch.from_numpy(future)
    values=[]
    with torch.inference_mode():
        for record in records:
            net=SurfaceTCN(record['architecture'],registry['mean'],registry['scale'])
            native.load_weights(net,folder/record['weights'],record['weights_sha256'])
            net.eval()
            values.append(net(x,past,future).numpy()[0])
    seeds=np.asarray(values)
    if seeds.shape!=(3,*f.SHAPE) or not np.isfinite(seeds).all():raise ValueError('Incomplete/nonfinite native inference')
    return seeds,np.mean(seeds,axis=0,dtype=np.float64).astype(np.float32)


def eligible(origin, publication):
    """Instant at/after publication; flux must have its entire interval ahead."""
    return np.broadcast_to(np.array([[f.interval(origin,h,t)[0]>=publication for t in f.TARGETS]
                                     for h in f.LEADS])[:,:,None,None],f.SHAPE).copy()


def reference_plan(origin, config_sha):
    key=ref.acquisition.digest(dict(origin=origin.isoformat(),config_sha256=config_sha))
    hours=np.array([int(origin.timestamp()//3600)+h for h in f.LEADS],dtype=np.int64)
    return dict(schema='surface_forecast_reference_v1',origin=origin.isoformat(),config_sha256=config_sha,
                output_root=str((REFERENCE/key).resolve()),requests=ref.reference_requests(hours))


def verify_saved(folder):
    folder=Path(folder).resolve();manifest=ref.acquisition.read(folder/'experiment_manifest.json')
    for name,sha in manifest['files'].items():checked(folder,name,sha)
    cube=f.ForecastCube.from_document(ref.acquisition.read(folder/'forecast.json'))
    result=ref.acquisition.read(folder/'result.json')
    if cube.mode!='shadow' or result['scope']!='EXPERIMENTAL_UNAPPROVED_IFS_INPUT' or result['source_approved'] is not False:
        raise ValueError('Experimental forecast identity mismatch')
    if ref.acquisition.read(folder/'reference_plan.json')!=reference_plan(cube.issue_time,result['config_sha256']):
        raise ValueError('Forecast reference plan differs from exact issued horizon')
    return cube,result


def archive(folder, inputs, config):
    sources=['pipelines/weather/surface_prospective.py','pipelines/weather/surface_collection.py',
             'pipelines/weather/surface_source_comparison.py','pipelines/weather/surface_forecast.py',
             'pipelines/weather/surface_initial_state.py','pipelines/weather/manual_era5_acquisition.py',
             'pipelines/weather/era5_state_dataset.py','training/weather_ai_surface/model.py',
             'training/weather_ai_phase3/model.py','tests/test_surface_prospective.py',
             'configs/weather_ai_prospective.json','configs/weather_model_release.json',
             'configs/weather_contract.yaml','data/weather/geography/binh_dinh_geography_metadata.json','README.md']
    for name in sources:
        dest=folder/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,dest)
    shutil.copy2(config,folder/'sources/configs/weather_ai_prospective.json')
    d.write(folder/'environment.json',dict(python=sys.version,platform=platform.platform(),command=sys.argv,
        recorded_at_utc=datetime.now(timezone.utc).isoformat(),report_timezone='Asia/Saigon',
        packages={p:importlib.metadata.version(p) for p in ['numpy','torch','pandas','eccodes','matplotlib']},
        seed=None,seed_policy='Frozen weights, CPU single thread, eval/dropout disabled; no fitting/sampling. Training seed IDs are recorded separately.'))
    d.write(folder/'experiment_manifest.json',dict(inputs=inputs,config_sha256=d.sha(config),
        source_sha256={n:d.sha(config if n=='configs/weather_ai_prospective.json' else ROOT/n) for n in sources},
        files={p.relative_to(folder).as_posix():d.sha(p) for p in folder.rglob('*') if p.is_file()},
        scope='EXPERIMENTAL_UNAPPROVED_IFS_INPUT',source_approved=False,production_approval=False))


def render(folder, output):
    """Regenerate the measured forecast figure solely from its frozen CSV."""
    import csv
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    with (Path(folder)/'figure_values.csv').open(encoding='utf-8',newline='') as stream:rows=list(csv.DictReader(stream))
    fig,axes=plt.subplots(4,2,figsize=(11,10),constrained_layout=True)
    for c,(target,ax) in enumerate(zip(f.TARGETS,axes.flat)):
        data=[r for r in rows if r['target']==target]
        leads=[int(r['lead_hours']) for r in data]
        ax.plot(leads,[float(r['mean']) for r in data],color='#127154',label='AI spatial mean')
        ax.fill_between(leads,[float(r['minimum']) for r in data],[float(r['maximum']) for r in data],color='#d8eadd',label='AI spatial range')
        ax.plot(leads,[float(r['persistence_mean']) for r in data],color='#976a33',linestyle='--',label='Persistence')
        ax.set(title=target,ylabel=f.UNITS[c],xlabel='Lead from input origin (hours)');ax.legend(fontsize=7)
    axes.flat[-1].set_visible(False)
    fig.suptitle('Experimental frozen L8/M0 on IFS input; source not approved\nSpatial range is not predictive uncertainty; raw values retained with QC')
    fig.savefig(output,dpi=300);plt.close(fig)


def run(candidate_run, output_root=OUTPUT, config=CONFIG, *, clock=None):
    binding=bind(config);cfg,registry,records,model_folder=binding
    config_sha=d.sha(config)
    receipt,arrays=ref.load_candidate(candidate_run)
    if receipt['source']!=d.SOURCE or receipt['source_approved'] is not False or receipt['inference_executed'] is not False:
        raise ValueError('Verified unapproved IFS delivery required')
    origin=d.origin_time(receipt['origin_time'])
    plan=reference_plan(origin,config_sha)
    key=Path(plan['output_root']).name
    root=Path(output_root).resolve();root.mkdir(parents=True,exist_ok=True)
    target=root/key
    from pipelines.weather.surface_collection import lease
    with lease(root/'writer.lock'):
        if target.exists():
            _,saved=verify_saved(target)
            if saved['input_payload_sha256']!=receipt['payload_sha256']:raise ValueError('Same issued run conflicts with another input payload')
            return saved|dict(status='ALREADY_STORED',output_directory=str(target))
        pending=root/('pending_'+key+'_'+uuid.uuid4().hex[:8]);pending.mkdir()
        clock=clock or (lambda:datetime.now(timezone.utc))
        try:
            cutoff=f.utc(clock())
            if cutoff<origin or np.any(arrays['available_hours']>cutoff.timestamp()/3600):
                raise ValueError('Input not actually available by inference cutoff')
            started=time.perf_counter();seeds,point=predict(arrays,binding);seconds=time.perf_counter()-started
            publication=f.utc(clock())
            if publication<cutoff:raise ValueError('Inference clock moved backwards')
            bind(config)  # Recheck code, checkpoints and protected release before publication.
            if d.sha(config)!=config_sha or d.sha(receipt['payload_path'])!=receipt['payload_sha256']:
                raise ValueError('Input/config changed during inference')
            provenance=f.Provenance(source=d.SOURCE,source_version=receipt['product_version'],model_version=MODEL,
                input_hashes=dict(initial_state=receipt['payload_sha256'],initial_state_receipt=d.sha(Path(candidate_run)/'delivery_receipt.json'),config=config_sha,
                    registry=cfg['model_files']['model_registry.json'],M0=cfg['identity_parameters']['sha256']),
                initial_state_source=d.SOURCE,independent_ai=True)
            cube=f.ForecastCube.create(run_id='ifs-experiment:'+key,issue_time=origin,produced_at=publication,
                    available_at=publication,mode='shadow',values=point,provenance=provenance)
            baseline=np.broadcast_to(arrays['values'][-1],f.SHAPE).copy();baseline_qc=f.qc_flags(baseline)
            mask=eligible(origin,publication)
            np.savez_compressed(pending/'predictions.npz',point=point,seeds=seeds,persistence=baseline,
                    qc=cube.qc,persistence_qc=baseline_qc,prospective_eligible=mask)
            d.write(pending/'forecast.json',cube.document());d.write(pending/'reference_plan.json',plan)
            rows=[];figures=[]
            for row in cube.rows():
                li=f.LEADS.index(row['lead_hours']);ci=f.TARGETS.index(row['target'])
                yi=f.LATITUDE.index(row['latitude']);xi=f.LONGITUDE.index(row['longitude']);ix=(li,ci,yi,xi)
                rows.append(row|dict(produced_at=publication.isoformat(),input_cutoff=cutoff.isoformat(),
                    input_payload_sha256=receipt['payload_sha256'],config_sha256=config_sha,
                    persistence_value=float(baseline[ix]),persistence_qc=int(baseline_qc[ix]),
                    prospective_eligible=bool(mask[ix]),reference='',reference_status='NOT_AVAILABLE',
                    experiment_scope='EXPERIMENTAL_UNAPPROVED_IFS_INPUT'))
            ref.table(pending/'predictions.csv',rows)
            for li,lead in enumerate(f.LEADS):
                for ci,name in enumerate(f.TARGETS):
                    x=cube.values[li,ci]
                    figures.append(dict(target=name,lead_hours=lead,unit=f.UNITS[ci],minimum=float(x.min()),mean=float(x.mean()),
                        maximum=float(x.max()),persistence_mean=float(baseline[li,ci].mean()),qc_flagged_cells=int(np.count_nonzero(cube.qc[li,ci]))))
            ref.table(pending/'figure_values.csv',figures);render(pending,pending/'forecast.png')
            result=cube.summary()|dict(status='EXPERIMENTAL_FORECAST_STORED',scope='EXPERIMENTAL_UNAPPROVED_IFS_INPUT',
                source_approved=False,production_approval=False,model_version=MODEL,origin=origin.isoformat(),
                input_cutoff=cutoff.isoformat(),produced_at=publication.isoformat(),config_sha256=config_sha,
                input_payload_sha256=receipt['payload_sha256'],seed_ids=cfg['seeds'],epochs=cfg['epochs'],
                inference_seconds=seconds,prospective_eligible_values=int(mask.sum()),
                prospective_common_QC_values=int(np.count_nonzero(mask&(cube.qc==0)&(baseline_qc==0))),
                forecast_end=(origin+timedelta(hours=360)).isoformat(),output_directory=str(target),
                inference=True,training=False,forecast_skill=None,reference_status='NOT_AVAILABLE')
            d.write(pending/'result.json',result)
            ref.table(pending/'processing_metrics.csv',[dict(metric=k,value=result[k],status='VERIFIED')
                for k in ['total_values','usable_values','qc_flagged_values','prospective_eligible_values','prospective_common_QC_values','inference_seconds']])
            ref.table(pending/'model_comparison.csv',[dict(model=m,MAE='',RMSE='',Bias='',status='NOT_AVAILABLE',reason='Full matching future ERA5/ERA5T reference not delivered') for m in [MODEL,'persistence']])
            d.write(pending/'figure_index.json',dict(file='forecast.png',dpi=300,source='figure_values.csv',
                caption='Measured model outputs, all 60 leads; QC preserved, spatial range is not uncertainty. No forecast skill measured.'))
            (pending/'methods_report.md').write_text('# Experimental prospective forecast\n\nFrozen validation-selected L8 neighbour TCN, seeds 20261124/25/26, epochs 12/19/18, native train scaler and calendar. Float64 seed mean cast to float32; M0 is exact identity. CPU single thread, eval mode. Persistence repeats the last complete six-hour native state. No fitting, projection or clipping. Actual IFS receipts precede input cutoff; produced_at is measured after inference. Instant valid time and full flux interval must start at/after publication to be prospectively eligible. Full 360h reference plan is separate from the eight input-state reference plan. Model and persistence will be scored on identical eligible, common-QC cells, retaining excluded counts. IFS source remains scientifically unapproved; the accepted runtime approval gate is unchanged.\n',encoding='utf-8')
            (pending/'results_report.md').write_text(f'# Experimental result\n\nEXPERIMENTAL: {MODEL}, origin {origin.isoformat()}, publication {publication.isoformat()}. Stored 7560 forecast values; {result["qc_flagged_values"]} QC flagged, {result["prospective_common_QC_values"]} eligible common-QC values. See predictions.csv for raw values and intervals. Forecast skill, forecast-reference error and MOS comparison: NOT_AVAILABLE. GO for accumulating experimental forecasts; NO-GO for serving/promotion or agricultural actions.\n',encoding='utf-8')
            archive(pending,dict(candidate_run=str(Path(candidate_run).resolve()),candidate_manifest_sha256=d.sha(Path(candidate_run)/'experiment_manifest.json'),
                payload_sha256=receipt['payload_sha256'],checkpoints=[dict(path=str(model_folder/r['weights']),sha256=r['weights_sha256']) for r in records]),config)
            os.rename(pending,target)
            return result
        except Exception as error:
            d.write(pending/'failed_run.json',dict(status='FAILED_NOT_PUBLISHED',error_type=type(error).__name__,at_utc=datetime.now(timezone.utc).isoformat()))
            raise


def paired_metrics(point, baseline, reference, mask, qc, baseline_qc):
    if any(np.shape(x)!=f.SHAPE for x in [point,baseline,reference,mask,qc,baseline_qc]) or not np.isfinite(reference).all():
        raise ValueError('Complete reference and exact forecast cohort required')
    common=mask&(qc==0)&(baseline_qc==0)&np.isfinite(point)&np.isfinite(baseline)
    rows=[]
    for ci,target in enumerate(f.TARGETS):
        for horizon,lo,hi in [('all',6,360),('d1_3',6,72),('d4_7',78,168),('d8_15',174,360)]:
            leadmask=np.array([lo<=h<=hi for h in f.LEADS]);selected=common[:,ci]&leadmask[:,None,None]
            for model,values in [(MODEL,point),('persistence',baseline)]:
                errors=(values[:,ci]-reference[:,ci])[selected]
                rows.append(dict(model=model,target=target,horizon=horizon,unit=f.UNITS[ci],pairs=len(errors),
                    MAE=float(np.abs(errors).mean()) if len(errors) else '',
                    RMSE=float(np.sqrt(np.mean(errors**2))) if len(errors) else '',Bias=float(errors.mean()) if len(errors) else '',
                    status='EXPERIMENTAL' if len(errors) else 'NOT_AVAILABLE',
                    excluded_cells=int(leadmask.sum()*18-len(errors)),cohort='COMMON_QC_AND_ACTUAL_PUBLICATION'))
    return rows,common


def advance(folder):
    """One bounded full-horizon reference advance, then immutable matched score."""
    folder=Path(folder).resolve();cube,result=verify_saved(folder)
    verification=folder.parent/(folder.name+'_verification')
    if verification.exists():
        manifest=ref.acquisition.read(verification/'experiment_manifest.json')
        for name,sha in manifest['files'].items():checked(verification,name,sha)
        return dict(status='ALREADY_VERIFIED',output_directory=str(verification))
    plan=ref.acquisition.read(folder/'reference_plan.json')
    fetched=ref.fetch_validated(plan)
    if fetched.get('status')!='REFERENCES_DOWNLOADED_RUN_COMPARE':return fetched
    paths=[Path(plan['output_root'])/r['output'] for r in plan['requests']]
    hours=np.array([int(cube.issue_time.timestamp()//3600)+h for h in f.LEADS],dtype=np.int64)
    actual,edition=ref.read_reference(paths,hours)
    with np.load(folder/'predictions.npz',allow_pickle=False) as packet:
        rows,common=paired_metrics(packet['point'],packet['persistence'],actual,packet['prospective_eligible'],packet['qc'],packet['persistence_qc'])
    final=verification
    verification=final.with_name('pending_verification_'+final.name+'_'+uuid.uuid4().hex[:8])
    verification.mkdir()
    try:
        return _publish_score(folder,verification,final,paths,actual,edition,hours,rows,common)
    except Exception as error:
        d.write(verification/'failed_run.json',dict(status='FAILED_VERIFICATION_NOT_PUBLISHED',error_type=type(error).__name__))
        raise


def _publish_score(folder,verification,final,paths,actual,edition,hours,rows,common):
    ref.table(verification/'forecast_metrics.csv',rows)
    np.savez_compressed(verification/'paired_reference.npz',reference=actual,common_mask=common,valid_hours=hours)
    status=dict(status='EXPERIMENTAL_MATCHED_FORECAST_SCORED',reference_expver=edition,preliminary_reference=edition=='0005',
        paired_values=int(common.sum()),production_approval=False,decision='NO_GO_AUTOMATIC_PROMOTION_SINGLE_ISSUE_ONLY')
    d.write(verification/'result.json',status)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(4,2,figsize=(11,10),constrained_layout=True)
    for ci,(target,ax) in enumerate(zip(f.TARGETS,axes.flat)):
        selected=[r for r in rows if r['target']==target and r['horizon']=='all']
        for i,row in enumerate(selected):
            if row['pairs']:ax.bar(i,row['MAE'],color=['#127154','#976a33'][i])
            else:ax.text(i,0,'NOT_AVAILABLE',ha='center',fontsize=7)
        ax.set(xticks=[0,1],xticklabels=['AI','Persistence'],ylabel='MAE ('+f.UNITS[ci]+')',
               title=target+'; '+str(selected[0]['pairs'])+' common pairs')
    axes.flat[-1].set_visible(False)
    fig.suptitle('Experimental matched forecast errors; one issue\nReference expver '+edition+'; no automatic promotion')
    fig.savefig(verification/'forecast_errors.png',dpi=300);plt.close(fig)
    d.write(verification/'figure_index.json',dict(file='forecast_errors.png',dpi=300,source='forecast_metrics.csv',
        caption='MAE on the same prospective eligible and common-QC cells; a single issue does not establish generalisation.'))
    (verification/'methods_report.md').write_text('# Matched forecast verification\n\nSee archived inference protocol and forecast_metrics.csv. Error=forecast-reference. MAE=mean(abs(error)); RMSE=sqrt(mean(error^2)); Bias=mean(error). Same eligible/common-QC coordinates, targets, origins, valid times and complete six-hour intervals for AI and persistence. No partial reference, imputation, post-hoc selection or promotion. A single correlated issue is not an independent validation population.\n',encoding='utf-8')
    (verification/'results_report.md').write_text('# Matched forecast result\n\nEXPERIMENTAL measured paired errors are in forecast_metrics.csv. ERA5T edition remains preliminary. No selection or promotion; prospective multi-issue/multi-season evidence and matched NWP/MOS baselines remain required.\n',encoding='utf-8')
    archive(verification,dict(forecast_manifest_sha256=d.sha(folder/'experiment_manifest.json'),reference_sha256={p.name:d.sha(p) for p in paths}),folder/'sources/configs/weather_ai_prospective.json')
    os.rename(verification,final)
    return status|dict(output_directory=str(final))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['run','advance','render'])
    p.add_argument('--candidate-run',type=Path);p.add_argument('--forecast-run',type=Path)
    p.add_argument('--output-root',type=Path,default=OUTPUT);p.add_argument('--config',type=Path,default=CONFIG)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    if args.command=='run':
        if not args.candidate_run:p.error('run requires --candidate-run')
        result=run(args.candidate_run,args.output_root,args.config)
    elif args.command=='advance':
        if not args.forecast_run:p.error('advance requires --forecast-run')
        result=advance(args.forecast_run)
    else:
        if not args.forecast_run or not args.output:p.error('render requires --forecast-run and new --output')
        if args.output.exists():p.error('Never overwrite an existing figure')
        verify_saved(args.forecast_run);render(args.forecast_run,args.output);result={'status':'RENDERED_FROM_FROZEN_CSV'}
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

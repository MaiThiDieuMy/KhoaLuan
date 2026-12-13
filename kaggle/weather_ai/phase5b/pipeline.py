"""Phase5B immutable Kaggle preparation, staged execution and trusted import.

Local commands never fit corrections, recompute full forecast metrics, bootstrap
or render scientific figures. Use only accepted OOF states and own AI forecasts.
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
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zipfile

ROOT=Path(__file__).resolve().parents[3]
for _path in [ROOT,ROOT/'kaggle']:
    if str(_path) not in sys.path:sys.path.insert(0,str(_path))
from weather_ai.phase2 import pipeline as b
from training.weather_ai_correction import experiment as e

FOLDER=Path('kaggle/weather_ai/phase5b')
EXPERIMENT='phase5b_correction_v2_20261123'
UPLOAD=Path('.runtime/weather_ai_kaggle/phase5b_upload_v2_20261123')
PREPARATION=Path('reports/weather_ai/phase5b_preparation')/EXPERIMENT
ACCEPTANCE=Path('reports/weather_ai/phase5a2/phase5a2_acceptance_v1_20261123')
OOF=Path('reports/weather_ai/phase5a1/phase5a1_oof_v1_20261122_run01')
CANONICAL=Path('data/weather/research/era5_state')/b.DATASET
FOLDS=Path('.runtime/weather_ai_kaggle/phase5a1_upload_v2_20261122/payload/oof_inputs/fold_origin_indices.parquet')
CODE=['kaggle/weather_ai/phase2/pipeline.py',str(FOLDER/'pipeline.py').replace('\\','/'),
      'training/weather_ai_correction/experiment.py','training/weather_ai_correction/evaluation.py','tests/test_weather_ai_phase5b.py']
STAGES=['preflight','smoke','simple','m3','project_audit','report','package']


def validate_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]+',value):raise ValueError('Unsafe run ID')
    return value


def output(root,run):return Path(root)/'runs'/validate_id(run)


def protected(root):
    # Existing trusted production/pilot guard; not shipped as executable input.
    from weather_ai.phase5a1.pipeline import protected as prior
    return prior(Path(root))


def roadmap():
    return [("0","Data Audit","COMPLETED"),("1","Surface Dataset","COMPLETED"),("2","LightGBM","COMPLETED offline"),
        ("2B","Rainfall/SSR","COMPLETED offline"),("2C","Rain Policy/Calibration","COMPLETED offline"),("3","Surface TCN","COMPLETED offline"),
        ("3B","RAW/AI Benchmark","COMPLETED offline; MOSV14 lineage BLOCKED"),("4A","Multi-level Readiness","COMPLETED"),
        ("4A.1","ERA5 Pressure Pilot","PAUSED_WAITING_FOR_CDS"),("4B","Multi-level Kaggle","PENDING DATA"),("4C","Aurora","CONDITIONAL NO-GO"),
        ("5A","Correction Readiness","COMPLETED"),("5A.1","OOF Generation","ACCEPTED research OOF"),("5A.2","OOF Acceptance","COMPLETED"),
        ("5B","AI Bias/Residual Correction","PREPARED_FOR_KAGGLE; no correction fit locally"),
        ("6","P10/P50/P90, occurrence/amount, Brier/CRPS/coverage/calibration","PLANNED"),
        ("7","Full RAW/MOSV14/AI Benchmark","PLANNED"),("8","Initial State/ERA5T/MLOps/Self-host","PLANNED")]


def evidence(root):
    """Fail-closed integrity/provenance and stream audit, no forecast metrics."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    root=Path(root);accept=root/ACCEPTANCE;oof=root/OOF
    receipt=b.read(accept/'acceptance_receipt.json');integrity=b.read(accept/'integrity_manifest.json')
    if receipt['status']!='GO_RESEARCH_OOF_ACCEPTED' or receipt['execution_exit_code']!=0 or receipt['cleanup']!='PASS':raise ValueError('OOF acceptance not valid')
    b.check_files(accept,b.read(accept/'experiment_manifest.json')['files'],'experiment_manifest.json')
    original=b.read(oof/'experiment_manifest.json')
    if b.files(oof,exclude=('experiment_manifest.json','import_receipt.json'))!=original['files']:raise ValueError('Original OOF payload changed')
    if b.sha(oof/'experiment_manifest.json')!=integrity['original_manifest_sha256'] or b.sha(oof/'import_receipt.json')!=integrity['import_receipt_sha256']:raise ValueError('Original OOF receipt/manifest changed')
    from pipelines.weather.oof_acceptance import validator_hashes
    if validator_hashes(root)!=integrity['validator_code_sha256']:raise ValueError('Accepted validator code changed')
    cfg=b.read(root/FOLDER/'config.json');folds=pd.read_parquet(root/FOLDS);roles=e.role_hours(folds,cfg)
    sealed_input=b.read(oof/'sources/input_manifest.json')
    if b.sha(root/FOLDS)!=sealed_input['files']['oof_inputs/fold_origin_indices.parquet']['sha256']:raise ValueError('Fold indices differ from accepted OOF input')
    if b.sha(root/CANONICAL/'manifest.json')!=b.DATA_HASH:raise ValueError('Canonical version mismatch')
    for name,item in b.read(root/CANONICAL/'manifest.json')['files'].items():
        if b.sha(root/CANONICAL/b.safe_name(name))!=item['sha256']:raise ValueError('Canonical source changed: '+name)
    rows=pd.read_csv(oof/'oof_prediction_manifest.csv');streams=[]
    expected=['B2_OOF','TCN_s20261122','TCN_s20261123','TCN_s20261124','TCN_mean']
    if len(rows)!=20 or rows.duplicated(['fold_id','model']).any() or set(rows.model)!=set(expected):raise ValueError('OOF stream scope')
    for row in rows.itertuples():
        h=folds[(folds.fold==row.fold_id)&(folds.role=='outer_predict')].origin_hour.to_numpy(dtype=np.int64)
        if len(h)!=row.origins or len(set(h))!=len(h) or row.rows!=len(h)*7560 or row.source_cohort_hash!=e.fingerprint(h):raise ValueError('Stream identity counts')
        path=oof/b.safe_name(row.path)
        with pq.ParquetFile(path) as reader:
            if reader.metadata.num_rows!=row.rows or not {'origin','valid_time','lead_hours','target','latitude','longitude','forecast','reference','valid_mask','units','interval_start','interval_end'}.issubset(reader.schema_arrow.names):raise ValueError('OOF footer/schema')
        meta=b.read(oof/f'predictions/{row.fold_id}/{row.model}.json')
        with e.mapped(oof/f'predictions/{row.fold_id}/{row.model}.npy') as a:
            if a.shape!=(len(h),60,7,18) or not np.isfinite(a).all() or e.sha(oof/meta['path'])!=meta['sha256']:raise ValueError('NPY stream checksum/shape')
        streams.append(dict(fold=row.fold_id,model=row.model,origins=len(h),rows=int(row.rows),origin_days=len(set(h//24)),
            stream_type='single optimization seed' if row.model.startswith('TCN_s') else 'three-seed arithmetic mean' if row.model=='TCN_mean' else 'LightGBM point',
            correction_input=row.model in e.BASES,independent_seed_observations=False,identity_uniqueness='VERIFIED inherited1760strict batches + current immutable full-file hash/footer/NPY/unique-origin checks',
            source_sha256=row.sha256,cohort_sha256=row.source_cohort_hash,unit_contract=json.dumps(dict(zip(e.CHANNELS,e.UNITS))),status='VERIFIED'))
    if sum(r['rows'] for r in streams)!=211831200:raise ValueError('OOF total row mismatch')
    # Recheck exact aggregation with no inference or parameter fitting.
    for year in [2020,2021,2022,2023]:
        paths=[oof/f'predictions/OOF_{year}/TCN_s{s}.npy' for s in [20261122,20261123,20261124]]
        with e.mapped(paths[0]) as a,e.mapped(paths[1]) as c,e.mapped(paths[2]) as d,e.mapped(oof/f'predictions/OOF_{year}/TCN_mean.npy') as mean:
            for j in range(0,len(mean),16):
                if not np.array_equal(((a[j:j+16].astype(float)+c[j:j+16].astype(float)+d[j:j+16].astype(float))/3).astype(np.float32),mean[j:j+16]):raise ValueError('Seed aggregation mismatch')
    sources=['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
        'reports/weather_ai/phase5a/phase5a_readiness_v4_20261122/correction_experiment_protocol.md',
        str(ACCEPTANCE/'acceptance_report.md'),str(ACCEPTANCE/'acceptance_receipt.json'),str(ACCEPTANCE/'integrity_manifest.json'),
        str(ACCEPTANCE/'phase5b_training_gate.json'),str(ACCEPTANCE/'phase5b_feature_contract.csv'),
        str(OOF/'completion.json'),str(OOF/'experiment_manifest.json'),str(OOF/'config.json'),str(OOF/'oof_fold_registry.csv'),
        'reports/weather_ai/phase5a1_reviews/phase5a1_oof_v1_20261122_run01/results_interpretation.md',
        'training/weather_ai_baseline/experiment.py','training/weather_ai_phase3/model.py','training/weather_ai_oof/experiment.py']
    provenance=[]
    for phase,run in [('phase2','phase2_kaggle_v2_20261122'),('phase2b','phase2b_kaggle_v1_20261122'),('phase2c','phase2c_kaggle_v1_20261122'),('phase3','phase3_kaggle_v1_20261122'),('phase3b','phase3b_kaggle_v1_20261122')]:
        directory=Path('reports/weather_ai')/phase/run
        for name in ['import_receipt.json','completion.json','config.json','experiment_manifest.json']:
            path=directory/name;meta=b.read(root/path);sources.append(path.as_posix())
            if name=='import_receipt.json' and meta['status']!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Historical baseline import status')
            provenance.append(dict(phase=phase,run=run,path=path.as_posix(),sha256=b.sha(root/path),
                use_as_correction_fit=False,reason='Frozen final/historical benchmark, incompatible OOF roles; lineage evidence only',status='VERIFIED'))
    return streams,roles,provenance,sorted(set(str(x).replace('\\','/') for x in sources))


def resource_plan(root,cfg):
    import numpy as np
    root=Path(root);rows=sum(cfg['origins'].values())*60*7*18
    measured=sum((root/f'inputs/base/OOF_{y}/{base}.npy').stat().st_size for y in [2020,2021,2022,2023] for base in e.BASES)
    # 24 base-arm arrays +2 meteorological baselines float32; reference float64. ZIP
    # reserve uses uncompressed upper bound, not hoped-for compression savings.
    raw=rows*(26*4+8);metadata=1024**3;peak=2*(raw+metadata)+(cfg['resource']['checkpoint_reserve_gib']+cfg['resource']['disk_safety_gib'])*1024**3
    return dict(measured_input_forecast_bytes=measured,expected_prediction_and_reference_bytes=raw,
        metadata_bootstrap_CSV_reserve_bytes=metadata,minimum_free_disk_after_install_and_materialization_bytes=int(peak),
        minimum_free_disk_gib=peak/1024**3,available_RAM_required_gib=cfg['resource']['minimum_available_ram_gib'],
        threads=cfg['resource']['threads'],max_M3_fits=28,max_M3_boosting_rounds=4480,
        peak_RAM='PROPOSED budget, not measured Kaggle peak; mmap + origin chunks, one180k-row target head at a time',
        estimate_scope='Output/checkpoint-or-export worst-case ZIP reserve plus safety; includes measured source NPY sizes, not whole211Mrow frame')


def verify_input(root,exact=False):
    import numpy as np
    import pandas as pd
    root=Path(root);manifest=b.read(root/'dataset_upload_manifest.json')
    if manifest['phase']!='5B' or manifest['handoff_version']!=2 or manifest['experiment_id']!=EXPERIMENT:raise ValueError('Wrong Phase5B handoff')
    if exact:b.check_files(root,manifest['files'],'dataset_upload_manifest.json')
    else:
        for name,item in manifest['files'].items():
            path=root/b.safe_name(name)
            if path.is_symlink() or path.stat().st_size!=item['bytes'] or b.sha(path)!=item['sha256']:raise ValueError('Input checksum: '+name)
    cfg=b.read(root/FOLDER/'config.json');receipt=b.read(root/'inputs/evidence/acceptance_receipt.json')
    if receipt['status']!='GO_RESEARCH_OOF_ACCEPTED' or receipt['verified_rows']!=211831200 or receipt['cleanup']!='PASS':raise ValueError('Acceptance evidence invalid')
    data=e.Data(root,cfg)
    try:
        for role,h in data.roles.items():data.check_windows(h)
        support=e.support(data.roles['fit'],cfg['m2']['minimum_origins'],cfg['m2']['minimum_origin_days'])
        if len(support[support.level=='leaf'])!=64:raise ValueError('M2 group support scope')
        schema=b.read(root/'inputs/canonical/schema.json')
        if schema['channels']!=e.CHANNELS or schema['units']!=e.UNITS or schema['timestep_hours']!=6:raise ValueError('Canonical schema')
        for role,h in data.roles.items():
            for base in e.BASES:
                # Every origin/lead/grid/channel checked via immutable numeric stream.
                a=data.base(base,h)
                if a.shape!=(len(h),60,7,18):raise ValueError('Base cohort missing')
        return dict(status='VERIFIED',roles={k:dict(origins=len(h),days=len(set(h//24)),sha256=e.fingerprint(h)) for k,h in data.roles.items()},
            m2_leaf_groups=64,m2_min_origins=int(support[support.level=='leaf'].distinct_origins.min()),
            m2_min_days=int(support[support.level=='leaf'].origin_days.min()),training_executed=False)
    finally:data.close()


def verify_archive(folder):
    folder=Path(folder);info=b.read(folder/'input_checksum.json');path=folder/'weather_ai_phase5b_input.zip'
    if b.sha(path)!=info['sha256'] or path.stat().st_size!=info['bytes']:raise ValueError('Input ZIP checksum')
    with zipfile.ZipFile(path) as z:
        m=json.loads(z.read('dataset_upload_manifest.json'));names=set(m['files'])|{'dataset_upload_manifest.json'}
        if set(z.namelist())!=names or len(z.namelist())!=len(names):raise ValueError('Input ZIP missing/duplicate entries')
        for name,item in m['files'].items():
            b.safe_name(name);h=hashlib.sha256();n=0
            with z.open(name) as f:
                for block in iter(lambda:f.read(4*1024**2),b''):h.update(block);n+=len(block)
            if h.hexdigest()!=item['sha256'] or n!=item['bytes']:raise ValueError('Input ZIP file mismatch')
    return dict(status='VERIFIED',bytes=info['bytes'],sha256=info['sha256'],files=len(m['files']))


def prepare(root=ROOT):
    import numpy as np
    import pandas as pd
    from training.weather_ai_correction import evaluation as ev
    root=Path(root);dest=root/UPLOAD;report=root/PREPARATION
    if dest.exists() or report.exists():raise FileExistsError('Immutable handoff exists; new revision required')
    report.mkdir(parents=True);b.write(report/'RUN_INCOMPLETE.json',dict(status='PREPARATION_INCOMPLETE'))
    before=protected(root)
    try:
        streams,roles,provenance,sources=evidence(root);cfg=b.read(root/FOLDER/'config.json')
        payload=dest/'payload';payload.mkdir(parents=True)
        def copy(src,name):
            target=payload/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/src,target)
        for name in CODE+[str(FOLDER/n).replace('\\','/') for n in ['config.json','PROTOCOL.md','README_KAGGLE.md','requirements_kaggle.txt','weather_ai_phase5b.ipynb']]:copy(name,name)
        for name in sources:
            target='inputs/source_snapshots/'+name;copy(name,target)
        for name in ['acceptance_receipt.json','integrity_manifest.json','phase5b_training_gate.json','chronology_purge_verification.csv','scaler_evidence.csv','selection_evidence.csv']:
            copy(ACCEPTANCE/name,'inputs/evidence/'+name)
        copy(OOF/'experiment_manifest.json','inputs/evidence/original_oof_manifest.json')
        copy(OOF/'oof_prediction_manifest.csv','inputs/evidence/oof_prediction_manifest.csv')
        copy(OOF/'import_receipt.json','inputs/evidence/oof_import_receipt.json')
        copy(FOLDS,'inputs/fold_origin_indices.parquet')
        for year in [2020,2021,2022,2023]:
            for base in e.BASES:
                for suffix in ['.npy','.json']:copy(OOF/f'predictions/OOF_{year}/{base}{suffix}',f'inputs/base/OOF_{year}/{base}{suffix}')
        # Derived canonical PREFIX excludes final validation/test periods. Source
        # SHA and slice boundaries are saved; immutable source is never modified.
        hours=np.load(root/CANONICAL/'valid_hour.npy',allow_pickle=False);cut=int(roles['audit'].max()+360);n=int(np.searchsorted(hours,cut,side='right'))
        lineage=[]
        for name in ['valid_hour.npy','states.npy','qc.npy']:
            with e.mapped(root/CANONICAL/name) as a:e.save_array(payload/'inputs/canonical'/name,a[:n])
            lineage.append(dict(source=(CANONICAL/name).as_posix(),source_sha256=b.sha(root/CANONICAL/name),slice_start=0,slice_stop=n,
                output='inputs/canonical/'+name,output_sha256=b.sha(payload/'inputs/canonical'/name),cutoff_hour=cut,operation='exact prefix slice; no fitting/regridding/filling'))
        copy(CANONICAL/'schema.json','inputs/canonical/source_schema.json');copy(CANONICAL/'manifest.json','inputs/evidence/canonical_original_manifest.json')
        schema=b.read(root/CANONICAL/'schema.json');schema['shape'][0]=n
        schema.update(derived_version=EXPERIMENT+':canonical_prefix',source_schema_sha256=b.sha(root/CANONICAL/'schema.json'),
            normalization='NONE: native units, tree features; fit-only selection scales stored by Kaggle worker',
            splits=cfg['roles'],target_end=pd.to_datetime(cut*3600,unit='s',utc=True).isoformat(),
            lineage='inputs/canonical_lineage.csv plus source_schema.json and canonical_original_manifest.json; original raw lineage retained at source dataset',
            coverage='Canonical prefix retains original gaps/QC; required windows checked, no filling')
        schema.pop('segments',None);b.write(payload/'inputs/canonical/schema.json',schema)
        e.csv(payload/'inputs/canonical_lineage.csv',lineage);e.csv(payload/'inputs/stream_audit.csv',streams)
        e.csv(payload/'inputs/baseline_provenance.csv',provenance)
        e.csv(report/'source_evidence.csv',[dict(path=n,bytes=(root/n).stat().st_size,sha256=b.sha(root/n),status='VERIFIED') for n in sources])
        support=e.support(roles['fit']);e.csv(payload/'inputs/m2_fit_support.csv',support)
        meta=pd.concat([pd.DataFrame(dict(role=role,origin_hour=h,label_start_hour=h+6,label_end_hour=h+360)) for role,h in roles.items()],ignore_index=True)
        meta.to_parquet(payload/'inputs/meta_origin_roles.parquet',index=False)
        e.csv(payload/'inputs/chronological_roles.csv',[dict(role=role,origins=len(h),origin_days=len(set(h//24)),min_origin_hour=int(h.min()),max_origin_hour=int(h.max()),
            min_label_hour=int(h.min()+6),max_label_hour=int(h.max()+360),origin_sha256=e.fingerprint(h),status='VERIFIED') for role,h in roles.items()])
        cohort=[]
        for role,h in roles.items():
            for base in e.BASES:
                for arm in e.ARMS:cohort.append(dict(role=role,base=base,arm=arm,origins=len(h),origin_days=len(set(h//24)),
                    target_values=len(h)*7560,origin_sha256=e.fingerprint(h),expected_actual='EXPECTED; not generated',status='PROPOSED'))
        e.csv(payload/'inputs/expected_cohort_registry.csv',cohort)
        plan=resource_plan(payload,cfg);b.write(payload/'inputs/resource_plan.json',plan)
        b.write(payload/'inputs/protected_state.json',before)
        m=dict(phase='5B',handoff_version=2,experiment_id=EXPERIMENT,status='PREPARED_FOR_KAGGLE',
            accepted_oof_run=cfg['accepted_oof_run'],acceptance_receipt_sha256=b.sha(root/ACCEPTANCE/'acceptance_receipt.json'),
            original_oof_manifest_sha256=b.sha(root/OOF/'experiment_manifest.json'),files=b.files(payload))
        b.write(payload/'dataset_upload_manifest.json',m)
        checked=verify_input(payload,exact=True)
        archive=b.archive(payload,dest/'weather_ai_phase5b_input.zip');b.write(dest/'input_checksum.json',archive)
        verify_archive(dest)
        for name in ['stream_audit.csv','m2_fit_support.csv','expected_cohort_registry.csv','baseline_provenance.csv','resource_plan.json','chronological_roles.csv']:
            shutil.copyfile(payload/'inputs'/name,report/name)
        b.write(report/'input_validation.json',checked);b.write(report/'package_manifest.json',dict(archive=archive,input_manifest_sha256=b.sha(payload/'dataset_upload_manifest.json'),
            notebook=dict(path=(FOLDER/'weather_ai_phase5b.ipynb').as_posix(),bytes=(root/FOLDER/'weather_ai_phase5b.ipynb').stat().st_size,sha256=b.sha(root/FOLDER/'weather_ai_phase5b.ipynb'))))
        b.write(report/'config.json',cfg);b.write(report/'environment.json',dict(at=b.stamp(),python=sys.version,OS=platform.platform(),command=sys.argv,
            packages={x:importlib.metadata.version(x) for x in ['numpy','pandas','pyarrow','lightgbm','pytest']},seed=cfg['seed'],scope='Preparation environment, not Kaggle scientific environment'))
        test=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase5b.py','-q','-p','no:cacheprovider'],cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (report/'tests.log').write_text(test.stdout+test.stderr,encoding='utf-8')
        if test.returncode:raise RuntimeError('Preparation regression tests failed; '+test.stdout[-4000:])
        b.write(report/'test_receipt.json',dict(exit_code=test.returncode,command=test.args,code_sha256={n:b.sha(root/n) for n in CODE}))
        shutil.copytree(payload/'kaggle',report/'sources/code_snapshot/kaggle');shutil.copytree(payload/'training',report/'sources/code_snapshot/training');shutil.copytree(payload/'tests',report/'sources/code_snapshot/tests')
        shutil.copyfile(payload/'dataset_upload_manifest.json',report/'sources/input_manifest.json');shutil.copyfile(root/FOLDER/'PROTOCOL.md',report/'methods_report.md')
        ev.dictionary(report)
        e.csv(report/'processing_metrics.csv',[dict(metric='accepted_OOF_rows',value=211831200,unit='correlated prediction rows',status='VERIFIED'),
            dict(metric='unique_origins',value=5604,unit='origins',status='VERIFIED'),dict(metric='streams',value=20,unit='fold/model partitions',status='VERIFIED'),
            dict(metric='correction_input_stream_rows',value=sum(r['rows'] for r in streams if r['correction_input']),unit='B2+TCNmean rows; no seed inflation',status='VERIFIED'),
            dict(metric='M2_min_distinct_origins',value=checked['m2_min_origins'],unit='origins',status='VERIFIED'),dict(metric='M2_min_origin_days',value=checked['m2_min_days'],unit='days',status='VERIFIED')])
        e.csv(report/'model_comparison.csv',[dict(model=arm,MAE=None,RMSE=None,Bias=None,status='NOT_AVAILABLE',reason='Prepared only; no correction fitting/evaluation locally') for arm in e.ARMS])
        e.csv(report/'configuration_comparison.csv',[dict(candidate=o,**cfg['m3']['params'],status='PROPOSED',fit_cap_per_target_base=1) for o in cfg['m3']['objectives']])
        e.csv(report/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in cfg['external_comparators'].items()]+[
            dict(item='Final-model transfer',status='NOT_AVAILABLE',reason='No2024/final prediction payload; OOF replicas differ; diagnostics and prospective confirmation separate'),
            dict(item='Kaggle runtime/peak/correction gains',status='NOT_AVAILABLE',reason='No Kaggle scientific run yet; measured input sizes only')])
        e.csv(report/'roadmap.csv',roadmap(),columns=['phase','content','status'])
        (report/'roadmap.md').write_text('# Full Weather AI roadmap\n\n|Phase|Content|Status|\n|---|---|---|\n'+''.join('|'+ '|'.join(r)+'|\n' for r in roadmap())+'\nMOSV14/RAG unchanged; CDS paused; no soil.\n',encoding='utf-8')
        (report/'figures').mkdir();(report/'figures/README.md').write_text('NOT_AVAILABLE: scientific PNG generated on Kaggle only. No local rendering or fabricated results.\n',encoding='utf-8')
        e.csv(report/'figure_index.csv',[dict(family=x,status='PROPOSED',dpi=300,reason='Kaggle renderer implemented, not executed') for x in ['7target_lead_MAE_RMSE','4rain_event_panels','2base_learning_curves']])
        (report/'results_report.md').write_text('# Phase5B — preparation evidence\n\n**PREPARED_FOR_KAGGLE**; no correction fit/evaluation/bootstrap/render locally.\n\n'
            '**VERIFIED:** accepted211,831,200rows/20streams/5,604origins;20current file hashes/footer/NPY checks and inherited strict identity receipt. '
            'B2+TCNmean only84,732,480target-values;3seed copies excluded from correction samples. '
            'Fit2804/selection1400/audit1400origins; M2 minimum604origins/151days; whole-window/QC/finite/unit/schema checks pass.\n\n'
            '**PROPOSED:** M0/M1/M2/M3/M4 and paired baselines on exact support; fixed28M3fits,4480rounds cap, no scope reduction on observed gains. '
            'Resource estimate uses measured input NPY sizes, not measured Kaggle peak.\n\n'
            '**GO** Kaggle execution only after notebook preflight/smoke; **NO-GO** operation/promotion. Correction success and actual runtime NOT_AVAILABLE. '
            '2023retrospective; transfer to frozen final models MAJOR/NOT_AVAILABLE.\n',encoding='utf-8')
        b.write(report/'execution_gate.json',dict(preparation='PREPARED_FOR_KAGGLE',Kaggle_execution='GO_CONDITIONAL_ON_RUNTIME_PREFLIGHT_AND_SMOKE',
            training_executed=False,conditions=['Exact input hashes, >=8GiB RAM, dynamic disk reserve, tests and smoke PASS','No2023 fitting/selection; selection lock before audit','All scientific arms required; no automatic promotion'],operational='NO_GO'))
        if protected(root)!=before:raise ValueError('Protected state changed')
        (report/'RUN_INCOMPLETE.json').unlink()
        b.write(report/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',files=b.files(report,exclude=('experiment_manifest.json',))))
        return b.read(report/'package_manifest.json')
    except BaseException:
        b.write(report/'failed_run.json',dict(status='FAILED_PREPARATION',at=b.stamp(),traceback=traceback.format_exc()));raise


class Paused(RuntimeError):pass


def job_budget(out,cfg,count,max_new):
    if max_new is not None and (max_new<1 or count>=max_new):raise Paused('Session fit cap; keep full registered scope')
    if time.time()>=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+cfg['resource']['maximum_session_hours']*3600)):raise Paused('Session time cap reached')
    if shutil.disk_usage(out).free<cfg['resource']['checkpoint_reserve_gib']*1024**3:raise Paused('Disk checkpoint reserve reached')


def commit_stage(out,stage,paths):
    e.write(Path(out)/f'stages/{stage}.json',dict(status='COMMITTED',stage=stage,files={str(Path(x).relative_to(out)).replace('\\','/'):dict(sha256=b.sha(x),bytes=Path(x).stat().st_size) for x in paths}))


def stage_done(out,stage):
    path=Path(out)/f'stages/{stage}.json'
    if not path.exists():return False
    meta=e.read(path)
    for name,item in meta['files'].items():
        f=Path(out)/b.safe_name(name)
        if not f.exists() or b.sha(f)!=item['sha256'] or f.stat().st_size!=item['bytes']:raise ValueError('Committed stage artifact changed: '+name)
    return True


def resource_requirement(plan,cfg,committed_bytes):
    total=plan['expected_prediction_and_reference_bytes']+plan['metadata_bootstrap_CSV_reserve_bytes']
    remaining=max(0,total-int(committed_bytes))
    # Existing outputs need no second prediction copy; reserve the full output
    # ZIP plus remaining computation and checkpoint/safety space on every resume.
    return int(remaining+total+(cfg['resource']['checkpoint_reserve_gib']+cfg['resource']['disk_safety_gib'])*1024**3)


def live_resource_guard(root,out,cfg):
    import psutil
    plan=resource_plan(root,cfg);existing=sum(f.stat().st_size for f in Path(out).rglob('*') if f.is_file() and not f.name.endswith('.partial'))
    required=resource_requirement(plan,cfg,existing);ram=psutil.virtual_memory().available;disk=shutil.disk_usage(root).free
    observation=dict(at=b.stamp(),available_RAM_bytes=ram,free_disk_bytes=disk,required_disk_bytes=required,existing_output_bytes=existing)
    print(f'Current RAM {ram/1024**3:.2f}GiB; disk {disk/1024**3:.2f}GiB; remaining+export reserve {required/1024**3:.2f}GiB',flush=True)
    # Outside immutable stage receipts; historical preflight is preserved.
    with (Path(out)/'session_resource_checks.jsonl').open('a',encoding='utf-8') as log:log.write(json.dumps(observation)+'\n')
    if ram<cfg['resource']['minimum_available_ram_gib']*1024**3 or disk<required:raise RuntimeError('Current-session resource preflight failed; previous receipt cannot bypass this guard')
    return observation


def checkpoint(root,out):
    """Save all committed artifacts, omit partial writes, never call them results."""
    root=Path(root);out=Path(out);info=b.files(out);info={n:m for n,m in info.items() if not n.endswith('.partial') and n!='checkpoint_manifest.json'}
    b.write(out/'checkpoint_manifest.json',dict(status='PARTIAL_CHECKPOINT',run_id=out.name,input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'),files=info))
    path=Path('/kaggle/working')/(out.name+'_checkpoint_'+str(time.time_ns())+'.zip')
    if shutil.disk_usage(path.parent).free<sum(x['bytes'] for x in info.values())+1024**3:raise RuntimeError('Not enough disk for safe checkpoint ZIP; retain workspace/Save Version outputs')
    with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for name in [*info,'checkpoint_manifest.json']:z.write(out/name,name)
    b.write(path.with_suffix('.json'),dict(bytes=path.stat().st_size,sha256=b.sha(path),run_id=out.name,status='PARTIAL_CHECKPOINT'))
    print('PAUSED; download checkpoint:',path,flush=True)


def restore(root,out,archive):
    out=Path(out);archive=Path(archive)
    if out.exists():raise FileExistsError('Checkpoint restore requires absent run directory')
    if not archive.resolve().is_relative_to(Path('/kaggle/input')):raise ValueError('Checkpoint must be attached input')
    with tempfile.TemporaryDirectory(dir=Path(root),prefix='restore_') as temp:
        temp=Path(temp);b.extract_safe(archive,temp);meta=b.read(temp/'checkpoint_manifest.json')
        b.check_files(temp,meta['files'],'checkpoint_manifest.json')
        if meta['input_manifest_sha256']!=b.sha(Path(root)/'dataset_upload_manifest.json') or meta['run_id']!=out.name:raise ValueError('Checkpoint input/run mismatch')
        out.parent.mkdir(exist_ok=True);shutil.copytree(temp,out)


def fixtures(data,out,cfg):
    e.require_kaggle(data.root);out=Path(out);h=data.roles['selection'][:1]
    for base in e.BASES:
        arrays={arm:np.load(out/f'predictions/selection/{base}__{arm}.npy',mmap_mode='r',allow_pickle=False) for arm in e.ARMS}
        try:np.savez_compressed(out/f'fixtures_{base}.npz',origin_hour=h,**{arm:a[:1] for arm,a in arrays.items()})
        finally:
            for a in arrays.values():a._mmap.close()


def export_result(out):
    """Retry export of a sealed run without fitting or overwriting results."""
    target=Path('/kaggle/working/weather_ai_phase5b_results.zip');side=target.with_name('weather_ai_phase5b_results_checksum.json')
    if target.exists():
        with zipfile.ZipFile(target) as z:
            if z.testzip() is not None or hashlib.sha256(z.read('experiment_manifest.json')).hexdigest()!=b.sha(Path(out)/'experiment_manifest.json'):
                raise ValueError('Existing export differs/corrupt; preserve it and use a fresh output session, not a new scientific run')
    else:
        temporary=target.with_name(target.name+'.'+str(time.time_ns())+'.partial')
        b.archive(out,temporary);temporary.replace(target)
    info=dict(path=str(target),bytes=target.stat().st_size,sha256=b.sha(target));b.write(side,info);print(json.dumps(info),flush=True)


def worker(root,run,stage,max_new=None,checkpoint_path=None):
    import numpy as np
    import pandas as pd
    import psutil
    from training.weather_ai_correction import evaluation as ev
    root=Path(root);e.require_kaggle(root);cfg=b.read(root/FOLDER/'config.json');out=output(root,run)
    os.environ.setdefault('WEATHER_AI_SESSION_DEADLINE',str(time.time()+cfg['resource']['maximum_session_hours']*3600))
    if checkpoint_path and not out.exists():restore(root,out,checkpoint_path)
    out.mkdir(parents=True,exist_ok=True)
    identity=dict(run_id=run,experiment_id=EXPERIMENT,input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'))
    if (out/'run_identity.json').exists() and b.read(out/'run_identity.json')!=identity:raise ValueError('Run belongs to different input')
    b.write(out/'run_identity.json',identity)
    if (out/'experiment_manifest.json').exists():
        b.check_files(out,b.read(out/'experiment_manifest.json')['files'],'experiment_manifest.json')
        if stage=='package':export_result(out)
        print('Already sealed; preserved completed result. No rerun.',flush=True);return
    try:live_resource_guard(root,out,cfg)
    except BaseException:
        b.write(out/'RUN_INCOMPLETE.json',dict(status='RESOURCE_PREFLIGHT_FAILED',stage=stage))
        b.write(out/'failures'/f'{time.time_ns()}.json',dict(stage=stage,at=b.stamp(),reason=traceback.format_exc(),scope='Current session resource guard before committed-stage skip'))
        raise
    if stage_done(out,stage):print('Committed stage verified; skipping:',stage,flush=True);return
    at=STAGES.index(stage)
    if at and not stage_done(out,STAGES[at-1]):raise ValueError('Run preceding stage first: '+STAGES[at-1])
    b.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',stage=stage));stop=threading.Event()
    def monitor():
        with (out/'resource_samples.jsonl').open('a',encoding='utf-8') as log:
            while not stop.is_set():
                log.write(json.dumps(dict(at=b.stamp(),stage=stage,rss_bytes=psutil.Process().memory_info().rss,available_RAM=psutil.virtual_memory().available,disk_free=shutil.disk_usage(root).free))+'\n');log.flush();stop.wait(10)
    thread=threading.Thread(target=monitor,daemon=True);thread.start();data=None
    try:
        if stage=='preflight':
            checked=verify_input(root);plan=resource_plan(root,cfg);ram=psutil.virtual_memory().available;disk=shutil.disk_usage(root).free
            print(f'Available RAM {ram/1024**3:.2f}GiB; disk {disk/1024**3:.2f}GiB; required disk {plan["minimum_free_disk_gib"]:.2f}GiB',flush=True)
            b.write(out/'resource_preflight.json',dict(**plan,measured_RAM_bytes=ram,measured_free_disk_bytes=disk,at=b.stamp()))
            if ram<cfg['resource']['minimum_available_ram_gib']*1024**3 or disk<plan['minimum_free_disk_after_install_and_materialization_bytes']:raise RuntimeError('Resource preflight failed; printed measured values, no threshold bypass')
            test=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase5b.py','-q','-p','no:cacheprovider'],cwd=root,capture_output=True,text=True)
            (out/'kaggle_tests.log').write_text(test.stdout+test.stderr,encoding='utf-8')
            if test.returncode:raise RuntimeError('Kaggle software tests failed: '+test.stdout[-6000:])
            b.write(out/'input_validation.json',checked);b.write(out/'config.json',cfg)
            b.write(out/'environment.json',dict(at=b.stamp(),python=sys.version,OS=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','lightgbm','matplotlib','psutil']},seed=cfg['seed'],device='CPU',threads=4))
            shutil.copyfile(root/FOLDER/'PROTOCOL.md',out/'methods_report.md')
            commit_stage(out,stage,[out/'resource_preflight.json',out/'input_validation.json',out/'config.json',out/'environment.json',out/'kaggle_tests.log',out/'methods_report.md'])
        else:
            data=e.Data(root,cfg)
            if stage=='smoke':e.smoke(data,out,cfg);commit_stage(out,stage,[out/'smoke.json'])
            elif stage=='simple':
                for base in e.BASES:
                    path=out/f'models/{base}/simple.json'
                    if not path.exists():e.fit_simple(data,out,cfg,base)
                if not (out/'models/climatology/support.csv').exists():e.fit_climatology(data,out,cfg)
                for role in ['fit','selection']:e.generate(data,out,cfg,role,['M0','M1_mean','M1_median','M2'])
                ev.development_scores(data,out,cfg,['M0','M1_mean','M1_median','M2'],'simple')
                paths=[x for sub in ['models','predictions'] for x in (out/sub).rglob('*') if x.is_file()]
                commit_stage(out,stage,paths)
            elif stage=='m3':
                sample=out/'sampling';sample.mkdir(exist_ok=True)
                fit=e.cases(data.roles['fit'],cfg['m3']['train_rows'],cfg['seed']);tune=e.cases(data.roles['selection'],cfg['m3']['selection_rows'],cfg['seed']+1)
                fit.to_parquet(sample/'fit.parquet',index=False);tune.to_parquet(sample/'selection.parquet',index=False)
                count=0
                for base in e.BASES:
                    for objective in cfg['m3']['objectives']:
                        for target in e.CHANNELS:
                            path=out/f'models/{base}/M3_{objective[-2:]}/{target}/receipt.json'
                            if path.exists():
                                r=e.read(path)
                                if r['model_sha256']!=b.sha(path.parent/'model.txt') or r['learning_curve_sha256']!=b.sha(path.parent/'learning_curve.csv') or r['fit_sample_hash']!=e.fingerprint(fit.case_id) or r['selection_sample_hash']!=e.fingerprint(tune.case_id):raise ValueError('Resumed fit checksum/identity')
                                continue
                            job_budget(out,cfg,count,max_new);print('M3',base,objective,target,flush=True)
                            e.train_head(data,out,cfg,base,objective,target,fit,tune);count+=1
                for role in ['fit','selection']:e.generate(data,out,cfg,role,['M3_l1','M3_l2'])
                ev.development_scores(data,out,cfg,['M3_l1','M3_l2'],'m3')
                commit_stage(out,stage,[x for sub in ['models','sampling','predictions'] for x in (out/sub).rglob('*') if x.is_file()])
            elif stage=='project_audit':
                for role in ['fit','selection']:e.generate(data,out,cfg,role,['M4_'+x for x in e.RAW_ARMS])
                if not (out/'selection_lock.json').exists():ev.lock_selection(data,out,cfg)
                if e.read(out/'selection_lock.json')['audit_used']:raise ValueError('Audit leaked into selection')
                e.generate(data,out,cfg,'audit',e.ARMS)
                fixtures(data,out,cfg)
                commit_stage(out,stage,[out/'selection_lock.json',out/'selection_trials.csv',out/'models/selection_scales.json']+
                    [x for x in (out/'predictions').rglob('*.npy')]+[out/f'fixtures_{base}.npz' for base in e.BASES])
            elif stage=='report':
                ev.evaluate(data,out,cfg);commit_stage(out,stage,[out/'reproduction.json',out/'figure_index.csv'])
            elif stage=='package':
                if not e.read(out/'reproduction.json')['tables_equal']:raise ValueError('Reproduction not accepted')
                registry=[]
                for role,h in data.roles.items():
                    for base in e.BASES:
                        for arm in e.ARMS:registry.append(dict(role=role,base=base,arm=arm,origin_hash=e.fingerprint(h),origins=len(h),rows=len(h)*7560,
                            prediction=f'predictions/{role}/{base}__{arm}.npy',reference=f'predictions/{role}/reference.npy',interval='instant c0..3;6h(c4..6)',units=json.dumps(e.UNITS)))
                e.csv(out/'prediction_registry.csv',registry)
                e.csv(out/'trial_registry.csv',[dict(**e.read(x),path=x.parent.relative_to(out).as_posix()) for x in (out/'models').glob('*/M3_*/*/receipt.json')])
                e.csv(out/'failed_trials.csv',[e.read(x) for x in (out/'failures').glob('*.json')],columns=None if (out/'failures').exists() else ['stage','at','reason'])
                e.csv(out/'roadmap.csv',roadmap(),columns=['phase','content','status'])
                b.write(out/'prediction_schema.json',dict(dimensions=['origin','lead','channel','grid'],dtype='float32',channels=e.CHANNELS,units=e.UNITS,
                    latitudes=e.LAT.tolist(),longitudes=e.LON.tolist(),lead_hours=list(range(6,361,6)),valid_time='origin_hour+lead_hours',
                    interval_start='valid_time for c0..3; valid_time-6h for c4..6',interval_end='valid_time',reference_dtype='float64 exact canonical',valid_mask='All mandatory values valid, checked finite/QC; any failure aborts',
                    experiment=EXPERIMENT,dataset=b.DATASET,input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'),model_version='base family + correction arm + run id',
                    scope='Perfect-initial-condition finalERA5 retrospective; actual_available_at NOT_AVAILABLE; point outputs only'))
                (out/'sources/code_snapshot').mkdir(parents=True,exist_ok=True)
                for name in CODE:
                    dst=out/'sources/code_snapshot'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,dst)
                shutil.copyfile(root/'dataset_upload_manifest.json',out/'sources/input_manifest.json');shutil.copytree(root/'inputs/evidence',out/'sources/accepted_evidence',dirs_exist_ok=True)
                b.write(out/'completion.json',dict(status='PHASE5B_COMPLETED_OFFLINE',run_id=run,experiment_id=EXPERIMENT,training_fits=28,audit='locked retrospective2023',operational=False))
                (out/'RUN_INCOMPLETE.json').unlink()
                stop.set();thread.join();data.close();data=None
                b.write(out/'experiment_manifest.json',dict(status='PHASE5B_COMPLETED_OFFLINE',run_id=run,experiment_id=EXPERIMENT,dataset=b.DATASET,
                    input_manifest_sha256=b.sha(root/'dataset_upload_manifest.json'),files=b.files(out,exclude=('experiment_manifest.json',))))
                export_result(out)
    except (Paused,e.Pause):
        stop.set();thread.join()
        if data:data.close();data=None
        checkpoint(root,out);raise
    except BaseException:
        failure=(root/'export_failures'/f'{run}_{time.time_ns()}.json') if (out/'experiment_manifest.json').exists() else out/'failures'/f'{time.time_ns()}.json'
        b.write(failure,dict(stage=stage,at=b.stamp(),reason=traceback.format_exc(),scope='Recorded execution failure; sealed artifacts never modified; not proof of all historical attempts'));raise
    finally:
        stop.set();thread.join()
        if data:data.close()


def validate_result(root,out):
    """Trusted local integrity/identity checks + tiny saved-weight inference only."""
    import numpy as np
    import pandas as pd
    from PIL import Image
    root=Path(root);out=Path(out);m=b.read(out/'experiment_manifest.json')
    if m['status']!='PHASE5B_COMPLETED_OFFLINE' or m['experiment_id']!=EXPERIMENT or (out/'RUN_INCOMPLETE.json').exists():raise ValueError('Incomplete result')
    b.check_files(out,m['files'],'experiment_manifest.json');source=root/UPLOAD/'payload';verify_archive(root/UPLOAD)
    if m['input_manifest_sha256']!=b.sha(source/'dataset_upload_manifest.json') or b.sha(out/'sources/input_manifest.json')!=m['input_manifest_sha256']:raise ValueError('Wrong sealed input')
    for name in CODE:
        if b.sha(out/'sources/code_snapshot'/name)!=b.sha(source/name) or b.sha(root/name)!=b.sha(source/name):raise ValueError('Untrusted result/current code revision')
    cfg=b.read(source/FOLDER/'config.json')
    if b.read(out/'config.json')!=cfg:raise ValueError('Changed config')
    lock=b.read(out/'selection_lock.json')
    if lock['audit_used'] or lock['status']!='LOCKED_BEFORE_AUDIT':raise ValueError('Selection lock invalid')
    rep=b.read(out/'reproduction.json')
    if rep['status']!='VERIFIED' or not all(rep[k] for k in ['tables_equal','png_equal','bootstrap_arrays_equal']):raise ValueError('Reproduction missing')
    text=(out/'kaggle_tests.log').read_text(encoding='utf-8')
    if 'passed' not in text or 'failed' in text.lower():raise ValueError('Kaggle tests failed')
    data=e.Data(source,cfg);count=0
    try:
        for role,h in data.roles.items():
            folder=out/'predictions'/role
            if not np.array_equal(np.load(folder/'origin_hour.npy',allow_pickle=False),h):raise ValueError('Result origin identity')
            with e.mapped(folder/'reference.npy') as ref:
                for j in range(0,len(h),16):
                    if not np.array_equal(ref[j:j+16],data.labels(h[j:j+16],role)):raise ValueError('Result reference')
            for comparator in ['DailyPersistence','Climatology']:
                with e.mapped(folder/(comparator+'.npy')) as values:
                    if values.shape!=(len(h),60,7,18) or not np.isfinite(values).all():raise ValueError('Meteorological baseline shape/finite')
                    for j in range(0,len(h),16):
                        if not np.array_equal(values[j:j+16],e.baseline(data,out,h[j:j+16],comparator)):raise ValueError('Baseline reference/application')
            for base in e.BASES:
                for arm in e.ARMS:
                    with e.mapped(folder/f'{base}__{arm}.npy') as a:
                        if a.shape!=(len(h),60,7,18) or a.dtype!=np.dtype('float32') or not np.isfinite(a).all():raise ValueError('Prediction shape/type/finite')
                        if arm=='M0':
                            for j in range(0,len(h),16):
                                if not np.array_equal(a[j:j+16],data.base(base,h[j:j+16])):raise ValueError('Frozen M0 changed')
                        if arm.startswith('M4_'):
                            with e.mapped(folder/f'{base}__{arm[3:]}.npy') as parent:
                                for j in range(0,len(h),16):
                                    if not np.array_equal(a[j:j+16],e.project(parent[j:j+16])):raise ValueError('Projection changed noncontract fields')
                        count+=int(a.size)
        scale=np.asarray(b.read(out/'models/selection_scales.json')['scale'])
        fixture_values=0;maxdiff=0.
        h=data.roles['selection'][:1]
        for base in e.BASES:
            model=b.read(out/f'models/{base}/simple.json')
            if model['fit_origin_hash']!=e.fingerprint(data.roles['fit']) or model['fit_max_label_hour']>=data.roles['selection'].min():raise ValueError('Simple fit chronology')
            values=data.base(base,h)
            with np.load(out/f'fixtures_{base}.npz',allow_pickle=False) as fixture:
                for arm in e.ARMS:
                    parent=arm.removeprefix('M4_')
                    pred=e.predict_m3(data,out,cfg,base,h,parent,values) if parent.startswith('M3') else e.apply_simple(values,model,h,parent)
                    if arm.startswith('M4_'):pred=e.project(pred)
                    actual=fixture[arm];diff=np.max(np.abs(pred-actual)/scale[None,None,:,None]);maxdiff=max(maxdiff,float(diff))
                    if not np.allclose(pred/scale[None,None,:,None],actual/scale[None,None,:,None],atol=cfg['fixture']['normalized_atol'],rtol=cfg['fixture']['normalized_rtol']):raise ValueError('Saved correction fixture')
                    fixture_values+=actual.size
        for path in (out/'models').glob('*/M3_*/*/receipt.json'):
            r=b.read(path)
            if r['audit_access'] or r['fit_origin_hash']!=e.fingerprint(data.roles['fit']) or r['model_sha256']!=b.sha(path.parent/'model.txt') or r['features']!=e.names(cfg['history']) or r['learning_curve_sha256']!=b.sha(path.parent/'learning_curve.csv'):raise ValueError('ML fit lineage')
            if r['objective'] not in cfg['m3']['objectives'] or not 1<=r['best_iteration']<=cfg['m3']['max_rounds'] or r['fit_max_label_hour']!=int(data.roles['fit'].max()+360):raise ValueError('ML budget/chronology')
        if len(list((out/'models').glob('*/M3_*/*/receipt.json')))!=28:raise ValueError('Missing M3 registered arm')
        for role,budget,seed in [('fit',cfg['m3']['train_rows'],cfg['seed']),('selection',cfg['m3']['selection_rows'],cfg['seed']+1)]:
            actual=pd.read_parquet(out/f'sampling/{role}.parquet');expected=e.cases(data.roles[role],budget,seed)
            pd.testing.assert_frame_equal(actual,expected)
        cs=pd.read_csv(out/'models/climatology/support.csv')
        if len(cs)!=4*12*4 or not (cs.prefix_max_hour<cs.cutoff_hour).all():raise ValueError('Climatology prefix receipt')
        registry=pd.read_csv(out/'cohort_registry.csv')
        if len(registry)!=3*26 or registry.duplicated(['role','model']).any():raise ValueError('Metric cohort registry scope')
        for r in registry.itertuples():
            h=data.roles[r.role]
            if r.origins!=len(h) or r.origin_sha256!=e.fingerprint(h) or r.values!=len(h)*7560 or r.missing!=0 or r.excluded!=0:raise ValueError('Metric cohort counts')
    finally:data.close()
    figures=pd.read_csv(out/'figure_index.csv')
    if len(figures)!=13:raise ValueError('Missing scientific figures')
    for r in figures.itertuples():
        with Image.open(out/b.safe_name(r.path)) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299:raise ValueError('Figure quality')
        if b.sha(out/b.safe_name(r.source_csv))!=r.source_sha256:raise ValueError('Figure source mismatch')
    return dict(status='RESULTS_IMPORTED_AND_VERIFIED',prediction_values_verified=count,fixture_values=fixture_values,max_normalized_fixture_difference=maxdiff,
        full_local_metric_recomputation=False,operational=False)


def import_result(root,archive,sidecar,dry=False):
    root=Path(root);archive=Path(archive);info=b.read(sidecar)
    if b.sha(archive)!=info['sha256'] or archive.stat().st_size!=info['bytes']:raise ValueError('ZIP sidecar mismatch')
    before=protected(root);staging=root/'.runtime/weather_ai_kaggle/import_phase5b';staging.mkdir(exist_ok=True,parents=True);pending=None
    with tempfile.TemporaryDirectory(dir=staging,prefix='validate_') as temp:
        out=Path(temp);b.extract_safe(archive,out);result=validate_result(root,out)
        run=validate_id(b.read(out/'run_identity.json')['run_id']);target=root/'reports/weather_ai/phase5b'/run
        if not dry:
            if target.exists():raise FileExistsError('Imported run immutable')
            pending=staging/('commit_'+str(time.time_ns()));shutil.copytree(out,pending)
    if Path(temp).exists() or protected(root)!=before:raise ValueError('Cleanup/protection guard failed; no receipt issued')
    if not dry:
        b.write(pending/'import_receipt.json',dict(**result,cleanup='PASS',at=b.stamp(),archive_sha256=info['sha256'],archive_bytes=info['bytes']))
        target.parent.mkdir(parents=True,exist_ok=True);pending.replace(target)
    return dict(**result,path=str(target),dry_run=dry,cleanup='PASS')


def notebook(root=ROOT):
    cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.splitlines(keepends=True)))
    md('# Phase5B — AI bias/residual correction\n\nPREPARED_FOR_KAGGLE. CPU4threads; GPU not needed. Attach one Phase5B v2 Dataset; Run All. Fit2020–21 / selection2022 / locked retrospective2023. No production/CDS/soil.\n')
    code('''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess,time
INPUT_PATH=None
RUN_ID='phase5b_correction_v2_20261123_run01'
INSTALL_DEPENDENCIES=True
MAX_NEW_FITS=None # optional positive per-stage fit limit; pause never reduces scope
CHECKPOINT_PATH=None # attached checkpoint ZIP, same RUN_ID and input revision
WORKSPACE=Path('/kaggle/working/weather_ai_phase5b_workspace_v2')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'),'Run on Kaggle'
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase5b_input.zip'))
    if not choices:
        choices=[x.parent for x in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(x.read_text()).get('phase')=='5B']
    if len(choices)!=1:raise RuntimeError('Attach one Phase5B v2 Dataset or set INPUT_PATH. Found: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input'))
def input_bytes(name):
    if INPUT_PATH.is_dir():return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z:return z.read(name)
m=json.loads(input_bytes('dataset_upload_manifest.json'))
assert m['phase']=='5B' and m['handoff_version']==2,'Notebook requires Phase5B input v2'
assert hashlib.sha256(input_bytes('kaggle/weather_ai/phase5b/pipeline.py')).hexdigest()=='PIPE_HASH','Pipeline revision mismatch'
assert hashlib.sha256(input_bytes('kaggle/weather_ai/phase5b/config.json')).hexdigest()=='CONFIG_HASH','Config revision mismatch'
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='BOOT_HASH','Bootstrap mismatch'
path=Path('/kaggle/working/weather_ai_phase5b_bootstrap.py');path.write_bytes(module)
spec=importlib.util.spec_from_file_location('phase5b_bootstrap',path);bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
'''.replace('PIPE_HASH',b.sha(Path(root)/FOLDER/'pipeline.py')).replace('CONFIG_HASH',b.sha(Path(root)/FOLDER/'config.json')).replace('BOOT_HASH',b.sha(Path(root)/'kaggle/weather_ai/phase2/pipeline.py')))
    md('## Stage0 — isolated runtime / preflight\n\nInternet On for pinned binary packages. No Torch/CUDA installation. RAM≥8GiB; disk gate derived from measured input sizes. Do not bypass guards.')
    code('''RUNTIME=Path('/kaggle/working/weather_ai_phase5b_runtime_v2')
os.environ['PIP_NO_CACHE_DIR']='1';os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
WORKER_PYTHON=bootstrap.prepare_runtime(input_bytes('kaggle/weather_ai/phase5b/requirements_kaggle.txt').decode(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
bootstrap.materialize_input(INPUT_PATH,WORKSPACE,verify=False)
print('Isolated runtime:',WORKER_PYTHON)
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
def worker(stage):
    args=['worker','--root',str(WORKSPACE),'--run-id',RUN_ID,'--stage',stage]
    if MAX_NEW_FITS is not None:args+=['--max-new-fits',str(MAX_NEW_FITS)]
    if CHECKPOINT_PATH:args+=['--checkpoint',str(CHECKPOINT_PATH)]
    snippet='import sys,runpy;sys.path[:0]='+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+';sys.argv=["correction_worker"]+'+repr(args)+';runpy.run_module("weather_ai.phase5b.pipeline",run_name="__main__")'
    log=Path('/kaggle/working')/('phase5b_'+stage+'.log')
    with log.open('a') as stream:
        p=subprocess.Popen([str(WORKER_PYTHON),'-I','-u','-c',snippet],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in p.stdout:print(line,end='');stream.write(line);stream.flush()
        rc=p.wait()
    if rc==75:raise RuntimeError('PAUSED, not complete. Download printed checkpoint, resume same input/RUN_ID. See '+str(log))
    if rc:raise RuntimeError('Stage '+stage+' failed. Read printed traceback and '+str(log)+'. Keep artifacts; no success claimed.')
worker('preflight')
''')
    for stage,title in [('smoke','Stage1 — lightweight numerical smoke'),('simple','Stage2 — full M0/M1/M2 development'),('m3','Stage3 — both fixed-budget M3 candidates'),('project_audit','Stage4 — M4, lock2022 selection, evaluate2023'),('report','Stage5 — metrics/paired blocks/figures/reproduction'),('package','Export — immutable ZIP/checksum')]:
        md('## '+title);code(f"worker('{stage}')\n")
    md('Download exactly `weather_ai_phase5b_results.zip` and `weather_ai_phase5b_results_checksum.json` from `/kaggle/working`. Completed sealed stages are verified/skipped; never create a new RUN_ID merely to rerun export. New independent experiments require a new ID. No operational approval.')
    b.write(Path(root)/FOLDER/'weather_ai_phase5b.ipynb',dict(cells=cells,metadata=dict(kernelspec=dict(display_name='Python3',language='python',name='python3'),language_info=dict(name='python',version='3.13')),nbformat=4,nbformat_minor=5))


def main():
    cli=argparse.ArgumentParser(__doc__);cli.add_argument('command',choices=['notebook','prepare','verify-input','worker','import'])
    cli.add_argument('--root',type=Path,default=ROOT);cli.add_argument('--run-id',default=EXPERIMENT+'_run01');cli.add_argument('--stage',choices=STAGES)
    cli.add_argument('--max-new-fits',type=int);cli.add_argument('--checkpoint',type=Path);cli.add_argument('--archive',type=Path);cli.add_argument('--sidecar',type=Path);cli.add_argument('--dry-run',action='store_true')
    args=cli.parse_args()
    if args.command=='notebook':notebook(args.root);result={'status':'NOTEBOOK_PREPARED'}
    elif args.command=='prepare':result=prepare(args.root)
    elif args.command=='verify-input':result=verify_archive(args.root/UPLOAD)
    elif args.command=='worker':
        if args.stage is None:cli.error('--stage required')
        try:worker(args.root,validate_id(args.run_id),args.stage,args.max_new_fits,args.checkpoint)
        except (Paused,e.Pause) as exc:print(str(exc),flush=True);raise SystemExit(75)
        return
    else:
        if not args.archive or not args.sidecar:cli.error('--archive and --sidecar required')
        result=import_result(args.root,args.archive,args.sidecar,args.dry_run)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()

"""Pinned configured-MOS replay prerequisite, separate from independent AI.

NWP/Gold predictors belong only to the MOS comparator. No fitting, source
acquisition, production activation or historical-generation claim occurs here.
Whole real model replay is Kaggle-only; pure adapters use small software tests.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import os
import argparse
import shutil
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import datetime,timezone

import numpy as np
import pandas as pd
from pipelines.weather import surface_forecast as f

VERSION='configured_mos_replay_contract_v1'
BASE_FEATURES=('feature_10u','feature_10v','feature_2d','feature_2t','feature_gh_500hpa','feature_q_850hpa',
    'feature_sp','feature_ssr','feature_str','feature_t_850hpa','feature_tcc','feature_tcw','feature_tp','feature_u_850hpa','feature_v_850hpa')
KEYS=('run_time_utc','lead_time_hours','latitude','longitude')
SOURCE_COLUMNS=(*KEYS,'valid_time_utc','target','tigge_value',*BASE_FEATURES)


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(2**20),b''):h.update(block)
    return h.hexdigest()


def require_kaggle():
    if not Path('/kaggle/working').is_dir() or not os.environ.get('KAGGLE_KERNEL_RUN_TYPE'):
        raise RuntimeError('Full configured MOS replay only on Kaggle; no local model load')


def release_binding(directory,*,expected_manifest_sha256,adapter_path,expected_adapter_sha256,runtime_payload_only=False):
    """Read/hash only, before any pickle/model loader can be called."""
    directory=Path(directory).resolve();adapter=Path(adapter_path).resolve();manifest=directory/'release_manifest.json'
    if not f.valid_hash(expected_manifest_sha256) or sha(manifest)!=expected_manifest_sha256 or not f.valid_hash(expected_adapter_sha256) or sha(adapter)!=expected_adapter_sha256:
        raise ValueError('Pinned release/adapter hash mismatch')
    doc=json.loads(manifest.read_text(encoding='utf-8'))
    auxiliary={'smoke_training_rows.parquet','candidate_inference.py'};omitted=[];checked=[]
    for name,h in doc['files'].items():
        if not isinstance(name,str) or Path(name).name!=name or '\\' in name or ':' in name or name in {'.','..'} or not f.valid_hash(h):raise ValueError('Unsafe release member')
        if runtime_payload_only and name in auxiliary and not (directory/name).exists():omitted.append(name);continue
        if sha(directory/name)!=h:raise ValueError('Changed pinned release member: '+name)
        checked.append(name)
    if set(doc['files'])-auxiliary!=set(['candidate_spec.json','continuous_models.joblib','continuous_calibration.json',
        'rain_occurrence_model.joblib','rain_amount_model.joblib','rain_probability_calibrator.joblib','rain_amount_calibrator.joblib',
        'validation_event_route_selection.csv','validation_rain_amount_lead_blend.csv']):raise ValueError('Unexpected configured runtime payload')
    spec=json.loads((directory/'candidate_spec.json').read_text(encoding='utf-8'))
    if spec['sklearn_version']!=doc['runtime']['sklearn_version'] or set(spec['targets'])!=set(f.TARGETS):raise ValueError('Release target/runtime contract mismatch')
    return dict(release_id=doc['release_id'],manifest_sha256=expected_manifest_sha256,adapter_sha256=expected_adapter_sha256,
        packaged_adapter_sha256=doc['files'].get('candidate_inference.py'),adapter_matches_packaged_source=expected_adapter_sha256==doc['files'].get('candidate_inference.py'),
        sklearn_version=spec['sklearn_version'],base_features=len(spec['feature_columns']),occurrence_features=len(spec['occurrence_feature_columns']),
        runtime_payload_only=runtime_payload_only,checked_members=sorted(checked),omitted_nonruntime_members=sorted(omitted),
        binding='CURRENT_REPOSITORY_ADAPTER_AND_PINNED_CONFIGURED_WEIGHTS',
        historical_prediction_generation='NOT_AVAILABLE',deployed_production_code_identity='NOT_AVAILABLE',production_activation=False)


def load_corrector(directory,*,expected_manifest_sha256,expected_adapter_sha256):
    require_kaggle()
    from pipelines.weather import candidate_inference as c
    binding=release_binding(directory,expected_manifest_sha256=expected_manifest_sha256,
        adapter_path=c.__file__,expected_adapter_sha256=expected_adapter_sha256,runtime_payload_only=True)
    import sklearn
    if sklearn.__version__!=binding['sklearn_version']:raise RuntimeError('Exact release scikit-learn version required before model deserialization')
    # This is the already-pinned local release bundled by the operator, not an
    # arbitrary result/downloaded pickle. Native loader remains Kaggle-only.
    return c.CandidateWeatherCorrector(directory),binding


@dataclass(frozen=True)
class ReplayIssue:
    input_frame:pd.DataFrame
    original_keys:pd.DataFrame
    diagnostics:dict


def prepare_issue(frame,*,origin):
    """Build full native-predictor context, emit only original Gold case keys.

    A complete wide NWP predictor vector supplies all seven raw target values.
    Reconstructing their *inference rows* is not inventing observations/labels.
    Existing target raw values must equal that wide predictor exactly. This
    makes matchingT/Td and same-issue rain context independent of label support;
    final output support remains the original audited target cases. It is a NEW
    declared replay product, not a claim to reproduce old candidate tables.
    """
    issue=f.utc(origin)
    if issue.hour or issue.minute or issue.second or issue.microsecond:raise ValueError('Exact00Z comparator origin required')
    missing=set(SOURCE_COLUMNS)-set(frame.columns)
    if missing or frame.empty:raise ValueError('Missing native replay predictors/identities or empty issue')
    # Explicit whitelist before any feature derivation; labels/errors are never
    # forwarded to model code, even when present in the source Gold table.
    data=frame.loc[:,list(SOURCE_COLUMNS)].copy()
    for column in ['run_time_utc','valid_time_utc']:
        if not isinstance(data[column].dtype,pd.DatetimeTZDtype) and any(pd.Timestamp(v).tzinfo is None for v in data[column]):
            raise ValueError('Explicit timezone-aware native timestamps required')
    data['run_time_utc']=pd.to_datetime(data.run_time_utc,utc=True)
    data['valid_time_utc']=pd.to_datetime(data.valid_time_utc,utc=True)
    if not data.run_time_utc.eq(issue).all():raise ValueError('Mixed/future forecast issue in replay frame')
    lead=pd.to_numeric(data.lead_time_hours,errors='raise').to_numpy(float)
    if not np.isfinite(lead).all() or np.any(lead!=lead.astype(np.int64)) or not np.isin(lead,f.LEADS).all():raise ValueError('Exact6..360h leads required')
    if not data.valid_time_utc.eq(data.run_time_utc+pd.to_timedelta(lead,unit='h')).all():raise ValueError('Replay valid_time mismatch')
    if not data.latitude.isin(f.LATITUDE).all() or not data.longitude.isin(f.LONGITUDE).all():raise ValueError('Replay exact18grid; no rounding/regrid')
    if not data.target.isin(f.TARGETS).all():raise ValueError('Unexpected replay target')
    if data.duplicated([*KEYS,'target']).any():raise ValueError('Duplicate native target identity')
    if not np.isfinite(data[[*BASE_FEATURES,'tigge_value']].to_numpy(dtype=float)).all():raise ValueError('Missing/nonfinite native predictor values; no fill')
    for target in f.TARGETS:
        rows=data.loc[data.target.eq(target)]
        if not np.array_equal(rows.tigge_value.to_numpy(float),rows['feature_'+target].to_numpy(float)):
            raise ValueError('Native target/raw-feature unit/value identity mismatch: '+target)
    groups=data.groupby(list(KEYS),sort=False,dropna=False)
    if (groups[list(BASE_FEATURES)].nunique(dropna=False)>1).any().any():raise ValueError('Conflicting wide predictors across target rows')
    wide=data.drop_duplicates(list(KEYS)).sort_values(list(KEYS)).reset_index(drop=True)
    expanded=[]
    for target in f.TARGETS:
        rows=wide.drop(columns=['target','tigge_value']).copy();rows['target']=target;rows['tigge_value']=rows['feature_'+target];expanded.append(rows)
    inputs=pd.concat(expanded,ignore_index=True).loc[:,list(SOURCE_COLUMNS)]
    keys=data[[*KEYS,'target']].copy().reset_index(drop=True)
    return ReplayIssue(inputs,keys,dict(original_cases=len(data),known_predictor_states=len(wide),context_inference_rows=len(inputs),
        reconstructed_inference_rows=len(inputs)-len(data),missing_predictor_states=60*18-len(wide),
        feature_source='same-issue existing NWP predictors; MOS only',labels_as_inputs=False,observations_created=False,
        emitted_support='original Gold target case keys only',historical_prediction_equivalence='NOT_AVAILABLE'))


def replay_issue(issue:ReplayIssue,predictor):
    """Injected native predictor; small pure tests never load real weights."""
    result=predictor(issue.input_frame.copy())
    required={*KEYS,'target','corrected_value'}
    if not required<=set(result.columns) or result.duplicated([*KEYS,'target']).any():raise ValueError('Native output identity/columns mismatch')
    # Require exactly all input identities, not merely the original subset.
    expected=pd.MultiIndex.from_frame(issue.input_frame[[*KEYS,'target']]);actual=pd.MultiIndex.from_frame(result[[*KEYS,'target']])
    if len(expected)!=len(actual) or len(expected.difference(actual)) or len(actual.difference(expected)):raise ValueError('Native predictor changed replay context support')
    if not np.isfinite(result.corrected_value.to_numpy(float)).all():raise ValueError('Nonfinite replay output')
    selected=issue.original_keys.merge(result[[*KEYS,'target','corrected_value']],on=[*KEYS,'target'],how='left',validate='one_to_one')
    if not np.isfinite(selected.corrected_value.to_numpy(float)).all():raise ValueError('Missing original replay outputs')
    return selected


def verify_input(root,expected_sha256):
    from pipelines.weather.surface_artifacts import safe_name
    root=Path(root).resolve();path=root/'mos_input_manifest.json'
    if not f.valid_hash(expected_sha256) or sha(path)!=expected_sha256:raise ValueError('Pinned MOS input manifest required')
    doc=json.loads(path.read_text(encoding='utf-8'))
    if doc.get('version')!=VERSION:raise ValueError('Unsupported MOS replay input')
    if doc.get('worker_sha256')!=sha(__file__):raise ValueError('Pinned replay worker source differs')
    for name,h in doc['files'].items():
        safe_name(name)
        p=(root/name).resolve()
        if not p.is_relative_to(root) or not f.valid_hash(h) or sha(p)!=h:raise ValueError('MOS replay input changed')
    binding=release_binding(root/'release',expected_manifest_sha256=doc['release_manifest_sha256'],
        adapter_path=root/'pipelines/weather/candidate_inference.py',expected_adapter_sha256=doc['adapter_sha256'],runtime_payload_only=True)
    selected=json.loads((root/'configured_release.json').read_text())
    if selected['model_version']!=binding['release_id']:raise ValueError('Replay weights not the pinned configured release')
    for required in ['configured_release.json','release/release_manifest.json','pipelines/weather/candidate_inference.py']:
        if required not in doc['files']:raise ValueError('Unbound configured release/source')
    import pyarrow.parquet as pq
    for meta in doc['roles'].values():
        if 'gold_by_month' in meta and any(path not in meta['gold'] for path in meta['gold_by_month'].values()):raise ValueError('Unbound month/Gold mapping')
        for name in meta['gold']:
            if name not in doc['files']:raise ValueError('Unbound Gold projection')
            reader=pq.ParquetFile(root/name)
            try:
                if set(reader.schema_arrow.names)!=set(SOURCE_COLUMNS):raise ValueError('Replay payload must contain ONLY whitelisted predictor/identity columns')
                for field in ['run_time_utc','valid_time_utc']:
                    dtype=reader.schema_arrow.field(field).type
                    if not hasattr(dtype,'tz') or dtype.tz!='UTC':raise ValueError('Projected replay timestamps must be explicitUTC')
            finally:reader.close()
    return doc,binding


class ReplayPaused(RuntimeError):
    """Committed partial replay; checkpoint and resume same input/output identity."""


def _json(path,value):
    path=Path(path);temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.partial')
    with temporary.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,indent=2,allow_nan=False);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)  # only this run's owned mutable state


@contextmanager
def _lease(out):
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True);lock=out.parent/('.'+out.name+'.mos.lock')
    with lock.open('x',encoding='utf-8') as stream:json.dump(dict(pid=os.getpid(),utc=datetime.now(timezone.utc).isoformat()),stream)
    try:yield
    finally:lock.unlink()


def _slice_sha(value):return hashlib.sha256(np.asarray(value,dtype='<f8').tobytes(order='C')).hexdigest()


def _sealed(out,input_sha):
    manifest=json.loads((out/'experiment_manifest.json').read_text())
    if manifest.get('status')!='MOS_REPLAY_GENERATED_PENDING_TRUSTED_ACCEPTANCE' or manifest.get('input_manifest_sha256')!=input_sha:raise ValueError('Completed replay binding mismatch')
    for name,h in manifest['files'].items():
        from pipelines.weather.surface_artifacts import safe_name
        safe_name(name)
        if sha(out/name)!=h:raise ValueError('Completed replay changed')
    if sha(out/'worker_source.py')!=sha(__file__):raise ValueError('Completed replay worker version differs')
    return dict(status='MOS_REPLAY_ALREADY_COMMITTED',files=len(manifest['files']),model_fit=False,forecast_loss_evaluation=False)


def run(root,output,*,expected_input_sha256,max_new_origins=None):
    """Kaggle-only frozen forward replay. No forecast loss or fit is performed.

    A new generation receipt links NEW predictions, code, weights and reload
    fixtures. It does not repair historical table provenance or prove which
    source bytes were deployed in an external production process.
    """
    require_kaggle()
    root=Path(root).resolve();out=Path(output).resolve()
    if max_new_origins is not None and (type(max_new_origins) is not int or max_new_origins<0):raise ValueError('Nonnegative origin slice budget required')
    if out.is_relative_to(root) or root.is_relative_to(out):raise ValueError('Separate replay input/output directories required')
    with _lease(out):
        doc,binding=verify_input(root,expected_input_sha256)
        if (out/'experiment_manifest.json').exists():return _sealed(out,expected_input_sha256)
        return _run(root,out,doc,binding,expected_input_sha256,max_new_origins)


def _run(root,out,doc,binding,expected_input_sha256,max_new_origins):
    from training.weather_ai_surface import final_benchmark as b
    from threadpoolctl import threadpool_limits
    import pyarrow.parquet as pq
    import psutil
    if set(doc['roles'])!={'diagnostic_2024','historical_exploratory_2025_2026'}:raise ValueError('Both locked MOS replay roles required')
    # Whitelist all role paths against the independently pinned input manifest.
    for role,meta in doc['roles'].items():
        for name in [meta['origins'],meta['reference'],*meta['gold']]:
            if name not in doc['files']:raise ValueError('Unbound replay role input')
        b.role_axis(np.load(root/meta['origins'],allow_pickle=False),role)
    anchor=out
    while not anchor.exists():anchor=anchor.parent
    # Shape/byte reserve, not an assertion of measured runtime/true peak.
    values=(351+531)*60*7*18*8
    estimate=values*3+512*1024**2
    resources=dict(available_ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage(anchor).free,
        proposed_output_bytes=estimate,required_free_disk=2*estimate+2*1024**3,minimum_available_ram=4*1024**3,threads=4)
    if resources['available_ram']<resources['minimum_available_ram'] or resources['free_disk']<resources['required_free_disk']:raise RuntimeError('Insufficient MOS replay resources; no cohort reduction')
    if out.exists():
        preflight=json.loads((out/'preflight.json').read_text())
        if preflight['input_sha256']!=expected_input_sha256 or preflight['worker_sha256']!=sha(__file__):raise ValueError('Partial replay belongs to a different input/worker')
    else:
        out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('No generation receipt until complete replay and reload fixture\n')
        _json(out/'preflight.json',dict(input_sha256=expected_input_sha256,config_sha256=expected_input_sha256,worker_sha256=sha(__file__),resources=resources))
    commits=out/'commits';commits.mkdir(exist_ok=True)
    started=time.perf_counter();opened=[];fixture_records=[];diagnostics=[];new_origins=0;corrector=None
    try:
        for role,meta in doc['roles'].items():
            folder=out/role;folder.mkdir(exist_ok=True)
            hours=np.load(root/meta['origins'],allow_pickle=False)
            reference=np.load(root/meta['reference'],mmap_mode='r',allow_pickle=False);opened.append(reference)
            if reference.shape!=(len(hours),60,7,18) or reference.dtype!=np.dtype('float64'):raise ValueError('Replay canonical reference shape/dtype')
            pred_path=folder/'prediction.npy'
            if pred_path.exists():
                predictions=np.load(pred_path,mmap_mode='r+',allow_pickle=False)
                if predictions.shape!=reference.shape or predictions.dtype!=np.dtype('float64'):predictions._mmap.close();raise ValueError('Partial prediction contract mismatch')
            else:
                predictions=np.lib.format.open_memmap(pred_path,mode='w+',dtype='float64',shape=reference.shape);predictions[:]=np.nan;predictions.flush()
            opened.append(predictions)
            for field in ['origins','reference']:
                target=folder/(field+'.npy')
                if target.exists():
                    if sha(target)!=sha(root/meta[field]):raise ValueError('Partial replay canonical binding changed')
                else:shutil.copyfile(root/meta[field],target)
            for i,hour in enumerate(hours):
                commit_path=commits/f'{role}_{int(hour)}.json'
                if commit_path.exists():
                    commit=json.loads(commit_path.read_text())
                    if commit['input_sha256']!=expected_input_sha256 or commit['worker_sha256']!=sha(__file__) or commit['slice_sha256']!=_slice_sha(predictions[i]):raise ValueError('Committed replay slice changed')
                    diagnostics.append(commit['diagnostics'])
                    if commit['fixture']:
                        for name,h in commit['fixture_files'].items():
                            if sha(out/name)!=h:raise ValueError('Committed fixture changed')
                        fixture_records.append(commit['fixture'])
                    continue
                deadline=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE','inf'))
                if max_new_origins is not None and new_origins>=max_new_origins or time.time()>deadline-120:
                    raise ReplayPaused('Origin slice/session budget reached; committed predictions retained')
                origin=datetime.fromtimestamp(int(hour)*3600,timezone.utc);parts=[];source_rows=[]
                candidates=meta['gold']
                if 'gold_by_month' in meta:
                    month=origin.strftime('%Y-%m')
                    if month not in meta['gold_by_month']:raise ValueError('Required source month absent; no silent issue omission')
                    candidates=[meta['gold_by_month'][month]]
                for name in candidates:
                    # Exact issue predicate pushdown; no reading labels or errors.
                    table=pq.read_table(root/name,columns=list(SOURCE_COLUMNS),filters=[('run_time_utc','=',pd.Timestamp(origin))])
                    if table.num_rows:parts.append(table.to_pandas());source_rows.append(dict(path=name,rows=table.num_rows,sha256=doc['files'][name]))
                predictions[i]=np.nan;fixture_record=None;fixture_files={}
                if parts:
                    if corrector is None:
                        corrector,loaded=load_corrector(root/'release',expected_manifest_sha256=doc['release_manifest_sha256'],expected_adapter_sha256=doc['adapter_sha256'])
                        if loaded!=binding:raise ValueError('Loaded configured release binding differs')
                    frame=pd.concat(parts,ignore_index=True);issue=prepare_issue(frame,origin=origin)
                    with threadpool_limits(limits=4):result=replay_issue(issue,corrector.predict)
                    li=pd.Index(f.LEADS).get_indexer(result.lead_time_hours);ci=pd.Index(f.TARGETS).get_indexer(result.target)
                    yi=pd.Index(f.LATITUDE).get_indexer(result.latitude);xi=pd.Index(f.LONGITUDE).get_indexer(result.longitude)
                    if any(np.any(v<0) for v in [li,ci,yi,xi]):raise ValueError('Replay output identity escaped exact grid/leads')
                    predictions[i,li,ci,yi*3+xi]=result.corrected_value.to_numpy(float)
                    diagnostic=dict(role=role,origin_hour=int(hour),status='REPLAYED_NATIVE_SUPPORT',emitted_cases=len(result),source_rows=source_rows,**issue.diagnostics)
                else:diagnostic=dict(role=role,origin_hour=int(hour),status='NO_NATIVE_SOURCE_ISSUE',original_cases=0,emitted_cases=0,source_rows=[])
                predictions.flush()
                # Prespecified first/last validation origins, never chosen by error.
                if role=='diagnostic_2024' and i in {0,len(hours)-1}:
                    if not parts:raise ValueError('Prespecified validation fixture source absent; no substitute origin')
                    fresh,_=load_corrector(root/'release',expected_manifest_sha256=doc['release_manifest_sha256'],expected_adapter_sha256=doc['adapter_sha256'])
                    with threadpool_limits(limits=4):repeated=replay_issue(issue,fresh.predict)
                    if not np.array_equal(result[[*KEYS,'target']].to_numpy(),repeated[[*KEYS,'target']].to_numpy()) or not np.allclose(result.corrected_value,repeated.corrected_value,rtol=0,atol=1e-8):raise ValueError('Reload MOS fixture differs')
                    fixture=out/f'fixture_{int(hour)}';fixture.mkdir(exist_ok=True)
                    issue.input_frame.to_parquet(fixture/'inputs.parquet',index=False);issue.original_keys.to_parquet(fixture/'original_keys.parquet',index=False)
                    result.to_parquet(fixture/'expected.parquet',index=False)
                    fixture_record=dict(role=role,origin_hour=int(hour),values=len(result),inputs_sha256=sha(fixture/'inputs.parquet'),
                        original_keys_sha256=sha(fixture/'original_keys.parquet'),expected_sha256=sha(fixture/'expected.parquet'),atol=1e-8,rtol=0)
                    fixture_files={p.relative_to(out).as_posix():sha(p) for p in fixture.iterdir() if p.is_file()}
                    fixture_records.append(fixture_record)
                diagnostics.append(diagnostic)
                _json(commit_path,dict(input_sha256=expected_input_sha256,worker_sha256=sha(__file__),slice_sha256=_slice_sha(predictions[i]),
                    diagnostics=diagnostic,fixture=fixture_record,fixture_files=fixture_files))
                new_origins+=1
            if role=='diagnostic_2024' and len(fixture_records)!=2:raise ValueError('Prespecified validation fixture origins absent; no substitute case')
        fixture_path=out/'replay_fixture.json';fixture_path.write_text(json.dumps(fixture_records,indent=2),encoding='utf-8')
        for role in doc['roles']:
            folder=out/role
            receipt=dict(status='PREDICTIONS_GENERATED_AND_VERIFIED',method='PINNED_RELEASE_REPLAY',model_version=binding['release_id'],
                prediction_sha256=sha(folder/'prediction.npy'),origins_sha256=sha(folder/'origins.npy'),reference_sha256=sha(folder/'reference.npy'),
                unit_contract_sha256=b.digest(b.unit_contract()),source_snapshot_sha256=doc['adapter_sha256'],release_manifest_sha256=doc['release_manifest_sha256'],
                replay_fixture_sha256=sha(fixture_path),input_manifest_sha256=expected_input_sha256,worker_sha256=sha(__file__),
                available_at_contract='NOT_AVAILABLE_RETROSPECTIVE',adapter_binding=binding,historical_predictions_reproduced=False,
                deployed_production_code_verified=False,model_fit=False,production_activation=False)
            (folder/'generation_receipt.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
        pd.DataFrame(diagnostics).to_csv(out/'processing_metrics.csv',index=False)
        elapsed=time.perf_counter()-started
        attempts=out/'attempts';attempts.mkdir(exist_ok=True)
        _json(attempts/(uuid.uuid4().hex+'.json'),dict(status='COMPLETED',seconds=elapsed,new_origins=new_origins,utc=datetime.now(timezone.utc).isoformat()))
        (out/'runtime.json').write_text(json.dumps(dict(final_invocation_seconds=elapsed,
            recorded_worker_seconds=sum(json.loads(p.read_text())['seconds'] for p in attempts.glob('*.json')),
            timing_scope='worker invocations only; excludes install/export and unlogged hard interruptions',
            resources=resources,actual_peak=None,python=sys.version),indent=2),encoding='utf-8')
        (out/'source_binding.json').write_text(json.dumps(binding,indent=2),encoding='utf-8')
        shutil.copyfile(root/'mos_input_manifest.json',out/'mos_input_manifest.json');shutil.copyfile(__file__,out/'worker_source.py')
        (out/'methods_report.md').write_text('Pinned configured release forward replay only; no training, skill evaluation, old table regeneration or production switch. MOS uses existing same-issue forecast predictors, never inputs to independent AI. Whole native issue context; emitted support only original Gold cases. Missing issues/states stay missing.\n',encoding='utf-8')
        (out/'results_report.md').write_text('VERIFIED generation/reload fixture evidence for NEW configured-release replay outputs; no MAE/Brier/gain or operational claim. Deployed production source identity/historical table provenance remain NOT_AVAILABLE. Pending trusted result acceptance before benchmark use.\n',encoding='utf-8')
        for array in opened:array._mmap.close()
        opened=[];(out/'RUN_INCOMPLETE').unlink()
        manifest=dict(status='MOS_REPLAY_GENERATED_PENDING_TRUSTED_ACCEPTANCE',version=VERSION,input_manifest_sha256=expected_input_sha256,
            files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},operational=False)
        (out/'experiment_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        return dict(status=manifest['status'],fixture_values=sum(r['values'] for r in fixture_records),model_fit=False,forecast_loss_evaluation=False)
    except ReplayPaused:
        pauses=out/'pauses';pauses.mkdir(exist_ok=True)
        _json(pauses/(uuid.uuid4().hex+'.json'),dict(status='PAUSED_NOT_COMPLETE',new_origins=new_origins,input_sha256=expected_input_sha256))
        attempts=out/'attempts';attempts.mkdir(exist_ok=True)
        _json(attempts/(uuid.uuid4().hex+'.json'),dict(status='PAUSED',seconds=time.perf_counter()-started,new_origins=new_origins,utc=datetime.now(timezone.utc).isoformat()))
        raise
    except BaseException as exc:
        # No generation receipt is valid unless the final manifest is sealed.
        failures=out/'failures';failures.mkdir(exist_ok=True)
        _json(failures/(uuid.uuid4().hex+'.json'),dict(status='FAILED_OR_INCOMPLETE_REPLAY',type=type(exc).__name__))
        attempts=out/'attempts';attempts.mkdir(exist_ok=True)
        _json(attempts/(uuid.uuid4().hex+'.json'),dict(status='FAILED',seconds=time.perf_counter()-started,new_origins=new_origins,utc=datetime.now(timezone.utc).isoformat()));raise
    finally:
        for array in opened:array._mmap.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['verify','run','checkpoint','restore','package']);p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--input-sha256',required=True)
    p.add_argument('--archive',type=Path);p.add_argument('--max-new-origins',type=int)
    a=p.parse_args()
    try:
        if a.command=='verify':
            require_kaggle();doc,binding=verify_input(a.root,a.input_sha256);result=dict(status='INPUT_HASHES_AND_HEADERS_VERIFIED',binding=binding,files=len(doc['files']),native_model_loaded=False)
        elif a.command=='run':result=run(a.root,a.output,expected_input_sha256=a.input_sha256,max_new_origins=a.max_new_origins)
        else:
            require_kaggle();verify_input(a.root,a.input_sha256)
            from pipelines.weather import surface_artifacts as transport
            manifest=Path(a.root)/'mos_input_manifest.json'
            with _lease(a.output):
                if a.command=='checkpoint':result=transport.checkpoint(a.output,a.archive,input_manifest=manifest,config=manifest)
                elif a.command=='restore':result=transport.restore_checkpoint(a.archive,a.output,input_manifest=manifest,config=manifest)
                else:result=package(a.output,a.archive,expected_input_sha256=a.input_sha256)
        print(json.dumps(result,indent=2))
    except ReplayPaused as exc:
        print('PAUSED_NOT_COMPLETE: '+str(exc));raise SystemExit(75)


def package(out,archive,*,expected_input_sha256):
    """Kaggle export of a sealed new replay, never package an incomplete run."""
    require_kaggle();out=Path(out);archive=Path(archive);_sealed(out,expected_input_sha256)
    from pipelines.weather import surface_artifacts as transport
    import zipfile
    pin=archive.with_suffix('.checksum.json')
    if archive.exists():
        old=json.loads(pin.read_text());transport.preflight_archive(archive)
        if old['sha256']!=sha(archive) or old['bytes']!=archive.stat().st_size:raise ValueError('Existing replay export changed')
        with zipfile.ZipFile(archive) as z:
            if z.read('experiment_manifest.json')!=(out/'experiment_manifest.json').read_bytes():raise ValueError('Export belongs to different sealed run')
        return dict(**old,status='IDEMPOTENT_EXPORT')
    if archive.resolve().is_relative_to(out.resolve()):raise ValueError('Export archive must be outside replay folder')
    archive.parent.mkdir(parents=True,exist_ok=True);partial=archive.with_name(archive.name+'.'+uuid.uuid4().hex+'.partial')
    with zipfile.ZipFile(partial,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for path in out.rglob('*'):
            if path.is_file():z.write(path,path.relative_to(out).as_posix())
    transport.preflight_archive(partial);os.link(partial,archive);partial.unlink()
    result=dict(path=str(archive),sha256=sha(archive),bytes=archive.stat().st_size)
    with pin.open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2)
    return result


def prepare_handoff(repository,staging,archive,notebook):
    """Project accepted local predictors, never load/score models or acquire data.

    Paths are a closed list of thirty accepted Gold months, not a new inventory.
    The canonical reference is stored separately; it is NEVER in the MOS frame.
    """
    from training.weather_ai_surface import final_benchmark as b
    import pyarrow.parquet as pq
    from pipelines.weather import candidate_inference as c
    import zipfile
    repository=Path(repository).resolve();staging=Path(staging).resolve();archive=Path(archive).resolve();notebook=Path(notebook).resolve()
    if staging.exists() or archive.exists() or notebook.exists():raise FileExistsError('New immutable MOS handoff paths required')
    if not staging.is_relative_to(repository/'.runtime') or not archive.is_relative_to(repository/'.runtime') or not notebook.is_relative_to(repository/'kaggle'):
        raise ValueError('Preparation only writes private .runtime payload and new Kaggle notebook')
    cfg=repository/'configs/weather_model_release.json';selected=json.loads(cfg.read_text());release=repository/selected['artifact_path']
    binding=release_binding(release,expected_manifest_sha256=sha(release/'release_manifest.json'),adapter_path=c.__file__,expected_adapter_sha256=sha(c.__file__))
    if binding['release_id']!=selected['model_version']:raise ValueError('Configured release identity changed')
    inventory=repository/'reports/weather_ai/data_inventory.csv'
    accepted=pd.read_csv(inventory,usecols=['path','sha256','status'],keep_default_na=False)
    phase3b=repository/'reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122'
    prior=json.loads((phase3b/'experiment_manifest.json').read_text());receipt=json.loads((phase3b/'import_receipt.json').read_text())
    if receipt['status']!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Accepted canonical role source required')
    staging.mkdir(parents=True);(staging/'PREPARATION_INCOMPLETE').write_text('Not a runnable handoff until manifest/ZIP sealed\n')
    source_log=[];issue_log=[];lead_log=[];grid_log=[];roles={}
    def copy(source,name):
        target=staging/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    code=['training/weather_ai_surface/__init__.py','training/weather_ai_surface/mos_replay.py',
        'training/weather_ai_surface/final_benchmark.py','pipelines/__init__.py','pipelines/weather/__init__.py',
        'pipelines/weather/surface_forecast.py','pipelines/weather/surface_artifacts.py','pipelines/weather/candidate_inference.py',
        'kaggle/weather_ai/phase2/pipeline.py']
    for name in code:copy(repository/name,name)
    (staging/'training/__init__.py').write_text('"""Isolated replay namespace bridge; no repository training entry point executed."""\n',encoding='utf-8')
    for name in ['release_manifest.json',*c.RUNTIME_FILES]:copy(release/name,'release/'+name)
    copy(cfg,'configured_release.json')
    copy(phase3b/'experiment_manifest.json','lineage/accepted_phase3b_manifest.json');copy(phase3b/'import_receipt.json','lineage/accepted_phase3b_receipt.json')
    for role,old_role in [('diagnostic_2024','validation'),('historical_exploratory_2025_2026','test')]:
        origin_rel=f'matched_inputs/data/origins_{old_role}.parquet';ref_rel=f'matched_inputs/data/reference__{old_role}.npy'
        for name in [origin_rel,ref_rel]:
            if sha(phase3b/name)!=prior['files'][name]['sha256']:raise ValueError('Accepted role/canonical source changed')
        hours=pd.read_parquet(phase3b/origin_rel,columns=['origin_hour']).origin_hour.to_numpy(dtype=np.int64);b.role_axis(hours,role)
        (staging/role).mkdir();np.save(staging/role/'origins.npy',hours);copy(phase3b/ref_rel,role+'/reference.npy')
        ref=np.load(staging/role/'reference.npy',mmap_mode='r',allow_pickle=False)
        try:
            if ref.shape!=(len(hours),60,7,18) or ref.dtype!=np.dtype('float64') or not np.isfinite(ref).all():raise ValueError('Canonical replay reference invalid')
        finally:ref._mmap.close()
        dates=pd.to_datetime(hours,unit='h',utc=True);months=sorted(set(dates.strftime('%Y-%m')));gold={}
        for month in months:
            year,mon=month.split('-');relative=f'data/training/tigge_era5_correction/year={year}/month={mon}/training_rows.parquet'
            prior_rows=accepted.loc[accepted.path.eq(relative)]
            if len(prior_rows)!=1 or prior_rows.iloc[0].status!='VERIFIED':raise ValueError('Missing exact accepted Gold inventory entry: '+relative)
            source=repository/relative;source_sha=sha(source)
            if source_sha!=prior_rows.iloc[0].sha256:raise ValueError('Accepted Gold source changed: '+relative)
            reader=pq.ParquetFile(source)
            try:
                for field in ['run_time_utc','valid_time_utc']:
                    if reader.schema_arrow.field(field).type.tz!='UTC':raise ValueError('Native source timestamps not explicit UTC')
                total=reader.metadata.num_rows;frame=reader.read(columns=list(SOURCE_COLUMNS)).to_pandas()
            finally:reader.close()
            if not frame.run_time_utc.dt.strftime('%Y-%m').eq(month).all():raise ValueError('Gold issue-month source contract mismatch')
            wanted=dates[dates.strftime('%Y-%m')==month]
            frame=frame.loc[frame.run_time_utc.isin(wanted)].sort_values([*KEYS,'target']).reset_index(drop=True)
            groups={pd.Timestamp(k):v for k,v in frame.groupby('run_time_utc',sort=False)}
            # Exact issue validation never derives a forecast/model loss.
            for origin in wanted:
                data=groups.get(origin)
                if data is None:
                    issue_log.append(dict(role=role,origin=origin.isoformat(),original_cases=0,known_predictor_states=0,missing_predictor_states=1080,status='NO_NATIVE_SOURCE_ISSUE'))
                    lead_log.extend(dict(role=role,origin=origin.isoformat(),lead_hours=lead,known_states=0,expected_states=18) for lead in f.LEADS)
                    grid_log.extend(dict(role=role,origin=origin.isoformat(),latitude=y,longitude=x,known_states=0,expected_states=60) for y in f.LATITUDE for x in f.LONGITUDE)
                    continue
                issue=prepare_issue(data,origin=origin.to_pydatetime());wide=issue.input_frame.drop_duplicates(list(KEYS))
                issue_log.append(dict(role=role,origin=origin.isoformat(),**issue.diagnostics,status='VERIFIED_SOURCE_IDENTITIES_NO_MODEL'))
                lead_counts=wide.groupby('lead_time_hours').size();grid_counts=wide.groupby(['latitude','longitude']).size()
                lead_log.extend(dict(role=role,origin=origin.isoformat(),lead_hours=lead,known_states=int(lead_counts.get(lead,0)),expected_states=18) for lead in f.LEADS)
                grid_log.extend(dict(role=role,origin=origin.isoformat(),latitude=y,longitude=x,known_states=int(grid_counts.get((y,x),0)),expected_states=60) for y in f.LATITUDE for x in f.LONGITUDE)
            name=role+'/gold/'+month+'.parquet';path=staging/name;path.parent.mkdir(parents=True,exist_ok=True)
            frame.to_parquet(path,index=False,compression='zstd');gold[month]=name
            source_log.append(dict(role=role,month=month,source=relative,source_sha256=source_sha,source_bytes=source.stat().st_size,
                source_rows=total,projected_rows=len(frame),projected_columns=len(frame.columns),projected_path=name,projected_sha256=sha(path),projected_bytes=path.stat().st_size,
                origin_count=len(wanted),source_issue_count=len(groups),status='VERIFIED_PROJECTION_NO_MODEL'))
            print(f'{role} {month}: {len(frame):,} predictor rows; {len(groups)}/{len(wanted)} issues',flush=True)
        roles[role]=dict(origins=role+'/origins.npy',reference=role+'/reference.npy',gold=list(gold.values()),gold_by_month=gold)
    pd.DataFrame(source_log).to_csv(staging/'projection_sources.csv',index=False)
    pd.DataFrame(issue_log).to_csv(staging/'source_issues.csv',index=False)
    pd.DataFrame(lead_log).to_csv(staging/'source_leads.csv',index=False);pd.DataFrame(grid_log).to_csv(staging/'source_grids.csv',index=False)
    requirements=(repository/'kaggle/weather_ai/phase3b/requirements_kaggle.txt').read_text()+'\nscikit-learn==1.6.1\njoblib==1.5.2\nthreadpoolctl==3.6.0\n'
    (staging/'requirements.txt').write_text(requirements,encoding='utf-8')
    (staging/'PROTOCOL.md').write_text('''# Configured MOS comparator replay v1

Frozen configured V14 weights + pinned CURRENT repository adapter. New forward
replay, not proof of historical/deployed source identity. Exact scikit-learn1.6.1
before deserialization; native import/reload on Kaggle remains a measured gate.
One complete available native issue at a time. Emit original Gold case keys only.
Same-issue future NWP predictors are MOS inputs, never independent surface AI.
Canonical float64 references are separate and never passed to model code.
Both exposed retrospective roles retained:351+531 origins,60leads,7targets,18grid.
No fit, tuning, forecast-loss evaluation, clipping beyond native frozen adapter,
case selection by errors, source filling, production switch, provider or soil.
First and last diagnostic origins are fixed reload fixtures. Missing source issues
and states remain NaN; shape/universe unchanged. Exact per-origin commit hashes,
lease/checkpoint/resume, sealed idempotent export. Pause exit75 is not completion.
The original release manifest is unchanged; only its nine runtime members copied.
Archived inference source and smoke-training data are deliberately omitted, with
their hashes retained in that manifest. Current adapter is independently pinned.
Results require trusted acceptance before a final benchmark MOS source binding.
Generation/coverage is not weather skill. Independent deployed/operational source
and true available_at evidence remain unavailable. No operational approval.
''',encoding='utf-8')
    original_guard={name:sha(repository/name) for name in ['configs/weather_model_release.json','configs/weather_candidate_release.json',
        'pipelines/weather/operational.py','backend/app/main.py']}
    (staging/'production_guard.json').write_text(json.dumps(original_guard,indent=2))
    (staging/'PREPARATION_INCOMPLETE').unlink()
    doc=dict(version=VERSION,handoff_version=1,phase='CONFIGURED_MOS_FORWARD_REPLAY',status='PREPARED_FOR_KAGGLE_NATIVE_RUNTIME_GATE',
        run_id='configured_mos_replay_v1_20261124_run01',worker_sha256=sha(__file__),adapter_sha256=sha(c.__file__),
        release_manifest_sha256=sha(release/'release_manifest.json'),roles=roles,source_inventory_sha256=sha(inventory),
        canonical_parent_manifest_sha256=sha(phase3b/'experiment_manifest.json'),source_seed=None,seed_reason='deterministic frozen forward replay; no fit',
        files={p.relative_to(staging).as_posix():sha(p) for p in staging.rglob('*') if p.is_file()},actual_native_runtime=False,operational=False)
    (staging/'mos_input_manifest.json').write_text(json.dumps(doc,indent=2),encoding='utf-8');pin=sha(staging/'mos_input_manifest.json')
    verify_input(staging,pin)
    archive.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for path in staging.rglob('*'):
            if path.is_file():z.write(path,path.relative_to(staging).as_posix())
    from pipelines.weather.surface_artifacts import preflight_archive
    preflight_archive(archive,manifest_name='mos_input_manifest.json')
    _prepare_notebook(notebook,pin,sha(repository/'kaggle/weather_ai/phase2/pipeline.py'))
    if original_guard!={name:sha(repository/name) for name in original_guard}:raise ValueError('Production files changed during preparation')
    return dict(archive=str(archive),bytes=archive.stat().st_size,sha256=sha(archive),input_manifest_sha256=pin,
        notebook=str(notebook),notebook_sha256=sha(notebook),status=doc['status'],projected_rows=sum(r['projected_rows'] for r in source_log),
        original_source_rows=sum(r['source_rows'] for r in source_log),source_months=len(source_log),native_model_loaded=False)


def _prepare_notebook(path,pin,bootstrap_sha):
    """Stdlib-only kernel bootstrap; actual replay stays in an isolated child."""
    cells=[]
    def cell(kind,text):cells.append(dict(id='mos-v1-'+str(len(cells)),cell_type=kind,metadata={},source=text.splitlines(keepends=True),**(dict(outputs=[],execution_count=None) if kind=='code' else {})))
    cell('markdown','''# Configured MOS forward replay v1 — new benchmark comparator
Frozen configured weights and current repository adapter; **no training** or
independent-AI input. CPU4threads. No historical/deployed identity or operational
claim. Run cells top to bottom. Keep the same input/RUN_ID for resume/export.
Package may be private: existing NWP predictors and configured native weights.
''')
    cell('code',f'''from pathlib import Path
import os,sys,json,hashlib,zipfile,importlib.util,subprocess,shutil,time
INPUT_PATH = None  # attach weather_ai_mos_replay_v1_input.zip, or its extracted Dataset
CHECKPOINT_PATH = None  # optional saved checkpoint under /kaggle/input
INSTALL_DEPENDENCIES = True
MAX_NEW_ORIGINS = None  # optional bounded session; retains full scientific scope
WORKSPACE=Path('/kaggle/working/weather_ai_mos_replay_workspace_v1')
RUNTIME=Path('/kaggle/working/weather_ai_mos_replay_runtime_v1')
OUTPUT=Path('/kaggle/working/configured_mos_replay_v1_20261124_run01')
INPUT_SHA256={pin!r}
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'),'Kaggle required'
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_mos_replay_v1_input.zip'))
    if not choices:choices=[p.parent for p in Path('/kaggle/input').rglob('mos_input_manifest.json') if hashlib.sha256(p.read_bytes()).hexdigest()==INPUT_SHA256]
    if len(choices)!=1:raise RuntimeError('Attach exactly one matching MOS replay v1 input; found: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input')),'Attached input required'
def input_bytes(name):
    if INPUT_PATH.is_dir():return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z:return z.read(name)
assert hashlib.sha256(input_bytes('mos_input_manifest.json')).hexdigest()==INPUT_SHA256,'Notebook/input mismatch'
code=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(code).hexdigest()=={bootstrap_sha!r},'Pinned bootstrap changed'
bootstrap_path=Path('/kaggle/working/weather_ai_mos_bootstrap_v1.py');bootstrap_path.write_bytes(code)
spec=importlib.util.spec_from_file_location('mos_bootstrap',bootstrap_path);bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
print('Pinned MOS replay v1 input:',INPUT_PATH)
''')
    cell('markdown','## 1. Isolated binary runtime and immutable input verification\nNo package install in the notebook kernel; matplotlib workers use Agg.\n')
    cell('code','''os.environ['PIP_NO_CACHE_DIR']='1'
WORKER_PYTHON=bootstrap.prepare_runtime(input_bytes('requirements.txt').decode(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
meta=json.loads(input_bytes('mos_input_manifest.json'))
if not WORKSPACE.exists():
    WORKSPACE.mkdir()
    if INPUT_PATH.is_file():bootstrap.extract_safe(INPUT_PATH,WORKSPACE)
    else:
        for name in [*meta['files'],'mos_input_manifest.json']:
            target=WORKSPACE/bootstrap.safe_name(name);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(input_bytes(name))
assert bootstrap.sha(WORKSPACE/'mos_input_manifest.json')==INPUT_SHA256,'Workspace/input version mismatch'
for name,h in meta['files'].items():
    assert bootstrap.sha(WORKSPACE/bootstrap.safe_name(name))==h,'Changed input: '+name
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
def worker(command,*,archive=None,max_new_origins=None,allow_pause=False):
    args=[command,'--root',str(WORKSPACE),'--output',str(OUTPUT),'--input-sha256',INPUT_SHA256]
    if archive is not None:args+=['--archive',str(archive)]
    if max_new_origins is not None:args+=['--max-new-origins',str(max_new_origins)]
    script='import sys,runpy;sys.path.insert(0,'+repr(str(WORKSPACE))+');sys.argv='+repr(['mos_replay']+args)+";runpy.run_module('training.weather_ai_surface.mos_replay',run_name='__main__')"
    with (Path('/kaggle/working')/('mos_'+command+'_'+str(time.time_ns())+'.log')).open('w') as log:
        process=subprocess.Popen([str(WORKER_PYTHON),'-I','-u','-c',script],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout:print(line,end='');log.write(line);log.flush()
        rc=process.wait()
    if rc==75 and allow_pause:return rc
    if rc:raise RuntimeError('MOS stage stopped with exit '+str(rc)+'; retain logs/checkpoint; not complete')
    return rc
worker('verify')
if CHECKPOINT_PATH is not None:
    CHECKPOINT_PATH=Path(CHECKPOINT_PATH).resolve()
    assert CHECKPOINT_PATH.is_relative_to(Path('/kaggle/input'))
    worker('restore',archive=CHECKPOINT_PATH)
''')
    cell('markdown','## 2. Native runtime/reload gate\nOne new origin at most; exit75 is an expected pause, then resume committed work.\n')
    cell('code','''worker('run',max_new_origins=1,allow_pause=True)
if not (OUTPUT/'experiment_manifest.json').exists():
    logs=OUTPUT/'runtime_setup';logs.mkdir(exist_ok=True)
    for name in ['requirements_selected.txt','runtime_ready.json','installation_report.json','dependency_imports.json.log','dependency_check.log']:
        p=RUNTIME/name
        if p.exists() and not (logs/name).exists():shutil.copyfile(p,logs/name)
print('First native origin/reload gate passed or already committed. Continue below.')
''')
    cell('markdown','## 3. Complete both fixed roles, or checkpoint a bounded session\nNo model fits, scoring or error-based case selection. Missing source stays missing.\n')
    cell('code','''rc=worker('run',max_new_origins=MAX_NEW_ORIGINS,allow_pause=True)
if rc==75:
    checkpoint=Path('/kaggle/working')/('weather_ai_mos_replay_checkpoint_'+str(time.time_ns())+'.zip')
    worker('checkpoint',archive=checkpoint)
    print('PAUSED, NOT COMPLETE. Download checkpoint and .checksum.json; resume SAME input/RUN_ID:',checkpoint)
else:print('Native replay sealed; export below. No operational approval.')
''')
    cell('markdown','## 4. Immutable export\nRuns only after the complete sealed replay. Re-running export keeps the same archive.\n')
    cell('code',"worker('package',archive=Path('/kaggle/working/weather_ai_mos_replay_results.zip'))\nprint('Download weather_ai_mos_replay_results.zip AND weather_ai_mos_replay_results.checksum.json. Trusted acceptance still required.')\n")
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3')),cells=cells),indent=2),encoding='utf-8')


if __name__=='__main__':main()

"""Daily IFS collection and bounded, delayed-reference backfill, independent of serving.

Run tick hourly: a Vietnam-time daily slot collects at most one new IFS origin;
reference jobs can progress each tick without waiting for model evaluation.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import sys
from urllib.error import HTTPError
import uuid

from pipelines.weather import surface_initial_state as delivery
from pipelines.weather import surface_source_comparison as reference

ROOT = delivery.ROOT
DEFAULT_ROOT = ROOT/'.runtime/weather_ai_collection'
DEFAULT_SEED = ROOT/'reports/weather_ai/source_comparison/source_compare_20261128_run01/reference_plan.json'
LOCAL = timezone(timedelta(hours=7))


class CollectionBusy(RuntimeError):
    pass


def save(path, value):
    """Atomic replace of coordinator-owned mutable state; retain immutable runs."""
    path = Path(path)
    temp = path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temp.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


@contextmanager
def lease(path):
    """OS-held lock is released on process exit/crash; no stale PID bypass."""
    with Path(path).open('a+b') as stream:
        if stream.tell() == 0:
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            lock = lambda:msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            unlock = lambda:msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            lock = lambda:fcntl.flock(stream.fileno(), fcntl.LOCK_EX|fcntl.LOCK_NB)
            unlock = lambda:fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        try:lock()
        except OSError as error:
            if error.errno in (11,13) or getattr(error,'winerror',None) in (33,36):
                raise CollectionBusy('Collection lease held') from None
            raise
        try:yield
        finally:
            stream.seek(0); unlock()


def collection_slot(now):
    # Slot changes at 20:30 Vietnam time; hourly retries share this same date.
    return (now.astimezone(LOCAL)-timedelta(hours=20,minutes=30)).date().isoformat()


def latest_origin(now, output):
    """Index-only probe avoids redownloading an already collected origin."""
    output.mkdir(parents=True)
    client = delivery.Delivery(output)
    boundary = now.replace(hour=now.hour//6*6, minute=0, second=0, microsecond=0)
    try:
        for lag in range(3):
            origin = boundary-timedelta(hours=6*lag)
            try:rows = client.index(origin,0)
            except HTTPError as error:
                if error.code == 404:continue
                raise
            for target in delivery.f.TARGETS[:4]:delivery.index_field(rows,target,origin,0)
            return origin
        raise ValueError('No published origin in bounded probe')
    finally:delivery.write(output/'http_receipts.json',client.calls)


def add_candidate(state, folder, plan=None):
    receipt, _ = reference.load_candidate(folder)
    origin = receipt['origin_time']
    if origin not in state['candidates']:
        state['candidates'][origin] = dict(candidate_run=str(Path(folder).resolve()),
                payload_sha256=receipt['payload_sha256'], plan=str(Path(plan).resolve()) if plan else None,
                status='COLLECTED_WAITING_REFERENCE', compared=False)
    return origin


def snapshot(output, result):
    sources = ['pipelines/weather/surface_collection.py','pipelines/weather/surface_initial_state.py',
               'pipelines/weather/surface_source_comparison.py','pipelines/weather/manual_era5_acquisition.py',
               'pipelines/weather/surface_prospective.py','configs/weather_ai_prospective.json',
               'infra/windows/weather-ai-collection.ps1','README.md','configs/weather_model_release.json',
               'configs/weather_contract.yaml','data/weather/geography/binh_dinh_geography_metadata.json']
    for name in sources:
        dest=output/'sources'/name; dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/name,dest)
    delivery.write(output/'tick.json', result)
    delivery.write(output/'environment.json', dict(python=sys.version,platform=platform.platform(),
            command=sys.argv,seed=None,seed_policy='No fitting or sampling; collection only.'))
    delivery.write(output/'manifest.json', dict(source_sha256={n:delivery.sha(ROOT/n) for n in sources},
            files={p.relative_to(output).as_posix():delivery.sha(p) for p in output.rglob('*') if p.is_file()},
            inference=result['inference'],training=False,production_release=False))


def forecast_candidate(folder):
    from pipelines.weather.surface_prospective import run
    return run(folder)


def advance_forecast(folder):
    from pipelines.weather.surface_prospective import advance
    return advance(folder)


def experiment_enabled():
    return reference.acquisition.read(ROOT/'configs/weather_ai_prospective.json').get('enabled') is True


def tick(root=DEFAULT_ROOT, seed_plan=DEFAULT_SEED, *, now=None):
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:raise ValueError('Timezone-aware collection clock required')
    now=now.astimezone(timezone.utc)
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True)
    try:
        with lease(root/'coordinator.lock'):
            return _tick(root,seed_plan,now)
    except CollectionBusy:
        return dict(status='STANDBY_COLLECTION_LEASE_HELD')


def _tick(root, seed_plan, now):
    state_path=root/'state.json'
    state=reference.acquisition.read(state_path) if state_path.exists() else dict(schema=1,candidates={},last_collection_slot=None)
    if state.get('schema') != 1:raise ValueError('Unknown collection state schema')
    if seed_plan and Path(seed_plan).exists():
        plan,_,_=reference.load_plan(seed_plan)
        add_candidate(state,plan['candidate_run'],seed_plan)
        save(state_path,state)
    run_id=now.strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]
    output=root/'runs'/run_id;output.mkdir(parents=True)
    result=dict(started_at_utc=now.isoformat(),collection_slot=collection_slot(now),
                collection=None,forecasts=[],forecast_references=[],references=[],errors=[],inference=False,training=False,source_approved=False)
    slot=result['collection_slot']
    if state['last_collection_slot'] == slot:
        result['collection']=dict(status='ALREADY_COLLECTED_THIS_DAILY_SLOT')
    else:
        try:
            origin=latest_origin(now,output/'probe')
            if origin.isoformat() in state['candidates']:
                result['collection']=dict(status='ORIGIN_ALREADY_SAVED_NO_GRIB_REDOWNLOAD',origin=origin.isoformat())
            else:
                candidate=output/'candidate'
                receipt=delivery.collect(candidate,origin.isoformat(),root/'raw'/run_id)
                add_candidate(state,candidate)
                result['collection']=dict(status='COLLECTED',origin=receipt['origin_time'],
                    finite_values=receipt['finite_values'],downloaded_bytes=receipt['downloaded_bytes'])
            state['last_collection_slot']=slot
            save(state_path,state)
        except Exception as error:
            result['errors'].append(dict(stage='IFS_COLLECTION',error_type=type(error).__name__,retry='NEXT_HOURLY_TICK'))
    # Frozen experimental inference is independent of delayed source validation.
    # It does not manufacture an accepted operational source or touch serving.
    if experiment_enabled():
        for origin,item in sorted(state['candidates'].items()):
            if item.get('forecast_run'):continue
            try:
                forecast=forecast_candidate(item['candidate_run'])
                item['forecast_run']=forecast['output_directory']
                result['forecasts'].append(dict(origin=origin,result=forecast))
                result['inference'] |= forecast['status']=='EXPERIMENTAL_FORECAST_STORED'
                save(state_path,state)
            except Exception as error:
                result['errors'].append(dict(stage='EXPERIMENTAL_FORECAST',origin=origin,error_type=type(error).__name__,retry='NEXT_HOURLY_TICK'))
        for origin,item in sorted(state['candidates'].items()):
            if not item.get('forecast_run') or item.get('forecast_verified'):continue
            try:
                advanced=advance_forecast(item['forecast_run'])
                result['forecast_references'].append(dict(origin=origin,result=advanced))
                item['forecast_reference_status']=advanced.get('status','REFERENCE_REQUEST_DOWNLOADED')
                item['forecast_verified']=advanced.get('status') in {'ALREADY_VERIFIED','EXPERIMENTAL_MATCHED_FORECAST_SCORED'}
                save(state_path,state)
            except Exception as error:
                result['errors'].append(dict(stage='FORECAST_REFERENCE',origin=origin,error_type=type(error).__name__,retry='RESUME_SAVED_JOB_NEXT_TICK'))
            break  # Bounded oldest full-horizon reference job; no polling sleep.
    # Oldest pending window first, at most six request advances per invocation.
    # Reference latency never prevents the independent collection above.
    budget=6
    for origin,item in sorted(state['candidates'].items()):
        if item['compared']:continue
        try:
            if item['plan'] is None:
                prepared=output/('reference_'+origin[:19].replace(':','').replace('-',''))
                reference.prepare(item['candidate_run'],prepared)
                item['plan']=str(prepared/'reference_plan.json');save(state_path,state)
            while budget>0:
                budget-=1
                fetched=reference.fetch(Path(item['plan']))
                status=fetched.get('status')
                result['references'].append(dict(origin=origin,result=fetched))
                item['status']=status or 'REFERENCE_REQUEST_DOWNLOADED'
                if status == 'REFERENCES_DOWNLOADED_RUN_COMPARE':
                    compared=output/('comparison_'+origin[:19].replace(':','').replace('-',''))
                    checked=reference.compare(Path(item['plan']),compared)
                    item.update(compared=True,comparison_run=str(compared),status=checked['status'])
                    break
                if status is not None:break  # waiting, queued, or transient GET failure
                # A completed request receipt has qc, not a top-level status.
                if fetched.get('qc',{}).get('status') != 'PASS_ACQUISITION_QC':
                    raise ValueError('Unknown reference acquisition response')
            save(state_path,state)
            if budget==0 or (status is not None and status != 'REFERENCES_DOWNLOADED_RUN_COMPARE'):break
        except Exception as error:
            item['status']='REFERENCE_RETRY_REQUIRED'
            result['errors'].append(dict(stage='REFERENCE',origin=origin,error_type=type(error).__name__,retry='RESUME_SAVED_JOB_NEXT_TICK'))
            save(state_path,state)
            break
    result.update(status='COMPLETED_WITH_RETRYABLE_ERRORS' if result['errors'] else 'COMPLETED',
            unique_origins=len(state['candidates']),paired_windows=sum(c['compared'] for c in state['candidates'].values()),
            archived_forecast_runs=sum(bool(c.get('forecast_run')) for c in state['candidates'].values()),
            finished_at_utc=datetime.now(timezone.utc).isoformat(),run_directory=str(output))
    snapshot(output,result)
    state['last_tick']=result
    save(state_path,state)
    return result


def status(root=DEFAULT_ROOT):
    path=Path(root)/'state.json'
    return reference.acquisition.read(path) if path.exists() else dict(status='NOT_STARTED')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['tick','status'])
    parser.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    parser.add_argument('--seed-plan',type=Path,default=DEFAULT_SEED)
    args=parser.parse_args()
    try:
        result=tick(args.root,args.seed_plan) if args.command=='tick' else status(args.root)
        if sys.stdout is not None:print(json.dumps(result,indent=2),flush=True)
        if result.get('errors'):raise SystemExit(1)
    except Exception as error:
        args.root.mkdir(parents=True,exist_ok=True)
        save(args.root/'last_fatal_error.json',dict(error_type=type(error).__name__,at_utc=datetime.now(timezone.utc).isoformat()))
        if sys.stderr is not None:print('Collection stopped: '+type(error).__name__+'; inspect saved state.',file=sys.stderr)
        raise SystemExit(1) from None


if __name__=='__main__':main()

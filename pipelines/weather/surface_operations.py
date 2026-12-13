"""Surface serving maintenance and a separate, append-only ERA5 learning archive.

IFS is the inference input. ERA5/ERA5T is delayed reference/training material.
No fit, automatic model promotion, old MOS worker or old CDS job is invoked.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

ROOT=Path(__file__).resolve().parents[2]
STATE=ROOT/'.runtime/weather_ai_operations'
LAKE=ROOT/'data/weather/learning/era5_surface18'
CONFIG=ROOT/'configs/weather_surface_operations.json'


def now():return datetime.now(timezone.utc)
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))


def save(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    partial=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    with partial.open('x',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
    os.replace(partial,p)


def policy():
    cfg=read(CONFIG)
    if cfg['automatic_training'] or cfg['automatic_promotion']:raise ValueError('Separate candidate approval required')
    return cfg


@contextmanager
def lease(root=STATE):
    """OS lock releases on process death; never deletes somebody else's lock."""
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    with (root/'maintenance.lock').open('a+b') as f:
        f.seek(0);f.write(b'0');f.flush();f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise RuntimeError('ANOTHER_MAINTENANCE_PROCESS_IS_RUNNING') from None
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)


def disk_guard(root):
    p=Path(root).resolve()
    while not p.exists():p=p.parent
    if shutil.disk_usage(p).free<policy()['minimum_free_disk_bytes']:raise RuntimeError('DISK_RESERVE_LOW_NO_DATA_DELETED')


def ifs_update():
    from pipelines.weather import surface_current as c
    from pipelines.weather import surface_initial_state as d
    from urllib.error import HTTPError
    disk_guard(STATE)
    probe=STATE/'probes'/now().strftime('%Y%m%dT%H%M%S%f');probe.mkdir(parents=True)
    delivery=d.Delivery(probe);boundary=now().replace(minute=0,second=0,microsecond=0)
    boundary=boundary.replace(hour=boundary.hour//6*6);selected=None
    cached=None
    try:cached,_=c.IssuedForecasts().latest(allow_older=True)
    except FileNotFoundError:pass
    def saved(reason):
        save(probe/'receipt.json',dict(observed_at=now().isoformat(),http_calls=delivery.calls,
            selected=cached.point.issue_time.isoformat(),fallback_reason=reason))
        return dict(status='CURRENT_NO_REDOWNLOAD' if now()-cached.point.issue_time<=timedelta(hours=36) else 'SAVED_FORECAST_STILL_COVERS_FUTURE',
            run_id=cached.point.run_id,issue_time=cached.point.issue_time.isoformat(),fallback_reason=reason,
            valid_until=(cached.point.issue_time+timedelta(hours=360)).isoformat())
    for lag in range(policy()['ifs_origin_lookback_hours']//6):
        candidate=boundary-timedelta(hours=lag*6)
        if cached and candidate<=cached.point.issue_time:return saved('NO_NEWER_COMPLETE_HISTORY')
        try:
            # Require all eight consecutive states, not just the newest one.
            for item in d.request_plan(candidate):
                rows=delivery.index(item['issue'],item['step'])
                d.index_field(rows,item['target'],item['issue'],item['step'])
        except HTTPError as e:
            if e.code==404:continue
            if cached:return saved('PROVIDER_UPDATE_DELAYED')
            raise
        except (TimeoutError,ConnectionError,OSError):
            if cached:return saved('PROVIDER_CONNECTION_UNAVAILABLE')
            raise
        except ValueError as e:
            if str(e).startswith('Expected exactly one indexed field:'):continue
            raise
        selected=candidate;break
    save(probe/'receipt.json',dict(observed_at=now().isoformat(),http_calls=delivery.calls,selected=selected.isoformat() if selected else None))
    if selected is None:raise RuntimeError('NO_COMPLETE_PUBLISHED_IFS_ORIGIN')
    result=c.refresh(origin=selected.isoformat())
    product,_=c.IssuedForecasts().latest(allow_older=True)
    return result|dict(issue_time=product.point.issue_time.isoformat())


def day_hours(day):
    t=datetime.fromisoformat(str(day)).replace(tzinfo=timezone.utc)
    return [int(t.timestamp()//3600)+i*6 for i in range(4)]


def daily_rows(day):
    from pipelines.weather.surface_source_comparison import reference_requests
    return reference_requests(day_hours(day))


def _download_row(row,archive,client_factory=None,*,reuse=True):
    """Stable per-request plan, saved job resume, never automatic POST retry."""
    from pipelines.weather import surface_source_comparison as ref
    from pipelines.weather import manual_era5_acquisition as a
    archive=Path(archive);target=archive/row['output'];receipt=target.with_suffix('.receipt.json')
    if target.exists():return a.validate_existing(target,receipt,row)
    # Reuse exact request receipts from the two existing bounded reference stores.
    for parent in ([ROOT/'.runtime/weather_ai_source_comparison',ROOT/'.runtime/weather_ai_prospective_reference'] if reuse else []):
        for old in parent.glob('*/'+row['output']):
            r=a.validate_existing(old,old.with_suffix('.receipt.json'),row)
            archive.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(old,target);save(receipt,r)
            return r
    if client_factory is None:
        def client_factory():
            from ecmwf.datastores import Client
            from dotenv import dotenv_values
            key=os.environ.get('CDS_API_KEY') or dotenv_values(ROOT/'.env').get('CDS_API_KEY')
            if not key:raise RuntimeError('CDS_API_KEY_MISSING')
            return Client(url='https://cds.climate.copernicus.eu/api',key=key,progress=False,
                maximum_tries=1,timeout=30,cleanup=False)
    plan=dict(schema='surface_learning_request_v1',output_root=str(archive.resolve()),requests=[row])
    previous=logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        return a.run_one(plan,row,archive,client_factory=client_factory,return_when_pending=True)
    finally:logging.disable(previous)


def _publish_window(day,rows,archive,lake):
    """Reuse strict 8-state ERA5 decoder; only four new daily states are stored."""
    import numpy as np
    from pipelines.weather import surface_source_comparison as ref
    from pipelines.weather import surface_forecast as f
    hours=day_hours(datetime.fromisoformat(day).date()-timedelta(days=1))+day_hours(day)
    paths=[Path(archive)/r['output'] for r in rows]
    values,edition=ref.read_reference(paths,np.array(hours,dtype=np.int64))
    target=Path(lake)/'states'/day/edition
    if target.exists():
        verify_state(target);return read(target/'receipt.json')
    pending=target.with_name('pending_'+uuid.uuid4().hex);pending.mkdir(parents=True)
    np.savez_compressed(pending/'states.npz',values=values[-4:],valid_hours=np.array(hours[-4:],dtype=np.int64),
        qc=np.zeros_like(values[-4:],dtype=np.uint8))
    receipts=[ref.acquisition.read(p.with_suffix('.receipt.json')) for p in paths]
    record=dict(schema='surface_learning_states_v1',day=day,expver=edition,
        preliminary=edition=='0005',retrieved_at=max(r['retrieved_at_utc'] for r in receipts),
        prepared_at=now().isoformat(),available_at_semantics='actual local receipt; not availability at old forecast origin',
        targets=list(f.TARGETS),units=list(f.UNITS),latitude=list(f.LATITUDE),longitude=list(f.LONGITUDE),
        shape=[4,7,6,3],values=504,states_sha256=ref.d.sha(pending/'states.npz'),
        raw_files={str(p.resolve()):ref.d.sha(p) for p in paths},
        training=False,production_approval=False)
    save(pending/'receipt.json',record);os.rename(pending,target)
    return record


def verify_state(folder):
    import numpy as np
    from pipelines.weather import surface_forecast as f
    from pipelines.weather.surface_initial_state import sha
    r=read(Path(folder)/'receipt.json')
    if sha(Path(folder)/'states.npz')!=r['states_sha256']:raise ValueError('Learning state changed')
    if r['targets']!=list(f.TARGETS) or r['units']!=list(f.UNITS):raise ValueError('Learning schema changed')
    with np.load(Path(folder)/'states.npz',allow_pickle=False) as p:
        x=p['values'];h=p['valid_hours']
        if x.shape!=(4,7,6,3) or np.any(p['qc']) or not np.isfinite(x).all() or not np.array_equal(h,day_hours(r['day'])):raise ValueError('Learning state QC/time')
        if np.any(x[:,1]>x[:,0]) or np.any(x[:,4:6]<0):raise ValueError('Learning physical QC')
    return r


def era5_update(*,lake=LAKE,client_factory=None):
    """Latest advertised date + bounded missing catchup; no old SP/pilot jobs."""
    from pipelines.weather import surface_source_comparison as ref
    cfg=policy();lake=Path(lake);disk_guard(lake)
    document,observation=ref.catalogue()
    ref.availability(document,[int(now().timestamp()//3600)]) # validates dataset/extent
    latest=datetime.fromisoformat(document['extent']['temporal']['interval'][0][1]).date()
    save(STATE/'catalogue'/('observation_'+str(time.time_ns())+'.json'),dict(observation=observation,document=document))
    start_path=lake/'collection_start.json'
    if not start_path.exists():save(start_path,dict(first_new_day=latest.isoformat(),created_at=now().isoformat(),historical_research_untouched=True))
    first=datetime.fromisoformat(read(start_path)['first_new_day']).date()
    # Stable chronology after bootstrap; no implicit multi-year backfill.
    days=[];day=first
    while day<=latest and len(days)<cfg['era5_max_catchup_days']:
        existing=[p for p in (lake/'states'/day.isoformat()).glob('*/receipt.json')]
        if not existing:days.append(day)
        day+=timedelta(days=1)
    results=[];budget=cfg['era5_max_requests_per_tick']
    for day in days:
        rows=daily_rows(day-timedelta(days=1))+daily_rows(day)
        for row in rows:
            target=lake/'requests'/row['output']
            if not target.exists():
                if not budget:return dict(status='REQUEST_BUDGET_PENDING',latest_advertised_day=latest.isoformat(),completed=results)
                budget-=1
            record=_download_row(row,lake/'requests',client_factory)
            if record.get('status','').startswith('WAITING'):
                return dict(status=record['status'],latest_advertised_day=latest.isoformat(),completed=results,request_id=row['id'])
        results.append(_publish_window(day.isoformat(),rows,lake/'requests',lake))
    labels=label_issued() if results else None
    return dict(status='ERA5_ARCHIVE_CURRENT' if not days else 'ERA5_DAILY_STATES_ARCHIVED',
        latest_advertised_day=latest.isoformat(),completed=results,training=False,labels=labels)


def training_snapshot():
    """Immutable inputs for a future Kaggle candidate, never in-process training."""
    import numpy as np
    import pandas as pd
    from pipelines.weather.surface_initial_state import sha
    base=ROOT/'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
    files=['valid_hour.npy','states.npy','qc.npy','windows.parquet','normalization.json','dataset_manifest.json']
    # Actual canonical manifest filename is resolved from the accepted dataset.
    if not (base/'dataset_manifest.json').exists():files[-1]='manifest.json'
    binding={n:sha(base/n) for n in files}
    windows=pd.read_parquet(base/'windows.parquet')
    old=windows[(windows.L==28)&(windows.H==60)&(windows.split=='train')]
    records=[];new_hours=set()
    for p in sorted((LAKE/'states').glob('*/*/receipt.json')):
        r=verify_state(p.parent)
        records.append(dict(path=str(p.parent.resolve()),receipt_sha256=sha(p),day=r['day'],expver=r['expver'],preliminary=r['preliminary']))
        new_hours.update(day_hours(r['day']))
    path=STATE/'training_snapshots'/now().strftime('%Y%m%dT%H%M%S%f');path.mkdir(parents=True)
    # New states may have calendar gaps. Never bridge them or fabricate a future label.
    mature=[h for h in sorted(new_hours) if all(h+6*i in new_hours for i in range(-7,61))]
    np.savez_compressed(path/'window_support.npz',base_train_origin_index=old.origin_index.to_numpy(dtype=np.int64),
        base_train_origin_hour=old.origin_hour.to_numpy(dtype=np.int64),
        base_train_label_end_hour=old.target_end_hour.to_numpy(dtype=np.int64),
        new_mature_origin_hour=np.array(mature,dtype=np.int64))
    result=dict(schema='surface_candidate_learning_snapshot_v1',base_dataset=str(base),base_files=binding,
        base_allowed_split='train_only; validation2024/test2025-2026 never used as fresh holdout',
        base_train_origins=len(old),new_mature_origins=len(mature),window_support_sha256=sha(path/'window_support.npz'),
        new_era5=records,initial_state_archive=str((ROOT/'.runtime/weather_ai_initial_state').resolve()),
        issued_forecasts=str((ROOT/'.runtime/weather_ai_current').resolve()),
        future_candidate='fine-tune copies of L8 weights on old train plus new ERA5; preserve replay and compare IFS-input candidate on future chronological roles',
        required_gate='separate Kaggle train/selection/audit split; label-end purge360h; frozen baseline; probability revalidation; no automatic promotion',
        status='WAITING_NEW_MATURE_CHRONOLOGICAL_SUPPORT_AND_KAGGLE_PROTOCOL',
        automatic_training=False,automatic_promotion=False)
    save(path/'snapshot.json',result)
    return dict(status=result['status'],new_days=len({r['day'] for r in records}),base_train_origins=len(old),
        new_mature_origins=len(mature),output=str(path))


def era5_finalize():
    """Monthly final-edition reconciliation, separate cache and immutable versions."""
    cfg=policy();eligible=[]
    for p in sorted((LAKE/'states').glob('*/0005/receipt.json')):
        r=verify_state(p.parent);day=datetime.fromisoformat(r['day']).date()
        if (now().date()-day).days>=100 and not (p.parent.parent/'0001/receipt.json').exists():eligible.append(day)
    if not eligible:return dict(status='NO_MATURE_PRELIMINARY_DAYS_FOR_FINAL_RECONCILIATION')
    day=eligible[0];rows=daily_rows(day-timedelta(days=1))+daily_rows(day)
    archive=LAKE/'final_requests';disk_guard(archive)
    for r in rows:
        r['allowed_expvers']=['0001']
        result=_download_row(r,archive,reuse=False)
        if result.get('status','').startswith('WAITING'):return dict(status=result['status'],day=day.isoformat(),request_id=r['id'])
    result=_publish_window(day.isoformat(),rows,archive,LAKE)
    if result['expver']!='0001':raise ValueError('Final edition not available; originals retained')
    return dict(status='FINAL_ERA5_RECONCILED',day=day.isoformat(),labels=label_issued())


def label_issued():
    """Exact delayed labels, including missing masks; no scientific evaluation."""
    import numpy as np
    from pipelines.weather import surface_current as c
    from pipelines.weather.surface_initial_state import sha
    lookup={};sources={}
    for p in sorted((LAKE/'states').glob('*/*/receipt.json')):
        r=verify_state(p.parent);sources[str(p.resolve())]=sha(p)
        with np.load(p.parent/'states.npz',allow_pickle=False) as z:
            for h,x in zip(z['valid_hours'],z['values']):
                old=lookup.get(int(h))
                if old is None or (r['expver']=='0001' and old[1]=='0005'):lookup[int(h)]=(x.copy(),r['expver'])
    results=[]
    for p in sorted(c.STORE.glob('*/integration_manifest.json')):
        point,receipt=c.IssuedForecasts()._read(p.parent) # stale forecasts still need delayed labels
        h=int(point.issue_time.timestamp()//3600)+np.arange(1,61)*6
        values=np.full(point.values.shape,np.nan);editions=[]
        for i,t in enumerate(h):
            if int(t) in lookup:values[i],edition=lookup[int(t)];editions.append(edition)
        mask=np.isfinite(values);key=point.sha256()[:20]+'_'+sha(p)[:12]
        identity=dict(point_sha256=point.sha256(),input_manifest_sha256=sha(p),reference_receipts=sources)
        from pipelines.weather.manual_era5_acquisition import digest
        destination=STATE/'labels'/key/digest(identity)[:20]
        if not destination.exists():
            destination.mkdir(parents=True)
            eligible=np.broadcast_to((h*3600>point.available_at.timestamp())[:,None,None,None],values.shape)
            np.savez_compressed(destination/'labels.npz',reference=values,reference_finite=mask,
                prospective_eligible=eligible,valid_hours=h)
            save(destination/'receipt.json',dict(identity=identity,run_id=point.run_id,
                status='COMPLETE_REFERENCE' if mask.all() else 'PARTIAL_REFERENCE_NOT_TRAINING_ELIGIBLE',
                present_values=int(mask.sum()),missing_values=int((~mask).sum()),expvers=sorted(set(editions)),
                physical_independent_samples='NOT_AVAILABLE; correlated origin/lead/grid cases',
                payload_sha256=sha(destination/'labels.npz'),training=False,full_metric_evaluation=False))
        results.append(read(destination/'receipt.json'))
    return dict(status='DELAYED_LABEL_MASKS_WRITTEN',issues=results)


def status():
    from pipelines.weather.surface_current import IssuedForecasts
    result=dict(at_utc=now().isoformat(),jobs={},operational_approval=False)
    for name in ['ifs','era5','era5-final']:
        p=STATE/(name+'_status.json');result['jobs'][name]=read(p) if p.exists() else dict(status='NEVER_RUN')
    try:
        product,receipt=IssuedForecasts().latest(allow_older=True);result['forecast']=dict(status=(receipt.get('serving') or {}).get('status','FRESH'),run_id=product.point.run_id,
            issue_time=product.point.issue_time.isoformat(),age_hours=(now()-product.point.issue_time).total_seconds()/3600)
    except (OSError,ValueError,KeyError):result['forecast']=dict(status='UNAVAILABLE_OR_STALE')
    receipts=list((LAKE/'states').glob('*/*/receipt.json'))
    result['era5_days']=len({p.parent.parent.name for p in receipts})
    result['era5_latest_day']=max((p.parent.parent.name for p in receipts),default=None)
    watcher=STATE/'era5_watcher.json'
    result['era5_watcher']=read(watcher) if watcher.exists() else dict(status='NEVER_RUN')
    return result


def execute(name):
    stamp=now().strftime('%Y%m%dT%H%M%S%f')+'_'+uuid.uuid4().hex[:8];folder=STATE/'runs'/stamp;folder.mkdir(parents=True)
    started=now();record=dict(job=name,started_at=started.isoformat(),status='RUNNING',training=False)
    save(STATE/(name+'_status.json'),record)
    try:
        result=ifs_update() if name=='ifs' else era5_finalize() if name=='era5-final' else era5_update()
        record.update(status='PASS',result=result)
        record['work_state']='WAITING' if result.get('status','').startswith('WAITING') or 'PENDING' in result.get('status','') else 'COMPLETED'
        if result.get('status','').startswith('WAITING'):
            previous=read(STATE/(name+'_previous.json')) if (STATE/(name+'_previous.json')).exists() else {}
            record['pending_since']=previous.get('pending_since',started.isoformat()) if previous.get('result',{}).get('request_id')==result.get('request_id') else started.isoformat()
    except Exception as e:
        record.update(status='FAILED',error_type=type(e).__name__)
        # Provider exception strings can contain signed URLs/credentials.
        if isinstance(e,RuntimeError) and str(e).isupper():record['reason']=str(e)
    record.update(finished_at=now().isoformat(),seconds=(now()-started).total_seconds())
    save(folder/(name+'.json'),record);save(STATE/(name+'_status.json'),record);save(STATE/(name+'_previous.json'),record)
    return record


def tick():
    cfg=policy();results=[]
    # ERA5 has its own durable watcher, with no total CDS waiting deadline.
    for name in ['ifs']:
        p=STATE/(name+'_status.json');old=read(p) if p.exists() else None
        pending=old and (old.get('status')!='PASS' or 'PENDING' in old.get('result',{}).get('status','') or 'WAITING' in old.get('result',{}).get('status',''))
        hours=cfg['ifs_check_hours'] if name=='ifs' else cfg['era5_pending_retry_hours'] if pending else 30*24 if name=='era5-final' else cfg['era5_check_hours']
        if old and (now()-datetime.fromisoformat(old['started_at'])).total_seconds()<hours*3600:continue
        # Separate child timeout: slow CDS cannot hang IFS serving/next tick.
        try:
            run=subprocess.run([sys.executable,'-X','utf8','-m','pipelines.weather.surface_operations',name+'-update'],cwd=ROOT,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=600 if name=='ifs' else 240)
            results.append(dict(job=name,exit_code=run.returncode))
        except subprocess.TimeoutExpired:
            save(STATE/(name+'_status.json'),dict(status='TIMEOUT',started_at=now().isoformat(),reason='SAVED_JOB_RETAINED_NO_AUTOMATIC_POST_RESUBMISSION'))
            results.append(dict(job=name,status='TIMEOUT'))
    failed=any(r.get('exit_code',0)!=0 or r.get('status')=='TIMEOUT' for r in results)
    return dict(status='FAILED' if failed else 'TICK_COMPLETED',jobs=results)


def era5_watch(*,sleep=time.sleep,max_cycles=None):
    """Durable saved-job polling. HTTP timeouts are retries, never remote cancellation.

    A separate scheduler restarts this process after failure/logon. No overall
    lifetime cap, replacement POST or model/API work is performed here.
    max_cycles is only for deterministic fixture verification.
    """
    cfg=policy();cycles=0
    with lease(STATE/'era5-watcher'):
        while True:
            for name in ['era5','era5-final']:
                p=STATE/(name+'_status.json');old=read(p) if p.exists() else {}
                pending=old.get('work_state')=='WAITING' or any(x in old.get('result',{}).get('status','') for x in ['WAITING','PENDING'])
                seconds=cfg['era5_poll_seconds'] if pending or old.get('status')=='RUNNING' else cfg['era5_pending_retry_hours']*3600 if old.get('status') not in {None,'PASS'} else (30*24 if name=='era5-final' else cfg['era5_check_hours'])*3600
                if old and (now()-datetime.fromisoformat(old['started_at'])).total_seconds()<seconds:continue
                with lease(STATE/'reference'):execute(name)
            cycles+=1
            save(STATE/'era5_watcher.json',dict(status='WATCHING',heartbeat_at=now().isoformat(),pid=os.getpid(),
                poll_seconds=cfg['era5_poll_seconds'],overall_wait_deadline=None,remote_cancellation=False))
            if max_cycles is not None and cycles>=max_cycles:return dict(status='FIXTURE_CYCLES_COMPLETED',cycles=cycles)
            sleep(cfg['era5_poll_seconds'])


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['ifs-update','era5-update','era5-final-update','era5-watch','tick','status','training-snapshot','label-issued'])
    a=p.parse_args()
    if a.command=='status':result=status()
    elif a.command=='era5-watch':result=era5_watch()
    elif a.command=='tick':
        with lease(STATE/'scheduler'):result=tick()
    elif a.command=='training-snapshot':
        with lease():result=training_snapshot()
    elif a.command=='label-issued':
        with lease():result=label_issued()
    else:
        with lease(STATE/('ifs' if a.command=='ifs-update' else 'reference')):result=execute(a.command.removesuffix('-update'))
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    if result.get('status')=='FAILED':raise SystemExit(1)


if __name__=='__main__':main()

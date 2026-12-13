"""Frozen-forecast benchmark: local preparation/import, Kaggle scoring only.

No training, model deserialization, weather download, CDS or production writes.
The numerical helpers are independently testable on small synthetic fixtures.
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
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'kaggle')]
from weather_ai.phase2 import pipeline as base

FOLDER = Path('kaggle/weather_ai/phase3b')
CONFIG = FOLDER / 'config.json'
HANDOFF_VERSION = 4
UPLOAD = Path('.runtime/weather_ai_kaggle/phase3b_upload_v4_20261122')
REPORT = Path('reports/weather_ai/phase3b_preparation/phase3b_kaggle_v1_20261122_handoff_v4')
EXPERIMENT = 'phase3b_kaggle_v1_20261122'
REGISTRY = Path('reports/weather_ai/baselines/phase3_frozen_v1_20261122/baseline_registry.json')
P2 = Path('reports/weather_ai/phase2/phase2_kaggle_v2_20261122')
P2B = Path('reports/weather_ai/phase2b/phase2b_kaggle_v1_20261122')
P2C = Path('reports/weather_ai/phase2c/phase2c_kaggle_v1_20261122')
P3 = Path('reports/weather_ai/phase3/phase3_kaggle_v1_20261122')
PILOT = Path('data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122')
CANONICAL = Path('data/weather/research/era5_state') / base.DATASET
CHANNELS = ['2t', '2d', '10u', '10v', 'tp', 'ssr', 'str']
UNITS = ['K', 'K', 'm s-1', 'm s-1', 'mm/6h', 'J m-2/6h', 'J m-2/6h']
PRIMARY = ['B0', 'B0D', 'B1', 'B2', 'TCN_mean', 'RAW_deaccumulated', 'RAW_processed']
GROUPS = {'6-24h': (0, 4), 'day2-3': (4, 12), 'day4-7': (12, 28), 'day8-15': (28, 60), '360h': (59, 60)}
MODEL_ORDER = PRIMARY + ['R2','S1','S2','S3','R3_median','R1','Phase2C','P0','P1_replay','P1_frozen','P1_selected','P3_selected','B1_probability']
# Fixed tab20 palette: a model must have the SAME color on every target panel.
MODEL_COLORS = dict(zip(MODEL_ORDER, ['#1f77b4','#aec7e8','#ff7f0e','#ffbb78','#2ca02c','#98df8a','#d62728','#ff9896',
    '#9467bd','#c5b0d5','#8c564b','#c49c94','#e377c2','#f7b6d2','#7f7f7f','#c7c7c7','#bcbd22','#dbdb8d','#17becf','#9edae5']))
CODE = [FOLDER/'pipeline.py', FOLDER/'config.json', FOLDER/'PROTOCOL.md', FOLDER/'ROADMAP.md',
        FOLDER/'requirements_kaggle.txt', Path('kaggle/weather_ai/phase2/pipeline.py'),
        Path('pipelines/weather/early_benchmark.py'), Path('pipelines/weather/multilevel_readiness.py'),
        Path('tests/test_weather_ai_phase3b.py')]


def table(path, rows, columns=None):
    import pandas as pd
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=columns).to_csv(path, index=False, float_format='%.15g')


def environment():
    return dict(at_utc=base.stamp(), report_date='2026-11-22', timezone='Asia/Saigon',
        python=sys.version, executable=sys.executable, platform=platform.platform(), command=sys.argv,
        packages=dict(sorted((d.metadata['Name'], d.version) for d in importlib.metadata.distributions() if d.metadata['Name'])),
        historical_build_environment='NOT_AVAILABLE here; see original experiment snapshots')


def identity_hash(mask, hours):
    """Hash exact C-order case keys plus the ordered origin hours, not array shape alone."""
    import numpy as np
    h = hashlib.sha256(np.asarray(hours, dtype='<i8').tobytes())
    h.update(np.asarray(np.flatnonzero(mask), dtype='<i8').tobytes())
    return h.hexdigest()


def ratio(n, d):
    return float(n / d) if d else None


def orient_pair(first, second):
    """One fixed orientation: climatology baseline first priority, then RAW.

    In particular RAW vs B1 must remain in skill-versus-climatology tables;
    AI vs RAW still uses RAW as baseline. This never depends on measured loss.
    """
    priority={'B1':0,'RAW_deaccumulated':1,'RAW_processed':2,'B0D':3,'B0':4,'B2':5,'TCN_mean':6}
    return (second,first) if priority.get(first,99)<priority.get(second,99) else (first,second)


def continuous(y, p):
    import numpy as np
    y = np.asarray(y, dtype=float); p = np.asarray(p, dtype=float)
    if not len(y): return dict(N=0, MAE=None, RMSE=None, Bias=None)
    if not (np.isfinite(y).all() and np.isfinite(p).all()): raise ValueError('Unmasked nonfinite metric input')
    e = p-y
    return dict(N=len(y), MAE=float(np.abs(e).mean()), RMSE=float(np.sqrt(np.square(e).mean())), Bias=float(e.mean()))


def contingency(y, decision):
    import numpy as np
    y = np.asarray(y, dtype=bool); d = np.asarray(decision, dtype=bool)
    h = int((y & d).sum()); m = int((y & ~d).sum()); f = int((~y & d).sum()); c = int((~y & ~d).sum())
    n = h+m+f+c; rand = (h+m)*(h+f)/n if n else 0
    return dict(N=n, hits=h, misses=m, false_alarms=f, correct_negatives=c,
        POD=ratio(h,h+m), FAR=ratio(f,h+f), CSI=ratio(h,h+m+f), ETS=ratio(h-rand,h+m+f-rand))


def block_ci(hours, sums, counts, block_days, repetitions, seed):
    """Calendar moving-block bootstrap, including empty days; ratio of summed cases.

    sums/counts already aggregate ALL paired grid/lead cases per origin. Never
    bootstrap grid rows. Trim to original calendar length; retain gaps as empty.
    """
    import numpy as np
    hours=np.asarray(hours, dtype=np.int64); sums=np.asarray(sums, float); counts=np.asarray(counts, float)
    if not counts.sum(): return dict(low=None, high=None, available_replicates=0, calendar_days=0, nonempty_days=0)
    day=hours//24; span=int(day.max()-day.min()+1)
    ds=np.bincount(day-day.min(),weights=sums,minlength=span); dn=np.bincount(day-day.min(),weights=counts,minlength=span)
    if span < block_days: return dict(low=None, high=None, available_replicates=0, calendar_days=span, nonempty_days=int((dn>0).sum()))
    rng=np.random.default_rng(seed); values=[]
    cs=np.r_[0,np.cumsum(ds)];cn=np.r_[0,np.cumsum(dn)]
    blocks=int(np.ceil(span/block_days)); lengths=np.full(blocks,block_days,dtype=int)
    lengths[-1]=span-(blocks-1)*block_days
    for begin in range(0,repetitions,256):
        starts=rng.integers(0,span-block_days+1,size=(min(256,repetitions-begin),blocks))
        den=(cn[starts+lengths]-cn[starts]).sum(axis=1)
        num=(cs[starts+lengths]-cs[starts]).sum(axis=1)
        values.extend((num[den>0]/den[den>0]).tolist())
    return dict(low=float(np.quantile(values,.025)) if values else None,
        high=float(np.quantile(values,.975)) if values else None, available_replicates=len(values),
        calendar_days=span, nonempty_days=int((dn>0).sum()))


def masks_for(reference, points):
    import numpy as np
    finite=np.isfinite(reference); masks={n:finite & np.isfinite(p) for n,p in points.items()}
    common=np.logical_and.reduce([masks[n] for n in PRIMARY])
    balanced=np.broadcast_to(common.reshape(len(reference),-1).all(axis=1)[:,None,None,None], common.shape).copy()
    return masks, dict(union=np.logical_or.reduce(list(masks.values())), intersection=common, balanced_complete=balanced)


def cohort_rows(reference, points, hours, split):
    import numpy as np
    masks, cohorts=masks_for(reference,points); rows=[]
    for name,m in {**{'model:'+n:v for n,v in masks.items()}, **cohorts}.items():
        for t,target in enumerate(CHANNELS):
            q=m[:,:,t,:]; present=q.reshape(len(hours),-1).any(axis=1)
            rows.append(dict(split=split,cohort=name,target=target,cases=int(q.sum()),origins=int(present.sum()),
                complete_origins=int(q.reshape(len(hours),-1).all(axis=1).sum()),
                excluded_cases=int(q.size-q.sum()),universe_cases=q.size,cohort_sha256=identity_hash(m,hours),
                status='VERIFIED',unit=UNITS[t],origin_cycle='00Z',independent_sample_count=None,
                independence_reason='overlapping leads/grid/origins correlated; counts are cases, not iid observations'))
    return rows, masks, cohorts


def raw_grib_fixture(track, out):
    """Bounded independent numeric reopen: one fixed issue, tp/ssr, leads6/12.

    This is adapter validation, never a forecast performance metric.
    """
    import eccodes as ec
    import numpy as np
    import pandas as pd
    rel=Path('data/raw/tigge/historical/year=2025/month=01/tigge_20250115_20250121_surface.grib2')
    inventory=pd.read_csv(ROOT/'reports/weather_ai/data_inventory.csv',keep_default_na=False).set_index('path')
    path=track(rel,inventory.loc[rel.as_posix(),'sha256']);messages={};rows=[]
    with path.open('rb') as stream:
        while True:
            offset=stream.tell();g=ec.codes_grib_new_from_file(stream)
            if g is None:break
            try:
                name=ec.codes_get(g,'shortName');end=int(ec.codes_get(g,'endStep'))
                if ec.codes_get(g,'dataDate')!=20250116 or ec.codes_get(g,'dataTime')!=0 or name not in ['tp','ssr'] or end not in [6,12]:continue
                meta={k:ec.codes_get(g,k) for k in ['startStep','endStep','stepType','units','number','packingError','packingType','bitsPerValue','numberOfPoints']}
                if meta['stepType']!='accum' or meta['number']!=0 or meta['startStep']!=0:raise ValueError('Unexpected fixed GRIB contract')
                key=(name,end)
                if key in messages:raise ValueError('Duplicate GRIB fixture message')
                messages[key]=(meta,ec.codes_get_values(g),ec.codes_get_array(g,'latitudes'),ec.codes_get_array(g,'longitudes'),offset)
            finally:ec.codes_release(g)
    gold=Path('data/training/tigge_era5_correction/year=2025/month=01/training_rows.parquet');track(gold,inventory.loc[gold.as_posix(),'sha256'])
    frame=pd.read_parquet(ROOT/gold,columns=['run_time_utc','lead_time_hours','latitude','longitude','target','source_deaccumulated_raw_value','tigge_value'])
    for name in ['tp','ssr']:
        for end in [6,12]:
            meta,values,lats,lons,offset=messages[(name,end)]
            if name=='tp' and meta['units']=='kg m**-2':multiplier=1.
            elif name=='tp' and meta['units']=='m':multiplier=1000.
            elif name=='ssr' and meta['units']=='J m**-2':multiplier=1.
            else:raise ValueError('Unverified GRIB unit conversion')
            raw=values*multiplier
            if end==12:
                prev=messages[(name,6)]
                if not np.array_equal(prev[2],lats) or not np.array_equal(prev[3],lons) or prev[0]['units']!=meta['units']:raise ValueError('Cross-message grid/unit mismatch')
                raw=raw-prev[1]*multiplier
            subset=frame[(frame.run_time_utc==pd.Timestamp('2025-01-16',tz='UTC'))&(frame.target==name)&(frame.lead_time_hours==end)]
            if len(subset)!=18:raise ValueError('GRIB fixture Gold support')
            for r in subset.itertuples():
                ids=np.flatnonzero((lats==r.latitude)&(lons==r.longitude))
                if len(ids)!=1:raise ValueError('GRIB exact fixture grid')
                actual=float(raw[ids[0]]);delta=abs(actual-r.source_deaccumulated_raw_value)
                if delta>1e-10*max(1,abs(actual)):raise ValueError('GRIB deaccumulated raw differs from saved Gold')
                rows.append(dict(issue='2025-01-16T00:00:00Z',lead_hours=end,target=name,latitude=r.latitude,longitude=r.longitude,
                    source_grib=rel.as_posix(),source_sha256=base.sha(path),message_offset=offset,raw_unit=meta['units'],
                    step_type=meta['stepType'],start_step=meta['startStep'],end_step=meta['endStep'],unit_multiplier=multiplier,
                    interval_start_lead=end-6,independent_raw=actual,saved_raw=r.source_deaccumulated_raw_value,
                    existing_processed=r.tigge_value,abs_adapter_difference=delta,current_packing_error=meta['packingError'],
                    previous_packing_error=messages[(name,6)][0]['packingError'] if end==12 else None,
                    packing_type=meta['packingType'],bits_per_value=meta['bitsPerValue'],status='VERIFIED'))
    table(out,rows)
    return dict(status='VERIFIED',values=len(rows),scope='one fixed issue; tp/ssr leads6/12 exact grid, not full archive numeric reconstruction')


def prepare(output=ROOT/UPLOAD):
    """Hash originals, rebuild adapters from source, subset/copy frozen arrays only."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq
    from pipelines.weather import early_benchmark as early
    from pipelines.weather.era5_state_dataset import protection_guard
    output=Path(output).resolve()
    if not output.is_relative_to(ROOT) or output.exists(): raise ValueError('Use a new workspace upload path')
    report=ROOT/REPORT
    if report.exists(): raise FileExistsError('Preparation report is immutable; version paths before another run')
    output.mkdir(parents=True); report.mkdir(parents=True); payload=output/'payload'; payload.mkdir()
    guard=protection_guard(ROOT); pilot_before=base.files(ROOT/PILOT)
    if base.read(ROOT/PILOT/'acquisition_state.json')['status']!='PAUSED_WAITING_FOR_CDS': raise ValueError('Pilot must remain paused')
    inputs={}; evidence=[]
    def track(path, expected=None):
        p=ROOT/path; info=dict(bytes=p.stat().st_size,sha256=base.sha(p))
        if expected and info['sha256']!=expected: raise ValueError('Frozen original changed: '+str(path))
        inputs[str(Path(path).as_posix())]=info
        return p
    def copy(path, dest=None, expected=None):
        p=track(path,expected); d=payload/(dest or path); d.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(p,d)
    try:
        log=ROOT/'.runtime/weather_ai_kaggle/phase3b_local_tests.log'
        if not log.is_file() or ' failed' in log.read_text(encoding='utf-8') or ' passed' not in log.read_text(encoding='utf-8'):
            raise ValueError('Run lightweight local-tests first')
        # Every original imported file is hashed, not merely its receipt. No code/weights loaded.
        for folder in (P2,P2B,P2C,P3):
            m=base.read(track(folder/'experiment_manifest.json'))
            receipt=base.read(track(folder/'import_receipt.json'))
            if receipt.get('status')!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Original result not accepted: '+str(folder))
            for n,i in m['files'].items(): track(folder/base.safe_name(n),i['sha256'])
            copy(folder/'experiment_manifest.json',Path('sources/originals')/folder.name/'experiment_manifest.json')
            for n in ('import_receipt.json','methods_report.md','results_report.md','config.json','environment.json','prediction_schema.json','selection_lock.json'):
                if (ROOT/folder/n).is_file():copy(folder/n,Path('sources/originals')/folder.name/n)
        cm=base.read(track(CANONICAL/'manifest.json',base.DATA_HASH))
        for n,i in cm['files'].items():track(CANONICAL/n,i['sha256'])
        copy(CANONICAL/'schema.json','data/schema.json');copy(CANONICAL/'manifest.json','sources/canonical_manifest.json')
        frozen=base.read(track(REGISTRY));copy(REGISTRY,'sources/frozen_registry.json')
        # A fresh source scan, not copying the previous readiness counts.
        scan=early.run({},report,'source_recheck_v1')
        for p in scan.iterdir():
            if p.is_file():copy(p.relative_to(ROOT),Path('sources/readiness')/p.name)
        evidence.append(dict(item='independent GRIB fixture',**raw_grib_fixture(track,payload/'sources/raw_grib_fixture.csv')))
        manifests={folder:base.read(ROOT/folder/'experiment_manifest.json') for folder in (P2,P2B,P2C,P3)}
        def original(folder,name):
            return track(folder/name,manifests[folder]['files'][name]['sha256'])
        schema=base.read(ROOT/CANONICAL/'schema.json'); registry=[]; coverage=[]; raw_lineage=[]; exclusions=[]
        prediction_schema=base.read(ROOT/P3/'prediction_schema.json')
        if any(prediction_schema[k]!=schema[k] for k in ['channels','units','latitude','longitude']):raise ValueError('Frozen model/canonical spatial and unit contract differs')
        windows=pd.read_parquet(ROOT/CANONICAL/'windows.parquet');w=windows[(windows.L==28)&(windows.H==60)]
        intervals={s:(int(x.origin_hour.min())+6,int(x.origin_hour.max())+360) for s,x in w.groupby('split')}
        if intervals['train'][1]>=intervals['validation'][0] or intervals['validation'][1]>=intervals['test'][0]:raise ValueError('Cross-split labels overlap')
        table(payload/'sources/split_purge_audit.csv',[dict(split=s,first_label_hour=a,last_label_hour=b,status='VERIFIED',
            history_overlap='observed history permitted',purge_origin_hours=360,random_split=False) for s,(a,b) in intervals.items()])
        for split,start,end in [('validation','2024-01-16','2025-01-01'),('test','2025-01-16','2026-07-01')]:
            origins=pd.read_parquet(original(P3,f'predictions/origins_{split}.parquet'))
            allhours=origins.origin_hour.to_numpy(dtype=np.int64); select=allhours%24==0
            for folder in [P2,P2B,P2C]:
                other=pd.read_parquet(original(folder,f'predictions/origins_{split}.parquet')).origin_hour.to_numpy(dtype=np.int64)
                if not np.array_equal(allhours,other):raise ValueError('Frozen prediction origin order differs: '+str(folder))
            sub=origins[select].reset_index(drop=True); hours=sub.origin_hour.to_numpy(dtype=np.int64)
            sub.to_parquet(payload/f'data/origins_{split}.parquet',index=False)
            n=len(sub); shape=(n,60,7,18)
            def save_array(name,a,task,source, target=None):
                dest=payload/f'data/{name}__{split}.npy'; np.save(dest,a,allow_pickle=False)
                if split=='test':registry.append(dict(model=name,task=task,target=target,source=str(source),
                    version=str(source).split('/predictions/')[0],shape=list(a.shape),dtype=str(a.dtype),
                    source_sha256=inputs.get(str(source),{}).get('sha256'),
                    status='VERIFIED' if name!='MOS_V14_quarantined' else 'NOT_AVAILABLE',
                    scoring_enabled=name!='MOS_V14_quarantined',available_at=None))
            refinfo=frozen['files'][f'phase3_frozen/reference_{split}.npy']
            ref=np.load(track(refinfo['source'],refinfo['sha256']),mmap_mode='r',allow_pickle=False)[select].copy()
            save_array('reference',ref,'reference',refinfo['source'])
            points={}
            for name in ['B0','B0D','B1','B2']:
                i=frozen['files'][f'phase3_frozen/point/{name}__{split}.npy']
                a=np.load(track(i['source'],i['sha256']),mmap_mode='r',allow_pickle=False)
                if a.shape!=(len(allhours),60,7,18):raise ValueError('Point contract shape')
                points[name]=a[select].copy();save_array(name,points[name],'point',i['source'])
            p=original(P3,f'predictions/TCN_ensemble__{split}.npy')
            points['TCN_mean']=np.load(p,mmap_mode='r',allow_pickle=False)[select].copy()
            save_array('TCN_mean',points['TCN_mean'],'point',p.relative_to(ROOT))
            raw=np.full(shape,np.nan,dtype=np.float64);proc=raw.copy();seen=np.zeros(shape,dtype=np.uint8)
            qflags=np.zeros(shape,dtype=bool);bounds=np.full(shape,np.nan,dtype=float)
            for p in sorted((ROOT/early.GOLD).glob('year=*/month=*/training_rows.parquet')):
                ym=p.parent.parent.name.split('=')[1]+'-'+p.parent.name.split('=')[1]
                if ym<start[:7] or ym>end[:7]:continue
                track(p.relative_to(ROOT))
                cols=['run_time_utc','valid_time_utc','lead_time_hours','latitude','longitude','target','field_kind',
                    'tigge_value','era5_value','source_deaccumulated_raw_value','source_accumulation_qc',
                    'source_physical_constraint_applied','source_packing_error_bound','source_packing_type_current',
                    'source_packing_type_previous','source_packing_error_current','source_packing_error_previous']
                df=pd.read_parquet(p,columns=cols);df=df[(df.run_time_utc>=pd.Timestamp(start,tz='UTC'))&(df.run_time_utc<pd.Timestamp(end,tz='UTC'))]
                keys,match,ti,ih,vh=early.key_adapter(df,hours,schema)
                good,checks=early.reference_check(ref,df.era5_value.to_numpy()[match],keys,ti[match])
                if not good.all():raise ValueError('Reference mismatch during independent payload build')
                expected=np.where(df.target.isin(['tp','ssr','str']),'accumulated_6h','instantaneous')
                if not np.array_equal(expected,df.field_kind.to_numpy()):raise ValueError('Interval semantics mismatch')
                np.add.at(seen.reshape(-1),keys,1)
                raw.reshape(-1)[keys]=df.source_deaccumulated_raw_value.to_numpy()[match]
                proc.reshape(-1)[keys]=df.tigge_value.to_numpy()[match]
                qflags.reshape(-1)[keys]=df.source_physical_constraint_applied.fillna(False).astype(bool).to_numpy()[match]
                bounds.reshape(-1)[keys]=df.source_packing_error_bound.to_numpy()[match]
                # Retain all matched source QC/packing rows and reversible canonical key.
                line=df.loc[match].drop(columns=['run_time_utc','valid_time_utc','latitude','longitude','target','tigge_value','era5_value','source_deaccumulated_raw_value']).copy()
                line['flat_case_key']=keys;line['source_file']=p.relative_to(ROOT).as_posix()
                raw_lineage.append((split,line))
                exclusions.append(dict(split=split,source=p.relative_to(ROOT).as_posix(),native_rows=len(df),
                    matched_00Z_keys=len(keys),unmatched_frozen_origin_rows=int((~match).sum()),reason='outside frozen AI 00Z origin universe; not imputed'))
            if (seen>1).any():raise ValueError('Duplicate exact Gold case')
            # Cross-check new scan counts/masks against fresh readiness arrays, not fixed constants.
            with np.load(scan/f'case_masks_{split}.npz',allow_pickle=False) as z:
                if not np.array_equal(seen>0,z['raw_unconstrained_valid'][select]):raise ValueError('Source rebuild differs from readiness')
            points['RAW_deaccumulated']=raw;points['RAW_processed']=proc
            for name,a in [('RAW_deaccumulated',raw),('RAW_processed',proc)]:save_array(name,a,'point',early.GOLD)
            np.savez_compressed(payload/f'data/raw_qc_{split}.npz',physical_constraint=qflags,packing_bound=bounds)
            rows,masks,cohorts=cohort_rows(ref,points,hours,split);coverage.extend(rows)
            np.savez_compressed(payload/f'data/cohorts_{split}.npz',**cohorts)
            # Compatible single-target outputs, all native axes explicitly checked.
            for name,folder,file,task,target in [
                ('R2',P2B,'R2','point_single','tp'),('S2',P2B,'S2','point_single','ssr'),('S3',P2B,'S3','point_single','ssr'),
                ('R3_quantile',P2B,'R3_quantile','quantile','tp'),('R1',P2B,'R1_probability','probability','tp'),
                ('B1_probability',P2,'B1_rain_probability','probability','tp')]:
                p=original(folder,f'predictions/{file}__{split}.npy');a=np.load(p,mmap_mode='r',allow_pickle=False)
                tail=(60,18,4) if task in ('quantile','probability') else (60,18)
                if a.shape!=(len(allhours),)+tail:raise ValueError('Task axis contract '+name+str(a.shape))
                save_array(name,a[select].copy(),task,p.relative_to(ROOT),target)
            i=frozen['files'][f'phase3_frozen/probability/Phase2C_selected__{split}.npy']
            a=np.load(track(i['source'],i['sha256']),mmap_mode='r',allow_pickle=False)
            if a.shape!=(len(allhours),60,18,4):raise ValueError('Phase2C probability axis')
            save_array('Phase2C',a[select].copy(),'probability',i['source'],'tp')
            for name in ['P0','P1_replay','P1_frozen','P1_selected','P3_selected']:
                i=frozen['files'][f'phase3_frozen/policy/{name}__{split}.npy']
                a=np.load(track(i['source'],i['sha256']),mmap_mode='r',allow_pickle=False)
                if a.shape!=(len(allhours),60,18,4):raise ValueError('Policy axis '+name+str(a.shape))
                save_array(name,a[select].copy(),'decision',i['source'],'tp')
            # S1 is a locked deterministic postprocess of frozen B2 SSR, not refitting.
            save_array('S1',np.maximum(points['B2'][:,:,5,:],0),'point_single','Phase2B locked max(B2_ssr,0)','ssr')
            if split=='test':
                p=track(early.V14/'candidate_test_predictions.parquet');mos=np.full(shape,np.nan,dtype=float)
                used=np.zeros(shape,dtype=np.uint8)
                for batch in pq.ParquetFile(p).iter_batches(batch_size=131072,columns=['run_time_utc','valid_time_utc','lead_time_hours','latitude','longitude','target','era5_value','candidate_amount']):
                    d=batch.to_pandas();keys,match,ti,_,_=early.key_adapter(d,hours,schema)
                    good,_=early.reference_check(ref,d.era5_value.to_numpy()[match],keys,ti[match])
                    if not good.all():raise ValueError('MOS reference mismatch')
                    np.add.at(used.reshape(-1),keys,1);mos.reshape(-1)[keys]=d.candidate_amount.to_numpy()[match]
                if (used>1).any():raise ValueError('Duplicate MOS case')
                save_array('MOS_V14_quarantined',mos,'point',p.relative_to(ROOT))
                evidence.append(dict(item='MOS V14 release-specific scientific comparison',status='NOT_AVAILABLE',
                    cases=int(np.isfinite(mos).sum()),reason='historical table aligned; six weights match release; generation receipt missing; quarantined, never scored as current V14'))
            evidence.append(dict(item=split+' source counts',status='VERIFIED',ai_all_cycle_origins=len(allhours),
                ai_00Z_origins=n,matched_raw_cases=int((seen>0).sum()),
                raw_matched_origins=int((seen>0).reshape(n,-1).any(axis=1).sum()),
                balanced_complete_origins=int(cohorts['balanced_complete'].reshape(n,-1).all(axis=1).sum())))
        for split in ('validation','test'):
            pd.concat([d for s,d in raw_lineage if s==split],ignore_index=True).to_parquet(payload/f'data/raw_lineage_{split}.parquet',index=False)
        base.write(payload/'model_registry.json',dict(models=registry,thresholds=[.1,1,5,10],quantiles=[.1,.5,.9,.95],
            case_contract='C order [origin00Z,60,7,18]; valid=origin+lead; prior6h accum last3; exact grid; canonical ERA5 reference',
            available_at=None,operational_replay=False,TCN_mean='point arithmetic3seed mean, not atmospheric ensemble'))
        table(payload/'cohort_coverage.csv',coverage);table(payload/'exclusions.csv',exclusions)
        base.write(payload/'preparation_evidence.json',evidence)
        for p in CODE+[FOLDER/'README_KAGGLE.md',FOLDER/'weather_ai_phase3b.ipynb',Path('AGENTS.md'),Path('README.md'),
            Path('docs/weather/WEATHER_AI_RESEARCH_REPORTING.md'),Path('reports/weather_ai/research_plan.md'),
            Path('reports/weather_ai/data_readiness_audit.md'),Path('reports/weather_ai/data_inventory.csv'),
            Path('reports/weather_ai/variable_coverage.csv'),Path('reports/weather_ai/model_feasibility.md'),
            Path('pipelines/weather/ecmwf_grib.py'),Path('configs/weather_contract.yaml'),
            Path('training/weather_baseline_benchmark/features.py'),Path('configs/weather_model_release.json'),
            Path('reports/weather_ai/phase1')/base.DATASET/'dataset_report.md',
            Path('reports/weather_ai/phase4a/phase4a_readiness_v4_20261122/results_report.md'),
            Path('reports/weather_ai/phase4a1/phase4a1_pilot_v1_20261122/progress_report.md')]: copy(p)
        for folder in (Path('reports/weather_ai/phase2b_reviews')/P2B.name,Path('reports/weather_ai/phase2c_reviews')/P2C.name,Path('reports/weather_ai/phase3_reviews')/P3.name):
            copy(folder/'results_interpretation.md')
        copy(log.relative_to(ROOT),'sources/local_preparation_tests.log')
        for p in log.parent.glob('phase3b_local_tests_attempt*_failed.log'):copy(p.relative_to(ROOT),Path('sources')/p.name)
        base.write(payload/'sources/input_hashes.json',inputs)
        base.write(payload/'sources/preparation_environment.json',environment())
        if protection_guard(ROOT)!=guard or base.files(ROOT/PILOT)!=pilot_before:raise ValueError('Protected production/pilot changed')
        base.write(payload/'sources/protection_guard.json',dict(production=guard,pilot=pilot_before,status='VERIFIED',pilot_state='PAUSED_WAITING_FOR_CDS'))
        base.write(payload/'dataset_upload_manifest.json',dict(status='PREPARED_FOR_KAGGLE',phase='3B',experiment_id=EXPERIMENT,handoff_version=HANDOFF_VERSION,
            dataset=base.DATASET,at=base.stamp(),config_sha256=base.sha(payload/CONFIG),files=base.files(payload),numerical_results='NOT_AVAILABLE'))
        base.check_files(payload,base.read(payload/'dataset_upload_manifest.json')['files'],'dataset_upload_manifest.json')
        info=base.archive(payload,output/'weather_ai_phase3b_input.zip');base.write(output/'zip_checksum.json',info)
        for n in ['cohort_coverage.csv','exclusions.csv','preparation_evidence.json','model_registry.json']:
            shutil.copy2(payload/n,report/n)
        base.write(report/'config.json',base.read(ROOT/CONFIG));base.write(report/'environment.json',environment())
        shutil.copy2(ROOT/FOLDER/'PROTOCOL.md',report/'benchmark_protocol.md');shutil.copy2(ROOT/FOLDER/'ROADMAP.md',report/'ROADMAP.md')
        text='\n\n'+(ROOT/FOLDER/'ROADMAP.md').read_text(encoding='utf-8')
        (report/'methods_report.md').write_text((ROOT/FOLDER/'PROTOCOL.md').read_text(encoding='utf-8'),encoding='utf-8')
        (report/'results_report.md').write_text('# Phase 3B preparation\n\nVERIFIED: original file hashes, exact adapters, units/interval contract and frozen 00Z inputs; see preparation_evidence.json and cohort_coverage.csv.\n\n'+
            json.dumps(evidence,ensure_ascii=False,indent=2)+'\n\nNOT_AVAILABLE: forecast metrics/CI/PNG, Kaggle evaluation not run. MOS V14 formal comparison blocked by missing prediction-generation receipt; historical arrays retained quarantined. No models trained or loaded.\n\nGO: Kaggle frozen-forecast benchmark execution. Phase3B remains PREPARED_FOR_KAGGLE, not completed. NO-GO: production, operational/15-day skill claims, Phase4B training with missing data. Phase4A.1 remains paused.\n'+text,encoding='utf-8')
        table(report/'model_comparison.csv',[dict(status='NOT_AVAILABLE',reason='Kaggle evaluation pending; no local forecasting metrics')])
        table(report/'metric_dictionary.csv',metric_dictionary())
        shutil.copy2(payload/'cohort_coverage.csv',report/'processing_metrics.csv')
        table(report/'limitations.csv',[dict(item='forecast metrics / PNG / CI',status='NOT_AVAILABLE',reason='Kaggle run pending; local preparation only'),
            dict(item='MOS V14 formal comparison',status='NOT_AVAILABLE',reason='prediction-generation receipt missing; exact aligned arrays quarantined'),
            dict(item='operational replay',status='NOT_AVAILABLE',reason='actual historical available_at missing; final ERA5 initialization')])
        (report/'figures').mkdir()
        (report/'figures/README.md').write_text('NOT_AVAILABLE: figures are generated from real metric CSV only on Kaggle. No local batch rendering or illustrative result images.\n',encoding='utf-8')
        table(report/'figure_index.csv',[dict(status='NOT_AVAILABLE',reason='Kaggle execution pending; 13 PNG figures in 11 families implemented')])
        base.write(report/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',phase='3B',archive=info,input_manifest_sha256=base.sha(payload/'dataset_upload_manifest.json'),
            outputs=base.files(report),original_input_hashes=inputs))
        return dict(status='PREPARED_FOR_KAGGLE',archive=info,evidence=evidence)
    except BaseException:
        base.write(report/'failed_preparation.json',dict(status='FAILED',at=base.stamp(),traceback=traceback.format_exc()));raise


def metric_dictionary():
    definitions=[('MAE','mean(abs(forecast-reference))','target unit','lower'),
        ('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower'),
        ('Bias','mean(forecast-reference)','target unit','positive = forecast higher'),
        ('MAE_skill','1-MAE_model/MAE_named_baseline','1','higher; denominator zero unavailable'),
        ('MSE_skill','1-MSE_model/MSE_named_baseline','1','higher; denominator zero unavailable'),
        ('POD','hits/(hits+misses)','1','higher'),('FAR','false_alarms/(hits+false_alarms)','1','lower'),
        ('CSI','hits/(hits+misses+false_alarms)','1','higher'),
        ('ETS','(hits-random)/(hits+misses+false_alarms-random); random=(hits+misses)*(hits+false_alarms)/N','1','higher'),
        ('Brier','mean((probability-event)^2)','1','lower'),
        ('Brier_skill','1-Brier_model/Brier_B1_probability','1','higher'),
        ('ECE','sum_bin(N_bin/N*abs(mean_p-event_frequency))','1','lower; 10 fixed bins'),
        ('quantile_coverage','mean(reference<=forecast_quantile)','1','compare nominal q; zero atom caveat'),
        ('pinball','mean(max(q*(y-p),(q-1)*(y-p)))','mm/6h','lower'),
        ('paired_MAE_difference','MAE_model-MAE_baseline on exact paired cases','target unit','negative favors model'),
        ('paired_MSE_difference','MSE_model-MSE_baseline on exact paired cases','target unit squared','negative favors model'),
        ('paired_Brier_difference','Brier_model-Brier_baseline on exact paired cases','1','negative favors model')]
    return [dict(metric=n,formula=f,unit=u,direction=d,aggregation='equal valid cases; unweighted 18-grid; counts not iid',
        empty_denominator='numeric blank + NOT_AVAILABLE',split='validation/test',cohort='explicit per row',version=EXPERIMENT) for n,f,u,d in definitions]


def load_split(root, split):
    import numpy as np
    import pandas as pd
    root=Path(root); schema=base.read(root/'data/schema.json')
    hours=pd.read_parquet(root/f'data/origins_{split}.parquet').origin_hour.to_numpy(dtype=np.int64)
    if not len(hours) or len(set(hours))!=len(hours) or np.any(hours%24) or np.any(np.diff(hours)<=0):raise ValueError('Frozen ordered 00Z identities required')
    ref=np.load(root/f'data/reference__{split}.npy',mmap_mode='r',allow_pickle=False)
    if ref.shape!=(len(hours),60,7,18) or not np.isfinite(ref).all():raise ValueError('Reference shape/finite contract')
    points={n:np.load(root/f'data/{n}__{split}.npy',mmap_mode='r',allow_pickle=False) for n in PRIMARY}
    if any(p.shape!=ref.shape for p in points.values()):raise ValueError('Point shape')
    rows,masks,cohorts=cohort_rows(ref,points,hours,split)
    with np.load(root/f'data/cohorts_{split}.npz',allow_pickle=False) as locked:
        if any(not np.array_equal(v,locked[k]) for k,v in cohorts.items()):raise ValueError('Locked cohort mismatch')
    return schema,hours,ref,points,masks,cohorts,rows


def evaluate_tables(root, out, cfg):
    """Pure evaluator; orchestration guards real data with require_kaggle().

    Tests use only tiny synthetic helper fixtures; this function is never called
    for real local weather data by prepare, verify, import or local-tests.
    """
    import numpy as np
    import pandas as pd
    import itertools
    root=Path(root);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    summary=[];detail=[];coverage=[];pairs=[];uncertainty=[];rain=[];brier=[];reliability=[];quantile=[]
    intensity=[];rawdiff=[];ranges=[];errors=[];operational=[];paircoverage=[]
    thresholds=cfg['rain_thresholds_mm_6h']; seed=cfg['bootstrap_seed']; ci_number=0
    for split in cfg['splits']:
        print('Evaluate frozen forecasts:',split,flush=True)
        schema,hours,ref,points,masks,cohorts,rows=load_split(root,split);coverage.extend(rows)
        dates=pd.to_datetime(hours,unit='h',utc=True);month=dates.strftime('%Y-%m').to_numpy()
        season=np.array(['DJF' if m in (12,1,2) else 'MAM' if m in (3,4,5) else 'JJA' if m in (6,7,8) else 'SON' for m in dates.month])
        # Single-target candidates leave other channels absent, never copied from another model.
        for name,target in [('R2',4),('S1',5),('S2',5),('S3',5)]:
            a=np.load(root/f'data/{name}__{split}.npy',allow_pickle=False)
            if a.shape!=(len(hours),60,18):raise ValueError('Single-target shape')
            p=np.full(ref.shape,np.nan);p[:,:,target,:]=a;points[name]=p
            masks[name]=np.isfinite(ref)&np.isfinite(p)
        q=np.load(root/f'data/R3_quantile__{split}.npy',allow_pickle=False)
        if q.shape!=(len(hours),60,18,4):raise ValueError('Quantile shape')
        if not np.isfinite(q).all() or np.any(np.diff(q,axis=-1)<-1e-6):raise ValueError('Invalid quantile order')
        p=np.full(ref.shape,np.nan);p[:,:,4,:]=q[:,:,:,1];points['R3_median']=p;masks['R3_median']=np.isfinite(p)&np.isfinite(ref)
        for name in ['R2','S1','S2','S3','R3_median']:
            for t in np.flatnonzero(masks[name].any(axis=(0,1,3))):
                coverage.append(dict(split=split,cohort='model:'+name,target=CHANNELS[t],cases=int(masks[name][:,:,t,:].sum()),
                    origins=len(hours),complete_origins=len(hours),excluded_cases=0,universe_cases=len(hours)*60*18,
                    cohort_sha256=identity_hash(masks[name],hours),status='VERIFIED',unit=UNITS[t],origin_cycle='00Z',
                    independent_sample_count=None,independence_reason='correlated case counts'))
        for model,p in points.items():
            for t,target in enumerate(CHANNELS):
                native=masks[model][:,:,t,:]
                if not native.any():continue
                vals=np.asarray(p[:,:,t,:][native],float);ys=np.asarray(ref[:,:,t,:][native],float)
                ranges.append(dict(split=split,model=model,target=target,unit=UNITS[t],N=len(vals),min_forecast=float(vals.min()),max_forecast=float(vals.max()),
                    min_reference=float(ys.min()),max_reference=float(ys.max()),negative_forecasts=int((vals<0).sum()),status='EXPERIMENTAL',
                    cohort='model_native_00Z',version=EXPERIMENT))
                for cohort,mask in [('intersection',cohorts['intersection']),('balanced_complete',cohorts['balanced_complete']),('model_native_00Z',masks[model])]:
                    m=mask[:,:,t,:]&native;hash_id=identity_hash(mask&masks[model],hours)
                    meta=dict(split=split,cohort=cohort,cohort_sha256=hash_id,model=model,target=target,unit=UNITS[t],version=EXPERIMENT,
                        status='EXPERIMENTAL',origin_cycle='00Z',time_basis='forecast origin month/season',available_at_status='NOT_AVAILABLE')
                    for group,(a,b) in GROUPS.items():
                        z=m[:,a:b,:];metrics=continuous(ref[:,a:b,t,:][z],p[:,a:b,t,:][z])
                        summary.append(dict(**meta,horizon_group=group,**metrics,status_metric='EXPERIMENTAL' if metrics['N'] else 'NOT_AVAILABLE'))
                        if cohort=='intersection' and metrics['N']:
                            e=np.asarray(p[:,a:b,t,:][z],float)-ref[:,a:b,t,:][z]
                            errors.append(dict(**meta,horizon_group=group,N=len(e),**{f'p{int(k*100):02d}':float(np.quantile(e,k)) for k in [.05,.25,.5,.75,.95]}))
                    for lead in range(60):
                        z=m[:,lead,:];v=continuous(ref[:,lead,t,:][z],p[:,lead,t,:][z])
                        detail.append(dict(**meta,dimension='lead_hours',stratum=str((lead+1)*6),**v))
                    # Full stability summaries on common support, plus native coverage disclosure.
                    if cohort!='intersection':continue
                    for dimension,labels in [('origin_month',month),('calendar_season',season)]:
                        for label in sorted(set(labels)):
                            choose=labels==label;z=m[choose];v=continuous(ref[choose,:,t,:][z],p[choose,:,t,:][z])
                            detail.append(dict(**meta,dimension=dimension,stratum=label,**v))
                    for g in range(18):
                        z=m[:,:,g];v=continuous(ref[:,:,t,g][z],p[:,:,t,g][z])
                        detail.append(dict(**meta,dimension='grid',stratum=str(g),latitude=schema['latitude'][g//3],longitude=schema['longitude'][g%3],**v))
                if t==4:
                    for group,(a,b) in GROUPS.items():
                        z=cohorts['intersection'][:,a:b,t,:]&native[:,a:b,:];y=ref[:,a:b,t,:];pred=p[:,a:b,t,:]
                        for lo,hi in [(0,.1),(.1,1),(1,5),(5,10),(10,float('inf'))]:
                            bmask=z&(y>=lo)&(y<hi)
                            intensity.append(dict(split=split,cohort='intersection',model=model,target=target,horizon_group=group,
                                reference_bin=f'[{lo},{hi})',unit=UNITS[t],**continuous(y[bmask],pred[bmask]),status='EXPERIMENTAL',version=EXPERIMENT))
                        for threshold in thresholds:
                            rain.append(dict(split=split,cohort='intersection',cohort_sha256=identity_hash(cohorts['intersection'],hours),
                                model=model,task='point_threshold',threshold_mm_6h=threshold,horizon_group=group,
                                **contingency(y[z]>=threshold,pred[z]>=threshold),unit='1',status='EXPERIMENTAL',version=EXPERIMENT))
        # All point model pairs; target masks ensure task-specific compatible cases.
        for t,target in enumerate(CHANNELS):
            eligible=[n for n in points if masks[n][:,:,t,:].any()]
            for first,second in itertools.combinations(eligible,2):
                model,baseline=orient_pair(first,second)
                mask=masks[model]&masks[baseline];hid=identity_hash(mask,hours)
                for group,(a,b) in GROUPS.items():
                    z=mask[:,a:b,t,:];N=int(z.sum())
                    if not N:continue
                    yy=ref[:,a:b,t,:];ea=np.asarray(points[model][:,a:b,t,:],float)-yy;eb=np.asarray(points[baseline][:,a:b,t,:],float)-yy
                    am=continuous(yy[z],points[model][:,a:b,t,:][z]);bm=continuous(yy[z],points[baseline][:,a:b,t,:][z])
                    meta=dict(split=split,cohort='pairwise',cohort_sha256=hid,model=model,baseline=baseline,target=target,horizon_group=group,
                        unit=UNITS[t],N=N,origins=int(z.reshape(len(hours),-1).any(axis=1).sum()),version=EXPERIMENT,status='EXPERIMENTAL')
                    pairs.append(dict(**meta,MAE_model=am['MAE'],MAE_baseline=bm['MAE'],RMSE_model=am['RMSE'],RMSE_baseline=bm['RMSE'],
                        Bias_model=am['Bias'],Bias_baseline=bm['Bias'],MAE_difference=am['MAE']-bm['MAE'],
                        MAE_skill=1-am['MAE']/bm['MAE'] if bm['MAE'] else None,
                        MSE_skill=1-am['RMSE']**2/bm['RMSE']**2 if bm['RMSE'] else None,
                        relative_MAE_difference=ratio(am['MAE']-bm['MAE'],bm['MAE'])))
                    paircoverage.append(dict(**meta,matched_cases=N,mask_rule='finite reference and both models; no error-based selection'))
                    if split=='test':
                        for loss,diff in [('MAE',np.abs(ea)-np.abs(eb)),('MSE',ea*ea-eb*eb)]:
                            sums=np.where(z,diff,0).sum(axis=(1,2));counts=z.sum(axis=(1,2))
                            for days in cfg['bootstrap_block_days']:
                                ci_number+=1;ci=block_ci(hours,sums,counts,days,cfg['bootstrap_repetitions'],seed+ci_number)
                                uncertainty.append(dict(**meta,metric='paired_'+loss+'_difference',estimate=float(sums.sum()/counts.sum()),
                                    ci_unit=UNITS[t] if loss=='MAE' else UNITS[t]+' squared',block_days=days,
                                    repetitions=cfg['bootstrap_repetitions'],seed=seed+ci_number,**ci,
                                    multiple_comparison_adjustment='NOT_AVAILABLE; nominal exploratory CI, no confirmatory claims'))
        # Preserve processing/QC effects without changing any source value.
        with np.load(root/f'data/raw_qc_{split}.npz',allow_pickle=False) as qc:
            for t,target in enumerate(CHANNELS):
                for group,(a,b) in GROUPS.items():
                    x=np.asarray(points['RAW_deaccumulated'][:,a:b,t,:]);p=np.asarray(points['RAW_processed'][:,a:b,t,:]);y=ref[:,a:b,t,:]
                    z=np.isfinite(x)&np.isfinite(p)&np.isfinite(y)
                    x=x[z];p=p[z];y=y[z];changed=x!=p;material=x.astype(np.float32).astype(float)!=p
                    rawdiff.append(dict(split=split,target=target,horizon_group=group,unit=UNITS[t],N=len(x),
                        changed_cases=int(changed.sum()),rounding_only_cases=int((changed&~material).sum()),material_changes=int(material.sum()),
                        physical_constraint_flags=int(qc['physical_constraint'][:,a:b,t,:][z].sum()),negative_raw=int((x<0).sum()),
                        MAE_raw=continuous(y,x)['MAE'],MAE_processed=continuous(y,p)['MAE'],
                        RMSE_raw=continuous(y,x)['RMSE'],RMSE_processed=continuous(y,p)['RMSE'],
                        status='EXPERIMENTAL',version=EXPERIMENT,cohort='raw_pairwise',new_clipping=False))
        # Genuine probability/decision contracts; separate from point amount.
        probs={n:np.load(root/f'data/{n}__{split}.npy',allow_pickle=False) for n in ['B1_probability','R1','Phase2C']}
        decisions={n:np.load(root/f'data/{n}__{split}.npy',allow_pickle=False) for n in ['P0','P1_replay','P1_frozen','P1_selected','P3_selected']}
        m=cohorts['intersection'][:,:,4,:];yy=ref[:,:,4,:]
        probmask=m.copy()
        for n,p in probs.items():
            if p.shape!=(len(hours),60,18,4) or not np.isfinite(p).all() or (p<0).any() or (p>1).any():raise ValueError('Probability contract '+n)
            probmask&=np.isfinite(p).all(axis=-1)
        for model,d in decisions.items():
            if d.shape!=(len(hours),60,18,4) or not np.isin(d,[0,1]).all():raise ValueError('Decision contract '+model)
        # Per-lead probability tables plus groups; selected/frozen policies remain locked.
        p_groups={**GROUPS,**{f'lead_{(i+1)*6}h':(i,i+1) for i in range(60)}}
        for qi,threshold in enumerate(thresholds):
            event=yy>=threshold
            for group,(a,b) in p_groups.items():
                z=probmask[:,a:b,:];y=event[:,a:b,:];N=int(z.sum());basep=probs['B1_probability'][:,a:b,:,qi]
                baseloss=(basep-y)**2
                for model,p in probs.items():
                    pp=p[:,a:b,:,qi];loss=(pp-y)**2;bs=float(loss[z].mean()) if N else None;bs0=float(baseloss[z].mean()) if N else None
                    meta=dict(split=split,cohort='probability_intersection_RAW_00Z',cohort_sha256=identity_hash(probmask,hours),
                        model=model,target='tp',threshold_mm_6h=threshold,horizon_group=group,N=N,unit='1',status='EXPERIMENTAL',version=EXPERIMENT)
                    ece=0.
                    for bin_id in range(10):
                        inside=z&(pp>=bin_id/10)&((pp<(bin_id+1)/10) if bin_id<9 else (pp<=1))
                        count=int(inside.sum());mp=float(pp[inside].mean()) if count else None;freq=float(y[inside].mean()) if count else None
                        if count:ece+=count/N*abs(mp-freq)
                        reliability.append(dict(**meta,bin=bin_id,bin_lower=bin_id/10,bin_upper=(bin_id+1)/10,
                            bin_count=count,mean_probability=mp,event_frequency=freq))
                    brier.append(dict(**meta,Brier=bs,Brier_baseline=bs0,baseline='B1_probability',Brier_skill=1-bs/bs0 if bs0 else None,ECE=ece if N else None))
                    if split=='test' and group in GROUPS and model!='B1_probability' and N:
                        sums=np.where(z,loss-baseloss,0).sum(axis=(1,2));counts=z.sum(axis=(1,2))
                        for days in cfg['bootstrap_block_days']:
                            ci_number+=1;ci=block_ci(hours,sums,counts,days,cfg['bootstrap_repetitions'],seed+ci_number)
                            uncertainty.append(dict(**{k:v for k,v in meta.items() if k!='unit'},baseline='B1_probability',metric='paired_Brier_difference',
                                estimate=float(sums.sum()/N),ci_unit='1',block_days=days,repetitions=cfg['bootstrap_repetitions'],seed=seed+ci_number,**ci,
                                multiple_comparison_adjustment='NOT_AVAILABLE; nominal exploratory CI'))
                if group in GROUPS:
                    for model,d in decisions.items():
                        rain.append(dict(split=split,cohort='probability_intersection_RAW_00Z',cohort_sha256=identity_hash(probmask,hours),
                            model=model,task='frozen_decision',threshold_mm_6h=threshold,horizon_group=group,
                            **contingency(y[z],d[:,a:b,:,qi][z]),unit='1',status='EXPERIMENTAL',version=EXPERIMENT))
        for group,(a,b) in GROUPS.items():
            z=m[:,a:b,:];y=yy[:,a:b,:]
            for qi,level in enumerate(cfg['quantile_levels']):
                p=q[:,a:b,:,qi];e=y-p;N=int(z.sum())
                quantile.append(dict(split=split,cohort='intersection',model='R3_quantile',target='tp',horizon_group=group,quantile=level,N=N,
                    quantile_coverage=float((y[z]<=p[z]).mean()) if N else None,
                    pinball=float(np.maximum(level*e[z],(level-1)*e[z]).mean()) if N else None,
                    unit='pinball mm/6h; coverage 1',status='EXPERIMENTAL',version=EXPERIMENT))
        operational.extend(dict(split=split,model=n,status='NOT_AVAILABLE',reason='no actual historical available_at / common serving cutoff; final ERA5 initialization',
            retrospective=True,operational_replay=False) for n in points)
    tables={'model_comparison.csv':summary,'metrics_by_target_lead.csv':detail,'cohort_coverage.csv':coverage,
        'pair_cohort_coverage.csv':paircoverage,'paired_comparison.csv':pairs,'statistical_uncertainty.csv':uncertainty,
        'rain_event_metrics.csv':rain,'probability_metrics.csv':brier,'reliability.csv':reliability,'quantile_metrics.csv':quantile,
        'rain_intensity_metrics.csv':intensity,'raw_processed_differences.csv':rawdiff,'forecast_ranges.csv':ranges,
        'error_quantiles.csv':errors,'operational_replay_readiness.csv':operational}
    for name,rows in tables.items():table(out/name,rows)
    table(out/'metric_dictionary.csv',metric_dictionary())
    limits=[('MOS_V14','generation receipt linking historical predictions to current pinned release is missing; quarantined, not scored'),
        ('CRPS','only four quantiles / event probabilities; no validated full distribution; TCN optimization seeds are not atmospheric ensemble'),
        ('prospective','historical test already seen in previous phases; every comparison exploratory, no tuning here'),
        ('causal_upper_air','no matched multi-level or spatial ablation in this benchmark; cannot prove causes or superiority'),
        ('operational','actual available_at, delivery latency and operational initial state not measured'),
        ('rain_event_CI','paired MAE/MSE/Brier block CI measured; contingency score confidence intervals not implemented; event rankings descriptive'),
        ('effective_independence','case/origin/calendar/block counts reported; independent sample size cannot be inferred from correlated grid/leads'),
        ('native_archive','Gold predictor-complete support is not exhaustive native TIGGE availability'),
        ('visual_QA','PNG metadata/reproduction checked programmatically; human full-resolution visual certification remains required'),
        ('learning_curves','no new training; learning curves/hyperparameter search not applicable; original runs unchanged')]
    table(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in limits])
    return list(tables)+['metric_dictionary.csv','limitations.csv']


def render(tables, destination):
    """Regenerate publication figures exclusively from saved CSV, no weather scoring."""
    import numpy as np
    import pandas as pd
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    tables=Path(tables);destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    index=[];plt.rcParams.update({'font.size':9,'axes.grid':True,'grid.alpha':.2,'savefig.dpi':320})
    def get(name):return pd.read_csv(tables/name)
    def panels():
        fig,axes=plt.subplots(2,4,figsize=(17,9),layout='constrained');axes[-1,-1].axis('off')
        return fig,axes.ravel()
    def legend(axes):
        handles={label:handle for ax in axes[:-1] for handle,label in zip(*ax.get_legend_handles_labels())}
        axes[-1].legend(list(handles.values()),list(handles),loc='center',frameon=False)
    def save(fig,name,title,source,caption,units,cohort):
        fig.suptitle(title,fontsize=14)
        fig.supxlabel('Test retrospective | '+base.DATASET+'\n'+EXPERIMENT+' | cohort: '+cohort,fontsize=9)
        fig.savefig(destination/name,dpi=320,bbox_inches='tight',metadata={'Software':'Weather AI Phase3B frozen CSV renderer'})
        plt.close(fig)
        index.append(dict(file=name,title=title,caption=caption,source_table=source,unit=units,split='test',
            cohort=cohort,dataset=base.DATASET,model_version='frozen original versions: model_registry.json',
            experiment=EXPERIMENT,dpi=320,regenerate='python kaggle/weather_ai/phase3b/pipeline.py render --tables <RESULT> --destination <NEW_FIGURES>'))
    summary=get('model_comparison.csv');s=summary[(summary.split=='test')&(summary.cohort=='intersection')]
    detail=get('metrics_by_target_lead.csv');d=detail[(detail.split=='test')&(detail.cohort=='intersection')]
    pairs=get('paired_comparison.csv');p=pairs[pairs.split=='test']
    for metric in ['MAE','RMSE']:
        fig,axes=panels()
        for t,target in enumerate(CHANNELS):
            ax=axes[t];part=s[(s.target==target)&(s.horizon_group!='360h')]
            for model in sorted(part.model.unique()):
                a=part[part.model==model].set_index('horizon_group').reindex(list(GROUPS)[:-1]);ax.plot(range(4),a[metric],marker='.',label=model,color=MODEL_COLORS[model])
            ax.set(title=target,xlabel='Forecast horizon group',ylabel=f'{metric} ({UNITS[t]})');ax.set_xticks(range(4),list(GROUPS)[:-1],rotation=15)
        legend(axes)
        save(fig,f'01_model_comparison_{metric}.png',metric+' by target and horizon','model_comparison.csv',
            'Frozen forecasts on identical primary intersection. Single-target candidates appear only on compatible panels. Lines connect summaries, not independent events.',
            'target units','intersection')
    for metric in ['MAE','RMSE']:
        fig,axes=panels()
        for t,target in enumerate(CHANNELS):
            ax=axes[t];part=d[(d.target==target)&(d.dimension=='lead_hours')]
            for model in PRIMARY:
                a=part[part.model==model].copy();a['lead']=pd.to_numeric(a.stratum);a=a.sort_values('lead')
                ax.plot(a.lead,a[metric],label=model,color=MODEL_COLORS[model])
            ax.set(title=target,xlabel='Forecast lead (h)',ylabel=metric+' ('+UNITS[t]+')');ax.xaxis.set_major_locator(MaxNLocator(5))
        legend(axes)
        save(fig,'02_lead_'+metric+'.png',metric+' at each forecast lead','metrics_by_target_lead.csv','No averaging of exact 360 h with other leads; all models use the same cases per lead.','target units','intersection')
    for name,baseline in [('03_skill_climatology.png','B1'),('04_skill_RAW.png','RAW_deaccumulated')]:
        fig,axes=panels()
        for t,target in enumerate(CHANNELS):
            ax=axes[t];part=p[(p.target==target)&(p.baseline==baseline)&(p.horizon_group!='360h')]
            for model in part.model.unique():
                a=part[part.model==model].set_index('horizon_group').reindex(list(GROUPS)[:-1]);ax.plot(range(4),100*a.MAE_skill,marker='.',label=model,color=MODEL_COLORS[model])
            ax.axhline(0,color='black',linewidth=.7);ax.set(title=target,xlabel='Forecast horizon group',ylabel='MAE skill (%)');ax.set_xticks(range(4),list(GROUPS)[:-1],rotation=15)
        legend(axes)
        save(fig,name,'MAE skill versus '+baseline,'paired_comparison.csv',
            'Positive favors model; each pair uses its exact finite intersection. MOS V14 is NOT_AVAILABLE: prediction-generation lineage not established. No universal ranking.','percent','pairwise')
    fig,axes=panels();eq=get('error_quantiles.csv')
    for t,target in enumerate(CHANNELS):
        ax=axes[t];a=eq[(eq.split=='test')&(eq.target==target)&(eq.horizon_group=='6-24h')]
        for j,row in enumerate(a.itertuples()):
            ax.plot([j,j],[row.p05,row.p95],color='C0');ax.plot([j,j],[row.p25,row.p75],color='C0',linewidth=5);ax.plot(j,row.p50,'o',color='black',markersize=3)
        ax.axhline(0,color='gray',linewidth=.6);ax.set(title=target,ylabel='Forecast − reference ('+UNITS[t]+')',xlabel='Model');ax.set_xticks(range(len(a)),a.model,rotation=65)
    axes[-1].text(.05,.5,'Thin: P05–P95\nThick: P25–P75\nDot: P50\nNot a full tail distribution',transform=axes[-1].transAxes)
    save(fig,'05_error_distribution.png','Short-lead error quantiles','error_quantiles.csv','Saved empirical error quantiles, 6–24 h. Tail maxima are separately reported in forecast_ranges.csv.','target units','intersection')
    fig,axes=plt.subplots(2,2,figsize=(15,10),layout='constrained');rm=get('rain_event_metrics.csv')
    a=rm[(rm.split=='test')&(rm.horizon_group=='6-24h')]
    for ax,metric in zip(axes.ravel(),['POD','FAR','CSI','ETS']):
        for model in a.model.unique():
            sub=a[a.model==model].sort_values('threshold_mm_6h');ax.plot(sub.threshold_mm_6h,sub[metric],marker='.',label=model,color=MODEL_COLORS[model])
        ax.set(xlabel='Rain event threshold (mm/6h)',ylabel=metric+' (1)',title=metric);ax.set_xscale('log');ax.set_xticks([.1,1,5,10],[.1,1,5,10])
    axes[0,0].legend(fontsize=7,ncol=2)
    save(fig,'06_rain_events.png','Rain event verification, 6–24 h','rain_event_metrics.csv','Point thresholds and explicitly frozen policies are different tasks, labeled by model. FAR unavailable with no alarms; empty values are gaps, not zeros.','1','intersection / frozen-policy matching support')
    fig,axes=plt.subplots(1,2,figsize=(14,6),layout='constrained');rq=get('raw_processed_differences.csv');rq=rq[(rq.split=='test')&(rq.horizon_group!='360h')]
    for ax,target in zip(axes,['tp','ssr']):
        a=rq[rq.target==target].set_index('horizon_group').reindex(list(GROUPS)[:-1]);x=np.arange(4)
        ax.bar(x-.2,a.material_changes,.4,label='Material after float32 rounding');ax.bar(x+.2,a.rounding_only_cases,.4,label='Rounding only')
        ax.set(title=target,xlabel='Forecast horizon group',ylabel='Changed cases (count)');ax.set_xticks(x,list(GROUPS)[:-1],rotation=15);ax.legend()
    save(fig,'07_raw_QC.png','Existing RAW processing effects','raw_processed_differences.csv','Source-deaccumulated and processed RAW remain separate. Constraint flags can be true without changing a number. Loss effects are in the source CSV.','case counts','raw_pairwise')
    fig,axes=panels();uc=get('statistical_uncertainty.csv')
    for t,target in enumerate(CHANNELS):
        ax=axes[t];a=uc[(uc.target==target)&(uc.metric=='paired_MAE_difference')&(uc.block_days==30)&(uc.baseline=='RAW_deaccumulated')&(uc.horizon_group=='day8-15')]
        for j,row in enumerate(a.itertuples()):
            ax.plot(j,row.estimate,'o',color='C0')
            if pd.notna(row.low) and pd.notna(row.high):ax.vlines(j,row.low,row.high,color='C0')
        ax.axhline(0,color='black',linewidth=.6);ax.set(title=target,xlabel='Model',ylabel='ΔMAE ('+UNITS[t]+')');ax.set_xticks(range(len(a)),a.model,rotation=45)
    axes[-1].text(.02,.45,'Negative favors model\nNominal 95% moving-block CI\n30-day displayed; 60-day in CSV\nExploratory; no multiplicity correction',transform=axes[-1].transAxes)
    save(fig,'08_paired_CI.png','Paired MAE difference versus RAW, days 8–15','statistical_uncertainty.csv','Calendar time blocks keep all origin/grid/lead cases together. CI endpoints are drawn as stored; dependent case counts do not become independent samples.','target units','pairwise')
    fig,ax=plt.subplots(figsize=(13,7),layout='constrained');cv=get('cohort_coverage.csv');a=cv[(cv.split=='test')&(cv.target=='2t')]
    ax.bar(a.cohort,a.cases);ax.tick_params(axis='x',rotation=60);ax.set(xlabel='Cohort / model',ylabel='Valid 2t cases (count)')
    save(fig,'09_coverage.png','Coverage, exclusions and complete support','cohort_coverage.csv','Union, intersection and balanced complete support use the frozen 00Z universe. Excluded count equals universe minus valid cases. AI native four-cycle counts are separately retained in preparation evidence.','case counts','all declared cohorts')
    fig,axes=plt.subplots(3,1,figsize=(15,12),layout='constrained')
    for ax,dimension in zip(axes,['origin_month','calendar_season','grid']):
        a=d[(d.target=='tp')&(d.dimension==dimension)]
        for model in ['B1','B2','TCN_mean','RAW_deaccumulated','RAW_processed']:
            z=a[a.model==model];ax.plot(z.stratum.astype(str),z.MAE,marker='.',label=model,color=MODEL_COLORS[model])
        ax.set(xlabel=dimension+' (origin time for calendar labels)',ylabel='tp MAE (mm/6h)');ax.tick_params(axis='x',rotation=45)
    axes[0].legend(ncol=3)
    save(fig,'10_stability.png','Rainfall error by calendar time and grid','metrics_by_target_lead.csv','Other variables and every lead are in the source CSV and lead figure. DJF/MAM/JJA/SON are calendar labels, not verified local climate seasons.','mm/6h','intersection')
    fig,axes=plt.subplots(2,2,figsize=(13,10),layout='constrained');rel=get('reliability.csv')
    for ax,threshold in zip(axes.ravel(),[.1,1,5,10]):
        a=rel[(rel.split=='test')&(rel.horizon_group=='6-24h')&(rel.threshold_mm_6h==threshold)]
        ax.plot([0,1],[0,1],'--',color='gray',label='Perfect reliability')
        for model in a.model.unique():
            z=a[(a.model==model)&(a.bin_count>0)];ax.plot(z.mean_probability,z.event_frequency,marker='.',label=model,color=MODEL_COLORS[model])
        ax.set(title=f'Rain ≥{threshold} mm/6h',xlabel='Mean probability (1)',ylabel='Observed event frequency (1)',xlim=(0,1),ylim=(0,1));ax.legend(fontsize=8)
    save(fig,'11_reliability.png','Rain probability reliability, 6–24 h','reliability.csv','Only genuine probability outputs; bin counts and Brier/ECE stored separately. Sparse bins and retrospective cohort limit interpretation.','1','probability_intersection_RAW_00Z')
    table(destination.parent/'figure_index.csv',index)
    return index


def reports(out, root, cfg):
    import pandas as pd
    out=Path(out);root=Path(root)
    roadmap=(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8')
    protocol=(root/FOLDER/'PROTOCOL.md').read_text(encoding='utf-8')
    (out/'benchmark_protocol.md').write_text(protocol,encoding='utf-8')
    (out/'methods_report.md').write_text(protocol,encoding='utf-8')
    p=pd.read_csv(out/'paired_comparison.csv');p=p[(p.split=='test')&(p.model.isin(['B2','TCN_mean']))&(p.baseline.isin(['B1','RAW_deaccumulated','RAW_processed']))]
    exact=p[p.horizon_group=='360h'];nominal=pd.read_csv(out/'statistical_uncertainty.csv')
    ranges=pd.read_csv(out/'forecast_ranges.csv');rain=pd.read_csv(out/'rain_event_metrics.csv')
    lines=['# Phase 3B — frozen forecast benchmark results','',
        '**EXPERIMENTAL:** exploratory retrospective comparison; no refit, tuning or winner selection. Final ERA5 initial states advantage the independent AI relative to real-time analyses. Same verification reference does not imply the same information cutoff.','',
        '**VERIFIED:** input SHA256, exact 00Z cohort identities, finite task contracts; sources/input_manifest.json and matched_inputs retain all predictions/reference/masks/lineage required to regenerate the results.','',
        '## Paired MAE evidence','',
        'For each row below: model, baseline, target, horizon, paired N, MAE skill (%). Positive favors model; negative is a non-improvement. Different pairs can have different coverage; compare the cohort hashes.']
    for r in p.itertuples():
        lines.append(f'- {r.model} / {r.baseline}, {r.target}, {r.horizon_group}, N={r.N}: {100*r.MAE_skill:.5f}%.')
    lines+=['','## Exact 360 h','']
    for (model,baseline),g in exact.groupby(['model','baseline']):
        good=g[g.MAE_skill>0].target.tolist();bad=g[g.MAE_skill<=0].target.tolist()
        lines.append(f'- {model} vs {baseline}: positive numerical MAE skill {good}; non-positive {bad}. Group days 8–15 cannot substitute for this lead.')
    lines+=['','## Uncertainty, mechanisms and limits','',
        'statistical_uncertainty.csv retains paired MAE/MSE/Brier differences and nominal 95% calendar moving-block CI at 30/60 days. Read both block lengths; intervals containing zero do not prove equivalence. No multiplicity-adjusted confirmatory claims. Case/origin counts do not estimate independent sample size.',
        'RAW processing loss differences and material/rounding/QC counts are measured in raw_processed_differences.csv. A support projection or packing cleanup changes a forecast without demonstrating learned dynamics. Negative STR is not an error by itself.',
        'Rain amount MAE, squared loss, bias, threshold detection and probability Brier answer different questions. Compare rain_intensity_metrics.csv to forecast_ranges.csv for smoothing and extreme underprediction; these patterns are consistent with conditional central tendency but do not prove loss choice or missing upper-air is the cause. Original frozen loss/architecture details are in sources/originals.',
        'Calendar season/month and grid metrics describe heterogeneity; a pooled positive skill cannot establish uniform improvement. The 37-origin complete sensitivity set, if reconfirmed in coverage, is a selected subset and not a universal ranking population.',
        'Quantile coverage/pinball apply to the saved four quantiles; zero atom and finite quantiles prevent claims of a calibrated full distribution or computed CRPS. Optimization seeds are not atmospheric ensemble members.','',
        '## Heavy rainfall, short lead','']
    a=rain[(rain.split=='test')&(rain.horizon_group=='6-24h')&(rain.threshold_mm_6h==10)]
    for r in a.itertuples():lines.append(f'- {r.model} ({r.task}): hits={r.hits}, misses={r.misses}, false alarms={r.false_alarms}, CSI={r.CSI}; FAR unavailable when no alerts.')
    lines+=['','## Gates and missing evidence','',
        '**NOT_AVAILABLE:** formal current-release MOS V14 metrics: historical predictions align and six weight/calibration hashes match, but prediction-generation receipt is missing. Quarantined arrays are not scored. No substitute MOS release. Actual available_at, operational replay, prospective unseen holdout, independent atmospheric ensemble/CRPS and causal upper-air effects remain unavailable.',
        '**GO:** accept offline benchmark evidence only after local import verification and human visual QA. Phase3B execution has produced a package; acceptance remains pending. **PROPOSED:** Phase4B remains pending compatible data; Phase5 requires a new validation-selected protocol, not promotion or selecting corrections from this test. Additional upper-air/spatial experiments are scientifically motivated, not demonstrated necessary or beneficial by this benchmark.',
        '**NO-GO:** production promotion, replacing MOS V14/RAG, heavy-rain warning approval, universal 15-day skill. Phase4A.1 remains PAUSED_WAITING_FOR_CDS.','',roadmap]
    (out/'results_report.md').write_text('\n'.join(lines),encoding='utf-8')
    (out/'phase3b_conclusion.md').write_text('\n'.join(lines[-6:]),encoding='utf-8')


def require_kaggle(root):
    if not (Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE') and Path(root).resolve().is_relative_to(Path('/kaggle/working'))):
        raise RuntimeError('Full evaluation/rendering of real weather inputs is Kaggle-only; local prepare/verify/import never score')


def verify_input(root):
    root=Path(root);m=base.read(root/'dataset_upload_manifest.json')
    if m['phase']!='3B' or m['experiment_id']!=EXPERIMENT or m.get('handoff_version')!=HANDOFF_VERSION or m['status']!='PREPARED_FOR_KAGGLE':raise ValueError('Input identity/version')
    # Workspace can contain results; verify exactly every sealed input, not generated directories.
    for n,i in m['files'].items():
        p=root/base.safe_name(n)
        if p.is_symlink() or not p.is_file() or p.stat().st_size!=i['bytes'] or base.sha(p)!=i['sha256']:raise ValueError('Input hash: '+n)
    for split in ['validation','test']:load_split(root,split)
    return dict(status='VERIFIED',files=len(m['files']),input_manifest_sha256=base.sha(root/'dataset_upload_manifest.json'))


def verify_archive(output):
    """Stream every ZIP member through CRC/SHA256, without executing its code."""
    output=Path(output);info=base.read(output/'zip_checksum.json');archive=output/'weather_ai_phase3b_input.zip'
    if archive.stat().st_size!=info['bytes'] or base.sha(archive)!=info['sha256']:raise ValueError('Input ZIP sidecar mismatch')
    expected_manifest=(output/'payload/dataset_upload_manifest.json').read_bytes()
    with zipfile.ZipFile(archive) as z:
        if z.read('dataset_upload_manifest.json')!=expected_manifest:raise ValueError('ZIP manifest differs from local sealed input')
        m=json.loads(expected_manifest);names=z.namelist()
        if len(names)!=len(set(names)) or set(names)!=set(m['files'])|{'dataset_upload_manifest.json'}:raise ValueError('ZIP coverage/duplicates')
        for n,i in m['files'].items():
            base.safe_name(n);h=hashlib.sha256();count=0
            with z.open(n) as stream:
                for block in iter(lambda:stream.read(4*1024**2),b''):h.update(block);count+=len(block)
            if count!=i['bytes'] or h.hexdigest()!=i['sha256']:raise ValueError('ZIP member checksum '+n)
        for n in CODE:
            if base.sha(ROOT/n)!=m['files'][n.as_posix()]['sha256']:raise ValueError('Current code differs from sealed upload; use original handoff')
    result=dict(status='VERIFIED',zip_sha256=info['sha256'],zip_bytes=info['bytes'],files=len(m['files']),
        payload_bytes=sum(i['bytes'] for i in m['files'].values()),all_entries_CRC_SHA256=True,handoff_version=HANDOFF_VERSION,at=base.stamp())
    base.write(output/'postseal_verification.json',result)
    return result


def worker(root):
    require_kaggle(root)
    root=Path(root);cfg=base.read(root/CONFIG);verify_input(root)
    import psutil
    payload_bytes=sum(i['bytes'] for n,i in base.read(root/'dataset_upload_manifest.json')['files'].items() if n.startswith('data/'))
    disk=shutil.disk_usage('/kaggle/working').free;ram=psutil.virtual_memory().available
    required_disk=max(2*1024**3,2*payload_bytes+512*1024**2)
    print(f'Available RAM {ram/1024**3:.2f} GiB; free disk {disk/1024**3:.2f} GiB; required disk {required_disk/1024**3:.2f} GiB',flush=True)
    if ram<2*1024**3 or disk<required_disk:raise RuntimeError('Need >=2 GiB RAM and measured free disk above printed storage estimate. No model/lead/cohort reduction.')
    out=root/'results'/EXPERIMENT
    if out.exists():raise FileExistsError('Result directory already exists; preserve it and restart a clean session, never overwrite a partial run')
    out.mkdir(parents=True)
    try:
        base.write(out/'INCOMPLETE.json',dict(status='RUNNING',at=base.stamp()))
        base.write(out/'config.json',cfg);base.write(out/'environment.json',environment())
        base.write(out/'resource_preflight.json',dict(available_ram=ram,free_disk=disk,required_disk=required_disk,
            payload_bytes=payload_bytes,actual_peak_disk=None,estimate_is_not_peak_measurement=True))
        dest=out/'matched_inputs';dest.mkdir()
        shutil.copytree(root/'data',dest/'data')
        for n in ['model_registry.json','cohort_coverage.csv','exclusions.csv','preparation_evidence.json']:shutil.copy2(root/n,dest/n)
        (out/'sources').mkdir()
        shutil.copy2(root/'dataset_upload_manifest.json',out/'sources/input_manifest.json')
        shutil.copytree(root/'sources',out/'sources/preparation')
        for n in CODE:
            p=out/'sources/code'/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/n,p)
        base.capture_runtime_logs(out)
        test=subprocess.run([sys.executable,'-m','pytest','-q',str(root/'tests/test_weather_ai_phase3b.py'),'-p','no:cacheprovider'],
            cwd=root,env=base.worker_environment(root),capture_output=True,text=True)
        (out/'sources/kaggle_tests.log').write_text(test.stdout+'\n'+test.stderr,encoding='utf-8')
        if test.returncode:raise RuntimeError('Kaggle adapter/metric/security tests failed: '+test.stdout[-6000:])
        names=evaluate_tables(root,out,cfg);render(out,out/'figures');reports(out,root,cfg)
        # Fresh evaluator run from immutable arrays, not merely a rehash of CSV.
        with tempfile.TemporaryDirectory(prefix='phase3b_reproduction_',dir=root) as temporary:
            other=Path(temporary);again=evaluate_tables(root,other,cfg);render(other,other/'figures')
            comparisons={n:base.sha(out/n)==base.sha(other/n) for n in names+['figure_index.csv']}
            comparisons.update({f'figures/{p.name}':base.sha(p)==base.sha(other/'figures'/p.name) for p in (out/'figures').glob('*.png')})
            if not all(comparisons.values()):raise ValueError('Metric/figure reproduction differs: '+str([n for n,v in comparisons.items() if not v]))
        from PIL import Image
        image_checks=[]
        for p in sorted((out/'figures').glob('*.png')):
            with Image.open(p) as im:
                dpi=im.info.get('dpi',(0,0));im.verify()
                if min(dpi)<300:raise ValueError('Figure DPI')
                image_checks.append(dict(file=p.name,dpi=list(dpi),status='VERIFIED',human_visual_QA='NOT_AVAILABLE'))
        base.write(out/'reproduction.json',dict(status='VERIFIED',full_metric_recompute=True,byte_identical=comparisons,
            images=image_checks,human_visual_QA='NOT_AVAILABLE; required after download'))
        (out/'INCOMPLETE.json').unlink()
        base.write(out/'completion.json',dict(status='KAGGLE_BENCHMARK_COMPLETE_PENDING_IMPORT',experiment_id=EXPERIMENT,at=base.stamp(),
            no_training=True,operational_approval=False,pilot='PAUSED_WAITING_FOR_CDS'))
        base.write(out/'experiment_manifest.json',dict(status='KAGGLE_BENCHMARK_COMPLETE_PENDING_IMPORT',experiment_id=EXPERIMENT,phase='3B',
            dataset=base.DATASET,input_manifest_sha256=base.sha(root/'dataset_upload_manifest.json'),files=base.files(out)))
        info=base.archive(out,Path('/kaggle/working/weather_ai_phase3b_results.zip'))
        base.write('/kaggle/working/weather_ai_phase3b_results_checksum.json',info)
        print((out/'phase3b_conclusion.md').read_text(encoding='utf-8'),flush=True)
        return info
    except BaseException:
        base.write(out/'failed_run.json',dict(status='FAILED',at=base.stamp(),traceback=traceback.format_exc()))
        print(traceback.format_exc(),flush=True);raise


def verify_result(out, trusted_input):
    """No downloaded code execution, pickle, fitting, full scoring or rendering."""
    import numpy as np
    import pandas as pd
    out=Path(out);trusted_input=Path(trusted_input)
    m=base.read(out/'experiment_manifest.json');trusted=base.read(trusted_input/'dataset_upload_manifest.json')
    if m['experiment_id']!=EXPERIMENT or m['phase']!='3B' or m['dataset']!=base.DATASET or m['status']!='KAGGLE_BENCHMARK_COMPLETE_PENDING_IMPORT':raise ValueError('Result experiment identity')
    if m['input_manifest_sha256']!=base.sha(trusted_input/'dataset_upload_manifest.json'):raise ValueError('Result is not from trusted local input')
    base.check_files(out,m['files'],'experiment_manifest.json')
    if base.sha(out/'sources/input_manifest.json')!=m['input_manifest_sha256']:raise ValueError('Embedded input manifest mismatch')
    if base.read(out/'config.json')!=base.read(trusted_input/CONFIG):raise ValueError('Result config differs from sealed protocol')
    if not base.read(out/'completion.json')['no_training'] or (out/'failed_run.json').exists() or (out/'INCOMPLETE.json').exists():raise ValueError('Incomplete/invalid result')
    for n in CODE:
        expected=trusted['files'][n.as_posix()]
        if base.sha(out/'sources/code'/n)!=expected['sha256']:raise ValueError('Downloaded code differs from trusted sealed input')
    for n,i in trusted['files'].items():
        if n.startswith('data/') or n in ['model_registry.json','cohort_coverage.csv','exclusions.csv','preparation_evidence.json']:
            p=out/'matched_inputs'/n
            if p.stat().st_size!=i['bytes'] or base.sha(p)!=i['sha256']:raise ValueError('Matched raw forecast/reference changed: '+n)
    for split in ['validation','test']:load_split(out/'matched_inputs',split)
    required=['methods_report.md','results_report.md','benchmark_protocol.md','metric_dictionary.csv','cohort_coverage.csv',
        'model_comparison.csv','metrics_by_target_lead.csv','rain_event_metrics.csv','raw_processed_differences.csv',
        'paired_comparison.csv','statistical_uncertainty.csv','limitations.csv','operational_replay_readiness.csv','figure_index.csv']
    for n in required:
        if not (out/n).is_file():raise ValueError('Required report missing: '+n)
    for n in ['model_comparison.csv','paired_comparison.csv','probability_metrics.csv']:
        df=pd.read_csv(out/n)
        if df.model.astype(str).str.contains('MOS').any():raise ValueError('MOS lineage gate was bypassed')
        if not set(df.split).issubset({'validation','test'}):raise ValueError('Unexpected split')
        if (df.N<0).any():raise ValueError('Invalid sample count')
    # Counts are structural validation, not local forecast scoring.
    summary=pd.read_csv(out/'model_comparison.csv')
    for split in ['validation','test']:
        _,hours,ref,points,masks,cohorts,_=load_split(out/'matched_inputs',split)
        for row in summary[(summary.split==split)&summary.model.isin(PRIMARY)].itertuples():
            mask=masks[row.model] if row.cohort=='model_native_00Z' else cohorts[row.cohort]&masks[row.model]
            a,b=GROUPS[row.horizon_group];ti=CHANNELS.index(row.target)
            if int(mask[:,a:b,ti,:].sum())!=row.N or row.unit!=UNITS[ti]:raise ValueError('Result cohort count/unit differs from frozen inputs')
    reprod=base.read(out/'reproduction.json')
    if reprod['status']!='VERIFIED' or not reprod['full_metric_recompute'] or not all(reprod['byte_identical'].values()):raise ValueError('Reproduction evidence missing')
    for n in reprod['byte_identical']:
        if not (out/base.safe_name(n)).is_file():raise ValueError('Missing reproduced file')
    from PIL import Image
    figures=pd.read_csv(out/'figure_index.csv')
    if len(figures)<10:raise ValueError('Required figure families missing')
    for row in figures.itertuples():
        p=out/'figures'/base.safe_name(row.file)
        with Image.open(p) as im:
            if min(im.info.get('dpi',(0,0)))<300:raise ValueError('Low DPI')
            im.verify()
        if not (out/base.safe_name(row.source_table)).is_file():raise ValueError('Figure source missing')
    return dict(status='VERIFIED',files=len(m['files']),figures=len(figures),input_manifest_sha256=m['input_manifest_sha256'],
        scope='trusted input hashes/identities/raw forecasts/reference/cohorts/schema/code/report completeness; no independent full metric recomputation',
        human_visual_QA='NOT_AVAILABLE',MOS_V14='NOT_AVAILABLE; lineage gate preserved')


def import_result(archive, checksum, dry_run=False, trusted_input=ROOT/UPLOAD/'payload'):
    from pipelines.weather.era5_state_dataset import protection_guard
    archive=Path(archive);info=base.read(checksum)
    if archive.stat().st_size!=info['bytes'] or base.sha(archive)!=info['sha256']:raise ValueError('Result ZIP checksum/size mismatch')
    trusted_input=Path(trusted_input).resolve()
    if not trusted_input.is_relative_to(ROOT) or not (trusted_input/'dataset_upload_manifest.json').is_file():raise ValueError('Trusted LOCAL sealed input required')
    # Pin this exact sealed local handoff via preparation manifest, not an input chosen by downloaded files.
    prep=base.read(ROOT/REPORT/'experiment_manifest.json')
    if base.sha(trusted_input/'dataset_upload_manifest.json')!=prep['input_manifest_sha256']:raise ValueError('Trusted input pin mismatch')
    with zipfile.ZipFile(archive) as z:
        m=json.loads(z.read('experiment_manifest.json'))
        if len(z.namelist())!=len(set(z.namelist())) or set(z.namelist())!=set(m['files'])|{'experiment_manifest.json'}:raise ValueError('Archive coverage/duplicates')
    before=protection_guard(ROOT);pilot_before=base.files(ROOT/PILOT)
    temp_parent=ROOT/'.runtime/weather_ai_kaggle';temp_parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='phase3b_import_',dir=temp_parent) as d:
        out=Path(d)/'result';base.extract_safe(archive,out);result=verify_result(out,trusted_input)
        if protection_guard(ROOT)!=before or base.files(ROOT/PILOT)!=pilot_before:raise ValueError('Production/pilot changed')
        result.update(dry_run=dry_run,archive_sha256=info['sha256'],at=base.stamp(),production_unchanged=True,pilot_unchanged=True)
        if not dry_run:
            dest=ROOT/'reports/weather_ai/phase3b'/EXPERIMENT
            if dest.exists():raise FileExistsError('Original import immutable; no overwrite')
            shutil.copytree(out,dest)
            result['status']='RESULTS_IMPORTED_AND_VERIFIED';base.write(dest/'import_receipt.json',result)
    return result


def notebook():
    cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.splitlines(keepends=True)))
    md('# Phase 3B — frozen ECMWF RAW / independent AI benchmark\n\nPREPARED_FOR_KAGGLE. CPU sufficient; GPU unnecessary. No training, weather download or model deserialization. MOS V14 is quarantined pending prediction-generation lineage. Read all non-improvements and coverage. Historical test is exploratory.\n\n'+(ROOT/FOLDER/'ROADMAP.md').read_text(encoding='utf-8'))
    code('''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess
INPUT_PATH=None  # leave None when exactly one Phase3B Dataset is attached
INSTALL_DEPENDENCIES=True
WORKSPACE=Path('/kaggle/working/weather_ai_phase3b_workspace_v4')
RUNTIME=Path('/kaggle/working/weather_ai_phase3b_runtime_v1')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Run on Kaggle'
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase3b_input.zip'))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase')=='3B']
    if len(choices)!=1:raise RuntimeError('Attach exactly one Phase3B input or set INPUT_PATH: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input'))
def input_bytes(name):
    if INPUT_PATH.is_dir():return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z:return z.read(name)
manifest=json.loads(input_bytes('dataset_upload_manifest.json'))
assert manifest['phase']=='3B' and manifest['experiment_id']=='phase3b_kaggle_v1_20261122'
assert manifest.get('handoff_version')==4, 'Attach the Phase3B input handoff v4 Dataset'
assert all(hashlib.sha256(input_bytes(name)).hexdigest()==expected for name,expected in CODE_PINS.items()), 'Notebook/input scientific code or protocol mismatch'
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='BOOT_HASH','Notebook/input bootstrap mismatch'
p=Path('/kaggle/working/weather_ai_phase3b_bootstrap.py');p.write_bytes(module)
spec=importlib.util.spec_from_file_location('phase3b_bootstrap',p)
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
'''.replace('BOOT_HASH',base.sha(ROOT/'kaggle/weather_ai/phase2/pipeline.py')).replace('CODE_PINS',repr({n.as_posix():base.sha(ROOT/n) for n in CODE})))
    md('## Isolated CPU runtime\n\nInternet On only for pinned binary dependencies. Python 3.10–3.13 supported; no Torch/CUDA. Matplotlib Agg and wrapt avoid notebook backend/sitecustomize contamination. Pip cache disabled. The worker prints measured RAM/disk and a payload-based estimate; no 14 GiB legacy gate. Do not edit cells or delete scientific artifacts.')
    code('''os.environ['PIP_NO_CACHE_DIR']='1'
os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
requirements=input_bytes('kaggle/weather_ai/phase3b/requirements_kaggle.txt').decode()
PYTHON=bootstrap.prepare_runtime(requirements,RUNTIME,allow_install=INSTALL_DEPENDENCIES)
WORKSPACE=bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
print('Worker:',PYTHON)
print((WORKSPACE/'kaggle/weather_ai/phase3b/PROTOCOL.md').read_text())
''')
    md('## Run frozen benchmark\n\nVerify → small synthetic tests → full metrics → calendar block bootstrap → 300+ DPI figures → independent table/PNG regeneration → result ZIP. CPU Run All / Save & Run All. No tuning or training. A failed run is incomplete; preserve the printed traceback/log.')
    code('''launcher="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";runpy.run_module('weather_ai.phase3b.pipeline',run_name='__main__')"
cmd=[str(PYTHON),'-I','-u','-c',launcher,'worker','--root',str(WORKSPACE)]
with (RUNTIME/'benchmark_worker.log').open('w',encoding='utf-8') as log:
    process=subprocess.Popen(cmd,env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    for line in process.stdout:print(line,end='');log.write(line);log.flush()
    if process.wait():raise RuntimeError('Phase3B failed; see printed traceback and benchmark_worker.log. No complete result claimed.')
''')
    md('## Download both files\n\nSend the completed results ZIP and checksum JSON for trusted local verification. Do not upload results publicly. Phase3B remains pending acceptance until import review; all operational gates remain closed.')
    code('''from IPython.display import display,FileLink
for name in ['weather_ai_phase3b_results.zip','weather_ai_phase3b_results_checksum.json']:
    p=Path('/kaggle/working')/name
    if not p.is_file():raise FileNotFoundError('Missing completed output: '+str(p))
    display(FileLink(str(p)))
''')
    base.write(ROOT/FOLDER/'weather_ai_phase3b.ipynb',dict(nbformat=4,nbformat_minor=5,cells=cells,
        metadata=dict(kernelspec=dict(name='python3',display_name='Python 3',language='python'),language_info=dict(name='python'),
            weather_ai=dict(phase='3B',status='PREPARED_FOR_KAGGLE',experiment_id=EXPERIMENT))))


def local_tests():
    dest=ROOT/'.runtime/weather_ai_kaggle/phase3b_local_tests.log';dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():
        previous=dest.read_text(encoding='utf-8')
        if ' failed' in previous or 'ERROR' in previous:
            i=1
            while (dest.parent/f'phase3b_local_tests_attempt{i}_failed.log').exists():i+=1
            shutil.copy2(dest,dest.parent/f'phase3b_local_tests_attempt{i}_failed.log')
    result=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase3b.py','-q','-p','no:cacheprovider'],cwd=ROOT,capture_output=True,text=True)
    dest.write_text(result.stdout+'\n'+result.stderr,encoding='utf-8');print(result.stdout,result.stderr)
    if result.returncode:raise RuntimeError('Lightweight tests failed; retained log')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['notebook','local-tests','prepare','verify','worker','render','import'])
    p.add_argument('--root',type=Path,default=ROOT/UPLOAD/'payload');p.add_argument('--output',type=Path,default=ROOT/UPLOAD)
    p.add_argument('--archive',type=Path);p.add_argument('--checksum',type=Path);p.add_argument('--dry-run',action='store_true')
    p.add_argument('--tables',type=Path);p.add_argument('--destination',type=Path)
    a=p.parse_args()
    if a.command=='notebook':r=notebook()
    elif a.command=='local-tests':r=local_tests()
    elif a.command=='prepare':r=prepare(a.output)
    elif a.command=='verify':r=dict(input=verify_input(a.root),archive=verify_archive(a.output))
    elif a.command=='worker':r=worker(a.root)
    elif a.command=='import':r=import_result(a.archive,a.checksum,a.dry_run,a.root)
    else:
        if not a.destination or a.destination.exists():raise FileExistsError('Render requires a NEW destination; original figures never overwritten')
        r=render(a.tables,a.destination)
    if r is not None:print(json.dumps(r,ensure_ascii=False,indent=2))


if __name__=='__main__':main()

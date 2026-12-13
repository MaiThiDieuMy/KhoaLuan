"""Network-free Phase4B state builder, numerical QC and validation-only packaging.

Consumes finalized GRIB/QC receipts and existing canonical surface. No downloader,
TIGGE/Gold/MOS, provider API, model training or production import is used.
"""
from __future__ import annotations
import argparse
import csv
from datetime import datetime, timezone
import json
import hashlib
import itertools
from pathlib import Path
import shutil
import sys
import zipfile

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

# Local evidence/GRIB routines: this module can run with no downloader installed.
class LocalEvidence:
    @staticmethod
    def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
    @staticmethod
    def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    @staticmethod
    def sha(path):
        h=hashlib.sha256()
        with Path(path).open('rb') as f:
            for block in iter(lambda:f.read(2**20),b''):h.update(block)
        return h.hexdigest()

m=LocalEvidence()

CANON=ROOT/'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
PILOT=ROOT/'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122'
REQ=ROOT/'reports/weather_ai/phase4b_inventory/phase4b_existing_data_inventory_v2_20261123/required_history_timestamps.csv'
CHANNELS=['2t','2d','10u','10v','tp','ssr','str']+[f'{v}_{level}' for level in [850,500] for v in ['t','q','u','v','z']]
UNITS=['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h']+['K','kg kg-1','m s-1','m s-1','m2 s-2']*2
MISSING=1
BELOW_GROUND=2


def jsonwrite(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x',encoding='utf-8') as f:json.dump(obj,f,indent=2,allow_nan=False)


def preflight(plan):
    missing=[];ready=0
    for r in plan['requests']:
        target=Path(plan['output_root'])/r['output'];receipt=target.with_suffix('.receipt.json')
        if not target.is_file() or not receipt.is_file():
            missing.append(dict(request_id=r['id'],path=str(target),payload_present=target.is_file(),receipt_present=receipt.is_file()))
        else:ready+=1
    T=sum(r['timestamps'] for r in plan['requests'] if r['family']=='sp')
    estimate=T*1681*(17*8+17+8+3)+2**30
    return dict(status='BLOCKED_MISSING_INPUTS' if missing else 'READY_FOR_FULL_CHECKSUM_NUMERIC_QC',
        expected_requests=len(plan['requests']),file_pairs_present=ready,missing=missing,
        estimated_dataset_plus_lineage_bytes=estimate,build_and_export_reserve_bytes=2*estimate+2*2**30,
        DATA_READY=False,training=False,provider_calls=0,
        note='Existence only; no dataset readiness until checksums/full GRIB/joint QC pass')


def exact_indices(time_axis,hours):
    axis=np.asarray(time_axis,dtype=np.int64);want=np.asarray(hours,dtype=np.int64)
    if axis.ndim!=1 or len(axis)==0 or np.any(np.diff(axis)<=0):raise ValueError('Timeline not strictly increasing')
    idx=np.searchsorted(axis,want)
    if np.any(idx>=len(axis)) or not np.array_equal(axis[idx],want):raise ValueError('Missing exact timestamp; never bridge gap')
    return idx


def history_indices(axis,origin,L=28):
    return exact_indices(axis,np.arange(origin-(L-1)*6,origin+1,6,dtype=np.int64))


def aggregate_intervals(endpoints,values,t):
    """Small pure helper used in independent unit fixtures; missing is an error."""
    ix=exact_indices(endpoints,np.arange(t-5,t+1,dtype=np.int64))
    x=np.asarray(values)[ix]
    if not np.isfinite(x).all():raise ValueError('Missing/nonfinite hourly interval')
    return np.sum(x,axis=0,dtype=np.float64)


def below_ground(sp,level_hpa):
    sp=np.asarray(sp)
    if not np.isfinite(sp).all() or np.any(sp<=0):raise ValueError('Invalid surface pressure Pa')
    return level_hpa*100>sp


def fit_train_stats(states,qc,train_indices):
    """Unique train-X states only; no validation/test states or future labels."""
    indices=np.unique(np.asarray(train_indices,dtype=np.int64))
    if not len(indices):raise ValueError('No train support')
    C=states.shape[1];s=np.zeros(C);ss=np.zeros(C);n=np.zeros(C,dtype=np.int64)
    for start in range(0,len(indices),64):
        a=np.asarray(states[indices[start:start+64]],dtype=np.float64)
        mask=(qc[indices[start:start+64]]==0)&np.isfinite(a)
        for c in range(C):
            x=a[:,c][mask[:,c]];n[c]+=len(x);s[c]+=x.sum();ss[c]+=np.square(x).sum()
    if (n==0).any():raise ValueError('Channel has no unmasked train support')
    mean=s/n;std=np.sqrt(np.maximum(ss/n-mean**2,0));scale=np.where(std>0,std,1)
    return dict(count=n.tolist(),mean=mean.tolist(),std=std.tolist(),scale=scale.tolist(),
        ddof=0,fit_role='unique_train_history_only',train_state_indices=indices.tolist(),
        train_state_indices_sha256=m.digest(indices.tolist()))


def purge_check(windows):
    roles=['train','validation','test']
    for left,right in zip(roles,roles[1:]):
        a=[r for r in windows if r['split']==left];b=[r for r in windows if r['split']==right]
        if not a or not b:raise ValueError('Missing split')
        if max(r['origin_hour']+360 for r in a)>=min(r['origin_hour']+6 for r in b):
            raise ValueError('Cross-split target interval overlap')
    if len({r['origin_hour'] for r in windows})!=len(windows):raise ValueError('Duplicate origin identity')


def finalized_sources(plan):
    sources=[]
    for row in plan['requests']:
        p=Path(plan['output_root'])/row['output'];receipt=p.with_suffix('.receipt.json')
        record=m.read(receipt)
        if record['request_id']!=row['id'] or record['bytes']!=p.stat().st_size or record['sha256']!=m.sha(p):
            raise ValueError('Raw identity/SHA mismatch')
        if record['qc']['status']!='PASS_ACQUISITION_QC':raise ValueError('No acquisition QC')
        validate_grib(p,row)
        if record['plan_sha256']!=m.digest(plan):raise ValueError('Receipt plan mismatch')
        sources.append((p,row,record['sha256']))
    pilot=m.read(PILOT/'acquisition_state.json')['jobs']['pressure']
    p=ROOT/pilot['raw_path']
    if m.sha(p)!=pilot['sha256']:raise ValueError('Pilot changed')
    row=dict(family='pressure',tile='D1',request=pilot['request'],short_names=['t','q','u','v','z'])
    validate_grib(p,row)
    sources.append((p,row,pilot['sha256']))
    return sources


def validate_grib(path,row):
    """Independent builder check; no network, downloader, mutable GRIB index/cache."""
    import eccodes as ec
    q=row['request'];area=q['area'];n,w,s,e=area
    grid={(y/4,x/4) for y in range(int(s*4),int(n*4)+1) for x in range(int(w*4),int(e*4)+1)}
    times={int(datetime(int(y),int(mm),int(d),int(t[:2]),tzinfo=timezone.utc).timestamp()//3600)
        for y,mm,d,t in itertools.product(q['year'],q['month'],q['day'],q['time'])}
    levels=list(map(int,q.get('pressure_level',[0])))
    expected=set(itertools.product(times,row['short_names'],levels));seen=set()
    units={'2t':'K','2d':'K','10u':'m s**-1','10v':'m s**-1','tp':'m','ssr':'J m**-2','str':'J m**-2',
           't':'K','q':'kg kg**-1','u':'m s**-1','v':'m s**-1','z':'m**2 s**-2','sp':'Pa'}
    with Path(path).open('rb') as f:
        while True:
            g=ec.codes_grib_new_from_file(f)
            if g is None:break
            try:
                get=lambda k:ec.codes_get(g,k)
                h=int(datetime.strptime(f"{int(get('validityDate')):08d}{int(get('validityTime')):04d}",'%Y%m%d%H%M').replace(tzinfo=timezone.utc).timestamp()//3600)
                v=get('shortName');level=int(get('level')) if 'pressure_level' in q else 0
                key=(h,v,level)
                if key not in expected or key in seen:raise ValueError('Duplicate/unexpected GRIB identity')
                if get('class')!='ea' or str(get('expver')) not in {'0001','1'} or get('units')!=units[v]:raise ValueError('Wrong ERA5/unit/version')
                duration=int(get('endStep'))-int(get('startStep'))
                if row['family']=='surface_hourly':
                    if get('stepType')!='accum' or get('dataType')!='fc' or duration!=1 or int(get('stepUnits'))!=1:raise ValueError('Wrong hourly interval')
                else:
                    issue=int(datetime.strptime(f"{int(get('dataDate')):08d}{int(get('dataTime')):04d}",'%Y%m%d%H%M').replace(tzinfo=timezone.utc).timestamp()//3600)
                    if get('stepType')!='instant' or get('dataType')!='an' or int(get('endStep'))!=0 or duration!=0 or issue!=h:raise ValueError('Wrong analysis time')
                if 'pressure_level' in q and get('typeOfLevel')!='isobaricInhPa':raise ValueError('Wrong vertical level')
                coords=list(zip(ec.codes_get_array(g,'latitudes'),ec.codes_get_array(g,'longitudes')))
                if set(coords)!=grid or len(coords)!=len(grid):raise ValueError('Exact coordinate mismatch')
                if get('numberOfMissing') or not np.isfinite(ec.codes_get_values(g)).all():raise ValueError('Invalid GRIB numerical values')
                seen.add(key)
            finally:ec.codes_release(g)
    if seen!=expected:raise ValueError('Missing GRIB messages')
    return dict(status='PASS',messages=len(seen))


def build(plan,output):
    report=preflight(plan)
    if report['missing']:raise ValueError('Missing finalized input payloads; run preflight for exact expected paths')
    output=Path(output).resolve()
    if output.is_relative_to(CANON) or output==ROOT or output.is_relative_to(PILOT):raise ValueError('Forbidden output')
    anchor=output
    while not anchor.exists():anchor=anchor.parent
    if shutil.disk_usage(anchor).free<report.get('build_and_export_reserve_bytes',0):raise ValueError('Insufficient build/export reserve; no cohort reduction')
    output.mkdir(parents=True,exist_ok=False)
    (output/'RUN_INCOMPLETE').write_text('No accepted dataset until completion\n')
    try:return _build(plan,output)
    except Exception as exc:
        jsonwrite(output/'failed_run.json',dict(status='FAILED_DATASET_BUILD',type=type(exc).__name__,reason=str(exc)));raise


def _build(plan,out):
    import eccodes as ec
    from numpy.lib.format import open_memmap
    # Canonical payloads are byte-bound to original manifest, never modified.
    canon_manifest=m.read(CANON/'manifest.json')
    for name,meta in canon_manifest['files'].items():
        if m.sha(CANON/name)!=meta['sha256']:raise ValueError('Canonical changed: '+name)
    sources=finalized_sources(plan)
    with REQ.open(encoding='utf-8') as f:required=sorted({int(r['valid_hour']) for r in csv.DictReader(f)})
    times=np.asarray(required,dtype=np.int64);T=len(times);time_index={h:i for i,h in enumerate(required)}
    endpoint_to_state={h-k:i for i,h in enumerate(required) for k in range(6)}
    lat=np.arange(19,8.9,-.25);lon=np.arange(104,114.1,.25)
    coords={(float(y),float(x)):(i,j) for i,y in enumerate(lat) for j,x in enumerate(lon)}
    schema=m.read(CANON/'schema.json');canonical_times=np.load(CANON/'valid_hour.npy',mmap_mode='r',allow_pickle=False)
    base=np.load(CANON/'states.npy',mmap_mode='r',allow_pickle=False);baseqc=np.load(CANON/'qc.npy',mmap_mode='r',allow_pickle=False)
    cidx=exact_indices(canonical_times,times)
    if np.any(baseqc[cidx]) or not np.isfinite(base[cidx]).all():raise ValueError('Invalid canonical history')
    state=open_memmap(out/'states.npy',mode='w+',dtype='float64',shape=(T,17,41,41));state[:]=np.nan
    qc=open_memmap(out/'qc.npy',mode='w+',dtype='uint8',shape=state.shape);qc[:]=MISSING
    sp=open_memmap(out/'sp.npy',mode='w+',dtype='float64',shape=(T,41,41));sp[:]=np.nan
    count=open_memmap(out/'hourly_count.npy',mode='w+',dtype='uint8',shape=(T,3,41,41));count[:]=0
    d0=[]
    for iy,y in enumerate(schema['latitude']):
        for ix,x in enumerate(schema['longitude']):
            dy,dx=coords[y,x];d0.append((dy,dx))
            state[:,:,dy,dx][:,:7] = base[cidx,:,iy,ix]  # explicit source coordinate order
            qc[:,:7,dy,dx]=0;count[:,:,dy,dx]=6
    # Metadata provenance is streamed, not millions of records retained in RAM.
    seen=set();files=[]
    with (out/'message_lineage.csv').open('x',newline='',encoding='utf-8') as lf:
        writer=csv.DictWriter(lf,fieldnames=['source_id','path','sha256','offset','valid_hour','reference_date','reference_time','variable','level','tile','unit','startStep','endStep','stepType','minimum','maximum'])
        writer.writeheader()
        for source_id,(path,row,hash_) in enumerate(sources):
            files.append(dict(source_id=source_id,path=str(path),sha256=hash_,family=row['family'],tile=row['tile']))
            with path.open('rb') as f:
                while True:
                    offset=f.tell();g=ec.codes_grib_new_from_file(f)
                    if g is None:break
                    try:
                        get=lambda k:ec.codes_get(g,k)
                        h=int(datetime.strptime(f"{int(get('validityDate')):08d}{int(get('validityTime')):04d}",'%Y%m%d%H%M').replace(tzinfo=timezone.utc).timestamp()//3600)
                        v=get('shortName');level=int(get('level')) if row['family']=='pressure' else 0
                        key=(h,v,level,row['tile'])
                        if key in seen:raise ValueError('Duplicate/conflicting raw identity')
                        seen.add(key)
                        pairs=list(zip(ec.codes_get_array(g,'latitudes'),ec.codes_get_array(g,'longitudes')))
                        ij=[coords[y,x] for y,x in pairs];yy=np.array([p[0] for p in ij]);xx=np.array([p[1] for p in ij])
                        values=ec.codes_get_values(g)
                        if row['family']=='surface_hourly':
                            ti=endpoint_to_state[h];ci=CHANNELS.index(v);ai=ci-4
                            prior=count[ti,ai,yy,xx]
                            if np.any(prior>=6):raise ValueError('More than six intervals/overlap with canonical D0')
                            total=np.where(prior==0,0,state[ti,ci,yy,xx])+values*(1000 if v=='tp' else 1)
                            state[ti,ci,yy,xx]=total;count[ti,ai,yy,xx]=prior+1
                        elif v=='sp':
                            ti=time_index[h]
                            if np.isfinite(sp[ti,yy,xx]).any():raise ValueError('Duplicate SP grid values')
                            sp[ti,yy,xx]=values
                        else:
                            ti=time_index[h];ci=CHANNELS.index(f'{v}_{level}' if level else v)
                            if np.isfinite(state[ti,ci,yy,xx]).any():raise ValueError('Duplicate/overlapping grid values')
                            state[ti,ci,yy,xx]=values;qc[ti,ci,yy,xx]=0
                        writer.writerow(dict(source_id=source_id,path=str(path),sha256=hash_,offset=offset,valid_hour=h,
                            reference_date=get('dataDate'),reference_time=get('dataTime'),variable=v,level=level,tile=row['tile'],unit=get('units'),startStep=get('startStep'),endStep=get('endStep'),
                            stepType=get('stepType'),minimum=float(values.min()),maximum=float(values.max())))
                    finally:ec.codes_release(g)
    physical=[]
    for start in range(0,T,64):
        stop=min(start+64,T)
        if not np.all(count[start:stop]==6):raise ValueError('Incomplete six-hour intervals; no zero filling')
        qc[start:stop,4:7]=0
        if not np.isfinite(state[start:stop]).all():raise ValueError('Missing canonical state')
        for level,offset in [(850,7),(500,12)]:
            mask=below_ground(sp[start:stop],level)
            qc[start:stop,offset:offset+5]=np.where(mask[:,None],BELOW_GROUND,0)
        for c in range(17):
            physical.append(dict(start_index=start,channel=CHANNELS[c],below_ground=int((qc[start:stop,c]==BELOW_GROUND).sum()),
                minimum=float(state[start:stop,c].min()),maximum=float(state[start:stop,c].max()),
                negative_values=int((state[start:stop,c]<0).sum()),unit=UNITS[c]))
    windows=pq.read_table(CANON/'windows.parquet',filters=[('L','=',28),('H','=',60)]).to_pylist()
    purge_check(windows);train_ix=[];records=[]
    for r in windows:
        ix=history_indices(times,r['origin_hour'])
        if r['split']=='train':train_ix.extend(ix.tolist())
        y=np.arange(r['origin_hour']+6,r['origin_hour']+361,6,dtype=np.int64)
        yi=exact_indices(canonical_times,y)
        if np.any(baseqc[yi]) or not np.isfinite(base[yi]).all():raise ValueError('Invalid Y future labels')
        rr=dict(r,x_state_indices=ix.tolist(),y_canonical_indices=yi.tolist())
        rr['D0_all_history_above_ground']=not any(np.any(qc[ix,7:,dy,dx]) for dy,dx in d0)
        rr['D1_masked_history_available']=True
        records.append(rr)
    # Preserve all origins; eligibility/masks are explicit, never silently drop an origin.
    pq.write_table(pa.Table.from_pylist(records),out/'windows.parquet')
    norm=fit_train_stats(state,qc,train_ix)
    jsonwrite(out/'normalization.json',norm)
    jsonwrite(out/'schema.json',dict(version=out.name,channels=CHANNELS,units=UNITS,shape=list(state.shape),latitude=lat.tolist(),longitude=lon.tolist(),
        cadence_hours=6,history_steps=28,horizons=[1,4,12,28,60],target='unchanged canonical surface [H,7,6,3]',
        available_at=None,experiment='retrospective ERA5 final; not operational replay',
        qc_bits={'1':'missing: must be zero in accepted payload','2':'below ground p_hPa*100 > sp; exclude from normalization; retain raw values'},
        sp_role='QC auxiliary, excluded from 17 feature channels',D0_coordinates=d0,
        masks='No imputation; future masked encoder may use a documented sentinel only together with mask',
        training_go=False,mask_encoder_protocol='PENDING_KAGGLE_TRAINING_GATE'))
    jsonwrite(out/'raw_sources.json',files)
    jsonwrite(out/'canonical_binding.json',dict(path=str(CANON),manifest_sha256=m.sha(CANON/'manifest.json'),files=canon_manifest['files']))
    jsonwrite(out/'acquisition_binding.json',dict(plan_sha256=m.digest(plan),source='finalized QC receipts + original pilot',available_at=None))
    np.save(out/'valid_hour.npy',times,allow_pickle=False)
    import pandas as pd
    pd.DataFrame(physical).to_csv(out/'processing_metrics.csv',index=False)
    pd.DataFrame(records).groupby('split').agg(origins=('origin_hour','count'),D0_unmasked_origins=('D0_all_history_above_ground','sum')).to_csv(out/'sample_counts.csv')
    for a in [state,qc,sp,count]:a.flush();a._mmap.close()
    for a in [base,baseqc,canonical_times]:a._mmap.close()
    # Snapshot builder/normalizer, test environment and all output hashes.
    shutil.copyfile(Path(__file__),out/'builder_source.py')
    jsonwrite(out/'config.json',dict(plan_sha256=m.digest(plan),seed=None,deterministic=True,L=28,H=60,grid='D1 -> D0 targets',dtype='float64'))
    jsonwrite(out/'environment.json',dict(python=sys.version,numpy=np.__version__,utc=datetime.now(timezone.utc).isoformat()))
    (out/'methods_report.md').write_text('Network-free builder; exact GRIB identity/units/interval QC, original canonical D0/Y, no regrid/fill/clip. Unique train-history normalization only.\n',encoding='utf-8')
    (out/'results_report.md').write_text(f'VERIFIED build: {T} required history states, {len(records)} origins retained. See processing/sample tables and explicit below-ground masks. GO dataset QC; NO-GO training/operational use until Kaggle protocol gate.\n',encoding='utf-8')
    jsonwrite(out/'completion.json',dict(status='BUILT_PENDING_INDEPENDENT_KAGGLE_QC',origins=len(records),training_go=False))
    (out/'RUN_INCOMPLETE').unlink()
    jsonwrite(out/'manifest.json',dict(files={p.name:dict(sha256=m.sha(p),bytes=p.stat().st_size) for p in out.iterdir() if p.is_file()},status='BUILT_PENDING_KAGGLE_QC'))
    return verify(out)


def verify(dataset):
    dataset=Path(dataset)
    if (dataset/'RUN_INCOMPLETE').exists():raise ValueError('Incomplete dataset')
    manifest=m.read(dataset/'manifest.json')
    for name,meta in manifest['files'].items():
        if Path(name).name!=name or m.sha(dataset/name)!=meta['sha256']:raise ValueError('Dataset hash mismatch')
    axis=np.load(dataset/'valid_hour.npy',allow_pickle=False)
    state=np.load(dataset/'states.npy',mmap_mode='r',allow_pickle=False);qc=np.load(dataset/'qc.npy',mmap_mode='r',allow_pickle=False)
    sp=np.load(dataset/'sp.npy',mmap_mode='r',allow_pickle=False)
    counts=np.load(dataset/'hourly_count.npy',mmap_mode='r',allow_pickle=False)
    if state.shape!=(len(axis),17,41,41) or qc.shape!=state.shape:raise ValueError('Shape mismatch')
    for start in range(0,len(axis),64):
        if not np.isfinite(state[start:start+64]).all() or np.any(qc[start:start+64]&MISSING):raise ValueError('Missing/nonfinite state')
        if not np.all(counts[start:start+64]==6) or np.any(qc[start:start+64,:7]):raise ValueError('Surface interval/QC mismatch')
        for level,offset in [(850,7),(500,12)]:
            expected_mask=np.broadcast_to(below_ground(sp[start:start+64],level)[:,None]*BELOW_GROUND,qc[start:start+64,offset:offset+5].shape)
            if not np.array_equal(qc[start:start+64,offset:offset+5],expected_mask):raise ValueError('Below-ground mask mismatch')
    windows=pq.read_table(dataset/'windows.parquet').to_pylist();purge_check(windows)
    train=[]
    for r in windows:
        ix=history_indices(axis,r['origin_hour'])
        if ix.tolist()!=r['x_state_indices']:raise ValueError('History/window mismatch')
        if r['split']=='train':train.extend(ix.tolist())
    norm=m.read(dataset/'normalization.json')
    if norm['train_state_indices']!=sorted(set(train)):raise ValueError('Non-train normalization indices')
    expected=fit_train_stats(state,qc,train)
    if expected!=norm:raise ValueError('Normalization recomputation mismatch')
    for a in [state,qc,sp,counts]:a._mmap.close()
    return dict(status='VERIFIED_DATASET_STRUCTURE_NORMALIZATION',origins=len(windows),training_go=False)


def package(dataset,output):
    dataset=Path(dataset);output=Path(output)
    verify(dataset)
    binding=m.read(dataset/'canonical_binding.json');canonical=Path(binding['path'])
    if m.sha(canonical/'manifest.json')!=binding['manifest_sha256']:raise ValueError('Canonical binding mismatch')
    if m.sha(Path(__file__))!=m.sha(dataset/'builder_source.py'):raise ValueError('Builder source version changed since dataset build')
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
        for p in dataset.iterdir():
            if p.is_file():z.write(p,'dataset/'+p.name)
        for name,meta in binding['files'].items():
            if m.sha(canonical/name)!=meta['sha256']:raise ValueError('Canonical payload changed')
            z.write(canonical/name,'canonical/'+name)
        z.write(canonical/'manifest.json','canonical/manifest.json')
        # Deliberately no acquisition program/client/credential files.
        z.write(Path(__file__),'code/multilevel_dataset.py')
    return dict(status='PACKAGED_VALIDATION_ONLY',path=str(output),sha256=m.sha(output),training_go=False)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['preflight','build','verify','package'])
    p.add_argument('--plan',type=Path);p.add_argument('--output',type=Path);p.add_argument('--dataset',type=Path)
    a=p.parse_args()
    if a.command in {'preflight','build'}:
        if not a.plan:p.error('--plan required')
        plan=m.read(a.plan);r=preflight(plan) if a.command=='preflight' else build(plan,a.output)
    else:r=verify(a.dataset) if a.command=='verify' else package(a.dataset,a.output)
    print(json.dumps(r,indent=2))


if __name__=='__main__':main()

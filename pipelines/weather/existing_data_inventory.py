"""Read-only local weather inventory and exact Phase4B history-support audit.

Never imports acquisition/production workers, opens pickle, calls a provider,
or writes in data/. Manifest-bound full-scan metadata is reused only when the
current physical file SHA256 matches. New GRIB payloads are decoded locally.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import eccodes as ec
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import yaml

csv.field_size_limit(16*1024*1024)

ROOT=Path(__file__).resolve().parents[2]
RUN='phase4b_existing_data_inventory_v2_20261123'
OUT=Path('reports/weather_ai/phase4b_inventory')/RUN
CANON=Path('data/weather/research/era5_state/era5_surface_6h_v1_20261121')
OLD=Path('reports/weather_ai/data_inventory.csv')
COVER=Path('reports/weather_ai/variable_coverage.csv')
PRUNE={'.git','node_modules','.venv','venv','site-packages','__pycache__','.agents','.codex','.aws','.pytest_cache'}
RAW={'.grib','.grib2','.grb','.grb2','.nc','.nc4','.netcdf'}
FORMATS=RAW|{'.parquet','.npy','.npz','.zip','.zarr'}
GRID_KEYS=['gridType','Ni','Nj','numberOfPoints','latitudeOfFirstGridPointInDegrees',
    'latitudeOfLastGridPointInDegrees','longitudeOfFirstGridPointInDegrees',
    'longitudeOfLastGridPointInDegrees','iDirectionIncrementInDegrees',
    'jDirectionIncrementInDegrees','iScansNegatively','jScansPositively']


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for part in iter(lambda:stream.read(2**20),b''):h.update(part)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path,obj):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')


def table(path,rows,columns=None):
    rows=list(rows);columns=columns or list(dict.fromkeys(k for r in rows for k in r)) or ['status','reason']
    with Path(path).open('w',newline='',encoding='utf-8') as stream:
        w=csv.DictWriter(stream,fieldnames=columns);w.writeheader();w.writerows(rows)


def iso(h):return pd.Timestamp(int(h)*3600,unit='s',tz='UTC').isoformat()


def hour(date,time):
    return int(pd.Timestamp(datetime.strptime(f'{int(date):08d}{int(time):04d}','%Y%m%d%H%M'),tz='UTC').timestamp()//3600)


def grib_get(g,key,default=None):
    try:return ec.codes_get(g,key)
    except ec.CodesInternalError:return default


def ranges(hours,step=6):
    a=sorted(set(map(int,hours)));out=[]
    for left,right in zip(a,a[1:]):
        if right-left>step:out.append(dict(start=iso(left+step),end=iso(right-step),timestamps=(right-left)//step-1))
    return out


def required_indices(origins,history=28):
    a=np.asarray(origins,dtype=np.int64)
    if not len(a) or (a<history-1).any():raise ValueError('Invalid canonical origins')
    return np.unique((a[:,None]-np.arange(history,dtype=np.int64)).ravel())


def independent(meta):
    return meta.get('class')=='ea' and meta.get('dataType')=='an' and meta.get('stepType')=='instant' and meta.get('typeOfLevel') in ['surface','isobaricInhPa']


def compatible_unit(variable,unit):
    return unit in {'t':{'K'},'q':{'kg kg**-1','kg kg-1','kg/kg'},
        'u':{'m s**-1','m s-1'},'v':{'m s**-1','m s-1'},
        'z':{'m**2 s**-2','m2 s-2'},'sp':{'Pa'}}.get(variable,set())


def is_link(path):
    return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024))


def data_snapshot(root):
    """Identical before/after scope, including pre-existing cache file metadata."""
    root=Path(root)
    return {p.relative_to(root).as_posix():(p.stat().st_size,p.stat().st_mtime_ns)
        for p in (root/'data').rglob('*') if p.is_file()}


def exact_grid(meta,domain):
    lat=np.asarray(meta.get('latitude',[]));lon=np.asarray(meta.get('longitude',[]))
    wantlat=np.arange(domain['north'],domain['south']-.125,-.25)
    wantlon=np.arange(domain['west'],domain['east']+.125,.25)
    return meta.get('gridType')=='regular_ll' and meta.get('numberOfPoints')==len(lat)*len(lon) and set(wantlat).issubset(set(lat)) and set(wantlon).issubset(set(lon))


def physical_inventory(root):
    rows=[];errors=[];links=[]
    def failure(exc):errors.append(dict(path=exc.filename,status='NOT_AVAILABLE',reason=str(exc)))
    for here,dirs,names in os.walk(root,followlinks=False,onerror=failure):
        kept=[]
        for d in dirs:
            p=Path(here)/d
            if is_link(p):
                links.append(dict(path=str(p),resolved_path=str(p.resolve()),status='NOT_AVAILABLE_NOT_FOLLOWED'));continue
            if (d not in PRUNE or p.is_relative_to(root/'data')) and not p.is_relative_to(root/OUT):kept.append(d)
        dirs[:]=kept
        for name in names:
            p=Path(here)/name
            if name.startswith('.env') or p.is_symlink():continue
            try:
                st=p.stat();rel=p.relative_to(root).as_posix()
                if p.is_relative_to(root/'data') or p.suffix.lower() in FORMATS:
                    rows.append(dict(path=rel,real_path=str(p.resolve()),format=p.suffix.lower(),bytes=st.st_size,
                        mtime_ns=st.st_mtime_ns,in_data=p.is_relative_to(root/'data'),sha256='',status='VERIFIED_FILE_EXISTS'))
            except OSError as exc:failure(exc)
    return rows,errors,links


class Inventory:
    def __init__(self,root=ROOT):
        self.root=Path(root);self.out=self.root/OUT
        self.inputs={};self.checks=[];self.records=[];self.file_rows=[];self.path_refs=[]
        self.errors=[];self.new_grib=[];self.groups=[];self.archive=[];self.footers=[]
        self.cfg=read(self.root/'configs/weather_ai_phase4a.json')

    def track(self,p,expected=None,kind='source'):
        p=Path(p);p=p if p.is_absolute() else self.root/p
        st=p.stat();actual=sha(p);after=p.stat()
        if (st.st_size,st.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Source changed during read: '+str(p))
        if expected and actual!=expected:raise ValueError('Manifest/hash mismatch: '+str(p))
        key=p.relative_to(self.root).as_posix() if p.is_relative_to(self.root) else str(p)
        self.inputs[key]=dict(sha256=actual,bytes=st.st_size,kind=kind)
        return actual

    def check(self,name,passed,population):
        self.checks.append(dict(check=name,passed=bool(passed),population=population,status='VERIFIED' if passed else 'BLOCKER'))
        if not passed:raise ValueError('QC integrity failure '+name)

    def emit(self,name,rows,columns=None):table(self.out/(name+'.csv'),rows,columns)

    def discovery(self):
        self.file_rows,self.errors,links=physical_inventory(self.root)
        self.before_data=data_snapshot(self.root)
        self.emit('filesystem_links',links)
        # Discover references without resolving env vars or reading secrets.
        documents=[]
        for here,dirs,names in os.walk(self.root,followlinks=False):
            dirs[:]=[d for d in dirs if d not in PRUNE and not is_link(Path(here)/d) and not (Path(here)/d).is_relative_to(self.out)]
            for name in names:
                p=Path(here)/name
                if (('manifest' in name.lower() and p.suffix=='.json') or
                    (p.is_relative_to(self.root/'configs') and p.suffix in ['.json','.yaml','.yml']) or
                    name in ['config.json','compose.yaml','docker-compose.yml']):documents.append(p)
        pattern=re.compile(r'(?:[A-Za-z]:[\\/][^\n\r\"<>|]+|(?:data|\.runtime)/[^\s\"<>|]+)')
        seen=set()
        def strings(obj,key=''):
            if re.search('password|secret|api_key|token|credential',key,re.I):return
            if isinstance(obj,dict):
                for k,v in obj.items():
                    if isinstance(k,str) and ('data/' in k.replace('\\','/') or re.match(r'^[A-Za-z]:[\\/]',k)):yield k
                    yield from strings(v,str(k))
            elif isinstance(obj,list):
                for v in obj:yield from strings(v,key)
            elif isinstance(obj,str):yield obj
        for p in documents:
            try:
                obj=read(p) if p.suffix=='.json' else yaml.safe_load(p.read_text(encoding='utf-8-sig'))
                for s in strings(obj):
                    s=s.replace('\\','/')
                    for match in pattern.finditer(s):
                        value=match.group(0).rstrip('.,;')
                        candidate=Path(value);candidate=candidate if candidate.is_absolute() else self.root/candidate
                        identity=(str(p),value)
                        if identity in seen:continue
                        seen.add(identity)
                        self.path_refs.append(dict(document=p.relative_to(self.root).as_posix(),reference=value,
                            resolved_path=str(candidate.resolve()),exists=candidate.exists(),
                            external=not candidate.resolve().is_relative_to(self.root),
                            scope='Reference only; contents/product not inferred from path'))
            except Exception as exc:self.errors.append(dict(path=str(p),status='NOT_AVAILABLE_CONFIG_PARSE',reason=str(exc)))
        # External existing weather raw/archive paths referenced by a manifest.
        # Missing or Kaggle/Linux paths are catalogued, never downloaded/mounted.
        known={r['real_path'] for r in self.file_rows}
        for r in self.path_refs:
            p=Path(r['resolved_path'])
            if r['external'] and r['exists'] and p.is_dir() and any(k in str(p).lower() for k in ['weather','era5','tigge']) and len(p.parts)>2:
                for here,dirs,names in os.walk(p,followlinks=False):
                    dirs[:]=[n for n in dirs if n not in PRUNE and not is_link(Path(here)/n)]
                    for name in names:
                        file=Path(here)/name
                        if file.suffix.lower() in FORMATS and str(file.resolve()) not in known:
                            st=file.stat();self.file_rows.append(dict(path=str(file),real_path=str(file.resolve()),format=file.suffix.lower(),bytes=st.st_size,mtime_ns=st.st_mtime_ns,in_data=False,sha256='',status='VERIFIED_EXTERNAL_CONFIGURED_DIRECTORY_FILE'));known.add(str(file.resolve()))
            if r['external'] and r['exists'] and p.is_file() and p.suffix.lower() in FORMATS and str(p.resolve()) not in known:
                st=p.stat();self.file_rows.append(dict(path=str(p),real_path=str(p.resolve()),format=p.suffix.lower(),bytes=st.st_size,mtime_ns=st.st_mtime_ns,in_data=False,sha256='',status='VERIFIED_EXTERNAL_REFERENCED_FILE'));known.add(str(p.resolve()))
        self.emit('configured_data_paths',self.path_refs)
        self.emit('discovery_documents',[dict(path=p.relative_to(self.root).as_posix(),sha256=sha(p),scope='JSON/YAML parsed for data path references, secrets excluded') for p in documents])
        self.storage()

    def storage(self):
        obj=yaml.safe_load((self.root/'compose.yaml').read_text(encoding='utf-8'));rows=[]
        for service,cfg in obj['services'].items():
            for item in cfg.get('volumes',[]):
                if not isinstance(item,str):continue
                parts=item.split(':');src,dst=parts[:2]
                bind=src.startswith('.')
                rows.append(dict(service=service,source=src,mount_target=dst,kind='bind' if bind else 'named_volume',
                    resolved_host_path=str((self.root/src).resolve()) if bind else '',
                    status='VERIFIED_DECLARED_BIND' if bind else 'NOT_AVAILABLE_CONTENTS',
                    reason='Declared mapping; host path inventoried if in project' if bind else 'Docker daemon unavailable in initial read-only probe; no container started, no object listing possible'))
        commands=[['docker','ps','--format','{{.ID}} {{.Names}} {{.Status}}'],['docker','volume','ls','--format','{{.Name}}']]
        logs=[]
        for command in commands:
            try:
                r=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=15)
                logs.append(dict(command=command,returncode=r.returncode,stdout=r.stdout,stderr=r.stderr))
            except (OSError,subprocess.TimeoutExpired) as exc:logs.append(dict(command=command,returncode=None,error=str(exc)))
        write(self.out/'storage_probe.json',dict(probes=logs,read_only=True,provider_calls=0,containers_started=0,
            conclusion='Named-volume contents not verified unless a successful local listing is present; no absence inferred'))
        self.emit('storage_volumes',rows)

    def inspect_files(self):
        self.track(OLD);self.track(COVER)
        old=pd.read_csv(self.root/OLD,keep_default_na=False)
        previous={r['sha256']:r for r in old.to_dict('records') if r.get('sha256') and r['kind'] in ['GRIB','NetCDF','Parquet','ZIP']}
        phase0_path='reports/weather_ai/phase0/research_reporting_v2_20261122/experiment_manifest.json'
        self.track(phase0_path);phase0=read(self.root/phase0_path)
        for rel in [OLD,COVER]:
            self.check('Phase0_metadata_source_'+rel.name,sha(self.root/rel)==phase0['inputs'][rel.as_posix()],'Bind previous full scan, do not load pickle caches')
        matched=set();raw_count=0
        for row in self.file_rows:
            p=Path(row['real_path']);ext=row['format']
            if ext in RAW or (ext=='.parquet' and row['in_data']) or (ext=='.zip' and row['in_data']):
                row['sha256']=self.track(p,kind='physical_data_read_only')
                record=previous.get(row['sha256'])
                if record:
                    matched.add(record['path']);row['metadata_evidence']='VERIFIED_BYTE_IDENTICAL_PHASE0_FULL_SCAN'
                    for key in ['source','variables','messages_or_rows','issue_start','issue_end','issue_count','valid_start','valid_end','valid_count','duplicate_rows_within_file','metadata']:
                        row[key]=record.get(key,'')
                    if ext in RAW:
                        row['phase4b_use']='Not inferred from path: see variable_coverage and new decode records'
                elif ext in RAW:
                    row['metadata_evidence']='DIRECT_NEW_METADATA_DECODE'
                    if ext in {'.grib','.grib2','.grb','.grb2'}:self.decode_grib(p,row)
                    else:self.inspect_netcdf(p,row)
                else:row['metadata_evidence']='FOOTER_OR_ARCHIVE_HEADER_ONLY; see per-format inventory'
            if ext=='.parquet':self.parquet_footer(p,row)
            elif ext=='.zip':self.zip_inventory(p,row)
            elif ext=='.npy':self.numpy_header(p,row)
            elif ext in RAW:raw_count+=1
        # Reuse global full-scan variable coverage only for source families whose
        # entire original GRIB payload is still physically present with same SHA.
        actual_sha={r['sha256'] for r in self.file_rows if r['sha256']}
        coverage=pd.read_csv(self.root/COVER,keep_default_na=False)
        valid_families=set()
        for source in sorted(set(old[old.kind=='GRIB'].source)):
            expected=old[(old.kind=='GRIB')&(old.source==source)]
            complete=all(r['sha256'] in actual_sha for r in expected.to_dict('records'))
            self.check('existing_full_scan_family_'+source,complete,str(len(expected))+' original raw payloads, content-addressed presence')
            if complete:valid_families.add(source)
        inherited=coverage[coverage.source.isin(valid_families)].copy()
        inherited['current_evidence']='VERIFIED current raw SHA + inherited full-message numerical/time/duplicate scan; no new million-message decode'
        self.emit('verified_historical_variable_coverage',inherited.to_dict('records'))
        self.emit('new_grib_message_inventory',self.new_grib)
        self.emit('new_grib_variable_summary',self.groups)
        self.emit('parquet_footers',self.footers)
        self.emit('archive_members',self.archive)
        duplicate=defaultdict(list)
        for r in self.file_rows:
            if r.get('sha256'):duplicate[r['sha256']].append(r['path'])
        self.emit('duplicate_file_hashes',[dict(sha256=k,files=len(v),paths=json.dumps(v),interpretation='Byte copies, not new meteorological states') for k,v in duplicate.items() if len(v)>1])
        print('Physical raw files',raw_count,'new decoded messages',len(self.new_grib),flush=True)

    def decode_grib(self,p,row):
        groups={};data_hashes={};decode_values=p.stat().st_size<=64*1024**2
        with p.open('rb') as stream:
            while True:
                offset=stream.tell();g=ec.codes_grib_new_from_file(stream)
                if g is None:break
                try:
                    meta={k:grib_get(g,k) for k in ['shortName','units','class','dataType','stream','expver','typeOfLevel','level','stepType','startStep','endStep','number']+GRID_KEYS}
                    valid=hour(grib_get(g,'validityDate'),grib_get(g,'validityTime'))
                    issue=hour(grib_get(g,'dataDate'),grib_get(g,'dataTime'))
                    lat=np.unique(ec.codes_get_array(g,'latitudes'));lon=np.unique(ec.codes_get_array(g,'longitudes'))
                    meta['latitude']=lat.tolist();meta['longitude']=lon.tolist()
                    missing=int(grib_get(g,'numberOfMissing',0));nonfinite=None;vmin=vmax=None;vh=None
                    if decode_values:
                        values=ec.codes_get_values(g);nonfinite=int((~np.isfinite(values)).sum())
                        usable=values[np.isfinite(values)]
                        if missing:usable=usable[usable!=grib_get(g,'missingValue',9999)]
                        if len(usable):vmin=float(usable.min());vmax=float(usable.max())
                        vh=hashlib.sha256(np.asarray(values,dtype='<f8').tobytes()).hexdigest()
                    identity=(issue,valid,meta['startStep'],meta['endStep'],meta['number'],meta['class'],meta['dataType'],meta['shortName'],meta['typeOfLevel'],meta['level'],json.dumps(meta['latitude']),json.dumps(meta['longitude']))
                    duplicate=identity in data_hashes;conflict=duplicate and data_hashes[identity]!=vh
                    data_hashes[identity]=vh
                    rec=dict(path=str(p.resolve()),sha256=row['sha256'],offset=offset,valid_hour=valid,valid_time=iso(valid),issue_time=iso(issue),
                        missing_values=missing,nonfinite_values=nonfinite,minimum=vmin,maximum=vmax,duplicate=duplicate,conflict=conflict,
                        status='VERIFIED_NUMERIC' if decode_values else 'VERIFIED_HEADER_ONLY',metadata_json=json.dumps(meta,sort_keys=True),
                        variable=meta['shortName'],level=meta['level'],unit=meta['units'],independent_analysis=independent(meta) and issue==valid and meta['endStep']==0,
                        unit_compatible=compatible_unit(meta['shortName'],meta['units']),
                        numeric_valid=decode_values and missing==0 and nonfinite==0)
                    self.new_grib.append(rec)
                    key=(meta['shortName'],meta['level'],meta['typeOfLevel'],meta['units'])
                    group=groups.setdefault(key,dict(meta=meta,records=[]));group['records'].append(rec)
                finally:ec.codes_release(g)
        for key,value in groups.items():
            records=value['records'];hours=sorted({r['valid_hour'] for r in records});m=value['meta']
            summary=dict(path=str(p.resolve()),sha256=row['sha256'],variable=key[0],level=key[1],typeOfLevel=key[2],unit=key[3],
                timestamps=len(hours),start=iso(hours[0]),end=iso(hours[-1]),cadence_hours=6,gaps=json.dumps(ranges(hours)),
                messages=len(records),duplicates=sum(r['duplicate'] for r in records),conflicts=sum(r['conflict'] for r in records),
                missing_values=sum(r['missing_values'] for r in records),numeric_decode=decode_values,
                nonfinite_values=sum(r['nonfinite_values'] for r in records) if decode_values else None,
                spatial_metadata=json.dumps(m,sort_keys=True),independent_analysis=independent(m),status='VERIFIED')
            self.groups.append(summary)
        row.update(source='DIRECT_GRIB_PRODUCT_METADATA',variables=';'.join(sorted({k[0] for k in groups})),
            messages_or_rows=sum(len(g['records']) for g in groups.values()),valid_count=len({r['valid_hour'] for g in groups.values() for r in g['records']}),
            metadata=json.dumps([g['meta'] for g in groups.values()],sort_keys=True))

    def inspect_netcdf(self,p,row):
        # Unknown NetCDF is not assumed ERA5 from variable/file names.
        try:
            import xarray as xr
            with xr.open_dataset(p,cache=False,decode_times=False) as ds:
                row['metadata']=json.dumps(dict(sizes=dict(ds.sizes),variables={n:dict(dims=list(v.dims),attrs=dict(v.attrs)) for n,v in ds.variables.items()},attrs=dict(ds.attrs)),default=str)
                row['variables']=';'.join(ds.data_vars);row['phase4b_use']='NOT_AVAILABLE product lineage; no filename inference'
        except Exception as exc:self.errors.append(dict(path=str(p),status='NOT_AVAILABLE_NETCDF',reason=str(exc)))

    def parquet_footer(self,p,row):
        try:
            with pq.ParquetFile(p) as f:
                self.footers.append(dict(path=str(p.resolve()),bytes=p.stat().st_size,rows=f.metadata.num_rows,row_groups=f.metadata.num_row_groups,
                    schema=str(f.schema_arrow),status='VERIFIED_FOOTER',time_coverage_evidence=row.get('metadata_evidence','NOT_AVAILABLE'),
                    source_metadata=row.get('metadata',''),independent_upper_air='NOT_PROVEN_BY_SCHEMA_OR_FORECAST_REFERENCE'))
        except Exception as exc:self.errors.append(dict(path=str(p),status='NOT_AVAILABLE_PARQUET',reason=str(exc)))

    def numpy_header(self,p,row):
        try:
            with p.open('rb') as stream:
                version=np.lib.format.read_magic(stream)
                shape,fortran,dtype=np.lib.format._read_array_header(stream,version)
            row['array_shape']=str(shape);row['array_dtype']=str(dtype)
            row['array_evidence']='VERIFIED header only; meteorological variables/product require schema and lineage; predictions are not reanalysis'
        except Exception as exc:self.errors.append(dict(path=str(p),status='NOT_AVAILABLE_NUMPY',reason=str(exc)))

    def zip_inventory(self,p,row):
        try:
            with zipfile.ZipFile(p) as archive:
                members=archive.infolist();raw=[i for i in members if Path(i.filename).suffix.lower() in RAW]
                self.archive.append(dict(path=str(p.resolve()),bytes=p.stat().st_size,members=len(members),
                    raw_members=len(raw),raw_member_paths=json.dumps([i.filename for i in raw]),
                    uncompressed_bytes=sum(i.file_size for i in members),status='VERIFIED_CENTRAL_DIRECTORY_NO_EXTRACTION',
                    reuse='Raw members require direct metadata decode before reuse; cached tensors require exact schema/lineage'))
                if raw:self.errors.append(dict(path=str(p),status='NOT_AVAILABLE_ARCHIVED_RAW_METADATA',reason='Raw members exist but not extracted; do not download duplicate raw until archive QC'))
        except Exception as exc:self.errors.append(dict(path=str(p),status='NOT_AVAILABLE_ARCHIVE',reason=str(exc)))

    def canonical_alignment(self):
        base=self.root/CANON;manifest=read(base/'manifest.json');self.track(base/'manifest.json')
        for name,rec in manifest['files'].items():self.track(base/name,rec['sha256'],'verified_canonical_payload')
        schema=read(base/'schema.json');times=np.load(base/'valid_hour.npy',allow_pickle=False)
        values=np.load(base/'states.npy',mmap_mode='r',allow_pickle=False);qc=np.load(base/'qc.npy',mmap_mode='r',allow_pickle=False)
        self.check('canonical_6h',np.all(np.diff(times)==6),str(len(times))+' explicit slots')
        self.check('canonical_QC_finite',np.array_equal(qc==0,np.isfinite(values)),'All7channels/18grid, no new state construction')
        good=(qc==0).reshape(len(times),-1).all(axis=1)
        windows=pd.read_parquet(base/'windows.parquet',filters=[('L','=',28),('H','=',60)])
        required=[];role_summary=[];hist_union=set();label_union=set()
        for split,part in windows.groupby('split',sort=False):
            origins=part.origin_index.to_numpy(np.int64);ix=required_indices(origins)
            labels=np.unique((origins[:,None]+np.arange(1,61)).ravel())
            self.check('surface_history_targets_'+split,bool(good[ix].all() and good[labels].all()),str(len(origins))+' frozen origins; actual masks')
            hist_union.update(map(int,ix));label_union.update(map(int,labels))
            for i in ix:required.append(dict(split=split,valid_hour=int(times[i]),valid_time=iso(times[i]),state_index=int(i),role='upper_air_and_sp_history_only'))
            role_summary.append(dict(split=split,origins=len(origins),first_origin=iso(times[origins.min()]),last_origin=iso(times[origins.max()]),
                upper_sp_history_timestamps=len(ix),history_start=iso(times[ix[0]]),history_end=iso(times[ix[-1]]),
                surface_target_timestamps=len(labels),surface_target_end=iso(times[labels[-1]]),H=60,L=28,lead_max_hours=360))
        self.emit('required_history_timestamps',required)
        hist=np.asarray(sorted(hist_union));required_hours=set(map(int,times[hist]))
        channel=[]
        for i,name in enumerate(schema['channels']):
            valid=(qc[:,i]==0).reshape(len(times),-1).all(axis=1)
            channel.append(dict(source=str(base.resolve()),variable=name,unit=schema['units'][i],grid_points=18,
                timeline_slots=len(times),valid_timestamps=int(valid.sum()),start=iso(times[valid][0]),end=iso(times[valid][-1]),
                gaps=json.dumps(ranges(times[valid])),duplicate_timestamps=len(times)-len(set(times.tolist())),
                incomplete_slots=int((~valid).sum()),status='VERIFIED_CURRENT_TENSOR_QC'))
        self.emit('canonical_surface_coverage',channel);self.emit('cohort_contract',role_summary)
        self.emit('required_history_by_year',[dict(year=int(y),timestamps=sum(pd.Timestamp(h*3600,unit='s',tz='UTC').year==y for h in required_hours)) for y in sorted({pd.Timestamp(h*3600,unit='s',tz='UTC').year for h in required_hours})])
        domains={d['id']:d for d in self.cfg['domains'] if d['id'] in ['D0','D1']}
        availability=defaultdict(set);assets=[]
        for record in self.new_grib:
            if not record['independent_analysis'] or not record['numeric_valid'] or record['conflict'] or not record['unit_compatible']:continue
            meta=json.loads(record['metadata_json']);v=record['variable'];level=int(record['level'])
            if not ((v in ['t','q','u','v','z'] and level in [500,850]) or v=='sp'):continue
            if v!='sp' and meta['typeOfLevel']!='isobaricInhPa':continue
            for domain,d in domains.items():
                if exact_grid(meta,d):availability[(domain,v,level)].add(record['valid_hour'])
        fields=[(v,level) for level in [850,500] for v in ['t','q','u','v','z']]+[('sp',0)]
        gap_summary=[];missing=[];matched=[]
        for v,level in fields:
            for domain in domains:
                have=availability[(domain,v,level)]&required_hours;absent=required_hours-have
                gap_summary.append(dict(domain=domain,variable=v,level_hpa=level if level else '',required_timestamps=len(required_hours),
                    reusable_timestamps=len(have),missing_in_accessible_scope=len(absent),
                    status='VERIFIED_LOCAL_MISSING' if absent else 'VERIFIED_LOCAL_PRESENT',
                    storage_limit='Named volumes not observable; this is not permission to acquire missing fields',
                    evidence='Direct independent GRIB metadata+finite/QC and exact subgrid; inherited surface-only raw cannot supply upperair'))
                for h in sorted(have):matched.append(dict(domain=domain,variable=v,level_hpa=level if level else '',valid_time=iso(h),valid_hour=h))
                # D0/D1 deficits have same time population here; retain the domain
                # axis explicitly and factor missing grid coordinates separately.
                for h in sorted(absent):missing.append(dict(domain=domain,variable=v,level_hpa=level if level else '',valid_hour=h,valid_time=iso(h),
                    status='MISSING_WITHIN_ACCESSIBLE_SCOPE',action='CHECK_EXISTING_UNOBSERVED_STORAGE_BEFORE_ANY_ACQUISITION'))
        self.emit('missing_variables_timestamps',missing);self.emit('matched_reusable_timestamps',matched);self.emit('variable_domain_readiness',gap_summary)
        assets=[dict(path=str(base.resolve()),format='NPY+Parquet+JSON',reuse='Existing7channel canonical surface/QC/lineage/windows',
            status='VERIFIED_REUSABLE_D0',caution='No data building or normalization refit in this audit')]
        assets += [dict(path=r['path'],format='GRIB',variable=r['variable'],level=r['level'],sha256=r['sha256'],timestamps=r['timestamps'],
            reuse='Exact D1 storage or exact-coordinate D0 subgrid after joint sp/below-ground QC',status='VERIFIED_NUMERIC_CANDIDATE',
            caution='Do not download these same field/time/grid bytes again; candidate is not full joint dataset acceptance') for r in self.groups if r['independent_analysis']]
        self.emit('reusable_assets',assets)
        origin_checks=[]
        for split,part in windows.groupby('split',sort=False):
            for domain in domains:
                pressure_ok=sp_ok=joint_ok=0
                for origin in part.origin_index.to_numpy(np.int64):
                    hs=set(map(int,times[origin-27:origin+1]));p_ok=all(hs<=availability[(domain,v,l)] for v,l in fields if v!='sp')
                    s_ok=hs<=availability[(domain,'sp',0)]
                    pressure_ok+=p_ok;sp_ok+=s_ok;joint_ok+=p_ok and s_ok
                origin_checks.append(dict(split=split,domain=domain,required_origins=len(part),complete_upper_air_history_origins=pressure_ok,
                    complete_sp_history_origins=sp_ok,joint_upper_sp_history_origins=joint_ok,
                    D1_surface_history_status='MISSING_1663_GRID_CELLS_PER_TIME' if domain=='D1' else 'VERIFIED_CANONICAL_18_CELLS',
                    gate='DATA_READY' if joint_ok==len(part) and domain=='D0' else 'NO-GO_INCOMPLETE_DATA'))
        self.emit('origin_readiness',origin_checks)
        d0coords={(float(a),float(b)) for a in schema['latitude'] for b in schema['longitude']}
        d1coords={(float(a),float(b)) for a in np.arange(19,8.875,-.25) for b in np.arange(104,114.125,.25)}
        self.emit('missing_D1_surface_grid_cells',[dict(latitude=a,longitude=b,variables='2t;2d;10u;10v;tp;ssr;str',required_times='required_history_timestamps.csv unique valid_hour',status='NOT_PRESENT_IN_VERIFIED_D0_SURFACE_GRID') for a,b in sorted(d1coords-d0coords)])
        self.emit('missing_D1_surface_timestamps',[dict(valid_hour=h,valid_time=iso(h),variables='2t;2d;10u;10v;tp;ssr;str',missing_grid_cells=1663,grid_list='missing_D1_surface_grid_cells.csv') for h in sorted(required_hours)])
        expected_pilot=self.root/'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/raw/surface_pressure.grib'
        self.emit('missing_declared_files',[dict(path=str(expected_pilot.resolve()),exists=expected_pilot.exists(),status='VERIFIED_PATH_ABSENT' if not expected_pilot.exists() else 'EXISTS_REQUIRES_QC',
            basis='Actual pressure_pilot.py output rule raw/{request_id}.grib and request_plan surface_pressure id',
            missing_timestamp_list='missing_variables_timestamps.csv, variable sp; pilot subset2018-01-08..14',
            other_file_names='NOT_AVAILABLE: full acquisition contract names logical fields/times, not provider filenames; do not invent missing physical files')])
        self.summary=dict(surface_timeline_slots=len(times),complete_surface_states=int(good.sum()),incomplete_slots=int((~good).sum()),
            required_history_timestamps=len(required_hours),required_origin_count=len(windows),upper_air_available_timestamps=len(availability[('D0','t',850)]&required_hours),
            missing_upper_air_timestamps_per_variable=len(required_hours-availability[('D0','t',850)]),missing_sp_timestamps=len(required_hours-availability[('D0','sp',0)]),
            grid18=schema['latitude']+schema['longitude'],core_DATA_READY=all(r['gate']=='DATA_READY' for r in origin_checks if r['domain']=='D0'),
            spatial_DATA_READY=False,volumes_fully_observable=False,upperair_required_for_future_labels=False,
            pressure_history_origins_by_split={r['split']:r['complete_upper_air_history_origins'] for r in origin_checks if r['domain']=='D0'},
            note='Phase4B direct Ysurface only: upperair/sp needed for L28history, not all360hfuture labels or every2018-2026timestamp')
        write(self.out/'readiness_summary.json',self.summary)
        # Arrays are read-only mmap; close explicitly on Windows.
        values._mmap.close();qc._mmap.close()

    def finish(self):
        self.emit('physical_file_inventory',self.file_rows)
        self.emit('discovery_and_QC_limitations',self.errors)
        self.emit('processing_metrics',[dict(metric='physical_files_in_data',value=len(self.before_data),unit='files',status='VERIFIED'),
            dict(metric='new_decoded_GRIB_messages',value=len(self.new_grib),unit='messages',status='VERIFIED'),
            dict(metric='new_model_metrics',value='',unit='',status='NOT_AVAILABLE',reason='Inventory only; no training or forecast evaluation')])
        after=data_snapshot(self.root)
        self.check('data_tree_unchanged',after==self.before_data,'All data files size/mtime unchanged; audited physical sources also hashed')
        write(self.out/'data_guard.json',dict(status='VERIFIED_UNCHANGED',files=len(after),before=self.before_data,after=after))
        write(self.out/'environment.json',dict(python=sys.version,platform=platform.platform(),at_utc=datetime.now(timezone.utc).isoformat(),
            report_date='2026-11-23',timezone='Asia/Saigon',seed=None,seed_reason='Deterministic inventory and exact set difference; no sampling/fitting',
            packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','eccodes','PyYAML']},command='python -X utf8 pipelines/weather/existing_data_inventory.py build'))
        write(self.out/'config.json',dict(phase4b_contract=self.cfg,source_hash_policy='Metadata reuse only after same SHA; direct decode of new raw',
            data_read_only=True,CDS_calls=0,downloads=0,job_submissions=0,polls=0,training=0,full_forecast_evaluation=False,
            pruned_dirs=sorted(PRUNE),raw_suffixes=sorted(RAW),unknown_storage_is_missing=False))
        failed=self.root/'reports/weather_ai/phase4b_inventory/phase4b_existing_data_inventory_v1_20261123'
        self.emit('engineering_attempts',[dict(run=failed.name,status='FAILED_NOT_ACCEPTED',
            reason='Guard compared pruned walk with unpruned rglob; one pre-existing production pyc omitted in baseline, no tracked file changed',
            evidence=str(failed/'failure_diagnostic.json'),correction='Same data_snapshot scope before/after; full current v2 inventory rerun, no reuse of failed acceptance'),
            dict(run=RUN,status='CURRENT_READ_ONLY_RUN',reason='Current completion determined by manifest/gate; no model fitting')])
        for name in ['failed_run.json','failure_diagnostic.json','failed_builder_snapshot.py']:
            p=failed/name
            if p.exists():self.track(p,kind='failed_engineering_attempt');target=self.out/'sources/failed_v1'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        for rel in ['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','configs/weather_ai_phase4a.json',
            'configs/weather_ai_phase4a1.json','compose.yaml','pipelines/weather/existing_data_inventory.py',
            'tests/test_weather_existing_data_inventory.py','pipelines/weather/pressure_pilot.py',
            'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/request_plan.json',
            'reports/weather_ai/phase4a/phase4a_readiness_v4_20261122/phase4b_protocol.md']:
            self.track(rel,kind='context_snapshot' if rel=='README.md' else 'audit_code_config_contract')
            target=self.out/'sources'/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(self.root/rel,target)
        for name in ['test_log.txt','test_execution.json']:
            source=self.root/'.runtime/weather_existing_data_inventory'/name
            self.track(source);shutil.copyfile(source,self.out/'sources'/name)
        test=read(self.out/'sources/test_execution.json')
        self.check('unit_tests_pass',test['returncode']==0 and test['code_sha256']==sha(Path(__file__)),'Actual software tests, no scientific skill metrics')
        self.emit('validation_checks',self.checks)
        reports(self)
        write(self.out/'completion.json',dict(status='COMPLETED_READ_ONLY_LOCAL_INVENTORY_WITH_STORAGE_VISIBILITY_LIMIT',at_utc=datetime.now(timezone.utc).isoformat(),checks=len(self.checks),
            gate='DATA_READY' if self.summary['core_DATA_READY'] else 'NO-GO_PHASE4B_INCOMPLETE_VERIFIED_DATA',
            acquisition='NOT_AUTHORIZED; search unobserved storage before any proposed missing-only acquisition'))
        (self.out/'RUN_INCOMPLETE.json').unlink()
        files={p.relative_to(self.out).as_posix():dict(sha256=sha(p),bytes=p.stat().st_size) for p in self.out.rglob('*') if p.is_file() and p.name!='experiment_manifest.json'}
        write(self.out/'experiment_manifest.json',dict(status='VERIFIED_LOCAL_INVENTORY',files=files,inputs=self.inputs,scope='Existing files and lightweight QC; named volumes not available; no global absence assertion'))


def reports(a):
    s=a.summary
    text=f'''# Kiểm kê dữ liệu hiện có và gate Phase4B

Ngày23/11/2026, Asia/Saigon. **VERIFIED:** kiểm kê filesystem thực tế, config/manifests, SHA256 và metadata. Không gọi CDS, submit/resume/poll job, download, training hoặc sửa dữ liệu. Đây là inventory và lightweight QC, không là model evaluation.

## Kết quả và phạm vi kiểm tra

Thư mục data/ được đi đệ quy kể cả file bị gitignore. Các raw, Parquet, NPY và ZIP khác trong project cũng được kiểm kê; đường dẫn ngoài project có trong config/manifests được đối chiếu tồn tại. physical_file_inventory.csv ghi đường dẫn thật, format, bytes, SHA khi đã hash, metadata và scope kiểm tra. Configured_data_paths.csv phân biệt path tham chiếu với payload đã xác minh; không suy nội dung từ tên file. Các môi trường/dependency được prune, ngoại trừ known fixtures nếu được phát hiện qua paths; chúng không là nguồn ERA5.

Docker daemon không truy cập được trong probe hiện tại. Named volumes của MinIO/PostgreSQL chưa được đọc nội dung; không khởi động container hoặc dịch vụ. storage_volumes.csv và storage_probe.json giữ declared mapping và lỗi thực tế. Vì vậy missing dưới đây có nghĩa thiếu trong accessible audited scope, không khẳng định mọi volume đều không có dữ liệu. Phải giải quyết visibility trước bất kỳ acquisition đề xuất nào.

## ERA5 surface và chuỗi canonical

Canonical hiện có {s['surface_timeline_slots']:,} slots, {s['complete_surface_states']:,} states đủ7biến/18grid và {s['incomplete_slots']:,} slots không đầy đủ. File states/QC/time/schema/lineage và windows được đối chiếu manifest; QC/finite và timestep được đọc lại. canonical_surface_coverage.csv ghi số timestamps hợp lệ, units, gaps cho từng biến. Các biến tích lũy là sáu giờ hoàn chỉnh theo contract cũ; inventory không tổng hợp hoặc fill lại dữ liệu.

Lưới target18điểm gồm latitude14,75→13,5 và longitude108,75→109,25, bước0,25°. Surface trên D0 tái sử dụng được. D1 cần41×41cells nhưng verified surface chỉ có18cells; thiếu1.663cells cho mỗi required history time. Exact coordinate list và timestamp list tách trong missing_D1_surface_grid_cells.csv và missing_D1_surface_timestamps.csv, không nhân bản hàng triệu point identities.

## ERA5 pressure levels và sp

Pressure pilot được đọc trực tiếp bằng ecCodes, từng message và toàn bộ numerical values của payload nhỏ. new_grib_message_inventory.csv giữ class/dataType, variable, level, unit, valid/issue time, grid, duplicate/conflict, missing/finite và min/max. Chỉ independent ERA5 analysis, đúng metadata, unit và exact-grid subsetting mới là candidate upper-air input; forecast TIGGE không thay thế được.

Trong required history support, hiện tái sử dụng được {s['upper_air_available_timestamps']} timestamps của pilot cho t/q/u/v/z tại850/500. Còn thiếu {s['missing_upper_air_timestamps_per_variable']:,} timestamps cho mỗi variable×level trên scope đã kiểm; sp thiếu {s['missing_sp_timestamps']:,} timestamps. Số cụ thể theo domain/biến/tầng nằm trong variable_domain_readiness.csv. Không coi các counts của variables/domains là số trạng thái độc lập. sp cần cho below-ground QC; chưa có sp thì pressure numeric finite vẫn chưa đủ joint acceptance.

File pilot được code/request plan định danh là raw/surface_pressure.grib hiện được đối chiếu trong missing_declared_files.csv. Với full dataset, contract chưa định danh physical filenames, nên không invent tên file nhà cung cấp. Logical missing identity là (domain,variable,level,valid_time); danh sách exact nằm trong missing_variables_timestamps.csv. Metadata của request/job không phải payload đã có.

## Đối chiếu Phase4B bằng cohort thực

Đọc lại windows L28/H60: {s['required_origin_count']:,} origins cần hợp {s['required_history_timestamps']:,} unique six-hourly history timestamps. required_history_timestamps.csv và required_history_by_year.csv là danh sách thực, có2014 và các năm sau2018 theo windows, không mặc định cần toàn calendar2018–2026. History cần28states tại/before origin; Y chỉ là7surface targets, đủ60steps đến360h. Upper-air/sp **không** bắt buộc cho toàn bộ360hfuture labels trong contract này. Thay sang joint upper-air prediction cần contract mới.

Origin_readiness.csv kiểm từng frozen origin theo đủ28history times, cả10upper fields và sp, riêng D0/D1. Không chọn origins theo event hay forecast error. D0 là core multilevel gate; D1 spatial còn yêu cầu expanded surface histories, chưa thể lấy surface18points làm complete41×41. Các target Y vẫn ở18điểm. Các role được giữ nguyên split, không xây dataset mới hoặc thay release.

## TIGGE/ECMWF, Gold và dữ liệu dẫn xuất

Mọi file raw đã có trong full audit cũ được hash lại trước khi tái dùng metadata toàn message/time/duplicate. verified_historical_variable_coverage.csv giữ exact coverage, variables/levels/units, member/lead, gaps và duplicate/conflict counts kế thừa trên các bytes đã xác minh. Đây không phải million-message decode mới. TIGGE/ECMWF class forecast, kể cả sp/850/500, không trở thành ERA5 analysis do trùng biến hoặc valid time. Ensemble archive metadata không chứng minh nhiều members hiện diện.

Parquet footer được đọc trực tiếp; các bảng byte-identical với full scan cũ có time/QC/duplicate metadata tương ứng. Gold/canonical pairs và predictions không là nguồn independent upper-air. NPY header chỉ xác minh shape/dtype khi không có schema/lineage; không suy variables từ filename. ZIP được đọc central directory, không extract; archive_members.csv ghi raw members để tránh bỏ sót hoặc tải trùng. Duplicate_file_hashes.csv tách bản sao bytes khỏi trạng thái khí tượng mới.

## Quyết định và bước tiếp theo

**{'DATA_READY' if s['core_DATA_READY'] else 'NO-GO Phase4B: joint verified dataset chưa đủ'}** dựa vào timestamp/field/grid/QC thực tế, không dựa roadmap. **GO** tái sử dụng canonical surface, byte-identical archives và pressure pilot sau bổ sung sp/QC phù hợp. **PROPOSED:** kiểm named-volume/storage còn chưa thấy; đối chiếu danh sách thiếu, sau đó nếu được cấp phép riêng mới cân nhắc missing-only acquisition. Không gửi request trong lượt này và không đề nghị tải trọn2018–2026.

Khi đủ fields, bước kế tiếp là read-only unit/grid/time/duplicate/below-ground QC, lock joint intersection và lineage, rồi build versioned dataset ở nhánh nghiên cứu riêng. Training và operational approval là gate khác. Surface pressure là QC auxiliary, không soil predictor. MOSV14/RAG và pilot state giữ nguyên. Hình/metric model mới NOT_AVAILABLE vì inventory không training hoặc full evaluation; các CSV đủ tái tạo counts, không có learning curve giả.
'''
    (a.out/'results_report.md').write_text(text,encoding='utf-8')
    (a.out/'methods_report.md').write_text('# Phương pháp kiểm kê chỉ đọc\n\n'+
        'Walk filesystem bằng os.walk, không dùng git-tracked file list. Parse config/manifests theo data path, không mở secrets/.env; không execute downloaded code/pickle. Hash raw/Parquet trong data; chỉ reuse Phase0 full-scan metadata nếu bytes khớp SHA, còn raw mới đọc metadata trực tiếp. Decode số toàn pilot nhỏ, không full forecast evaluation. Canonical arrays mmap read-only, đọc QC/finite và exact windows; required upper-air/sp là union L28 history, không Y360h. Missing identity được factor theo timestamp/field/domain và spatial grid, không invent provider filename. Volumes không truy cập ghi NOT_AVAILABLE, không suy absence. Source/code/config/test/environment được khóa hash; data file size/mtime trước/sau phải không đổi. Không cần model metrics/CI/learning curves trong data-only inventory.\n',encoding='utf-8')
    (a.out/'figures').mkdir();(a.out/'figures/README.md').write_text('No new scientific figures or model metrics. Inventory CSVs are the exact data-only evidence; no rendering required for this read-only lightweight audit.\n',encoding='utf-8')
    a.emit('model_comparison',[dict(model='Phase4B',metric='new forecasting skill',value='',status='NOT_AVAILABLE',reason='No training/model evaluation in read-only inventory')])


def verify(root=ROOT):
    root=Path(root);out=root/OUT;m=read(out/'experiment_manifest.json')
    if (out/'RUN_INCOMPLETE.json').exists():raise ValueError('Incomplete inventory')
    for name,r in m['files'].items():
        if sha(out/name)!=r['sha256']:raise ValueError('Output changed '+name)
    for name,r in m['inputs'].items():
        if r['kind']=='context_snapshot':continue
        p=Path(name);p=p if p.is_absolute() else root/p
        if sha(p)!=r['sha256']:raise ValueError('Audited source changed '+name)
    print(json.dumps(dict(status='VERIFIED',outputs=len(m['files']),inputs=len(m['inputs']),gate=read(out/'completion.json')['gate'])))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['build','verify']);args=parser.parse_args()
    if args.command=='verify':verify();return
    a=Inventory()
    if a.out.exists():raise FileExistsError('Never overwrite inventory version')
    a.out.mkdir(parents=True);write(a.out/'RUN_INCOMPLETE.json',dict(at_utc=datetime.now(timezone.utc).isoformat()))
    try:
        a.discovery();a.inspect_files();a.canonical_alignment();a.finish();verify()
    except Exception as exc:
        write(a.out/'failed_run.json',dict(status='FAILED_INCOMPLETE',error=type(exc).__name__,reason=str(exc)));raise


if __name__=='__main__':main()

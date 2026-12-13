"""Bounded ERA5 Phase4A.1 pilot. Credentials remain in memory, never evidence.

plan/submit/poll are separate so queued requests have durable handles and are
never resubmitted simply because an observation timed out. No full acquisition,
training, source-dataset writes, or automatic acceptance of provider terms.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests

from pipelines.weather import multilevel_readiness as evidence

ROOT=evidence.ROOT
VARIABLE_NAMES=dict(t='temperature',q='specific_humidity',u='u_component_of_wind',v='v_component_of_wind',z='geopotential')


def now():return datetime.now(timezone.utc).isoformat()


def locations(config):
    root=(ROOT/config['raw_root']).resolve()
    allowed=(ROOT/'data/weather/research/era5_pressure_pilot').resolve()
    if not root.is_relative_to(allowed):raise ValueError('Pilot target outside dedicated research root')
    return root,ROOT/'reports/weather_ai/phase4a1'/config['run_id']


def requests_plan(config):
    if any(config[k] for k in ['allow_full_acquisition','allow_training','allow_production_changes','allow_automatic_licence_acceptance']):
        raise ValueError('Forbidden Phase4A.1 permission')
    times=pd.date_range(config['pilot_start'],config['pilot_end'],freq='6h')
    if not 1<=len(times)<=28 or len(set(times.strftime('%Y-%m'))) != 1:
        raise ValueError('Only the single <=7day pilot window is authorized')
    if times[-1]>=pd.Timestamp('2024-01-01',tz='UTC') or times[0].hour!=0 or times[-1].hour!=18 or len(times)%4:
        raise ValueError('Pilot must contain full UTC6h days in train before2024')
    if config['max_submissions']!=2 or config['max_payload_bytes']>64*1024**2 or config['max_download_attempts_per_asset']>2:
        raise ValueError('Pilot request/byte/retry hard cap changed')
    if list(config['pressure_variables']) != ['t','q','u','v','z'] or config['pressure_levels_hpa'] != [850,500]:
        raise ValueError('Locked common variable/level contract changed')
    lat,lon=evidence.grid(config['domain'])
    if (len(lat),len(lon)) != (41,41):raise ValueError('D1 contract changed')
    common=dict(product_type=['reanalysis'],year=sorted(set(times.strftime('%Y'))),
        month=sorted(set(times.strftime('%m'))),day=sorted(set(times.strftime('%d'))),
        time=['00:00','06:00','12:00','18:00'],
        area=[config['domain'][k] for k in ['north','west','south','east']],
        data_format='grib',download_format='unarchived')
    # Native CDS ERA5 regular0.25 grid; exact returned coordinates are mandatory.
    return [dict(id='pressure',dataset='reanalysis-era5-pressure-levels',request=dict(common,
             variable=[VARIABLE_NAMES[v] for v in config['pressure_variables']],pressure_level=['850','500']),expected_messages=len(times)*10),
            dict(id='surface_pressure',dataset='reanalysis-era5-single-levels',request=dict(common,
             variable=['surface_pressure']),expected_messages=len(times))]


def atomic_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    evidence.write_json(temp,obj);os.replace(temp,path)


def init(config):
    root,report=locations(config)
    plan=requests_plan(config)
    if root.exists():
        prior=evidence.read_json(root/'config.json')
        if prior!=config:raise ValueError('Existing pilot config differs; use a new run ID')
        return root,report
    root.mkdir(parents=True);(root/'raw').mkdir()
    report.mkdir(parents=True,exist_ok=False)
    evidence.write_json(root/'config.json',config)
    evidence.write_json(root/'request_plan.json',dict(status='PROPOSED',displayed_before_submission=True,
        selected_dates=[config['pilot_start'],config['pilot_end']],requests=plan,
        expected_upper_messages=280,expected_sp_messages=28,grid=[41,41],
        max_payload_bytes=config['max_payload_bytes'],estimated_upper_plus_sp_bytes_low=816046,
        estimated_upper_plus_sp_bytes_high=1710940,estimate_source='Phase4A12/24bits+128/512B headers; not a measurement',
        target=root.relative_to(ROOT).as_posix(),explicit_grid_request=False,
        grid_reason='CDS regular ERA5 pressure/single products native0.25; decode must prove exact contract'))
    atomic_json(root/'acquisition_state.json',dict(status='PLANNED',created_at=now(),http_calls=0,
        submissions=0,payload_bytes_received=0,poll_rounds=0,jobs={},events=[]))
    evidence.write_json(report/'INCOMPLETE.json',dict(status='PILOT_PENDING',started_at=now()))
    return root,report


def safe_error(exc):
    response=getattr(exc,'response',None)
    status=getattr(response,'status_code',None)
    # No exception text/URLs/response bodies: they may contain credentials,
    # signed asset queries or account identity.
    needs=status in [401,403]
    return dict(exception=type(exc).__name__,http_status=status,
        status='NEEDS_USER_ACTION' if needs else 'REQUEST_ERROR',
        reason='authentication/entitlement/terms must be resolved by user; never auto-accept' if needs else
               'request/transport failure; original secret-bearing exception text intentionally not persisted')


class BudgetSession(requests.Session):
    def __init__(self,root,config):
        super().__init__();self.root=root;self.config=config

    def request(self,method,url,*args,**kwargs):
        state=evidence.read_json(self.root/'acquisition_state.json')
        if state['http_calls']>=self.config['max_http_calls']:raise RuntimeError('Hard HTTP-call cap reached')
        state['http_calls']+=1
        state['events'].append(dict(at=now(),event='http',method=method.upper(),host=urlparse(url).hostname))
        atomic_json(self.root/'acquisition_state.json',state)
        kwargs.setdefault('timeout',self.config['http_timeout_seconds'])
        kwargs['allow_redirects']=False  # every network call counts; no hidden redirect chain
        return super().request(method,url,*args,**kwargs)


def client_for(root,config):
    import cdsapi.api
    from ecmwf.datastores import Client
    _,key,verify=cdsapi.api.get_url_key_verify(None,None,None)
    if not key:raise RuntimeError('CDS credentials absent')
    return Client(url=config['source'],key=key,verify=verify,
        timeout=config['http_timeout_seconds'],maximum_tries=config['client_maximum_tries'],
        progress=False,cleanup=False,session=BudgetSession(root,config),
        log_callback=lambda *args,**kwargs:None)


def submit(config):
    root,report=init(config)
    if evidence.read_json(root/'acquisition_state.json')['status']=='PAUSED_WAITING_FOR_CDS':
        raise RuntimeError('Pilot paused by user; no submissions or downloads. Explicit resume required.')
    logging.disable(logging.CRITICAL)
    try:
        client=client_for(root,config)
        client.check_authentication()  # discard profile/identity response
        state=evidence.read_json(root/'acquisition_state.json')
        state['authentication_verified_at']=now();atomic_json(root/'acquisition_state.json',state)
        for item in requests_plan(config):
            state=evidence.read_json(root/'acquisition_state.json')
            if item['id'] in state['jobs']:continue
            if state['submissions']>=config['max_submissions']:raise RuntimeError('Hard submission cap reached')
            # Reserve before POST; uncertain POST is never silently repeated.
            state['submissions']+=1
            state['jobs'][item['id']]=dict(status='SUBMITTING',submitted_at=now(),dataset=item['dataset'],
                request=item['request'],expected_messages=item['expected_messages'],request_id=None)
            atomic_json(root/'acquisition_state.json',state)
            remote=client.submit(item['dataset'],item['request'])
            state=evidence.read_json(root/'acquisition_state.json')
            state['jobs'][item['id']].update(request_id=remote.request_id,status='SUBMITTED')
            state['status']='SUBMITTED';atomic_json(root/'acquisition_state.json',state)
        print(json.dumps(public_status(root),indent=2))
    except Exception as exc:
        state=evidence.read_json(root/'acquisition_state.json');error=safe_error(exc)
        # A missing config can fail before any HTTP status exists.
        if not (Path.home()/'.cdsapirc').exists() and not os.environ.get('CDSAPI_KEY'):
            error.update(status='NEEDS_USER_ACTION',reason='CDS credentials absent; configure locally, never paste key')
        state['status']=error['status'];state['events'].append(dict(at=now(),event='error',**error))
        atomic_json(root/'acquisition_state.json',state)
        print(json.dumps(error,indent=2))
    finally:logging.disable(logging.NOTSET)


def public_status(root):
    state=evidence.read_json(root/'acquisition_state.json')
    return {k:state[k] for k in ['status','http_calls','submissions','payload_bytes_received','poll_rounds']} | {
        'jobs':{k:{f:v.get(f) for f in ['request_id','status','bytes','sha256']} for k,v in state['jobs'].items()}}


def download_asset(root,config,name,results):
    size=results.content_length
    state=evidence.read_json(root/'acquisition_state.json')
    if size<=0 or size>config['max_single_asset_bytes'] or size+state['payload_bytes_received']>config['max_payload_bytes']:
        raise RuntimeError('Provider asset exceeds hard byte cap')
    location=results.location
    if urlparse(location).scheme!='https':raise RuntimeError('Non-HTTPS data asset refused')
    target=root/'raw'/f'{name}.grib';partial=target.with_suffix('.grib.partial')
    used=state['jobs'][name].get('download_attempts',0)
    if used>=config['max_download_attempts_per_asset']:raise RuntimeError('Lifetime asset retry cap reached')
    for attempt in range(used+1,config['max_download_attempts_per_asset']+1):
        started=time.perf_counter();start_utc=now();received=0
        state=evidence.read_json(root/'acquisition_state.json')
        state['jobs'][name]['download_attempts']=attempt
        atomic_json(root/'acquisition_state.json',state)
        existing=partial.stat().st_size if partial.exists() else 0
        headers={'Range':f'bytes={existing}-'} if existing else {}
        # New session has no CDS authorization header; signed URL never logged.
        try:
            with BudgetSession(root,config).get(location,headers=headers,stream=True,allow_redirects=False) as response:
                response.raise_for_status()
                if response.status_code not in [200,206]:raise RuntimeError('Unexpected asset response/redirect')
                if existing and response.status_code==206:
                    if not response.headers.get('Content-Range','').startswith(f'bytes {existing}-'):
                        raise RuntimeError('Resume Content-Range mismatch')
                    mode='ab'
                else:mode='wb'
                with partial.open(mode) as f:
                    for block in response.iter_content(65536):
                        if not block:continue
                        state=evidence.read_json(root/'acquisition_state.json')
                        if state['payload_bytes_received']+len(block)>config['max_payload_bytes']:
                            raise RuntimeError('Cumulative transfer byte cap reached')
                        state['payload_bytes_received']+=len(block);received+=len(block)
                        atomic_json(root/'acquisition_state.json',state);f.write(block)
            if partial.stat().st_size!=size:raise RuntimeError('Asset size mismatch')
            if target.exists():raise FileExistsError('Immutable raw target already exists')
            os.replace(partial,target)
            state=evidence.read_json(root/'acquisition_state.json')
            state['jobs'][name].update(status='DOWNLOADED',bytes=size,sha256=evidence.digest(target),
                downloaded_at=now(),download_started_at=start_utc,download_seconds=time.perf_counter()-started,
                attempts=attempt,source_asset_host=urlparse(location).hostname,
                raw_path=target.relative_to(ROOT).as_posix())
            atomic_json(root/'acquisition_state.json',state);return
        except Exception as exc:
            state=evidence.read_json(root/'acquisition_state.json')
            state['events'].append(dict(at=now(),event='download_error',asset=name,attempt=attempt,
                bytes_received=received,elapsed_seconds=time.perf_counter()-started,**safe_error(exc)))
            atomic_json(root/'acquisition_state.json',state)
            if attempt==config['max_download_attempts_per_asset']:raise RuntimeError('Bounded asset transfer failed') from None


def poll(config):
    root,report=init(config)
    if evidence.read_json(root/'acquisition_state.json')['status']=='PAUSED_WAITING_FOR_CDS':
        raise RuntimeError('Pilot paused by user; polling/download disabled. Explicit resume required.')
    logging.disable(logging.CRITICAL)
    try:
        state=evidence.read_json(root/'acquisition_state.json')
        if state['poll_rounds']>=config['max_poll_rounds']:raise RuntimeError('Poll-round cap reached; inspect known job handles, never resubmit')
        state['poll_rounds']+=1;atomic_json(root/'acquisition_state.json',state)
        client=client_for(root,config)
        for name,job in list(state['jobs'].items()):
            if job['status']=='DOWNLOADED':
                p=ROOT/job['raw_path']
                if evidence.digest(p)!=job['sha256']:raise RuntimeError('Previously downloaded raw hash mismatch')
                continue
            if not job.get('request_id'):
                raise RuntimeError('Submission outcome uncertain/no handle; manual account inspection needed, no duplicate POST')
            remote=client.get_remote(job['request_id'])
            snapshot=remote.json  # one authoritative GET, not repeated property GETs
            collection_id=snapshot['processID']
            if collection_id!=job['dataset']:
                raise RuntimeError('Provider job collection differs from locked request')
            status=snapshot['status']
            current=evidence.read_json(root/'acquisition_state.json')
            current['jobs'][name]['status']=status
            current['jobs'][name]['last_observed_at']=now()
            current['jobs'][name]['provider_collection_id']=collection_id
            current['jobs'][name]['provider_times']={k:snapshot.get(k) for k in ['created','started','finished','updated']}
            current['events'].append(dict(at=now(),event='job_observation',asset=name,request_id=job['request_id'],status=status))
            atomic_json(root/'acquisition_state.json',current)
            if status=='successful':download_asset(root,config,name,remote.get_results())
        state=evidence.read_json(root/'acquisition_state.json')
        state['status']='DOWNLOADED' if len(state['jobs'])==2 and all(j['status']=='DOWNLOADED' for j in state['jobs'].values()) else 'WAITING_PROVIDER'
        atomic_json(root/'acquisition_state.json',state);print(json.dumps(public_status(root),indent=2))
    except Exception as exc:
        state=evidence.read_json(root/'acquisition_state.json');error=safe_error(exc)
        state['status']=error['status'];state['events'].append(dict(at=now(),event='poll_error',**error))
        atomic_json(root/'acquisition_state.json',state);print(json.dumps(error,indent=2))
    finally:logging.disable(logging.NOTSET)


def resume(config):
    """Explicit local unlock only. Never submit, poll, cancel or download here."""
    root,_=locations(config)
    state=evidence.read_json(root/'acquisition_state.json')
    if state['status']!='PAUSED_WAITING_FOR_CDS':raise ValueError('Pilot is not paused')
    if len(state['jobs'])!=2 or any(not j.get('request_id') for j in state['jobs'].values()):
        raise ValueError('Missing original job handle; refuse replacement submissions')
    state['status']=state['status_before_pause']
    state['resumed_at_utc']=now()
    state['events'].append(dict(at=now(),event='explicit_local_resume',network_called=False,
        instruction='poll original handles when authorized; never resubmit existing jobs'))
    atomic_json(root/'acquisition_state.json',state)
    print(json.dumps(public_status(root),indent=2))


def decode_pilot(config):
    """Decode all small pilot messages, preserve missing/terrain flags and offsets."""
    import eccodes as ec
    import psutil
    root,report=locations(config)
    state=evidence.read_json(root/'acquisition_state.json')
    if state['status']!='DOWNLOADED':raise RuntimeError('Need both actual downloaded assets before decoding')
    canonical=root/'canonical'
    if canonical.exists():raise FileExistsError('Canonical pilot immutable; inspect existing manifest or use a new version')
    canonical.mkdir()
    times=pd.date_range(config['pilot_start'],config['pilot_end'],freq='6h')
    hours=np.asarray(times.view('int64')//3_600_000_000_000,dtype=np.int64)
    lat,lon=evidence.grid(config['domain']);expected_lat,expected_lon=np.meshgrid(lat,lon,indexing='ij')
    upper=np.full((len(times),2,5,len(lat),len(lon)),np.nan,dtype=np.float64)
    sp=np.full((len(times),len(lat),len(lon)),np.nan,dtype=np.float64)
    lineage=np.full((len(times),2,5),-1,dtype=np.int32);sp_lineage=np.full(len(times),-1,dtype=np.int32)
    index={int(h):i for i,h in enumerate(hours)};metadata=[];seen={};duplicates=0;conflicts=0
    units=dict(t={'K'},q={'kg kg**-1','kg kg-1'},u={'m s**-1','m s-1'},v={'m s**-1','m s-1'},z={'m**2 s**-2','m2 s-2'},sp={'Pa'})
    param_ids=dict(t=130,q=133,u=131,v=132,z=129,sp=134)
    rss=[psutil.Process().memory_info().rss]
    try:
        for source_name in ['pressure','surface_pressure']:
            job=state['jobs'][source_name];path=ROOT/job['raw_path']
            if evidence.digest(path)!=job['sha256']:raise ValueError('Raw byte hash differs from transfer receipt')
            with path.open('rb') as f:
                while True:
                    offset=f.tell();g=ec.codes_grib_new_from_file(f)
                    if g is None:break
                    try:
                        d={k:ec.codes_get(g,k) for k in ['shortName','paramId','typeOfLevel','level','units','class','dataType','stepType','dataDate','dataTime','validityDate','validityTime','Ni','Nj','gridType','startStep','endStep','numberOfMissing','edition','centre']}
                        var=d['shortName']
                        if var not in units or d['units'] not in units[var] or int(d['paramId'])!=param_ids[var]:raise ValueError('Variable/paramId/unit contract mismatch')
                        if d['class']!='ea' or d['dataType']!='an' or d['stepType']!='instant' or d['startStep']!=0 or d['endStep']!=0:
                            raise ValueError('Not ERA5 instantaneous analysis contract')
                        if (d['Ni'],d['Nj'],d['gridType'])!=(41,41,'regular_ll'):raise ValueError('Grid metadata mismatch')
                        actual_lat=ec.codes_get_array(g,'latitudes').reshape(41,41)
                        actual_lon=ec.codes_get_array(g,'longitudes').reshape(41,41)
                        if not np.array_equal(actual_lat,expected_lat) or not np.array_equal(actual_lon,expected_lon):
                            raise ValueError('Coordinates/order mismatch; no silent regrid or rounding')
                        valid=pd.to_datetime(str(d['validityDate'])+f"{int(d['validityTime']):04d}",format='%Y%m%d%H%M',utc=True)
                        issue=pd.to_datetime(str(d['dataDate'])+f"{int(d['dataTime']):04d}",format='%Y%m%d%H%M',utc=True)
                        if valid!=issue:raise ValueError('Instant analysis reference/valid time differs')
                        h=int(valid.value//3_600_000_000_000)
                        if h not in index:raise ValueError('Unexpected valid timestamp')
                        i=index[h]
                        values=ec.codes_get_values(g).astype(np.float64).reshape(41,41)
                        if int(d['numberOfMissing']):
                            bitmap=ec.codes_get_array(g,'bitmap').reshape(41,41)
                            values[bitmap==0]=np.nan
                        level=int(d['level'])
                        if source_name=='pressure':
                            if var not in config['pressure_variables'] or d['typeOfLevel']!='isobaricInhPa' or level not in [850,500]:raise ValueError('Pressure level/variable differs')
                            li=config['pressure_levels_hpa'].index(level);vi=config['pressure_variables'].index(var)
                            key=(source_name,i,li,vi)
                        else:
                            if var!='sp' or d['typeOfLevel']!='surface':raise ValueError('Auxiliary surface pressure differs')
                            key=(source_name,i)
                        duplicate=False
                        if key in seen:
                            duplicates+=1;duplicate=True
                            previous=upper[i,li,vi] if source_name=='pressure' else sp[i]
                            if not np.array_equal(previous,values,equal_nan=True):conflicts+=1
                        else:
                            seen[key]=len(metadata)
                            if source_name=='pressure':upper[i,li,vi]=values;lineage[i,li,vi]=len(metadata)
                            else:sp[i]=values;sp_lineage[i]=len(metadata)
                        metadata.append(dict(**d,source=source_name,source_path=job['raw_path'],source_sha256=job['sha256'],
                            message_index=len(metadata),offset=offset,valid_time=valid.isoformat(),reference_time=issue.isoformat(),
                            available_at=None,retrieved_at=job['downloaded_at'],grid_coordinate_sha256=__import__('hashlib').sha256(actual_lat.tobytes()+actual_lon.tobytes()).hexdigest(),
                            duplicate=duplicate,missing_decoded=int((~np.isfinite(values)).sum()),status='VERIFIED'))
                        rss.append(psutil.Process().memory_info().rss)
                    finally:ec.codes_release(g)
        if conflicts or (lineage<0).any() or (sp_lineage<0).any():raise ValueError('Conflicting duplicates or absent required identity')
        qc=np.zeros(upper.shape,dtype=np.uint8)
        for li,level in enumerate(config['pressure_levels_hpa']):
            for vi,var in enumerate(config['pressure_variables']):qc[:,li,vi]=evidence.pressure_qc(upper[:,li,vi],sp,level,var)
        for name,array in [('states',upper),('surface_pressure',sp),('qc',qc),('valid_hour',hours),('latitude',lat),('longitude',lon),('lineage',lineage),('sp_lineage',sp_lineage)]:
            np.save(canonical/(name+'.npy'),array,allow_pickle=False)
        evidence.table(report/'grib_metadata.csv',metadata)
        schema=dict(status='VERIFIED',dataset_version=config['run_id'],shape=list(upper.shape),
            dimensions=['valid_time','level','variable','latitude','longitude'],levels_hpa=[850,500],
            variables=config['pressure_variables'],units=['K','kg kg-1','m s-1','m s-1','m2 s-2'],dtype='float64',
            auxiliary='surface_pressure.npy Pa; QC-only',latitude='descending19..9',longitude='ascending104..114',
            timestep_hours=6,product='ERA5 reanalysis class ea/dataType an/step0',available_at=None,
            qc_bits={'1':'missing/nonfinite raw decoded value','2':'invalid/nonfinite sp','4':'below ground level*100>sp','8':'q outside[0,1] or nonpositive temperature'},
            masking='raw decoded physical values retained; below-ground extrapolations flagged, not treated as observed atmosphere',
            lineage='lineage.npy and sp_lineage.npy index grib_metadata.csv; offset and raw SHA256',
            duplicate_messages=duplicates,conflicting_duplicates=conflicts,
            sampled_process_rss_max_bytes=max(rss),rss_scope='max of process RSS sampled once per message; not system/allocator peak or GPU VRAM')
        evidence.write_json(canonical/'schema.json',schema)
        evidence.write_json(canonical/'manifest.json',dict(status='VERIFIED',files={p.name:dict(bytes=p.stat().st_size,sha256=evidence.digest(p)) for p in canonical.iterdir() if p.is_file()},
            raw={name:{k:job[k] for k in ['raw_path','sha256','bytes','request_id','dataset']} for name,job in state['jobs'].items()}))
        print(json.dumps(dict(status='DECODED',shape=list(upper.shape),duplicate_messages=duplicates,
            conflicting_duplicates=conflicts,below_ground_values=int(((qc&4)!=0).sum()),sampled_rss_max_bytes=max(rss)),indent=2))
    except BaseException as exc:
        evidence.write_json(canonical/'FAILED.json',dict(status='FAILED',exception=type(exc).__name__,reason=str(exc),at=now()))
        raise


def verify_numeric(config):
    """Reopen individual GRIB offsets and locate physical coordinates independently."""
    import eccodes as ec
    root,report=locations(config);canonical=root/'canonical'
    manifest=evidence.read_json(canonical/'manifest.json')
    for name,item in manifest['files'].items():
        if evidence.digest(canonical/name)!=item['sha256']:raise ValueError('Canonical pilot payload hash mismatch')
    state=evidence.read_json(root/'acquisition_state.json')
    upper=np.load(canonical/'states.npy',allow_pickle=False);sp=np.load(canonical/'surface_pressure.npy',allow_pickle=False)
    qc=np.load(canonical/'qc.npy',allow_pickle=False);hours=np.load(canonical/'valid_hour.npy',allow_pickle=False)
    lat=np.load(canonical/'latitude.npy',allow_pickle=False);lon=np.load(canonical/'longitude.npy',allow_pickle=False)
    metadata=pd.read_csv(report/'grib_metadata.csv')
    selected=[]
    for ti in [0,len(hours)-1]:
        for li in range(2):
            for vi in range(5):
                for yi,xi in [(0,0),(0,40),(40,0),(40,40),(20,20)]:selected.append((ti,li,vi,yi,xi,'edge_time_level_variable_edge_or_center'))
    for li in range(2):
        for vi in range(5):
            for mask_value,label in [(True,'below_ground_when_present'),(False,'above_ground')]:
                points=np.argwhere(((qc[:,li,vi]&4)!=0)==mask_value)
                if len(points):
                    ti,yi,xi=map(int,points[0]);selected.append((ti,li,vi,yi,xi,label))
    rows=[]
    for ti,li,vi,yi,xi,label in selected:
        variable=config['pressure_variables'][vi];level=config['pressure_levels_hpa'][li]
        timestamp=pd.Timestamp(int(hours[ti]),unit='h',tz='UTC')
        match=metadata[(metadata.source=='pressure')&(metadata.shortName==variable)&(metadata.level==level)&
                       (pd.to_datetime(metadata.valid_time,utc=True)==timestamp)&~metadata.duplicate]
        if len(match)!=1:raise ValueError('Independent raw locator ambiguous')
        row=match.iloc[0];path=ROOT/row.source_path
        if evidence.digest(path)!=row.source_sha256:raise ValueError('Independent source SHA256 mismatch')
        with path.open('rb') as f:
            f.seek(int(row.offset));g=ec.codes_grib_new_from_file(f)
            try:
                raw_lat=ec.codes_get_array(g,'latitudes');raw_lon=ec.codes_get_array(g,'longitudes')
                point=np.flatnonzero((raw_lat==lat[yi])&(raw_lon==lon[xi]))
                if len(point)!=1:raise ValueError('Independent coordinate point ambiguous')
                point=int(point[0]);value=float(ec.codes_get_values(g)[point])
                missing=not np.isfinite(value)
                if ec.codes_get(g,'numberOfMissing'):
                    missing=missing or ec.codes_get_array(g,'bitmap')[point]==0
                actual_var=ec.codes_get(g,'shortName');actual_level=ec.codes_get(g,'level')
                unit=ec.codes_get(g,'units')
                actual_hour=int(pd.to_datetime(str(ec.codes_get(g,'validityDate'))+f"{int(ec.codes_get(g,'validityTime')):04d}",format='%Y%m%d%H%M',utc=True).value//3_600_000_000_000)
            finally:ec.codes_release(g)
        canonical_value=float(upper[ti,li,vi,yi,xi]);pressure=float(sp[ti,yi,xi]);flags=int(qc[ti,li,vi,yi,xi])
        # Independent scalar policy, not the vectorized canonical pressure_qc call.
        expected_flags=((1 if missing else 0)|(2 if not np.isfinite(pressure) or pressure<=0 else 0)|
                        (4 if level*100>pressure else 0)|
                        (8 if (variable=='q' and (value<0 or value>1)) or (variable=='t' and value<=0) else 0))
        diff=abs(canonical_value-value) if not missing else None
        numeric_pass=bool(np.isnan(canonical_value)) if missing else bool(diff<=config['numeric_tolerance']['absolute'])
        passed=numeric_pass and flags==expected_flags and actual_var==variable and actual_level==level and actual_hour==hours[ti]
        rows.append(dict(valid_time=timestamp.isoformat(),variable=variable,level_hpa=level,latitude=float(lat[yi]),longitude=float(lon[xi]),unit=unit,
            source_path=row.source_path,source_sha256=row.source_sha256,offset=int(row.offset),source_point_index=point,
            raw_value=value if not missing else None,canonical_value=canonical_value if np.isfinite(canonical_value) else None,
            absolute_difference=diff,tolerance=config['numeric_tolerance']['absolute'],sp_pa=pressure,qc=flags,expected_qc=expected_flags,
            selection=label,numeric_pass=numeric_pass,qc_pass=flags==expected_flags,passed=passed,status='VERIFIED'))
    # sp independently reopened too, so terrain QC is not validated only against itself.
    for ti in [0,len(hours)-1]:
        timestamp=pd.Timestamp(int(hours[ti]),unit='h',tz='UTC')
        match=metadata[(metadata.source=='surface_pressure')&(pd.to_datetime(metadata.valid_time,utc=True)==timestamp)&~metadata.duplicate]
        if len(match)!=1:raise ValueError('Independent sp locator ambiguous')
        row=match.iloc[0]
        with (ROOT/row.source_path).open('rb') as f:
            f.seek(int(row.offset));g=ec.codes_grib_new_from_file(f)
            try:
                raw=ec.codes_get_values(g);a=ec.codes_get_array(g,'latitudes');b=ec.codes_get_array(g,'longitudes')
                for yi,xi in [(0,0),(40,40),(20,20)]:
                    point=int(np.flatnonzero((a==lat[yi])&(b==lon[xi]))[0]);value=float(raw[point]);cv=float(sp[ti,yi,xi]);diff=abs(value-cv)
                    rows.append(dict(valid_time=timestamp.isoformat(),variable='sp',level_hpa=None,latitude=float(lat[yi]),longitude=float(lon[xi]),unit='Pa',
                        source_path=row.source_path,source_sha256=row.source_sha256,offset=int(row.offset),source_point_index=point,raw_value=value,
                        canonical_value=cv,absolute_difference=diff,tolerance=config['numeric_tolerance']['absolute'],sp_pa=cv,qc=None,expected_qc=None,
                        selection='independent_sp_edge_time_center',numeric_pass=diff<=config['numeric_tolerance']['absolute'],qc_pass=True,
                        passed=diff<=config['numeric_tolerance']['absolute'] and value>0,status='VERIFIED'))
            finally:ec.codes_release(g)
    evidence.table(report/'numerical_verification.csv',rows)
    result=dict(status='VERIFIED' if all(r['passed'] for r in rows) else 'FAILED',comparisons=len(rows),
        max_absolute_difference=max(r['absolute_difference'] for r in rows if r['absolute_difference'] is not None),
        method='independent offset reopen, actual coordinate point lookup, scalar QC and original/canonical comparison; no inference',
        fixture_sha256=evidence.digest(report/'numerical_verification.csv'))
    evidence.write_json(report/'numeric_verification_receipt.json',result)
    if result['status']!='VERIFIED':raise ValueError('Independent numeric verification failed')
    print(json.dumps(result,indent=2))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['plan','submit','poll','status','decode','verify-numeric','resume'])
    parser.add_argument('--config',type=Path,default=ROOT/'configs/weather_ai_phase4a1.json')
    args=parser.parse_args();config=evidence.read_json(args.config)
    if args.command=='plan':
        root,report=init(config);print(json.dumps(evidence.read_json(root/'request_plan.json'),indent=2))
    elif args.command=='submit':submit(config)
    elif args.command=='poll':poll(config)
    elif args.command=='decode':decode_pilot(config)
    elif args.command=='verify-numeric':verify_numeric(config)
    elif args.command=='resume':resume(config)
    else:
        root,_=locations(config);print(json.dumps(public_status(root),indent=2))


if __name__=='__main__':main()

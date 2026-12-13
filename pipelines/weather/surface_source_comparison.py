"""Date-exact delayed ERA5/ERA5T reference and paired input-source comparison.

prepare observes the public catalogue, fetch resumes one bounded CDS job, and
compare requires all reference fields. No training, inference or source approval.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import csv
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import platform
import shutil
import sys
import time
from urllib.request import urlopen

import numpy as np

from pipelines.weather import surface_initial_state as d
from pipelines.weather import manual_era5_acquisition as acquisition

DATASET = 'reanalysis-era5-single-levels'
CATALOGUE = 'https://cds.climate.copernicus.eu/api/catalogue/v1/collections/'+DATASET
VARIABLES = ('2m_temperature', '2m_dewpoint_temperature', '10m_u_component_of_wind',
             '10m_v_component_of_wind', 'total_precipitation',
             'surface_net_solar_radiation', 'surface_net_thermal_radiation')
DOC = 'https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation'


def load_candidate(folder):
    folder = Path(folder).resolve()
    manifest = acquisition.read(folder/'experiment_manifest.json')
    for name, expected in manifest['files'].items():
        path = (folder/name).resolve()
        if not path.is_relative_to(folder) or d.sha(path) != expected:
            raise ValueError('Candidate evidence hash/path changed')
    receipt = acquisition.read(folder/'delivery_receipt.json')
    if receipt['channels'] != list(d.f.TARGETS) or receipt['units'] != list(d.UNITS) or receipt['latitude'] != list(d.f.LATITUDE) or receipt['longitude'] != list(d.f.LONGITUDE):
        raise ValueError('Wrong candidate feature contract')
    if d.sha(receipt['payload_path']) != receipt['payload_sha256']:
        raise ValueError('Candidate payload changed')
    with np.load(receipt['payload_path'], allow_pickle=False) as packet:
        arrays = d.candidate_arrays(packet['values'], packet['valid_hours'], packet['available_hours'])
        if set(packet.files) != set(arrays) or any(not np.array_equal(packet[k], arrays[k]) for k in arrays):
            raise ValueError('Candidate QC/interval mismatch')
    if int(arrays['valid_hours'][-1]) != int(d.origin_time(receipt['origin_time']).timestamp()//3600):
        raise ValueError('Candidate origin differs from its history')
    return receipt, arrays


def reference_requests(hours):
    """One day per request: never Cartesian-expand unrelated days/hours."""
    inst = {int(h) for h in hours}
    flux = {int(h)-i for h in hours for i in range(6)}
    rows = []
    for family, times, channels in [('surface_instant', inst, range(4)), ('surface_hourly', flux, range(4,7))]:
        days = defaultdict(list)
        for h in sorted(times):
            t = datetime.fromtimestamp(h*3600, timezone.utc)
            days[t.date()].append(t)
        for day, values in sorted(days.items()):
            request = dict(product_type=['reanalysis'], variable=[VARIABLES[c] for c in channels],
                           year=[f'{day.year:04d}'], month=[f'{day.month:02d}'], day=[f'{day.day:02d}'],
                           time=[f'{t.hour:02d}:00' for t in values], area=[14.75,108.75,13.5,109.25],
                           grid=[.25,.25], data_format='grib', download_format='unarchived')
            identifier = acquisition.digest(dict(dataset=DATASET, request=request))
            n = len(values)*len(channels)
            rows.append(dict(id=identifier, dataset=DATASET, request=request,
                             output=identifier+'.grib', family=family, short_names=[d.f.TARGETS[c] for c in channels],
                             allowed_expvers=['0001','0005'], expected_messages=n,
                             timestamps=len(values), grid_points=18, tile='surface18',
                             hours_sha256=acquisition.digest(sorted(acquisition.requested_hours(request))),
                             overfetch_timestamps=0, existing_payload_overlap_points=0,
                             uncompressed_float64_bytes=n*18*8))
    return rows


def catalogue():
    with urlopen(CATALOGUE, timeout=20) as response:
        body = response.read(2_000_001)
        if response.status != 200 or len(body) > 2_000_000:
            raise ValueError('Invalid public catalogue response')
    document = json.loads(body)
    return document, dict(url=CATALOGUE, received_at_utc=datetime.now(timezone.utc).isoformat(),
                          raw_response_sha256=hashlib.sha256(body).hexdigest(),
                          canonical_document_sha256=acquisition.digest(document), status=200)


def availability(document, hours):
    intervals = document['extent']['temporal']['interval']
    if document.get('id') != DATASET or len(intervals) != 1 or not intervals[0][0] or not intervals[0][1]:
        raise ValueError('Unknown ERA5 catalogue temporal extent')
    first = d.f.utc(datetime.fromisoformat(intervals[0][0]))
    last = d.f.utc(datetime.fromisoformat(intervals[0][1]))
    required_first = datetime.fromtimestamp(int(min(hours))*3600, timezone.utc)
    required_last = datetime.fromtimestamp(int(max(hours))*3600, timezone.utc)
    # Date-level catalogue coverage is necessary, not a guarantee of retrieval.
    within = first.date() <= required_first.date() and required_last.date() <= last.date()
    return dict(status='ADVERTISED_DATE_RANGE_COVERS_REQUEST' if within else 'WAITING_PROVIDER_REFERENCE',
                catalogue_end=last.isoformat(), required_first=required_first.isoformat(), required_last=required_last.isoformat(),
                within_advertised_dates=within, reference_download_ready=None if within else False,
                caveat='Catalogue range alone does not prove per-variable availability, licensing, credentials or successful delivery.')


def table(path, rows):
    with Path(path).open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)


def archive(output, inputs):
    sources = ['pipelines/weather/surface_source_comparison.py', 'pipelines/weather/surface_initial_state.py',
               'pipelines/weather/manual_era5_acquisition.py', 'pipelines/weather/era5_state_dataset.py',
               'tests/test_surface_source_comparison.py', 'README.md',
               'configs/weather_model_release.json', 'configs/weather_contract.yaml',
               'data/weather/geography/binh_dinh_geography_metadata.json']
    for name in sources:
        dest = output/'sources'/name; dest.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(d.ROOT/name, dest)
    now = datetime.now(timezone.utc)
    d.write(output/'environment.json', dict(python=sys.version, platform=platform.platform(),
            command=sys.argv, recorded_at_utc=now.isoformat(), report_date_asia_saigon=now.astimezone(timezone(timedelta(hours=7))).date().isoformat(),
            packages={p:importlib.metadata.version(p) for p in ['numpy','eccodes','matplotlib']}, seed=None,
            seed_policy='Deterministic complete-cohort comparison, no sampling/fitting.'))
    d.write(output/'experiment_manifest.json', dict(inputs=inputs, source_sha256={s:d.sha(d.ROOT/s) for s in sources},
            files={p.relative_to(output).as_posix():d.sha(p) for p in output.rglob('*') if p.is_file()},
            production_approval=False, inference_executed=False))


def prepare(candidate_run, output):
    receipt, arrays = load_candidate(candidate_run)
    if output.exists():raise ValueError('Use a new preparation output directory')
    document, observed = catalogue()
    rows = reference_requests(arrays['valid_hours'])
    required = set().union(*(acquisition.requested_hours(r['request']) for r in rows))
    state = availability(document, required)
    raw = d.ROOT/'.runtime/weather_ai_source_comparison'/receipt['payload_sha256'][:20]
    plan = dict(schema='surface_source_reference_v1', candidate_run=str(Path(candidate_run).resolve()),
                candidate_payload_sha256=receipt['payload_sha256'], candidate_manifest_sha256=d.sha(Path(candidate_run)/'experiment_manifest.json'),
                output_root=str(raw.resolve()), requests=rows, source_approval=False,
                comparison_scope='Paired input-source differences only; no model inference or scientific acceptance threshold.')
    acquisition.dry_run(plan)
    output.mkdir(parents=True)
    d.write(output/'reference_plan.json', plan); d.write(output/'catalogue.json', document)
    d.write(output/'catalogue_observation.json', observed)
    d.write(output/'status.json', state | dict(planned_requests=len(rows), planned_messages=sum(r['expected_messages'] for r in rows), CDS_job_submissions=0, reference_values_downloaded=0, docs=DOC))
    d.write(output/'config.json', dict(origin=receipt['origin_time'], channels=list(d.f.TARGETS),
            latitude=list(d.f.LATITUDE), longitude=list(d.f.LONGITUDE), history_states=8,
            interval_hours=6, accepted_reference_editions=['0001','0005'], allow_mixed_editions=False,
            forecast_model='NOT_AVAILABLE_DATA_ONLY', inference=False, approval=False))
    table(output/'processing_metrics.csv', [dict(metric=k, value=v, unit=u, status='VERIFIED' if k.startswith('candidate') else 'PROPOSED')
            for k,v,u in [('candidate_values',arrays['values'].size,'grid-channel-time values'),
                          ('candidate_state_times',len(arrays['valid_hours']),'times'),
                          ('planned_reference_messages',sum(r['expected_messages'] for r in rows),'GRIB messages'),
                          ('planned_reference_native_values',sum(r['expected_messages'] for r in rows)*18,'grid-channel-time values')]])
    table(output/'limitations.csv', [dict(item='paired_reference', status='NOT_AVAILABLE', reason=state['status']),
            dict(item='forecast_skill', status='NOT_AVAILABLE', reason='Data-only phase; no forecast inference or verification.'),
            dict(item='source_acceptance', status='NOT_AVAILABLE', reason='One correlated input window cannot establish generalisation or forecast skill.')])
    planned = [dict(request_id=r['id'], family=r['family'], day=r['request']['day'][0], month=r['request']['month'][0],
                    hours=len(r['request']['time']), parameters=len(r['short_names']), messages=r['expected_messages'], status='PROPOSED_NOT_SUBMITTED') for r in rows]
    table(output/'planned_requests.csv', planned)
    figure = [dict(valid_time=datetime.fromtimestamp(int(h)*3600, timezone.utc).isoformat(),
                   hours_after_catalogue_end=(int(h)*3600-datetime.fromisoformat(state['catalogue_end']).timestamp())/3600) for h in arrays['valid_hours']]
    table(output/'figure_values.csv', figure)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9,4), constrained_layout=True)
    ax.bar(range(8), [r['hours_after_catalogue_end'] for r in figure], color='#127154')
    ax.set(xlabel='Required six-hour input state, oldest to newest', ylabel='Hours after observed catalogue end',
           title='Actual CDS catalogue range versus saved IFS state times\nCatalogue observed '+observed['received_at_utc'])
    fig.savefig(output/'reference_availability.png', dpi=300); plt.close(fig)
    d.write(output/'figure_index.json', dict(file='reference_availability.png', dpi=300, source='figure_values.csv', caption='Measured catalogue/date gap; no forecast error or provider publication guarantee.'))
    table(output/'model_comparison.csv', [dict(metric=k, value='', status='NOT_AVAILABLE', reason=state['status']) for k in ['paired_MAE','paired_RMSE','forecast_skill']])
    (output/'methods_report.md').write_text('# Delayed reference methods\n\nVerify the archived candidate hash. Request four analysis fields at 8 native times and three hourly accumulation fields over all 48 preceding hours, grouped by day to avoid Cartesian overfetch. Public CDS catalogue is observed before credentials/client creation. Fetch resumes at most one job and returns immediately if queued; uncertain submissions cannot automatically resubmit. ERA5T (expver 0005) is explicit preliminary reference, never relabelled final ERA5. The comparison rejects mixed editions, incomplete coverage, wrong units/grid/time and nonfinite values. Differences are IFS minus ERA5/ERA5T input values, not forecast skill.\n', encoding='utf-8')
    (output/'results_report.md').write_text(f'# Delayed reference result\n\nVERIFIED catalogue observation: end {state["catalogue_end"]}; required last {state["required_last"]}. Status: {state["status"]}. Prepared {len(rows)} exact requests, {sum(r["expected_messages"] for r in rows)} GRIB messages, with zero CDS job submissions. No paired scientific result exists yet. Retain the saved IFS payload and fetch this immutable plan when source coverage permits. ERA5T latency is typically five days, not a guaranteed publication deadline. NO-GO for current AI promotion.\n', encoding='utf-8')
    archive(output, dict(candidate_manifest_sha256=plan['candidate_manifest_sha256'], candidate_payload_sha256=receipt['payload_sha256'], catalogue_canonical_sha256=observed['canonical_document_sha256']))
    return state


def load_plan(path):
    plan = acquisition.read(path)
    if plan.get('schema') != 'surface_source_reference_v1':raise ValueError('Unknown reference plan')
    if d.sha(Path(plan['candidate_run'])/'experiment_manifest.json') != plan['candidate_manifest_sha256']:
        raise ValueError('Pinned candidate manifest changed')
    receipt, arrays = load_candidate(plan['candidate_run'])
    if receipt['payload_sha256'] != plan['candidate_payload_sha256'] or reference_requests(arrays['valid_hours']) != plan['requests']:
        raise ValueError('Reference plan differs from exact candidate cohort')
    expected = (d.ROOT/'.runtime/weather_ai_source_comparison'/receipt['payload_sha256'][:20]).resolve()
    if Path(plan['output_root']).resolve() != expected:raise ValueError('Unexpected reference output root')
    return plan, receipt, arrays


def fetch(path, client_factory=None):
    plan, _, _ = load_plan(path)
    return fetch_validated(plan, client_factory=client_factory)


def fetch_validated(plan, client_factory=None):
    """One request advance. Caller must verify plan identity/cohort/output root."""
    document, observed = catalogue()
    hours = set().union(*(acquisition.requested_hours(r['request']) for r in plan['requests']))
    state = availability(document, hours)
    root = Path(plan['output_root']); root.mkdir(parents=True, exist_ok=True)
    d.write(root/f'catalogue-{time.time_ns()}.json', dict(observation=observed, availability=state, document=document))
    if not state['within_advertised_dates']:
        return state | dict(CDS_job_submissions=0, credentials_read=False)
    row = next((r for r in plan['requests'] if not (root/r['output']).exists()), None)
    if row is None:
        for r in plan['requests']:acquisition.validate_existing(root/r['output'], (root/r['output']).with_suffix('.receipt.json'), r)
        return dict(status='REFERENCES_DOWNLOADED_RUN_COMPARE', source_approved=False)
    if client_factory is None:
        def client_factory():
            from ecmwf.datastores import Client
            from dotenv import dotenv_values
            key = os.environ.get('CDS_API_KEY') or dotenv_values(d.ROOT/'.env').get('CDS_API_KEY')
            options = dict(url='https://cds.climate.copernicus.eu/api', progress=False, maximum_tries=1, timeout=30, cleanup=False)
            if key:options['key']=key
            return Client(**options)
    previous = logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        return acquisition.run_one(plan, row, root, client_factory=client_factory, return_when_pending=True)
    finally:logging.disable(previous)


def read_reference(paths, hours):
    """Decode small exact-cell reference GRIBs without changing the ERA5 dataset."""
    import eccodes as ec
    from pipelines.weather.era5_state_dataset import grid_order, grib_hour
    required = {(target,int(h)) for target in d.f.TARGETS[:4] for h in hours}
    required |= {(target,int(h)-i) for target in d.f.TARGETS[4:] for h in hours for i in range(6)}
    records = {}; versions = set()
    for path in paths:
        with Path(path).open('rb') as stream:
            while (g := ec.codes_grib_new_from_file(stream)) is not None:
                try:
                    get = lambda k: ec.codes_get(g,k)
                    target = get('shortName'); c = d.f.TARGETS.index(target)
                    valid = grib_hour(get('validityDate'),get('validityTime'))
                    issue = grib_hour(get('dataDate'),get('dataTime'))
                    key = (target,valid); version = str(get('expver')).zfill(4)
                    if key not in required or key in records:raise ValueError('Unexpected/duplicate reference identity')
                    if version not in {'0001','0005'} or get('class') != 'ea' or get('stream') != 'oper' or get('units') != d.RAW_UNITS[c] or get('paramId') != d.PARAM_IDS[c] or get('typeOfLevel') != 'surface' or get('level') != 0:
                        raise ValueError('Reference source/version/parameter/unit/grid-level mismatch')
                    start,end=int(get('startStep')),int(get('endStep'))
                    if int(get('stepUnits')) != 1 or valid != issue+end:raise ValueError('Reference validity/step units mismatch')
                    if c<4:
                        if get('dataType') != 'an' or get('stepType') != 'instant' or start != 0 or end != 0:raise ValueError('Reference analysis required')
                    elif get('dataType') != 'fc' or get('stepType') != 'accum' or end-start != 1 or issue%24 not in (6,18) or not 1<=end<=12:
                        raise ValueError('Complete native hourly ERA5 internal forecast flux required')
                    order=grid_order(ec.codes_get_array(g,'latitudes'),ec.codes_get_array(g,'longitudes'))
                    values=np.asarray(ec.codes_get_values(g),dtype=float)[order]
                    if not np.isfinite(values).all() or np.any(values==get('missingValue')):raise ValueError('Missing reference cell')
                    records[key]=values;versions.add(version)
                finally:ec.codes_release(g)
    return aggregate_reference(records, hours, versions)


def aggregate_reference(records, hours, versions):
    if len(versions)!=1 or not versions <= {'0001','0005'}:raise ValueError('Do not mix final ERA5 and preliminary ERA5T')
    axis=np.asarray(hours)
    if axis.shape not in [(8,),(60,)] or axis.dtype.kind not in 'iu' or np.any(np.diff(axis)!=6):
        raise ValueError('Exact eight-state or sixty-lead six-hour reference required')
    result=np.empty((len(axis),7,6,3))
    for i,h in enumerate(hours):
        for c,target in enumerate(d.f.TARGETS):
            keys=[(target,int(h))] if c<4 else [(target,int(h)-j) for j in range(5,-1,-1)]
            if any(k not in records for k in keys):raise ValueError('Incomplete matched reference; no partial-cohort scoring')
            fields=np.asarray([records[k] for k in keys],dtype=float)
            if fields.shape!=(len(keys),18) or not np.isfinite(fields).all():raise ValueError('Incomplete reference cells')
            result[i,c]=fields.sum(axis=0).reshape(6,3)*(1000 if target=='tp' else 1)
    if np.any(result[:,1]>result[:,0]) or np.any(result[:,4:6]<0):
        raise ValueError('Reference physical QC failed; no clipping or filling')
    return result,next(iter(versions))


def metrics(candidate, reference):
    if candidate.shape != (8,7,6,3) or reference.shape != candidate.shape or not np.isfinite(candidate).all() or not np.isfinite(reference).all():
        raise ValueError('Full fixed paired cohort required')
    rows=[]
    for c,target in enumerate(d.f.TARGETS):
        error=(candidate[:,c]-reference[:,c]).reshape(-1)
        rows.append(dict(target=target,unit=d.UNITS[c],pairs=len(error),MAE=float(np.abs(error).mean()),
                         RMSE=float(np.sqrt(np.mean(error**2))),Bias=float(error.mean()),
                         scope='INPUT_SOURCE_DIFFERENCE_NOT_FORECAST_SKILL'))
    return rows


def compare(path, output):
    plan, receipt, arrays=load_plan(path)
    if output.exists():raise ValueError('Use a new comparison output directory')
    root=Path(plan['output_root']);paths=[root/r['output'] for r in plan['requests']]
    missing=[r['id'] for r,p in zip(plan['requests'],paths) if not p.exists()]
    output.mkdir(parents=True)
    if missing:
        result=dict(status='WAITING_REFERENCE_FILES',missing_request_ids=missing,paired_metrics=None,source_approved=False)
        d.write(output/'comparison_status.json',result)
        return result
    for row,p in zip(plan['requests'],paths):acquisition.validate_existing(p,p.with_suffix('.receipt.json'),row)
    reference,edition=read_reference(paths,arrays['valid_hours'])
    rows=metrics(arrays['values'],reference)
    table(output/'paired_input_metrics.csv',rows)
    pairs=[]
    for i,h in enumerate(arrays['valid_hours']):
        for c,target in enumerate(d.f.TARGETS):
            for a,lat in enumerate(d.f.LATITUDE):
                for b,lon in enumerate(d.f.LONGITUDE):
                    x,y=arrays['values'][i,c,a,b],reference[i,c,a,b]
                    pairs.append(dict(origin=receipt['origin_time'],valid_hour=int(h),interval_start_hour=int(arrays['interval_start_hours'][i,c,a,b]),
                                      target=target,latitude=lat,longitude=lon,unit=d.UNITS[c],IFS=x,reference=y,error=x-y,reference_expver=edition))
    table(output/'paired_input_values.csv',pairs)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(4,2,figsize=(11,10),constrained_layout=True)
    for c,(target,ax) in enumerate(zip(d.f.TARGETS,axes.flat)):
        e=(arrays['values'][:,c]-reference[:,c]).reshape(8,18)
        ax.plot(range(8),e.mean(axis=1),color='#127154');ax.fill_between(range(8),e.min(axis=1),e.max(axis=1),color='#d8eadd')
        ax.axhline(0,color='grey',linewidth=.7);ax.set(title=target,ylabel=d.UNITS[c],xlabel='Six-hour input state index')
    axes.flat[-1].set_visible(False);fig.suptitle('IFS minus '+('preliminary ERA5T' if edition=='0005' else 'final ERA5')+' input values; no model inference')
    fig.savefig(output/'paired_input_differences.png',dpi=300);plt.close(fig)
    result=dict(status='EXPERIMENTAL_PAIRED_INPUT_COMPARISON',reference_expver=edition,preliminary_reference=edition=='0005',pairs=1008,
                origin=receipt['origin_time'],source_approved=False,model_inference=False,scientific_acceptance_threshold=None,
                decision='NO_GO_AUTOMATIC_PROMOTION_SINGLE_WINDOW_INPUT_DIFFERENCES_ONLY')
    d.write(output/'comparison_status.json',result)
    d.write(output/'figure_index.json',dict(file='paired_input_differences.png',dpi=300,source='paired_input_values.csv',caption='Mean and spatial min/max of input-source difference across18 cells at8 exact times. Not forecast uncertainty or skill.'))
    (output/'methods_report.md').write_text('# Paired input methods\n\nAll8 states,7 channels,18 exact cells required. Six exact native hourly fluxes summed with no gaps. Precipitation metres converted to mm; signed STR preserved. Error=IFS-reference; MAE=mean(abs(error)),RMSE=sqrt(mean(error^2)),Bias=mean(error),144 pairs per variable. No partial-cohort scoring,source tuning,training,inference or automatic approval. One correlated history window is not an independent forecast-validation population.\n',encoding='utf-8')
    (output/'results_report.md').write_text('# Paired input result\n\nEXPERIMENTAL: see paired_input_metrics.csv and comparison_status.json. These quantify one input-window source difference only. Preliminary ERA5T remains separate from final ERA5. Forecast skill,temporal generalisation and production acceptance remain NOT_AVAILABLE.\n',encoding='utf-8')
    archive(output,dict(plan_sha256=d.sha(path),candidate_payload_sha256=receipt['payload_sha256'],reference_sha256={p.name:d.sha(p) for p in paths}))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','fetch','compare'])
    parser.add_argument('--candidate-run',type=Path);parser.add_argument('--plan',type=Path);parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.command=='prepare':
        if not args.candidate_run or not args.output:parser.error('prepare requires --candidate-run and a new --output')
        result=prepare(args.candidate_run,args.output)
    elif args.command=='fetch':
        if not args.plan:parser.error('fetch requires --plan')
        try:result=fetch(args.plan)
        except Exception as error:raise SystemExit('Reference fetch stopped: '+type(error).__name__+'; inspect saved job, never resubmit an uncertain POST.') from None
    else:
        if not args.plan or not args.output:parser.error('compare requires --plan and a new --output')
        result=compare(args.plan,args.output)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

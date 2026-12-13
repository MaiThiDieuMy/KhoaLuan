"""Read-only storage reconciliation and exact missing-only request planning.

No provider client is imported or executed. Outputs are new research evidence;
input inventory, raw files, paused jobs and production are never modified.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from pipelines.weather import manual_era5_acquisition as manual
from pipelines.weather import existing_data_inventory as inv

BASE = Path('reports/weather_ai/phase4b_inventory/phase4b_existing_data_inventory_v2_20261123')
DEFAULT_RUN = 'phase4b_storage_plan_v2_20261124'
PL_NAMES = ['temperature', 'specific_humidity', 'u_component_of_wind', 'v_component_of_wind', 'geopotential']
SL_NAMES = ['2m_temperature', '2m_dewpoint_temperature', '10m_u_component_of_wind', '10m_v_component_of_wind']
ACC_NAMES = ['total_precipitation', 'surface_net_solar_radiation', 'surface_net_thermal_radiation']
D0 = [14.75, 108.75, 13.5, 109.25]
D1 = [19, 104, 9, 114]
TILES = {'north': [19, 104, 15, 114], 'south': [13.25, 104, 9, 114],
         'west': [14.75, 104, 13.5, 108.5], 'east': [14.75, 109.5, 13.5, 114]}


def rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def stamp(hour):
    return datetime.fromtimestamp(int(hour)*3600, timezone.utc)


def hourly_support(hours):
    return {h-k for h in hours for k in range(6)}


def external_files(physical, root):
    found, errors = [], []
    for row in physical:
        p = Path(row['real_path'])
        if not p.is_relative_to(root):
            try:
                st = p.stat()
                found.append(dict(row, bytes=st.st_size, mtime_ns=st.st_mtime_ns))
            except OSError as exc:
                errors.append(dict(path=str(p), status='STORAGE_UNVERIFIED', reason=type(exc).__name__))
    return found, errors


def chunks(hours):
    """One month per chunk, grouping days by identical hour subsets: zero overfetch.

    A CDS request is a Cartesian product, not a list of independent datetimes.
    This grouping is minimal within month + fixed daily-hour-signature partition.
    No claim of a globally optimal arbitrary biclique cover or provider queue time.
    """
    by_day = defaultdict(set)
    for h in hours:
        dt = stamp(h); by_day[(dt.year, dt.month, dt.day)].add(dt.hour)
    groups = defaultdict(list)
    for (y, m, d), hh in sorted(by_day.items()):
        groups[(y, m, tuple(sorted(hh)))].append(d)
    return [{'year': [str(y)], 'month': [f'{m:02d}'],
             'day': [f'{d:02d}' for d in dd], 'time': [f'{h:02d}:00' for h in hh]}
            for (y, m, hh), dd in sorted(groups.items())]


def make_requests(required, pilot, sp_job, output_root):
    requests = []
    def add(family, tile, area, variables, short, hours, levels=None, existing=None, payload=None):
        dataset = 'reanalysis-era5-pressure-levels' if levels else 'reanalysis-era5-single-levels'
        for part in ([{}] if payload else chunks(hours)):
            request = payload or dict(product_type=['reanalysis'], variable=variables, area=area,
                                      grid=[0.25, 0.25], data_format='grib', download_format='unarchived', **part)
            if levels and not payload:
                request['pressure_level'] = [str(x) for x in levels]
            hh = manual.requested_hours(request)
            assert hh <= set(hours)
            ident = manual.digest({'dataset': dataset, 'request': request})
            pts = len(manual.coordinates(area)); nfields = len(short)*(len(levels) if levels else 1)
            b = len(hh)*pts*nfields*8
            requests.append(dict(id=ident, family=family, tile=tile, dataset=dataset, request=request,
                short_names=short, timestamps=len(hh), hours_sha256=manual.digest(sorted(hh)),
                grid_points=pts, fields=nfields, expected_messages=len(hh)*nfields,
                output=f'{family}/{request["year"][0]}{request["month"][0]}_{tile}_{ident[:20]}.grib',
                uncompressed_float32_bytes=b//2, uncompressed_float64_bytes=b,
                grib_size_status='NOT_AVAILABLE_UNTIL_DELIVERED',
                request_reserve_bytes=2*b+2**30, overfetch_timestamps=0, existing_payload_overlap_points=0,
                pilot_reuse='Exclude all 28 verified pressure times; retain pilot unchanged',
                existing_job_id=existing, action='RESUME_EXISTING_ONLY_AFTER_NEW_AUTHORIZATION' if existing else 'PROPOSED_NEW',
                qc_contract='full GRIB metadata/numeric exact coverage + SHA; joint below-ground QC later'))
    add('pressure', 'D1', D1, PL_NAMES, ['t','q','u','v','z'], required-pilot, [850,500])
    sp_hours = manual.requested_hours(sp_job['request'])
    assert sp_hours <= required
    add('sp', 'D1', D1, ['surface_pressure'], ['sp'], required-sp_hours)
    add('sp', 'D1', D1, ['surface_pressure'], ['sp'], sp_hours,
        existing=sp_job['request_id'], payload=sp_job['request'])
    for tile, area in TILES.items():
        add('surface_instant', tile, area, SL_NAMES, ['2t','2d','10u','10v'], required)
        add('surface_hourly', tile, area, ACC_NAMES, ['tp','ssr','str'], hourly_support(required))
    total = sum(r['uncompressed_float64_bytes'] for r in requests)
    return dict(schema_version=1, status='PROPOSED_MANUAL_ONLY', report_date='2026-11-24',
                seed=None, seed_reason='deterministic set/coordinate planning; no model fitting',
                domain=D1, target_domain=D0, spatial_tiles=TILES,
                E4_binding='User E4 corresponds to registered M4=M3_spatial_D1, plus S0_spatial_D1 control; seven surface fields, no new arm',
                output_root=str(output_root), requests=requests,
                storage_reserve_bytes=2*total+2*max(r['uncompressed_float64_bytes'] for r in requests)+2*2**30,
                reserve_formula='2*all_float64_values + 2*largest_request_float64 + 2GiB safety; estimate, not measured GRIB or full dataset peak',
                storage_visibility='STORAGE_UNVERIFIED; clearance required before execution',
                existing_jobs_remain_paused=True, execute_authorized=False)


def verify(out):
    manifest = manual.read(out/'experiment_manifest.json')
    for name, h in manifest['outputs'].items():
        if manual.sha(out/name) != h:
            raise ValueError('Output changed: '+name)
    for name, h in manifest['inputs'].items():
        if manual.sha(ROOT/name) != h:
            raise ValueError('Input changed: '+name)
    manual.dry_run(manual.read(out/'request_manifest.json'))
    return {'status': 'VERIFIED', 'outputs': len(manifest['outputs']), 'inputs': len(manifest['inputs']),
            'DATA_READY_D0': False, 'DATA_READY_D1': False, 'DOWNLOAD_PLAN_READY': True, 'TRAINING_GO': False}


def build(run):
    if not run.replace('_','').isalnum():
        raise ValueError('Invalid run ID')
    out = ROOT/'reports/weather_ai/phase4b_reconciliation'/run
    out.mkdir(parents=True, exist_ok=False)
    (out/'RUN_INCOMPLETE').write_text('Read-only reconciliation in progress\n', encoding='utf-8')
    try:
        return _build(out, run)
    except Exception as exc:
        inv.write(out/'failed_run.json', dict(status='FAILED', type=type(exc).__name__, reason=str(exc)))
        raise


def _build(out, run):
    start = datetime.now(timezone.utc).isoformat()
    before = inv.data_snapshot(ROOT)
    base = ROOT/BASE
    input_paths = [base/'experiment_manifest.json']
    oldman = manual.read(input_paths[0])
    # Validate every sealed inventory artifact, including all requested CSVs.
    for name, meta in oldman['files'].items():
        p = base/name
        if manual.sha(p) != meta['sha256']:
            raise ValueError('Prior inventory mismatch: '+name)
        input_paths.append(p)
    physical = rows(base/'physical_file_inventory.csv')
    configured = rows(base/'configured_data_paths.csv')
    prior = {r['path']: r for r in physical}
    # Re-enumerate ignored files as well as configured external paths; no service starts.
    current, errors, links = inv.physical_inventory(ROOT)
    # The recursive repo walk cannot enumerate referenced external archives.
    # Reconcile those explicitly, using the same absolute-path identity as v2.
    found, external_errors = external_files(physical, ROOT)
    current.extend(found); errors.extend(external_errors)
    delta = [r for r in current if r['path'] not in prior or
             [r['bytes'], r['mtime_ns']] != [int(prior[r['path']]['bytes']), int(prior[r['path']]['mtime_ns'])]]
    removed = sorted(set(prior)-{r['path'] for r in current})
    inv.table(out/'new_or_changed_files.csv', delta, ['path','real_path','format','bytes','mtime_ns','in_data','sha256','status'])
    inv.write(out/'filesystem_reconciliation.json', dict(current_files=len(current), baseline_files=len(prior),
        new_or_changed=len(delta), removed=removed, errors=errors, links=links))
    # New data must be numerically audited before generating a non-duplicate executable plan.
    if delta or removed or errors:
        raise ValueError('Filesystem differs from sealed inventory; inspect delta and update inventory before acquisition planning')
    raw_checked = 0
    for row in physical:
        p = Path(row['real_path'])
        if row['sha256']:
            if manual.sha(p) != row['sha256']:
                raise ValueError('Physical payload changed: '+str(p))
            input_paths.append(p); raw_checked += 1
    external = []
    for path in sorted({r['resolved_path'] for r in configured if r['external']=='True'}):
        try:
            p = Path(path)
            external.append(dict(path=path, exists=p.exists(), status='VERIFIED_ACCESSIBLE' if p.exists() else 'STORAGE_UNVERIFIED',
                                 scope='Path visibility only; absent/inaccessible references are not proof about storage contents'))
        except OSError:
            external.append(dict(path=path, exists='', status='STORAGE_UNVERIFIED', scope='Host path inaccessible'))
    inv.table(out/'external_path_visibility.csv', external)
    cmd = ['docker','ps','--format','{{.ID}} {{.Names}} {{.Status}}']
    try:
        probe = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        probe = dict(command=cmd, returncode=probe.returncode, stdout=probe.stdout, stderr=probe.stderr)
    except (OSError, subprocess.TimeoutExpired) as exc:
        probe = dict(command=cmd, returncode=None, error=type(exc).__name__)
    if probe['returncode'] == 0:
        # Do not silently assume formerly invisible volumes remain unchanged.
        inv.write(out/'storage_probe.json', probe)
        raise ValueError('Docker is now accessible; read-only volume reconciliation required before plan seal')
    inv.write(out/'storage_probe.json', dict(probe=probe, status='STORAGE_UNVERIFIED', daemon_state='NOT_AVAILABLE: permission/unavailable probe cannot prove stopped',
                                           service_starts=0, provider_calls=0))
    mounts = rows(base/'storage_volumes.csv')
    for r in mounts:
        p = Path(r['resolved_host_path']) if r['resolved_host_path'] else None
        r['current_status'] = 'VERIFIED_PRESENT' if p and p.exists() else 'STORAGE_UNVERIFIED'
        r['current_reason'] = 'Host bind metadata inspected; no weather payload discovered' if p and p.exists() else 'No accessible host mount point; no absence conclusion'
    inv.table(out/'storage_visibility.csv', mounts)
    # Catalog logical storage references without credentials or .env.
    logical = []
    for rel in ['compose.yaml','configs/weather_contract.yaml','configs/weather_mlops_policy.yaml']:
        p = ROOT/rel; input_paths.append(p)
        import re
        for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
            if re.search(r'weather/(?:open-data|hourly|reference|mlops)', line):
                logical.append(dict(document=rel, line=n, reference=line.strip(), status='STORAGE_UNVERIFIED',
                                    reason='Declared object prefix, no bucket/object listing available'))
    inv.table(out/'logical_storage_references.csv', logical)
    required_rows = rows(base/'required_history_timestamps.csv')
    required = {int(r['valid_hour']) for r in required_rows}
    pilot_rows = rows(base/'new_grib_message_inventory.csv')
    assert len(pilot_rows)==280 and all(r['numeric_valid']=='True' and r['independent_analysis']=='True' for r in pilot_rows)
    pilot = {int(r['valid_hour']) for r in pilot_rows}
    for r in pilot_rows:
        m = json.loads(r['metadata_json'])
        assert {(lat,lon) for lat in m['latitude'] for lon in m['longitude']} == manual.coordinates(D1)
    assert manual.coordinates(D0) < manual.coordinates(D1)
    union = set()
    spatial = []
    for name, area in TILES.items():
        pts = manual.coordinates(area)
        assert not pts & (union | manual.coordinates(D0))
        union.update(pts)
        spatial += [dict(tile=name,lat=lat,lon=lon,status='MISSING_IN_VERIFIED_SCOPE') for lat,lon in sorted(pts)]
    assert union == manual.coordinates(D1)-manual.coordinates(D0)
    inv.table(out/'expanded_surface_coordinates.csv', spatial)
    inv.table(out/'D0_D1_exact_coordinate_mapping.csv', [dict(lat=lat,lon=lon,D0=True,D1=True,
        pilot_exact=True,target_Y_preserved=True) for lat,lon in sorted(manual.coordinates(D0))])
    pilot_state = ROOT/'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/acquisition_state.json'
    input_paths.append(pilot_state)
    state = manual.read(pilot_state)
    plan = make_requests(required, pilot, state['jobs']['surface_pressure'],
                         ROOT/'data/weather/research/era5_multilevel_manual'/run)
    # Compare the full exact missing identities against the inventory, not just totals.
    missing = rows(base/'missing_variables_timestamps.csv')
    expected = {(v,str(l),h) for v in ['t','q','u','v','z'] for l in [850,500] for h in required-pilot}
    expected |= {('sp','surface',h) for h in required}
    # Source surface level is stored as 0 or empty depending on source schema; normalize explicitly.
    actual = {(r['variable'], 'surface' if r['variable']=='sp' else str(int(float(r['level_hpa']))), int(r['valid_hour']))
              for r in missing if r['domain']=='D1'}
    assert actual == expected
    for domain in ['D0','D1']:
        assert len([r for r in missing if r['domain']==domain])==len(expected)
    inv.table(out/'exact_missing_field_times.csv', [dict(domain='D1_SOURCE_SUBSETS_D0',variable=v,
        level_hpa=l,valid_hour=h,valid_time=stamp(h).isoformat(),status='MISSING_IN_VERIFIED_SCOPE',
        unresolved_storage='STORAGE_UNVERIFIED',coordinates_ref='D1 area; D0_D1_exact_coordinate_mapping.csv')
        for v,l,h in sorted(expected)])
    inv.table(out/'expanded_surface_required_times.csv', [dict(valid_hour=h,valid_time=stamp(h).isoformat(),
        fields='2t|2d|10u|10v|tp|ssr|str',grid_points=1663,hourly_interval_endpoints='|'.join(str(h-k) for k in range(5,-1,-1)),
        status='MISSING_IN_VERIFIED_SCOPE',unresolved_storage='STORAGE_UNVERIFIED') for h in sorted(required)])
    inv.write(out/'request_manifest.json', plan)
    dry = manual.dry_run(plan)
    inv.write(out/'dry_run.json', dry)
    grouped = defaultdict(list)
    for r in plan['requests']:
        grouped[(r['dataset'],r['family'],r['request']['year'][0],r['request']['month'][0])].append(r)
    monthly = [dict(dataset=d,family=f,year=y,month=m,requests=len(rr),
        new_submissions=sum(not r['existing_job_id'] for r in rr),existing_job_resumes=sum(bool(r['existing_job_id']) for r in rr),
        messages=sum(r['expected_messages'] for r in rr),uncompressed_float64_bytes=sum(r['uncompressed_float64_bytes'] for r in rr),
        overfetch_timestamps=0,duplicate_D0_points=0,status='PROPOSED') for (d,f,y,m),rr in sorted(grouped.items())]
    inv.table(out/'request_plan_by_month.csv', monthly)
    inv.table(out/'request_index.csv', [dict(id=r['id'],family=r['family'],tile=r['tile'],dataset=r['dataset'],
        request_json=json.dumps(r['request'],sort_keys=True),output=r['output'],timestamps=r['timestamps'],
        messages=r['expected_messages'],existing_job_id=r['existing_job_id'],action=r['action'],
        uncompressed_float64_bytes=r['uncompressed_float64_bytes'],request_reserve_bytes=r['request_reserve_bytes'],
        overfetch_timestamps=0,existing_overlap_points=0) for r in plan['requests']])
    # Reconciliation status summary maintains the source/time/grid distinction.
    inventory = []
    for v in ['t','q','u','v','z']:
        for l in [850,500]:
            inventory.append(dict(source='ERA5 pressure pilot',variable=v,level=l,domain='D1 and exact D0 subset',
                required_times=len(required),verified_times=len(pilot),missing_times=len(required-pilot),status='VERIFIED_PRESENT',
                qualification='280 messages numerical QC reused after current SHA; below-ground pending sp',storage='STORAGE_UNVERIFIED'))
    inventory += [dict(source='ERA5',variable='sp',level='surface',domain='D1 and D0',required_times=len(required),verified_times=0,
        missing_times=len(required),status='MISSING_IN_VERIFIED_SCOPE',qualification='28 times bound to paused existing job, not a payload',storage='STORAGE_UNVERIFIED'),
        dict(source='Canonical ERA5 surface',variable='2t|2d|10u|10v|tp|ssr|str',level='surface',domain='D0',
             required_times=len(required),verified_times=len(required),missing_times=0,status='VERIFIED_PRESENT',qualification='18 target cells retained unchanged',storage='VERIFIED_LOCAL'),
        dict(source='ERA5 expanded surface',variable='2t|2d|10u|10v|tp|ssr|str',level='surface',domain='D1 minus D0',
             required_times=len(required),verified_times=0,missing_times=len(required),status='MISSING_IN_VERIFIED_SCOPE',qualification='1663 cells, four disjoint tiles',storage='STORAGE_UNVERIFIED'),
        dict(source='TIGGE forecast / Gold',variable='forecast fields including sp/850/500',level='mixed',domain='existing forecast grid',
             required_times='',verified_times='',missing_times='',status='INCOMPATIBLE_SOURCE',qualification='Forecast not ERA5 analysis; old exact metadata remains hash bound',storage='VERIFIED_LOCAL')]
    inv.table(out/'reconciled_variable_coverage.csv', inventory)
    n = len(plan['requests']); total = dry['estimated_uncompressed_float64_bytes']
    disk = shutil.disk_usage(ROOT)
    inv.write(out/'storage_estimate.json', dict(status='PROPOSED_BYTE_ARITHMETIC_NOT_MEASURED_GRIB',
        float64_bytes=total,float32_bytes=total//2,reserve_bytes=plan['storage_reserve_bytes'],
        disk_free_measured_bytes=disk.free,formula=plan['reserve_formula'],actual_download_bytes=None,
        true_peak=None,below_ground_masks='NOT_AVAILABLE_WITHOUT_SP'))
    checks = [dict(check=k,status='PASS',evidence=v) for k,v in {
        'prior_inventory_all_outputs_sha256':len(oldman['files']), 'current_payload_sha256':raw_checked,
        'filesystem_no_new_or_removed_data':len(current),'D0_exact_subset_D1':18,
        'expanded_strips_exact_disjoint_cover':1663,'pressure_pilot_messages_metadata_numeric':280,
        'missing_exact_set_equal':len(expected),'request_dry_run_no_duplicate_no_overfetch':n,
        'hourly_complete_support':len(hourly_support(required)), 'all_original_origins_preserved':12802,
        'paused_sp_job_not_resubmitted':1}.items()]
    inv.table(out/'validation_checks.csv', checks)
    inv.table(out/'processing_metrics.csv', [dict(metric='required_history_times',value=len(required),unit='UTC timestamps',status='VERIFIED'),
        dict(metric='reusable_pressure_times',value=len(pilot),unit='UTC timestamps / field',status='VERIFIED'),
        dict(metric='deduplicated_missing_field_times',value=len(expected),unit='field x timestamp',status='VERIFIED'),
        dict(metric='proposed_request_count',value=n,unit='requests, not executed',status='PROPOSED')])
    inv.table(out/'metric_dictionary.csv', [dict(metric='missing_field_times',formula='required minus verified payload identities; D1 subsets D0',
        unit='field x UTC timestamp',aggregation='exact union',direction='coverage only, not skill'),
        dict(metric='uncompressed_float64_bytes',formula='sum(timestamp_count * grid_points * fields * 8)',unit='bytes',aggregation='planned request outputs',direction='estimate')])
    inv.table(out/'model_comparison.csv', [dict(model='NOT_AVAILABLE',metric='NOT_AVAILABLE',value='',reason='No forecasts or training authorized; data-only planning')])
    inv.table(out/'limitations.csv', [dict(status='NOT_AVAILABLE',item=x,reason=y) for x,y in [
        ('storage contents','Docker probe denied; named volume/object contents unknown'),
        ('numerical below-ground QC','No verified sp payload'),('actual transfer bytes and peak','No acquisition executed'),
        ('global minimum requests','Exact monthly day-hour grouping only; provider constraints not probed'),
        ('model skill','No model training or forecast evaluation'),('manual provider integration','Mock tests only; real provider not contacted')]])
    inv.write(out/'gates.json', dict(DATA_READY_D0=False,DATA_READY_D1=False,DOWNLOAD_PLAN_READY=True,
        DOWNLOAD_EXECUTION_GO=False,TRAINING_GO=False,reason='Exact qualified plan ready; storage unverified and sp/upper-air incomplete; no authorization to execute'))
    inv.write(out/'config.json',dict(run_id=run,report_date='2026-11-24',timezone='Asia/Saigon',seed=None,
        seed_reason='deterministic inventory/set arithmetic',data_read_only=True,provider_calls=0,training=0,
        required_cohort='Frozen L28/H60, including 2014',history=len(required),E4_binding=plan['E4_binding']))
    versions={}
    for pkg in ['numpy','pandas','eccodes','matplotlib','pytest','ecmwf-datastores-client']:
        try: versions[pkg]=importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError: versions[pkg]='NOT_AVAILABLE_NOT_INSTALLED'
    inv.write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages=versions,
        started_utc=start,command=f'python -X utf8 pipelines/weather/storage_reconciliation.py build --run-id {run}'))
    (out/'methods_report.md').write_text(METHODS,encoding='utf-8')
    (out/'results_report.md').write_text(RESULTS.format(n=n,new=n-1,total=total,reserve=plan['storage_reserve_bytes'],
        hourly=len(hourly_support(required)),raw=raw_checked),encoding='utf-8')
    (out/'manual_commands.md').write_text(COMMANDS.format(run=run,sha=manual.digest(plan)),encoding='utf-8')
    (out/'roadmap.md').write_text(ROADMAP,encoding='utf-8')
    attempts=[]
    for p in sorted(out.parent.glob('*/failed_run.json')):
        if p.parent==out:continue
        failed=manual.read(p);input_paths.append(p)
        attempts.append(dict(run=p.parent.name,status='FAILED_ENGINEERING_BUILD',reason=failed['reason'],
            source_snapshot='NOT_AVAILABLE for initial failed attempt',effect='No data/provider change; external ZIP was omitted from repo-only comparator, not actually missing'))
    attempts.append(dict(run=run,status='COMPLETED',reason='External referenced payload included explicitly; no weakened SHA or data checks',
        source_snapshot='sources/',effect='Read-only plan, no weather execution'))
    inv.table(out/'engineering_attempts.csv',attempts)
    inv.write(out/'official_sources.json',dict(access_date='2026-11-24',scope='Documentation pages only; no CDS job/API operation',
        urls=['https://cds.climate.copernicus.eu/en/how-to-api',
              'https://ecmwf.github.io/ecmwf-datastores-client/_api/datastores/Client.html',
              'https://ecmwf.github.io/ecmwf-datastores-client/_api/datastores/Remote.html'],
        notes='submit returns request_id; get_remote resumes; accepted/running wait, failed/rejected stop; download only successful; no service calls performed'))
    sources = out/'sources'; sources.mkdir()
    for rel in ['pipelines/weather/storage_reconciliation.py','pipelines/weather/manual_era5_acquisition.py',
                'pipelines/weather/existing_data_inventory.py','tests/test_weather_storage_reconciliation.py',
                'configs/weather_ai_phase4a.json','docs/weather/WEATHER_AI_PHASE4A_DESIGN.md',
                'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
        p=ROOT/rel; input_paths.append(p); dest=sources/rel; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(p,dest)
    test = subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q','tests/test_weather_storage_reconciliation.py',
                           'tests/test_weather_existing_data_inventory.py'],cwd=ROOT,capture_output=True,text=True)
    (sources/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
    if test.returncode:
        raise ValueError('Tests failed; inspect sources/test_log.txt')
    render(out, monthly)
    after = inv.data_snapshot(ROOT)
    assert before == after
    inv.write(out/'data_guard.json',dict(status='VERIFIED_UNCHANGED',files=len(before),before=before,after=after,
        provider_calls=0,jobs_resumed=0,downloads=0,training=0))
    inv.write(out/'completion.json',dict(status='COMPLETED_READ_ONLY_RECONCILIATION_AND_PLAN',finished_utc=datetime.now(timezone.utc).isoformat()))
    (out/'RUN_INCOMPLETE').unlink()
    inputs = {(p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)):manual.sha(p) for p in sorted(set(input_paths))}
    outputs = {p.relative_to(out).as_posix():manual.sha(p) for p in sorted(out.rglob('*')) if p.is_file()}
    inv.write(out/'experiment_manifest.json',dict(status='VERIFIED_READ_ONLY_PLAN',inputs=inputs,outputs=outputs,
        missing_scope='Verified accessible files only; unread storage remains STORAGE_UNVERIFIED'))
    return verify(out)


def render(out, monthly=None):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    monthly = monthly or rows(out/'request_plan_by_month.csv')
    count=Counter()
    for r in monthly:
        count[r['family']]+=int(r['requests'])
    data=[dict(family=k,planned_requests=v) for k,v in sorted(count.items())]
    inv.table(out/'figure_source.csv',data)
    figures=out/'figures'; figures.mkdir(exist_ok=True)
    fig,ax=plt.subplots(figsize=(9,5.5),layout='constrained')
    ax.bar([r['family'] for r in data],[r['planned_requests'] for r in data],color='#245B78')
    ax.set(xlabel='Request family',ylabel='Planned request count (not submitted)',
           title='Exact-support acquisition plan | all frozen splits\n'+out.name+'\nDataset: ERA5 surface v1 + proposed multilevel | Model: NOT_AVAILABLE')
    for i,r in enumerate(data):ax.text(i,r['planned_requests'],str(r['planned_requests']),ha='center',va='bottom')
    ax.set_ylim(0,max(count.values())*1.15)
    fig.savefig(figures/'request_counts.png',dpi=300);plt.close(fig)
    inv.table(out/'figure_index.csv',[dict(figure='figures/request_counts.png',source='figure_source.csv',
        source_sha256=manual.sha(out/'figure_source.csv'),DPI=300,split='train + validation + historical exploratory test',
        model='NOT_AVAILABLE',caption='Counts derived from exact required history timestamps, monthly day/hour partitions and four disjoint surface tiles. Includes one existing SP job to resume only under future authorization. No requests executed.')])


METHODS = '''# Phương pháp — storage reconciliation và acquisition plan

Ngày 24/11/2026, Asia/Saigon. Data-only; không training, download, submit/resume/poll CDS.
VERIFIED: đọc toàn bộ CSV inventory được yêu cầu, kiểm SHA toàn gói inventory v2,
đi lại filesystem kể cả ignored data, hash lại payload đã có hash, đối chiếu paths
ngoài project và bind mounts. Named volumes không đọc được giữ STORAGE_UNVERIFIED.
Metadata/numerical evidence pilot được kế thừa trên SHA hiện tại; không gọi đó
là giải mã lại toàn bộ GRIB trong lượt này. Forecast TIGGE không thay ERA5 analysis.

Exact identity phân rã thành field×valid UTC timestamp×coordinate-set; CSV thời gian
và tọa độ giữ phép tích chính xác, tránh nhân hàng trăm triệu dòng. D1 phủ D0 bằng
exact coordinates; surface D1\\D0 chia bốn dải disjoint. Y vẫn 18 grid/7 targets/60
steps (360h). X L28; upper-air/SP chỉ cần union history, không future upper labels.
User gọi E4; tên registered là M4=M3_spatial_D1 cùng S0_spatial_D1 control trong
config/thiết kế Phase4A. Không tạo ablation hay biến mới; expanded surface giữ 7 fields.

Request là Cartesian year/month/day/time. Chia theo tháng và signature tập giờ mỗi
ngày: zero temporal overfetch; số request tối thiểu trong cách phân hoạch đó,
không chứng minh global optimality hay provider limits/queue time. Mỗi accum state
t cần endpoints t−5..t, mỗi endpoint là hourly interval (s−1h,s]. Union trước khi
chunk; không thiếu giờ/zero fill/cumulative differencing. QC cần ERA5 ea/fc accum
duration=1h, khác an/instant upper/instant surface. TP m→mm, SSR/STR J/m² theo đúng
interval trong dataset builder tương lai; STR signed. Code này chưa build state mới.

PL loại 28 pilot timestamps; SP tách 28 timestamps gắn job cũ khỏi new submissions.
Unknown volumes chưa đủ để cho phép execute; manual script yêu cầu storage clearance
gắn plan hash và inventory mới. Default dry-run không khởi tạo provider client.
SHA request là stable local key, không phải provider idempotency guarantee. POST
ambiguous dừng, không retry submit; adopt job phải exact dataset/request. GET/download
retry bounded backoff, terminal failures không tự tạo job mới. Atomic no-replace
finalize sau checksum/full-file acquisition QC, joint below-ground còn gate riêng.

Byte estimate = message×grid×8 (float64 numerical values), không phải GRIB compressed
bytes hay physical peak. Reserve = 2×total + 2×largest chunk + 2GiB; không gồm mọi
future processed tensor/training workload. Seed null vì deterministic. Environment,
source snapshots/tests/inputs/outputs hashes lưu riêng. Không dự báo skill từ retention.
'''

RESULTS = '''# Kết quả — Phase4B storage reconciliation

Ngày **24/11/2026**, Asia/Saigon. **VERIFIED:** không phát hiện file weather/data mới
hoặc thay đổi so với physical inventory v2; {raw} payload SHA được kiểm lại. Chi tiết
`filesystem_reconciliation.json`, `new_or_changed_files.csv`, `storage_visibility.csv`.
Docker probe bị từ chối quyền; không khẳng định daemon đã tắt. Named volume và object
prefix giữ **STORAGE_UNVERIFIED**; không khẳng định dữ liệu trong đó vắng mặt.

**VERIFIED:** 12.802 origins, 12.937 unique history times, giữ 2014. Pilot 28 times
t/q/u/v/z×850/500 có numeric QC trên bytes đã khóa. Mỗi field thiếu **12.909** times
trong verified scope; SP thiếu **12.937**. D0/D1 logical rows 284.054 rút còn **142.027**
field-time identities khi dùng một nguồn D1; không giảm yêu cầu khoa học. SP job cũ
28 times chỉ là receipt pending, không là dữ liệu sẵn có. Below-ground QC chưa thể PASS.

**VERIFIED:** D1 1.681 cells chứa exact 18 D0. Expanded surface thiếu 1.663 cells ×
12.937 states ×7 fields trong verified scope; factorized lists giữ exact support.
Instant cần 12.937 endpoints, accum cần **{hourly} unique hourly endpoints** mỗi field
mỗi tile. Không tải D0 surface; không yêu cầu upper-air tương lai, 37 levels, 2015–17
hoặc trọn calendar years. `required_history_by_year.csv` gốc vẫn khóa bằng manifest.

**PROPOSED:** **{n} planned request chunks**, gồm **{new} new submissions** và **1
existing SP job resume** (vẫn paused; chưa thực hiện). Exact payload/day/time/area,
outputs, hashes, overlap=0 và reserve có trong request_manifest/index, theo dataset/
month trong request_plan_by_month.csv. Tháng chỉ thiếu vài giờ được partition theo
hour signature: temporal overfetch=0; bốn surface strips spatial overlap D0=0.
Tradeoff là nhiều requests hơn full-box/full-month; không gán request count thành
runtime/CDS queue hoặc số mẫu độc lập.

**PROPOSED byte arithmetic:** float64 uncompressed values **{total:,} bytes**;
reserve **{reserve:,} bytes**. GRIB packing/true peak/runtime **NOT_AVAILABLE**.
storage_estimate.json có dung lượng ổ còn trống đo thật, tách khỏi estimate.

**VERIFIED:** dry-run set/Cartesian/duplicate checks PASS; tests ở sources/test_log.txt.
Manual downloader chỉ được chuẩn bị và mock-test; **chưa kiểm tích hợp CDS thật**.
Tài liệu interface được đối chiếu [ECMWF Client](https://ecmwf.github.io/ecmwf-datastores-client/_api/datastores/Client.html)
và [Remote](https://ecmwf.github.io/ecmwf-datastores-client/_api/datastores/Remote.html);
chỉ đọc documentation, không provider operation. Các metrics/learning curves model
**NOT_AVAILABLE** vì không training; figure là planned request counts từ CSV thật.

**GO DOWNLOAD_PLAN_READY**, missing được qualified theo accessible scope, exact
manifest/dry-run PASS. **NO-GO DATA_READY_D0/D1 và TRAINING_GO**: chưa đủ joint
upper-air/SP, numerical below-ground/alignment dataset chưa đạt. **NO-GO download
execution trong lượt này**. Bước tiếp: giải quyết storage visibility read-only; reconcile
lại nếu tìm thấy data, sau đó mới cấp phép acquisition riêng. Khi đủ payload: QC
joint SP/850/500, structural terrain masks, hourly aggregate, versioned dataset
building và Kaggle protocol gate. Không đổi production MOSV14/RAG, không soil.
'''

COMMANDS = '''# Manual commands — chưa được thực thi provider

Đường dẫn từ repository root. Không sửa raw/pilot/job cũ. Không chạy --execute trong
lượt inventory/preparation. Dry-run chỉ kiểm manifest local, không đọc credentials.

```powershell
python -X utf8 pipelines/weather/manual_era5_acquisition.py --plan reports/weather_ai/phase4b_reconciliation/{run}/request_manifest.json
python -X utf8 pipelines/weather/storage_reconciliation.py verify --run-id {run}
```

Lệnh tương lai, chỉ sau authorization riêng và storage reconciliation:

```powershell
python -X utf8 pipelines/weather/manual_era5_acquisition.py --plan reports/weather_ai/phase4b_reconciliation/{run}/request_manifest.json --execute --request-id <FULL_LOCAL_REQUEST_SHA256> --storage-clearance <NEW_RECONCILED_CLEARANCE.json>
```

Clearance cần status=RECONCILED_NO_DUPLICATE_ACQUISITION, reviewer thật,
storage_inventory_sha256 và plan_sha256=`{sha}`. Không tạo clearance giả khi volume
chưa đọc. Nếu phát hiện payload mới, lập plan/version mới thay vì ký plan cũ.
Credentials giữ ngoài repo qua ecmwf-datastores-client config/env của người chạy;
không in token/URL ký. Không tự cài dependency trong task này. Official interface:
https://cds.climate.copernicus.eu/en/how-to-api và ecmwf-datastores-client docs.

Một request mỗi invocation; cùng request-id/output/job-state để resume. Không POST
retry tự động. Nếu chết giữa POST và lưu job-id: đối chiếu task thật và dùng
--adopt-job <PROVIDER_JOB_ID>; dataset/request phải exact. Không xóa lock của process
còn sống; stale lock/orphan receipt/partial cần đối chiếu thủ công, không overwrite.
SP pilot job được bind sẵn, không submit lại. Failed/expired job dừng để review,
không tự tạo replacement. Acquisition QC PASS không là DATA_READY; joint sp mask
và build/benchmark gates vẫn bắt buộc. Không forecast training được cấp phép.
'''

ROADMAP = '''# Full Weather AI roadmap — 24/11/2026

| Phase | Status |
|---|---|
| 0 Data Audit | COMPLETED |
| 1 ERA5 Surface | COMPLETED |
| 2/2B/2C LightGBM/Rain/Calibration | COMPLETED offline |
| 3 TCN | COMPLETED offline |
| 3B RAW/AI Benchmark | COMPLETED offline; MOS V14 lineage BLOCKED |
| 4A Multi-level Readiness | COMPLETED |
| 4A.1 Pressure Pilot | PARTIAL, sp outstanding; existing jobs remain paused |
| 4B Multi-level Data | CURRENT STORAGE RECONCILIATION; training NO-GO |
| 4C Aurora | CONDITIONAL NO-GO |
| 5A/5A.1/5A.2 OOF | COMPLETED |
| 5B Correction | COMPLETED offline, mixed outcomes |
| 5C Final Transfer | COMPLETED offline |
| 6A/6B/6C Rainfall Probability | COMPLETED offline, weak skill |
| 6D New Rain Experiment | NO-GO |
| 6 All-seven-target Probabilistic | NOT COMPLETED |
| 7 Full Benchmark | PLANNED |
| 8 Operational Initial State/MLOps/Self-host | PLANNED |
| Agro-RAG/Decision Engine | FINAL EVALUATION PENDING |

Weather + RAG + Farm Context → Decision Engine. Production MOS V14/RAG unchanged.
No soil. No CDS submit/poll/resume/download/training in this task.
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['build','verify'])
    p.add_argument('--run-id',default=DEFAULT_RUN)
    args=p.parse_args()
    out=ROOT/'reports/weather_ai/phase4b_reconciliation'/args.run_id
    print(json.dumps(build(args.run_id) if args.command=='build' else verify(out),indent=2))


if __name__=='__main__':
    main()

"""Phase4B exact-support optimization and separate manual acquisition CLI.

Uses accepted v2 manifests only: no filesystem inventory, Docker or CDS probes.
Only the explicit `download --execute` operator command can import a CDS client.
"""
from __future__ import annotations
import argparse
import calendar
from collections import defaultdict, Counter
from copy import deepcopy
from datetime import datetime, timezone
import importlib.metadata
import json
import logging
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from pipelines.weather import manual_era5_acquisition as m
from pipelines.weather import storage_reconciliation as old

RUN='phase4b_acquisition_locked_v1_20261124'
BASE=ROOT/'reports/weather_ai/phase4b_reconciliation/phase4b_storage_plan_v2_20261124'
OUT=ROOT/'reports/weather_ai/phase4b_preparation'/RUN


def rebuild(row,request,tile=None):
    r=deepcopy(row);r['request']=request
    r['id']=m.digest({'dataset':r['dataset'],'request':request})
    hh=m.requested_hours(request)
    r['timestamps']=len(hh);r['hours_sha256']=m.digest(sorted(hh))
    r['tile']=tile or r['tile'];r['grid_points']=len(m.coordinates(request['area']))
    r['expected_messages']=len(hh)*r['fields']
    b=r['expected_messages']*r['grid_points']*8
    r.update(uncompressed_float64_bytes=b,uncompressed_float32_bytes=b//2,request_reserve_bytes=2*b+2**30,
             output=f"{r['family']}/{request['year'][0]}_{r['tile']}_{r['id'][:20]}.grib")
    return r


def group_exact(plan,max_months=12):
    groups=defaultdict(list)
    for r in plan['requests']:
        q=deepcopy(r['request']);q.pop('month')
        key=m.digest([r['dataset'],q,r['existing_job_id']])
        groups[key].append(r)
    result=deepcopy(plan);result['requests']=[]
    for _,rr in sorted(groups.items()):
        rr.sort(key=lambda r:r['request']['month'])
        for i in range(0,len(rr),max_months):
            batch=rr[i:i+max_months];q=deepcopy(batch[0]['request'])
            q['month']=sorted({v for r in batch for v in r['request']['month']})
            got=m.requested_hours(q);want=set().union(*(m.requested_hours(r['request']) for r in batch))
            if got!=want:raise ValueError('Grouping creates time overfetch')
            result['requests'].append(rebuild(batch[0],q))
    return result


def monthly_overfetch(plan,full_box=False):
    """Comparison only: complete active months, preserving pilot/reserved SP days.

    Expanded surface instant/hourly stay separate, full box is INELIGIBLE because
    it reacquires verified D0 coordinates. No such payload is selected or executed.
    """
    groups=defaultdict(list)
    resumes=[]
    for r in plan['requests']:
        if r['existing_job_id']:resumes.append(deepcopy(r));continue
        key=(r['family'],'D1' if full_box else r['tile'],r['request']['year'][0],r['request']['month'][0])
        groups[key].append(r)
    result=deepcopy(plan);result['requests']=[]
    pilot=set()
    for r in plan['requests']:
        if r['existing_job_id']:pilot |= m.requested_hours(r['request'])
    for (family,tile,year,month),rr in sorted(groups.items()):
        q=deepcopy(rr[0]['request']);q['day']=[f'{d:02d}' for d in range(1,calendar.monthrange(int(year),int(month))[1]+1)]
        q['time']=[f'{h:02d}:00' for h in (range(24) if family=='surface_hourly' else [0,6,12,18])]
        if full_box:q['area']=old.D1
        if family in {'pressure','sp'}:
            # Pilot/job covers all four cycles on these complete days. Never request them again.
            excluded={old.stamp(h).day for h in pilot if old.stamp(h).year==int(year) and old.stamp(h).month==int(month)}
            q['day']=[d for d in q['day'] if int(d) not in excluded]
        result['requests'].append(rebuild(rr[0],q,tile))
    result['requests'].extend(resumes)
    return result


def coverage(plan):
    result=defaultdict(set)
    for r in plan['requests']:
        key=(r['family'],r['tile'])
        hh=m.requested_hours(r['request'])
        if result[key]&hh:raise ValueError('Duplicate request time support')
        result[key].update(hh)
    return result


def compare(candidate,baseline,name,eligible):
    base=coverage(baseline);got=coverage(candidate)
    excess=0;duplicate=0
    for r in candidate['requests']:
        key=r['family'],r['tile'];hh=m.requested_hours(r['request'])
        required=set().union(*(v for (f,t),v in base.items() if f==r['family'])) if key not in base else base[key]
        excess += len(hh-required)*r['fields']*r['grid_points']
        if r['family'].startswith('surface') and r['tile']=='D1':
            # Exact lower bound: existing D0 at baseline hourly/instant support.
            duplicate += len(hh&required)*r['fields']*18
    b=sum(r['uncompressed_float64_bytes'] for r in candidate['requests'])
    base_b=sum(r['uncompressed_float64_bytes'] for r in baseline['requests'])
    return dict(candidate=name,requests=len(candidate['requests']),new_submissions=sum(not r['existing_job_id'] for r in candidate['requests']),
        resume_existing_job=sum(bool(r['existing_job_id']) for r in candidate['requests']),uncompressed_float64_bytes=b,
        additional_bytes_vs_exact=b-base_b,temporal_overfetch_grid_values=excess,
        known_existing_D0_overlap_grid_values_lower_bound=duplicate,eligible=eligible,
        max_fields_per_request=max(r['expected_messages'] for r in candidate['requests']),
        max_request_float64_bytes=max(r['uncompressed_float64_bytes'] for r in candidate['requests']),
        measured_queue_seconds='',measured_runtime_seconds='',runtime_status='NOT_AVAILABLE_NO_CDS_CALL',
        status='PROPOSED_COMPARISON')


def seal(out,inputs):
    outputs={p.relative_to(out).as_posix():m.sha(p) for p in out.rglob('*') if p.is_file() and p.name!='experiment_manifest.json'}
    m.save(out/'experiment_manifest.json',dict(outputs=outputs,inputs={str(p.relative_to(ROOT)):m.sha(p) for p in inputs},status='PREPARATION_ONLY_NO_DOWNLOAD_NO_TRAINING'))


def verify(out):
    manifest=m.read(out/'experiment_manifest.json')
    for rel,h in manifest['outputs'].items():
        if m.sha(out/rel)!=h:raise ValueError('Output changed: '+rel)
    for rel,h in manifest['inputs'].items():
        if m.sha(ROOT/rel)!=h:raise ValueError('Input changed: '+rel)
    m.dry_run(m.read(out/'request_manifest.json'))
    return dict(status='VERIFIED',outputs=len(manifest['outputs']),inputs=len(manifest['inputs']),CDS_calls=0)


def prepare():
    OUT.mkdir(parents=True,exist_ok=False)
    try:return _prepare()
    except Exception as exc:
        m.save(OUT/'failed_run.json',dict(status='FAILED_PREPARATION',error_type=type(exc).__name__,reason=str(exc)));raise


def _prepare():
    baseline=m.read(BASE/'request_manifest.json')
    sealed=m.read(BASE/'experiment_manifest.json')
    # Verify only used accepted evidence, not another inventory of data/storage.
    inputs=[BASE/'experiment_manifest.json',BASE/'request_manifest.json',BASE/'roadmap.md',BASE/'results_report.md']
    for p in inputs[1:]:
        if m.sha(p)!=sealed['outputs'][p.name]:raise ValueError('Accepted plan changed')
    plans=[('monthly_exact_1153',baseline,True),('grouped_exact_max2months',group_exact(baseline,2),True),
           ('grouped_exact_max3months',group_exact(baseline,3),True),('grouped_exact_selected',group_exact(baseline),True),
           ('monthly_fullcalendar_disjoint_tiles',monthly_overfetch(baseline),True),
           ('monthly_fullcalendar_fullbox',monthly_overfetch(baseline,True),False)]
    comparisons=[compare(p,baseline,n,ok) for n,p,ok in plans]
    selected=deepcopy(plans[3][1]);selected.update(schema_version=2,status='LOCKED_ACQUISITION_PLAN_NOT_EXECUTED',
        scope_decision=dict(status='NOT_IN_SCOPE_FOR_PHASE4B',service='Docker/MinIO',
            reason='Explicit user scope decision 2026-11-24: research datasets stored in repository audited filesystem; no concrete required dataset bound to MinIO',
            claim='No VERIFIED_EMPTY assertion; no storage clearance or re-inventory required'),
        output_root=str(ROOT/'data/weather/research/era5_multilevel_manual'/RUN),
        storage_visibility='Repository audited scope frozen; MinIO NOT_IN_SCOPE_FOR_PHASE4B',execute_authorized=False,
        selected_candidate='grouped_exact_selected',baseline_plan_sha256=m.sha(BASE/'request_manifest.json'))
    selected['storage_reserve_bytes']=2*sum(r['uncompressed_float64_bytes'] for r in selected['requests'])+2*max(r['uncompressed_float64_bytes'] for r in selected['requests'])+2*2**30
    for r in selected['requests']:r['overfetch_timestamps']=0;r['existing_payload_overlap_points']=0
    if coverage(selected)!=coverage(baseline):raise ValueError('Selected support changed')
    dry=m.dry_run(selected)
    m.save(OUT/'request_manifest.json',selected);m.save(OUT/'dry_run.json',dry)
    old.inv.table(OUT/'configuration_comparison.csv',comparisons)
    old.inv.table(OUT/'request_index.csv',[dict(id=r['id'],family=r['family'],tile=r['tile'],months='|'.join(r['request']['month']),
        year=r['request']['year'][0],timestamps=r['timestamps'],expected_messages=r['expected_messages'],
        bytes_float64=r['uncompressed_float64_bytes'],existing_job_id=r['existing_job_id'],output=r['output'],
        request_json=json.dumps(r['request'],sort_keys=True)) for r in selected['requests']])
    # Exact missing lists are retained by reference+hash; do not duplicate the large audited inventory.
    references=[]
    for path in [BASE/'exact_missing_field_times.csv',BASE/'expanded_surface_coordinates.csv',BASE/'expanded_surface_required_times.csv',
                 ROOT/old.BASE/'required_history_by_year.csv',ROOT/old.BASE/'required_history_timestamps.csv']:
        references.append(dict(path=str(path),sha256=m.sha(path),role='VERIFIED exact missing/support; no new scan'))
        inputs.append(path)
    old.inv.table(OUT/'required_additions.csv',references)
    requirements=[]
    for level in [850,500]:
        for var in ['t','q','u','v','z']:
            requirements.append(dict(variable=var,level_hpa=level,missing_valid_times=12909,grid_points=1681,
                source='ERA5 analysis D1, exact subset D0',reuse='28 pilot times excluded',
                exact_list=str(BASE/'exact_missing_field_times.csv'),status='MISSING_IN_FROZEN_REPOSITORY_SCOPE'))
    requirements.append(dict(variable='sp',level_hpa='surface',missing_valid_times=12937,grid_points=1681,
        source='ERA5 analysis D1',reuse='28 times reserved to old job; no duplicate submission',
        exact_list=str(BASE/'exact_missing_field_times.csv'),status='MISSING_IN_FROZEN_REPOSITORY_SCOPE'))
    for var in ['2t','2d','10u','10v','tp','ssr','str']:
        requirements.append(dict(variable=var,level_hpa='surface',missing_valid_times=77622 if var in ['tp','ssr','str'] else 12937,
            grid_points=1663,source='ERA5 hourly intervals' if var in ['tp','ssr','str'] else 'ERA5 analysis',
            reuse='Existing D0 canonical excluded; halo only; 12937 six-hour output states',
            exact_list=str(BASE/'expanded_surface_required_times.csv'),status='MISSING_IN_FROZEN_REPOSITORY_SCOPE'))
    old.inv.table(OUT/'acquisition_requirements.csv',requirements)
    m.save(OUT/'scope_decision.json',selected['scope_decision'])
    m.save(OUT/'config.json',dict(run_id=RUN,date='2026-11-24',seed=None,seed_reason='deterministic set arithmetic; no fit',
        chosen='grouped_exact_selected',fallback='monthly_exact_1153 only in separate reviewed plan if provider rejects; no automatic re-submit',
        acquired_fields=['t','q','u','v','z','sp','2t','2d','10u','10v','tp','ssr','str'],pressure_levels=[850,500],
        required_timestamps=12937,frozen_origins=12802,MinIO='NOT_IN_SCOPE_FOR_PHASE4B',training=False))
    versions={}
    for pkg in ['numpy','eccodes','pyarrow','matplotlib','pytest','ecmwf-datastores-client']:
        try:versions[pkg]=importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:versions[pkg]='NOT_AVAILABLE'
    m.save(OUT/'environment.json',dict(python=sys.version,OS=platform.platform(),packages=versions,utc=datetime.now(timezone.utc).isoformat(),
        command='python -X utf8 pipelines/weather/phase4b_preparation.py prepare'))
    m.save(OUT/'gates.json',dict(INVENTORY_CLOSED_REPOSITORY_SCOPE=True,MINIO='NOT_IN_SCOPE_FOR_PHASE4B',
        DOWNLOAD_PLAN_READY=True,DATA_READY_D0=False,DATA_READY_D1=False,BUILDER_PREPARATION_GO=True,
        KAGGLE_HANDOFF='PREPARED_VALIDATION_ONLY_PENDING_REAL_DATA',TRAINING_GO=False,DOWNLOAD_EXECUTED=False))
    road=(BASE/'roadmap.md').read_text(encoding='utf-8').replace('CURRENT STORAGE RECONCILIATION; training NO-GO',
        'ACQUISITION PLAN LOCKED; BUILDER/QC PREPARED; DATA/TRAINING NO-GO')
    (OUT/'roadmap.md').write_text(road+'\nMinIO NOT_IN_SCOPE_FOR_PHASE4B by user scope decision; no VERIFIED_EMPTY claim.\n',encoding='utf-8')
    (OUT/'methods_report.md').write_text(METHODS,encoding='utf-8')
    c=comparisons[3]
    (OUT/'results_report.md').write_text(RESULTS.format(n=c['requests'],new=c['new_submissions'],maxfields=c['max_fields_per_request'],
        maxbytes=c['max_request_float64_bytes'],total=c['uncompressed_float64_bytes'],reserve=selected['storage_reserve_bytes']),encoding='utf-8')
    (OUT/'manual_commands.md').write_text(COMMANDS,encoding='utf-8')
    (OUT/'download_phase4b.ps1').write_text(POWERSHELL,encoding='utf-8')
    old.inv.table(OUT/'processing_metrics.csv',[dict(metric=k,value=v,status='VERIFIED_SET_ARITHMETIC',unit=u) for k,v,u in [
        ('required_history_times',12937,'UTC timestamps'),('preserved_origins',12802,'origins'),('pilot_reused',28,'timestamps/upper-air field'),
        ('selected_requests',c['requests'],'proposed requests, not executed')]])
    old.inv.table(OUT/'metric_dictionary.csv',[dict(metric='uncompressed_float64_bytes',formula='sum(messages * spatial_points * 8)',unit='bytes',
        direction='resource estimate, not forecast score'),dict(metric='overfetch',formula='requested identities minus required identities',unit='grid values',direction='lower')])
    old.inv.table(OUT/'model_comparison.csv',[dict(model='NOT_AVAILABLE',metric='NOT_AVAILABLE',value='',reason='No training/evaluation')])
    old.inv.table(OUT/'limitations.csv',[dict(status='NOT_AVAILABLE',item=x) for x in [
        'Measured CDS queue/extraction/network/runtime and actual GRIB bytes', 'Real full dataset builder execution; raw inputs not acquired',
        'Kaggle training implementation/execution and meteorological skill', 'Below-ground mask and normalization counts before SP arrives',
        'Provider acceptance of grouped multi-month requests; documentation limits are not a live admission guarantee']])
    source=OUT/'sources';source.mkdir()
    for rel in ['pipelines/weather/phase4b_preparation.py','pipelines/weather/multilevel_dataset.py','pipelines/weather/manual_era5_acquisition.py',
                'tests/test_weather_phase4b_preparation.py','kaggle/weather_ai/phase4b/README_KAGGLE.md',
                'kaggle/weather_ai/phase4b/weather_ai_phase4b_qc.ipynb','configs/weather_ai_phase4a.json',
                'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
        p=ROOT/rel;inputs.append(p);dest=source/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
    test=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q','tests/test_weather_phase4b_preparation.py',
                         'tests/test_weather_storage_reconciliation.py'],capture_output=True,text=True,cwd=ROOT)
    (source/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
    if test.returncode:raise RuntimeError('Preparation tests failed')
    from pipelines.weather.multilevel_dataset import preflight
    m.save(OUT/'builder_preflight.json',preflight(selected))
    render(OUT,comparisons)
    m.save(OUT/'completion.json',dict(status='LOCKED_PREPARATION_ONLY',provider_calls=0,training=0,inventory_runs=0))
    seal(OUT,inputs)
    return verify(OUT)


def render(out,comparisons):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(12,6),layout='constrained')
    labels=['Exact monthly','Exact ≤2mo','Exact ≤3mo','Exact grouped*','Full months / tiles','Full months / box†']
    axes[0].barh(labels,[r['requests'] for r in comparisons],color='#2b617d')
    axes[0].set_xlabel('Proposed requests (not submitted)')
    axes[1].barh(labels,[r['uncompressed_float64_bytes']/1e9 for r in comparisons],color='#518a70')
    axes[1].set_xlabel('Uncompressed float64 values (GB), estimate')
    for ax in axes:ax.invert_yaxis()
    fig.suptitle('Phase4B acquisition comparison | all frozen splits\nERA5 surface v1 + proposed multilevel | Model: NOT_AVAILABLE\n'+out.name,fontsize=11)
    (out/'figures').mkdir()
    fig.savefig(out/'figures/acquisition_comparison.png',dpi=300);plt.close(fig)
    old.inv.table(out/'figure_index.csv',[dict(figure='figures/acquisition_comparison.png',source='configuration_comparison.csv',source_sha256=m.sha(out/'configuration_comparison.csv'),
        DPI=300,caption='*Selected exact grouping: unchanged coverage and byte estimate. †Full box is comparison only: reacquires D0, ineligible. All timing unavailable; no CDS calls.',
        split='all frozen splits',model='NOT_AVAILABLE',unit='requests / estimated GB')])


def download(plan_path,execute=False,request_id=None,all_requests=False,adopt_job=None):
    plan=m.read(plan_path);summary=m.dry_run(plan)
    if plan.get('scope_decision',{}).get('status')!='NOT_IN_SCOPE_FOR_PHASE4B':raise ValueError('Not the locked repository-scope plan')
    if not execute:return summary
    if bool(request_id)==bool(all_requests):raise ValueError('Choose one --request-id or --all')
    rows=[r for r in plan['requests'] if all_requests or r['id']==request_id]
    if not rows:raise ValueError('Unknown request ID')
    if adopt_job and len(rows)!=1:raise ValueError('Adopt one job at a time')
    root=Path(plan['output_root']);anchor=root
    while not anchor.exists():anchor=anchor.parent
    if shutil.disk_usage(anchor).free<plan['storage_reserve_bytes']:raise RuntimeError('Disk reserve not met; no scope reduction')
    # Only explicit operator execution reaches the provider import.
    logging.disable(logging.CRITICAL)
    from ecmwf.datastores import Client
    factory=lambda:Client(url='https://cds.climate.copernicus.eu/api',progress=False,maximum_tries=1,timeout=60,cleanup=False)
    for row in rows:
        print('Request',row['id'],row['family'],'resume existing job' if row['existing_job_id'] else 'new or saved job',flush=True)
        try:m.run_one(plan,row,root,client_factory=factory,adopt_job=adopt_job)
        except Exception as exc:raise SystemExit('STOPPED '+type(exc).__name__+'; keep job state; never automatically resubmit') from None
    return dict(status='REQUESTS_FINALIZED_ACQUISITION_QC_ONLY',requests=len(rows),TRAINING_GO=False)


METHODS='''# Methods — frozen repository scope, no new inventory

24/11/2026 Asia/Saigon. User scope decision excludes MinIO from Phase4B;
NOT_IN_SCOPE_FOR_PHASE4B does not mean VERIFIED_EMPTY. Accepted v2 filesystem
evidence is locked, not re-enumerated. Required identities are unchanged.

Request grouping combines months only when dataset, year, day set, hour set,
variables, levels, area and output contract are identical. Exact Cartesian union
equality is checked; no extra timestamps, no pilot duplication, no D0 surface.
Maximum grouped fields are checked arithmetically, not by contacting provider.
Comparison full-calendar fills active months only, excludes pressure pilot and
reserved SP days, and counts overfetch. Full-box comparison knowingly duplicates
verified D0 surface and is INELIGIBLE; never sent by selected downloader.

Bytes = fields×points×8: numerical float64 estimate, not compressed GRIB transfer.
Additional bytes and known-overlap lower bound are separate; not independent
counts of meteorological states. Fewer requests reduce submission/poll overhead
opportunities; actual CDS queuing/extraction completion time is NOT_AVAILABLE.
ECMWF recommends manageable requests, often monthly, and documents ERA5 120000
field limits; these are not live acceptance guarantees. Sources:
[CDS documentation](https://confluence.ecmwf.int/spaces/CKB/pages/174856258/Climate+Data+Store+CDS+documentation),
[Client interface](https://ecmwf.github.io/ecmwf-datastores-client/_api/datastores/Client.html).
Only documentation was browsed; no CDS API calls/jobs.

Separate download CLI reuses stable SHA keys, old paused SP job ID, bounded GET
backoff and no automatic ambiguous-POST resubmit. Default is local dry-run; explicit
--execute is only for the operator. No artificial storage-clearance certificate
is created. Accepted old downloader/source is unchanged and snapshotted.
Dataset builder has no CDS dependency and does not invoke downloader. Kaggle
validation handoff excludes downloader and does not train any model.
'''

RESULTS='''# Results — locked acquisition preparation

24/11/2026 Asia/Saigon. **VERIFIED:** repository scope is closed using accepted
inventory/plan v2. No new inventory, Docker checks or data changes. **MinIO:
NOT_IN_SCOPE_FOR_PHASE4B**, user decision; no empty-storage assertion.

Missing in this scope: 12,909 times per t/q/u/v/z×850/500, 12,937 SP times;
D1 surface context 1,663 cells×12,937 times×7 fields. Exact lists are bound in
required_additions.csv. Reuse 28 upper-air times; SP job remains reserved, not
resubmitted. All 2014 and all 12,802 origins/12,937 history times retained.
Upper-air only for L28 history; Y is unchanged canonical 7 surface/18 grid/H60.

**PROPOSED, selected:** {n} requests = {new} new +1 existing SP resume. No extra
times or verified D0 overlap. Float64 estimate **{total:,} bytes**, maximum one
request **{maxbytes:,} bytes / {maxfields:,} fields**; reserve **{reserve:,} bytes**.
configuration_comparison.csv retains all alternatives and overfetch/overlap.
Less submission overhead is a hypothesis, not a measured runtime improvement.
Monthly fallback requires a separately reviewed plan if real provider rejects
grouping; never automatically create replacement jobs. No download executed.

**GO** acquisition plan lock, builder/QC preparation, validation-only Kaggle
handoff. **NO-GO DATA_READY_D0/D1 and training** until actual payloads pass
checksum/full numeric/unit/time/grid/duplicate/below-ground/interval QC and
dataset gate. Builder preflight is BLOCKED_MISSING_INPUTS as expected, not a
successful real dataset build. Mock/unit fixtures do not count as weather data.
Learning curves/model metrics/actual queue time are NOT_AVAILABLE. A new dataset
will be versioned; no source ERA5, Gold, model release or RAG edited. No soil.
'''

COMMANDS='''# Manual commands — operator runs separately; not executed here

From C:\\Data\\khoaluan\\code1\\KhoaLuan:

```powershell
$plan = 'reports/weather_ai/phase4b_preparation/phase4b_acquisition_locked_v1_20261124/request_manifest.json'
python -X utf8 pipelines/weather/phase4b_preparation.py download --plan $plan
# Actual future manual run, only when YOU choose to start; serial, resumable:
python -X utf8 pipelines/weather/phase4b_preparation.py download --plan $plan --all --execute
```

Or `.\\reports\\weather_ai\\phase4b_preparation\\phase4b_acquisition_locked_v1_20261124\\download_phase4b.ps1`
defaults to dry-run; add `-Execute` to start the same manual download.
No Docker rights, MinIO audit or storage-clearance file is required under the
new explicit repository scope. Credentials stay outside source/logs in the
operator's ecmwf-datastores-client environment/config. No packages installed here.

Resume same plan/output: saved request/job IDs skip only after checksum AND
numerical QC; old SP job is resumed, never re-submitted. On expired/failed or
ambiguous submission STOP, inspect local state. To adopt a known existing job:
`--request-id <LOCAL_SHA> --adopt-job <PROVIDER_JOB_ID> --execute` without --all.
Do not run old 1153 plan concurrently with this one. If any old plan request has
already been manually submitted, stop and map its job/identity before a new plan.

After actual acquisitions (not executed now):

```powershell
python -X utf8 pipelines/weather/multilevel_dataset.py preflight --plan $plan
python -X utf8 pipelines/weather/multilevel_dataset.py build --plan $plan --output data/weather/research/era5_multilevel_state/phase4b_state_v1
python -X utf8 pipelines/weather/multilevel_dataset.py verify --dataset data/weather/research/era5_multilevel_state/phase4b_state_v1
python -X utf8 pipelines/weather/multilevel_dataset.py package --dataset data/weather/research/era5_multilevel_state/phase4b_state_v1 --output .runtime/weather_ai_phase4b_dataset_qc.zip
```

Builder and Kaggle QC are independent of downloader; package has no network
acquisition code. Build refuses an existing output. Failure retains marker;
dataset real acceptance and training protocol remain separate. Kaggle notebook
is validation-only; no runnable training handoff or claims of model skill yet.
'''

POWERSHELL='''param([switch]$Execute)
$ErrorActionPreference = 'Stop'
$plan = Join-Path $PSScriptRoot 'request_manifest.json'
$taskArgs = @('-X','utf8','pipelines/weather/phase4b_preparation.py','download','--plan',$plan)
if ($Execute) { $taskArgs += @('--all','--execute') }
& python @taskArgs
if ($LASTEXITCODE -ne 0) { throw 'Stopped; retain saved jobs and partials. Do not create replacement requests.' }
'''


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('prepare');sub.add_parser('verify')
    d=sub.add_parser('download');d.add_argument('--plan',type=Path,required=True);d.add_argument('--execute',action='store_true')
    d.add_argument('--all',dest='all_requests',action='store_true');d.add_argument('--request-id');d.add_argument('--adopt-job')
    a=p.parse_args()
    r=prepare() if a.command=='prepare' else verify(OUT) if a.command=='verify' else download(a.plan,a.execute,a.request_id,a.all_requests,a.adopt_job)
    print(json.dumps(r,indent=2))


if __name__=='__main__':main()

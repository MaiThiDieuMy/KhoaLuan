"""Phase7 cached-only20-stream transport, preparation and Kaggle orchestration.

Local preparation performs identity/mask QC and software tests, never weather
loss evaluation. Stage/run are delegated to the existing Kaggle-only core.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

import numpy as np
from training.weather_ai_surface import final_benchmark as b

ROLES=('diagnostic_2024','historical_exploratory_2025_2026')
ID='phase7_full20_v1_20261124'


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as stream:json.dump(value,stream,indent=2,allow_nan=False)


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def native_plans(root):
    """Bind original accepted caches, not manufactured acceptance receipts."""
    root=Path(root).resolve();plans={}
    surface=root/'reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124'
    ref_run=root/'reports/weather_ai/phase5c/phase5c_transfer_v1_20261123_run01'
    cfg=read(surface/'sources/config.json')
    if cfg['targets']!=list(b.f.TARGETS) or cfg['lead_hours']!=list(b.f.LEADS) or cfg['feature_contract']['latitude']!=list(b.f.LATITUDE) or cfg['feature_contract']['longitude']!=list(b.f.LONGITUDE):
        raise ValueError('Surface grid/target/lead contract differs')
    def desc(path,*,member=None,format=None):
        path=Path(path);result=dict(path=path.relative_to(root).as_posix(),sha256=b.sha(path))
        if member:result['manifest_member']=member
        if format:result['format']=format
        return result
    for role,split in zip(ROLES,('validation','test')):
        plan=read(root/f'reports/weather_ai/phase7/partial_existing_v1_20261124/native_sources_{role}.json')
        plan['status']='FULL20_ACCEPTED_NATIVE_CACHES_PENDING_KAGGLE_NORMALIZATION'
        authority=dict(reference=desc(ref_run/f'predictions/{role}/reference.npy',member=f'predictions/{role}/reference.npy'),
            origins=desc(ref_run/f'predictions/{role}/origin_hour.npy',member=f'predictions/{role}/origin_hour.npy',format='npy'),
            upstream_manifest=desc(ref_run/'experiment_manifest.json'),upstream_import_receipt=desc(ref_run/'import_receipt.json'))
        plan['canonical_authority']=authority
        for arm in cfg['candidates']:
            name=arm['trial_id'];pred=f'predictions/{split}/{name}_mean.npy';orig=f'predictions/{split}/origin_hours.npy'
            plan['streams'].append(dict(model='Surface_'+name,model_version=cfg['experiment_id']+'/'+name+'_mean',kind='AI',
                prediction=desc(surface/pred,member=pred),reference=authority['reference'],
                origins=desc(surface/orig,member=orig,format='npy'),
                upstream_manifest=desc(surface/'experiment_manifest.json'),upstream_import_receipt=desc(surface/'import_receipt.json'),
                external_reference=True,native_split=split,reference_manifest=authority['upstream_manifest'],reference_import_receipt=authority['upstream_import_receipt'],
                surface_cohort_bindings=desc(surface/'evaluation/cohort_bindings.csv',member='evaluation/cohort_bindings.csv'),
                source_claim='Frozen three-seed controlled surface mean; reference authority is separately accepted Phase5C, not a member of surface ZIP'))
        if b.source_plan_preflight(root,plan)['missing']:raise ValueError('Missing/incompatible source in full20 plan')
        plans[role]=plan
    return plans


def notebook(path,pin,archive_name):
    cells=[]
    def cell(kind,text):
        item=dict(cell_type=kind,metadata={},source=text.splitlines(keepends=True))
        if kind=='code':item.update(execution_count=None,outputs=[])
        cells.append(item)
    cell('markdown','# Phase7 — full20-stream POINT benchmark\nCached forecasts only: no training, retuning or model replay. Two separate exposed retrospective roles,351/531origins00Z;60leads,7targets,18grids. Nominal unadjusted CIs. No operational approval or all-seven probability claim.\n')
    cell('code',f'''from pathlib import Path
import json,hashlib,zipfile,os,sys,importlib.util,subprocess
INPUT = None  # attached ZIP OR automatically extracted Dataset; keep None normally
INSTALL_DEPENDENCIES = True
WORK = Path('/kaggle/working/{ID}')
NATIVE = WORK/'native'
RUNTIME = Path('/kaggle/working/{ID}_runtime')
PIN = '{pin}'
if INPUT is None:
    choices=list(Path('/kaggle/input').rglob('{archive_name}'))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('phase7_input_manifest.json') if hashlib.sha256(p.read_bytes()).hexdigest()==PIN]
    if len(choices)!=1:raise RuntimeError('Attach exactly one matching Phase7 input or set INPUT: '+str(choices))
    INPUT=choices[0]
INPUT=Path(INPUT);z=None
try:
    if INPUT.is_dir():
        base=INPUT.resolve();names=[p.relative_to(base).as_posix() for p in base.rglob('*') if p.is_file()]
        assert all(not (base/n).is_symlink() and (base/n).resolve().is_relative_to(base) for n in names)
        def input_bytes(n):return (base/n).read_bytes()
    else:
        z=zipfile.ZipFile(INPUT);names=z.namelist()
        def input_bytes(n):return z.read(n)
    raw=input_bytes('phase7_input_manifest.json')
    assert hashlib.sha256(raw).hexdigest()==PIN,'Notebook/input mismatch'
    manifest=json.loads(raw)
    assert len(names)==len(set(names)) and set(names)==set(manifest['files'])|{{'phase7_input_manifest.json'}}
    assert sum(v['bytes'] for v in manifest['files'].values())<8*1024**3
    for name in names:
        dest=(NATIVE/name).resolve()
        assert dest.is_relative_to(NATIVE.resolve()) and not dest.is_symlink()
        if dest.exists():
            content=dest.read_bytes()
        else:
            content=input_bytes(name)
            dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content)
        if name=='phase7_input_manifest.json':assert hashlib.sha256(content).hexdigest()==PIN
        else:assert hashlib.sha256(content).hexdigest()==manifest['files'][name]['sha256'],name
finally:
    if z is not None:z.close()
print('Verified input:',INPUT)
spec=importlib.util.spec_from_file_location('phase7_bootstrap',NATIVE/'bootstrap/pipeline.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
os.environ['PIP_NO_CACHE_DIR']='1';os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
PYTHON=bootstrap.prepare_runtime((NATIVE/'requirements_kaggle.txt').read_text(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
print('Isolated runtime:',PYTHON)
''')
    cell('code','''def worker(stage,role=None):
    args=[stage,'--root',str(NATIVE),'--work',str(WORK)]
    if role:args+=['--role',role]
    program="import sys,runpy;sys.path.insert(0,"+repr(str(NATIVE))+");sys.argv=['phase7_cached']+"+repr(args)+";runpy.run_module('training.weather_ai_surface.benchmark_handoff',run_name='__main__')"
    log=WORK/('worker_'+stage+('_'+role if role else '')+'.log')
    with log.open('a',encoding='utf-8') as stream:
        process=subprocess.Popen([str(PYTHON),'-I','-c',program],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout:print(line,end='');stream.write(line);stream.flush()
        rc=process.wait()
    if rc:raise RuntimeError('Phase7 '+stage+' failed; retain logs/artifacts. No completed benchmark claimed.')
worker('preflight')
''')
    for stage,role,title in [('normalize',None,'Exact00Z normalization — no forecast inference'),
            ('evaluate',ROLES[0],'Diagnostic2024 only'),('evaluate',ROLES[1],'Historical2025–26 exploratory only'),
            ('package',None,'Export both normalized inputs and both point results')]:
        cell('markdown','## '+title+'\n')
        cell('code',f"worker({stage!r}"+(f",{role!r}" if role else '')+")\n")
    cell('markdown','Download the four ZIPs and four checksum JSONs printed by package. Import each normalized input against its LOCAL pinned native plan first, then its point result. Do not combine cohorts or rank probabilityOOF2020–23 with these point2024–26 cases.\n')
    doc=dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(name='python3',display_name='Python3',language='python')),cells=cells)
    for c in cells:
        if c['cell_type']=='code':compile(''.join(c['source']),'phase7_notebook','exec')
    write(path,doc)


def verify_members(root,manifest):
    root=Path(root)
    for name,record in manifest['files'].items():
        path=root/name
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size!=record['bytes'] or b.sha(path)!=record['sha256']:
            raise ValueError('Changed phase7 input member: '+name)


def prepare(root,out,archive,notebook_path):
    """Read-only source QC + software tests, actual immutable ZIP. No scoring."""
    import pandas as pd
    root=Path(root).resolve();out=Path(out).resolve();archive=Path(archive).resolve();notebook_path=Path(notebook_path).resolve()
    if out.exists() or archive.exists() or notebook_path.exists():raise FileExistsError('New immutable handoff paths required')
    out.mkdir(parents=True);(out/'RUN_INCOMPLETE').write_text('Handoff not sealed\n')
    guards=['configs/weather_model_release.json','configs/weather_candidate_release.json','configs/weather_ai_phase4a1.json','backend/app/main.py']
    before={n:b.sha(root/n) for n in guards}
    try:
        plans=native_plans(root);members={};qc=[];role_rows=[]
        def add(name,path):
            path=Path(path);record=dict(sha256=b.sha(path),bytes=path.stat().st_size)
            if name in members and members[name][1]!=record:raise ValueError('Input path collision')
            members[name]=(path,record)
        for role,plan in plans.items():
            plan_path=out/f'native_sources_{role}.json';write(plan_path,plan)
            add(f'plans/{role}.json',plan_path)
            for record in [plan['canonical_reference'],plan['canonical_origins'],*plan['canonical_authority'].values()]:add(record['path'],root/record['path'])
            h=b.native_hours(root/plan['canonical_origins']['path'],plan['canonical_origins']);b.role_axis(h,role)
            y=np.load(root/plan['canonical_reference']['path'],mmap_mode='r',allow_pickle=False);points={}
            try:
                for stream in plan['streams']:
                    for field in ['prediction','reference','origins',*b.upstream_proof_fields(stream)]:
                        record=stream[field];add(record['path'],root/record['path'])
                    ph=b.native_hours(root/stream['origins']['path'],stream['origins'])
                    p=np.load(root/stream['prediction']['path'],mmap_mode='r',allow_pickle=False)
                    r=np.load(root/stream['reference']['path'],mmap_mode='r',allow_pickle=False)
                    try:
                        hh,pp,rr=b.normalize_native(ph,p,r,h,y)
                        points[stream['model']]=b.align_points(hh,pp,rr,h,y)
                    finally:p._mmap.close();r._mmap.close()
                common,masks=b.common_support(y,points,required_models=b.required_model_names())
                identity=b.identity_hash(h,common)
                np.save(out/(role+'_common_mask.npy'),common,allow_pickle=False)
                for name,valid in masks.items():
                    qc.append(dict(role=role,model=name,universe_origins=len(h),native_origins_with_cases=int(valid.any(axis=(1,2,3)).sum()),
                        universe_target_values=valid.size,native_valid=int(valid.sum()),native_missing=int((~valid).sum()),
                        common_valid=int(common.sum()),common_cohort_sha256=identity,reference_exact=True,status='VERIFIED_IDENTITY_MASK_QC_NOT_FORECAST_SCORE'))
                missing=int((~masks['MOS_V14']).sum())
                role_rows.append(dict(role=role,universe_origins=len(h),origins_with_common_cases=int(common.any(axis=(1,2,3)).sum()),common_cases=int(common.sum()),
                    MOS_missing=missing,common_cohort_sha256=identity))
            finally:y._mmap.close()
            print(role+':20streams exact QC PASS; MOS missing '+str(missing),flush=True)
        if sum(r['MOS_missing'] for r in role_rows)!=84112:raise ValueError('MOS missing count changed from accepted replay')
        pd.DataFrame(qc).to_csv(out/'source_identity_qc.csv',index=False)
        pd.DataFrame(role_rows).to_csv(out/'processing_metrics.csv',index=False)
        requirements=(root/'kaggle/weather_ai/phase2/requirements_kaggle.txt').read_bytes()
        (out/'requirements_kaggle.txt').write_bytes(requirements);add('requirements_kaggle.txt',out/'requirements_kaggle.txt')
        files=['training/weather_ai_surface/final_benchmark.py','training/weather_ai_surface/benchmark_handoff.py','pipelines/weather/surface_forecast.py','pipelines/weather/surface_artifacts.py']
        for name in files:add(name,root/name)
        add('bootstrap/pipeline.py',root/'kaggle/weather_ai/phase2/pipeline.py')
        cfg=dict(id=ID,status='PREPARED_FOR_KAGGLE_PENDING_MEASURED_PREFLIGHT',roles={role:dict(plan=f'plans/{role}.json',sha256=b.sha(out/f'native_sources_{role}.json')) for role in ROLES},
            required_models=b.required_model_names(),comparisons=b.locked_comparisons(),unit_contract=b.unit_contract(),
            policy='ALL20_COMMON_INTERSECTION_PRIMARY; per-pair/native support counts retained',horizon_steps=[1,4,12,28,60],
            bootstrap=dict(days=[30,60],replicates=2000,seed=20261124,adjustment='NONE; nominal exploratory'),
            threads=4,session_hours=6,model_fit=False,model_inference=False,full_phase7_complete=False,operational=False)
        write(out/'config.json',cfg);add('handoff_config.json',out/'config.json')
        manifest=dict(status='CACHED20_NATIVE_INPUT_NOT_BENCHMARK_RESULTS',id=ID,files={n:r for n,(_,r) in members.items()},
            all_original_receipts_unchanged=True,model_fit=False,model_inference=False,full_phase7_complete=False)
        write(out/'phase7_input_manifest.json',manifest);pin=b.sha(out/'phase7_input_manifest.json')
        notebook_path.parent.mkdir(parents=True,exist_ok=True);notebook(notebook_path,pin,archive.name)
        # One run of relevant current tests, including the existing synthetic full
        # core/normalizer/importer roundtrip. Never run real local evaluator.
        command=[sys.executable,'-X','utf8','-m','pytest','-q','tests/test_surface_final_benchmark.py','tests/test_surface_benchmark_handoff.py']
        test=subprocess.run(command,cwd=root,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        (out/'test_log.txt').write_text(test.stdout,encoding='utf-8')
        if test.returncode:raise RuntimeError('Existing/bridge/handoff software tests failed; see test_log.txt')
        archive.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
            for name,(path,record) in members.items():
                if b.sha(path)!=record['sha256']:raise ValueError('Input changed during packaging: '+name)
                z.write(path,name)
            z.write(out/'phase7_input_manifest.json','phase7_input_manifest.json')
        with zipfile.ZipFile(archive) as z:
            if set(z.namelist())!=set(members)|{'phase7_input_manifest.json'}:raise ValueError('Packaged members differ')
            for name,(_,record) in members.items():
                h=b.hashlib.sha256()
                with z.open(name) as stream:
                    for block in iter(lambda:stream.read(2**20),b''):h.update(block)
                if h.hexdigest()!=record['sha256']:raise ValueError('Packaged bytes differ: '+name)
        handoff=dict(status='PREPARED_FOR_KAGGLE',archive=str(archive),bytes=archive.stat().st_size,sha256=b.sha(archive),
            input_manifest_sha256=pin,notebook=str(notebook_path),notebook_sha256=b.sha(notebook_path),
            source_streams_per_role=20,actual_Kaggle_preflight=False,scientific_benchmark_executed=False,model_fit=False,model_inference=False)
        write(out/'handoff_manifest.json',handoff)
        write(archive.with_suffix('.checksum.json'),handoff)
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),numpy=np.__version__,pandas=pd.__version__,
            utc=datetime.now(timezone.utc).isoformat(),seed=None,seed_reason='Deterministic cached identity QC; scientific bootstrap seed locked in config',test_command=command))
        after={n:b.sha(root/n) for n in guards}
        if before!=after:raise ValueError('Production/pilot changed')
        write(out/'production_guard.json',dict(status='PASS',before=before,after=after))
        # Data-only preparation figure; no invented model loss or learning curve.
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        (out/'figures').mkdir();fig,axes=plt.subplots(1,2,figsize=(14,8),layout='constrained')
        data=pd.DataFrame(qc)
        for ax,role in zip(axes,ROLES):
            a=data[data.role==role];pos=np.arange(len(a))
            ax.barh(pos-.18,a.native_valid,.35,label='Native finite');ax.barh(pos+.18,a.common_valid,.35,label='All20 common')
            ax.set(yticks=pos,yticklabels=a.model,xlabel='Correlated target-values (count)',title=role)
            ax.tick_params(axis='y',labelsize=7);ax.legend(fontsize=8)
        fig.suptitle('Phase7 full20 preparation | ERA5 surface6h v1 | all60leads/7targets/18grid\nData identity/coverage QC only; model loss NOT_AVAILABLE',fontsize=10)
        fig.savefig(out/'figures/source_coverage.png',dpi=300);plt.close(fig)
        pd.DataFrame([dict(figure='figures/source_coverage.png',source='source_identity_qc.csv',source_sha256=b.sha(out/'source_identity_qc.csv'),DPI=300,
            caption='Real cached finite/common coverage, separate exposed roles; not forecast skill or independent sample counts. Model loss NOT_AVAILABLE.')]).to_csv(out/'figure_index.csv',index=False)
        pd.DataFrame([dict(metric='native_valid',formula='sum(isfinite(cached forecast))',unit='target-values',direction='coverage only'),
            dict(metric='common_valid',formula='sum(AND_all20 finite masks)',unit='target-values',direction='coverage only')]).to_csv(out/'metric_dictionary.csv',index=False)
        pd.DataFrame([dict(status='NOT_AVAILABLE',metric='MAE/RMSE/Bias/rain skill/CI',reason='Full actual-data evaluation runs on Kaggle only')]).to_csv(out/'model_comparison.csv',index=False)
        (out/'methods_report.md').write_text('Exact native source SHA/typed acceptance, accepted Phase5C float64 reference authority, exact00Z subset, all20 shared mask/native/pair coverage. Local identity/QC only, no error computation. Kaggle: paired30/60day calendar blocks,2000replicates, unadjusted nominal CI, seed20261124 stable-key; no selection, no model inference.\n',encoding='utf-8')
        (out/'results_report.md').write_text('VERIFIED:20streams per role pass source/reference/origin/grid/target/unit/lead and finite/missing identity QC. MOS missing28588+55524=84112 retained;351/531origins remain, including zero-support origins. Tests and archive checksum PASS. GO PREPARED_FOR_KAGGLE subject to measured post-install resource preflight. Forecast metrics NOT_AVAILABLE until Kaggle. NO-GO operational/fullPhase7 completion; exposed retrospective roles, no station/actualavailable_at confirmation, all-seven probability separate. No Aurora/multi-level experiment was run; no failure claim.\n',encoding='utf-8')
        (out/'roadmap.md').write_text('0–3B completed offline; MOS historical lineage limited.4A/4A.1 archived/no acquisition.4B surface-only completed offline.4C Aurora removed.5A–5C correction completed offline.6A–6C rain probabilities completed offline/weak;6DNO-GO. Seven-target probabilities incomplete.7current full20 point handoff prepared, not evaluated.8ops/MLOps pending; Agro-RAG/Decision Engine final evaluation pending. No production/soil changes.\n',encoding='utf-8')
        (out/'manual_commands.md').write_text(manual_commands(out,root,archive,notebook_path),encoding='utf-8')
        for name in [*files,'tests/test_surface_final_benchmark.py','tests/test_surface_benchmark_handoff.py']:
            dst=out/'sources'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,dst)
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',files={p.relative_to(out).as_posix():b.sha(p) for p in out.rglob('*') if p.is_file()},
            scientific_benchmark_executed=False,operational=False))
        return handoff
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_OR_INCOMPLETE_HANDOFF',type=type(exc).__name__))
        raise


def manual_commands(out,root,archive,notebook_path):
    text=f'''# Phase7 full20 point benchmark — next executable actions

1. Upload privately `{archive}` as a Kaggle Dataset. Auto-extracted directory is supported; no rezip needed.
2. Import `{notebook_path}`, attach that Dataset, CPU/Internet; keep INPUT=None. Run All.
3. Measured post-install preflight must pass. No GPU/models are required; no training/replay/selection.
4. Download four exported ZIPs and their four `.checksum.json` files: normalized input and result for each role. Do not substitute the native input ZIP for a normalized input.
5. Run the existing trusted importers below. Defaults are dry-run. Append `--execute-import --destination ...` to the SAME command for official immutable import. Do not type flags as a separate PowerShell command.

'''
    for role in ROLES:
        plan=(out/f'native_sources_{role}.json').relative_to(root).as_posix();pin=b.sha(out/f'native_sources_{role}.json')
        dest=f'reports/weather_ai/final_benchmark_inputs/{ID}_{role}'
        text+=f'''## {role} — keep this role separate

```powershell
python -X utf8 -m pipelines.weather.surface_artifacts import-final-input --archive "$env:USERPROFILE\\Downloads\\{ID}_{role}_normalized.zip" --checksum "$env:USERPROFILE\\Downloads\\{ID}_{role}_normalized.checksum.json" --native-root . --native-plan "{plan}" --native-plan-sha256 {pin}
# After dry-run PASS, rerun that complete command with:
# --execute-import --destination {dest}
python -X utf8 -m pipelines.weather.surface_artifacts import-final-point --archive "$env:USERPROFILE\\Downloads\\{ID}_{role}_results.zip" --checksum "$env:USERPROFILE\\Downloads\\{ID}_{role}_results.checksum.json" --trusted-input-dir "{dest}"
# After result dry-run PASS, rerun that complete command with:
# --execute-import --destination reports/weather_ai/final_point_runs/{ID}_{role}
```

'''
    return text+'GO cached-only Kaggle execution after actual resource gate; NO-GO operational approval or fullPhase7 completion before real result acceptance/scientific review/probability integration.\n'


def export(folder,target,manifest_name):
    from pipelines.weather import surface_artifacts as a
    folder=Path(folder);target=Path(target)
    if target.exists():
        side=read(target.with_suffix('.checksum.json'))
        if side['sha256']!=b.sha(target):raise ValueError('Existing export changed')
        return side
    manifest=read(folder/manifest_name)
    names=set(manifest['files'])|{manifest_name}
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
        for name in sorted(names):z.write(folder/name,name)
    a.preflight_archive(target,manifest_name=manifest_name)
    result=dict(path=str(target),bytes=target.stat().st_size,sha256=b.sha(target))
    write(target.with_suffix('.checksum.json'),result);return result


def sealed(folder,manifest_name):
    folder=Path(folder);path=folder/manifest_name
    if not path.exists():return False
    if (folder/'RUN_INCOMPLETE').exists() or (folder/'failed_run.json').exists():raise ValueError('Incomplete stage retained; no completion claim')
    for name,h in read(path)['files'].items():
        if b.sha(folder/name)!=h:raise ValueError('Committed stage checksum mismatch')
    return True


def worker(stage,root,work,role=None):
    b.require_kaggle();root=Path(root).resolve();work=Path(work).resolve()
    if work==root or not root.is_relative_to(work):raise ValueError('Expected separate native/normalized/results siblings under workspace')
    cfg=read(root/'handoff_config.json');manifest=read(root/'phase7_input_manifest.json')
    verify_members(root,manifest)
    if cfg['id']!=ID or cfg['required_models']!=b.required_model_names() or cfg['comparisons']!=b.locked_comparisons():raise ValueError('Locked handoff differs')
    for r in ROLES:
        path=root/cfg['roles'][r]['plan']
        if b.sha(path)!=cfg['roles'][r]['sha256'] or b.source_plan_preflight(root,read(path))['missing']:raise ValueError('Native plan not ready')
    receipts=work/'stage_receipts';receipts.mkdir(exist_ok=True)
    if stage=='preflight':
        import psutil
        budgets={}
        for r in ROLES:
            p=read(root/cfg['roles'][r]['plan']);h=b.native_hours(root/p['canonical_origins']['path'],p['canonical_origins'])
            budgets[r]=b.resource_budget(h,20,len(cfg['comparisons']))
        normalized_bytes=sum((351 if r==ROLES[0] else 531)*7560*12*20 for r in ROLES)
        required=2*sum(v['estimated_output_bytes'] for v in budgets.values())+2*normalized_bytes+2*1024**3
        measured=dict(available_ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage(work).free)
        record=dict(status='GO_POST_INSTALL_FULL20' if measured['available_ram']>=8*1024**3 and measured['free_disk']>=required else 'NO_GO_RESOURCES',
            measured=measured,required_free_disk=required,budgets=budgets,normalized_export_reserve=2*normalized_bytes,
            scope_reduction=False,actual_peak=None,utc=datetime.now(timezone.utc).isoformat())
        print(json.dumps(record,indent=2),flush=True)
        name=receipts/('preflight_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json');write(name,record)
        if record['status']!='GO_POST_INSTALL_FULL20':raise RuntimeError('Insufficient full-scope resources; retain artifacts, no scope reduction')
        return record
    if stage=='normalize':
        for r in ROLES:
            dest=work/'normalized'/r;dest.parent.mkdir(exist_ok=True)
            if sealed(dest,'normalized_input_manifest.json'):
                if read(dest/'normalized_input_manifest.json')['source_plan_sha256']!=cfg['roles'][r]['sha256']:raise ValueError('Existing normalized plan differs')
                print('Committed normalization verified; skipping '+r,flush=True);continue
            b.stage_sources(root,root/cfg['roles'][r]['plan'],dest,expected_plan_sha256=cfg['roles'][r]['sha256'])
        return dict(status='BOTH_ROLES_NORMALIZED_NO_MODEL_GENERATION')
    if stage=='evaluate':
        if role not in ROLES:raise ValueError('Explicit separate evaluation role required')
        native=work/'normalized'/role;dest=work/'results'/role;dest.parent.mkdir(exist_ok=True)
        if not sealed(native,'normalized_input_manifest.json'):raise ValueError('Normalization must finish first')
        if sealed(dest,'experiment_manifest.json'):
            if read(dest/'experiment_manifest.json')['config_sha256']!=b.sha(native/'benchmark_config.json'):raise ValueError('Existing evaluated config differs')
            print('Committed result verified; skipping '+role,flush=True);return dict(status='COMMITTED_RESULT_SKIPPED',role=role)
        return b.run(native,dest,expected_config_sha256=b.sha(native/'benchmark_config.json'))
    if stage=='package':
        result=[]
        for r in ROLES:
            for kind,folder,manifest_name in [('normalized',work/'normalized'/r,'normalized_input_manifest.json'),('results',work/'results'/r,'experiment_manifest.json')]:
                if not sealed(folder,manifest_name):raise ValueError('Cannot export incomplete '+r+'/'+kind)
                result.append(export(folder,work.parent/f'{ID}_{r}_{kind}.zip',manifest_name))
        write(receipts/('package_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json'),dict(status='POINT20_BOTH_ROLES_EXPORTED_PENDING_TRUSTED_IMPORT',exports=result,full_phase7_complete=False,operational=False))
        return result
    raise ValueError('Unknown cached benchmark stage')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('stage',choices=['prepare','preflight','normalize','evaluate','package'])
    parser.add_argument('--root',type=Path,default=Path.cwd());parser.add_argument('--work',type=Path);parser.add_argument('--role',choices=ROLES)
    parser.add_argument('--output',type=Path);parser.add_argument('--archive',type=Path);parser.add_argument('--notebook',type=Path)
    args=parser.parse_args()
    result=prepare(args.root,args.output,args.archive,args.notebook) if args.stage=='prepare' else worker(args.stage,args.root,args.work,args.role)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

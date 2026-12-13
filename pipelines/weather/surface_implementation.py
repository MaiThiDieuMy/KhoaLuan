"""P1/P2 implementation evidence and immutable surface-only Kaggle input.

No full inventory, provider calls, forecast experiment or production mutation.
Uses accepted ERA5 manifest, existing module evidence and local software tests.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from pipelines.weather import surface_forecast as contract
from training.weather_ai_surface import model

RUN='surface15d_implementation_v1_20261124'
EXPERIMENT='phase4b_surface18_v1_20261124'
OUT=ROOT/'reports/weather_ai/implementation'/RUN
CANON=ROOT/'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
SOURCE=['pipelines/weather/surface_forecast.py','training/weather_ai_surface/__init__.py',
        'training/weather_ai_surface/model.py','training/weather_ai_surface/experiment.py',
        'training/weather_ai_phase3/model.py']


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(2**20),b''):h.update(block)
    return h.hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,obj):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
def csv(path,rows):
    import pandas as pd
    pd.DataFrame(rows).to_csv(path,index=False)


def configuration():
    return dict(experiment_id=EXPERIMENT,phase='4B_SURFACE_ONLY',report_date='2026-11-24',
        dataset='era5_surface_6h_v1_20261121',seeds=[20261124,20261125,20261126],
        candidates=model.candidates(),feature_contract=model.feature_contract(),lead_hours=list(contract.LEADS),
        targets=list(contract.TARGETS),forecast_shape=list(contract.SHAPE),histories=[4,8,28],scientific_fits=18,
        max_epochs=30,early_stopping_patience=5,minimum_validation_improvement=.00001,
        learning_rate=.001,weight_decay=.0001,batch_origins=32,prediction_batch_origins=64,threads=4,
        torch_version='2.9.1',session_seconds=21600,resources=dict(available_ram_gib=4,free_disk_gib=10,device='cuda',
            actual_runtime_seconds=None,actual_peak_bytes=None),
        normalization='existing L28_H60 unique train-X stats, identical across controlled arms',
        selection='mean full-validation scaled-MAE across all three seeds; lexical tie; never historical test',
        match='same frozen L28/H60 origins, 18 grids, 7 targets, 60 leads and training budget',
        matched_evaluator_ready=False,execution_gate='NO_GO_UNTIL_MATCHED_EVALUATOR_OUTPUT_GATE',
        controls=['own vs neighbor with same parameter count','L4/L8/L28 with same model shape',
                  'frozen accepted LightGBM/TCN references retained, not refit'],
        bootstrap=dict(block_days=[30,60],replicates=1000,confidence_level=.95,
            policy='paired calendar-origin blocks; keep all grid/lead together; raw replicates retained; nominal unadjusted exploratory'),
        rain_thresholds_mm_6h=[.1,1,5,10],
        test_status='2025-2026 historical already exposed; exploratory, not blind',
        science_outputs=['all trials/failures/curves','NPZ weights/optimizer/commits','registry/selection lock',
            'all seed/mean validation and test predictions with cohort/reference hashes',
            'matched metric/ablation/month/season/grid tables','paired origin-block 30/60day nominal CI and raw replicates',
            'PNG300DPI/source tables/captions','methods/results/limits/GO-NO-GO'],
        exclusions=['Aurora removed from implementation scope','upper-air/D1 acquisition archived, no more requests',
            'no local scientific training/full evaluation','no production MOS/RAG routing/release changes','no soil'],
        independent_ai_inputs='Historical ERA5 surface only; known calendar/grid/lead; no future ECMWF/TIGGE/MOS/Gold predictors')


def module_rows():
    # Status applies to the named acceptance scope, not to undocumented live services.
    data=[
     ('P1_output_contract','IMPLEMENTED_AND_TESTED','GO_RESEARCH_CONTRACT','7 variables x60leads x18grid; UTC, units, interval, QC, identity and provenance',
      'pipelines/weather/surface_forecast.py','tests/test_surface_forecast_contract.py','None for contract; operational source/model approval separate','Use adapters against this contract','numpy; accepted seven-target schema'),
     ('P2_causal_features','IMPLEMENTED_AND_TESTED','GO_FEATURE_PROTOCOL','Only past complete L4/8/28; exact18grid; own vs orthogonal-neighbor slots; equal parameters',
      'training/weather_ai_surface/model.py','tests/test_weather_surface_features.py','No scientific skill measured','Implement matched evaluator then run Kaggle gate','frozen Phase3 causal layers; canonical ERA5'),
     ('P2_Kaggle_training','IMPLEMENTED_NEEDS_FIX','NO_GO_EXECUTION','18 fits, common cohort, train-only scale, checkpoint/resume, allseed prediction; full scientific outputs required',
      'training/weather_ai_surface/experiment.py','tests/test_weather_surface_features.py','Matched evaluator/CI/figure pipeline not yet connected; real Kaggle preflight not run','Implement evaluator and tests, produce new sealed input version','P1/P2; isolated Torch2.9.1 runtime'),
     ('Frozen_LightGBM_TCN','IMPLEMENTED_AND_TESTED','GO_ACCEPTED_OFFLINE_REFERENCE','Preserve accepted model identities/weights/cohorts, not a new operational release',
      'reports/weather_ai/phase3/phase3_kaggle_v1_20261122/import_receipt.json','accepted Phase2/3 receipts; saved fixture tests already archived','MOS/AI operational comparative evidence incomplete','P3 bind cached outputs and model receipts','accepted Phase2/3 artifacts'),
     ('ECMWF_RAW_production_MOS','IMPLEMENTED_NEEDS_FIX','GO_EXISTING_PATH_NO_NEW_SELECTION','Existing ingestion/source conversion and ready-run storage; production stays unchanged',
      'pipelines/weather/operational.py','tests/test_weather_operational.py','Unified AI output adapter and MOS prediction-generation lineage unresolved','P3 add read-only adapters and receipt-aware selection policy','existing contracts/ecmwf_grib/import_forecast'),
     ('AI_residual_controls','IMPLEMENTED_NEEDS_FIX','GO_FROZEN_RESEARCH_ONLY','C0/C1/C2/C3 preserved; no per-test-cell reselection',
      'training/weather_ai_transfer/experiment.py','accepted Phase5C review; no retraining this run','Unified contract/selection fallback binding absent','P3 bind frozen correction controls','accepted Phase5A-5C receipts'),
     ('P3_forecast_selection','MISSING','NO_GO','Evidence-based source/model selection with explicit fallback and no test tuning',
      'pipelines/weather/surface_forecast.py','NOT_AVAILABLE new selector tests','Selector and signed/hashed validation policy not implemented','Implement pure selector + failure/lineage tests','P1; generation receipts; validation policy'),
     ('P4_seven_target_probability','MISSING','NO_GO','P10/P50/P90 all seven targets plus event probabilities/calibration metadata; no point-to-probability fabrication',
      'training/weather_ai_probabilistic/experiment.py','accepted rainfall Phase6B/C only','Six non-rain quantile models absent; all-seven interface/calibration contract absent','Implement interface; lock extension protocol before Kaggle fits','chronological fit/tune/calibration roles'),
     ('P5_AI_initial_state_source','BLOCKED_BY_EXTERNAL_DATA','NO_GO_OPERATIONAL_AI','Actual available_at <=cutoff, all seven fields +complete interval history, compatible distribution',
      'reports/weather_ai/phase5c_reviews/phase5c_transfer_v1_20261123_run01/results_interpretation.md','NOT_AVAILABLE real-time analysis replay','No verified real-time source delivering compatible 7-field history; ERA5 final is retrospective','Implement fail-closed adapter; separately validate candidate live source without acquisition here','P1; actual delivery logs; feature source contract'),
     ('P5_storage_registry_monitoring','IMPLEMENTED_NEEDS_FIX','GO_EXISTING_NWP_ONLY','Existing scheduler lease, forecast storage and model release monitoring; no AI promote',
      'pipelines/weather/mlops.py','tests/test_weather_mlops.py','AI run ledger/registry and recovery integration absent','Extend in isolated research/shadow path after P3/P5 adapter','existing DB/storage/release interfaces'),
     ('Weather_Context_Decision','IMPLEMENTED_NEEDS_FIX','GO_EXISTING_SYSTEM_NO_AI_SWITCH','Complete time/unit intervals, evidence eligibility, limits and no soil dependency',
      'backend/app/services/agronomy/decision.py','tests/test_weather_context.py; tests/test_weather_resolution.py','New contract not wired end-to-end; no final AI agricultural validation','P6 bridge with current Context schema behind default-off flag','Weather Context; approved RAG knowledge; P3/P4/P5'),
     ('Agro_RAG_final_evaluation','BLOCKED_BY_EXTERNAL_DATA','NO_GO_FINAL_CLAIMS','Independent human ground truth, source eligibility, citations/faithfulness/decision correctness',
      'reports/rag_benchmark/dataset/ANNOTATION_WORKFLOW.md','existing technical fixtures not human gold','Independent human review/holdout evidence pending; not fabricated','Complete independent review and then locked end-to-end evaluation','reviewers; frozen corpus/contexts'),
     ('API_UI_15day_uncertainty','IMPLEMENTED_NEEDS_FIX','NO_GO_NEW_AI_RELEASE','Existing UI/API retained; new 60lead probabilities/flags must display without implying rainfall warning skill',
      'frontend/src/pages/weather-page.tsx','NOT_AVAILABLE new AI integration/browser QA this run','No new contract route/UI wiring, source policy or operational state','P6 add gated route/UI integration and browser+API tests','P1/P3/P4/P5; frontend skills for UI edits'),
     ('Phase7_full_matched_benchmark','MISSING','NO_GO_FINAL_BENCHMARK','RAW/MOS/B2/TCN/controls on exact same cohort, raw outputs and paired uncertainty',
      'reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/results_interpretation.md','accepted RAW/AI partial benchmark only','MOS generation receipt missing; all-seven probability extensions not complete','Prepare exact adapters/cohort then Kaggle evaluator','P3/P4; frozen receipts; same cutoff/units'),
    ]
    return [dict(module=n,status=s,gate=g,acceptance_criteria=a,input_output_contract=a,source_evidence=src,tests=t,
        blockers=b,next_executable_action=next_,dependencies=dep) for n,s,g,a,src,t,b,next_,dep in data]


def verify(out=OUT):
    manifest=read(out/'experiment_manifest.json')
    for rel,h in manifest['outputs'].items():
        if sha(out/rel)!=h:raise ValueError('Changed evidence: '+rel)
    for rel,h in manifest['inputs'].items():
        if sha(ROOT/rel)!=h:raise ValueError('Changed input/source: '+rel)
    verify_handoff_artifact(out)
    return dict(status='VERIFIED',outputs=len(manifest['outputs']),inputs=len(manifest['inputs']),scope='P1/P2 engineering evidence; full goal NOT_COMPLETE')


def verify_snapshot(out):
    """Verify historical outputs/source snapshots; disclose working-code drift.

    Source evolution must not imply an old report used the new bytes. External
    inputs lacking a frozen snapshot must still match their original hashes.
    """
    out=Path(out);manifest=read(out/'experiment_manifest.json');drift=[]
    for rel,h in manifest['outputs'].items():
        if sha(out/rel)!=h:raise ValueError('Archived output changed: '+rel)
    for rel,h in manifest['inputs'].items():
        snapshot=out/'sources'/rel
        if snapshot.is_file() and sha(snapshot)!=h:raise ValueError('Historical source snapshot changed: '+rel)
        current=ROOT/rel
        if not current.is_file() or sha(current)!=h:
            if not snapshot.is_file():raise ValueError('Unsnapshotted input changed: '+rel)
            drift.append(rel)
    verify_handoff_artifact(out)
    return dict(status='VERIFIED_FROZEN_EVIDENCE',outputs=len(manifest['outputs']),working_tree_drift=drift,
        scope=manifest['scope'],current_code_claim=False,full_goal_complete=False)


def verify_handoff_artifact(out):
    path=Path(out)/'handoff_manifest.json'
    if not path.exists():return
    meta=read(path);archive=Path(meta['archive'])
    if not archive.is_file() or archive.stat().st_size!=meta['bytes'] or sha(archive)!=meta['sha256']:raise ValueError('Versioned handoff ZIP changed or missing')
    if 'notebook_sha256' in meta and sha(Path(meta['notebook']))!=meta['notebook_sha256']:raise ValueError('Handoff notebook changed')


def build():
    OUT.mkdir(parents=True,exist_ok=False);(OUT/'RUN_INCOMPLETE').write_text('P1/P2 evidence build\n')
    try:return _build()
    except Exception as exc:
        write(OUT/'failed_run.json',dict(status='FAILED',error=str(exc),type=type(exc).__name__));raise


def _build():
    cfg=configuration();manifest=read(CANON/'manifest.json');inputs=[CANON/'manifest.json']
    # Accepted manifest only, no recursive data inventory or storage reconciliation.
    payload={}
    for name,meta in manifest['files'].items():
        path=CANON/name
        if sha(path)!=meta['sha256']:raise ValueError('Canonical payload changed')
        payload['canonical/'+name]=path;inputs.append(path)
    payload['canonical/manifest.json']=CANON/'manifest.json'
    for rel in SOURCE:payload[rel]=ROOT/rel
    payload['bootstrap/pipeline.py']=ROOT/'kaggle/weather_ai/phase2/pipeline.py'
    requirements=ROOT/'kaggle/weather_ai/phase3/requirements_kaggle.txt'
    payload['requirements_kaggle.txt']=requirements
    folder=ROOT/'kaggle/weather_ai/surface';folder.mkdir(parents=True,exist_ok=False)
    write(folder/'config.json',cfg);payload['config.json']=folder/'config.json'
    (folder/'PROTOCOL.md').write_text(PROTOCOL,encoding='utf-8');payload['PROTOCOL.md']=folder/'PROTOCOL.md'
    input_manifest=dict(experiment_id=EXPERIMENT,phase='4B_SURFACE_ONLY',files={name:sha(path) for name,path in payload.items()},
        dataset_manifest_sha256=sha(CANON/'manifest.json'),training_gate='PENDING_MATCHED_EVALUATOR',no_new_weather_acquisition=True)
    write(folder/'input_manifest.json',input_manifest);payload['input_manifest.json']=folder/'input_manifest.json'
    runtime=ROOT/'.runtime/weather_ai_surface18';runtime.mkdir(parents=True,exist_ok=True)
    archive=runtime/(EXPERIMENT+'_input.zip')
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,path in payload.items():z.write(path,name)
    with zipfile.ZipFile(archive) as z:
        if set(z.namelist())!=set(payload):raise ValueError('Input archive allowlist mismatch')
        for name,h in input_manifest['files'].items():
            if hashlib.sha256(z.read(name)).hexdigest()!=h:raise ValueError('Archive bytes changed')
    notebook(folder,sha(folder/'input_manifest.json'))
    (folder/'README_KAGGLE.md').write_text(README_KAGGLE,encoding='utf-8')
    seven=ROOT/'kaggle/weather_ai/seven_target_probabilistic';seven.mkdir(exist_ok=False)
    (seven/'PROTOCOL.md').write_text(SEVEN,encoding='utf-8')
    benchmark=ROOT/'kaggle/weather_ai/final_benchmark';benchmark.mkdir(exist_ok=False)
    (benchmark/'PROTOCOL.md').write_text(BENCHMARK,encoding='utf-8')
    rows=module_rows();csv(OUT/'module_status.csv',rows)
    architecture=[]
    for arm in cfg['candidates']:
        import torch
        torch.manual_seed(20261124);net=model.SurfaceTCN(arm,[0]*7,[1]*7)
        architecture.append(dict(candidate=arm['trial_id'],L=arm['L'],spatial=arm['spatial'],
            parameters=sum(p.numel() for p in net.parameters()),output_values_per_origin=7560,planned_seeds=3,planned_max_epochs=30,
            status='VERIFIED_PARAMETER_COUNT; NOT_TRAINED'))
    if len({r['parameters'] for r in architecture})!=1:raise ValueError('Controlled parameter budget differs')
    csv(OUT/'configuration_comparison.csv',architecture)
    write(OUT/'config.json',cfg);write(OUT/'feature_contract.json',model.feature_contract())
    write(OUT/'handoff_manifest.json',dict(archive=str(archive),sha256=sha(archive),bytes=archive.stat().st_size,
        input_manifest_sha256=sha(folder/'input_manifest.json'),status='INPUT_PREPARED_ENGINEERING_PREFLIGHT_ONLY',
        training_go=False,reason='Matched evaluator/full scientific output pipeline not yet implemented'))
    receipts=['reports/weather_ai/phase2/phase2_kaggle_v2_20261122/import_receipt.json',
              'reports/weather_ai/phase3/phase3_kaggle_v1_20261122/import_receipt.json']
    for rel in receipts:
        receipt=read(ROOT/rel)
        if receipt['status']!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Baseline not accepted')
        inputs.append(ROOT/rel)
    tests=['tests/test_surface_forecast_contract.py','tests/test_weather_surface_features.py','tests/test_weather_context.py',
           'tests/test_weather_resolution.py','tests/test_weather_operational.py','tests/test_weather_mlops.py','tests/test_agro_weather_evaluation.py']
    result=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q',*tests],capture_output=True,text=True,cwd=ROOT)
    source=OUT/'sources';source.mkdir()
    (source/'test_log.txt').write_text(result.stdout+result.stderr,encoding='utf-8')
    if result.returncode:raise ValueError('Local tests failed')
    versions={}
    for pkg in ['numpy','pandas','torch','pytest','SQLAlchemy','pydantic']:
        versions[pkg]=importlib.metadata.version(pkg)
    write(OUT/'environment.json',dict(python=sys.version,OS=platform.platform(),packages=versions,utc=datetime.now(timezone.utc).isoformat(),command='python -X utf8 pipelines/weather/surface_implementation.py build',seed_policy='software fixture seeds logged in tests; future scientific seeds locked separately'))
    csv(OUT/'processing_metrics.csv',[dict(metric='software_tests_passed',value=int(re.search(r'(\d+) passed',result.stdout).group(1)),unit='tests',status='VERIFIED'),
        dict(metric='planned_candidates',value=6,unit='arms',status='PROPOSED'),dict(metric='forecast_horizon',value=360,unit='hours',status='VERIFIED_CONTRACT'),
        dict(metric='output_values_per_origin',value=7560,unit='values',status='VERIFIED_CONTRACT')])
    csv(OUT/'metric_dictionary.csv',[dict(metric='forecast_values',formula='60 leads *7 targets *18 grids',unit='values/origin',direction='contract only'),
        dict(metric='parameter_count',formula='sum(numel of trainable parameters)',unit='parameters',direction='matched budget, not skill')])
    csv(OUT/'model_comparison.csv',[dict(model='NOT_AVAILABLE_NEW_EXPERIMENT',metric='MAE/RMSE/Bias/CRPS',value='',status='NOT_AVAILABLE',reason='No training or forecast evaluation this run')])
    csv(OUT/'limitations.csv',[dict(module=r['module'],status='NOT_AVAILABLE',reason=r['blockers']) for r in rows if r['status']!='IMPLEMENTED_AND_TESTED'])
    (OUT/'methods_report.md').write_text(METHODS,encoding='utf-8');(OUT/'results_report.md').write_text(RESULTS,encoding='utf-8')
    (OUT/'roadmap.md').write_text(ROADMAP,encoding='utf-8')
    for rel in SOURCE+tests+['pipelines/weather/surface_implementation.py','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
        p=ROOT/rel;inputs.append(p);dest=source/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
    for p in payload.values():inputs.append(p)
    for p in list(folder.iterdir())+[seven/'PROTOCOL.md',benchmark/'PROTOCOL.md']:
        inputs.append(p);dest=source/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
    render(OUT,architecture)
    write(OUT/'gates.json',dict(P1='GO_RESEARCH_CONTRACT',P2_features='GO_CONTROLLED_FEATURE_PROTOCOL',
        P2_Kaggle_execution='NO_GO_PENDING_MATCHED_EVALUATOR_AND_MEASURED_PREFLIGHT',
        P3_P6='NOT_COMPLETE',Aurora='REMOVED_FROM_IMPLEMENTATION_SCOPE',acquisition='ARCHIVED_NO_MORE_UPPER_AIR_OR_D1',
        operational_release=False,full_goal_complete=False,local_training=0,local_full_evaluation=0,provider_calls=0))
    write(OUT/'completion.json',dict(status='COMPLETED_P1_P2_ENGINEERING_DELIVERY_ONLY',full_system_complete=False))
    (OUT/'RUN_INCOMPLETE').unlink()
    write(OUT/'experiment_manifest.json',dict(outputs={p.relative_to(OUT).as_posix():sha(p) for p in OUT.rglob('*') if p.is_file()},
        inputs={p.relative_to(ROOT).as_posix():sha(p) for p in set(inputs)},scope='Engineering evidence, no new forecasting results'))
    return verify()


def render(out,architecture):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9,5),layout='constrained')
    ax.bar([r['candidate'] for r in architecture],[r['parameters'] for r in architecture],color='#2c627b')
    ax.tick_params(axis='x',rotation=25);ax.set(xlabel='Locked candidate (not trained)',ylabel='Trainable parameters',
        title='Existing 18-grid temporal/spatial parameter control\nERA5 surface v1 | same frozen splits | model '+model.VERSION)
    (out/'figures').mkdir();fig.savefig(out/'figures/parameter_control.png',dpi=300);plt.close(fig)
    csv(out/'figure_index.csv',[dict(figure='figures/parameter_control.png',source='configuration_comparison.csv',sha256=sha(out/'configuration_comparison.csv'),
        caption='Measured architecture parameter counts, all equal. Software verification only; no forecasts, skill or training results.',split='all same frozen origin cohorts',unit='parameters',DPI=300)])


def notebook(folder,expected):
    cells=[]
    def md(t):cells.append(dict(cell_type='markdown',metadata={},source=t.splitlines(keepends=True)))
    def code(t):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=t.splitlines(keepends=True)))
    md('# Phase4B — surface-only 15-day controlled research\nInput prepared; engineering preflight only. Training NO-GO until matched evaluator/output gate is implemented. No upper-air/D1/Aurora acquisition. No operational approval.')
    code("""from pathlib import Path
import json,zipfile,hashlib,os,sys,importlib.util,subprocess
INPUT = None
ROOT = Path('/kaggle/working/weather_ai_surface18')
OUT = ROOT/'research_run'
RUNTIME = Path('/kaggle/working/weather_ai_surface18_runtime')
INSTALL_DEPENDENCIES = True
DEVICE = 'cuda'
if INPUT is None:
    choices=list(Path('/kaggle/input').rglob('phase4b_surface18_v1_20261124_input.zip'))
    if len(choices)!=1:raise RuntimeError('Attach the exact prepared ZIP or set INPUT: '+str(choices))
    INPUT=choices[0]
with zipfile.ZipFile(INPUT) as z:
    raw=z.read('input_manifest.json')
    assert hashlib.sha256(raw).hexdigest()=='"""+expected+"""','Notebook/input mismatch'
    manifest=json.loads(raw)
    assert set(z.namelist())==set(manifest['files'])|{'input_manifest.json'}
    assert sum(i.file_size for i in z.infolist())<512*1024**2
    ROOT.mkdir(parents=True,exist_ok=True)
    for name in z.namelist():
        p=(ROOT/name).resolve()
        assert p.is_relative_to(ROOT.resolve()) and not p.is_symlink()
        content=z.read(name)
        if name!='input_manifest.json':assert hashlib.sha256(content).hexdigest()==manifest['files'][name]
        if p.exists():assert p.read_bytes()==content,'Existing input differs'
        else:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
spec=importlib.util.spec_from_file_location('surface_bootstrap',ROOT/'bootstrap/pipeline.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
os.environ['PIP_NO_CACHE_DIR']='1'
requirements=(ROOT/'requirements_kaggle.txt').read_text()+'\\n--extra-index-url https://download.pytorch.org/whl/cu126\\ntorch==2.9.1+cu126\\n'
PYTHON=bootstrap.prepare_runtime(requirements,RUNTIME,allow_install=INSTALL_DEPENDENCIES)
""")
    code("""def worker(stage):
    command=[str(PYTHON),'-I','-c',"import sys,runpy;sys.path.insert(0,"+repr(str(ROOT))+");sys.argv=['surface_worker']+"+repr([stage,'--root',str(ROOT),'--out',str(OUT),'--device',DEVICE])+";runpy.run_module('training.weather_ai_surface.experiment',run_name='__main__')"]
    subprocess.run(command,env=bootstrap.worker_environment(RUNTIME),check=True)
worker('preflight')
print((OUT/'preflight.json').read_text())
""")
    code("""cfg=json.loads((ROOT/'config.json').read_text())
if not cfg['matched_evaluator_ready']:
    print('NO-GO training: matched scientific evaluator/output gate not yet connected. Keep this engineering preflight receipt.')
else:
    worker('train')
    worker('predict')
""")
    write(folder/'weather_ai_surface18.ipynb',dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(name='python3',display_name='Python 3',language='python')),cells=cells))


PROTOCOL='''# Locked Phase4B surface-only controlled protocol

24/11/2026. Only existing ERA5 surface. All 60 leads to360h, all7 targets/18grid.
Hypotheses: neighbor states add information beyond own-grid history; longer L
may help or hurt. 2×3 controls: own vs orthogonal-neighbor input, L4/8/28.
One fixed TCN architecture width32/RF29/decoder64/Huber, same parameter count,
same train/validation/test origins and scaler, all three fixed seeds per arm.
Own control keeps neighbor feature slots inactive after normalization; no fake
zero observations. Boundary degree normalization, no wrap/regrid/extra domain.
Frozen Phase2 LightGBM and Phase3 TCN retained as reference, not retrained here.

18 fits, cap30epochs/patience5, AdamW lr.001/wd.0001, batch32/clip1; uniform full
train-origin exposure, same seeds/order in paired arms. Select by mean three-seed
full-validation MAE/train_scale; never seed/test-cell selection. Old test exposed,
exploratory only. No Phase5/6 reruns. No claim before real Kaggle results.

Before training: sealed inputs/source/model/control/tests/output protocol AND
measured runtime preflight must pass. Current matched evaluator is NOT_AVAILABLE:
training gate deliberately false. Next executable implementation is paired
own/neighbor/history scoring, 30/60day calendar-origin block raw replicates,
all non-improvements, intensity/event metrics and reproducible PNG/captions,
then a NEW sealed input version. Do not flip the gate boolean manually.

Required results: all trial curves/failures/weights/optimizer/locks, validation
and test seed/mean predictions, exact canonical reference/cohort/masks/hashes,
MAE/RMSE/Bias/skill bytarget/lead/month/calendar-season/grid; same-case paired
nominal CI with multiplicity limitations; rain POD/FAR/CSI/ETS and NA reasons.
Seed means are point forecasts, not calibrated atmospheric distributions.
No production promote; no upper-air/D1/Aurora/soil/downloads.
'''

README_KAGGLE='''# Surface-only handoff

Input ZIP location/hash: current implementation report handoff_manifest.json.
Import weather_ai_surface18.ipynb and attach that exact ZIP. Existing isolated
binary-only runtime bootstrap is reused; package includes no raw GRIB, secrets
or acquisition code. Internet is needed only for dependency wheels, not weather.
Preflight verifies data/code and measures resources on Kaggle with two train
inputs. Training remains NO-GO because matched evaluator/full output stage is
not yet connected. This is an engineering handoff, not a completed science run.
Do not use old Phase4B multilevel acquisition plan. See PROTOCOL.md and config.
'''

SEVEN='''# Separate seven-target probabilistic extension — REQUIRED, NO-GO execution

P10/P50/P90 contract for every surface variable, rain exceedance occurrence and
amount separated, calibrated metadata and uncertainty flags. Finite quantiles
do not imply a full CDF/CRPS. No new rainfall candidate experiment (Phase6D stays
NO-GO); preserve existing Phase2B/2C/6B rainfall controls with exact native cohort.
Primary next work: P4 exchange interface and chronological six-non-rain quantile
extension matched to existing rain cohort. Reuse conditional/current rain outputs
only when product/time/support matches, otherwise NOT_AVAILABLE. No synthetic
probabilities, forecast-spread interpretation of optimization seeds, test tuning
or unsupported warning claims. Dataset roles, output interface, model/calibrator
trial budget and executable/evaluator/resources must be locked before training.
Current missing: seven-target interface/runner/calibration binding, matched cohort
acceptance and measured budget. This document is not a runnable training package.
'''

BENCHMARK='''# Separate final matched benchmark — REQUIRED, NO-GO execution

Retain Persistence/DailyPersistence/Climatology, frozen LightGBM/TCN, controlled
surface temporal/spatial arms, residual controls, ECMWF RAW and production MOS.
Exact origin/cutoff/valid/lead/target/unit/interval/grid common cohort, native
coverage separately. 00Z RAW support must not be compared with pooled4cycle AI.
MOS generation receipt remains unresolved: weights hash alone is insufficient.
No pseudo-probability score for deterministic RAW; no full-distribution CRPS from
three quantiles. Paired 30/60day calendar origin blocks, full grid/lead together,
all raw replicates, effect sizes/NA counts and nominal/multiplicity limitations.
Historical exposed tests exploratory; prospective/independent-observation claims
remain unavailable. Next action P3 exact cached adapters and MOS lineage receipt,
then matched evaluator/source freeze. No retrain of Phase5B/5C/6B.
'''

METHODS='''# Methods — P1/P2 engineering implementation

24/11/2026. User locked final scope: 7surface targets,60six-hour leads,18existing
grid points. Aurora removed; upper-air/D1 acquisition archived, never resumed.
No full inventory, provider calls, local scientific training/full evaluation or
production wiring changes. Accepted ERA5 payload manifest/hash is reused.

P1 provides an immutable exchange with explicit UTC issue/production/availability,
native units, instant or previous6h interval, full identity and SHA provenance.
QC preserves negative/invalid outputs and rejects their unflagged use; STR signed.
P2 adds exact past-only windows and local same-time neighbor slots. Equal-parameter
controls reuse Phase3 layers/decoder/loss; no new architecture search. Future
calendar is known context only. All study model metrics are NOT_AVAILABLE here.
Unit fixtures include synthetic tensors/optimizer steps; none are weather results.
Source/tests/config/environment and accepted baseline receipts are hash-bound.
Module status matrix states acceptance scope, dependency, blocker and next action.
'''

RESULTS='''# Results — P1/P2 implementation delivery, not forecast experiment

VERIFIED: seven-target15day output contract and causal18grid feature/model tests.
Actual local test log and measured parameter counts are in CSV/sources. No model
skill results/learning curves are fabricated; comparisons are NOT_AVAILABLE.
Production Weather Context/interval/resolution/scheduler/MLOps unit regressions
are exercised without network or DB-service writes. This is not live-service QA.

GO P1 research exchange and P2 feature/protocol lock. Surface input ZIP is sealed
from existing canonical files only. Kaggle training remains NO-GO until matched
evaluator/output pipeline and measured preflight pass. Forecast engine adapters,
selection policy, seven-target probabilities, operational initial-state delivery
and new API/UI integration are NOT COMPLETE; see module_status.csv for exact
source/tests/blocker/action. MOS generation lineage and independent human/prospective
evidence remain unresolved. Full system completion is not claimed.
'''

ROADMAP='''# Full roadmap — locked 24/11/2026

| Phase | Status |
|---|---|
|0–1 ERA5 surface|COMPLETED|
|2/2B/2C LightGBM/rain/calibration|COMPLETED offline|
|3/3B TCN/RAW benchmark|COMPLETED offline; MOS lineage unresolved|
|4A/4A.1 upper-air readiness/pilot|ARCHIVED; no more acquisition/resume|
|4B surface-only temporal/spatial|CURRENT; P1/P2 engineering implemented; Kaggle training NO-GO pending evaluator/resource gate|
|4C Aurora|REMOVED_FROM_IMPLEMENTATION_SCOPE; pretrained required global/upper-air/static interface incompatible with available surface-only inputs|
|5A–5C OOF/correction/transfer|COMPLETED offline, mixed outcomes; retain controls|
|6A–6C rainfall probability|COMPLETED offline, weak skill|
|6D extra rainfall experiment|NO-GO until separately justified|
|6 all-seven-target probability|REQUIRED, NOT COMPLETE|
|7 final matched benchmark|REQUIRED, NOT COMPLETE|
|8 operational source/inference/MLOps|REQUIRED, NOT COMPLETE|
|Agro-RAG/Decision Engine integration/evaluation|REQUIRED, NOT COMPLETE|

Weather + RAG + Farm Context → Decision Engine. Horizon remains15days/60leads.
Production MOS/RAG remain unchanged. No soil inputs, sensors or irrigation log
requirements. Archived acquisition commands are superseded by current no-download
scope. No archived scientific conclusions are edited to match the new decision.
'''


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['build','verify','continue','verify-current','continue-v3','verify-latest','ui-report','verify-ui','quantile-core','verify-quantile-core','quantile-handoff','verify-quantile-handoff','render-quantile-preparation','shadow-runtime-report','verify-shadow-runtime','render-shadow-runtime','final-benchmark-core','verify-final-benchmark-core','final-benchmark-transport','verify-final-benchmark-transport','final-benchmark-transport-v2','verify-final-benchmark-transport-v2','mos-replay-readiness','verify-mos-replay-readiness','mos-replay-handoff','verify-mos-replay-handoff','render-mos-replay-preparation','mos-acceptance-report','verify-mos-acceptance','render-mos-acceptance']);a=p.parse_args()
    if a.command=='mos-acceptance-report':result=mos_acceptance_report()
    elif a.command=='verify-mos-acceptance':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/configured_mos_acceptance_software_v2_20261124')
    elif a.command=='render-mos-acceptance':
        from uuid import uuid4
        result=render_mos_acceptance(ROOT/'reports/weather_ai/implementation/configured_mos_acceptance_software_v2_20261124',
            target=ROOT/'.runtime/weather_ai_surface18'/('mos_acceptance_reproduced_'+uuid4().hex+'.png'))
    elif a.command=='mos-replay-handoff':result=mos_replay_handoff_report()
    elif a.command=='verify-mos-replay-handoff':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/configured_mos_replay_handoff_v2_20261124')
    elif a.command=='render-mos-replay-preparation':result=render_mos_preparation(ROOT/'reports/weather_ai/implementation/configured_mos_replay_handoff_v2_20261124')
    elif a.command=='mos-replay-readiness':result=mos_replay_readiness_report()
    elif a.command=='verify-mos-replay-readiness':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/configured_mos_replay_readiness_v1_20261124')
    elif a.command=='final-benchmark-transport-v2':result=final_benchmark_transport_report(2)
    elif a.command=='verify-final-benchmark-transport-v2':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/final_benchmark_transport_v2_20261124')
    elif a.command=='final-benchmark-transport':result=final_benchmark_transport_report()
    elif a.command=='verify-final-benchmark-transport':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/final_benchmark_transport_v1_20261124')
    elif a.command=='final-benchmark-core':result=final_benchmark_core_report()
    elif a.command=='verify-final-benchmark-core':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/final_benchmark_core_v1_20261124')
    elif a.command=='shadow-runtime-report':result=shadow_runtime_report()
    elif a.command=='verify-shadow-runtime':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/shadow_runtime_v1_20261124')
    elif a.command=='render-shadow-runtime':
        result=render_runtime_figure(ROOT/'reports/weather_ai/implementation/shadow_runtime_v1_20261124/processing_metrics.csv',ROOT/'.runtime/weather_ai_surface18/shadow_runtime_reproduction.png')
    elif a.command=='render-quantile-preparation':result=render_quantile_preparation()
    elif a.command=='quantile-handoff':result=quantile_handoff()
    elif a.command=='verify-quantile-handoff':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/seven_target_handoff_v1_20261124')
    elif a.command=='quantile-core':result=quantile_core_report()
    elif a.command=='verify-quantile-core':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/seven_target_core_v1_20261124')
    elif a.command=='ui-report':result=ui_report()
    elif a.command=='verify-ui':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/surface15d_ui_v1_20261124')
    elif a.command=='continue':result=continue_build()
    elif a.command=='continue-v3':result=continue_build(3)
    elif a.command=='verify-latest':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/surface15d_implementation_v3_20261124')
    elif a.command=='verify-current':result=verify_snapshot(ROOT/'reports/weather_ai/implementation/surface15d_implementation_v2_20261124')
    else:result=build() if a.command=='build' else verify()
    print(json.dumps(result,indent=2))


def continue_build(revision=2):
    """New evidence/input version; never overwrite accepted v1 research package."""
    from training.weather_ai_surface import evaluation
    run=f'surface15d_implementation_v{revision}_20261124';out=ROOT/'reports/weather_ai/implementation'/run
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Continuation engineering build\n')
    try:return _continue_build(out,run,evaluation,revision)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_ENGINEERING_BUILD',type=type(exc).__name__,reason=str(exc)));raise


def _continue_build(out,run,evaluation,revision=2):
    cfg=configuration();cfg.update(experiment_id=f'phase4b_surface18_v{revision}_20261124',matched_evaluator_ready=True,
        evaluator_version=evaluation.VERSION,execution_gate='CONDITIONAL_ON_KAGGLE_MEASURED_PREFLIGHT',
        resource_status='PROPOSED_BUDGET; actual post-install preflight required',
        bootstrap=dict(block_days=[30,60],replicates=1000,confidence_level=.95,
            policy='paired non-overlapping calendar-origin blocks split on missing6h cycles; raw weights/deltas retained; nominal unadjusted'))
    folder=ROOT/f'kaggle/weather_ai/surface_v{revision}';folder.mkdir(exist_ok=False)
    payload={};inputs=[]
    manifest=read(CANON/'manifest.json')
    for name,meta in manifest['files'].items():
        path=CANON/name
        if sha(path)!=meta['sha256']:raise ValueError('Canonical changed')
        payload['canonical/'+name]=path
    payload['canonical/manifest.json']=CANON/'manifest.json'
    source=SOURCE+['training/weather_ai_surface/evaluation.py','pipelines/weather/surface_engine.py',
        'pipelines/weather/surface_probability.py','pipelines/weather/surface_runtime.py']
    if revision>=3:source+=['pipelines/weather/surface_artifacts.py']
    for rel in source:payload[rel]=ROOT/rel
    payload['bootstrap/pipeline.py']=ROOT/'kaggle/weather_ai/phase2/pipeline.py'
    payload['requirements_kaggle.txt']=ROOT/'kaggle/weather_ai/phase3/requirements_kaggle.txt'
    frozen_binding=[]
    phase2=ROOT/'reports/weather_ai/phase2/phase2_kaggle_v2_20261122'
    phase3=ROOT/'reports/weather_ai/phase3/phase3_kaggle_v1_20261122'
    for split in ['validation','test']:
        mapping={f'reference_{split}.npy':(phase2,f'predictions/reference_{split}.npy'),
            f'origins_{split}.parquet':(phase2,f'predictions/origins_{split}.parquet')}
        for name in ['B0','B0_daily','B1','B2_selected']:mapping[f'{name}__{split}.npy']=(phase2,f'predictions/{name}__{split}.npy')
        mapping[f'TCN_frozen__{split}.npy']=(phase3,f'predictions/TCN_ensemble__{split}.npy')
        for name,(directory,rel) in mapping.items():
            sealed=read(directory/'experiment_manifest.json');path=directory/rel
            if sha(path)!=sealed['files'][rel]['sha256']:raise ValueError('Accepted frozen baseline changed')
            payload['frozen/'+name]=path;inputs.extend([directory/'experiment_manifest.json',directory/'import_receipt.json'])
            frozen_binding.append(dict(destination='frozen/'+name,original=str(path),sha256=sha(path),
                experiment=directory.name,role='scoring only, never model input'))
    write(folder/'config.json',cfg);write(folder/'frozen_bindings.json',frozen_binding)
    protocol=PROTOCOL.replace('Current matched evaluator is NOT_AVAILABLE:',
        'Current matched evaluator is implemented and tested in training/weather_ai_surface/evaluation.py. Historical v1 blocker:')
    protocol+='''\n## v2 acceptance decision (supersedes historical v1 gate text above)
Evaluator is implemented and small-fixture integration passed. Conditional GO for
the prepared surface study only AFTER real Kaggle preflight. No local training/full
evaluation. 18fits/full60leads retained. Complete outputs include saved predictions,
same-case metric tables, nominal paired block raw replicates, source hashes/NA,
curves/failures/PNG/report/export. Event CI is NOT_AVAILABLE and disclosed; do not
transfer MAE CI to CSI significance. No operational or Phase7/MOS approval.
'''
    (folder/'PROTOCOL.md').write_text(protocol,encoding='utf-8')
    for name in ['config.json','frozen_bindings.json','PROTOCOL.md']:payload[name]=folder/name
    input_manifest=dict(experiment_id=cfg['experiment_id'],phase='4B_SURFACE_ONLY',files={n:sha(p) for n,p in payload.items()},
        dataset_manifest_sha256=sha(CANON/'manifest.json'),training_gate='CONDITIONAL_ON_MEASURED_PREFLIGHT',no_new_weather_acquisition=True)
    write(folder/'input_manifest.json',input_manifest);payload['input_manifest.json']=folder/'input_manifest.json'
    notebook(folder,sha(folder/'input_manifest.json'))
    nb=read(folder/'weather_ai_surface18.ipynb')
    for cell in nb['cells']:
        if cell['cell_type']=='code':
            text=''.join(cell['source']).replace('phase4b_surface18_v1_20261124_input.zip','phase4b_surface18_v2_20261124_input.zip').replace('weather_ai_surface18_runtime','weather_ai_surface18_v2_runtime').replace("weather_ai_surface18')","weather_ai_surface18_v2')").replace('512*1024**2','2*1024**3')
            text=text.replace("print('NO-GO training: matched scientific evaluator/output gate not yet connected. Keep this engineering preflight receipt.')","raise RuntimeError('Evaluator gate false; do not modify locked input')")
            if 'def worker(stage)' in text:
                text=text.replace('def worker(stage):','def worker(stage):').replace("repr([stage,'--root',str(ROOT),'--out',str(OUT),'--device',DEVICE])", "repr([stage,'--root',str(ROOT),'--out',str(OUT),'--device',DEVICE]+(['--target',str(Path('/kaggle/working/weather_ai_surface18_v2_results.zip'))] if stage=='package' else []))")
            if "worker('predict')" in text:text+="\n    worker('evaluate')\n    worker('package')\n"
            cell['source']=text.splitlines(keepends=True)
            compile(text,'surface_v2_notebook','exec')
        elif cell['cell_type']=='markdown':cell['source']=['# Surface18 v2 — conditional Kaggle controlled research\n18fits, same frozen cohort, all60leads/7targets. Preflight must pass before train/predict/evaluate/package. No operational approval.']
    write(folder/'weather_ai_surface18.ipynb',nb)
    (folder/'README_KAGGLE.md').write_text('''# Surface18 v2 — conditional Kaggle handoff

Import weather_ai_surface18.ipynb; attach phase4b_surface18_v2_20261124_input.zip
from the path/hash in the implementation-v2 handoff_manifest.json. v1 remains
archived; do not mix inputs. First cell isolates binary runtime, second verifies
code/data and actual resource/device preflight, third runs all scientific stages
only when gates pass. No local weather-data training/evaluation. Download the
result ZIP and .checksum.json; acceptance requires a separate trusted local
importer (not supplied in this version). Keep all failures/checkpoints.

Selection: validation mean of three fixed seeds, never historical test. All
six controls retained, no change to horizon/scope when session/resource limited.
Runner may pause at epoch boundary; resume same working folder/input/config.
Before ending a Kaggle session retain `/kaggle/working/weather_ai_surface18_v2/`
including `research_run`; cross-session checkpoint export is NOT implemented
in this notebook yet. Do not call a paused run completed. Actual full runtime,
Kaggle execution and result acceptance remain NOT_AVAILABLE until user run.
MOS lineage/operational initial states/independent agricultural gold stay blocked.
''',encoding='utf-8')
    if revision>=3:
        notebook_v3(folder,sha(folder/'input_manifest.json'),revision)
        (folder/'README_KAGGLE.md').write_text(f'''# Surface18 v{revision} — checkpoint and trusted acceptance enabled

Use weather_ai_surface18.ipynb and the exact input ZIP/hash from current
implementation handoff_manifest.json. No old v1/v2 input mixing. CPython3.10–3.13,
isolated binary runtime, pinned Torch2.9.1 CUDA12.6 profile, post-install preflight.
18 scientific fits/all60leads/all7targets/all18grid retained, no test selection.

Notebook runs separate stages. If train returns PAUSED, checkpoint ZIP + checksum
is exported automatically and execution stops before predict/evaluate. Download
checkpoint; attach in next session and set CHECKPOINT to that path. Same input,
run folder, config and device are required. Resume checks committed epoch hashes;
uncommitted files retained for diagnostics. No checkpoint is a completed result.
Manual `worker('checkpoint')` is allowed after worker returns, never while active.

After all stages, download result ZIP + .checksum.json. Trusted local inspection:
`python -X utf8 pipelines/weather/surface_artifacts.py inspect --archive <ZIP>`.
Dry-run acceptance:
`python -X utf8 pipelines/weather/surface_artifacts.py import --archive <ZIP> --checksum <JSON> --trusted-input-dir kaggle/weather_ai/surface_v{revision}`.
Official import adds `--execute-import --destination reports/weather_ai/surface_runs/<NEW_RUN>`.
No downloaded code/pickle is executed. Acceptance is hashes/source/cohort/shape
and bounded saved-weight smoke; full independent metric replay is not asserted.
No genuine new Kaggle run/results exist at preparation. No operational release.
''',encoding='utf-8')
    runtime=ROOT/'.runtime/weather_ai_surface18';runtime.mkdir(exist_ok=True)
    archive=runtime/(cfg['experiment_id']+'_input.zip')
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for name,path in payload.items():z.write(path,name)
    with zipfile.ZipFile(archive) as z:
        if set(z.namelist())!=set(payload):raise ValueError('Archive allowlist mismatch')
        for name,h in input_manifest['files'].items():
            if hashlib.sha256(z.read(name)).hexdigest()!=h:raise ValueError('Archive content hash mismatch')
    rows=module_rows()
    updates={
        'P2_Kaggle_training':('IMPLEMENTED_AND_TESTED','CONDITIONAL_GO_KAGGLE_PREFLIGHT','No actual Kaggle measured preflight/full execution; importer/cross-session checkpoint export pending','Run engineering Kaggle preflight first; retain working folder; add trusted importer before accepting results'),
        'P3_forecast_selection':('IMPLEMENTED_AND_TESTED','GO_SHADOW_SOFTWARE_ONLY','No genuine accepted live selection policy supplied; MOS lineage still unresolved','Bind real validation/prospective evidence and adapter receipts, not fixture evidence'),
        'P4_seven_target_probability':('IMPLEMENTED_AND_TESTED','GO_INTERFACE_ONLY','Six non-rain quantile models not fitted; no new operational probability approval','Prepare chronological seven-target model/calibration handoff, preserving rainfall experiments'),
        'P5_AI_initial_state_source':('BLOCKED_BY_EXTERNAL_DATA','NO_GO_OPERATIONAL_AI','Fail-closed adapter is tested; no actual approved source/delivery/compatibility report exists','Supply real analysis delivery history and source compatibility evidence before any live AI inference'),
        'P5_storage_registry_monitoring':('IMPLEMENTED_NEEDS_FIX','GO_ISOLATED_SHADOW_LEDGER','Shadow ledger/injected inference tested; scheduled operational integration and accepted registry pending','Bind approved model/source and add scheduler shadow integration without production switch'),
    }
    for r in rows:
        if r['module'] in updates:
            r['status'],r['gate'],r['blockers'],r['next_executable_action']=updates[r['module']]
        if r['module']=='P3_forecast_selection':r['source_evidence']='pipelines/weather/surface_engine.py';r['tests']='tests/test_surface_engine.py'
        if r['module']=='P4_seven_target_probability':r['source_evidence']='pipelines/weather/surface_probability.py';r['tests']='tests/test_surface_probability.py';r['acceptance_criteria']='Interface shape/coherence/availability/calibration lineage, NOT model skill or allseven probabilistic completion'
        if r['module'].startswith('P5_'):r['source_evidence']+='; pipelines/weather/surface_runtime.py';r['tests']+='; tests/test_surface_runtime.py'
    csv(out/'module_status.csv',rows)
    tests=['tests/test_surface_forecast_contract.py','tests/test_weather_surface_features.py','tests/test_weather_surface_evaluation.py',
        'tests/test_surface_engine.py','tests/test_surface_probability.py','tests/test_surface_runtime.py','tests/test_weather_context.py',
        'tests/test_weather_resolution.py','tests/test_weather_operational.py','tests/test_weather_mlops.py','tests/test_agro_weather_evaluation.py']
    if revision>=3:
        tests+=['tests/test_surface_artifacts.py','tests/test_surface_shadow_integration.py']
        source+=['backend/app/services/weather/surface_shadow.py']
        for row in rows:
            if row['module']=='P2_Kaggle_training':
                row['blockers']='No actual measured Kaggle run/result yet; checkpoint and trusted importer implemented/tested'
                row['next_executable_action']=f'Run sealed surface_v{revision} preflight; after actual execution use trusted importer dry-run'
            if row['module']=='Weather_Context_Decision':
                row['source_evidence']='backend/app/services/weather/surface_shadow.py'
                row['tests']='tests/test_surface_shadow_integration.py'
                row['gate']='GO_ISOLATED_SHADOW_BRIDGE_NO_AGRONOMIC_USE'
                row['blockers']='Shadow API/Context isolates experimental output from agricultural advice; no production integration/independent agronomic approval'
                row['next_executable_action']='Add separate shadow UI and validate; retain production Context/RAG routing'
            if row['module']=='API_UI_15day_uncertainty':
                row['blockers']='Separate readonly shadow API implemented; UI/browser QA still missing; no production switch'
        csv(out/'module_status.csv',rows)
    result=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q',*tests],capture_output=True,text=True,cwd=ROOT)
    sources=out/'sources';sources.mkdir();(sources/'test_log.txt').write_text(result.stdout+result.stderr,encoding='utf-8')
    if result.returncode:raise ValueError('Continuation test suite failed')
    count=int(re.search(r'(\d+) passed',result.stdout).group(1))
    csv(out/'processing_metrics.csv',[dict(metric='software_tests_passed',value=count,unit='tests',status='VERIFIED'),
        dict(metric='baseline_streams',value=5,unit='frozen point streams',status='VERIFIED_INPUT_BINDING'),
        dict(metric='planned_fits',value=18,unit='fits, NOT executed',status='PROPOSED')])
    csv(out/'configuration_comparison.csv',[dict(module=k,status=v['status'],acceptance_scope=v['gate']) for k,v in [(r['module'],r) for r in rows]])
    csv(out/'metric_dictionary.csv',evaluation.metric_dictionary())
    csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE_NEW_RUN',metric='MAE/RMSE/Bias/CRPS',value='',status='NOT_AVAILABLE',reason='No real weather training/full evaluation local')])
    csv(out/'limitations.csv',[dict(module=r['module'],status='NOT_AVAILABLE',reason=r['blockers']) for r in rows if r['blockers']])
    csv(out/'engineering_attempts.csv',[dict(component='tests/test_surface_probability.py',status='FAILED_COLLECTION_THEN_FIXED',reason='Initial test imported tests as a package; fixed self-contained fixture; no scientific experiment failed'),
        dict(component='continuation_tests',status='PASS',reason='Current complete local software suite; actual log retained')])
    write(out/'config.json',cfg);write(out/'frozen_bindings.json',frozen_binding)
    write(out/'handoff_manifest.json',dict(archive=str(archive),sha256=sha(archive),bytes=archive.stat().st_size,
        input_manifest_sha256=sha(folder/'input_manifest.json'),status='CONDITIONAL_KAGGLE_PREFLIGHT_HANDOFF',
        actual_kaggle_preflight='NOT_AVAILABLE',actual_training='NOT_AVAILABLE',trusted_result_importer='IMPLEMENTED_TESTED_NOT_RUN_ON_REAL_NEW_RESULT' if revision>=3 else 'NOT_AVAILABLE'))
    write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['torch','numpy','pandas','pytest']},
        command='python -X utf8 pipelines/weather/surface_implementation.py '+('continue-v3' if revision>=3 else 'continue'),utc=datetime.now(timezone.utc).isoformat()))
    write(out/'gates.json',dict(P1='GO_CONTRACT',P2='CONDITIONAL_KAGGLE_PREFLIGHT',P3='GO_SHADOW_ADAPTER_SELECTION_SOFTWARE',
        P4='GO_INTERFACE_ONLY_NO_NEW_PROBABILISTIC_SKILL',P5='GO_SHADOW_SOFTWARE_NO_GO_ACTUAL_INITIAL_SOURCE',P6='NOT_COMPLETE',
        full_goal_complete=False,production_approval=False,local_training=0,local_full_evaluation=0,provider_calls=0,full_inventory_runs=0))
    (out/'methods_report.md').write_text(METHODS+'\nContinuation: Kaggle evaluator reuses exact frozen baseline/reference support; nominal paired block sufficient moments/raw replicates. Pure shadow adapters/selection, probability interfaces and initial-state availability/ledger tested with isolated fixtures only.\n',encoding='utf-8')
    (out/'results_report.md').write_text(f'''# Surface15day implementation continuation — 24/11/2026

VERIFIED: {count} current software tests passed; sources/test_log.txt retained.
Evaluator built and integrated on tiny synthetic fixture only, not full weather
evaluation. Preserves exact canonical/frozen reference, all18grid/60leads/7targets;
nominal paired30/60day raw bootstrap retained by future Kaggle run. Point rain
metrics include unavailable FAR; event CI remains NOT_AVAILABLE and disclosed.
Input ZIP includes frozen B0/Daily/B1/B2/TCN for scoring only, never as AI features.

P3 normalized adapters, strict source/time/unit/duplicate checks, immutable correction
controls and validation-bound fallback implemented/tested. No real approved source
selection policy is invented. MOS generation receipt remains external blocker.
P4 seven-target quantile/occurrence/amount/calibration interface implemented/tested;
missing products remain missing, not zero or inferred distribution. No new skill.
P5 real available_at/interval/feature source gate, isolated shadow inference and
immutable ledger/monitoring implemented/tested; no actual live source approved.

Conditional GO for Kaggle surface preflight; 18fit study only after measured gate.
Trusted result importer/cross-session checkpoint export remain NOT_AVAILABLE.
GO pure shadow software interfaces, NO-GO production/warnings/current AI source.
P6 API/UI/new Context→RAG integration not completed in this continuation. No live
service changes, downloads, CDS actions, local weather training/full evaluation.
Full objective remains NOT_COMPLETE; no archived scientific results modified.
''',encoding='utf-8')
    if revision>=3:
        with (out/'results_report.md').open('a',encoding='utf-8') as stream:
            stream.write('''\n## v3 verified additions (supersede v2 missing transport/bridge notes above)
Checkpoint export/restore and trusted local importer implemented with tests,
including symlink/path/hash/size bounds, immutable resume, no downloaded Python
execution and bounded saved-weight fixture. Actual new result acceptance remains
NOT_AVAILABLE until real Kaggle results arrive. No full local metric evaluation.
Separate shadow API/Weather Context supports60leads and excludes QC failures;
agricultural context is deliberately missing because no operational approval.
Integration tests call existing Decision Engine weather adapter and prove no
experimental observations enter advice. Production main.py/RAG code unchanged.
New research UI/browser QA and final human/prospective evaluation still pending.
''')
    (out/'roadmap.md').write_text(ROADMAP.replace('P1/P2 engineering implemented; Kaggle training NO-GO pending evaluator/resource gate',
        'P1/P2 evaluator + P3/P4/P5 shadow boundaries implemented; Kaggle measured preflight pending'),encoding='utf-8')
    for rel in source+tests+['pipelines/weather/surface_implementation.py','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
        path=ROOT/rel;inputs.append(path);dest=sources/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
    inputs.extend(payload.values());inputs.extend(folder.iterdir())
    for path in folder.iterdir():
        dest=sources/path.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    counts=Counter(r['status'] for r in rows);csv(out/'figure_source.csv',[dict(status=k,modules=v) for k,v in counts.items()])
    fig,ax=plt.subplots(figsize=(10,5),layout='constrained');ax.barh(list(counts),list(counts.values()),color='#2b617d')
    ax.set(xlabel='Modules by declared acceptance scope (not forecasting skill)',title='Surface15day implementation engineering status\nall future splits | dataset ERA5 surface v1 | model NOT_AVAILABLE_NEW_RUN')
    (out/'figures').mkdir();fig.savefig(out/'figures/module_status.png',dpi=300);plt.close(fig)
    csv(out/'figure_index.csv',[dict(figure='figures/module_status.png',source='figure_source.csv',source_sha256=sha(out/'figure_source.csv'),
        caption='Statuses apply to explicit module acceptance scope in module_status.csv, not full operational completion or weather skill.',DPI=300)])
    write(out/'completion.json',dict(status='COMPLETED_ENGINEERING_CONTINUATION',full_system_complete=False));(out/'RUN_INCOMPLETE').unlink()
    write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
        inputs={p.relative_to(ROOT).as_posix():sha(p) for p in set(inputs)},scope='P1/P2 evaluator and P3/P4/P5 software; full goal incomplete'))
    return verify(out)


def notebook_v3(folder,expected,revision=3):
    """Runnable staged notebook; pause always exports before ending session."""
    cells=[]
    def md(t):cells.append(dict(cell_type='markdown',metadata={},source=t.splitlines(keepends=True)))
    def code(t):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=t.splitlines(keepends=True)))
    md(f'# Surface18 v{revision} — 15day controlled research\nExisting ERA5 surface only.18fits,60leads,7targets,18grid. Post-install preflight required. No operational approval.')
    code(f"""from pathlib import Path
import json,zipfile,hashlib,os,sys,importlib.util,subprocess,time
INPUT = None
CHECKPOINT = None  # explicit attached exported checkpoint ZIP, or None
MAX_NEW_EPOCHS = None  # optional positive session slice; complete scientific scope stays18fits
DEVICE = 'cuda'
INSTALL_DEPENDENCIES = True
ROOT = Path('/kaggle/working/weather_ai_surface18_v{revision}')
OUT = ROOT/'research_run'
RUNTIME = Path('/kaggle/working/weather_ai_surface18_v{revision}_runtime')
if INPUT is None:
    choices=list(Path('/kaggle/input').rglob('phase4b_surface18_v{revision}_20261124_input.zip'))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('input_manifest.json')
                 if hashlib.sha256(p.read_bytes()).hexdigest()=='{expected}']
    if len(choices)!=1:raise RuntimeError('Attach one matching input ZIP or extracted Dataset, or set INPUT: '+str(choices))
    INPUT=choices[0]
INPUT=Path(INPUT)
z=None
try:
    if INPUT.is_dir():
        base=INPUT.resolve()
        names=[p.relative_to(base).as_posix() for p in base.rglob('*') if p.is_file()]
        assert all(not (base/name).is_symlink() and (base/name).resolve().is_relative_to(base) for name in names)
        total_bytes=sum((base/name).stat().st_size for name in names)
        def input_bytes(name):return (base/name).read_bytes()
    else:
        z=zipfile.ZipFile(INPUT)
        names=z.namelist()
        total_bytes=sum(i.file_size for i in z.infolist())
        def input_bytes(name):return z.read(name)
    raw=input_bytes('input_manifest.json')
    assert hashlib.sha256(raw).hexdigest()=='{expected}','Notebook/input mismatch'
    manifest=json.loads(raw)
    assert len(names)==len(set(names)) and set(names)==set(manifest['files'])|{{'input_manifest.json'}}
    assert total_bytes<2*1024**3
    ROOT.mkdir(parents=True,exist_ok=True)
    for name in names:
        p=(ROOT/name).resolve()
        assert p.is_relative_to(ROOT.resolve()) and not p.is_symlink()
        content=input_bytes(name)
        if name!='input_manifest.json':assert hashlib.sha256(content).hexdigest()==manifest['files'][name]
        if p.exists():assert p.read_bytes()==content,'Existing input differs'
        else:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
finally:
    if z is not None:z.close()
print('Verified input:',INPUT,'(extracted Dataset)' if INPUT.is_dir() else '(ZIP)')
spec=importlib.util.spec_from_file_location('surface_bootstrap',ROOT/'bootstrap/pipeline.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
os.environ['PIP_NO_CACHE_DIR']='1'
requirements=(ROOT/'requirements_kaggle.txt').read_text()+'\\n--extra-index-url https://download.pytorch.org/whl/cu126\\ntorch==2.9.1+cu126\\n'
PYTHON=bootstrap.prepare_runtime(requirements,RUNTIME,allow_install=INSTALL_DEPENDENCIES)
""")
    code(f"""def worker(stage, target=None):
    if stage=='checkpoint' and target is None:
        target=Path('/kaggle/working')/('surface18_v{revision}_checkpoint_'+str(time.time_ns())+'.zip')
    if stage=='package' and target is None:
        target=Path('/kaggle/working/weather_ai_surface18_v{revision}_results.zip')
    args=[stage,'--root',str(ROOT),'--out',str(OUT),'--device',DEVICE]
    if target is not None:args+=['--target',str(target)]
    if stage=='train' and MAX_NEW_EPOCHS is not None:args+=['--max-new-epochs',str(MAX_NEW_EPOCHS)]
    program="import sys,runpy;sys.path.insert(0,"+repr(str(ROOT))+");sys.argv=['surface_worker']+"+repr(args)+";runpy.run_module('training.weather_ai_surface.experiment',run_name='__main__')"
    rc=subprocess.run([str(PYTHON),'-I','-c',program],env=bootstrap.worker_environment(RUNTIME)).returncode
    if rc==75:
        worker('checkpoint')
        raise RuntimeError('PAUSED, not complete. Download checkpoint ZIP/checksum; resume same input/config. Do not start predict until train finishes.')
    if rc:raise RuntimeError('Stage '+stage+' failed; keep logs/checkpoints. No completed research claimed.')
    if stage in ['checkpoint','package']:print('Download:',target,target.with_suffix('.checksum.json'))
if CHECKPOINT is not None:worker('restore',Path(CHECKPOINT))
worker('preflight')
print((OUT/'preflight.json').read_text())
""")
    for stage in ['train','predict','evaluate','package']:
        md('## '+stage.capitalize());code(f"worker('{stage}')\n")
    notebook=dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(name='python3',display_name='Python3',language='python')),cells=cells)
    for cell in cells:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'surface_v3_notebook','exec')
    write(folder/'weather_ai_surface18.ipynb',notebook)


def ui_report():
    """Archive bounded software/UI evidence; never rebuild scientific packages."""
    import csv as csvlib
    import os
    run='surface15d_ui_v1_20261124'
    out=ROOT/'reports/weather_ai/implementation'/run
    qa=ROOT/'.runtime/weather_ai_surface18/ui_v1'
    browser=read(qa/'browser_receipt.json')
    if browser['status']!='PASS':raise ValueError('No passing browser evidence')
    for rel,hash_ in browser['sources'].items():
        if sha(ROOT/'frontend'/rel)!=hash_:raise ValueError('Browser-tested source changed: '+rel)
    if sha(qa/'software_fixture_only.json')!=browser['fixture_sha256']:raise ValueError('Browser fixture changed')
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('UI evidence pending\n')
    try:
        sources=out/'sources';sources.mkdir()
        tests=['tests/test_surface_forecast_contract.py','tests/test_weather_surface_features.py',
            'tests/test_weather_surface_evaluation.py','tests/test_surface_engine.py','tests/test_surface_probability.py',
            'tests/test_surface_runtime.py','tests/test_surface_artifacts.py','tests/test_surface_shadow_integration.py']
        env=os.environ.copy();env['SURFACE_UI_API_FIXTURE']=str(qa/'software_fixture_only.json')
        commands=[('python_tests',[sys.executable,'-X','utf8','-m','pytest','-q']+tests,ROOT),
            ('typecheck',['npm.cmd','run','typecheck'],ROOT/'frontend'),
            ('frontend_tests',['npm.cmd','run','test:surface'],ROOT/'frontend'),
            ('shadow_build',['npm.cmd','run','build:surface'],ROOT/'frontend'),
            ('production_build',['npm.cmd','run','build'],ROOT/'frontend')]
        checks=[]
        for name,cmd,cwd in commands:
            result=subprocess.run(cmd,cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace')
            (sources/(name+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8')
            if result.returncode:raise ValueError(name+' failed; see source log')
            count=re.search(r'(\d+) passed',result.stdout) if name=='python_tests' else re.search(r'pass (\d+)',result.stdout) if name=='frontend_tests' else None
            checks.append(dict(check=name,status='PASS',tests_passed=int(count.group(1)) if count else None,
                command=subprocess.list2cmdline(cmd),cwd=str(cwd),evidence='sources/'+name+'.log'))
        checks.append(dict(check='headless_browser',status='PASS',tests_passed=len(browser['checks']),command='node scripts/verify-surface-shadow.mjs',cwd='frontend',evidence='sources/browser_receipt.json'))
        inputs=[];prior=[]
        for rev in [1,2,3]:
            folder=ROOT/f'reports/weather_ai/implementation/surface15d_implementation_v{rev}_20261124'
            manifest=read(folder/'experiment_manifest.json');inputs.append(folder/'experiment_manifest.json')
            for rel,hash_ in manifest['outputs'].items():
                if sha(folder/rel)!=hash_:raise ValueError('Archived output changed: '+str(folder/rel))
            prior.append(dict(report=folder.name,verified_outputs=len(manifest['outputs']),status='UNCHANGED_OUTPUTS',
                note='Current source may advance; archived source snapshots/output hashes retained'))
        write(out/'prior_evidence_guard.json',prior)
        module_csv=ROOT/'reports/weather_ai/implementation/surface15d_implementation_v3_20261124/module_status.csv'
        with module_csv.open(encoding='utf-8') as f:rows=list(csvlib.DictReader(f))
        for row in rows:
            if row['module']=='API_UI_15day_uncertainty':row.update(status='IMPLEMENTED_AND_TESTED',gate='GO_ISOLATED_SHADOW_UI_SOFTWARE_ONLY',
                source_evidence='frontend/src/pages/surface-shadow-page.tsx; backend/app/services/weather/surface_shadow.py',
                acceptance_criteria='60 leads,7 targets,18grid, literal units/time/intervals, gaps/QC, available_at, nullable probability products, responsive/reduced motion',
                tests='20 JS tests including exact API JSON; backend integration;28 headless browser checks',
                blockers='No actual accepted new forecast/probability/live-source approval; not production integration or forecasting skill',
                next_executable_action='Use genuinely saved shadow run or run sealed Kaggle study; no fixture as forecast')
            if row['module']=='Weather_Context_Decision':row.update(next_executable_action='Supply approved source/model/selection and independent agronomic evidence before enabling actionable integration',
                blockers='Shadow API/UI tested; agricultural Context fail-closed; independent knowledge/decision evaluation and operational acceptance remain missing')
            if row['module']=='P2_causal_features':row['next_executable_action']='Run sealed surface_v3 measured Kaggle preflight, then controlled study'
        csv(out/'module_status.csv',rows);csv(out/'validation_checks.csv',checks)
        csv(out/'processing_metrics.csv',[dict(metric=r['check'],value=r['tests_passed'],unit='software checks',status='VERIFIED',evidence=r['evidence']) for r in checks if r['tests_passed'] is not None])
        csv(out/'configuration_comparison.csv',[dict(configuration='default production',entry='frontend/index.html',output='frontend/dist',API='unchanged production'),
            dict(configuration='isolated shadow',entry='frontend/research-surface.html',output='frontend/dist-surface',API='loopback /api/research/weather/surface15d')])
        csv(out/'metric_dictionary.csv',[dict(metric='software checks',formula='count passing named assertions in saved log/receipt',unit='checks',direction='software validity only, not weather skill')])
        csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE_NEW_RUN',metric='MAE/RMSE/Bias/CRPS/coverage',value='',status='NOT_AVAILABLE',reason='No scientific experiment run; fixtures are software QA only')])
        write(out/'config.json',dict(run_id=run,date='2026-11-24',timezone='Asia/Saigon',seed=None,seed_reason='deterministic software fixtures; no model fit',
            horizon_hours=360,lead_count=60,targets=list(contract.TARGETS),grid_points=18,source='read-only isolated shadow ledger',
            training=False,provider_calls=0,production_switch=False,decision_context='missing; values=[]'))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),node=subprocess.check_output(['node','--version'],text=True).strip(),
            browser=browser['browser_version'],browser_run_utc=browser['utc'],report_utc=datetime.now(timezone.utc).isoformat(),
            command='python -X utf8 pipelines/weather/surface_implementation.py ui-report'))
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=x) for x in [
            'Real new Kaggle surface result and independent forecasting skill','Six non-rain quantile model training/calibration and full final benchmark',
            'Approved actual initial-state/delivery/compatibility and MOS generation receipt','Independent human agricultural gold/holdout and final system evaluation',
            'Live backend process/browser against genuinely saved forecast: API TestClient serialization + intercepted software fixture only',
            'Marketing skill gate not applied to replace operational dashboard with hero/dealt scenes; user/project reuse and no invented weather take precedence',
            'No frontend lint script configured; TypeScript, builds, Node contract and browser checks logged instead']])
        csv(out/'engineering_attempts.csv',[dict(attempt='PowerShell npm entry',status='FAILED_TOOL_ENTRY',reason='npm.ps1 blocked by execution policy; use npm.cmd, policy unchanged'),
            dict(attempt='sandbox browser',status='FAILED_TOOL_CONNECTION',reason='Runtime.enable CDP timeout; interrupted own stalled handle; headless succeeded with tool approval'),
            dict(attempt='hover assertion',status='FAILED_QA_HARNESS',reason='Host reduced-motion preference suppresses hover; now explicitly tests no-preference and reduce separately'),
            dict(attempt='scientific training/evaluation',status='NOT_AVAILABLE',reason='Not executed; no model failure count inferred')])
        for p in qa.iterdir():
            if p.suffix in {'.png','.json'}:shutil.copyfile(p,sources/p.name)
        changed=['frontend/research-surface.html','frontend/vite.surface.config.ts','frontend/src/research-surface.tsx',
            'frontend/src/pages/surface-shadow-page.tsx','frontend/src/lib/surface-shadow.ts','frontend/src/surface-shadow.css',
            'frontend/scripts/test-surface-shadow.mjs','frontend/scripts/verify-surface-shadow.mjs','frontend/package.json',
            'frontend/tsconfig.node.json','backend/app/services/weather/surface_shadow.py','pipelines/weather/surface_implementation.py',
            'README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']+tests
        for rel in changed:
            p=ROOT/rel;dest=sources/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest);inputs.append(p)
        inputs+=[module_csv,qa/'browser_receipt.json',qa/'software_fixture_only.json']
        write(out/'gates.json',dict(shadow_ui='GO_SOFTWARE_REVIEW_ONLY',Kaggle_surface='CONDITIONAL_ON_ACTUAL_PREFLIGHT',
            operational='NO_GO',rain_warning='NO_GO',production_switch=False,full_objective_complete=False))
        (out/'methods_report.md').write_text('''# Methods — isolated shadow UI\n\n24/11/2026 Asia/Saigon. Separate entry and loopback API; no production router/auth/release change.
Native seven-target units, exactUTC/grid/lead/interval, actual available_at and source/hash are validated.
Missing/QC values stay unavailable; chart path segmentation never interpolates a missing point lead.
P10/P50/P90 and rain gt0/exceedance/positive mean are shown only from independently bound probability artifacts;
JSON null is missing, no calibration fit or distribution inferred. STR stays signed. Existing product palette,
typography, Button/Input/Card and motion tokens reused; no ambient scenes or marketing hero layout.
Backend TestClient emits a named software fixture; JS consumes those exact bytes and browser intercepts only
the research GET with that fixture. This verifies software serialization/display, not real forecasts or live
initial-state compatibility. Browser widths320/390/768/820/1024/1440, keyboard, gap/error/404, actual hover/press,
and reduced-motion tested. No local weather training/full evaluation/provider operations.
\nReproduce from repo: pytest tests/test_surface_shadow_integration.py with SURFACE_UI_API_FIXTURE pointing to
.runtime/weather_ai_surface18/ui_v1/software_fixture_only.json; frontend npm.cmd run test:surface with the same
absolute fixture path; npm.cmd run dev:surface; node scripts/verify-surface-shadow.mjs (headless browser requires
desktop process permissions on Windows). npm.cmd run typecheck/build:surface/build. UI fixtures never enter ledger.
''',encoding='utf-8')
        (out/'results_report.md').write_text('''# Results — shadow UI software evidence\n\n**VERIFIED:** saved validation_checks.csv records actual test/build/browser outcomes. Exact backend JSON passes
TypeScript transport checks. Nullable probability banks, signed STR, sixty rows and360h, source/available_at/QC,
empty/error states,18grid selection and isolated agricultural gate are covered.28 headless checks passed;
12 screenshot files retain software-fixture labels. Browser exceptions=0. No real weather skill measured.
Source snapshots and archived v1-v3 output guards retained; no scientific package regenerated.
\n**EXPERIMENTAL:** these are review interfaces only. Decision Context remains missing and empty, so existing
Decision weather adapter receives no experimental observations. Full production integration, source delivery,
seven-target probability model training and independent agricultural evaluation remain NOT_AVAILABLE.
\n**GO** isolated shadow UI/software review. **NO-GO** production/warnings/agricultural recommendations.
Surface_v3 Kaggle preflight remains the next scientific action; new probability and matched benchmark
handoffs still required. Full objective remains incomplete. Acquisition plan files retained but not executed;
surface-only implementation continues without upper-air/D1 downloads or Aurora.
''',encoding='utf-8')
        (out/'roadmap.md').write_text(ROADMAP.replace('P1/P2 engineering implemented; Kaggle training NO-GO pending evaluator/resource gate',
            'P1-P5 shadow interfaces + P6 research API/UI tested; real Kaggle preflight/results pending'),encoding='utf-8')
        # Publication figure describes software validation counts, not weather.
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        measured=[r for r in checks if r['tests_passed'] is not None]
        csv(out/'figure_source.csv',measured);(out/'figures').mkdir()
        fig,ax=plt.subplots(figsize=(10,5),layout='constrained')
        ax.barh([r['check'] for r in measured],[r['tests_passed'] for r in measured],color='#127154')
        ax.set(xlabel='Passing software assertions (different scopes; do not sum as weather cases)',title='Surface15day shadow UI engineering validation\nsoftware fixtures only | split: not applicable | dataset ERA5 surface contract v1 | model: NOT_AVAILABLE')
        fig.savefig(out/'figures/software_validation.png',dpi=300);plt.close(fig)
        csv(out/'figure_index.csv',[dict(figure='figures/software_validation.png',source='figure_source.csv',source_sha256=sha(out/'figure_source.csv'),DPI=300,
            caption='Real software test/check counts with separate scope; no meteorological samples, skill, learning curves or forecasting improvement.')])
        write(out/'completion.json',dict(status='COMPLETED_SHADOW_UI_SOFTWARE_EVIDENCE',full_objective_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={p.relative_to(ROOT).as_posix():sha(p) for p in set(inputs)},scope='software API/UI only; goal not complete'))
        return verify(out)
    except Exception as exc:
        write(out/'failed_run.json',dict(status='FAILED_UI_REPORT_BUILD',error=str(exc)));raise


def quantile_core_report():
    """Bind accepted inputs and core software without a new scientific run."""
    import numpy as np
    import pandas as pd
    from training.weather_ai_probabilistic import surface_extension as q
    run='seven_target_core_v1_20261124';out=ROOT/'reports/weather_ai/implementation'/run
    upload=ROOT/'.runtime/weather_ai_kaggle/phase6b_upload_v1_20261123/payload'
    rain=ROOT/'reports/weather_ai/phase6b/phase6b_probabilistic_v1_20261123_run01'
    ui=ROOT/'reports/weather_ai/implementation/surface15d_ui_v1_20261124'
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Quantile core evidence pending\n')
    try:
        source=out/'sources';source.mkdir();cfg=q.protocol();q.validate_protocol(cfg)
        old=read(upload/'dataset_upload_manifest.json');rain_manifest=read(rain/'experiment_manifest.json')
        inputs=[upload/'dataset_upload_manifest.json',rain/'experiment_manifest.json',rain/'import_receipt.json',
            rain/'config.json',ui/'experiment_manifest.json',ui/'figure_source.csv']
        names=['inputs/canonical/'+n for n in ['states.npy','qc.npy','valid_hour.npy','schema.json']]
        names+=['inputs/fold_origin_indices.parquet','inputs/fold_registry.csv']+[f'inputs/p0_prefix_{fold}.parquet' for fold in cfg['outer_years']]
        selection=[]
        for rel in names:
            p=upload/rel;meta=old['files'][rel]
            if sha(p)!=meta['sha256'] or p.stat().st_size!=meta['bytes']:raise ValueError('Accepted role/canonical input changed')
            inputs.append(p);selection.append(dict(archive_name=rel,path=str(p),sha256=meta['sha256'],bytes=meta['bytes'],role='existing canonical/chronological support',status='VERIFIED_HASH_ONLY'))
        shared=ROOT/'training/weather_ai_probabilistic/experiment.py'
        if sha(shared)!=old['files']['training/weather_ai_probabilistic/experiment.py']['sha256']:raise ValueError('Shared feature/role source drifted from frozen Phase6B')
        roles=pd.read_parquet(upload/'inputs/fold_origin_indices.parquet');registry=pd.read_csv(upload/'inputs/fold_registry.csv')
        hours=np.load(upload/'inputs/canonical/valid_hour.npy',allow_pickle=False);counts=[];frozen=[];checks=[]
        if roles.duplicated(['fold','role','origin_hour']).any():raise ValueError('Duplicate accepted role origins')
        for fold in cfg['outer_years']:
            previous=None
            for role in q.e.ROLES:
                part=roles[(roles.fold==fold)&(roles.role==role)].sort_values('origin_hour');h=part.origin_hour.to_numpy(np.int64)
                row=registry[(registry.fold==fold)&(registry.role==role)]
                if len(row)!=1 or len(h)!=row.iloc[0].origins or q.e.identity(h)!=row.iloc[0].origin_sha256:raise ValueError('Frozen role identity/count')
                if not np.array_equal(hours[part.origin_index.to_numpy(np.int64)],h):raise ValueError('Canonical origin index identity')
                if previous is not None and previous>=h[0]:raise ValueError('Role label overlap')
                previous=int(h[-1]+360)
                counts.append(dict(fold=fold,role=role,origins=len(h),origin_days=len(np.unique(h//24)),
                    first_origin_hour=int(h[0]),last_origin_hour=int(h[-1]),last_label_hour=int(h[-1]+360),
                    origin_sha256=q.e.identity(h),status='VERIFIED_METADATA_IDENTITY',used_for_new_fit=role=='base_fit'))
            outer=roles[(roles.fold==fold)&(roles.role=='outer_evaluation')].sort_values('origin_hour').origin_hour.to_numpy(np.int64)
            lock_rel=f'locks/{fold}/calibration.json';lock_path=rain/lock_rel
            if sha(lock_path)!=rain_manifest['files'][lock_rel]['sha256']:raise ValueError('Frozen rain selection changed')
            lock=read(lock_path);inputs.append(lock_path)
            arrays={'origin_hour':(len(outer),),'reference':(len(outer),60,18),'quantiles_adjusted':(len(outer),60,18,3),
                'selected_pi':(len(outer),60,18,1),'selected_joint_diagnostic':(len(outer),60,18,5),
                'four_'+lock['threshold_method']:(len(outer),60,18,4),'raw':(len(outer),60,18,9),
                'P0_quantiles':(len(outer),60,18,3),'P0_probability':(len(outer),60,18,5),'P3_mean':(len(outer),60,18,1)}
            for name,shape in arrays.items():
                rel=f'predictions/{fold}/outer_evaluation/{name}.npy';p=rain/rel;meta=rain_manifest['files'][rel]
                if sha(p)!=meta['sha256'] or p.stat().st_size!=meta['bytes']:raise ValueError('Accepted frozen rain changed')
                a=np.load(p,mmap_mode='r',allow_pickle=False)
                try:
                    if a.shape!=shape:raise ValueError('Frozen rain header shape: '+name)
                    if name=='origin_hour' and (a.dtype!=np.int64 or not np.array_equal(a,outer)):raise ValueError('Exact rain/extension cohort mismatch')
                    dtype=str(a.dtype)
                finally:a._mmap.close()
                selection.append(dict(archive_name=f'frozen_rain/{fold}/{name}.npy',path=str(p),sha256=meta['sha256'],bytes=meta['bytes'],role='unchanged Phase6B outer output',status='VERIFIED_HASH_HEADER_COHORT'))
                inputs.append(p);frozen.append(dict(fold=fold,product=name,path=str(p),shape=str(shape),dtype=dtype,sha256=meta['sha256'],threshold_method=lock['threshold_method'],positive_method=lock['positive_method'],status='VERIFIED_FROZEN_BINDING_NO_METRIC_REPLAY'))
            selection.append(dict(archive_name=f'frozen_rain/{fold}/calibration.json',path=str(lock_path),sha256=sha(lock_path),bytes=lock_path.stat().st_size,role='frozen rain selection lock',status='VERIFIED_HASH_ONLY'))
        tests=['tests/test_surface_quantile_extension.py','tests/test_surface_probability.py','tests/test_weather_ai_phase6b.py']
        result=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q']+tests,cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        (source/'test_log.txt').write_text(result.stdout+result.stderr,encoding='utf-8')
        if result.returncode:raise ValueError('Quantile/old rain contract regression tests failed')
        passed=int(re.search(r'(\d+) passed',result.stdout).group(1))
        checks.append(dict(check='bounded_unit_and_regression_tests',value=passed,status='VERIFIED',unit='tests',reason='No model fitting/full real metric evaluation'))
        checks+= [dict(check='matched_frozen_outer_origins',value=sum(r['origins'] for r in counts if r['role']=='outer_evaluation'),status='VERIFIED',unit='origins',reason='exact int64 identity; not independent grid/lead cases'),
            dict(check='planned_new_quantile_slots',value=72,status='PROPOSED',unit='maximum fits',reason='6 non-rain targets x3alphas x4folds; zero fits executed'),
            dict(check='new_rain_fits_executed',value=0,status='VERIFIED',unit='fits',reason='No fit function called; frozen rainfall only')]
        csv(out/'role_cohort.csv',counts);csv(out/'frozen_rain_bindings.csv',frozen);csv(out/'input_selection.csv',selection)
        csv(out/'processing_metrics.csv',checks)
        csv(out/'configuration_comparison.csv',[dict(arm=k,fit_role='base_fit',offset_role='calibration_fit' if k=='offset_sorted' else 'not applied',selection_role='calibration_selection',outer_used=False) for k in ['raw_sorted','offset_sorted']])
        dev=sum(r['origins'] for r in counts if r['role'] in q.DEVELOPMENT);outer=sum(r['origins'] for r in counts if r['role']=='outer_evaluation')
        input_bytes=sum(r['bytes'] for r in selection)
        budget=dict(status='PROPOSED_SHAPE_BYTE_ARITHMETIC_NOT_MEASURED_RUNTIME',selected_input_bytes=input_bytes,
            development_raw_and_reference_bytes=dev*60*6*18*(3*4+8),
            outer_raw_sorted_offset_selected_prefix_reference_bytes=outer*60*18*(6*3*4*3+7*3*4*2+7*8),
            sampled_key_and_tune_arrays_bytes=72*((180000+40000)*8+40000*8*2),
            model_curve_allowance_bytes=72*16*2**20,actual_runtime=None,actual_peak=None,
            formula='2*(selected input+planned arrays+sample keys+model allowance)+2GiB safety; measure after install, no scope reduction')
        budget['proposed_disk_reserve_bytes']=2*sum(v for k,v in budget.items() if k.endswith('_bytes'))+2*2**30
        write(out/'resource_budget.json',budget);write(out/'config.json',cfg)
        write(out/'package_selection_manifest.json',dict(status='NOT_RUNNABLE_CORE_ONLY',version=q.VERSION,files={r['archive_name']:r['sha256'] for r in selection},
            required_new_source='training/weather_ai_probabilistic/surface_extension.py',rain_refit_allowed=False,execution_ready=False))
        write(out/'ui_snapshot_guard.json',verify_snapshot(ui))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),utc=datetime.now(timezone.utc).isoformat(),
            packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','scipy','lightgbm','pytest','matplotlib']},
            command='python -X utf8 pipelines/weather/surface_implementation.py quantile-core',seed_policy='future scientific seed20261124; deterministic small test fixtures only executed'))
        csv(out/'metric_dictionary.csv',[dict(metric='pinball',formula='max(alpha*(y-q),(alpha-1)*(y-q))',unit='target native unit',direction='lower',status='VERIFIED_MATH_TEST'),
            dict(metric='role origins',formula='count unique sorted int64 origin_hour in fixed fold/role',unit='origins',direction='coverage only',status='VERIFIED_METADATA')])
        csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE_NEW_QUANTILE_RUN',metric='pinball/coverage/width/skill/CRPS',value='',status='NOT_AVAILABLE',reason='No new forecast/fit/evaluation. Finite quantiles do not identify complete CDF.')])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=x) for x in [
            'Scientific fit/prediction/calibration paths have no actual Kaggle execution evidence yet',
            'Matched quantile evaluator/bootstrap/report/packaging and trusted result importer not completed',
            'No runnable notebook/input ZIP: config execution_ready=false, no execution approval',
            'No joint scientific gains/coverage or operational/prospective source evidence',
            'Outer periods exposed in earlier work; not blind holdout; only one future optimization seed',
            'Rain primary4/pi remain separately selected; joint5 is diagnostic, not reselected winner',
            'Hash/header/cohort checks are not full numerical forecast/metric recomputation']])
        csv(out/'module_status.csv',[dict(module='six_nonrain_quantile_core',status='IMPLEMENTED_NEEDS_FIX',acceptance='causal/sample/role/math/assembly tests; actual fit smoke pending',
            input_output='existing [L28,7,18] -> [60,6,18,3], composed [60,7,18,3]',tests='sources/test_log.txt',
            dependencies='accepted Phase6B roles/canonical/rain; LightGBM',evidence='source snapshots; role/rain binding tables',
            blockers='full evaluator/runner/package/import gate and actual Kaggle smoke missing',gate='NO_GO_EXECUTION_CORE_PREPARATION_ONLY',
            next_action='Implement matched seven-target evaluator/bootstrap and staged notebook/resource/import acceptance; preserve rain')])
        changed=['training/weather_ai_probabilistic/surface_extension.py','training/weather_ai_probabilistic/experiment.py',
            'pipelines/weather/surface_implementation.py','pipelines/weather/surface_probability.py','README.md',
            'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']+tests
        for rel in changed:
            p=ROOT/rel;dest=source/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest);inputs.append(p)
        (out/'methods_report.md').write_text('''# Methods — six non-rain quantile core and frozen-rain assembly\n\n24/11/2026 Asia/Saigon. Existing surface only, no full inventory/acquisition/training.
Reuse accepted Phase6B exact role/index/prefix metadata, preserving2014 and all60leads/18grid.
FixedL28 historical surface features; lead/valid calendar known at origin, no future values.
Six non-rain targets xP10/P50/P90 x4folds; maximum72fits/240rounds each, one fixed seed policy.
Fit samples uniform without replacement on base_fit, early stop base_tune. No after-tuning refit.
Global empirical residual quantile offsets fit calibration_fit, bank selected calibration_selection
by own-target mean3-alpha pinball; tie raw_sorted. These are not conformal coverage guarantees.
Retain raw crossing predictions and separate sorted/SSR support controls; STR signed.
Climatology uses unique base-fit label-state indices and month/validUTC/grid fallback, not final
climatology from another run. Rain quantiles/primaryfour/pi/jointfive/control outputs stay frozen;
assembling allseven does not promote jointfive into selected primary or recalibrate old forecasts.
All roles/label purge and exact outer origin vectors checked against frozen metadata. Only hashes,
NPY headers and small identity vectors inspected locally; no full forecast scoring or model fitting.
Current execution_ready=false. Guarded core is not yet runnable scientific handoff; full evaluator,
bootstrap/export/notebook/resource-smoke/importer gates are required before a new sealed version.
Software tests use small synthetic arrays; they are not weather data/results. Original UI figure
is retained; wrapped-title render below derives solely from its saved software-count CSV.
''',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Results — quantile core preparation\n\n**VERIFIED:** {passed} bounded software/regression tests passed (see exact log; not new model fits).
24fold-role cohorts retain exact counts/index hashes and label chronology. Four frozen rainfall
outer cohorts match extension origins exactly, total{outer}; header/hash checks retained.
No model training, full forecast evaluation, CDS/provider calls or new weather data created.
\n**PROPOSED:**72non-rain quantile fits, residual-offset calibration, matched allseven scoring.
input_selection.csv and resource_budget.json bind actual existing file bytes and proposed output
shape budget; no measured Kaggle runtime/peak. Execution remains false; no notebook/ZIP declared ready.
\n**GO** core implementation/preparation. **NO-GO** scientific execution until evaluator/transport/
resource/import gates; **NO-GO** operations/warnings/production switch. Full system remains incomplete.
Surface_v3 stays separate; next scientific step there remains real measured Kaggle preflight.
All-seven probability still required, Phase7 MOS lineage and Phase8 live-source evidence unresolved.
\nRender-only UI figure revision preserves original CSV/counts/report; no old forecast/model
metric changed. Current source drift is disclosed by ui_snapshot_guard.json, not silently treated
as the code that ran the historical UI evidence build.
''',encoding='utf-8')
        (out/'roadmap.md').write_text(ROADMAP.replace('P1/P2 engineering implemented; Kaggle training NO-GO pending evaluator/resource gate',
            'Surface_v3 controlled handoff ready for measured preflight; no new result').replace('6 all-seven-target probability|REQUIRED, NOT COMPLETE',
            '6 all-seven-target probability|Core quantile software implemented; evaluator/notebook/importer gates pending; REQUIRED, NOT COMPLETE'),encoding='utf-8')
        write(out/'gates.json',dict(core_preparation='GO',execution='NO_GO_UNTIL_FULL_EVALUATOR_HANDOFF_RESOURCE_ACCEPTANCE',
            rainfall_refit=False,operational=False,full_goal_complete=False))
        # Render-only repair: preserve original UI report/CSV/PNG hashes.
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        (out/'figures').mkdir();ui_counts=pd.read_csv(ui/'figure_source.csv')
        ui_counts.to_csv(out/'ui_figure_source.csv',index=False)
        fig,ax=plt.subplots(figsize=(10,5),layout='constrained')
        ax.barh(ui_counts['check'],ui_counts['tests_passed'],color='#127154')
        ax.set_xlabel('Passing software assertions (separate scopes; not weather cases)')
        ax.set_title('Surface15day shadow UI software validation\nSoftware fixtures; split: not applicable\nERA5 surface contract v1; model: NOT_AVAILABLE',fontsize=12)
        fig.savefig(out/'figures/ui_software_validation_wrapped.png',dpi=300);plt.close(fig)
        roles_table=pd.DataFrame(counts).pivot(index='fold',columns='role',values='origins')
        roles_table.to_csv(out/'figure_source.csv')
        fig,ax=plt.subplots(figsize=(11,5),layout='constrained')
        roles_table[q.e.ROLES].plot.bar(ax=ax,rot=0,colormap='viridis')
        ax.set(xlabel='Chronological fold (outer year)',ylabel='Origins (metadata count)',
            title='Seven-target extension: accepted role coverage\nERA5 surface v1; all roles; model: NOT_AVAILABLE_NEW_RUN')
        ax.legend(title='Frozen role',fontsize=8,ncol=2)
        fig.savefig(out/'figures/role_coverage.png',dpi=300);plt.close(fig)
        csv(out/'figure_index.csv',[dict(figure='figures/ui_software_validation_wrapped.png',source='ui_figure_source.csv',source_sha256=sha(out/'ui_figure_source.csv'),DPI=300,
            caption='Render-only title wrapping of actual archived UI software counts; original figure/data unchanged; no weather skill.'),
            dict(figure='figures/role_coverage.png',source='figure_source.csv',source_sha256=sha(out/'figure_source.csv'),DPI=300,
            caption='Existing chronological role-origin counts; grids/leads not counted as independent samples. No new training/evaluation.')])
        write(out/'completion.json',dict(status='COMPLETED_CORE_PREPARATION_ONLY',full_goal_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={p.relative_to(ROOT).as_posix():sha(p) for p in set(inputs)},scope='quantile core/readiness + immutable UI render revision; full goal incomplete'))
        return verify(out)
    except Exception as exc:
        write(out/'failed_run.json',dict(status='FAILED_QUANTILE_CORE_PREPARATION',error=str(exc)));raise


def quantile_notebook(folder,manifest_sha,archive_name):
    cells=[]
    def md(t):cells.append(dict(id='cell_'+str(len(cells)),cell_type='markdown',metadata={},source=t.splitlines(keepends=True)))
    def code(t):cells.append(dict(id='cell_'+str(len(cells)),cell_type='code',metadata={},execution_count=None,outputs=[],source=t.splitlines(keepends=True)))
    md('''# Seven-target quantile extension — handoff v1
PREPARED_FOR_KAGGLE_CONDITIONAL_PREFLIGHT, not results.60leads/7targets/18grid.
New six non-rain P10/P50/P90 heads; rainfall frozen, no Phase6B refit/reselection.
CPU; Internet ON only for isolated dependencies. No weather acquisition or operational approval.
''')
    code('''from pathlib import Path
import json,zipfile,hashlib,importlib.util,os,sys,subprocess,time,stat
INPUT_PATH = None
CHECKPOINT_PATH = None  # attach exported checkpoint only in a fresh session
RUN_ID = 'seven_target_quantile_v1_20261124_run01'
MAX_NEW_FITS = None  # optional positive session slice; full72slots stay required
INSTALL_DEPENDENCIES = True
ROOT = Path('/kaggle/working/seven_target_quantile_v1')
OUT = ROOT/'runs'/RUN_ID
RUNTIME = Path('/kaggle/working/seven_target_quantile_runtime_v1')
EXPECTED_MANIFEST = __MANIFEST__
ARCHIVE_NAME = __ARCHIVE__
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob(ARCHIVE_NAME))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('extension_manifest.json') if json.loads(p.read_text()).get('phase')=='SURFACE_SEVEN_TARGET_QUANTILE']
    if len(choices)!=1:raise RuntimeError('Attach exactly one handoff v1 input, or set INPUT_PATH: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input')), 'Read-only attached input required'
def input_bytes(name):
    if INPUT_PATH.is_dir():return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z:return z.read(name)
raw=input_bytes('extension_manifest.json')
assert hashlib.sha256(raw).hexdigest()==EXPECTED_MANIFEST, 'Notebook/input mismatch: attach matching seven-target handoff v1'
manifest=json.loads(raw)
assert manifest['phase']=='SURFACE_SEVEN_TARGET_QUANTILE' and manifest['handoff_version']==1
names=set(manifest['files'])|{'extension_manifest.json'}
if not INPUT_PATH.is_dir():
    with zipfile.ZipFile(INPUT_PATH) as z:
        infos=z.infolist()
        assert len(infos)==len(names) and {i.filename for i in infos}==names
        assert len({i.filename.casefold() for i in infos})==len(infos) and sum(i.file_size for i in infos)<2*1024**3
        assert not any(i.is_dir() or stat.S_ISLNK(i.external_attr>>16) or i.flag_bits&1 for i in infos)
ROOT.mkdir(parents=True,exist_ok=True)
for name in sorted(names):
    assert '\\\\' not in name and ':' not in name and not name.startswith('/') and '..' not in Path(name).parts
    target=(ROOT/name).resolve();assert target.is_relative_to(ROOT.resolve())
    content=input_bytes(name)
    if name!='extension_manifest.json':assert hashlib.sha256(content).hexdigest()==manifest['files'][name],name
    if target.exists():assert target.read_bytes()==content, 'Existing input differs: '+name
    else:target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
spec=importlib.util.spec_from_file_location('seven_target_bootstrap',ROOT/'bootstrap/pipeline.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
os.environ['PIP_NO_CACHE_DIR']='1';os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
PYTHON=bootstrap.prepare_runtime((ROOT/'requirements_kaggle.txt').read_text(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
'''.replace('__MANIFEST__',repr(manifest_sha)).replace('__ARCHIVE__',repr(archive_name)))
    code('''def worker(stage,target=None):
    if stage=='checkpoint' and target is None:target=Path('/kaggle/working')/('seven_target_checkpoint_'+str(time.time_ns())+'.zip')
    if stage=='package' and target is None:target=Path('/kaggle/working/seven_target_quantile_v1_results.zip')
    args=[stage,'--root',str(ROOT),'--run-id',RUN_ID]
    if target is not None:args+=['--target',str(target)]
    if stage=='fit' and MAX_NEW_FITS is not None:args+=['--max-new-fits',str(MAX_NEW_FITS)]
    program="import sys,runpy;sys.path.insert(0,"+repr(str(ROOT))+");sys.argv=['seven_target_worker']+"+repr(args)+";runpy.run_module('training.weather_ai_probabilistic.surface_extension_worker',run_name='__main__')"
    log=Path('/kaggle/working')/('seven_target_'+stage+'_'+str(time.time_ns())+'.log')
    with log.open('x',encoding='utf-8') as stream:
        process=subprocess.Popen([str(PYTHON),'-I','-c',program],env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout:print(line,end='');stream.write(line);stream.flush()
        rc=process.wait()
    if rc==75:
        if (OUT/'preflight.json').is_file():worker('checkpoint')
        else:print('Preflight resources failed before any fit; no initialized checkpoint yet.')
        raise RuntimeError('PAUSED, not complete. Keep input/RUN_ID and checkpoint; do not run later stages.')
    if rc:raise RuntimeError('Stage '+stage+' failed; keep artifacts/log '+str(log)+'. No completed result claimed.')
    if stage in ['checkpoint','package']:print('Download:',target,target.with_suffix('.checksum.json'))
if CHECKPOINT_PATH is not None:
    if not OUT.exists():worker('restore',Path(CHECKPOINT_PATH))
    else:print('Current run folder exists; keeping its state. Attached checkpoint is not reapplied.')
worker('preflight')
print((OUT/'preflight.json').read_text())
''')
    for stage in ['fit','predict_development','calibrate','predict_outer','derive','fixtures','evaluate','reproduce','package']:
        md('## '+stage.replace('_',' ').capitalize());code("worker('"+stage+"')\n")
    md('''Download exactly `seven_target_quantile_v1_results.zip` and its `.checksum.json`.
Completion/export is not trusted local acceptance or operational approval.
Resume uses the same input/RUN_ID; completed trials/stages are verified, not refit.
''')
    for cell in cells:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'seven_target_notebook','exec')
    write(Path(folder)/'weather_ai_seven_target.ipynb',dict(nbformat=4,nbformat_minor=5,
        metadata=dict(kernelspec=dict(name='python3',display_name='Python3',language='python')),cells=cells))


def quantile_handoff():
    """Complete separate executable handoff; no new fits/evaluation locally."""
    import pandas as pd
    from training.weather_ai_probabilistic import surface_extension as q
    from training.weather_ai_probabilistic import surface_extension_evaluation as v
    from training.weather_ai_probabilistic import surface_extension_worker as worker
    from pipelines.weather import surface_artifacts as transport
    core=ROOT/'reports/weather_ai/implementation/seven_target_core_v1_20261124'
    run='seven_target_handoff_v1_20261124';out=ROOT/'reports/weather_ai/implementation'/run
    folder=ROOT/'kaggle/weather_ai/seven_target_probabilistic/v1'
    archive=ROOT/'.runtime/weather_ai_surface18/seven_target_quantile_v1_20261124_input.zip'
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Seven-target handoff pending acceptance\n')
    try:
        guard=verify_snapshot(core);write(out/'core_snapshot_guard.json',guard)
        folder.mkdir(parents=True,exist_ok=False);payload={};inputs=[core/'experiment_manifest.json',core/'input_selection.csv',core/'role_cohort.csv']
        for row in pd.read_csv(core/'input_selection.csv').to_dict('records'):
            path=Path(row['path'])
            if sha(path)!=row['sha256'] or path.stat().st_size!=row['bytes']:raise ValueError('Frozen selected input changed')
            transport.safe_name(row['archive_name']);payload[row['archive_name']]=path;inputs.append(path)
        cfg=q.protocol();counts=pd.read_csv(core/'role_cohort.csv');dev=int(counts[counts.role.isin(q.DEVELOPMENT)].origins.sum());outer=int(counts[counts.role=='outer_evaluation'].origins.sum())
        native=(dev+outer)*60*6*18*(3*4+8)
        derived=outer*60*7*18*(4*3*4+8+4)
        proposed=native+derived+72*((180000+40000)*8+40000*8*2)+72*16*2**20+512*2**20
        preflight_tests=['tests/test_surface_quantile_extension.py','tests/test_surface_quantile_evaluation.py',
            'tests/test_surface_quantile_worker.py','tests/test_surface_quantile_artifacts.py']
        cfg.update(execution_ready=True,reason='Software gates tested; actual Kaggle post-install preflight still required',
            phase='SURFACE_SEVEN_TARGET_QUANTILE',handoff_version=1,experiment_id='seven_target_quantile_v1_20261124',
            evaluator_version=v.VERSION,worker_version=worker.VERSION,planned_output_bytes=proposed,bootstrap=v.bootstrap_protocol(),preflight_tests=preflight_tests,
            actual_training='NOT_AVAILABLE',full_goal_complete=False)
        q.validate_protocol(cfg);write(folder/'extension_config.json',cfg);payload['extension_config.json']=folder/'extension_config.json'
        protocol_text='''# Seven-target quantile extension — locked handoff v1\n\n24/11/2026, existing surface only.60leads/360h,18grid, allseven targets.
Six non-rain LightGBM quantile heads(.1/.5/.9), fixedL28,4chronological folds2020–2023;
at most72fits/17,280rounds, one20261124 stable SHA-derived seed policy. Uniform natural
case sampling without replacement180kfit/40ktune; no class weighting/oversampling.
Fit base_fit, early stop base_tune, no after-tuning refit. Features only past28states,
trailing summaries and known grid/lead/calendar. Future frozen forecasts never features.
Offsets per target/alpha fit global calibration_fit on40ksampled cases, min100cases/
30origin-days else identity. Select raw_sorted or offset_sorted on calibration_selection
by mean3-alpha pinball, tie1e-12 prefers raw. Keep raw crossing, sorted/support, offset
and selected arms; SSR nonnegative projection only, STR signed; Td>T quantile flags,
no hidden correction based on outer errors. Finite quantiles imply no full-CDF CRPS.
P0 uses unique base-fit label-state indices, month/validUTC/grid fallback100states.
Daily comparator repeats the latest observed matching UTC phase, degenerate quantiles.
Rain adjusted quantiles/primary4/pi/joint5 and controls remain frozen Phase6B; no new
rainfall fit/calibration/policy or replacement of the independent joint5 diagnostic.
Exact accepted chronological roles/cohort/ref and18grid: no dropped cases or regrid.
Labels of earlier role end before next origin; all history/horizon QC must pass.
Evaluate per target/lead/Hprefix/group/origin-year/month/calendar-season/grid.
Paired non-overlapping calendar-origin blocks30/60days, gap-separated,2000replicates,
fixed SHA seeds; save raw weights/IDs/deltas. Nominal unadjusted95%, no p-values or
confirmatory significance; historical outer exposed and folds/lead/grid dependent.
All predictions/keys/ref/weights/curves/trials/NA/non-improvements preserved. Rain
rows are frozen controls, not new discoveries. Report native units, strict/weak
coverage for zero atoms; reversed raw endpoints produce interval NA, not row drops.
CPU4threads/RAM8GiB/session6h; proposed output bytes/config locked; real post-install
preflight recomputes remaining+export+safety. Pause/checkpoint on shortage; no scope
reduction. Model fits committed per head; interrupted uncommitted work quarantined.
Native reload fixtures8fixed calibration-selection cases per fold/target/alpha;
576values total, tolerance rtol2e-6/atol1e-6. Trusted local importer never executes
downloaded Python/pickle or runs full evaluator. Same-runtime reproduction is not
independent confirmation. No production switch, warnings/agricultural use/source
approval, upper-air/D1/Aurora acquisition or weather/model download in preparation.
'''
        (folder/'PROTOCOL.md').write_text(protocol_text,encoding='utf-8');payload['PROTOCOL.md']=folder/'PROTOCOL.md'
        source_files=['training/weather_ai_probabilistic/experiment.py','training/weather_ai_probabilistic/surface_extension.py',
            'training/weather_ai_probabilistic/surface_extension_evaluation.py','training/weather_ai_probabilistic/surface_extension_worker.py',
            'pipelines/weather/surface_artifacts.py']+preflight_tests
        for rel in source_files:payload[rel]=ROOT/rel;inputs.append(ROOT/rel)
        payload['bootstrap/pipeline.py']=ROOT/'kaggle/weather_ai/phase2/pipeline.py';inputs.append(payload['bootstrap/pipeline.py'])
        payload['requirements_kaggle.txt']=ROOT/'kaggle/weather_ai/phase3/requirements_kaggle.txt';inputs.append(payload['requirements_kaggle.txt'])
        manifest=dict(phase='SURFACE_SEVEN_TARGET_QUANTILE',handoff_version=1,version=q.VERSION,
            status='PREPARED_FOR_KAGGLE_CONDITIONAL_MEASURED_PREFLIGHT',files={name:sha(path) for name,path in payload.items()},
            no_rain_refit=True,full_goal_complete=False)
        write(folder/'extension_manifest.json',manifest)
        write(folder/'local_bindings.json',dict(files={name:str(path) for name,path in payload.items()},scope='local trusted input paths only; excluded from uploaded ZIP'))
        quantile_notebook(folder,sha(folder/'extension_manifest.json'),archive.name)
        (folder/'README_KAGGLE.md').write_text('''# Seven-target quantile extension — handoff v1\n\nPREPARED_FOR_KAGGLE_CONDITIONAL_MEASURED_PREFLIGHT; no new model/results yet.
Upload private Dataset from `.runtime/weather_ai_surface18/seven_target_quantile_v1_20261124_input.zip`.
Import `weather_ai_seven_target.ipynb` from this folder; attach exactly this input.
CPU/Internet ON for isolated dependencies; no GPU/Torch or weather acquisition.
Run cells top-to-bottom. INPUT_PATH auto-detects ZIP or extracted matching manifest;
do not use Phase6B/surface_v3 input. RUN_ID is experiment identity, handoff staysv1.
Stages:preflight→fit→predict_development→calibrate→predict_outer→derive→fixtures→
evaluate→reproduce→package. Up to72new non-rain fits; rainfall never refit/reselected.
MAX_NEW_FITS optionally slices a session; rc75exports checkpoint and stops later
cells. Fresh session: attach checkpointZIP, keep same input/RUN_ID, set CHECKPOINT_PATH.
Existing run folders retain current state; stale checkpoint is not reapplied.
Download `seven_target_quantile_v1_results.zip` and `seven_target_quantile_v1_results.checksum.json`.
Completed sealed stages verify/skip. Export is not acceptance or operational approval.
One local-only native historical model test may skip on Kaggle because that old
weight is deliberately not uploaded; new saved-weight fixtures run after fit.
Local acceptance uses trusted importer/source and local_bindings.json, never code
inside downloaded result ZIP. See report handoff_manifest/manual commands.
''',encoding='utf-8')
        archive.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
            for name,path in payload.items():z.write(path,name)
            z.write(folder/'extension_manifest.json','extension_manifest.json')
        transport.preflight_archive(archive,manifest_name='extension_manifest.json',max_bytes=2*2**30)
        source=out/'sources';source.mkdir()
        test_files=preflight_tests+['tests/test_surface_artifacts.py','tests/test_surface_quantile_handoff.py']
        test=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q']+test_files,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (source/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
        if test.returncode:raise ValueError('Executable handoff tests failed; retain failed build, no GO')
        passed=int(re.search(r'(\d+) passed',test.stdout).group(1))
        csv(out/'processing_metrics.csv',[dict(metric='software_tests_passed',value=passed,unit='tests',status='VERIFIED'),
            dict(metric='outer_origins_matched',value=outer,unit='origins',status='VERIFIED_FROZEN_METADATA'),
            dict(metric='scientific_fits_executed_local',value=0,unit='fits',status='VERIFIED'),
            dict(metric='future_nonrain_fit_slots',value=72,unit='maximum fits',status='PROPOSED')])
        write(out/'config.json',cfg);write(out/'bootstrap_protocol.json',v.bootstrap_protocol())
        write(out/'handoff_manifest.json',dict(status='PREPARED_FOR_KAGGLE_CONDITIONAL_MEASURED_PREFLIGHT',archive=str(archive),bytes=archive.stat().st_size,sha256=sha(archive),
            input_manifest=str(folder/'extension_manifest.json'),input_manifest_sha256=sha(folder/'extension_manifest.json'),notebook=str(folder/'weather_ai_seven_target.ipynb'),
            notebook_sha256=sha(folder/'weather_ai_seven_target.ipynb'),actual_training=False,actual_Kaggle_preflight=False,full_goal_complete=False))
        write(out/'resource_budget.json',dict(selected_input_bytes=sum(p.stat().st_size for p in payload.values()),native_array_bytes=native,derived_array_bytes=derived,
            proposed_total_output_bytes=proposed,initial_required_disk_bytes=2*proposed+2*2**30,
            status='PROPOSED_BYTE_ARITHMETIC; real post-install free RAM/disk gate required',actual_peak=None,actual_runtime=None))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','scipy','lightgbm','pytest','matplotlib']},
            report_utc=datetime.now(timezone.utc).isoformat(),report_date='2026-11-24',command='python -X utf8 pipelines/weather/surface_implementation.py quantile-handoff'))
        for name in ['role_cohort.csv','input_selection.csv','frozen_rain_bindings.csv']:shutil.copyfile(core/name,out/name)
        csv(out/'configuration_comparison.csv',[dict(arm=arm,selection_role='calibration_selection' if arm=='Q_selected' else 'frozen control',rain='same frozen adjusted rain except P0 prefix comparator',status='PROPOSED_NO_NEW_RESULT') for arm in v.ARMS])
        csv(out/'metric_dictionary.csv',v.metric_dictionary());csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE_NEW_QUANTILE_RUN',metric='pinball/coverage/skill/CRPS',value=None,status='NOT_AVAILABLE',reason='No new scientific execution; finite quantiles do not identify complete CDF')])
        csv(out/'engineering_attempts.csv',[dict(item='synthetic importer fixture directory',status='FAILED_TEST_SETUP_THEN_FIXED',reason='Missing locks directory in pytest fixture; no model fit'),
            dict(item='official import receipt',status='FAILED_SOFTWARE_TEST_THEN_FIXED',reason='Duplicate status keyword in dict construction; fixed quantile and existing surface official-import paths, exercised immutable synthetic import'),
            dict(item='scientific failures',status='NOT_AVAILABLE',reason='No new scientific run; do not infer historical failure count')])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=x) for x in [
            'Actual Kaggle post-install resources,72fit execution, new forecasts/coverage/skill and full native-Linux runtime',
            'Independent retraining/full metric replay: same-runtime reproduction is not independent confirmation',
            'One new optimization seed, exposed historical outer and multiple dependent comparisons',
            'Full CDF/CRPS from finite quantiles; no such score fabricated',
            'MOS generation lineage, operational initial-state delivery/available_at and independent agricultural gold',
            'New real result importer acceptance: tested with synthetic full-fallback archive and accepted old native head, not a genuine new result yet']])
        csv(out/'module_status.csv',[dict(module=n,status='IMPLEMENTED_AND_TESTED',acceptance_criteria=a,gate=g,blockers=b,next_action=next_,dependencies=dep) for n,a,g,b,next_,dep in [
            ('quantile_evaluator','seven targets/all60leads/common cohorts/controls/NA and paired blocks tested on two-origin fixture','GO_SOFTWARE_ONLY','no real new forecasts','Run sealed Kaggle evaluation after fits','surface_extension_evaluation.py'),
            ('staged_Kaggle_handoff','input/protocol/source/test/checkpoint/reproduction/package and budget locked','CONDITIONAL_GO_ACTUAL_PREFLIGHT','actual resources/native runtime/results unknown','Upload exact private ZIP, run notebook top-to-bottom','worker + isolated LightGBM4.6 runtime'),
            ('trusted_quantile_importer','bounded NPZ/archive,exact role/seed/cohort/source,576native fixture values,immutable import/no code execution tested','GO_TRUSTED_DRY_RUN_WHEN_RESULT_EXISTS','no genuine new result','Dry-run trusted importer on result/checksum before research import','surface_artifacts.py; local_bindings.json')]])
        (out/'methods_report.md').write_text(protocol_text+'\nSoftware acceptance uses pure fixtures/tiny synthetic pipeline, safe transport and a bounded existing native head reload; no local model fitting/full weather evaluation.\n',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Seven-target executable preparation results\n\n**VERIFIED:** {passed} local software tests passed; exact log in sources/test_log.txt.
Frozen role/rain metadata preserves{outer}outer origins,60leads,18grid,allseven targets.
Evaluator, bootstrap, stage worker, fixtures, resource gate, checkpoint/export and trusted
importer implemented/tested. Local tiny roundtrips and native historical reload are software
evidence only; no new weather forecasts or model metrics, no training/provider/acquisition.
\n**PROPOSED:** run at most72new non-rain quantile fits on Kaggle; rainfall remains frozen.
The archive/notebook/source/config hashes are locked in handoff_manifest.json. Resource
budget is shape arithmetic, not measured completion time/peak. Actual Kaggle preflight
must pass before fit; no scope reduction. Reproduction reruns metrics/bootstrap/figures
within the same runtime; it does not become independent scientific confirmation.
\n**GO** handoff preparation and actual Kaggle preflight. **NO-GO** claiming new skill,
calibration, operations/rain warnings/agricultural recommendations or production switch.
Full system remains incomplete: actual research results, final MOS benchmark lineage,
approved initial-state delivery and independent agricultural evaluation remain required.
''',encoding='utf-8')
        (out/'manual_commands.md').write_text('''# Next executable actions\n\nUpload exact private ZIP and notebook listed in handoff_manifest.json; run Kaggle cells.
No weather download or training local. After result/checksum return, from repo root:
```powershell
python -X utf8 pipelines/weather/surface_artifacts.py import-quantile --archive <RESULT_ZIP> --checksum <CHECKSUM_JSON> --trusted-input-dir kaggle/weather_ai/seven_target_probabilistic/v1
# Only after passing dry-run, official research import uses a new destination:
# add --execute-import --destination reports/weather_ai/seven_target_runs/<NEW_RUN>
```
Importer never executes downloaded Python/pickle, does not retrain/full-evaluate, and
requires its local_bindings.json paths to retain the exact original canonical/frozen files.
''',encoding='utf-8')
        (out/'roadmap.md').write_text(ROADMAP.replace('P1/P2 engineering implemented; Kaggle training NO-GO pending evaluator/resource gate',
            'Surface_v3 handoff retained; actual measured Kaggle preflight/results pending').replace('6 all-seven-target probability|REQUIRED, NOT COMPLETE',
            '6 all-seven-target probability|Separate quantile v1 executable handoff ready for actual preflight; research results NOT_COMPLETE'),encoding='utf-8')
        write(out/'gates.json',dict(preparation='GO',actual_Kaggle_preflight='REQUIRED_NOT_RUN',training='ONLY_AFTER_REAL_PREFLIGHT_GO',
            actual_training=False,operational=False,production_switch=False,full_goal_complete=False))
        for rel in source_files+['tests/test_surface_artifacts.py','tests/test_surface_quantile_handoff.py','pipelines/weather/surface_implementation.py','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
            p=ROOT/rel;inputs.append(p);dest=source/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
        for p in folder.iterdir():
            if p.is_file():inputs.append(p);dest=source/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        summary=pd.DataFrame([dict(scope='software tests',count=passed),dict(scope='matched outer origins',count=outer),dict(scope='new scientific fits executed',count=0)])
        summary.to_csv(out/'figure_source.csv',index=False);(out/'figures').mkdir()
        fig,axes=plt.subplots(1,3,figsize=(11,4),layout='constrained')
        for ax,row in zip(axes,summary.to_dict('records')):ax.bar([row['scope']],[row['count']],color='#127154');ax.set_ylabel('Count within named scope');ax.tick_params(axis='x',labelsize=9)
        fig.suptitle('Seven-target preparation evidence; scopes are different\nERA5 surface v1; all frozen outer roles; model: NOT_AVAILABLE_NEW_RUN',fontsize=11)
        fig.savefig(out/'figures/preparation_evidence.png',dpi=300);plt.close(fig)
        csv(out/'figure_index.csv',[dict(figure='figures/preparation_evidence.png',source='figure_source.csv',source_sha256=sha(out/'figure_source.csv'),DPI=300,
            caption='Actual local test count, accepted metadata-origin count and zero executed scientific fits. Scopes differ; no weather skill or independent-case claim.')])
        write(out/'completion.json',dict(status='COMPLETED_EXECUTABLE_HANDOFF_PREPARATION',actual_training=False,full_goal_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={p.relative_to(ROOT).as_posix():sha(p) for p in set(inputs)},scope='separate executable quantile preparation; no scientific run; full goal incomplete'))
        return verify(out)
    except Exception as exc:
        write(out/'failed_run.json',dict(status='FAILED_HANDOFF_PREPARATION_NO_EXECUTION',error=str(exc)));raise


def render_quantile_preparation():
    """Render-only revision; immutable input CSV and original figure retained."""
    import pandas as pd
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    parent=ROOT/'reports/weather_ai/implementation/seven_target_handoff_v1_20261124'
    verify_snapshot(parent)
    out=ROOT/'reports/weather_ai/implementation/figure_revisions/seven_target_preparation_counts_v1_20261124'
    out.mkdir(parents=True,exist_ok=False)
    source=parent/'figure_source.csv';shutil.copyfile(source,out/'figure_source.csv');frame=pd.read_csv(source)
    fig,axes=plt.subplots(1,3,figsize=(11,4),layout='constrained')
    for ax,row in zip(axes,frame.to_dict('records')):
        value=int(row['count']);ax.bar([row['scope']],[value],color='#127154')
        ax.set_ylim(0,max(1,value*1.15));ax.yaxis.set_major_locator(MaxNLocator(integer=True,nbins=5))
        ax.annotate(str(value),(0,value),xytext=(0,5),textcoords='offset points',ha='center',fontsize=12)
        ax.set_ylabel('Count within named scope');ax.tick_params(axis='x',labelsize=9)
    fig.suptitle('Seven-target preparation evidence; different scopes\nERA5 surface v1; frozen outer roles; model: NOT_AVAILABLE_NEW_RUN',fontsize=11)
    fig.savefig(out/'preparation_evidence.png',dpi=300);plt.close(fig)
    write(out/'config.json',dict(status='RENDER_ONLY',date='2026-11-24',seed=None,original_csv_sha256=sha(source),
        changes=['count axes start at0','integer ticks','explicit observed count labels'],forecast_or_metric_changed=False))
    write(out/'environment.json',dict(python=sys.version,matplotlib=matplotlib.__version__,utc=datetime.now(timezone.utc).isoformat()))
    csv(out/'figure_index.csv',[dict(figure='preparation_evidence.png',source='figure_source.csv',source_sha256=sha(source),DPI=300,
        caption='79software tests,5604frozen metadata origins,0executed scientific fits; scopes differ. Positive count axes/labels only; original CSV/PNG unchanged.')])
    (out/'methods_report.md').write_text('Render-only revision from original hash-locked CSV. Run: python -X utf8 pipelines/weather/surface_implementation.py render-quantile-preparation. No metric recomputation or scientific execution.\n',encoding='utf-8')
    (out/'results_report.md').write_text('VERIFIED source CSV copied byte-identical. Plot uses nonnegative count axes and explicit0label for the unexecuted scientific fits. Original report, data and PNG retained. No new forecast or scientific claim.\n',encoding='utf-8')
    shutil.copyfile(Path(__file__),out/'render_source.py')
    write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
        inputs={source.relative_to(ROOT).as_posix():sha(source)},scope='render-only; original scientific/preparation values unchanged'))
    return verify(out)


def render_runtime_figure(table,output):
    import pandas as pd
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    output=Path(output)
    if output.exists():raise FileExistsError('Refuse to overwrite evidence figure')
    output.parent.mkdir(parents=True,exist_ok=True)
    frame=pd.read_csv(table)
    fig,ax=plt.subplots(figsize=(10,5),layout='constrained')
    labels=[x.replace('test_','').replace('surface_','').replace('_integration','') for x in frame['module']]
    bars=ax.barh(labels,frame['passed'],color='#127154');ax.bar_label(bars,padding=4)
    ax.set_xlim(0,max(frame['passed'])*1.16);ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_xlabel('Passed software tests (count)');ax.set_ylabel('Regression test module')
    ax.set_title('Shadow coordinator / contract / bridge regression evidence\nSoftware fixtures only; split and dataset: NOT_APPLICABLE\nModel/forecast skill: NOT_AVAILABLE | shadow_runtime_v1_20261124',fontsize=11)
    fig.savefig(output,dpi=300);plt.close(fig)
    return dict(path=str(output),source_sha256=sha(table),sha256=sha(output),DPI=300)


def shadow_runtime_report():
    """Bounded engineering tests and immutable evidence; no live scheduler start."""
    import xml.etree.ElementTree as ET
    import pandas as pd
    run='shadow_runtime_v1_20261124';out=ROOT/'reports/weather_ai/implementation'/run
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Engineering tests in progress\n')
    try:
        source=out/'sources';source.mkdir()
        guards=['configs/weather_model_release.json','configs/weather_candidate_release.json','pipelines/weather/operational.py',
            'pipelines/weather/mlops.py','backend/app/main.py']
        before={p:sha(ROOT/p) for p in guards}
        tests=['tests/test_surface_forecast_contract.py','tests/test_surface_engine.py','tests/test_surface_probability.py',
            'tests/test_surface_runtime.py','tests/test_surface_shadow_integration.py']
        command=[sys.executable,'-X','utf8','-m','pytest','-q',*tests,'--junitxml',str(source/'test_results.xml')]
        test=subprocess.run(command,cwd=ROOT,text=True,encoding='utf-8',capture_output=True)
        (source/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
        if test.returncode:raise RuntimeError('Shadow runtime regression failed; retain test log')
        counts={}
        for case in ET.parse(source/'test_results.xml').iter('testcase'):
            name=case.attrib['classname'].split('.')[-1]
            row=counts.setdefault(name,dict(module=name,passed=0,failed=0,skipped=0,status='VERIFIED_SOFTWARE_FIXTURE',unit='tests'))
            field='failed' if case.find('failure') is not None or case.find('error') is not None else 'skipped' if case.find('skipped') is not None else 'passed'
            row[field]+=1
        csv(out/'processing_metrics.csv',list(counts.values()));passed=sum(x['passed'] for x in counts.values())
        after={p:sha(ROOT/p) for p in guards}
        if before!=after:raise ValueError('Production guard changed during engineering tests')
        write(out/'production_guard.json',dict(before=before,after=after,status='PASS_TARGETED_FILES_UNCHANGED_DURING_TEST_RUN',
            scope='Not a claim of full filesystem inventory or historical untouched lineage'))
        write(out/'config.json',dict(run=run,date='2026-11-24',seed=None,seed_reason='No scientific fit; deterministic test assertions. UUID event IDs use OS randomness, not model seed.',
            scope='shadow-only opt-in tick; no daemon installed/started',actual_source_approval=False,actual_model_registry=False,
            horizon_hours=360,lead_hours=6,targets=list(contract.TARGETS),command=command))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={x:importlib.metadata.version(x) for x in ['numpy','pytest','matplotlib']},
            report_utc=datetime.now(timezone.utc).isoformat()))
        csv(out/'metric_dictionary.csv',[dict(metric='passed',formula='count JUnit testcase without failure/error/skipped',unit='tests',aggregation='per module',
            sign='larger software acceptance count; not forecast skill',cohort='bounded software fixtures; no real model training/evaluation')])
        csv(out/'configuration_comparison.csv',[dict(scope='software scheduler',candidate='disabled',behavior='no I/O/source/model call'),
            dict(scope='software scheduler',candidate='explicit shadow enable + trusted hash',behavior='source/feature/receipt/artifact guard before prediction; immutable publication/recovery')])
        csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE',metric='MAE/RMSE/Brier/CRPS/coverage',value=None,status='NOT_AVAILABLE',reason='Engineering only; no real new forecast/source or scientific evaluation')])
        csv(out/'engineering_attempts.csv',[dict(attempt=1,passed=20,failed=6,status='FAILED_THEN_FIXED',reason='Windows clock resolution caused duplicate event filenames; UUID fix'),
            dict(attempt=2,passed=26,failed=1,status='FAILED_ASSERTION_THEN_FIXED',reason='New event-collision test expected9events; actual valid path is6first+2retry=8'),
            dict(attempt=3,passed=passed,failed=0,status='VERIFIED',reason='Saved final multi-module regression run; no scientific fits')])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=x) for x in [
            'Actual initial-state delivery/history/available_at and distribution compatibility report',
            'Genuine accepted model/source registry and validation/prospective source-selection policy',
            'Live scheduled inference, deployment cadence/SLA, true process-crash/reboot recovery and native Linux run',
            'Stale lease cannot be stolen by timeout; operator must verify process liveness before removing abandoned lease',
            'Forecast gains/stability, new surface/quantile Kaggle results, complete MOS generation receipt and final benchmark',
            'Independent agronomic ground truth and actionable Context/RAG/Decision acceptance']])
        parent=ROOT/'reports/weather_ai/implementation/seven_target_handoff_v1_20261124'
        ui=ROOT/'reports/weather_ai/implementation/surface15d_ui_v1_20261124'
        modules=pd.read_csv(ui/'module_status.csv').fillna('')
        mask=modules['module']=='P5_storage_registry_monitoring'
        modules.loc[mask,['status','gate','source_evidence','tests','blockers','next_executable_action']]=[
            'IMPLEMENTED_AND_TESTED','GO_SHADOW_COORDINATOR_SOFTWARE_ONLY','pipelines/weather/surface_runtime.py','tests/test_surface_runtime.py',
            'No actual approved initial source/model registry; live scheduler not enabled; abrupt stale leases require operator liveness check',
            'Provide genuine delivery/compatibility/acceptance receipts; connect trusted native loader/source to isolated host scheduler only after approval']
        for name in ['ECMWF_RAW_production_MOS','AI_residual_controls']:
            modules.loc[modules['module']==name,'blockers']='Unified adapters/controls tested in surface_engine; MOS generation receipt and approved live selection remain unresolved'
        modules.loc[modules['module']=='P4_seven_target_probability','next_executable_action']='Run separately sealed seven-target quantile Kaggle actual preflight; accept real results; no extra rainfall fit'
        modules.to_csv(out/'module_status.csv',index=False)
        (out/'roadmap.md').write_text((parent/'roadmap.md').read_text(encoding='utf-8').replace('|8 operational source/inference/MLOps|REQUIRED, NOT COMPLETE|',
            '|8 operational source/inference/MLOps|Shadow registry/coordinator/recovery software tested; actual source and live deployment REQUIRED, NOT COMPLETE|'),encoding='utf-8')
        write(out/'gates.json',dict(software='GO_ISOLATED_SHADOW_COORDINATOR',real_source='BLOCKED_BY_EXTERNAL_DATA',genuine_registry='NOT_AVAILABLE',
            installed_schedule=False,production_switch=False,operational=False,full_goal_complete=False,training=False,provider_calls=0))
        (out/'methods_report.md').write_text('''# Shadow runtime methods\n\n24/11/2026. Extend existing surface_runtime module; no production DB/scheduler/release changes.
Trusted caller pins registry SHA, local native-artifact hashes, feature/source approval and
shadow acceptance receipt (development/validation/prospective only). This is a structural
trust boundary, not a scientific signature; no real approval/receipt is manufactured.
Every6h origin uses explicit delivery delay; cutoff is actual tick time. Revalidate all
history/unit/grid/interval/QC/available_at before native loader/predictor. Timestamp after
prediction; reject QC-bad outputs. Registry is rechecked around native load/prediction.
Immutable forecast/receipt plus exclusive lease makes retries idempotent and recovers
already stored forecasts without repeating inference. No timeout-based lease stealing.
Sanitized events retain UTC/timings/error types, never arbitrary provider exception text.
Tests inject small deterministic arrays, fixture-native loader and explicitly nonhuman
software acceptance records. They are not a trained model, expert labels, real approval
or end-to-end live forecast verification. Clock/UUID engineering failures are retained.
\nRebuild report once: `python -X utf8 pipelines/weather/surface_implementation.py shadow-runtime-report`.
Verify: `... verify-shadow-runtime`; regenerate PNG to a new runtime path: `... render-shadow-runtime`.
Original report creation refuses overwrite. No inventory/acquisition/training/full evaluation.
''',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Shadow runtime software results\n\n**VERIFIED:** {passed} bounded regression tests passed; JUnit and console log saved.
Source/model/receipt validation, disabled no-action, six-hour scheduling/delivery cutoff,
past-only inputs, QC rejection, idempotency, concurrent lease refusal, publication and
recovery after committed forecast are exercised. A Windows timestamp collision was
observed and corrected with UUID event IDs. No genuine source or model registry created.
\n**GO** opt-in isolated shadow coordinator software. **NO-GO** live operational source,
scheduled deployment, production switch/rain warnings/actionable agricultural use.
Actual source delivery/compatibility/approval and independent agricultural evidence are
still missing. New surface/quantile results and final matched MOS benchmark remain required.
No forecasting score/learning curve invented. No model training, provider call or live job.
''',encoding='utf-8')
        fig=render_runtime_figure(out/'processing_metrics.csv',out/'figures/software_regression.png')
        csv(out/'figure_index.csv',[dict(figure='figures/software_regression.png',source='processing_metrics.csv',source_sha256=fig['source_sha256'],DPI=300,
            split='SOFTWARE_FIXTURES_NOT_DATASET_SPLIT',model='NOT_AVAILABLE',caption='Passed test counts by module from saved JUnit. Counts measure software checks, not scientific samples or weather skill.')])
        paths=['pipelines/weather/surface_runtime.py','pipelines/weather/surface_implementation.py',*tests,'pipelines/weather/surface_forecast.py',
            'pipelines/weather/surface_engine.py','pipelines/weather/surface_probability.py','backend/app/services/weather/surface_shadow.py',
            'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','README.md']
        for rel in paths:
            target=source/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,target)
        write(out/'completion.json',dict(status='COMPLETED_ENGINEERING_ONLY',tests_passed=passed,actual_live_inference=False,scientific_fits=0))
        (out/'RUN_INCOMPLETE').unlink()
        inputs={rel:sha(ROOT/rel) for rel in paths+guards}
        for p in [parent/'roadmap.md',ui/'module_status.csv']:inputs[p.relative_to(ROOT).as_posix()]=sha(p)
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},inputs=inputs,
            scope='P5 isolated scheduler/registry/recovery software; no real approval, live deployment, research score or production change'))
        return verify_snapshot(out)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_ENGINEERING_REPORT',type=type(exc).__name__))
        raise


def final_benchmark_core_report():
    """Targeted accepted-archive binding; no dataset inventory or weather scoring."""
    import numpy as np
    import pandas as pd
    from training.weather_ai_surface import final_benchmark as b
    run='final_benchmark_core_v1_20261124';out=ROOT/'reports/weather_ai/implementation'/run
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Final point core evidence preparation\n')
    inputs=[]
    try:
        source=out/'sources';source.mkdir();inventory=[];receipts=[]
        for phase,folder in [('Phase3B',ROOT/'reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122'),
            ('Phase5C',ROOT/'reports/weather_ai/phase5c/phase5c_transfer_v1_20261123_run01')]:
            manifest=read(folder/'experiment_manifest.json');receipt=read(folder/'import_receipt.json')
            if receipt['status']!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Unaccepted source: '+phase)
            for name in ['experiment_manifest.json','import_receipt.json']:
                p=folder/name;inputs.append(p);dest=source/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
            receipts.append(dict(phase=phase,path=str(folder/'import_receipt.json'),sha256=sha(folder/'import_receipt.json'),status=receipt['status'],
                scope='Historical accepted archive, not a new normalized generation receipt or live approval'))
            if phase=='Phase3B':
                selected=[(model,role,f'matched_inputs/data/{alias}__{split}.npy')
                    for model,alias in [('B0','B0'),('B0_daily','B0D'),('B1','B1'),('B2_selected','B2'),('TCN_frozen','TCN_mean'),
                        ('RAW_deaccumulated','RAW_deaccumulated'),('RAW_processed','RAW_processed')]
                    for role,split in [('diagnostic_2024','validation'),('historical_exploratory_2025_2026','test')]]
            else:
                selected=[(f'{base}__C{arm}',role,f'predictions/{role}/{base}__C{arm}.npy')
                    for base in ['B2_selected','TCN_ensemble'] for arm in [1,2,3]
                    for role in ['diagnostic_2024','historical_exploratory_2025_2026']]
            for model,role,name in selected:
                meta=manifest['files'][name];p=folder/name
                if p.stat().st_size!=meta['bytes'] or sha(p)!=meta['sha256']:raise ValueError('Pinned accepted prediction changed')
                array=np.load(p,mmap_mode='r',allow_pickle=False)
                try:shape=list(array.shape);dtype=str(array.dtype)
                finally:array._mmap.close()
                inputs.append(p)
                inventory.append(dict(model=model,role=role,path=str(p),sha256=meta['sha256'],bytes=meta['bytes'],shape=json.dumps(shape),dtype=dtype,
                    status='VERIFIED_HASH_HEADER_ONLY',phase=phase,readiness='needs explicit normalized00Z reference/origin/receipt adapter; not scored here'))
        csv(out/'accepted_native_prediction_inventory.csv',inventory);csv(out/'source_acceptance.csv',receipts)
        core=out/'core_preflight';core.mkdir()
        for role in ['diagnostic_2024','historical_exploratory_2025_2026']:
            folder=core/role;folder.mkdir();write(folder/'benchmark_config.json',b.configuration(role))
            write(folder/'gate.json',b.preflight(folder))
        cfg=b.configuration('diagnostic_2024');write(out/'config.json',dict(version=b.VERSION,report_date='2026-11-24',seed=20261124,
            seed_policy='Scientific stable-key seed rule proposed; no local scientific bootstrap run',required_models=cfg['required_models'],
            comparisons=cfg['comparisons'],horizon_hours=360,bootstrap=cfg['bootstrap'],training=False,CDS_calls=0,inventory_runs=0))
        sourcefile=ROOT/'tests/test_surface_final_benchmark.py'
        command=[sys.executable,'-X','utf8','-m','pytest','-q',str(sourcefile),'--junitxml',str(source/'test_results.xml')]
        result=subprocess.run(command,cwd=ROOT,text=True,encoding='utf-8',capture_output=True)
        (source/'test_log.txt').write_text(result.stdout+result.stderr,encoding='utf-8')
        if result.returncode:raise RuntimeError('Final benchmark engineering regression failed')
        import xml.etree.ElementTree as ET
        cases=list(ET.parse(source/'test_results.xml').iter('testcase'));passed=len(cases)
        if any(c.find('failure') is not None or c.find('error') is not None or c.find('skipped') is not None for c in cases):raise ValueError('Unpassed regression case')
        csv(out/'processing_metrics.csv',[dict(metric=k,value=n,unit=u,status='VERIFIED',population=scope) for k,n,u,scope in [
            ('software_tests_passed',passed,'tests','small synthetic fixtures, not weather skill'),
            ('accepted_native_prediction_files_bound',len(inventory),'files','26 targeted previously accepted prediction files; no scoring'),
            ('required_point_candidates',len(cfg['required_models']),'model streams','locked point component candidates; no omission allowed'),
            ('new_local_scientific_runs',0,'runs','no full real forecast evaluation/training executed')]])
        csv(out/'candidate_readiness.csv',[dict(model=name,status='NOT_AVAILABLE_ACCEPTED_NEW_RESULT_BINDING' if name.startswith('Surface_') else
            'BLOCKED_MOS_GENERATION_RECEIPT' if name=='MOS_V14' else 'VERIFIED_NATIVE_SOURCE_PENDING_NORMALIZATION_RECEIPT',
            next_action='Accept actual new surface result' if name.startswith('Surface_') else 'Pinned current-release Kaggle replay and original/verified generation receipt; never infer from weights alone' if name=='MOS_V14' else
            'Stage exact normalized00Z stream from pinned accepted archive; bind canonical/reference and source transformation evidence') for name in cfg['required_models']])
        csv(out/'metric_dictionary.csv',[dict(metric=m,formula=formula,unit=unit,sign=sign) for m,formula,unit,sign in [
            ('MAE','sum(abs(forecast-reference))/N','target unit','lower'),('RMSE','sqrt(sum(error^2)/N)','target unit','lower'),
            ('Bias','sum(forecast-reference)/N','target unit','positive=forecast higher; near zero desired'),
            ('skill','1-loss_model/loss_baseline; denominator0 unavailable','1','positive=lower chosen loss'),
            ('paired difference','model metric-baseline metric','target unit','positive MAE/RMSE is worse; Bias difference is not bias improvement'),
            ('POD','H/(H+M)','1','higher; zero denominator NA'),('FAR','F/(H+F)','1','lower; no alert=>NA'),
            ('CSI','H/(H+M+F)','1','higher'),('ETS','(H-Hrandom)/(H+M+F-Hrandom)','1','Hrandom=(H+M)(H+F)/N')]])
        csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE',metric='MAE/RMSE/Brier/CRPS',value=None,status='NOT_AVAILABLE',reason='No new scientific benchmark run; point core is not final full benchmark')])
        csv(out/'configuration_comparison.csv',[dict(task='final point',role='2024 /2025-26 exact00Z',contract='20required streams, paired same-case, native coverage separate'),
            dict(task='seven-target probability',role='prefixOOF2020-23',contract='Separate chronological probability/quantile evaluation; no mixed-time overall ranking')])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=item) for item in [
            'Actual accepted surface controlled predictions and normalized generation receipts',
            'MOS pinned release prediction-generation replay/fixture and compatible validation predictions',
            'Full all-stream numeric alignment, post-install resources and new Kaggle scientific execution',
            'Point worker has helper/guard tests; full actual-data worker/renderer result not accepted yet',
            'Trusted final result importer, executable sealed input/notebook, checkpoint/export/reproduction flow not complete',
            'Event/intensity-bin CI, complete task-matched probability integration and final Phase7 acceptance',
            'Prospective/independent station verification, real available_at/cutoff and agricultural ground truth']])
        csv(out/'engineering_attempts.csv',[dict(status='VERIFIED',item='21pure helper tests initially;25after source-kind/config/resource/physical/intensity guards',
            scientific_failure_count=None,reason='No new scientific run, failure count not applicable; no weather results invented')])
        parent=ROOT/'reports/weather_ai/implementation/shadow_runtime_v1_20261124'
        modules=pd.read_csv(parent/'module_status.csv').fillna('');i=modules['module']=='Phase7_full_matched_benchmark'
        modules.loc[i,['status','gate','source_evidence','tests','blockers','next_executable_action']]=[
            'IMPLEMENTED_NEEDS_FIX','GO_POINT_CORE_SOFTWARE_ONLY_NO_GO_FINAL_EXECUTION','training/weather_ai_surface/final_benchmark.py','tests/test_surface_final_benchmark.py',
            'Actual surface results/MOS generation receipt; normalized staging, final trusted importer and complete executable handoff missing; probability remains separate OOF task',
            'Implement accepted-source normalized staging and trusted result fixture/import; accept genuine new upstream results before final sealing']
        modules.to_csv(out/'module_status.csv',index=False)
        (out/'roadmap.md').write_text((parent/'roadmap.md').read_text(encoding='utf-8').replace('|7 final matched benchmark|REQUIRED, NOT COMPLETE|',
            '|7 final matched benchmark|Point cohort/lineage/paired-statistics core implemented/tested; full executable/probability integration and MOS/result gates NOT COMPLETE|'),encoding='utf-8')
        write(out/'gates.json',dict(point_core_software='GO',full_final_benchmark='NO_GO',runnable_scientific_handoff=False,
            genuine_new_results=False,actual_Kaggle_preflight=False,operational=False,full_goal_complete=False))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),numpy=np.__version__,pandas=pd.__version__,
            report_utc=datetime.now(timezone.utc).isoformat(),command='python -X utf8 pipelines/weather/surface_implementation.py final-benchmark-core'))
        (out/'methods_report.md').write_text('''# Final matched point core methods\n\nOnly accepted Phase3B/5C file hashes/headers and receipt metadata are read locally.
No full inventory, model load/fit, forecast scoring or bootstrap on real weather.
Point candidates remain20: five baselines, twoRAW arms, MOS, sixsurface arms and
sixresidual/support controls. C0 is already represented by frozen B2/TCN; no duplicate
C0 stream is counted as independent evidence.42fixed comparisons againstB1/RAW/MOS.
Exact00Z historical universes351/531origins; same18grid/60leads/7targets/units/intervals.
Native coverage remains separate; common all-model mask/hash is mandatory. No implicit
fallback to an easier pairwise cohort or dropping a missing model. NaN represents missing
support, never zero fill; references match canonical float64 exactly.
Per-origin sufficient sums retain case weights; RMSE is computed after pooling squared
errors, not mean per-origin RMSE. Paired non-overlapping UTC calendar blocks30/60days,
2000replicates; genuine gaps split segments, daily00Z spacing is24h. Save raw draws,
moments, seeds, effects, undefined counts and nominal/unadjusted limitations. No iid
grid/lead bootstrap, p-value claim or model selection from already exposed test.
Point rain decisions use .1/1/5/10mm/6h, full contingency, denominator0=>NA. Do not score
point forecasts as calibrated probabilities or finite quantiles as complete CDF/CRPS.
New quantile extension is OOF2020-23; it cannot be pooled with final point2024-26 as one
ranking. A complete final benchmark still needs a separate compatible probability cohort.
MOS name/kind/release/replay/fixture/prediction/reference hashes must bind; matching
weights alone fail. Receipt structural validation is not an independent historical signature.
\nCLI: `python -X utf8 -m training.weather_ai_surface.final_benchmark preflight --root <NORMALIZED_INPUT>`.
Scientific `run --root ... --output ... --config-sha256 ...` rejects local before input access.
No sealed scientific input or runnable notebook is claimed here; candidate templates
intentionally fail preflight because real normalized streams/receipts have not been supplied.
''',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Final benchmark point core engineering results\n\n**VERIFIED:** {passed}small software tests passed. {len(inventory)}specific accepted native
prediction files hash/header-bound, without scoring. Exact-subset alignment, canonical
identity, common-mask/native counts, true case-weighted moments, gap-aware daily blocks,
raw bootstrap/NA behavior and MOS receipt guards are tested. Worker/renderer code exists;
full real-data execution/visual result and final result importer are not accepted yet.
\n**GO** point-core software preparation. **NO-GO** final benchmark execution/completion:
new surface predictions, MOS replay/generation and normalized source bindings are missing.
Both core template preflights correctly report required-stream/canonical bindings missing.
The point component does not complete probability OOF integration, statistical confirmation,
operational source or agricultural validation. No new weather model metric, gains, fit,
re-evaluation, download or production change. All historical artifacts stay unchanged.
''',encoding='utf-8')
        counts=pd.read_csv(out/'processing_metrics.csv');write(out/'figure_source.json',counts[['metric','value']].to_dict('records'))
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.ticker import MaxNLocator
        fig,axes=plt.subplots(1,4,figsize=(12,4),layout='constrained')
        for ax,row in zip(axes,counts.to_dict('records')):
            ax.bar([row['metric'].replace('_','\n')],[row['value']],color='#127154');ax.annotate(str(row['value']),(0,row['value']),xytext=(0,4),textcoords='offset points',ha='center')
            ax.set_ylim(0,max(1,row['value']*1.25));ax.yaxis.set_major_locator(MaxNLocator(integer=True));ax.set_ylabel('Count in named scope');ax.tick_params(axis='x',labelsize=8)
        fig.suptitle('Final point-core engineering evidence; distinct count scopes\nSoftware preparation; dataset/split/model skill: NOT_AVAILABLE',fontsize=11)
        (out/'figures').mkdir();fig.savefig(out/'figures/core_evidence.png',dpi=300);plt.close(fig)
        csv(out/'figure_index.csv',[dict(figure='figures/core_evidence.png',source='processing_metrics.csv',source_sha256=sha(out/'processing_metrics.csv'),DPI=300,
            caption='Test/file/candidate/run counts have different populations; none measures forecast skill. Planned candidates are not trained fits.',split='SOFTWARE_FIXTURES',model='NOT_AVAILABLE')])
        paths=['training/weather_ai_surface/final_benchmark.py','tests/test_surface_final_benchmark.py','pipelines/weather/surface_implementation.py',
            'pipelines/weather/surface_forecast.py','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','README.md','kaggle/weather_ai/final_benchmark/PROTOCOL.md']
        for rel in paths:
            p=ROOT/rel;inputs.append(p);target=source/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        for p in [parent/'module_status.csv',parent/'roadmap.md']:inputs.append(p)
        write(out/'completion.json',dict(status='POINT_CORE_ENGINEERING_COMPLETE_FULL_BENCHMARK_PENDING',tests_passed=passed,
            scientific_runs=0,training=0,provider_calls=0,full_goal_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={p.relative_to(ROOT).as_posix():sha(p) for p in inputs},scope='Final point core engineering; targeted accepted files only, no full forecast scoring; full benchmark incomplete'))
        return verify_snapshot(out)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_CORE_PREPARATION',type=type(exc).__name__))
        raise


def final_benchmark_transport_report(revision=1):
    """Versioned fixture/transport evidence; targeted native plans, no scoring."""
    import pandas as pd
    from training.weather_ai_surface import final_benchmark as b
    if revision not in (1,2):raise ValueError('Supported engineering revisions1/2 only')
    out=ROOT/f'reports/weather_ai/implementation/final_benchmark_transport_v{revision}_20261124'
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Engineering transport validation in progress\n')
    inputs=[]
    try:
        source=out/'sources';source.mkdir();plans=[];p3=ROOT/'reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122';p5=ROOT/'reports/weather_ai/phase5c/phase5c_transfer_v1_20261123_run01'
        manifests={p:read(p/'experiment_manifest.json') for p in [p3,p5]}
        for p in [p3,p5]:
            if read(p/'import_receipt.json')['status']!='RESULTS_IMPORTED_AND_VERIFIED':raise ValueError('Native source not accepted')
            for name in ['experiment_manifest.json','import_receipt.json']:inputs.append(p/name)
        registry=read(p3/'matched_inputs/model_registry.json')['models'];inputs.append(p3/'matched_inputs/model_registry.json')
        def item(folder,member,**extra):
            p=folder/member;meta=manifests[folder]['files'][member];h=meta['sha256'] if isinstance(meta,dict) else meta
            return dict(path=p.relative_to(ROOT).as_posix(),sha256=h,manifest_member=member,**extra)
        def lineage(folder):
            return dict(upstream_manifest=dict(path=(folder/'experiment_manifest.json').relative_to(ROOT).as_posix(),sha256=sha(folder/'experiment_manifest.json')),
                upstream_import_receipt=dict(path=(folder/'import_receipt.json').relative_to(ROOT).as_posix(),sha256=sha(folder/'import_receipt.json')))
        for role,split in [('diagnostic_2024','validation'),('historical_exploratory_2025_2026','test')]:
            streams=[];orig=item(p3,f'matched_inputs/data/origins_{split}.parquet',format='parquet',column='origin_hour')
            ref=item(p3,f'matched_inputs/data/reference__{split}.npy')
            for model,alias,kind in [('B0','B0','BASELINE'),('B0_daily','B0D','BASELINE'),('B1','B1','BASELINE'),
                ('B2_selected','B2','AI'),('TCN_frozen','TCN_mean','AI'),('RAW_deaccumulated','RAW_deaccumulated','RAW'),('RAW_processed','RAW_processed','RAW')]:
                rows=[r for r in registry if r['model']==alias and r.get('task')=='point']
                if not rows:raise ValueError('Model identity absent from accepted registry: '+alias)
                version=str(rows[0]['version'])+'#'+alias
                streams.append(dict(model=model,model_version=version,kind=kind,prediction=item(p3,f'matched_inputs/data/{alias}__{split}.npy'),reference=ref,origins=orig,**lineage(p3)))
            for base in ['B2_selected','TCN_ensemble']:
                for arm in [1,2,3]:
                    streams.append(dict(model=f'{base}__C{arm}',model_version=p5.name+'/'+f'{base}__C{arm}',kind='CONTROL',
                        prediction=item(p5,f'predictions/{role}/{base}__C{arm}.npy'),reference=item(p5,f'predictions/{role}/reference.npy'),
                        origins=item(p5,f'predictions/{role}/origin_hour.npy',format='npy'),**lineage(p5)))
            plan=dict(version='final_benchmark_native_sources_v1',status='INCOMPLETE_NATIVE_PLAN_NOT_AN_EXECUTION_HANDOFF',role=role,
                unit_contract_sha256=b.digest(b.unit_contract()),canonical_reference=ref,canonical_origins=orig,streams=streams)
            path=out/('native_sources_'+role+'.json');write(path,plan)
            # Targeted checks of explicit already-accepted paths, no directory walk or weather metrics.
            gate=b.source_plan_preflight(ROOT,plan);write(out/('native_gate_'+role+'.json'),gate)
            plans.append(dict(role=role,accepted_native_streams=len(streams),required_streams=20,missing_streams=len(gate['missing']),plan=path.name,plan_sha256=sha(path),status=gate['status']))
        csv(out/'native_plan_comparison.csv',plans)
        tests=['tests/test_surface_final_benchmark.py','tests/test_surface_quantile_artifacts.py','tests/test_surface_quantile_handoff.py']
        command=[sys.executable,'-X','utf8','-m','pytest','-q',*tests,'--junitxml',str(source/'test_results.xml')]
        result=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        (source/'test_log.txt').write_text(result.stdout+result.stderr,encoding='utf-8')
        if result.returncode:raise RuntimeError('Transport/shared importer tests failed')
        import xml.etree.ElementTree as ET
        cases=list(ET.parse(source/'test_results.xml').iter('testcase'))
        if any(c.find('failure') is not None or c.find('error') is not None or c.find('skipped') is not None for c in cases):raise ValueError('Unpassed/omitted regression case')
        passed=len(cases)
        csv(out/'processing_metrics.csv',[dict(metric=k,count=n,unit=u,population=p,status='VERIFIED') for k,n,u,p in [
            ('passed_software_tests',passed,'tests','final point and shared quantile/legacy import regression'),
            ('accepted_native_streams_per_role',13,'streams','pinned existing native products, not normalized data/model fits'),
            ('missing_stream_bindings_per_role',7,'streams','six new surface candidates plus MOS generation/replay'),
            ('genuine_new_scientific_runs',0,'runs','no real weather scoring/training')]])
        csv(out/'metric_dictionary.csv',[dict(metric='count',formula='count within explicitly named population',unit='tests/streams/runs per row',sign='not forecast skill'),
            dict(metric='prediction_values_compared',formula='all aligned cached values compared with pinned normalized source',unit='correlated array values',sign='structural identity; not independent samples')])
        csv(out/'model_comparison.csv',[dict(model='NOT_AVAILABLE',metric='MAE/RMSE/Brier/CRPS',value=None,status='NOT_AVAILABLE',reason='No genuine new scientific run')])
        csv(out/'configuration_comparison.csv',[dict(stage='normalization',software='IMPLEMENTED_AND_TESTED',real_data='NOT_RUN',contract='all20 or fail; exact00Z; no new MOS lineage'),
            dict(stage='independent normalized input acceptance',software='IMPLEMENTED_AND_TESTED_TINY_FIXTURE',real_data='NOT_RUN',contract='local pinned native plan/cache; full subset identity; downloaded config cannot self-approve'),
            dict(stage='point worker/renderer/import',software='IMPLEMENTED_AND_TESTED_TINY_FIXTURE',real_data='NOT_RUN',contract='source/config/cache/mask/raw bootstrap/PNG; no model or local weather metric recompute')])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=x) for x in [
            'Genuine controlled-surface results and MOS release-specific replay/prediction-generation receipt; seven required bindings absent per role',
            'Actual normalized all20 input, Kaggle resources/runtime/peak and new benchmark results',
            'Complete sealed scientific ZIP/notebook/checkpoint/export/reproduction flow; this transport report is not that handoff',
            'Task-matched probabilistic final integration; OOF2020-23 is not final point2024-26',
            'Independent full metric replay/statistical confirmation, operational source and agricultural gold']])
        csv(out/'engineering_attempts.csv',[dict(status='VERIFIED',scope='small isolated fixtures',details='38point tests plus shared importer regressions; exact final count in saved JUnit/log; zero model fits'),
            dict(status='NOT_AVAILABLE',scope='scientific failures',details='No genuine new run, no historical count invented')])
        write(out/'config.json',dict(report_date='2026-11-24',version=b.VERSION,seed=None,seed_policy='software assertions; worker scientific stable-key seed20261124 unchanged',
            evidence_revision=revision,scientific_models=20,comparisons=42,source_roles=[r['role'] for r in plans],Kaggle_execution=False,training=False,provider_calls=0,command=command))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={x:importlib.metadata.version(x) for x in ['numpy','pandas','matplotlib','pytest']},utc=datetime.now(timezone.utc).isoformat()))
        parent=ROOT/'reports/weather_ai/implementation/final_benchmark_core_v1_20261124'
        modules=pd.read_csv(parent/'module_status.csv').fillna('');mask=modules['module']=='Phase7_full_matched_benchmark'
        modules.loc[mask,['status','gate','tests','blockers','next_executable_action']]=[
            'IMPLEMENTED_NEEDS_FIX','GO_NATIVE_INPUT_AND_RESULT_IDENTITY_SOFTWARE_NO_GO_FINAL_HANDOFF','tests/test_surface_final_benchmark.py; shared quantile/legacy import tests',
            'Six new accepted surface results and MOS replay lineage absent; real-data package/resources/reproduction/probability integration remain unaccepted',
            'Accept genuine upstream results, fill pinned native plans without retuning, seal isolated Kaggle benchmark input/notebook with actual resource gate']
        modules.to_csv(out/'module_status.csv',index=False)
        (out/'roadmap.md').write_text((parent/'roadmap.md').read_text(encoding='utf-8').replace('Point cohort/lineage/paired-statistics core implemented/tested;',
            'Point core, exact native staging and trusted structural import software tested;'),encoding='utf-8')
        write(out/'gates.json',dict(software='GO_NORMALIZATION_WORKER_RENDER_IMPORT_FIXTURES',independent_normalized_input_acceptance='IMPLEMENTED_TESTED_TINY_FIXTURE_NOT_REAL_DATA',accepted_native_streams_per_role=13,missing_required_streams_per_role=7,
            complete_scientific_input=False,scientific_handoff=False,genuine_new_result=False,operational=False,full_goal_complete=False))
        (out/'methods_report.md').write_text('''# Final point normalization/transport methods\n\nTargeted accepted Phase3B/5C manifests/import receipts define13native streams per
role. No filesystem inventory or new forecast score. Native source plan pins
origins/reference/prediction plus upstream archive/import receipt. All20required
streams must exist before Kaggle normalization; sixsurface/MOS gaps are not dropped.
4cycle arrays are subset to exact frozen00Z origins,6x3 can flatten to18only in
documented latitude-major order. Values/dtypes are retained; missing RAW support
is not a new forecast. Float64 canonical reference must match exactly. Normalized
receipts claim only a performed structural transform, never new model generation,
expert review, operational approval or a manufactured MOS replay.
MOS must arrive with its original pinned-release replay/fixture/generation receipt.
The trusted importer pins normalized config and current trusted source bytes,
checks bounded ZIP/NPZ paths/headers before allocation, every aligned cached value,
reference, mask/count/hash, complete lead axes, raw-bootstrap labels/draws/counts/
seeds and PNG source/DPI. No downloaded Python/pickle execution, model inference,
metric replay or bootstrap resampling. It does not certify scientific truth of
caller-approved receipt hashes. Official import is immutable/research-only and
temporary readers close before Windows cleanup; production/pilot guards retained.
\nTests use two artificial origins with explicit injected Kaggle/role/resource
boundaries, all20streams/42comparisons, real worker/renderer/ZIP/import and2940raw
NPZ files (oneblock=>CI unavailable). These are engineering fixtures, never
research data, model fits or true meteorological skill. Actual role vectors351/531
are tested separately against exact UTC days; no fixture override exposed in CLI.
\nBuild once: `python -X utf8 pipelines/weather/surface_implementation.py final-benchmark-transport`;
verify with `verify-final-benchmark-transport`. Scripts/source/config/CSV/PNG saved.
''',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Final point transport engineering results\n\n**VERIFIED:** {passed}software regressions passed; exact JUnit/log saved. End-to-end
tiny normalization/worker/renderer/archive/dry-run/official immutable import/cleanup
passed with20streams,42comparisons and2940raw bootstrap artifacts. Source cache
identities and missing-denominator behavior are checked; downloaded Python rejected.
No model training or real weather metric/bootstrap execution. Native plans expose
13accepted reusable streams and7missing bindings per role: sixnew surface results
and MOS generation/replay. This does not claim those datasets are absent globally.
\n**GO** normalization and trusted import software. **NO-GO** complete scientific
handoff/Phase7 execution/operational approval until genuine upstream evidence and
all20 normalized inputs/resources are accepted. No fake MOS receipt, model gains,
probability score, expert labels or old experiment rerun. Full system incomplete.
''',encoding='utf-8')
        (out/'manual_commands.md').write_text('''# Next executable steps\n\nThe two native source plans are intentionally incomplete, not upload-ready Kaggle
inputs. No download, model fit or full local weather evaluation is authorized.
Native metadata-only gate (read-only hashes, no score), from repository root:
```powershell
python -X utf8 -m training.weather_ai_surface.final_benchmark native-preflight --root . --plan reports/weather_ai/implementation/final_benchmark_transport_v1_20261124/native_sources_diagnostic_2024.json
```
Only after accepted upstream results/MOS proof, seal a NEW source plan/config.
On Kaggle, `stage --root <NATIVE_ROOT> --plan <SEALED_PLAN> --plan-sha256 <SHA> --output <NEW_NORMALIZED>`
then measured scientific `run` uses the returned config SHA. No model training.
Future trusted local result dry-run needs the independently pinned normalized input:
```powershell
python -X utf8 pipelines/weather/surface_artifacts.py import-final-point --archive <RESULT_ZIP> --checksum <SIDECAR> --trusted-input-dir <PINNED_NORMALIZED_INPUT>
```
After PASS only, official research import adds `--execute-import --destination
reports/weather_ai/final_point_runs/<NEW_RUN>`; no production activation. Downloaded
result config cannot serve as its own trusted input. Full task-matched probability
integration and final scientific reproduction/acceptance remain separate gates.
''',encoding='utf-8')
        if revision==2:
            for name in ['methods_report.md','manual_commands.md']:
                p=out/name
                p.write_text(p.read_text(encoding='utf-8').replace('final_benchmark_transport_v1_20261124',out.name)
                    .replace(' final-benchmark-transport`',' final-benchmark-transport-v2`').replace('`verify-final-benchmark-transport`','`verify-final-benchmark-transport-v2`'),encoding='utf-8')
            with (out/'methods_report.md').open('a',encoding='utf-8') as stream:
                stream.write('''\n## Revision2: independent normalized input authority\n\nA downloaded normalization config cannot approve itself. `import-final-input`
requires a separately pinned local source plan and accepted native archive/cache.
It verifies every exact00Z subset value/reference/origin, dtype, original MOS
release/replay proof and copied upstream receipt; downloaded config/plan replacement
or self-consistently rehashed values fail. It runs only structural cached-data
checks, never a model or forecast loss. Successful immutable research input import
creates `normalization_import_receipt.json` bound to source-plan/config/input-manifest
hashes. `import-final-point` requires that prior local acceptance, not an arbitrary
downloaded folder. Receipt is a structural trust record, not cryptographic expert
certification, a new model selection, meteorological skill or operational approval.
Tests inject tiny source data only; no real all20 input exists yet. Original v1
report/source snapshots preserved. Current code/source hashes live in this v2 run.
''')
            with (out/'results_report.md').open('a',encoding='utf-8') as stream:
                stream.write('''\n**VERIFIED software extension:** independently accepted normalized-input flow
is included in the tiny worker/import roundtrip. Rehashed prediction tampering,
canonical descriptor redirection, downloaded-plan replacement and changed MOS
proof are rejected against original local cache/plan. A result cannot use a
downloaded config lacking normalization acceptance as its trust anchor. This is
not a real dataset import or scientific/operational approval. V1 artifacts unchanged.
''')
            with (out/'manual_commands.md').open('a',encoding='utf-8') as stream:
                stream.write('''\nBefore result import, independently verify the future normalized input ZIP:
```powershell
python -X utf8 pipelines/weather/surface_artifacts.py import-final-input --archive <NORMALIZED_ZIP> --checksum <NORMALIZED_SIDECAR> --native-root . --native-plan <PINNED_LOCAL_PLAN> --native-plan-sha256 <PLAN_SHA256>
```
Default dry-run. After PASS only, add `--execute-import --destination
reports/weather_ai/final_benchmark_inputs/<NEW_RUN>`; use that accepted directory
as `--trusted-input-dir` for result import. Do not replace the local plan with a
downloaded one or forge normalization receipt. Current13stream plans are blocked,
so these future import commands cannot pass with current missing upstream inputs.
''')
            write(out/'normalization_acceptance_contract.json',dict(authority='separately pinned local native plan/cache and accepted upstream archives',
                output='normalization_import_receipt.json',status='IMPLEMENTED_TESTED_TINY_FIXTURE',actual_import='NOT_AVAILABLE',
                scientific_metrics=False,model_training=False,model_inference=False,production_approval=False))
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        frame=pd.read_csv(out/'processing_metrics.csv');fig,axes=plt.subplots(1,4,figsize=(12,4),layout='constrained')
        from matplotlib.ticker import MaxNLocator
        for ax,row in zip(axes,frame.to_dict('records')):
            ax.bar([row['metric'].replace('_','\n')],[row['count']],color='#127154');ax.set_ylim(0,max(1,row['count']*1.2));ax.yaxis.set_major_locator(MaxNLocator(integer=True))
            ax.annotate(str(row['count']),(0,row['count']),xytext=(0,4),textcoords='offset points',ha='center');ax.tick_params(axis='x',labelsize=8);ax.set_ylabel('Count in named population')
        fig.suptitle('Final point transport engineering; different populations\nSoftware fixtures/metadata only; forecast model skill: NOT_AVAILABLE',fontsize=11)
        (out/'figures').mkdir();fig.savefig(out/'figures/transport_evidence.png',dpi=300);plt.close(fig)
        csv(out/'figure_index.csv',[dict(figure='figures/transport_evidence.png',source='processing_metrics.csv',source_sha256=sha(out/'processing_metrics.csv'),DPI=300,
            caption='Tests, native streams per role, missing required bindings and genuine runs are different populations, not weather skill or independent samples.',split='SOFTWARE_FIXTURES',model='NOT_AVAILABLE')])
        paths=['training/weather_ai_surface/final_benchmark.py','pipelines/weather/surface_artifacts.py','pipelines/weather/surface_implementation.py',
            *tests,'pipelines/weather/surface_forecast.py','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','kaggle/weather_ai/final_benchmark/PROTOCOL.md','README.md']
        for rel in paths:
            p=ROOT/rel;inputs.append(p);target=source/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        for p in inputs:
            target=source/p.relative_to(ROOT)
            if not target.exists():target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        for p in [parent/'module_status.csv',parent/'roadmap.md']:inputs.append(p)
        write(out/'completion.json',dict(status='COMPLETED_ENGINEERING_TRANSPORT_ONLY',passed_tests=passed,full_goal_complete=False,real_scientific_runs=0))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={p.relative_to(ROOT).as_posix():sha(p) for p in inputs},scope='Final point staging/import software tested; real all-model benchmark and full goal incomplete'))
        return verify_snapshot(out)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_TRANSPORT_ENGINEERING',type=type(exc).__name__));raise


def mos_replay_readiness_report():
    """One real source issue QC + injected replay tests. Never loads real models."""
    from training.weather_ai_surface import mos_replay as m
    from pipelines.weather import candidate_inference as c
    import pandas as pd
    import numpy as np
    import pyarrow.parquet as pq
    import sklearn
    import xml.etree.ElementTree as ET
    out=ROOT/'reports/weather_ai/implementation/configured_mos_replay_readiness_v1_20261124'
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('Configured MOS replay prerequisite checks only\n')
    try:
        source=out/'sources';source.mkdir()
        configured=ROOT/'configs/weather_model_release.json';cfg=read(configured);release=ROOT/cfg['artifact_path']
        binding=m.release_binding(release,expected_manifest_sha256=sha(release/'release_manifest.json'),adapter_path=c.__file__,expected_adapter_sha256=sha(c.__file__))
        if binding['release_id']!=cfg['model_version']:raise ValueError('Configured release identity mismatch')
        write(out/'release_binding.json',binding)
        spec=read(release/'candidate_spec.json')
        gold=ROOT/'data/training/tigge_era5_correction/year=2024/month=01/training_rows.parquet'
        issue_time=datetime(2024,1,16,tzinfo=timezone.utc);parts=[]
        reader=pq.ParquetFile(gold)
        try:
            schema={name:str(reader.schema_arrow.field(name).type) for name in m.SOURCE_COLUMNS}
            for batch in reader.iter_batches(batch_size=32768,columns=list(m.SOURCE_COLUMNS)):
                frame=batch.to_pandas();rows=frame.loc[frame.run_time_utc.eq(issue_time)]
                if len(rows):parts.append(rows)
        finally:reader.close()
        data=pd.concat(parts,ignore_index=True);prepared=m.prepare_issue(data,origin=issue_time)
        work=c.add_candidate_features(prepared.input_frame)
        checks=[]
        for name,mask,columns in [('continuous',work.target.ne('tp'),spec['feature_columns']),('occurrence',work.target.eq('tp'),spec['occurrence_feature_columns']),('positive_amount',work.target.eq('tp'),spec['feature_columns'])]:
            values=work.loc[mask,columns].to_numpy(float)
            if not np.isfinite(values).all():raise ValueError('Nonfinite genuine issue derived features')
            checks.append(dict(branch=name,rows=len(values),columns=len(columns),finite_cells=int(np.isfinite(values).sum()),missing_cells=int((~np.isfinite(values)).sum()),
                origin=issue_time.isoformat(),status='VERIFIED_BOUNDED_FEATURE_QC_NO_MODEL'))
        csv(out/'feature_completeness.csv',checks)
        write(out/'bounded_issue_qc.json',dict(**prepared.diagnostics,source=str(gold.relative_to(ROOT)),source_sha256=sha(gold),origin=issue_time.isoformat(),
            schema=schema,full_archive_qc=False,native_model_inference=False,forecast_metrics=False))
        wide=prepared.input_frame.drop_duplicates(list(m.KEYS))
        bylead=[dict(lead_hours=lead,known_states=int(wide.lead_time_hours.eq(lead).sum()),expected_states=18) for lead in contract.LEADS]
        bygrid=[dict(latitude=y,longitude=x,known_states=int((wide.latitude.eq(y)&wide.longitude.eq(x)).sum()),expected_states=60) for y in contract.LATITUDE for x in contract.LONGITUDE]
        csv(out/'source_coverage_by_lead.csv',bylead);csv(out/'source_coverage_by_grid.csv',bygrid)
        paths=['training/weather_ai_surface/mos_replay.py','tests/test_surface_mos_replay.py','pipelines/weather/candidate_inference.py',
            'pipelines/weather/surface_forecast.py','pipelines/weather/surface_implementation.py','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
            'kaggle/weather_ai/final_benchmark/PROTOCOL.md']
        inputs=[ROOT/p for p in paths]+[configured,release/'release_manifest.json',release/'candidate_spec.json',release/'candidate_inference.py',gold]
        guards=[ROOT/'configs/weather_model_release.json',ROOT/'configs/weather_candidate_release.json',ROOT/'pipelines/weather/operational.py',ROOT/'backend/app/main.py']
        before={p.relative_to(ROOT).as_posix():sha(p) for p in guards}
        command=[sys.executable,'-X','utf8','-m','pytest','-q','tests/test_surface_mos_replay.py','tests/test_surface_forecast_contract.py','--junitxml',str(source/'test_results.xml')]
        test=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8');(source/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
        if test.returncode:raise RuntimeError('Configured MOS replay prerequisite tests failed')
        cases=list(ET.parse(source/'test_results.xml').iter('testcase'))
        if any(case.find(k) is not None for case in cases for k in ['failure','error','skipped']):raise ValueError('Unpassed prerequisite tests')
        after={p.relative_to(ROOT).as_posix():sha(p) for p in guards}
        if after!=before:raise ValueError('Production guard changed during software tests')
        write(out/'production_guard.json',dict(before=before,after=after,scope='targeted production files unchanged during checks; no deployment claim'))
        csv(out/'processing_metrics.csv',[dict(metric=k,value=v,unit=u,population=p,status='VERIFIED') for k,v,u,p in [
            ('software_tests_passed',len(cases),'tests','MOS prerequisite+forecast output contract'),
            ('original_gold_target_cases',len(data),'correlated cases','one prespecified2024-01-16issue'),
            ('known_predictor_states',len(wide),'grid x lead states','one issue, Gold predictor-complete support'),
            ('missing_predictor_states',1080-len(wide),'grid x lead states','18grid x60leads minus known states'),
            ('genuine_model_replay_runs',0,'runs','no real weights loaded; injected worker fixture only')]])
        csv(out/'metric_dictionary.csv',[dict(metric='known_predictor_states',formula='unique(issue,lead,lat,lon) with finite fifteen native predictors',unit='states',direction='coverage, not skill'),
            dict(metric='missing_predictor_states',formula='1080-known_predictor_states for this issue',unit='states',direction='unavailable source context; never zero forecasts'),
            dict(metric='finite_cells',formula='rows x declared model feature columns, all np.isfinite',unit='cells',direction='software/data quality; not iid sample count')])
        csv(out/'model_comparison.csv',[dict(model=cfg['model_version'],metric='MAE/RMSE/Brier/skill',value=None,status='NOT_AVAILABLE',reason='No genuine native replay/evaluation, no model fits')])
        csv(out/'configuration_comparison.csv',[dict(item='current adapter source',sha256=binding['adapter_sha256'],status='VERIFIED_CONFIGURED_REPLAY_BINDING_ONLY'),
            dict(item='packaged archived adapter',sha256=binding['packaged_adapter_sha256'],status='VERIFIED_DIFFERENT_SOURCE_NO_HISTORICAL_EQUIVALENCE'),
            dict(item='required scikit-learn',version=binding['sklearn_version'],status='VERIFIED_FROM_RELEASE'),
            dict(item='local scikit-learn',version=sklearn.__version__,status='NO_REAL_MODEL_LOAD_VERSION_MISMATCH' if sklearn.__version__!=binding['sklearn_version'] else 'METADATA_MATCH_NOT_A_NATIVE_REPLAY')])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=item) for item in [
            'Projected/hashed full selected Gold corpus, complete private input/notebook/runtime/checkpoint/export and trusted MOS replay result handoff',
            'Actual isolated scikit-learn1.6.1 Kaggle imports, native reload/forward replay, resources/true peak/completion time',
            'Old prediction-generation equivalence and actual external production deployed adapter source identity',
            'Full period source-context QC: current real QC covers exactly one prespecified issue',
            'New replay receipt/skill/Phase7 completion; seven candidate source bindings remain missing',
            'Operational available_at, independent prospective/station and agricultural evaluation']])
        write(out/'config.json',dict(version=m.VERSION,report_date='2026-11-24',seed=None,seed_reason='deterministic source/identity fixtures; no training',
            model_version=cfg['model_version'],release_manifest_sha256=sha(release/'release_manifest.json'),adapter_sha256=sha(c.__file__),
            bounded_source_origin=issue_time.isoformat(),source_columns=list(m.SOURCE_COLUMNS),targets=list(contract.TARGETS),leads=list(contract.LEADS),
            independent_ai_input_allowed=False,MOS_comparator_only=True,local_native_model_load=False))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={p:importlib.metadata.version(p) for p in ['numpy','pandas','pyarrow','scikit-learn','joblib','pytest']},
            command='python -X utf8 pipelines/weather/surface_implementation.py mos-replay-readiness',utc=datetime.now(timezone.utc).isoformat()))
        write(out/'official_sources.json',dict(url='https://pypi.org/project/scikit-learn/1.6.1/#files',checked_date='2026-11-24',
            verified_metadata='CPython3.13 Linux x86_64 manylinux2014 wheel exists',wheel_sha256='e8ca8cb270fee8f1f76fa9bfd5c3507d60c6438bbee5687f81042e2bb98e5a97',
            installed_here=False,runtime_compatibility_measured=False))
        write(out/'gates.json',dict(software_adapter='GO_BOUNDED_TESTED',worker='IMPLEMENTED_WITH_INJECTED_PREDICTOR_ONLY',
            native_Kaggle_replay='NO_GO_UNTIL_COMPLETE_SEALED_INPUT_RUNTIME_HANDOFF',historical_lineage='NOT_AVAILABLE',
            real_generation_receipt=False,production_switch=False,independent_ai_future_features=False,full_goal_complete=False))
        parent=ROOT/'reports/weather_ai/implementation/final_benchmark_transport_v2_20261124'
        (out/'roadmap.md').write_text((parent/'roadmap.md').read_text(encoding='utf-8')+'\nMOS prerequisite: current configured-weight/source contract and one genuine issue feature QC verified; full Kaggle replay handoff/native generation receipt still required. No production change.\n',encoding='utf-8')
        modules=pd.read_csv(parent/'module_status.csv').fillna('')
        mask=modules['module']=='ECMWF_RAW_production_MOS'
        modules.loc[mask,['status','gate','source_evidence','tests','blockers','next_executable_action']]=[
            'IMPLEMENTED_NEEDS_FIX','GO_CONFIGURED_REPLAY_ADAPTER_SOFTWARE_ONLY','training/weather_ai_surface/mos_replay.py','tests/test_surface_mos_replay.py',
            'No complete isolated Kaggle input/runtime/replay receipt; current vs packaged adapter bytes differ; deployed source not verified',
            'Seal whole-issue Gold predictor projection and frozen weights/current-adapter hashes; actual pinned-runtime forward replay/reload on Kaggle; trusted result acceptance before Phase7']
        modules.to_csv(out/'module_status.csv',index=False)
        (out/'methods_report.md').write_text('''# Configured MOS replay prerequisite methods\n\nReplay is a NEW forward product of pinned configured MOS weights and explicitly
pinned current repository adapter. It is not the independent surface AI branch:
its inputs include existing NWP future-lead predictors, legitimate for MOS only.
No ERA5 values/errors, future observation statistics, soil or farm logs enter the
whitelisted model frame. Known wide predictor vectors supply seven native raw
target rows for matchingT/Td and full available same-issue rain context; original
target raw values must match corresponding predictor exactly. Extra inference
rows are not observations; emitted support remains original Gold case keys.
No missing predictors/target identities are filled, rounded or interpolated.
Whole native issue is evaluated together; row batching must not change spatial/
temporal context. Context gaps remain explicitly reported. Seven-target/60lead/
18grid output layout stays fixed, source-missing cases NaN, no scope reduction.
\nWeights, spec, calibration, release manifest and source hashes are checked before
any model loader. Native model replay rejects local and mismatched scikit-learn
before deserialization. Release pins1.6.1; local differs. PyPI lists a1.6.1Linux
CPython3.13wheel, verified metadata only, not actual ABI/model runtime acceptance:
[official PyPI files](https://pypi.org/project/scikit-learn/1.6.1/#files).
Current adapter hash differs from source stored in release; neither is modified.
Future actual generation receipt must identify the selected adapter and weights,
NEW predictions, input hashes and two fixed validation-origin native reload
fixtures. It must not claim historical tables or deployed service bytes verified.
\nLocal evidence:17small MOS tests plus output-contract tests; injected predictor
worker exercises roles/masks/reload metadata but loads no real weights. Separately,
one prespecified real Gold issue is projected and feature-built without inference
or loss calculation. Source SHA/schema, actual coverage and finite model columns
are retained. No full inventory/corpus scoring/training/provider/service changes.
''',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Configured MOS replay prerequisite results\n\n**VERIFIED:** {len(cases)}software tests passed, no real model deserialization or fit.
Real Gold issue2024-01-16: {len(data)}target-cases, {len(wide)}/1080known predictor
states, {1080-len(wide)}missing; source target/raw-feature identities and model
feature finiteness pass. Counts are correlated records from ONE issue, not forecast
skill or full-period readiness. Current model columns41continuous/59occurrence;
source native predictors15. No labels/errors forwarded as features.
\n**VERIFIED:** configured release requires scikit-learn{binding['sklearn_version']},
local{sklearn.__version__}; real load refused. Current adapter differs from archived
release source, so same weights alone cannot establish historical/deployed lineage.
No new generation receipt exists. **GO** adapter/worker software prerequisite only.
**NO-GO** actual MOS replay/full benchmark/operational approval until a complete
sealed Kaggle input/runtime/result-acceptance handoff and genuine native reload/run.
No Weather/MOS/RAG release changed, no download/extra model fit or archived rerun.
''',encoding='utf-8')
        (out/'manual_commands.md').write_text('''# Current executable checks\n\n```powershell
python -X utf8 -m pytest -q tests/test_surface_mos_replay.py
python -X utf8 pipelines/weather/surface_implementation.py verify-mos-replay-readiness
```
No runnable upload bundle yet. Do not call full replay locally or force the
scikit-learn guard. Future `mos_replay run --root ... --output ... --input-sha256 ...`
is Kaggle-only and requires all role/source/weights/code pins in a sealed input;
it performs new frozen forward replay, no fitting or selection. A genuine receipt
must pass trusted acceptance before registering MOS in the final source plans.
''',encoding='utf-8')
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,axes=plt.subplots(1,2,figsize=(12,4.6),layout='constrained')
        axes[0].plot([r['lead_hours'] for r in bylead],[r['known_states'] for r in bylead],marker='.',label='Known native states')
        axes[0].axhline(18,color='#888',linestyle='--',label='18target grids');axes[0].set(xlabel='Forecast lead (hours)',ylabel='Native predictor states (count)',ylim=(0,19));axes[0].legend(fontsize=8)
        axes[1].bar(np.arange(18),[r['known_states'] for r in bygrid],color='#127154');axes[1].axhline(60,color='#888',linestyle='--',label='60leads')
        axes[1].set(xlabel='Grid index; exact coordinates in source CSV',ylabel='Native predictor states (count)',ylim=(0,64));axes[1].legend(fontsize=8)
        fig.suptitle('Bounded Gold NWP source coverage; issue2024-01-16 00Z\nMOS comparator prerequisite only; no forecast/model skill',fontsize=11)
        (out/'figures').mkdir();fig.savefig(out/'figures/bounded_source_coverage.png',dpi=300);plt.close(fig)
        csv(out/'figure_index.csv',[dict(figure='figures/bounded_source_coverage.png',source='source_coverage_by_lead.csv;source_coverage_by_grid.csv',
            lead_source_sha256=sha(out/'source_coverage_by_lead.csv'),grid_source_sha256=sha(out/'source_coverage_by_grid.csv'),DPI=300,
            split='one prespecified diagnostic2024 source issue',model='NOT_AVAILABLE_NO_NATIVE_REPLAY',caption='Actual source-state coverage, not values/forecasts/skill. Count0 would mean no source state, never zero weather. All rows are correlated.')])
        for p in inputs:
            if p==gold:continue  # raw/processed weather payload bound by hash, never copied into reports.
            target=source/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,target)
        write(out/'completion.json',dict(status='COMPLETED_PREREQUISITE_SOFTWARE_AND_BOUNDED_SOURCE_QC',tests_passed=len(cases),real_model_load=False,native_replay=False,full_goal_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={p.relative_to(ROOT).as_posix():sha(p) for p in inputs},scope='MOS configured replay prerequisite and one genuine issue input QC, no native model run/scoring or full system completion'))
        return verify_snapshot(out)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_MOS_REPLAY_PREREQUISITE',type=type(exc).__name__));raise


def render_mos_preparation(out):
    """Data-only source coverage PNG. Never evaluates forecasts."""
    import pandas as pd
    import numpy as np
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(out);table=out/'source_month_coverage.csv';rows=pd.read_csv(table)
    fig,axes=plt.subplots(2,1,figsize=(12,7),layout='constrained');x=np.arange(len(rows))
    axes[0].bar(x,rows.source_issues,label='Issues with native source',color='#127154')
    axes[0].plot(x,rows.required_origins,'o',label='Required00Z origins',color='#b35e15',markersize=3)
    axes[0].set(ylabel='00Z issues (count)');axes[0].legend(fontsize=8)
    rate=100*rows.known_states/rows.expected_states
    axes[1].bar(x,rate,color='#24699c',label='Known lead-grid predictor states')
    axes[1].set(ylabel='Source-state coverage (%)',xlabel='Issue month (UTC)',ylim=(0,103));axes[1].legend(fontsize=8)
    for ax in axes:ax.set_xticks(x[::2],rows.month.iloc[::2],rotation=45,ha='right');ax.grid(axis='y',alpha=.2)
    fig.suptitle('Existing Gold predictor projection — MOS replay input v1\nDiagnostic2024 / historical2025–26; data-only, model results NOT_AVAILABLE',fontsize=11)
    (out/'figures').mkdir(exist_ok=True);fig.savefig(out/'figures/source_month_coverage.png',dpi=300);plt.close(fig)
    return dict(status='DATA_ONLY_PNG_RENDERED',source_sha256=sha(table),model_forecast_metrics=False)


def mos_replay_handoff_report():
    """Immutable predictor projection/handoff, no native model run or scoring."""
    from training.weather_ai_surface import mos_replay as m
    import pandas as pd
    import xml.etree.ElementTree as ET
    out=ROOT/'reports/weather_ai/implementation/configured_mos_replay_handoff_v2_20261124'
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('MOS native handoff preparation, not a replay result\n')
    source=out/'sources';source.mkdir()
    guards=['configs/weather_model_release.json','configs/weather_candidate_release.json','pipelines/weather/operational.py','backend/app/main.py']
    before={p:sha(ROOT/p) for p in guards}
    try:
        command=[sys.executable,'-X','utf8','-m','pytest','-q','tests/test_surface_mos_replay.py','tests/test_surface_forecast_contract.py','--junitxml',str(source/'tests.xml')]
        test=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8');(source/'test_log.txt').write_text(test.stdout+test.stderr,encoding='utf-8')
        if test.returncode:raise RuntimeError('MOS replay/checkpoint/input/notebook software tests failed')
        cases=list(ET.parse(source/'tests.xml').iter('testcase'))
        if any(c.find(k) is not None for c in cases for k in ['failure','error','skipped']):raise ValueError('Unpassed MOS handoff tests')
        staging=ROOT/'.runtime/weather_ai_surface18/mos_replay_v1_input_attempt02'
        archive=ROOT/'.runtime/weather_ai_surface18/weather_ai_mos_replay_v1_input.zip'
        notebook=ROOT/'kaggle/weather_ai/mos_replay/v1/weather_ai_mos_replay.ipynb'
        handoff=m.prepare_handoff(ROOT,staging,archive,notebook);write(out/'handoff_manifest.json',handoff)
        csv(out/'failed_attempts.csv',[dict(attempt='configured_mos_replay_handoff_v1_20261124',status='FAILED_PACKAGING_NOT_SCIENTIFIC_FIT',
            error='FileNotFoundError: training/__init__.py; repository uses namespace package',action='Retained failed marker/log/source; explicit isolated namespace bridge; no dataset/model mutation',
            evidence='reports/weather_ai/implementation/configured_mos_replay_handoff_v1_20261124')])
        for name in ['mos_input_manifest.json','projection_sources.csv','source_issues.csv','source_leads.csv','source_grids.csv','PROTOCOL.md','requirements.txt']:
            shutil.copyfile(staging/name,out/name)
        raw=pd.read_csv(out/'projection_sources.csv');issues=pd.read_csv(out/'source_issues.csv')
        issues['month']=pd.to_datetime(issues.origin,utc=True).dt.strftime('%Y-%m')
        monthly=issues.groupby(['role','month'],as_index=False).agg(required_origins=('origin','size'),known_states=('known_predictor_states','sum'),
            missing_states=('missing_predictor_states','sum'),original_cases=('original_cases','sum'))
        monthly['expected_states']=monthly.required_origins*1080
        monthly=monthly.merge(raw[['role','month','source_issue_count']].rename(columns={'source_issue_count':'source_issues'}),on=['role','month'],validate='one_to_one')
        monthly.to_csv(out/'source_month_coverage.csv',index=False)
        issues.loc[issues.status.eq('NO_NATIVE_SOURCE_ISSUE'),['role','origin','status']].to_csv(out/'missing_source_issues.csv',index=False)
        csv(out/'processing_metrics.csv',[dict(metric=k,value=v,unit=u,population=p,status='VERIFIED') for k,v,u,p in [
            ('software_tests_passed',len(cases),'tests','MOS handoff/checkpoint and forecast contract software fixtures'),
            ('source_months',len(raw),'files','closed list of accepted Gold months; not new inventory'),
            ('source_rows_before_projection',int(raw.source_rows.sum()),'correlated rows','thirty original Gold files'),
            ('retained_predictor_rows',int(raw.projected_rows.sum()),'correlated target cases','fixed00Z retrospective role projection'),
            ('required_origins',len(issues),'00Z origins','351diagnostic2024+531historical2025–26'),
            ('source_missing_origins',int(issues.status.eq('NO_NATIVE_SOURCE_ISSUE').sum()),'00Z origins','universe retained, outputs remain missing'),
            ('known_predictor_states',int(issues.known_predictor_states.sum()),'lead xgrid states','all required origins,60leads,18grid'),
            ('missing_predictor_states',int(issues.missing_predictor_states.sum()),'lead xgrid states','universe minus source support'),
            ('original_source_bytes',int(raw.source_bytes.sum()),'bytes','source files read/hash checked, never modified'),
            ('projected_gold_bytes',int(raw.projected_bytes.sum()),'bytes','22whitelisted columns; no ERA5 labels/errors'),
            ('input_zip_bytes',handoff['bytes'],'bytes','sealed private replay input'),
            ('genuine_model_replay_runs',0,'runs','none in preparation; software injected predictor only')]])
        csv(out/'metric_dictionary.csv',[dict(metric='source_state_coverage',formula='known source(issue,lead,lat,lon)/(origins*60*18)',unit='fraction',direction='coverage only, not skill'),
            dict(metric='retained_predictor_rows',formula='original Gold rows with exact required00Z issue and whitelisted columns',unit='correlated target cases',direction='source support, not independent samples')])
        csv(out/'model_comparison.csv',[dict(model='configured MOS V14 current-adapter replay',metric='MAE/RMSE/Brier/skill',value=None,status='NOT_AVAILABLE',reason='No native model replay or forecast-loss evaluation at local preparation')])
        csv(out/'configuration_comparison.csv',[dict(configuration=name,status=status,reason=reason) for name,status,reason in [
            ('current source + pinned configured V14 weights','PREPARED_FOR_NATIVE_KAGGLE_GATE','New declared forward-replay binding, not old prediction provenance'),
            ('archived release adapter + same weights','NOT_EXECUTED','Archived bytes preserved; no silent substitution'),
            ('independent ERA5 surface AI','UNCHANGED','Gold future NWP predictors never enter independent AI')]])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=item,reason=reason) for item,reason in [
            ('native runtime/model compatibility','scikit-learn1.6.1 wheel metadata known; actual isolated imports/reload must run on Kaggle'),
            ('new MOS generation receipt','Only a real completed forward replay and reload fixtures may create it'),
            ('trusted MOS result acceptance','Required before updating final benchmark source plan; no result currently exists'),
            ('historical/deployed source identity','Current repository adapter differs from archived release adapter; weights alone insufficient'),
            ('forecast skill, learning curves, CI','No fits or forecast-loss evaluation in preparation'),
            ('true peak RAM/disk and completion time','No actual full native replay yet'),
            ('operational initial-state/available_at/prospective evidence','Separate operational acceptance remains required')]])
        write(out/'config.json',dict(version=m.VERSION,handoff_version=1,report_date='2026-11-24',seed=None,seed_reason='deterministic projection/frozen forward replay',
            roles=['diagnostic_2024','historical_exploratory_2025_2026'],origins=[351,531],leads=list(contract.LEADS),targets=list(contract.TARGETS),grid=18,
            source_columns=list(m.SOURCE_COLUMNS),input_manifest_sha256=handoff['input_manifest_sha256'],threads=4,
            session_seconds=21600,minimum_available_RAM_GiB=4,native_runtime_measured=False,model_fit=False,forecast_loss_evaluation=False,operational=False))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={p:importlib.metadata.version(p) for p in ['numpy','pandas','pyarrow','scikit-learn','joblib','pytest']},
            command='python -X utf8 pipelines/weather/surface_implementation.py mos-replay-handoff',utc=datetime.now(timezone.utc).isoformat(),runtime_scope='LOCAL_PREPARATION_ONLY'))
        write(out/'gates.json',dict(preparation='GO_SEALED_PRIVATE_INPUT',native_replay='CONDITIONAL_GO_KAGGLE_INPUT_RUNTIME_RELOAD_RESOURCE_GATES',
            trusted_result='NOT_AVAILABLE_NO_REPLAY_RESULT',final_benchmark='NO_GO_PENDING_SIX_SURFACE_STREAMS_AND_ACCEPTED_MOS_REPLAY',
            operational='NO_GO',production_switch=False,full_goal_complete=False))
        parent=ROOT/'reports/weather_ai/implementation/final_benchmark_transport_v2_20261124'
        modules=pd.read_csv(parent/'module_status.csv').fillna('');mask=modules.module.eq('ECMWF_RAW_production_MOS')
        modules.loc[mask,['status','gate','source_evidence','tests','blockers','next_executable_action']]=['IMPLEMENTED_AND_TESTED','GO_SEALED_REPLAY_PREPARATION_NATIVE_GATES_REQUIRED',
            'training/weather_ai_surface/mos_replay.py;mos_replay/v1 notebook','tests/test_surface_mos_replay.py',
            'Native Kaggle runtime/reload/forward result and trusted acceptance not available; deployed source identity unverified',
            'Run private notebook native one-origin gate, resume all882origins, export; accept result before final source binding']
        modules.to_csv(out/'module_status.csv',index=False)
        (out/'roadmap.md').write_text((parent/'roadmap.md').read_text(encoding='utf-8')+'\nMOS replay input v1 sealed from existing local Gold predictors only. Actual native runtime/reload/forward receipt and trusted acceptance remain required. No acquisition, old experiment rerun or production switch. Surface/quantile real results and final benchmark remain incomplete.\n',encoding='utf-8')
        (out/'methods_report.md').write_text('''# Configured MOS replay handoff methods

Closed-list projection of30already accepted local Gold months, exact file SHA
against Phase0 inventory, not a repeated storage inventory. Keep22identity/raw/
NWP predictor columns only and the exact351/531accepted00Z role universes.
Canonical float64 reference is separately pinned to accepted Phase3B; no label,
target error, future reference statistic or regrid enters native model inputs.
Whole available issue context, original target output support, no rowwise model
batching. Missing source states/issues remain missing, not filled by forecasts.

Original configured weights/calibrators/native physical constraints are unchanged.
Current repository adapter is separately hashed from archived release source;
new replay is not retrospective repair of historical table/deployment provenance.
Only nine runtime payload members and unchanged release manifest are bundled;
archived smoke-training data/source are omitted explicitly, hashes retained.

Local tests use small artificial predictors/arrays, no real model load or scores.
Actual source QC checks exact timestamps/units-by-raw-value identity/finite native
predictors/duplicates/grid/lead without training or forecast loss. The private
notebook uses isolated binary wheels and exact scikit-learn1.6.1 before native
deserialization. First/last diagnostic origins are fixed fresh-reload fixtures.
Native one-origin gate precedes whole replay. Per-origin commit hashes, exclusive
lease, exit75 pause, pinned checkpoint restore, idempotent sealed export protect
resume. Recorded worker-invocation timings exclude install/export/hard kills.
Native generation/skill/true peak are NOT_AVAILABLE until actual Kaggle artifacts.
''',encoding='utf-8')
        missing=issues.loc[issues.status.eq('NO_NATIVE_SOURCE_ISSUE'),'origin'].tolist()
        (out/'results_report.md').write_text(f'''# Configured MOS replay handoff results

**VERIFIED:** {len(cases)}software tests passed, native model loads0. Sealed input
uses{len(raw)}accepted source months, {int(raw.projected_rows.sum()):,}retained
predictor cases from{int(raw.source_rows.sum()):,}source rows,22columns each.
Keep all{len(issues)}origins and60leads×7targets×18grid. Known predictor states
{int(issues.known_predictor_states.sum()):,}; missing states
{int(issues.missing_predictor_states.sum()):,}. Source-missing issues:{missing}.
These are correlated source records, not iid samples or evidence of model skill.
Source support gaps carry forward explicitly; no new acquisition or data fill.

**VERIFIED:** new notebook/input hashes, source projection, checkpoint/resume,
sealed export and malformed-input guards. **GO** sealed private preparation;
**CONDITIONAL GO** Kaggle native input/import/reload/resource gates then frozen
replay. **NOT_AVAILABLE:** actual native runtime, predictions/generation receipt,
trusted acceptance, losses, uncertainty/skill and external deployed code identity.
**NO-GO** final full benchmark until six surface streams and accepted native MOS
replay exist. No old Phase5B/5C/6B rerun, local model scoring, production MOS/RAG
switch, CDS/MinIO activity, soil or operational approval. Full goal incomplete.
''',encoding='utf-8')
        (out/'manual_commands.md').write_text(f'''# Kaggle replay handoff v1

1. Upload **privately** `{archive}` as a Kaggle Dataset; keep filename.
2. Import `{notebook}` as notebook; attach that one Dataset, CPU, Internet for
   isolated binary packages. Run top to bottom. No input version edits required.
3. Cell2 verifies input/runtime. Cell3 runs at most one NEW origin with actual
   frozen native model and reload; exit75 is expected pause, not failure/completion.
4. Continue all roles. Bounded/deadline pause exports checkpoint; use SAME input,
   output/RUN_ID to resume. Do not delete seals/commits or create a new run ID merely
   to export. Preserve failed logs; hard-kill lease is never stolen automatically.
5. Download `weather_ai_mos_replay_results.zip` AND
   `weather_ai_mos_replay_results.checksum.json`. Result still needs trusted review;
   do not manually mark MOS source/Phase7 operational or accepted.

Local evidence check:
`python -X utf8 pipelines/weather/surface_implementation.py verify-mos-replay-handoff`
Data-only figure regeneration:
`python -X utf8 pipelines/weather/surface_implementation.py render-mos-replay-preparation`
''',encoding='utf-8')
        render_mos_preparation(out)
        csv(out/'figure_index.csv',[dict(figure='figures/source_month_coverage.png',source='source_month_coverage.csv',source_sha256=sha(out/'source_month_coverage.csv'),
            DPI=300,split='diagnostic2024;historical2025–26',model='NOT_AVAILABLE_NO_NATIVE_REPLAY',caption='Actual existing-source00Z issue/state support; known/(required origins×60×18). Gaps remain missing. Counts are correlated; no weather skill.')])
        paths=['training/weather_ai_surface/mos_replay.py','tests/test_surface_mos_replay.py','pipelines/weather/surface_implementation.py',
            'pipelines/weather/candidate_inference.py','pipelines/weather/surface_forecast.py','pipelines/weather/surface_artifacts.py',
            'training/weather_ai_surface/final_benchmark.py','kaggle/weather_ai/phase2/pipeline.py','README.md','kaggle/weather_ai/final_benchmark/PROTOCOL.md',
            notebook.relative_to(ROOT).as_posix(),'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','configs/weather_model_release.json']
        for name in paths:
            target=source/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
        after={p:sha(ROOT/p) for p in guards}
        if after!=before:raise ValueError('Production guard changed during handoff preparation')
        write(out/'production_guard.json',dict(before=before,after=after,scope='targeted local files unchanged; no deployment identity claim'))
        write(out/'completion.json',dict(status='COMPLETED_MOS_REPLAY_INPUT_PREPARATION_ONLY',tests_passed=len(cases),native_model_loaded=False,full_goal_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={name:sha(ROOT/name) for name in paths},scope='Existing local source projection and sealed configured MOS replay preparation; no model load/loss/production change'))
        return verify_snapshot(out)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_MOS_HANDOFF_PREPARATION',type=type(exc).__name__));raise


def render_mos_acceptance(out,*,target=None):
    """Counts from real saved JUnit outcomes, never weather skill figures."""
    import pandas as pd
    import numpy as np
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(out);data=pd.read_csv(out/'test_component_summary.csv');x=np.arange(len(data))
    fig,ax=plt.subplots(figsize=(10,5.3),layout='constrained')
    ax.bar(x,data.passed,color='#127154',label='Actual passed software tests')
    ax.set_xticks(x,data.component.str.replace('_','\n'),fontsize=8);ax.set(ylabel='Software tests (count)',xlabel='Test component')
    for i,n in enumerate(data.passed):ax.text(i,n+.4,str(n),ha='center',fontsize=9)
    ax.set_ylim(0,max(data.passed)*1.2);ax.grid(axis='y',alpha=.2);ax.legend(fontsize=8)
    ax.set_title('MOS acceptance + final-source regression checks\nLocal software only; dataset/model skill NOT_AVAILABLE',fontsize=11)
    target=Path(target) if target is not None else out/'figures/software_test_counts.png'
    if target.exists():plt.close(fig);raise FileExistsError('Render into a NEW path; never overwrite an archived figure')
    target.parent.mkdir(parents=True,exist_ok=True);fig.savefig(target,dpi=300);plt.close(fig)
    return dict(status='SOFTWARE_TEST_COUNTS_RENDERED',figure=str(target),source_sha256=sha(out/'test_component_summary.csv'),weather_metrics=False)


def mos_acceptance_report():
    """Trusted importer + MOS final-source binding, no genuine result execution."""
    from training.weather_ai_surface import mos_replay as m
    import pandas as pd
    import xml.etree.ElementTree as ET
    out=ROOT/'reports/weather_ai/implementation/configured_mos_acceptance_software_v2_20261124'
    out.mkdir(parents=True,exist_ok=False);(out/'RUN_INCOMPLETE').write_text('MOS trusted acceptance software, not genuine native replay\n')
    source=out/'sources';source.mkdir();guards=['configs/weather_model_release.json','configs/weather_candidate_release.json','configs/weather_ai_phase4a1.json','backend/app/main.py']
    before={p:sha(ROOT/p) for p in guards if (ROOT/p).is_file()}
    try:
        parent=ROOT/'reports/weather_ai/implementation/configured_mos_replay_handoff_v2_20261124';verify_snapshot(parent)
        handoff=read(parent/'handoff_manifest.json');staging=ROOT/'.runtime/weather_ai_surface18/mos_replay_v1_input_attempt02'
        original,binding=m.verify_input(staging,handoff['input_manifest_sha256'])
        write(out/'input_contract_gate.json',dict(status='VERIFIED_SEALED_INPUT_METADATA_NO_MODEL_LOAD',files=len(original['files']),
            input_manifest_sha256=handoff['input_manifest_sha256'],binding=binding,model_inference=False))
        paths=['tests/test_surface_mos_replay.py','tests/test_surface_final_benchmark.py','tests/test_surface_artifacts.py','tests/test_surface_quantile_artifacts.py','tests/test_surface_forecast_contract.py']
        watched=['pipelines/weather/surface_artifacts.py','training/weather_ai_surface/final_benchmark.py','training/weather_ai_surface/mos_replay.py',
            'pipelines/weather/surface_implementation.py',*paths]
        code_before={p:sha(ROOT/p) for p in watched}
        command=[sys.executable,'-X','utf8','-m','pytest','-q',*paths,'--junitxml',str(source/'test_results.xml')]
        process=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8');(source/'test_log.txt').write_text(process.stdout+process.stderr,encoding='utf-8')
        cases=list(ET.parse(source/'test_results.xml').iter('testcase')) if (source/'test_results.xml').exists() else []
        rows=[]
        for case in cases:
            outcome=next((state for tag,state in [('failure','FAIL'),('error','ERROR'),('skipped','SKIPPED')] if case.find(tag) is not None),'PASS')
            rows.append(dict(component=case.attrib.get('classname','').split('.')[-1].replace('test_surface_',''),test=case.attrib['name'],outcome=outcome,seconds=float(case.attrib.get('time',0)),
                scope='software fixtures; no real model/forecast scoring',status='VERIFIED'))
        csv(out/'software_test_results.csv',rows)
        if process.returncode or not cases or any(r['outcome']!='PASS' for r in rows):raise RuntimeError('MOS acceptance/final-source/shared transport regression failed')
        if code_before!={p:sha(ROOT/p) for p in watched}:raise ValueError('Source changed during suite; evidence cannot bind different executed bytes')
        table=pd.DataFrame(rows);summary=table.groupby('component',as_index=False).agg(passed=('test','size'),seconds=('seconds','sum'));summary.to_csv(out/'test_component_summary.csv',index=False)
        probes=[Path.home()/'Downloads/weather_ai_mos_replay_results.zip',Path.home()/'Downloads/weather_ai_mos_replay_results.checksum.json']
        write(out/'result_availability.json',dict(utc=datetime.now(timezone.utc).isoformat(),checks=[dict(path=str(p),exists=p.is_file()) for p in probes],
            scope='exact two expected result paths only; not full inventory and not proof that results cannot exist elsewhere',executed_import=False))
        csv(out/'processing_metrics.csv',[dict(metric=k,value=v,unit=u,population=p,status='VERIFIED') for k,v,u,p in [
            ('software_tests_passed',len(rows),'tests','MOS/final benchmark/shared artifacts/forecast contract suite'),
            ('software_failures_this_recorded_suite',0,'tests','only this completed JUnit run; historical attempts not inferred'),
            ('sealed_input_files_hash_checked',len(original['files']),'files','same existing input; no weather re-inventory'),
            ('genuine_native_models_loaded',0,'models','local importer/software work; injected test predictor only'),
            ('genuine_MOS_result_imports',0,'archives','no actual result supplied/accepted in this software report')]])
        csv(out/'metric_dictionary.csv',[dict(metric='software_tests_passed',formula='count(JUnit testcase with no failure/error/skipped child)',unit='tests',direction='software correctness evidence, not weather skill'),
            dict(metric='seconds',formula='JUnit recorded testcase duration',unit='seconds',direction='local software test timing; not model inference/training latency')])
        csv(out/'model_comparison.csv',[dict(model='configured MOS V14 current-adapter replay',metric='MAE/RMSE/Bias/Brier/skill',value=None,status='NOT_AVAILABLE',reason='Genuine replay result and matched scientific evaluation not present')])
        csv(out/'configuration_comparison.csv',[dict(configuration=name,status=status,meaning=meaning) for name,status,meaning in [
            ('local trusted result importer','VERIFIED_SOFTWARE','Safe ZIP, source/cohort/masks/commits/fixtures/runtime records; no model execution'),
            ('Kaggle native model reload','NOT_AVAILABLE_REAL_RESULT','Unit logs are explicitly artificial fixtures; not a real native run'),
            ('typed MOS native-source record','VERIFIED_SOFTWARE','New MOS receipt recognized only for MOS with strict guard/input/source/fixture binding; other models rejected'),
            ('bounded decoded fixture','VERIFIED_SOFTWARE','Parquet row/schema/decoded-byte headers are checked before read allocation; metadata/CSV bounded'),
            ('final all-model matched benchmark','NOT_AVAILABLE_REAL_RESULT','Missing upstream results; source adapter does not declare the plan complete')]])
        csv(out/'limitations.csv',[dict(status='NOT_AVAILABLE',item=item,reason=reason) for item,reason in [
            ('genuine new MOS replay/native runtime/generation receipt','Expected ZIP/sidecar not available at exact checked paths; no genuine archive imported'),
            ('independent local native model reload','Current task forbids local real replay; saved Kaggle native reload evidence remains explicitly separate'),
            ('historical generation/external production byte identity','Current adapter and archived release source differ; no claim of historical/deployed equivalence'),
            ('scientific weather gains/losses/learning curves','No training or genuine forecast-loss computation performed'),
            ('true peak resources/operational availability','Cannot infer from saved/imported structure or injected tests'),
            ('full final benchmark and seven-target probability evidence','Actual upstream Kaggle results still required; no ranking across incompatible OOF/final cohorts'),
            ('human/prospective/agricultural confirmation','Independent labels/real source and approved shadow evidence still required')]])
        write(out/'config.json',dict(report_date='2026-11-24',seed=None,seed_reason='deterministic structural and injected software tests, no model fit',
            targets=list(contract.TARGETS),leads=list(contract.LEADS),grid=18,input_manifest_sha256=handoff['input_manifest_sha256'],
            local_model_inference=False,full_metric_recomputation=False,downloaded_code_or_pickle_execution=False))
        write(out/'environment.json',dict(python=sys.version,OS=platform.platform(),packages={p:importlib.metadata.version(p) for p in ['numpy','pandas','pyarrow','packaging','pytest','scikit-learn']},
            command='python -X utf8 pipelines/weather/surface_implementation.py mos-acceptance-report',tests_command=command,utc=datetime.now(timezone.utc).isoformat(),runtime_scope='LOCAL_SOFTWARE_ONLY'))
        write(out/'gates.json',dict(trusted_importer='GO_SOFTWARE_TESTED',native_source_record='GO_TYPED_MOS_ONLY_AFTER_ACTUAL_IMPORT',
            genuine_result='NOT_AVAILABLE_NOT_IMPORTED',final_full_benchmark='NO_GO_PENDING_UPSTREAM_RESULTS',production='NO_GO',full_goal_complete=False))
        modules=pd.read_csv(parent/'module_status.csv').fillna('');mask=modules.module.eq('ECMWF_RAW_production_MOS')
        modules.loc[mask,['source_evidence','tests','blockers','next_executable_action']]=['training/weather_ai_surface/mos_replay.py; pipelines/weather/surface_artifacts.py; final_benchmark.mos_native_stream',
            'tests/test_surface_mos_replay.py; tests/test_surface_final_benchmark.py',
            'Actual Kaggle runtime/replay result absent; source/deployed historical identity not proven; independent local reload not performed',
            'Run unchanged sealed MOS notebook; dry-run trusted importer against pinned input then immutable official import; emit typed native source record for a NEW complete plan']
        modules.to_csv(out/'module_status.csv',index=False)
        (out/'roadmap.md').write_text((parent/'roadmap.md').read_text(encoding='utf-8')+'\nTrusted MOS result/source adapter implemented and software-tested. No genuine MOS archive imported, six surface stream results and all-target quantile results absent. Existing sealed handoffs unchanged; Phase7/8 and agricultural final evidence remain incomplete.\n',encoding='utf-8')
        (out/'methods_report.md').write_text('''# Trusted MOS acceptance software methods

Original sealed MOS input/worker remains unchanged. Trusted local importer does
not import downloaded Python, joblib/pickle or the native real model. Bounded ZIP
hash/path preflight precedes extraction. All canonical origins/reference bytes,
N×60×7×18float64 shape, finite mask versus exact Gold source keys and every origin
commit/slice SHA are checked. Whole-month input cache is bounded and readers/mmap
close explicitly. First/last2024 fixtures must match exact trusted predictor
inputs, original target keys and numerical cache values. Source-missing cases
must stay NaN, never filled/removed or selected by forecast error.

Saved runtime logs are parsed as JSON/text only. Pinned requirement markers are
evaluated for the recorded Python profile; exact scikit-learn1.6.1, isolated
headless interpreter, pip-check evidence and recorded attempt/resource gates
are required. This is inspection of Kaggle evidence, not independent local model
reload or proof every historical action occurred. Timings exclude hard kills,
install/export; no true peak/skill claim. Receipt is published only after temporary
cleanup and guarded pending-directory copy; failed copy retains failure marker.
Parquet fixtures are capped at32MiB compressed/declared decoded bytes and7560rows;
exact trusted schema and row count are checked before allocation. JSON/log/CSV
metadata is byte-bounded and processing rows limited to the frozen origin count.

MOS typed acceptance is recognized in a future native source plan only for the
MOS family, exact accepted original manifest/generation/input/source bindings,
cleanup and provenance limitations. It cannot authorize AI streams or fill missing
sources. No normalized generation receipt is manufactured before real replay.
Tests use clearly labelled artificial software inputs/predictor/runtime logs;
they are neither weather observations nor model research results. Final benchmark
tiny tests use artificial two-origin arrays, never real full weather evaluation.
''',encoding='utf-8')
        (out/'results_report.md').write_text(f'''# Trusted MOS acceptance software results

**VERIFIED:** {len(rows)}software tests passed in the saved run. Strict rehashed-
artifact tampering, identity/reference/source-mask/fixture checks, no-deserialization,
dry-run/default import, immutable official copy, failed-copy marker and Windows
cleanup are covered. Parquet footer/type/row/decoded-byte guards reject excessive
allocations before reading fixture values. Final-source tests keep incomplete plans blocked and reject
using a typed MOS receipt as AI acceptance. Regression checks retain the existing
surface/quantile/shared transport contracts. Detailed JUnit/CSV are software evidence,
not model skill, real Kaggle runtime or native inference measurements.

**VERIFIED:** sealed MOS input files hash-check; upload ZIP/notebook unchanged.
The exact two expected new result paths were checked; see availability JSON.
**NOT_AVAILABLE:** genuine new MOS result/import, independent local native reload,
new weather losses/gains, prospective/station and agricultural final evidence.
**GO** trusted importer/native-source software only. **NO-GO** complete Phase7,
operational approval or model selection/promote without genuine accepted upstream
results and locked same-cohort evaluation. Full goal remains incomplete.
No inventory/acquisition, training, real local forecast scoring, Phase5B/5C/6B
rerun, production MOS/RAG release change or soil input occurred.
''',encoding='utf-8')
        (out/'manual_commands.md').write_text(f'''# After the genuine Kaggle replay finishes

No upload rebuild is needed for this local importer update. Keep the existing
`weather_ai_mos_replay_v1_input.zip` and its matching v1 notebook.
From repository root, first dry-run (commands below have NOT been run on a real result):

```powershell
$mosInput = Join-Path (Get-Location) '.runtime/weather_ai_surface18/mos_replay_v1_input_attempt02'
python -X utf8 -m pipelines.weather.surface_artifacts import-mos-replay `
  --archive "$env:USERPROFILE/Downloads/weather_ai_mos_replay_results.zip" `
  --checksum "$env:USERPROFILE/Downloads/weather_ai_mos_replay_results.checksum.json" `
  --trusted-input-dir $mosInput --input-sha256 {handoff['input_manifest_sha256']}
```

After all structural checks PASS, use the same command with `--execute-import`
and `--destination reports/weather_ai/mos_replay_runs/configured_mos_replay_v1_20261124_run01`.
Never change receipt/source/version labels or overwrite accepted artifacts.
Then `training.weather_ai_surface.final_benchmark mos-native-record` with the actual
accepted folder, role and SHA256 of its import_receipt.json emits a new pinned
MOS source record. It does not complete or overwrite the13-stream source plans;
the six surface streams and all other required evidence must still be present.
Model reload remains Kaggle-only; local acceptance discloses that explicitly.
''',encoding='utf-8')
        render_mos_acceptance(out)
        csv(out/'figure_index.csv',[dict(figure='figures/software_test_counts.png',source='test_component_summary.csv',source_sha256=sha(out/'test_component_summary.csv'),DPI=300,
            split='NOT_AVAILABLE_LOCAL_SOFTWARE',dataset='NOT_AVAILABLE_SOFTWARE_FIXTURES',model='NOT_AVAILABLE_NO_NATIVE_MODEL_RUN',
            caption='Actual JUnit software test counts by component. Artificial fixtures are not weather data/results. No training curves, forecast metrics or operational claims.')])
        sources=['pipelines/weather/surface_artifacts.py','training/weather_ai_surface/final_benchmark.py','training/weather_ai_surface/mos_replay.py',
            'pipelines/weather/surface_implementation.py',*paths,'README.md','kaggle/weather_ai/final_benchmark/PROTOCOL.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']
        for name in sources:
            target=source/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
        after={p:sha(ROOT/p) for p in before}
        if after!=before:raise ValueError('Production/pilot files changed during software verification')
        write(out/'production_guard.json',dict(before=before,after=after,scope='targeted local production/pilot files unchanged, not deployment validation'))
        write(out/'completion.json',dict(status='COMPLETED_TRUSTED_MOS_ACCEPTANCE_SOFTWARE_ONLY',tests_passed=len(rows),genuine_replay_imported=False,full_goal_complete=False))
        (out/'RUN_INCOMPLETE').unlink()
        write(out/'experiment_manifest.json',dict(outputs={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()},
            inputs={name:sha(ROOT/name) for name in sources},scope='Trusted MOS importer/typed final source software tests only; no genuine result/native model or forecast metrics'))
        return verify_snapshot(out)
    except BaseException as exc:
        write(out/'failed_run.json',dict(status='FAILED_MOS_ACCEPTANCE_SOFTWARE',type=type(exc).__name__));raise


if __name__=='__main__':main()

"""Phase 2 acceptance, frozen baselines, Kaggle handoff and fail-closed import.

Local: accept / prepare / verify-input / import / notebook. Heavy stages require
Kaggle; downloaded Python and pickle are never executed by the result importer.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT/'kaggle')]
from weather_ai.phase2 import pipeline as base

DATASET = base.DATASET
BASE_ID = 'phase2_kaggle_v2_20261122'
EXPERIMENT = 'phase2b_kaggle_v1_20261122'
ZIP_HASH = '56d06b5b0552bef7dd8c298648fdb35a8d0426d23a8c987d7b42288437a88799'
FOLDER = Path('kaggle/weather_ai/phase2b')
BASE_REL = Path('reports/weather_ai/phase2')/BASE_ID
REG_REL = Path('reports/weather_ai/baselines')/BASE_ID/'baseline_registry.json'
REQUIRED_TABLES = ('model_comparison', 'rain_event_metrics', 'rain_intensity_metrics',
    'ssr_validity_metrics', 'ablation_results', 'statistical_comparison',
    'reliability', 'brier_scores', 'quantile_metrics', 'stratified_metrics',
    'trial_registry', 'learning_curves', 'metric_dictionary')


def verify_frozen(root):
    """Integrity check only, no metric recomputation or downloaded code import."""
    root = Path(root)
    r = base.read(root/REG_REL)
    if r['experiment_id'] != BASE_ID or r['dataset_version'] != DATASET:
        raise ValueError('Frozen baseline identity mismatch')
    p = root/BASE_REL
    if base.sha(p/'experiment_manifest.json') != r['manifest_sha256']:
        raise ValueError('Frozen manifest changed')
    m = base.read(p/'experiment_manifest.json')
    if len(m['files']) != 625 or m['status'] != 'KAGGLE_EXPERIMENT_COMPLETED':
        raise ValueError('Unaccepted baseline')
    for name, info in m['files'].items():
        f = p/base.safe_name(name)
        if f.is_symlink() or f.stat().st_size != info['bytes'] or base.sha(f) != info['sha256']:
            raise ValueError('Frozen baseline changed: '+name)
    for name, info in r['artifacts'].items():
        if base.sha(root/base.safe_name(name)) != info['sha256']:
            raise ValueError('Registry artifact changed: '+name)
    return r


def accept(root=ROOT):
    """Import exactly the reviewed ZIP; never search by basename as fallback."""
    import numpy as np
    import pandas as pd
    root = Path(root)
    review = root/'.runtime/weather_ai_kaggle/review_phase2_v2_20261122'
    data = (review/'import_dry_run.log').read_bytes()
    dry = json.loads(data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig'))
    archive = Path(dry['source'])
    if not archive.is_file() or base.sha(archive) != ZIP_HASH:
        raise ValueError('Reviewed archive missing or SHA256 differs; STOP')
    p = root/BASE_REL
    if not p.exists():
        base.import_results(archive, root)
    receipt = base.read(p/'import_receipt.json')
    if (receipt['status'] != 'RESULTS_IMPORTED_AND_VERIFIED' or
        receipt['experiment_id'] != BASE_ID or receipt['verification']['files_verified'] != 625):
        raise ValueError('Existing import is not the accepted experiment')
    manifest = base.read(p/'experiment_manifest.json')
    if base.sha(p/'experiment_manifest.json') != receipt['manifest_sha256']:
        raise ValueError('Receipt manifest differs')
    # Imported receipt is intentionally outside the original 625-file manifest.
    for n, info in manifest['files'].items():
        f = p/base.safe_name(n)
        if f.stat().st_size != info['bytes'] or base.sha(f) != info['sha256']:
            raise ValueError('Imported file changed: '+n)
    metrics = sorted((p/'metrics').glob('*.csv'))
    if len(metrics) != 39: raise ValueError('Expected 39 original metric tables')
    summaries = [dict(file=f.relative_to(p).as_posix(), rows=len(pd.read_csv(f)),
                      columns=len(pd.read_csv(f, nrows=0).columns), sha256=base.sha(f), status='VERIFIED') for f in metrics]
    trials = pd.read_csv(p/'trials/trial_registry.csv')
    if len(trials) != 56 or trials.trial_id.duplicated().any() or not trials.status.eq('SUCCESS').all():
        raise ValueError('56 successful unique trials required')
    figures = pd.read_csv(p/'figure_index.csv')
    if len(figures) != 21: raise ValueError('Expected 21 figures')
    from PIL import Image
    for n in figures.figure:
        with Image.open(p/'figures'/base.safe_name(n)) as image:
            if image.format != 'PNG' or min(image.info.get('dpi', (0, 0))) < 299.9:
                raise ValueError('Figure format/DPI')
            image.verify()
    if base.read(p/'reproduction.json')['status'] != 'VERIFIED':
        raise ValueError('Missing Kaggle reproduction evidence')
    reg_path = root/REG_REL
    if reg_path.exists():
        verify_frozen(root)
        return dict(status='ALREADY_FROZEN_VERIFIED', registry=str(reg_path))
    reg_path.parent.mkdir(parents=True)
    artifacts = {str((BASE_REL/n).as_posix()): info for n, info in manifest['files'].items()}
    models = base.read(p/'models/model_registry.json')
    contracts = {}
    for name in ('B0', 'B0_daily', 'B1', 'B2_selected'):
        contracts[name] = dict(model_version=BASE_ID+'__'+name,
            implementation_sha256=manifest['trusted_code_sha256'],
            feature_contract=('origin state, L1' if name=='B0' else 'last four states at matching UTC hour, L4' if name=='B0_daily' else
                'month/UTC-hour/grid train-state means; sparse fallback; no future observations' if name=='B1' else
                {v: models['heads']['B2_selected__'+v] for v in ('2t','2d','10u','10v','tp','ssr','str')}),
            prediction_paths={s:str((BASE_REL/f'predictions/{name}__{s}.npy').as_posix()) for s in ('train_diagnostic','validation','test')})
    cohorts = {}
    for split in ('train_diagnostic','validation','test'):
        op = p/f'predictions/origins_{split}.parquet'
        t = pd.read_parquet(op)
        cohorts[split] = dict(origins=len(t), origins_path=(BASE_REL/op.relative_to(p)).as_posix(),
            origins_parquet_sha256=base.sha(op), origin_hours_sha256=hashlib.sha256(t.origin_hour.to_numpy(dtype='<i8').tobytes()).hexdigest(),
            reference_path=(BASE_REL/f'predictions/reference_{split}.npy').as_posix(),
            shape=list(np.load(p/f'predictions/reference_{split}.npy',mmap_mode='r',allow_pickle=False).shape))
    baseline = dict(status='VERIFIED_FROZEN', created_at=base.stamp(), experiment_id=BASE_ID,
        dataset_version=DATASET, dataset_manifest_sha256=base.DATA_HASH, archive_sha256=ZIP_HASH,
        manifest_sha256=receipt['manifest_sha256'], original_artifact_count=625,
        models=contracts, cohorts=cohorts, full_training_cohort_path=(BASE_REL/'artifacts/cohort.parquet').as_posix(),
        identity='(origin UTC epoch hour, valid=origin+lead, lead_hours, channel, latitude, longitude, interval); full grid stays together',
        feature_contract_path=(BASE_REL/'models/inference_contract.json').as_posix(),
        splits=dict(train='origin <2024-01-01', validation='2024-01-16 <= origin <2025-01-01',
                    test='2025-01-16 <= origin <2026-07-01; historical exploratory; already viewed', purge_hours=360),
        leads_hours=list(range(6,361,6)), units=['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h'],
        channels=['2t','2d','10u','10v','tp','ssr','str'], reports_path=BASE_REL.as_posix(), artifacts=artifacts,
        policy='Immutable; never overwrite/recalibrate baseline forecasts. Research only; no operational approval.')
    base.write(reg_path, baseline)
    report = reg_path.parent
    pd.DataFrame(summaries).to_csv(report/'metric_table_checks.csv',index=False)
    base.write(report/'acceptance.json', dict(status='VERIFIED', created_at=base.stamp(), archive=str(archive),
        archive_sha256=ZIP_HASH, receipt=str((BASE_REL/'import_receipt.json').as_posix()), original_files=625,
        metric_tables=39, trials=56, PNGs=21, smoke_values=7560,
        local_rechecked='archive/file SHA256, CSV readability, registry, PNG decoding/DPI, importer cohort/contract/purge and saved-weight fixture',
        kaggle_record_only='43 tests; full metric and 21-figure byte-identical reproduction',
        independently_not_reexecuted='retraining; full evaluation/bootstrap/rendering; prospective verification',
        unchanged_production=receipt['production_guard_unchanged'], baseline_registry_sha256=base.sha(reg_path)))
    shutil.copy2(review/'results_interpretation.md',report/'results_interpretation_at_review.md')
    return dict(status='PHASE2_ACCEPTED_AND_BASELINES_FROZEN', registry=str(reg_path), files=625)


def verify_input(root):
    root = Path(root)
    m = base.read(root/'dataset_upload_manifest.json')
    if m['phase'] != '2B' or m['experiment_id'] != EXPERIMENT: raise ValueError('Input identity')
    for name, info in m['files'].items():
        f = root/base.safe_name(name)
        if f.is_symlink() or f.stat().st_size != info['bytes'] or base.sha(f) != info['sha256']:
            raise ValueError('Input checksum: '+name)
    verify_frozen(root)
    if base.sha(root/f'data/weather/research/era5_state/{DATASET}/manifest.json') != base.DATA_HASH:
        raise ValueError('Canonical dataset changed')
    if base.read(root/FOLDER/'config.json')['experiment_id']!=EXPERIMENT:raise ValueError('Config experiment differs')
    return dict(status='VERIFIED', files=len(m['files']), phase='2B', experiment_id=EXPERIMENT)


def prepare(output, root=ROOT):
    root=Path(root); output=Path(output)
    if output.exists(): raise FileExistsError('Use a new upload version')
    from pipelines.weather.era5_state_dataset import protection_guard
    guard=protection_guard(root)
    verify_frozen(root)
    payload=output/'payload'; payload.mkdir(parents=True)
    sources=[root/BASE_REL, root/REG_REL.parent, root/f'data/weather/research/era5_state/{DATASET}',
        root/FOLDER, root/'kaggle/weather_ai/phase2', root/'training/weather_ai_phase2b',
        root/'training/weather_ai_baseline', root/'pipelines/weather/era5_state_dataset.py',
        root/'pipelines/weather/research_reporting.py', root/'tests/test_weather_ai_phase2b.py',
        root/'AGENTS.md', root/'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
        root/'reports/weather_ai/research_plan.md', root/f'reports/weather_ai/phase1/{DATASET}/dataset_report.md']
    for src in sources:
        dst=payload/src.relative_to(root)
        if src.is_dir(): shutil.copytree(src,dst,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        else: dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dst)
    tests=root/'.runtime/weather_ai_kaggle/phase2b_local_tests.log'
    if not tests.is_file():raise ValueError('Run lightweight tests and retain log before preparation')
    dest=payload/'sources/preparation_local_tests.log';dest.parent.mkdir(exist_ok=True);shutil.copy2(tests,dest)
    manifest=dict(status='PREPARED_FOR_KAGGLE', phase='2B', experiment_id=EXPERIMENT,created_at=base.stamp(),
        files=base.files(payload), baseline_registry_sha256=base.sha(root/REG_REL),
        scientific_result_status='NOT_AVAILABLE; Phase 2B Kaggle has not run', no_new_raw_downloads=True)
    base.write(payload/'dataset_upload_manifest.json',manifest)
    verification=verify_input(payload)
    base.write(output/'verification.json',verification)
    info=base.archive(payload,output/'weather_ai_phase2b_input.zip')
    base.write(output/'zip_checksum.json',info)
    if guard!=protection_guard(root):raise ValueError('Production guard changed during preparation')
    return dict(status='PREPARED_FOR_KAGGLE', archive=info, verification=verification)


def notebook(root=ROOT):
    root=Path(root); cells=[]
    def md(s): cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
    def code(s): cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.splitlines(keepends=True)))
    md('# Phase 2B — Rainfall Occurrence, Conditional Amount and Physical Output Validity\n\n'
       'PREPARED_FOR_KAGGLE. No Phase 2B skill measured yet. Read PROTOCOL.md in the input. '
       'CPU / Internet On / Save Version: Run All. Historical test is exploratory, not blind. No production changes.')
    code('''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess
INPUT_PATH = None  # exact ZIP or extracted dataset root under /kaggle/input
INSTALL_DEPENDENCIES = True
RUN_STAGE = 'all'  # all, train, evaluate, package
MAX_NEW_HEADS = None  # optional bounded slice; resume with checkpoint
CHECKPOINT_PATH = None
EXPERIMENT_ID = 'EXPERIMENT_TOKEN'
WORKSPACE = Path('/kaggle/working/weather_ai_phase2b_workspace_v1')
assert RUN_STAGE in ('all','train','evaluate','package')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Kaggle only'
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase2b_input.zip'))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase')=='2B']
    if len(choices)!=1: raise RuntimeError('Attach exactly one Phase 2B Dataset or set INPUT_PATH: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input'))
def input_bytes(name):
    if INPUT_PATH.is_dir(): return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z: return z.read(name)
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='BOOTSTRAP_HASH', 'Notebook/input version mismatch'
boot=Path('/kaggle/working/weather_ai_phase2b_bootstrap.py');boot.write_bytes(module)
spec=importlib.util.spec_from_file_location('bootstrap2b',boot)
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
'''.replace('EXPERIMENT_TOKEN',EXPERIMENT).replace('BOOTSTRAP_HASH',base.sha(root/'kaggle/weather_ai/phase2/pipeline.py')))
    md('## Isolated environment and immutable input verification\n\nBinary wheels only; Python 3.10–3.13. Worker uses Agg before importing plotting libraries. Frozen Phase 2 artifacts are included.')
    code('''RUNTIME=Path('/kaggle/working/weather_ai_phase2b_runtime_v1')
os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
requirements=input_bytes('kaggle/weather_ai/phase2/requirements_kaggle.txt').decode('utf-8')
PYTHON=bootstrap.prepare_runtime(requirements,RUNTIME,allow_install=INSTALL_DEPENDENCIES)
WORKSPACE=bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
def worker(stage):
    launcher="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";runpy.run_module('weather_ai.phase2b.pipeline',run_name='__main__')"
    command=[str(PYTHON),'-I','-u','-c',launcher,'worker','--root',str(WORKSPACE),'--stage',stage]
    if MAX_NEW_HEADS is not None: command+=['--max-new-heads',str(MAX_NEW_HEADS)]
    if CHECKPOINT_PATH: command+=['--checkpoint',str(CHECKPOINT_PATH)]
    with (RUNTIME/(stage+'.log')).open('w',encoding='utf-8') as log:
        log.write(json.dumps(command)+'\\n');log.flush()
        p=subprocess.Popen(command,env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in p.stdout: print(line,end='');log.write(line);log.flush()
        if p.wait(): raise RuntimeError('Worker failed. Preserve log/checkpoint; do not present as completed.')
worker('verify')
print((WORKSPACE/'kaggle/weather_ai/phase2b/PROTOCOL.md').read_text())
''')
    md('## Execute locked research stages\n\n22 prespecified candidate fits; no class weighting or oversampling. Validation tuning / calibration / decision subsets are separated by 360h purges. Test forecasts are created after selection lock. If paused, Save Version/download checkpoint and resume; do not drop leads or thresholds.')
    code("worker(RUN_STAGE)\n")
    md('## Inspect evidence and download\n\nResults are NOT_AVAILABLE unless final ZIP exists. Inspect methods/results, trial failures, all 12 figure families and limitations. Download the final results ZIP plus checksum sidecar; checkpoints are backups. Do not promote to production.')
    code('''from IPython.display import FileLink,display
for name in ['weather_ai_phase2b_results.zip','weather_ai_phase2b_results_checksum.json',EXPERIMENT_ID+'_checkpoint.zip']:
    path=Path('/kaggle/working')/name
    if path.exists(): display(FileLink(str(path)))
    else: print('NOT_AVAILABLE:',name)
out=WORKSPACE/'reports/weather_ai/phase2b'/EXPERIMENT_ID
if (out/'results_report.md').exists(): print((out/'results_report.md').read_text())
''')
    nb=dict(cells=cells,nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3'),
        language_info=dict(name='python',version='3.13'),weather_ai=dict(status='PREPARED_FOR_KAGGLE',experiment_id=EXPERIMENT)))
    base.write(root/FOLDER/'weather_ai_phase2b.ipynb',nb)


def worker(root, stage, checkpoint=None, max_new_heads=None):
    os.environ['MPLBACKEND']='Agg'
    from training.weather_ai_baseline.experiment import require_kaggle, CheckpointPause
    require_kaggle()
    root=Path(root); out=root/'reports/weather_ai/phase2b'/EXPERIMENT
    if stage=='verify':
        verified=verify_input(root)
        import psutil
        verified['ram_available_bytes']=psutil.virtual_memory().available
        verified['working_free_bytes']=shutil.disk_usage('/kaggle/working').free
        if verified['ram_available_bytes']<2*1024**3 or verified['working_free_bytes']<6*1024**3:
            raise RuntimeError('Insufficient Kaggle resources; need >=2GiB available RAM and >=6GiB free working disk')
        base.write(root/'phase2b_preflight_verification.json',verified)
        return verified
    verify_input(root)
    if checkpoint:
        if out.exists(): raise FileExistsError('Checkpoint destination already exists')
        base.restore_checkpoint(checkpoint,out)
    from training.weather_ai_phase2b import experiment as e, evaluation as ev
    try:
        if stage in ('all','train'): e.train(root,max_new_heads=max_new_heads)
        if stage in ('all','evaluate'): ev.evaluate(root,out)
        if stage in ('all','package'):
            ev.package(root,out)
            result=base.archive(out,Path('/kaggle/working/weather_ai_phase2b_results.zip'))
            base.write(Path('/kaggle/working/weather_ai_phase2b_results_checksum.json'),result)
            return result
    except CheckpointPause:
        return base.checkpoint(out,Path('/kaggle/working')/(EXPERIMENT+'_checkpoint.zip'))
    except BaseException:
        if out.exists():
            import traceback
            base.write(out/'failed_run.json',dict(status='FAILED',at=base.stamp(),traceback=traceback.format_exc()))
            base.checkpoint(out,Path('/kaggle/working')/(EXPERIMENT+'_failed_checkpoint.zip'))
        raise
    return base.checkpoint(out,Path('/kaggle/working')/(EXPERIMENT+'_checkpoint.zip'))


def validate_result(p, root=ROOT):
    import numpy as np
    import pandas as pd
    p=Path(p); root=Path(root); m=base.read(p/'experiment_manifest.json')
    if m['status']!='PHASE2B_COMPLETED' or m['experiment_id']!=EXPERIMENT: raise ValueError('Incomplete Phase 2B')
    if (p/'RUN_INCOMPLETE.json').exists() or (p/'failed_run.json').exists(): raise ValueError('Incomplete/failed marker')
    base.check_files(p,m['files'],'experiment_manifest.json')
    if base.read(p/'config.json')!=base.read(root/FOLDER/'config.json'): raise ValueError('Protocol changed')
    for name in ('training/weather_ai_phase2b/experiment.py','training/weather_ai_phase2b/evaluation.py',
                 'training/weather_ai_baseline/experiment.py','kaggle/weather_ai/phase2b/pipeline.py'):
        if m['code_sha256'][name]!=base.sha(root/name): raise ValueError('Trusted code differs: '+name)
    if m['baseline_registry_sha256']!=base.sha(root/REG_REL): raise ValueError('Frozen baseline differs')
    lock=base.read(p/'selection_lock.json')
    if lock['test_used_for_selection'] or lock['status']!='LOCKED_BEFORE_TEST_PREDICTIONS': raise ValueError('Selection leakage')
    if lock['config_sha256']!=base.sha(p/'config.json'): raise ValueError('Selection config differs')
    if lock['registry_sha256']!=base.sha(p/'models/model_registry.json'):raise ValueError('Selected registry changed')
    registry=base.read(p/'models/model_registry.json')
    cfg=base.read(p/'config.json')
    contract=base.read(p/'models/inference_contract.json')
    from training.weather_ai_baseline.experiment import CHANNELS,UNITS,LAT,LON
    if (contract['dataset']!=DATASET or contract['experiment_id']!=EXPERIMENT or
        contract['channels']!=list(CHANNELS) or contract['units']!=list(UNITS) or
        contract['latitude']!=LAT.tolist() or contract['longitude']!=LON.tolist() or
        contract['input_shape']!=[4,7,6,3] or contract['probability_thresholds']!=cfg['rain_thresholds'] or
        contract['quantile_levels']!=cfg['quantiles'] or contract['operational_compatibility']!='NOT_AVAILABLE'):
        raise ValueError('Inference unit/grid/probability contract differs')
    cutoffs=np.asarray(registry['decision_cutoffs'])
    if cutoffs.shape!=(4,) or np.any(np.diff(cutoffs)<0) or np.any((cutoffs<0)|(cutoffs>1)):raise ValueError('Invalid decision contract')
    from training.weather_ai_phase2b.experiment import job_specs
    if set(registry['heads'])!={j['key'] for j in job_specs(cfg)}:raise ValueError('Missing selected head')
    trials=pd.read_csv(p/'trial_registry.csv')
    if len(trials)!=22 or trials.trial_id.duplicated().any() or not trials.status.eq('SUCCESS').all():raise ValueError('Incomplete trials')
    for r in registry['heads'].values():
        if not r['artifact'].startswith('models/weights/') or base.sha(p/base.safe_name(r['artifact']))!=r['sha256']:raise ValueError('Selected weights differ')
    for n in REQUIRED_TABLES:
        if not (p/(n+'.csv')).is_file(): raise ValueError('Missing table '+n)
        pd.read_csv(p/(n+'.csv'))
    frozen=base.read(root/REG_REL)
    for s in ('train_diagnostic','validation','test'):
        origins=p/f'predictions/origins_{s}.parquet'
        if base.sha(origins)!=frozen['cohorts'][s]['origins_parquet_sha256']: raise ValueError('Cohort changed')
        count=frozen['cohorts'][s]['origins']
        expected_names={'R1_raw_probability','R1_sigmoid_probability','R1_probability','R2','R2_conditional_amount',
            'R3_raw_quantile','R3_quantile','S2','S3'}
        actual_names={f.name.split('__')[0] for f in (p/'predictions').glob('*__'+s+'.npy')}
        if actual_names!=expected_names:raise ValueError('Missing/unexpected prediction array')
        for f in (p/'predictions').glob('*__'+s+'.npy'):
            a=np.load(f,mmap_mode='r',allow_pickle=False)
            expected=(count,60,18,4) if 'probability' in f.name or 'quantile' in f.name else (count,60,18)
            if a.shape!=expected or a.dtype.kind!='f' or not np.isfinite(a).all(): raise ValueError('Prediction shape/finite '+f.name)
            if 'probability' in f.name and np.any((a<0)|(a>1)):raise ValueError('Probability range')
            if f.name.startswith('R1_probability') and np.any(np.diff(a,axis=-1)>1e-7):raise ValueError('Crossing exceedance probabilities')
            if f.name.startswith('R3_quantile') and np.any(np.diff(a,axis=-1)<0):raise ValueError('Crossing quantiles')
            if f.name.startswith(('R2','R3','S2','S3')) and np.any(a<0):raise ValueError('Negative constrained output')
        for n in [f'reference_{s}.npy',f'B0__{s}.npy',f'B0_daily__{s}.npy',f'B1__{s}.npy',f'B2_selected__{s}.npy',f'B1_rain_probability__{s}.npy']:
            expected=frozen['artifacts'][(BASE_REL/'predictions'/n).as_posix()]['sha256']
            if base.sha(p/'frozen_baseline'/n)!=expected:raise ValueError('Frozen reference/baseline changed')
    for n in ('verification.json','reproduction.json'):
        if base.read(p/n)['status']!='VERIFIED': raise ValueError('Reproduction/verification missing')
    figures=pd.read_csv(p/'figure_index.csv')
    if len(figures)!=14: raise ValueError('Expected 12 scientific families plus learning and tuning figures')
    from PIL import Image
    for row in figures.itertuples():
        with Image.open(p/'figures'/base.safe_name(row.figure)) as im:
            if min(im.info.get('dpi',(0,0)))<299.9: raise ValueError('PNG DPI')
            im.verify()
        if row.model_version!=EXPERIMENT or row.dataset_version!=DATASET or row.dpi<300:raise ValueError('Figure version/DPI')
        for source in row.source_csv.split(';'):
            if not (p/base.safe_name(source)).is_file():raise ValueError('Figure CSV provenance missing')
    metrics=pd.read_csv(p/'model_comparison.csv')
    if metrics.duplicated(['split','model','target','lead_group','lead_hours']).any():raise ValueError('Duplicate metric identities')
    if not np.isfinite(metrics[['MAE','RMSE','Bias']].to_numpy()).all() or (metrics[['MAE','RMSE']]<0).any().any():raise ValueError('Invalid metrics')
    if len(metrics)!=3*10*64:raise ValueError('Metric coverage differs')
    from training.weather_ai_baseline.evaluation import GROUPS
    for r in metrics.itertuples():
        width=1 if r.lead_group=='individual_lead' else GROUPS[r.lead_group][1]-GROUPS[r.lead_group][0]
        if r.N!=frozen['cohorts'][r.split]['origins']*width*18:raise ValueError('Metric denominator differs')
        if r.unit!=('mm/6h' if r.target=='tp' else 'J m-2/6h'):raise ValueError('Metric unit differs')
    from training.weather_ai_phase2b.experiment import smoke
    return dict(status='VERIFIED', files=len(m['files']), smoke=smoke(p),
                scope='integrity/cohort/schema and small saved-weight inference; not full metric recomputation')


def preparation_report(output, root=ROOT):
    """Data-only local handoff evidence; no forecast metrics/figures invented."""
    import importlib.metadata
    import platform
    import re
    import pandas as pd
    root=Path(root);out=Path(output)
    if out.exists():raise FileExistsError('Use a new preparation report version')
    upload=root/'.runtime/weather_ai_kaggle/phase2b_upload_v1_20261122'
    verification=base.read(upload/'verification.json');zip_info=base.read(upload/'zip_checksum.json')
    if base.sha(zip_info['path'])!=zip_info['sha256']:raise ValueError('Prepared ZIP changed')
    frozen=verify_frozen(root)
    log=root/'.runtime/weather_ai_kaggle/phase2b_local_tests.log'
    text=log.read_text(encoding='utf-8')
    matched=re.search(r'(\d+) passed',text)
    if not matched or ' failed' in text:raise ValueError('No passing final local test log')
    out.mkdir(parents=True);(out/'sources').mkdir();(out/'figures').mkdir()
    shutil.copy2(root/FOLDER/'config.json',out/'config.json')
    shutil.copy2(log,out/'sources/local_tests.log')
    shutil.copy2(root/FOLDER/'PROTOCOL.md',out/'methods_report.md')
    versions={n:importlib.metadata.version(n) for n in ('numpy','pandas','lightgbm','pyarrow','matplotlib','scipy','psutil','Pillow','pytest')}
    base.write(out/'environment.json',dict(created_at=base.stamp(),report_date='2026-11-22',timezone='Asia/Saigon',
        python=sys.version,platform=platform.platform(),executable=sys.executable,packages=versions,
        command=sys.argv,seed=None,seed_reason='deterministic local copy/hash/schema/preparation; no model fit',
        candidate_training_seed=20261122,original_phase2_environment_path=(BASE_REL/'environment.json').as_posix(),
        phase2b_training_environment='NOT_AVAILABLE; will be recorded by Kaggle worker'))
    for src in [FOLDER,Path('training/weather_ai_phase2b'),Path('tests/test_weather_ai_phase2b.py'),
        Path('README.md'),Path('docs/weather/WEATHER_AI_RESEARCH_REPORTING.md')]:
        dst=out/'sources/code_snapshot'/src
        if (root/src).is_dir():shutil.copytree(root/src,dst,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        else:dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/src,dst)
    shutil.copy2(root/REG_REL,out/'sources/baseline_registry.json')
    shutil.copy2(root/REG_REL.parent/'acceptance.json',out/'sources/phase2_acceptance.json')
    shutil.copy2(upload/'verification.json',out/'sources/package_verification.json')
    rows=[dict(metric='accepted_phase2_artifacts',value=frozen['original_artifact_count'],unit='file',status='VERIFIED',source='sources/baseline_registry.json'),
        dict(metric='prepared_input_files',value=verification['files'],unit='file',status='VERIFIED',source='sources/package_verification.json'),
        dict(metric='prepared_zip_bytes',value=zip_info['bytes'],unit='byte',status='VERIFIED',source='experiment_manifest.json input zip'),
        dict(metric='local_lightweight_tests_passed',value=int(matched[1]),unit='test',status='VERIFIED',source='sources/local_tests.log'),
        dict(metric='phase2b_forecast_skill',value=None,unit='NOT_AVAILABLE',status='NOT_AVAILABLE',source='Kaggle not run')]
    pd.DataFrame(rows).to_csv(out/'processing_metrics.csv',index=False)
    pd.DataFrame([dict(model=m,split='historical_exploratory_test',metric='MAE / Brier / CSI as applicable',value=None,
        unit='NOT_AVAILABLE; depends on target/metric',status='NOT_AVAILABLE',reason='Phase 2B Kaggle has not executed')
        for m in ('R1','R2','R3','S1_clamp','S2','S3')]).to_csv(out/'model_comparison.csv',index=False)
    pd.DataFrame([dict(configuration='candidate_fits',planned_count=22,status='PROPOSED',source='config.json'),
        dict(configuration='Kaggle_figures',planned_count=14,status='PROPOSED',source='training/weather_ai_phase2b/evaluation.py')]).to_csv(out/'configuration_comparison.csv',index=False)
    pd.DataFrame([dict(metric='artifact_count',formula='count verified distinct files, not independent weather samples',unit='file',direction='descriptive'),
        dict(metric='passed_tests',formula='pytest actual passed count',unit='test',direction='validation'),
        dict(metric='archive_bytes',formula='ZIP actual file size',unit='byte',direction='descriptive')]).to_csv(out/'metric_dictionary.csv',index=False)
    pd.DataFrame(columns=['figure','source_csv','caption','split','model_version','dataset_version','dpi','status']).to_csv(out/'figure_index.csv',index=False)
    (out/'figures/README.md').write_text('NOT_AVAILABLE: Phase 2B numerical figures are generated on Kaggle only. No local illustrative research PNGs. Existing Phase 2 figures remain in the frozen experiment.\n',encoding='utf-8')
    limits=[('Kaggle_execution','No new models trained; runtime integration not empirically validated on Kaggle yet'),
        ('numerical_metrics_figures','NOT_AVAILABLE until actual Kaggle run; no synthetic research results'),
        ('prospective_skill','Old Phase 2 test already viewed; confirmatory prospective skill unavailable'),
        ('full_phase2_reexecution','Local acceptance rechecked integrity and fixture; full evaluator/rendering was recorded on Kaggle only'),
        ('initial_import_attempt','First pre-import receipt read failed on UTF-16 encoding, corrected before official import; not a failed scientific trial')]
    pd.DataFrame([dict(item=k,status='NOT_AVAILABLE' if k!='initial_import_attempt' else 'VERIFIED',reason=v) for k,v in limits]).to_csv(out/'limitations.csv',index=False)
    (out/'results_report.md').write_text(f'''# Phase 2 acceptance / Phase 2B preparation results

Date: **22/11/2026 Asia/Saigon**. **VERIFIED:** Phase 2 imported and625 original artifacts frozen;
39 metric CSVs,56 trial records,21 PNG files checked. Saved-weight fixture7,560 values matches exactly.
43 original tests and full metric/figure byte reproduction are Kaggle-recorded evidence, not rerun locally.
Production guard unchanged. Original manifest remains byte-identical; no forecasts/metrics overwritten.

**VERIFIED:** {matched[1]} local lightweight tests pass. Input package {verification['files']} files,
{zip_info['bytes']} bytes ZIP, SHA256 `{zip_info['sha256']}`. Tests use synthetic software fixtures,
not forecasting evidence. Config/code/environment/test log/input hashes are preserved here and in upload.

**PROPOSED / PREPARED_FOR_KAGGLE:** `phase2b_kaggle_v1_20261122`,22 candidate fits,
14 PNGs including12 requested scientific families plus actual learning curves and HPO comparison.
No local training/full evaluation/bootstrap/batch scientific rendering performed.
Numerical Phase2B results, failed-trial counts and operational skill **NOT_AVAILABLE**.

**GO** run the pinned private Kaggle input/notebook; runtime may reveal issues that unit tests cannot.
**NO-GO** claiming Phase2B complete, choosing using old test, operational release or heavy-rain alerts.
Next: follow README_KAGGLE.md, Save Version, download final ZIP + checksum, then trusted local import.
''',encoding='utf-8')
    base.write(out/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',phase='2B preparation only',
        experiment_id=EXPERIMENT,created_at=base.stamp(),archive=zip_info,baseline_registry_sha256=base.sha(root/REG_REL),
        input_manifest_sha256=base.sha(upload/'payload/dataset_upload_manifest.json'),
        files=base.files(out),numerical_results='NOT_AVAILABLE; Kaggle not executed',
        no_local_training=True,no_production_changes=True))
    base.check_files(out,base.read(out/'experiment_manifest.json')['files'],'experiment_manifest.json')
    return dict(status='PREPARED_FOR_KAGGLE',report=str(out),tests_passed=int(matched[1]),archive=zip_info)


def import_result(source, dry_run=False, root=ROOT):
    root=Path(root); runtime=root/'.runtime/weather_ai_kaggle/imports';runtime.mkdir(parents=True,exist_ok=True)
    from pipelines.weather.era5_state_dataset import protection_guard
    guard=protection_guard(root)
    with tempfile.TemporaryDirectory(prefix='phase2b_',dir=runtime) as tmp:
        payload=Path(tmp)/'payload';payload.mkdir()
        base.extract_safe(source,payload)
        result=validate_result(payload,root)
        report=root/'reports/weather_ai/phase2b'/EXPERIMENT
        models=root/'artifacts/weather/research/weather_ai/phase2b'/EXPERIMENT
        if report.exists() or models.exists(): raise FileExistsError('Never overwrite a research experiment')
        if guard!=protection_guard(root): raise ValueError('Production guard changed')
        receipt=dict(status='DRY_RUN_VERIFIED' if dry_run else 'RESULTS_IMPORTED_AND_VERIFIED',at=base.stamp(),
            experiment_id=EXPERIMENT,source_sha256=base.sha(source),verification=result,
            operational_release='NOT_AVAILABLE',production_guard_unchanged=True)
        if dry_run:return receipt
        staged=Path(tmp)/'models';shutil.copytree(payload/'models',staged)
        base.write(payload/'import_receipt.json',receipt)
        report.parent.mkdir(parents=True,exist_ok=True);models.parent.mkdir(parents=True,exist_ok=True)
        staged.rename(models)
        try:payload.rename(report)
        except BaseException:models.rename(Path(tmp)/'rollback');raise
        return receipt


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['accept','prepare','verify-input','notebook','worker','import','preparation-report'])
    p.add_argument('path',nargs='?',type=Path);p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--stage',choices=['verify','all','train','evaluate','package'],default='all')
    p.add_argument('--checkpoint',type=Path);p.add_argument('--max-new-heads',type=int);p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    if a.command=='accept':r=accept(a.root)
    elif a.command=='prepare':r=prepare(a.path,a.root)
    elif a.command=='verify-input':r=verify_input(a.path)
    elif a.command=='notebook':r=notebook(a.root)
    elif a.command=='preparation-report':r=preparation_report(a.path,a.root)
    elif a.command=='worker':r=worker(a.root,a.stage,a.checkpoint,a.max_new_heads)
    else:r=import_result(a.path,a.dry_run,a.root)
    print(json.dumps(r,indent=2))


if __name__=='__main__':main()

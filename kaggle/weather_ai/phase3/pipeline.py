"""Phase3 Kaggle-only TCN handoff, immutable inputs and trusted result import."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'kaggle')]
from weather_ai.phase2 import pipeline as base

EXPERIMENT = 'phase3_kaggle_v1_20261122'
HANDOFF_VERSION = 3
DATASET = base.DATASET
FOLDER = Path('kaggle/weather_ai/phase3')
CANONICAL = Path('data/weather/research/era5_state') / DATASET
P2 = Path('reports/weather_ai/phase2/phase2_kaggle_v2_20261122')
P2B = Path('reports/weather_ai/phase2b/phase2b_kaggle_v1_20261122')
P2C = Path('reports/weather_ai/phase2c/phase2c_kaggle_v1_20261122')
REGISTRY = Path('reports/weather_ai/baselines/phase3_frozen_v1_20261122/baseline_registry.json')
BUNDLE = Path('phase3_frozen')
UPLOAD = Path('.runtime/weather_ai_kaggle/phase3_upload_v3_20261122')
CODE = ['kaggle/weather_ai/phase3/pipeline.py', 'training/weather_ai_phase3/model.py',
    'training/weather_ai_phase3/experiment.py', 'training/weather_ai_phase3/evaluation.py',
    'pipelines/weather/era5_state_dataset.py', 'pipelines/weather/research_reporting.py',
    'training/weather_ai_baseline/experiment.py', 'training/weather_ai_baseline/evaluation.py',
    'kaggle/weather_ai/phase2/pipeline.py', 'kaggle/weather_ai/phase2/inference.py',
    'training/weather_ai_phase2b/evaluation.py', 'training/weather_ai_phase2b/experiment.py',
    'kaggle/weather_ai/phase2b/pipeline.py']
SPLITS = ('train_diagnostic', 'validation', 'test')
POINT = ('B0', 'B0D', 'B1', 'B2')
POLICIES = ('P0', 'P1_replay', 'P1_frozen', 'P1_selected', 'P3_selected')


def freeze(root=ROOT):
    """Verify actual accepted artifacts; build a compact selective input mapping."""
    import numpy as np
    import pandas as pd
    from pipelines.weather.era5_state_dataset import verify_dataset, protection_guard
    from pipelines.weather.research_reporting import common_cohort
    from weather_ai.phase2c.pipeline import frozen_verify
    root = Path(root)
    if (root / REGISTRY).exists(): return verify_frozen(root)
    guard = protection_guard(root); old = frozen_verify(root); original_count = 0
    if base.sha(root / CANONICAL / 'manifest.json') != base.DATA_HASH: raise ValueError('Canonical version pin')
    data_verification = verify_dataset(root / CANONICAL)
    originals = {}
    for rel in (P2, P2B, P2C):
        manifest = base.read(root / rel / 'experiment_manifest.json'); receipt = base.read(root / rel / 'import_receipt.json')
        if receipt['status'] != 'RESULTS_IMPORTED_AND_VERIFIED': raise ValueError('Unaccepted baseline ' + str(rel))
        for n, i in manifest['files'].items():
            f = root / rel / base.safe_name(n)
            if f.is_symlink() or f.stat().st_size != i['bytes'] or base.sha(f) != i['sha256']: raise ValueError('Original baseline changed ' + str(f))
        original_count += len(manifest['files'])
        originals[rel.name] = dict(manifest_sha256=base.sha(root / rel / 'experiment_manifest.json'),
            receipt_sha256=base.sha(root / rel / 'import_receipt.json'), original_files=len(manifest['files']),
            archive_sha256=receipt.get('source_sha256', old['input_archive_sha256']['phase2_results'] if rel == P2 else None))
    files = {}
    def add(source, destination):
        src = root / source; name = Path(destination).as_posix()
        if name in files: raise ValueError('Duplicate bundle identity')
        files[name] = dict(source=Path(source).as_posix(), bytes=src.stat().st_size, sha256=base.sha(src))
    for n in base.read(root / CANONICAL / 'manifest.json')['files']: add(CANONICAL / n, CANONICAL / n)
    add(CANONICAL / 'manifest.json', CANONICAL / 'manifest.json')
    cohorts = {}; windows = pd.read_parquet(root / CANONICAL / 'windows.parquet'); common = common_cohort(windows)
    states = np.load(root / CANONICAL / 'states.npy', mmap_mode='r', allow_pickle=False)
    hours = np.load(root / CANONICAL / 'valid_hour.npy', allow_pickle=False)
    qc = np.load(root / CANONICAL / 'qc.npy', mmap_mode='r', allow_pickle=False)
    if states.shape != (18379, 7, 6, 3) or not np.all(np.diff(hours) == 6): raise ValueError('State schema/timeline')
    for split in SPLITS:
        src = P2 / f'predictions/origins_{split}.parquet'; t = pd.read_parquet(root / src)
        for other in (P2B, P2C):
            if base.sha(root / src) != base.sha(root / other / f'predictions/origins_{split}.parquet'): raise ValueError('Cross-phase cohort')
        if not np.array_equal(hours[t.origin_index], t.origin_hour): raise ValueError('Canonical cohort chronology')
        if split != 'train_diagnostic' and not np.array_equal(common[common.split.eq(split)].origin_hour, t.origin_hour): raise ValueError('Common L/H cohort')
        if split == 'train_diagnostic' and not t.origin_hour.isin(common[common.split.eq('train')].origin_hour).all(): raise ValueError('Train diagnostic membership')
        add(src, BUNDLE / f'origins_{split}.parquet')
        cohorts[split] = dict(origins=len(t), sha256=base.sha(root / src), first_hour=int(t.origin_hour.min()), last_hour=int(t.origin_hour.max()))
        reference = np.load(root / P2 / f'predictions/reference_{split}.npy', mmap_mode='r', allow_pickle=False)
        if reference.shape != (len(t), 60, 7, 18): raise ValueError('Reference shape')
        for k in range(0, len(t), 64):
            idx = t.origin_index.to_numpy()[k:k+64, None] + np.arange(1, 61)[None]
            if not np.array_equal(reference[k:k+64], states[idx].reshape(-1, 60, 7, 18)): raise ValueError('Reference not canonical ERA5')
        add(P2 / f'predictions/reference_{split}.npy', BUNDLE / f'reference_{split}.npy')
        for model, oldname in [('B0', 'B0'), ('B0D', 'B0_daily'), ('B1', 'B1'), ('B2', 'B2_selected')]:
            add(P2 / f'predictions/{oldname}__{split}.npy', BUNDLE / f'point/{model}__{split}.npy')
        for model in ('R2', 'R3_quantile'): add(P2B / f'predictions/{model}__{split}.npy', BUNDLE / f'rain/{model}__{split}.npy')
        add(P2B / f'predictions/R1_probability__{split}.npy', BUNDLE / f'probability/R1__{split}.npy')
        add(P2C / f'probabilities/C_selected__{split}.npy', BUNDLE / f'probability/Phase2C_selected__{split}.npy')
        for policy in POLICIES: add(P2C / f'decisions/{policy}__{split}.npy', BUNDLE / f'policy/{policy}__{split}.npy')
    train = common[common.split.eq('train')].copy(); train['origin_index'] = np.searchsorted(hours, train.origin_hour)
    if len(train) != 9274: raise ValueError('Train intersection differs')
    indices = np.unique(train.origin_index.to_numpy()[:, None] - np.arange(28)[None])
    normalization = base.read(root / CANONICAL / 'normalization.json')['L28_H60']
    if not np.array_equal(indices, normalization['state_indices']): raise ValueError('Train scaler lineage')
    a = states[indices].transpose(1, 0, 2, 3).reshape(7, -1)
    if not np.allclose(a.mean(axis=1), normalization['mean'], rtol=1e-12, atol=1e-9) or not np.allclose(a.std(axis=1), normalization['scale'], rtol=1e-12, atol=1e-9): raise ValueError('Train-only normalization')
    for split, frame in [('train', train)] + [(s, pd.read_parquet(root / P2 / f'predictions/origins_{s}.parquet')) for s in ('validation', 'test')]:
        idx = frame.origin_index.to_numpy()[:, None] + np.arange(-27, 61)[None]
        if np.any(qc[idx]) or not np.isfinite(states[idx]).all(): raise ValueError('History/target invalid or gap')
    train_end = int(train.origin_hour.max() + 360); val_start = cohorts['validation']['first_hour'] + 6
    if train_end >= val_start or cohorts['validation']['last_hour'] + 360 >= cohorts['test']['first_hour'] + 6: raise ValueError('Cross-split label overlap')
    folder = (root / REGISTRY).parent; folder.mkdir(parents=True)
    train_file = folder / 'train_origins.parquet'; train.to_parquet(train_file, index=False)
    add(train_file.relative_to(root), BUNDLE / 'origins_train.parquet')
    for rel in (P2, P2B, P2C):
        for n in ('experiment_manifest.json', 'import_receipt.json', 'config.json', 'environment.json', 'selection_lock.json', 'methods_report.md', 'results_report.md', 'metric_dictionary.csv'):
            if (root / rel / n).is_file(): add(rel / n, BUNDLE / 'metadata' / rel.name / n)
    add(P2C / 'calibration_metrics.csv', BUNDLE / 'metadata/frozen_probability_metrics.csv')
    add(P2 / 'models/model_registry.json', BUNDLE / 'lightgbm/models/model_registry.json')
    add(P2 / 'models/inference_contract.json', BUNDLE / 'lightgbm/models/inference_contract.json')
    for n in ('smoke_input.npz', 'smoke_expected.npy'): add(P2 / 'models' / n, BUNDLE / 'lightgbm/models' / n)
    selected = base.read(root / P2 / 'models/model_registry.json')['heads']
    used = set()
    for target in ('2t', '2d', '10u', '10v', 'tp', 'ssr', 'str'):
        n = selected['B2_selected__' + target]['artifact']
        if n not in used: add(P2 / n, BUNDLE / 'lightgbm' / n); used.add(n)
    schema = base.read(root / CANONICAL / 'schema.json')
    if schema['channels'] != ['2t', '2d', '10u', '10v', 'tp', 'ssr', 'str'] or schema['available_at'] != 'UNKNOWN/null; never substituted by valid_time': raise ValueError('Canonical source contract')
    if not pd.read_parquet(root / CANONICAL / 'time_metadata.parquet').available_at.isna().all(): raise ValueError('Availability contract changed')
    if guard != protection_guard(root): raise ValueError('Production changed')
    r = dict(status='VERIFIED_FROZEN', at=base.stamp(), dataset=DATASET, canonical_manifest_sha256=base.DATA_HASH,
        source_experiments=originals, original_artifacts_verified=original_count, files=files, cohorts=cohorts,
        train_origins=9274, normalization_key='L28_H60', normalization=normalization, dataset_verification=data_verification,
        schema=schema, production_guard=guard, retrospective=True, available_at=None,
        scope='Surface ERA5 + frozen independent-AI baselines only; no future NWP/MOS/Gold/soil predictors')
    base.write(root / REGISTRY, r)
    return r


def verify_frozen(root=ROOT, bundle=False):
    root = Path(root); r = base.read(root / REGISTRY)
    if r['status'] != 'VERIFIED_FROZEN' or r['dataset'] != DATASET or r['canonical_manifest_sha256'] != base.DATA_HASH: raise ValueError('Frozen registry identity')
    for name, i in r['files'].items():
        f = root / base.safe_name(name if bundle else i['source'])
        if f.is_symlink() or f.stat().st_size != i['bytes'] or base.sha(f) != i['sha256']: raise ValueError('Frozen file changed: ' + str(f))
    return r


def verify_input(root):
    root = Path(root); m = base.read(root / 'dataset_upload_manifest.json')
    if m['phase'] != '3' or m['experiment_id'] != EXPERIMENT or m.get('handoff_version')!=HANDOFF_VERSION: raise ValueError('Input identity: attach Phase3 handoff v3 with the current notebook')
    for n, i in m['files'].items():
        f = root / base.safe_name(n)
        if f.is_symlink() or f.stat().st_size != i['bytes'] or base.sha(f) != i['sha256']: raise ValueError('Input checksum ' + n)
    verify_frozen(root, bundle=True)
    if base.sha(root / REGISTRY) != m['frozen_registry_sha256']: raise ValueError('Input registry differs')
    return dict(status='VERIFIED', files=len(m['files']), phase='3', scope='hash/schema; no training/evaluation')


def local_tests(root=ROOT):
    root = Path(root); log = root / '.runtime/weather_ai_kaggle/phase3_local_tests.log'; log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, '-m', 'pytest', 'tests/test_weather_ai_phase3.py', 'tests/test_era5_state_dataset.py', '-q']
    r = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log.write_text(json.dumps(cmd) + '\n' + r.stdout, encoding='utf-8')
    if r.returncode: raise RuntimeError('Local tests failed; retain ' + str(log))
    return dict(status='VERIFIED', log=str(log), summary=r.stdout.strip().splitlines()[-1])


def prepare(output, root=ROOT):
    from pipelines.weather.era5_state_dataset import protection_guard
    root = Path(root); output = Path(output)
    if output.exists(): raise FileExistsError('New upload version required')
    registry = verify_frozen(root); guard = protection_guard(root)
    log = root / '.runtime/weather_ai_kaggle/phase3_local_tests.log'
    if not log.is_file() or ' failed' in log.read_text(encoding='utf-8'): raise ValueError('Run local-tests before preparation')
    payload = output / 'payload'; payload.mkdir(parents=True)
    try:
        for dest, i in registry['files'].items():
            d = payload / dest; d.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(root / i['source'], d)
        sources = [FOLDER, Path('training/weather_ai_phase3'), REGISTRY, Path('kaggle/weather_ai/phase2'),
            Path('kaggle/weather_ai/phase2b'), Path('training/weather_ai_baseline'), Path('training/weather_ai_phase2b'),
            Path('pipelines/weather/era5_state_dataset.py'), Path('pipelines/weather/research_reporting.py'),
            Path('tests/test_weather_ai_phase3.py'), Path('tests/test_era5_state_dataset.py'), Path('AGENTS.md'), Path('README.md'),
            Path('docs/weather/WEATHER_AI_RESEARCH_REPORTING.md'), Path('reports/weather_ai/research_plan.md'),
            Path('reports/weather_ai/model_feasibility.md'), Path(f'reports/weather_ai/phase1/{DATASET}/dataset_report.md'),
            Path('reports/weather_ai/phase2b_reviews') / P2B.name / 'results_interpretation.md',
            Path('reports/weather_ai/phase2c_reviews') / P2C.name / 'results_interpretation.md']
        for rel in sources:
            d = payload / rel; d.parent.mkdir(parents=True, exist_ok=True)
            if (root / rel).is_dir(): shutil.copytree(root / rel, d, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            else: shutil.copy2(root / rel, d)
        (payload / 'sources').mkdir(exist_ok=True); shutil.copy2(log, payload / 'sources/local_preparation_tests.log')
        for failed in log.parent.glob('phase3_local_tests_attempt*_failed.log'):
            shutil.copy2(failed,payload/'sources'/failed.name)
        base.write(payload / 'dataset_upload_manifest.json', dict(status='PREPARED_FOR_KAGGLE', phase='3', experiment_id=EXPERIMENT,handoff_version=HANDOFF_VERSION,
            at=base.stamp(), frozen_registry_sha256=base.sha(root / REGISTRY), files=base.files(payload), numerical_results='NOT_AVAILABLE'))
        check = verify_input(payload); base.write(output / 'verification.json', check)
        info = base.archive(payload, output / 'weather_ai_phase3_input.zip'); base.write(output / 'zip_checksum.json', info)
        if protection_guard(root) != guard: raise ValueError('Production changed')
        base.write(output / 'production_guard.json', dict(status='VERIFIED', before=guard, after=protection_guard(root)))
        return dict(status='PREPARED_FOR_KAGGLE', archive=info, verification=check)
    except BaseException:
        base.write(output / 'failed_preparation.json', dict(status='FAILED', at=base.stamp(), traceback=traceback.format_exc())); raise


def verify_archive(output, root=ROOT):
    from pipelines.weather.era5_state_dataset import protection_guard
    output = Path(output); root = Path(root); info = base.read(output / 'zip_checksum.json'); path = Path(info['path'])
    if not path.is_absolute(): path = root / path
    if path.stat().st_size != info['bytes'] or base.sha(path) != info['sha256']: raise ValueError('ZIP sidecar mismatch')
    with zipfile.ZipFile(path) as z:
        m = json.loads(z.read('dataset_upload_manifest.json'))
        if len(z.namelist()) != len(set(z.namelist())) or set(z.namelist()) != set(m['files']) | {'dataset_upload_manifest.json'}: raise ValueError('ZIP coverage/duplicates')
        for n, i in m['files'].items():
            base.safe_name(n); h = hashlib.sha256(); count = 0
            with z.open(n) as f:
                for b in iter(lambda: f.read(1024 ** 2), b''): count += len(b); h.update(b)
            if count != i['bytes'] or h.hexdigest() != i['sha256']: raise ValueError('ZIP CRC/hash ' + n)
        for n in CODE:
            if base.sha(root / n) != m['files'][n]['sha256']: raise ValueError('Source differs from sealed ZIP ' + n)
    if protection_guard(root)!=base.read(root/REGISTRY)['production_guard']:raise ValueError('Production guard differs from frozen preparation')
    r = dict(status='VERIFIED', at=base.stamp(), files=len(m['files']), archive=info, all_entries_crc_sha256=True)
    base.write(output / 'postseal_verification.json', r); return r


def notebook(root=ROOT):
    root=Path(root);cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.splitlines(keepends=True)))
    md('# Phase3 — multivariate causal TCN, Kaggle-first\n\nPREPARED_FOR_KAGGLE. No local weather training or skill results. Read the protocol before Run All. All baselines/cohorts are frozen. Historical test is exploratory.\n\n'+(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8'))
    code('''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess
INPUT_PATH=None
INSTALL_DEPENDENCIES=True
DEVICE='auto'  # auto chooses a present NVIDIA GPU or CPU BEFORE isolated runtime setup; override cpu/cuda explicitly
RUN_STAGE='all'  # all, smoke, train, predict, evaluate, package
MAX_NEW_EPOCHS=None  # e.g. 20; pauses after committed epochs, never drops a trial
CHECKPOINT_PATH=None
EXPERIMENT_ID='EXPERIMENT_TOKEN'
WORKSPACE=Path('/kaggle/working/weather_ai_phase3_workspace_v3')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Run on Kaggle'
assert RUN_STAGE in ('all','smoke','train','predict','evaluate','package')
assert DEVICE in ('auto','cpu','cuda')
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase3_input.zip'))
    if not choices: choices=[p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase')=='3']
    if len(choices)!=1: raise RuntimeError('Attach one Phase3 input Dataset or set INPUT_PATH: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input'))
def input_bytes(name):
    if INPUT_PATH.is_dir(): return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z:return z.read(name)
assert json.loads(input_bytes('dataset_upload_manifest.json')).get('handoff_version')==3, 'Attach the NEW Phase3 input v3 Dataset; this notebook must not use input v1/v2'
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='BOOT_HASH','Notebook/Dataset bootstrap mismatch'
path=Path('/kaggle/working/weather_ai_phase3_bootstrap.py');path.write_bytes(module)
spec=importlib.util.spec_from_file_location('bootstrap3',path);bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
if DEVICE=='auto':
    try:
        probe=subprocess.run(['nvidia-smi','--query-gpu=name','--format=csv,noheader'],capture_output=True,text=True)
        DEVICE='cuda' if probe.returncode==0 and probe.stdout.strip() else 'cpu'
    except FileNotFoundError:DEVICE='cpu'
print('Locked requested device:',DEVICE)
'''.replace('EXPERIMENT_TOKEN',EXPERIMENT).replace('BOOT_HASH',base.sha(root/'kaggle/weather_ai/phase2/pipeline.py')))
    md('## Environment and preflight\n\nHandoff v3: import this notebook AND input v3 in a fresh session, then Run All without editing cells. Internet On for binary dependencies only. No weather/pretrained download. GPU is optional; no automatic CPU fallback after a CUDA failure. Torch/cuDNN/device/RAM/disk logs are retained. Agg/wrapt isolated worker avoids modifying the notebook kernel. Pip download caching is disabled. Reviewed minimums are 4 GiB available RAM and 10 GiB free disk AFTER installation; the storage estimate is not a measured peak or completion guarantee. Measurements and policy are included in the result provenance.')
    code('''RUNTIME=Path('/kaggle/working/weather_ai_phase3_runtime_v1_'+DEVICE)
os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
os.environ['PIP_NO_CACHE_DIR']='1'  # Binary download cache is not a scientific artifact.
import shutil
print('Free disk BEFORE runtime/input setup (GiB):',round(shutil.disk_usage('/kaggle/working').free/1024**3,3))
requirements=input_bytes('kaggle/weather_ai/phase3/requirements_kaggle.txt').decode()
torch_profile='torch==2.9.1+cu126\\n--extra-index-url https://download.pytorch.org/whl/cu126\\n' if DEVICE=='cuda' else 'torch==2.9.1+cpu\\n--extra-index-url https://download.pytorch.org/whl/cpu\\n'
PYTHON=bootstrap.prepare_runtime(requirements+'\\n'+torch_profile,RUNTIME,allow_install=INSTALL_DEPENDENCIES)
WORKSPACE=bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
print('Free disk AFTER runtime/input setup (GiB):',round(shutil.disk_usage('/kaggle/working').free/1024**3,3))
def worker(stage):
    launcher="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";runpy.run_module('weather_ai.phase3.pipeline',run_name='__main__')"
    cmd=[str(PYTHON),'-I','-u','-c',launcher,'worker','--root',str(WORKSPACE),'--stage',stage,'--device',DEVICE]
    if CHECKPOINT_PATH:cmd+=['--checkpoint',str(CHECKPOINT_PATH)]
    if MAX_NEW_EPOCHS is not None:cmd+=['--max-new-epochs',str(MAX_NEW_EPOCHS)]
    with (RUNTIME/(stage+'.log')).open('w',encoding='utf-8') as log:
        log.write(json.dumps(cmd)+'\\n');log.flush()
        process=subprocess.Popen(cmd,env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in process.stdout:print(line,end='');log.write(line);log.flush()
        if process.wait():raise RuntimeError('Worker failed: retain logs/checkpoint; do not relabel partial research as complete')
worker('verify')
print((WORKSPACE/'kaggle/weather_ai/phase3/PROTOCOL.md').read_text())
''')
    md('## Progressive experiment\n\nTrain-only engineering smoke, ten locked base fits, full validation architecture selection, two additional seeds, selection lock, test predictions once, paired comparisons/ablation,18 figure families, reproduction, export. MAX_NEW_EPOCHS is a resumable slice, not a smaller scientific experiment. Never tune using test results.')
    code('worker(RUN_STAGE)\n')
    md('## Export and inspection\n\nDownload completed ZIP and original checksum. A checkpoint is not a completed result. Failed/incomplete markers remain visible. Read all support, non-improvements, seeds and limitations; numerical skill and operational gates are separate. Independent visual QA is needed after download.')
    code('''from IPython.display import display,FileLink
for name in ['weather_ai_phase3_results.zip','weather_ai_phase3_results_checksum.json',EXPERIMENT_ID+'_checkpoint.zip',EXPERIMENT_ID+'_failed_checkpoint.zip']:
    p=Path('/kaggle/working')/name
    if p.is_file():display(FileLink(str(p)))
    else:print('NOT_AVAILABLE:',name)
out=WORKSPACE/'reports/weather_ai/phase3'/EXPERIMENT_ID
if (out/'phase3_conclusion.md').exists():print((out/'phase3_conclusion.md').read_text())
''')
    base.write(root/FOLDER/'weather_ai_phase3.ipynb',dict(nbformat=4,nbformat_minor=5,cells=cells,metadata=dict(kernelspec=dict(name='python3',language='python',display_name='Python 3'),language_info=dict(name='python'),weather_ai=dict(experiment_id=EXPERIMENT,status='PREPARED_FOR_KAGGLE'))))
    return dict(status='PREPARED_FOR_KAGGLE',notebook=str(root/FOLDER/'weather_ai_phase3.ipynb'))


def storage_estimate(root, cfg):
    """Tensor/copy/ZIP planning estimate, never a measured disk peak."""
    from training.weather_ai_phase3.model import ForecastTCN
    registry=base.read(Path(root)/REGISTRY)
    model_sizes=[]
    for t in cfg['trials']:
        arch=dict(L=t['L'],width=t['width'],dilations=t['dilations'],
            kernel_size=cfg['kernel_size'],dropout=cfg['dropout'],decoder_width=cfg['decoder_width'])
        model=ForecastTCN(arch,registry['normalization']['mean'],registry['normalization']['scale'])
        model_sizes.append(sum(x.numel()*x.element_size() for x in model.state_dict().values()))
    predictions=sum(registry['cohorts'][s]['origins'] for s in SPLITS)*cfg['lead_steps']*len(cfg['channels'])*18*4*(cfg['scientific_fits']+1)
    frozen=sum(i['bytes'] for i in registry['files'].values())
    epoch_tensors=max(model_sizes)*3*cfg['max_epochs']*cfg['scientific_fits']
    total=2*(predictions+frozen+epoch_tensors)
    return dict(status='PROPOSED',prediction_tensor_bytes=predictions,frozen_copy_bytes=frozen,
        epoch_tensor_estimate_bytes=epoch_tensors,normal_tensor_copy_zip_estimate_bytes=total,
        normal_tensor_copy_zip_estimate_gib=total/1024**3,actual_peak_disk_bytes=None,
        formula='2 * (float32 predictions for 12 models + fixed mean; frozen copy; 3 * largest model tensors * max epochs * fits)',
        exclusions='NPY/NPZ headers, optimizer scalar metadata, CSV/PNG/source/logs, ZIP overhead, stale outputs and repeated checkpoint archives; not a hard upper bound')


def resource_preflight(root, environment, disk_free, policy=None):
    """Apply the versioned engineering policy and record exact measurements."""
    root=Path(root);gib=1024**3
    policy=policy or dict(policy_version='handoff_v3_storage_review',minimum_available_ram_gib=4,minimum_free_disk_gib=10)
    minimum_ram=float(policy['minimum_available_ram_gib']);minimum_disk=float(policy['minimum_free_disk_gib'])
    ram=int(environment['ram_available']);disk_free=int(disk_free)
    measured=dict(ram_available_bytes=ram,disk_free_bytes=disk_free,
        ram_available_gib=ram/gib,disk_free_gib=disk_free/gib,
        required_ram_bytes=int(minimum_ram*gib),required_disk_bytes=int(minimum_disk*gib),policy=policy,
        scope='same worker process, after dependency and input installation')
    print('Resource preflight: RAM available %.3f GiB (need >=%g); '
          'disk free %.3f GiB (need >=%g); /kaggle/working' % (ram/gib,minimum_ram,disk_free/gib,minimum_disk),flush=True)
    if ram<minimum_ram*gib or disk_free<minimum_disk*gib:
        failure=dict(status='FAILED',at=base.stamp(),stage='resources',environment=environment,
            disk_free=disk_free,resources=measured)
        path=root/'phase3_preflight_failed.json'
        # Keep earlier attempts rather than losing them on every retry.
        base.write(root/('phase3_preflight_failed_'+str(__import__('time').time_ns())+'.json'),failure)
        base.write(path,failure)
        raise RuntimeError('Resource preflight failed: available RAM %.3f GiB / required %g; '
            'free disk %.3f GiB / required %g AFTER install. Details: %s. '
            'Check pip download cache and stale runtimes; do not bypass the guard or reduce scientific scope.'
            % (ram/gib,minimum_ram,disk_free/gib,minimum_disk,path))
    return measured


def worker(root,stage,device,max_new_epochs=None,checkpoint=None):
    os.environ['MPLBACKEND']='Agg';os.environ['CUBLAS_WORKSPACE_CONFIG']=':4096:8'
    from training.weather_ai_baseline.experiment import require_kaggle, CheckpointPause
    require_kaggle();root=Path(root);check=verify_input(root)
    from training.weather_ai_phase3 import experiment as e,evaluation as ev
    try:cfg,dev=e.configure(root,device)
    except BaseException:
        failure=root/'phase3_preflight_failed.json';base.write(failure,dict(status='FAILED',at=base.stamp(),stage='runtime/device configuration',traceback=traceback.format_exc()))
        raise
    if stage=='verify':
        env=e.environment(dev);free=shutil.disk_usage('/kaggle/working').free
        resources=resource_preflight(root,env,free,cfg['resource_preflight'])
        estimate=storage_estimate(root,cfg)
        print('Storage planning estimate %.3f GiB; actual peak NOT_AVAILABLE' % estimate['normal_tensor_copy_zip_estimate_gib'],flush=True)
        check.update(environment=env,disk_free=free,resources=resources,storage_estimate=estimate);base.write(root/'phase3_preflight.json',check);return check
    out=root/'reports/weather_ai/phase3'/EXPERIMENT
    if checkpoint:
        if not out.exists():base.restore_checkpoint(checkpoint,out)
        elif not (out/'protocol_lock.json').is_file():raise ValueError('Existing output is not resumable')
    try:
        if stage=='smoke':
            out.mkdir(parents=True,exist_ok=True);return e.smoke_training(root,out,cfg,dev)
        if stage in ('all','train'):e.train(root,device,max_new_epochs)
        if stage in ('all','predict'):e.predict(root,device)
        if stage in ('all','evaluate'):ev.evaluate(root,out,device)
        if stage in ('all','package'):
            ev.package(root,out);info=base.archive(out,Path('/kaggle/working/weather_ai_phase3_results.zip'))
            base.write(Path('/kaggle/working/weather_ai_phase3_results_checksum.json'),info);return info
    except CheckpointPause:
        target=Path('/kaggle/working')/(EXPERIMENT+'_checkpoint.zip')
        if target.exists():target=target.with_name(EXPERIMENT+'_checkpoint_'+str(__import__('time').time_ns())+'.zip')
        return base.checkpoint(out,target)
    except BaseException:
        if out.exists():
            failures=out/'failures';failures.mkdir(exist_ok=True);base.write(failures/(str(__import__('time').time_ns())+'.json'),dict(status='FAILED',at=base.stamp(),traceback=traceback.format_exc(),stage=stage))
            base.write(out/'RUN_INCOMPLETE.json',dict(status='FAILED_OR_INCOMPLETE',stage=stage))
            target=Path('/kaggle/working')/(EXPERIMENT+'_failed_checkpoint_'+str(__import__('time').time_ns())+'.zip');base.checkpoint(out,target)
        raise
    target=Path('/kaggle/working')/(EXPERIMENT+'_checkpoint_'+str(__import__('time').time_ns())+'.zip')
    return base.checkpoint(out,target)


def trusted_result_sources(out,root=ROOT):
    """Resolve a result against a locally sealed handoff, never downloaded code.

    v1/v2 runs remain importable after engineering-only v3 changes. Local model,
    training and scientific evaluation implementations must still be compatible.
    """
    out=Path(out);root=Path(root);m=base.read(out/'experiment_manifest.json')
    input_hash=base.sha(out/'sources/input_manifest.json')
    candidates=[root] if (root/'dataset_upload_manifest.json').is_file() else []
    candidates+=sorted((root/'.runtime/weather_ai_kaggle').glob('phase3_upload_v*_*/payload'))
    for candidate in candidates:
        manifest=candidate/'dataset_upload_manifest.json'
        if not manifest.is_file() or base.sha(manifest)!=input_hash:continue
        local=base.read(manifest)
        if local.get('phase')!='3' or local.get('experiment_id')!=EXPERIMENT:continue
        for name in CODE+[(FOLDER/'config.json').as_posix()]:
            pin=local['files'].get(name);path=candidate/base.safe_name(name)
            if not pin or path.is_symlink() or path.stat().st_size!=pin['bytes'] or base.sha(path)!=pin['sha256']:
                raise ValueError('Local sealed source changed: '+name)
            if name in CODE and m['code_sha256'].get(name)!=pin['sha256']:raise ValueError('Result differs from sealed source: '+name)
        if base.sha(out/'config.json')!=local['files'][(FOLDER/'config.json').as_posix()]['sha256']:raise ValueError('Result differs from sealed config')
        if candidate!=root:
            archive=candidate.parent/'weather_ai_phase3_input.zip';side=base.read(candidate.parent/'zip_checksum.json')
            if archive.stat().st_size!=side['bytes'] or base.sha(archive)!=side['sha256']:raise ValueError('Local sealed handoff archive changed')
            with zipfile.ZipFile(archive) as z:
                if hashlib.sha256(z.read('dataset_upload_manifest.json')).hexdigest()!=input_hash:raise ValueError('Local archive/input manifest differs')
        for name in ('model.py','experiment.py'):
            rel=Path('training/weather_ai_phase3')/name
            if base.sha(root/rel)!=base.sha(candidate/rel):raise ValueError('Unsupported inference/training source version')
        # Only packaging and preparation reporting changed across these handoffs.
        def scientific_tree(path):
            tree=ast.parse(path.read_text(encoding='utf-8'))
            tree.body=[n for n in tree.body if not (isinstance(n,ast.FunctionDef) and n.name in ('package','preparation_report'))]
            return ast.dump(tree,include_attributes=False)
        rel=Path('training/weather_ai_phase3/evaluation.py')
        if scientific_tree(root/rel)!=scientific_tree(candidate/rel):raise ValueError('Unsupported scientific evaluator version')
        return candidate,dict(source='live locked input' if candidate==root else 'locally sealed preparation',
            handoff_version=local.get('handoff_version',1),input_manifest_sha256=input_hash,
            trusted_source_root=str(candidate),downloaded_code_executed=False)
    raise ValueError('No locally sealed handoff matches result source/config; do not execute downloaded code')


def validate_prediction_file(path,origins):
    """Close the mmap on success and error so Windows can clean import staging."""
    import numpy as np
    values=np.load(path,mmap_mode='r',allow_pickle=False)
    try:
        if values.shape!=(origins,60,7,18) or values.dtype!=np.float32 or not np.isfinite(values).all() or np.any(values[:,:,[4,5],:]<0):
            raise ValueError('Prediction shape/range/physical support')
    finally:
        if getattr(values,'_mmap',None) is not None:values._mmap.close()


def validate_result(out,root=ROOT):
    import numpy as np
    import pandas as pd
    from PIL import Image
    from training.weather_ai_phase3 import experiment as e,evaluation as ev
    from training.weather_ai_phase3.model import CHANNELS,UNITS,LAT,LON,ForecastTCN,receptive_field,VERSION
    root=Path(root);out=Path(out);m=base.read(out/'experiment_manifest.json')
    if m['status']!='PHASE3_COMPLETED' or m['experiment_id']!=EXPERIMENT or m['dataset']!=DATASET or (out/'RUN_INCOMPLETE.json').exists():raise ValueError('Incomplete/incompatible result')
    base.check_files(out,m['files'],'experiment_manifest.json')
    source_root,source_provenance=trusted_result_sources(out,root);cfg=base.read(source_root/FOLDER/'config.json')
    if m['frozen_registry_sha256']!=base.sha(root/REGISTRY) or base.read(out/'config.json')!=cfg:raise ValueError('Frozen config/input differs')
    for n in CODE:
        if m['code_sha256'][n]!=base.sha(source_root/n) or m['code_sha256'][n]!=base.sha(out/'sources/code_snapshot'/n):raise ValueError('Trusted source mismatch '+n)
    frozen=base.read(root/REGISTRY)
    for n,i in frozen['files'].items():
        f=out/base.safe_name(n)
        if base.sha(f)!=i['sha256'] or f.stat().st_size!=i['bytes']:raise ValueError('Frozen output context changed '+n)
    c=base.read(out/'models/inference_contract.json')
    if (c['experiment_id']!=EXPERIMENT or c['dataset']!=DATASET or c['model_version']!=VERSION or c['channels']!=list(CHANNELS) or c['units']!=list(UNITS) or
        c['latitude']!=LAT.tolist() or c['longitude']!=LON.tolist() or c['output_shape']!=[60,7,6,3] or c['horizons']!=cfg['horizons'] or c['timestep_hours']!=6 or
        c['mean']!=frozen['normalization']['mean'] or c['scale']!=frozen['normalization']['scale'] or c['operational_compatibility']!='NOT_AVAILABLE' or c['spatial_encoder'] or c['probabilistic_head']):raise ValueError('Inference tensor/unit/source contract')
    registry=base.read(out/'models/model_registry.json');selection=base.read(out/'selection_lock.json');trials=pd.read_csv(out/'trial_registry.csv')
    if len(trials)!=12 or trials.model_id.duplicated().any() or not trials.status.eq('COMPLETE').all():raise ValueError('Incomplete trial scope')
    if selection['status']!='LOCKED_BEFORE_TEST' or selection['test_used_for_selection'] or selection['registry_sha256']!=base.sha(out/'models/model_registry.json') or selection['trial_registry_sha256']!=base.sha(out/'trial_registry.csv'):raise ValueError('Selection lock mismatch')
    if selection['protocol']!=base.read(out/'protocol_lock.json') or selection['protocol']['code_sha256']!=m['code_sha256'] or selection['protocol']['config_sha256']!=base.sha(out/'config.json'):raise ValueError('Protocol lock mismatch')
    if base.sha(out/'sources/input_manifest.json')!=selection['protocol']['input_manifest_sha256'] or base.read(out/'sources/frozen_registry.json')!=frozen:raise ValueError('Input snapshot differs from locked training input')
    base_trials=trials[trials.seed.eq(cfg['seed'])]
    winner=base_trials.sort_values(['validation_score','trial_id']).iloc[0].trial_id
    expected={t['trial_id']+'_s'+str(cfg['seed']) for t in cfg['trials']}|{winner+'_s'+str(s) for s in cfg['repetition_seeds'][1:]}
    if set(registry['models'])!=expected or set(trials.model_id)!=expected or registry['selected_seed_ids']!=[winner+'_s'+str(s) for s in cfg['repetition_seeds']]:raise ValueError('Architecture/seed selection changed')
    for name,r in registry['models'].items():
        t=next(t for t in cfg['trials'] if t['trial_id']==r['trial_id']);a=e.architecture(t,cfg)
        if r['architecture']!=a or r['receptive_field']!=receptive_field(a['kernel_size'],a['dilations']):raise ValueError('Architecture contract')
        model=ForecastTCN(a,c['mean'],c['scale'])
        if sum(p.numel() for p in model.parameters() if p.requires_grad)!=r['parameters']:raise ValueError('Parameter count')
        path=out/'models'/base.safe_name(r['weights'])
        if base.sha(path)!=r['sha256']:raise ValueError('Weight mismatch')
    curves=pd.read_csv(out/'learning_curves.csv')
    if set(curves.model)!=expected or curves.duplicated(['model','epoch']).any() or not np.isfinite(curves[['train_objective','validation_scaled_MAE','gradient_norm_max']]).all().all():raise ValueError('Learning curves/gradients')
    for row in trials.itertuples():
        r=registry['models'][row.model_id];curve=curves[curves.model.eq(row.model_id)].sort_values('epoch')
        if not np.array_equal(curve.epoch,np.arange(1,row.epochs+1)) or row.epochs>cfg['max_epochs'] or row.epochs<1:raise ValueError('Epoch scope')
        best=curve[curve.epoch.eq(row.best_epoch)]
        if len(best)!=1 or not np.isclose(best.validation_scaled_MAE.iloc[0],row.validation_score,rtol=1e-10,atol=1e-10):raise ValueError('Best validation checkpoint mismatch')
        if r['seed']!=row.seed or r['best_epoch']!=row.best_epoch or r['parameters']!=row.parameters or row.model_id!=row.trial_id+'_s'+str(row.seed):raise ValueError('Trial/seed registry mismatch')
        if not curve.training_origins.eq(9274).all() or not curve.validation_origins.eq(1404).all():raise ValueError('Training population silently reduced')
    for split,i in frozen['cohorts'].items():
        if base.sha(out/f'predictions/origins_{split}.parquet')!=i['sha256']:raise ValueError('Cohort changed')
        names={p.name.split('__')[0] for p in (out/'predictions').glob('*__'+split+'.npy')}
        if names!=expected|{'TCN_ensemble'}:raise ValueError('Prediction coverage')
        for name in names:
            validate_prediction_file(out/f'predictions/{name}__{split}.npy',i['origins'])
    prediction_lock=base.read(out/'predictions_lock.json')
    if prediction_lock['selection_lock_sha256']!=base.sha(out/'selection_lock.json'):raise ValueError('Prediction selection pin')
    for n,h in prediction_lock['sha256'].items():
        if base.sha(out/base.safe_name(n))!=h:raise ValueError('Locked prediction changed')
    for name in ev.TABLES+['learning_curves','trial_registry','metric_dictionary','limitations','figure_index','non_improvements','failed_trials','processing_metrics']:pd.read_csv(out/(name+'.csv'))
    lead=pd.read_csv(out/'metrics_by_lead.csv');grouped=pd.read_csv(out/'model_comparison.csv')
    if len(lead)!=3*17*7*60 or len(grouped)!=3*17*7*4 or lead.duplicated(['split','model','target','lead_hours']).any():raise ValueError('Continuous metric identity coverage')
    for table in (lead,grouped):
        if not np.isfinite(table[['MAE','RMSE','Bias']]).all().all() or not table.unit.eq(table.target.map(dict(zip(CHANNELS,UNITS)))).all():raise ValueError('Continuous metric units/values')
        if set(table.model)!=expected|{'TCN_ensemble'}|set(POINT) or set(table.target)!=set(CHANNELS) or set(table.split)!=set(SPLITS):raise ValueError('Metric target/model/split coverage')
        sizes=table.split.map({s:i['origins'] for s,i in frozen['cohorts'].items()})*18
        steps=table.lead_group.map({g:b-a for g,(a,b) in ev.GROUPS.items()}).fillna(1)
        if not table.N.eq(sizes*steps).all():raise ValueError('Metric cohort population')
    rain=pd.read_csv(out/'rain_event_metrics.csv')
    if len(rain)!=3*24*4*64 or not rain[['hits','misses','false_alarms','correct_negatives']].sum(axis=1).eq(rain.N).all():raise ValueError('Rain contingency coverage/counts')
    if rain.duplicated(['split','model','lead_group','lead_hours','threshold_mm_6h']).any() or set(rain.threshold_mm_6h)!=set(cfg['rain_thresholds']):raise ValueError('Rain sample identity')
    sizes=rain.split.map({s:i['origins'] for s,i in frozen['cohorts'].items()})*18
    steps=rain.lead_group.map({g:b-a for g,(a,b) in ev.GROUPS.items()}).fillna(1)
    if not rain.N.eq(sizes*steps).all() or not rain.events.eq(rain.hits+rain.misses).all():raise ValueError('Rain support/cohort')
    for metric in ['POD','FAR','CSI','ETS']:
        empty=rain[metric+'_denominator'].eq(0)
        if not rain.loc[empty,metric].isna().all() or not rain.loc[empty,metric+'_status'].eq('NOT_AVAILABLE').all():raise ValueError('Undefined rain metric misreported')
    figures=pd.read_csv(out/'figure_index.csv')
    if set(figures.figure)!={n+'.png' for n in ev.FIGURE_NAMES} or len(figures)!=18:raise ValueError('Figure scope')
    for row in figures.itertuples():
        if row.dpi<300 or row.dataset_version!=DATASET or row.model_version!=EXPERIMENT:raise ValueError('Figure metadata')
        for n in row.source_csv.split(';'):
            if not (out/base.safe_name(n)).is_file():raise ValueError('Figure table provenance')
        with Image.open(out/'figures'/base.safe_name(row.figure)) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299.9:raise ValueError('Figure format/DPI')
            im.verify()
    for name in ('verification.json','reproduction.json'):
        if base.read(out/name)['status']!='VERIFIED':raise ValueError('Missing verification/reproduction')
    reproduction=base.read(out/'reproduction.json')
    if set(reproduction['metric_tables'])!=set(ev.TABLES) or not reproduction['metric_tables_byte_identical'] or reproduction['figures_regenerated']!=18 or not reproduction['figure_bytes_identical']:raise ValueError('Partial reproduction scope')
    qa=base.read(out/'figure_qa.json')
    if qa['status']!='VERIFIED' or len(qa['automated_title_checks'])!=18 or not all(r['title_within_canvas'] for r in qa['automated_title_checks']):raise ValueError('Incomplete title QA')
    train_complete=base.read(out/'training_complete.json')
    if train_complete['scientific_fits']!=12 or not train_complete['smoke_excluded'] or train_complete['test_used']:raise ValueError('Invalid progressive training scope')
    return dict(status='VERIFIED',files=len(m['files']),scientific_fits=len(trials),smoke=e.smoke(out),source_provenance=source_provenance,scope='hash/schema/selection/fixture only; no local full evaluation')


def import_result(archive,checksum,dry_run=False,root=ROOT):
    from pipelines.weather.era5_state_dataset import protection_guard
    root=Path(root);archive=Path(archive);info=base.read(checksum)
    if archive.stat().st_size!=info['bytes'] or base.sha(archive)!=info['sha256']:raise ValueError('Original results ZIP checksum mismatch')
    guard=protection_guard(root);runtime=root/'.runtime/weather_ai_kaggle/imports';runtime.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='phase3_',dir=runtime) as tmp:
        tmp=Path(tmp);out=tmp/'payload';out.mkdir();base.extract_safe(archive,out);result=validate_result(out,root)
        target=root/'reports/weather_ai/phase3'/EXPERIMENT;models=root/'artifacts/weather/research/weather_ai/phase3'/EXPERIMENT
        if target.exists() or models.exists():raise FileExistsError('Never overwrite accepted research')
        if protection_guard(root)!=guard:raise ValueError('Production changed')
        receipt=dict(status='DRY_RUN_VERIFIED' if dry_run else 'RESULTS_IMPORTED_AND_VERIFIED',at=base.stamp(),experiment_id=EXPERIMENT,
            source_sha256=info['sha256'],verification=result,production_guard_unchanged=True,operational_release='NOT_AVAILABLE')
        if dry_run:return receipt
        staged=tmp/'models';shutil.copytree(out/'models',staged);base.write(out/'import_receipt.json',receipt)
        target.parent.mkdir(parents=True,exist_ok=True);models.parent.mkdir(parents=True,exist_ok=True);staged.rename(models)
        try:out.rename(target)
        except BaseException:models.rename(tmp/'rollback');raise
        return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['freeze', 'local-tests', 'prepare', 'verify-input', 'verify-archive', 'notebook', 'worker', 'import', 'preparation-report'])
    p.add_argument('path', nargs='?', type=Path); p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--stage', choices=['verify', 'all', 'smoke', 'train', 'predict', 'evaluate', 'package'], default='all')
    p.add_argument('--checkpoint', type=Path); p.add_argument('--checksum', type=Path); p.add_argument('--dry-run', action='store_true')
    p.add_argument('--max-new-epochs', type=int); p.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    a = p.parse_args()
    if a.command == 'freeze':
        r = freeze(a.root); r = {k: v for k, v in r.items() if k not in ('files', 'normalization')}
    elif a.command == 'local-tests': r = local_tests(a.root)
    elif a.command == 'prepare': r = prepare(a.path, a.root)
    elif a.command == 'verify-input': r = verify_input(a.path)
    elif a.command == 'verify-archive': r = verify_archive(a.path, a.root)
    elif a.command == 'notebook': r = notebook(a.root)
    elif a.command == 'worker': r = worker(a.root, a.stage, a.device, a.max_new_epochs, a.checkpoint)
    elif a.command == 'preparation-report':
        from training.weather_ai_phase3.evaluation import preparation_report
        r = preparation_report(a.root, a.path)
    else: r = import_result(a.path, a.checksum, a.dry_run, a.root)
    print(json.dumps(r, indent=2))


if __name__ == '__main__': main()

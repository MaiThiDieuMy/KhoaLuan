"""Phase 2C frozen input, Kaggle worker, notebook and trusted result import.

Local commands never fit calibrators, evaluate forecasts, bootstrap or render.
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

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase2 import pipeline as base
from weather_ai.phase2b import pipeline as previous

EXPERIMENT='phase2c_kaggle_v1_20261122'
DATASET=base.DATASET
FOLDER=Path('kaggle/weather_ai/phase2c')
P2=previous.BASE_REL
P2B=Path('reports/weather_ai/phase2b')/previous.EXPERIMENT
REGISTRY=Path('reports/weather_ai/baselines/phase2c_frozen_v1_20261122/baseline_registry.json')
CODE=('kaggle/weather_ai/phase2c/pipeline.py','training/weather_ai_phase2c/experiment.py',
      'training/weather_ai_phase2c/evaluation.py','training/weather_ai_baseline/experiment.py',
      'training/weather_ai_baseline/evaluation.py',
      'training/weather_ai_phase2b/experiment.py','training/weather_ai_phase2b/evaluation.py',
      'kaggle/weather_ai/phase2/pipeline.py','kaggle/weather_ai/phase2b/pipeline.py',
      'pipelines/weather/era5_state_dataset.py','pipelines/weather/research_reporting.py')
REQUIRED_TABLES=('model_comparison','policy_comparison','threshold_trials','calibration_metrics',
    'rain_event_metrics','statistical_comparison','ablation_results','ranking_metrics','ranking_curves',
    'probability_distributions','reliability','sharpness','coherence_checks','stratified_metrics',
    'missed_event_characteristics','trial_registry','metric_dictionary','limitations','figure_index')


def frozen_verify(root):
    root=Path(root);r=base.read(root/REGISTRY)
    if r['dataset']!=DATASET or r['status']!='VERIFIED_FROZEN':raise ValueError('Registry identity')
    for name,i in r['files'].items():
        f=root/base.safe_name(name)
        if f.is_symlink() or f.stat().st_size!=i['bytes'] or base.sha(f)!=i['sha256']:raise ValueError('Frozen input changed: '+name)
    return r


def freeze(root=ROOT):
    import numpy as np
    import pandas as pd
    root=Path(root)
    if (root/REGISTRY).exists():return frozen_verify(root)
    old=previous.verify_frozen(root)
    files={};nodes={}
    for rel,count in [(P2,625),(P2B,252)]:
        folder=root/rel;m=base.read(folder/'experiment_manifest.json')
        if len(m['files'])!=count:raise ValueError('Unexpected original artifact count')
        for n,i in m['files'].items():
            f=folder/base.safe_name(n)
            if f.is_symlink() or f.stat().st_size!=i['bytes'] or base.sha(f)!=i['sha256']:raise ValueError('Baseline changed: '+n)
            files[(rel/n).as_posix()]=i
        for n in ('experiment_manifest.json','import_receipt.json'):
            f=folder/n;files[(rel/n).as_posix()]=dict(bytes=f.stat().st_size,sha256=base.sha(f))
        receipt=base.read(folder/'import_receipt.json')
        if receipt['status']!='RESULTS_IMPORTED_AND_VERIFIED' or receipt['verification']['smoke']['status']!='VERIFIED':raise ValueError('Unaccepted baseline')
        nodes[rel.name]=dict(path=rel.as_posix(),manifest_sha256=base.sha(folder/'experiment_manifest.json'),original_artifacts=count)
        for f in folder.glob('*.csv'):pd.read_csv(f)  # structural readability, no metrics recomputation
    if base.read(root/P2B/'import_receipt.json')['source_sha256']!='bbe5ac7def5ac8ad80ffbccceaff14987e32774f32a7135d239a397f4409bee2':raise ValueError('Phase2B archive pin differs')
    cohorts={}
    for s in ('train_diagnostic','validation','test'):
        a=root/P2B/f'predictions/origins_{s}.parquet';b=root/P2/f'predictions/origins_{s}.parquet'
        if base.sha(a)!=base.sha(b):raise ValueError('Cross-phase cohort mismatch')
        t=pd.read_parquet(a)
        cohorts[s]=dict(origins=len(t),path=(P2B/a.relative_to(root/P2B)).as_posix(),sha256=base.sha(a),
            origin_hours_sha256=hashlib.sha256(t.origin_hour.to_numpy(dtype='<i8').tobytes()).hexdigest(),
            shape=[len(t),60,18,4],first_hour=int(t.origin_hour.min()),last_hour=int(t.origin_hour.max()))
        p=np.load(root/P2B/f'predictions/R1_raw_probability__{s}.npy',mmap_mode='r',allow_pickle=False)
        if list(p.shape)!=cohorts[s]['shape']:raise ValueError('Raw probability header')
    lock=base.read(root/P2B/'selection_lock.json')
    r=dict(status='VERIFIED_FROZEN',at=base.stamp(),dataset=DATASET,dataset_manifest_sha256=base.DATA_HASH,
        experiments=nodes,files=files,cohorts=cohorts,phase2_registry_sha256=base.sha(root/previous.REG_REL),
        input_archive_sha256=dict(phase2_results=old['archive_sha256'],phase2b_results=base.read(root/P2B/'import_receipt.json')['source_sha256'],
            phase2b_input=base.read(root/'.runtime/weather_ai_kaggle/phase2b_upload_v1_20261122/zip_checksum.json')['sha256']),
        models=['B0','B0_daily','B1','R0=Phase2_B2_selected','R1=Phase2B','R2=Phase2B','R3=Phase2B_quantiles'],
        old_cutoffs=lock['decision_cutoffs'],old_calibrators=lock['calibration'],old_projection='equal-weight antitonic L2 projection after sigmoid',
        probability_thresholds=[.1,1,5,10],target='tp',unit='mm/6h',probability_unit='1',interval='(valid_time-6h,valid_time]',
        identity='origin + lead (6..360h) + grid (latitude-major 6x3) + threshold; valid=origin+lead; same cohort across phases',
        validation='2024-01-16<=origin<2025-01-01; subroles in Phase2C config',
        test='2025-01-16<=origin<2026-07-01; already viewed, exploratory',purge_hours=360,
        old_input_feature_contract=(P2B/'models/inference_contract.json').as_posix(),
        available_at=None,operational_release='NOT_AVAILABLE')
    (root/REGISTRY).parent.mkdir(parents=True)
    base.write(root/REGISTRY,r)
    return r


def verify_input(root):
    root=Path(root);m=base.read(root/'dataset_upload_manifest.json')
    if m['phase']!='2C' or m['experiment_id']!=EXPERIMENT:raise ValueError('Input identity')
    for n,i in m['files'].items():
        f=root/base.safe_name(n)
        if f.is_symlink() or f.stat().st_size!=i['bytes'] or base.sha(f)!=i['sha256']:raise ValueError('Input pin: '+n)
    frozen_verify(root)
    if base.sha(root/REGISTRY)!=m['baseline_registry_sha256']:raise ValueError('Registry differs')
    if base.read(root/FOLDER/'config.json')['experiment_id']!=EXPERIMENT:raise ValueError('Config identity')
    return dict(status='VERIFIED',files=len(m['files']),experiment_id=EXPERIMENT,scope='copy/hash/schema only')


def local_tests(root=ROOT):
    root=Path(root);log=root/'.runtime/weather_ai_kaggle/phase2c_local_tests.log';log.parent.mkdir(parents=True,exist_ok=True)
    cmd=[sys.executable,'-m','pytest','tests/test_weather_ai_phase2c.py','tests/test_weather_ai_phase2b.py','tests/test_weather_ai_kaggle.py','-q']
    r=subprocess.run(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    log.write_text(json.dumps(cmd)+'\n'+r.stdout,encoding='utf-8')
    if r.returncode:raise RuntimeError('Local tests failed; see '+str(log))
    return dict(status='VERIFIED',log=str(log),summary=r.stdout.strip().splitlines()[-1])


def verify_archive(output,root=ROOT):
    """Stream every ZIP entry to verify CRC/SHA256 without extracting datasets."""
    import zipfile
    from pipelines.weather.era5_state_dataset import protection_guard
    root=Path(root);output=Path(output);info=base.read(output/'zip_checksum.json');archive=Path(info['path'])
    if not archive.is_absolute():archive=root/archive
    if archive.stat().st_size!=info['bytes'] or base.sha(archive)!=info['sha256']:raise ValueError('Input ZIP checksum changed')
    total=0
    with zipfile.ZipFile(archive) as z:
        m=__import__('json').loads(z.read('dataset_upload_manifest.json'))
        if len(z.namelist())!=len(set(z.namelist())) or set(z.namelist())!=set(m['files'])|{'dataset_upload_manifest.json'}:raise ValueError('ZIP entry coverage')
        for name,item in m['files'].items():
            base.safe_name(name);h=hashlib.sha256();count=0
            with z.open(name) as stream:
                while True:
                    chunk=stream.read(1024**2)
                    if not chunk:break
                    h.update(chunk);count+=len(chunk)
            if count!=item['bytes'] or h.hexdigest()!=item['sha256']:raise ValueError('ZIP entry changed: '+name)
            total+=count
        for name in CODE:
            if base.sha(root/name)!=m['files'][name]['sha256']:raise ValueError('Current trusted source differs from ZIP: '+name)
        n=FOLDER/'weather_ai_phase2c.ipynb'
        if z.read(n.as_posix())!=(root/n).read_bytes():raise ValueError('Notebook differs from ZIP')
    registry=frozen_verify(root);guard=protection_guard(root)
    if guard!=base.read(root/P2/'import_receipt.json')['production_guard_before']:raise ValueError('Production differs from accepted Phase2 snapshot')
    result=dict(status='VERIFIED',at=base.stamp(),zip=info,zip_payload_files=len(m['files']),zip_entries=len(m['files'])+1,
        uncompressed_payload_bytes=total,all_zip_entries_sha256_and_crc_checked=True,trusted_code_files=len(CODE),
        frozen_original_files=len(registry['files']),production_guard=guard,production_matches_accepted_phase2=True,
        scope='Integrity/source/protection only; no local weather fitting, full evaluation, bootstrap or rendering')
    base.write(output/'postseal_verification.json',result)
    return {k:v for k,v in result.items() if k!='production_guard'}


def prepare(output,root=ROOT):
    from pipelines.weather.era5_state_dataset import protection_guard
    root=Path(root);output=Path(output)
    if output.exists():raise FileExistsError('New upload version required')
    frozen_verify(root);guard=protection_guard(root)
    log=root/'.runtime/weather_ai_kaggle/phase2c_local_tests.log'
    if not log.is_file() or ' failed' in log.read_text(encoding='utf-8'):raise ValueError('Run local-tests first')
    payload=output/'payload';payload.mkdir(parents=True)
    try:
        sources=[P2,P2B,REGISTRY,previous.REG_REL,FOLDER,Path('kaggle/weather_ai/phase2'),Path('kaggle/weather_ai/phase2b'),
            Path('training/weather_ai_phase2c'),Path('training/weather_ai_phase2b'),Path('training/weather_ai_baseline'),
            Path('pipelines/weather/era5_state_dataset.py'),Path('pipelines/weather/research_reporting.py'),Path('tests/test_weather_ai_phase2c.py'),
            Path('tests/test_weather_ai_phase2b.py'),Path('AGENTS.md'),Path('README.md'),Path('docs/weather/WEATHER_AI_RESEARCH_REPORTING.md'),
            Path('reports/weather_ai/research_plan.md'),Path(f'reports/weather_ai/phase1/{DATASET}/dataset_report.md'),
            Path(f'data/weather/research/era5_state/{DATASET}/schema.json'),Path(f'data/weather/research/era5_state/{DATASET}/manifest.json'),
            Path('reports/weather_ai/phase2b_reviews')/previous.EXPERIMENT/'results_interpretation.md']
        for rel in sources:
            src=root/rel;dst=payload/rel
            if src.is_dir():shutil.copytree(src,dst,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            else:dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
        dest=payload/'sources/local_preparation_tests.log';dest.parent.mkdir(exist_ok=True);shutil.copy2(log,dest)
        base.write(payload/'dataset_upload_manifest.json',dict(status='PREPARED_FOR_KAGGLE',phase='2C',experiment_id=EXPERIMENT,
            at=base.stamp(),baseline_registry_sha256=base.sha(root/REGISTRY),files=base.files(payload),numerical_results='NOT_AVAILABLE; Kaggle not run'))
        check=verify_input(payload);base.write(output/'verification.json',check)
        archive=base.archive(payload,output/'weather_ai_phase2c_input.zip');base.write(output/'zip_checksum.json',archive)
        if guard!=protection_guard(root):raise ValueError('Production changed')
        return dict(status='PREPARED_FOR_KAGGLE',archive=archive,verification=check)
    except BaseException:
        import traceback
        base.write(output/'failed_preparation.json',dict(status='FAILED',traceback=traceback.format_exc(),at=base.stamp()))
        raise


def notebook(root=ROOT):
    root=Path(root);cells=[]
    def md(s):cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
    def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.splitlines(keepends=True)))
    md('# Phase 2C — Rainfall Decision Policy & Probability Calibration\n\nPREPARED_FOR_KAGGLE; numerical results NOT_AVAILABLE. Frozen classifiers, no new tree fits. Calibration / policy selection / evaluation / corrected report rendering run on Kaggle only. Historical test is exploratory.\n\n'+(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8'))
    code('''from pathlib import Path
import os,sys,json,zipfile,hashlib,importlib.util,subprocess
INPUT_PATH=None
INSTALL_DEPENDENCIES=True
RUN_STAGE='all'  # all, fit, evaluate, package
MAX_NEW_FITS=None  # optional calibration-fit slice; checkpoint before later stages
CHECKPOINT_PATH=None
EXPERIMENT_ID='EXPERIMENT_TOKEN'
WORKSPACE=Path('/kaggle/working/weather_ai_phase2c_workspace_v1')
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Kaggle only'
assert RUN_STAGE in ('all','fit','evaluate','package')
if INPUT_PATH is None:
    choices=list(Path('/kaggle/input').rglob('weather_ai_phase2c_input.zip'))
    if not choices: choices=[p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json') if json.loads(p.read_text()).get('phase')=='2C']
    if len(choices)!=1: raise RuntimeError('Attach exactly one Phase2C input or set INPUT_PATH: '+str(choices))
    INPUT_PATH=choices[0]
INPUT_PATH=Path(INPUT_PATH).resolve()
assert INPUT_PATH.is_relative_to(Path('/kaggle/input'))
def input_bytes(name):
    if INPUT_PATH.is_dir(): return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z: return z.read(name)
module=input_bytes('kaggle/weather_ai/phase2/pipeline.py')
assert hashlib.sha256(module).hexdigest()=='BOOT_HASH', 'Notebook/Dataset mismatch'
boot=Path('/kaggle/working/weather_ai_phase2c_bootstrap.py');boot.write_bytes(module)
spec=importlib.util.spec_from_file_location('bootstrap2c',boot)
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
'''.replace('EXPERIMENT_TOKEN',EXPERIMENT).replace('BOOT_HASH',base.sha(root/'kaggle/weather_ai/phase2/pipeline.py')))
    md('## Isolated dependencies and integrity\n\nCPU, Internet On for binary wheels. No weather downloads. Agg/wrapt isolation is reused from the accepted Phase2 bootstrap. Preserve logs on any failure.')
    code('''RUNTIME=Path('/kaggle/working/weather_ai_phase2c_runtime_v1')
os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
PYTHON=bootstrap.prepare_runtime(input_bytes('kaggle/weather_ai/phase2/requirements_kaggle.txt').decode(),RUNTIME,allow_install=INSTALL_DEPENDENCIES)
WORKSPACE=bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)
def worker(stage):
    launcher="import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";runpy.run_module('weather_ai.phase2c.pipeline',run_name='__main__')"
    cmd=[str(PYTHON),'-I','-u','-c',launcher,'worker','--root',str(WORKSPACE),'--stage',stage]
    if CHECKPOINT_PATH:cmd+=['--checkpoint',str(CHECKPOINT_PATH)]
    if MAX_NEW_FITS is not None:cmd+=['--max-new-fits',str(MAX_NEW_FITS)]
    with (RUNTIME/(stage+'.log')).open('w',encoding='utf-8') as f:
        f.write(json.dumps(cmd)+'\\n');f.flush()
        proc=subprocess.Popen(cmd,env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in proc.stdout:print(line,end='');f.write(line);f.flush()
        if proc.wait():raise RuntimeError('Worker failed; retain log/checkpoint, never label incomplete as success')
worker('verify')
print((WORKSPACE/'kaggle/weather_ai/phase2c/PROTOCOL.md').read_text())
''')
    md('## Calibration / controlled policies / ranking diagnostics\n\nFit and select by chronological validation only. P0 is frozen, P1 replay isolates the old cumulative-max rule; independent/nested/cost scenarios are prespecified. P4 is a diagnostic, not a deployed predictor. No threshold selected using old test.')
    code("worker(RUN_STAGE)\n")
    md('## Evidence and download\n\nInspect failed fits/support/fallbacks, nominal CIs, non-improvements and layout QA. Download final ZIP and checksum; a checkpoint is not a completed experiment. Phase2B corrected layout is a separate rendering version; original PNGs/CSVs stay unchanged.')
    code('''from IPython.display import FileLink,display
for n in ['weather_ai_phase2c_results.zip','weather_ai_phase2c_results_checksum.json',EXPERIMENT_ID+'_checkpoint.zip']:
    path=Path('/kaggle/working')/n
    if path.is_file():display(FileLink(str(path)))
    else:print('NOT_AVAILABLE:',n)
out=WORKSPACE/'reports/weather_ai/phase2c'/EXPERIMENT_ID
if (out/'phase2c_conclusion.md').exists():print((out/'phase2c_conclusion.md').read_text())
''')
    base.write(root/FOLDER/'weather_ai_phase2c.ipynb',dict(nbformat=4,nbformat_minor=5,cells=cells,
        metadata=dict(kernelspec=dict(name='python3',language='python',display_name='Python 3'),language_info=dict(name='python'),
            weather_ai=dict(status='PREPARED_FOR_KAGGLE',experiment_id=EXPERIMENT))))


def worker(root,stage,checkpoint=None,max_new_fits=None):
    os.environ['MPLBACKEND']='Agg'
    from training.weather_ai_baseline.experiment import require_kaggle,CheckpointPause
    require_kaggle();root=Path(root);check=verify_input(root)
    if stage=='verify':
        import psutil
        check.update(ram_available=psutil.virtual_memory().available,working_free=shutil.disk_usage('/kaggle/working').free)
        if check['ram_available']<3*1024**3 or check['working_free']<7*1024**3:raise RuntimeError('Need >=3GiB available RAM and >=7GiB free working disk')
        base.write(root/'phase2c_preflight.json',check);return check
    out=root/'reports/weather_ai/phase2c'/EXPERIMENT
    if checkpoint:base.restore_checkpoint(checkpoint,out)
    from training.weather_ai_phase2c import experiment as e,evaluation as ev
    try:
        if stage in ('all','fit'):e.fit(root,max_new_fits)
        if stage in ('all','evaluate'):ev.evaluate(root,out)
        if stage in ('all','package'):
            ev.package(root,out)
            result=base.archive(out,Path('/kaggle/working/weather_ai_phase2c_results.zip'))
            base.write(Path('/kaggle/working/weather_ai_phase2c_results_checksum.json'),result);return result
    except CheckpointPause:return base.checkpoint(out,Path('/kaggle/working')/(EXPERIMENT+'_checkpoint.zip'))
    except BaseException:
        if out.exists():
            import traceback
            base.write(out/'failed_run.json',dict(status='FAILED',at=base.stamp(),traceback=traceback.format_exc()))
            base.checkpoint(out,Path('/kaggle/working')/(EXPERIMENT+'_failed_checkpoint.zip'))
        raise
    return base.checkpoint(out,Path('/kaggle/working')/(EXPERIMENT+'_checkpoint.zip'))


def validate_frozen_contract(root,out,bank,contract):
    """Anchor exported weights/old rules to accepted bytes, not candidate claims."""
    import numpy as np
    root=Path(root);out=Path(out);old=base.read(root/P2B/'selection_lock.json')
    if bank['frozen_calibrators']!=old['calibration']:raise ValueError('Frozen calibrators changed')
    if bank['policies']['P0']['cutoffs']!=old['decision_cutoffs']:raise ValueError('Frozen P0 cutoffs changed')
    heads=base.read(root/P2B/'models/model_registry.json')['heads']
    for i in range(4):
        original=heads['R1_q'+str(i)];exported=contract['classifier_heads'][str(i)]
        h=base.sha(root/P2B/base.safe_name(original['artifact']))
        if exported['sha256']!=h or exported['feature_order']!=original['feature_order']:raise ValueError('Frozen classifier contract changed')
        if base.sha(out/'models'/base.safe_name(exported['path']))!=h:raise ValueError('Frozen classifier weight changed')
    if contract['feature_source_sha256']!=base.sha(root/'training/weather_ai_baseline/experiment.py'):raise ValueError('Frozen feature source changed')
    if base.sha(out/'models/smoke_history.npz')!=base.sha(root/P2B/'models/smoke_input.npz'):raise ValueError('Frozen history fixture changed')
    with np.load(out/'models/smoke_input.npz',allow_pickle=False) as fixture:
        for key,source in [('raw_probability','R1_raw_probability'),('frozen_probability','R1_probability')]:
            expected=np.load(root/P2B/f'predictions/{source}__validation.npy',mmap_mode='r',allow_pickle=False)[0]
            if not np.array_equal(fixture[key],expected):raise ValueError('Frozen probability fixture changed')


def validate_result(out,root=ROOT):
    import numpy as np
    import pandas as pd
    from PIL import Image
    root=Path(root);out=Path(out);m=base.read(out/'experiment_manifest.json')
    if m['status']!='PHASE2C_COMPLETED' or m['experiment_id']!=EXPERIMENT or m['dataset']!=DATASET:raise ValueError('Incomplete or incompatible experiment')
    if any((out/n).exists() for n in ('failed_run.json','RUN_INCOMPLETE.json')):raise ValueError('Failed/incomplete experiment')
    base.check_files(out,m['files'],'experiment_manifest.json')
    if m['frozen_registry_sha256']!=base.sha(root/REGISTRY):raise ValueError('Frozen registry differs')
    if base.read(out/'config.json')!=base.read(root/FOLDER/'config.json'):raise ValueError('Protocol differs')
    for n in CODE:
        if m['code_sha256'][n]!=base.sha(root/n):raise ValueError('Trusted code mismatch: '+n)
        if base.sha(out/'sources/code_snapshot'/n)!=m['code_sha256'][n]:raise ValueError('Source snapshot mismatch: '+n)
    lock=base.read(out/'selection_lock.json');bank=base.read(out/'models/policy_calibration_registry.json')
    if lock['test_used_for_selection'] or lock['status']!='LOCKED_BEFORE_TEST':raise ValueError('Selection leakage')
    if lock['config_sha256']!=base.sha(out/'config.json'):raise ValueError('Selection config changed')
    if lock['registry_sha256']!=base.sha(out/'models/policy_calibration_registry.json'):raise ValueError('Policy/calibration changed')
    protocol=base.read(out/'protocol_lock.json')
    if protocol['code_sha256']!=m['code_sha256'] or protocol['frozen_registry_sha256']!=m['frozen_registry_sha256']:raise ValueError('Protocol lock differs')
    from training.weather_ai_phase2c.experiment import validate_bank,smoke,VARIANTS
    validate_bank(bank)
    from training.weather_ai_baseline.experiment import CHANNELS,UNITS,LAT,LON
    c=base.read(out/'models/inference_contract.json')
    if (c['dataset']!=DATASET or c['experiment_id']!=EXPERIMENT or c['channels']!=list(CHANNELS) or c['units']!=list(UNITS) or
        c['latitude']!=LAT.tolist() or c['longitude']!=LON.tolist() or c['input_shape']!=[4,7,6,3] or
        c['raw_probability_shape']!=[60,18,4] or c['target_unit']!='mm/6h' or c['probability_unit']!='1' or
        c['thresholds']!=[.1,1,5,10] or c['interval']!='(valid-6h,valid]' or c['operational_compatibility']!='NOT_AVAILABLE'):
        raise ValueError('Inference schema/unit/grid contract differs')
    validate_frozen_contract(root,out,bank,c)
    frozen=base.read(root/REGISTRY)
    for s,i in frozen['cohorts'].items():
        op=out/f'predictions/origins_{s}.parquet'
        if base.sha(op)!=i['sha256']:raise ValueError('Cohort mismatch')
        expected=set(VARIANTS)|{'C_selected'}
        actual={p.name.split('__')[0] for p in (out/'probabilities').glob('*__'+s+'.npy')}
        if actual!=expected:raise ValueError('Probability coverage')
        for name in expected:
            a=np.load(out/f'probabilities/{name}__{s}.npy',mmap_mode='r',allow_pickle=False)
            if list(a.shape)!=i['shape'] or a.dtype.kind!='f' or not np.isfinite(a).all() or np.any((a<0)|(a>1)):raise ValueError('Probability contract')
            if name in bank['coherent_variants']+['C_selected'] and np.any(np.diff(a,axis=-1)>1e-7):raise ValueError('Probability crossing')
        actual={p.name.split('__')[0] for p in (out/'decisions').glob('*__'+s+'.npy')}
        if actual!=set(bank['policies']):raise ValueError('Policy coverage')
        for name,r in bank['policies'].items():
            d=np.load(out/f'decisions/{name}__{s}.npy',mmap_mode='r',allow_pickle=False)
            if list(d.shape)!=i['shape'] or d.dtype!=np.dtype('bool'):raise ValueError('Decision contract')
            if r['nested'] and np.any(np.diff(d.astype(np.int8),axis=-1)>0):raise ValueError('Nested policy violation')
        for n in ('reference_'+s+'.npy','B0__'+s+'.npy','B0_daily__'+s+'.npy','B1__'+s+'.npy','B2_selected__'+s+'.npy','B1_rain_probability__'+s+'.npy'):
            key=(P2/'predictions'/n).as_posix()
            if base.sha(out/'frozen_baseline'/n)!=frozen['files'][key]['sha256']:raise ValueError('Frozen baseline/reference changed')
        for name,original in [('C0_raw','R1_raw_probability'),('C1_frozen','R1_probability')]:
            key=(P2B/f'predictions/{original}__{s}.npy').as_posix()
            if base.sha(out/f'probabilities/{name}__{s}.npy')!=frozen['files'][key]['sha256']:raise ValueError('Frozen R1 probability changed')
        for name in ('R2','R3_quantile'):
            n=f'{name}__{s}.npy';key=(P2B/'predictions'/n).as_posix()
            if base.sha(out/'frozen_amount'/n)!=frozen['files'][key]['sha256']:raise ValueError('Frozen amount model changed')
    for n in REQUIRED_TABLES:pd.read_csv(out/(n+'.csv'))
    trials=pd.read_csv(out/'trial_registry.csv')
    if len(trials)!=28 or trials.trial_id.duplicated().any() or not trials.status.isin(['VERIFIED','NOT_AVAILABLE']).all():raise ValueError('Calibration trial coverage')
    cases=pd.read_parquet(out/'sources/calibration_cases.parquet')
    if not cases.equals(pd.read_parquet(root/P2B/'sources/calibration_cases.parquet')):raise ValueError('Calibration cases changed')
    events=pd.read_csv(out/'rain_event_metrics.csv')
    if len(events)!=3*len(bank['policies'])*4*64 or events.duplicated(['split','model','lead_group','lead_hours','threshold_mm_6h']).any():raise ValueError('Event metric coverage/identities')
    if not (events[['hits','misses','false_alarms','correct_negatives']].sum(axis=1)==events.N).all():raise ValueError('Contingency counts inconsistent')
    cal=pd.read_csv(out/'calibration_metrics.csv')
    if len(cal)!=3*(len(VARIANTS)+1)*4*64 or cal.duplicated(['split','model','lead_group','lead_hours','threshold_mm_6h']).any():raise ValueError('Calibration metric coverage')
    if not np.isfinite(cal.Brier_Score).all() or not cal.Brier_Score.between(0,1).all():raise ValueError('Invalid Brier scores')
    for n in ('verification.json','reproduction.json'):
        if base.read(out/n)['status']!='VERIFIED':raise ValueError('Missing verification')
    figures=pd.read_csv(out/'figure_index.csv')
    if len(figures)!=12 or figures.figure.duplicated().any():raise ValueError('Required figure coverage')
    for r in figures.itertuples():
        if r.model_version!=EXPERIMENT or r.dataset_version!=DATASET or r.dpi<300:raise ValueError('Figure metadata')
        with Image.open(out/'figures'/base.safe_name(r.figure)) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299.9:raise ValueError('Figure DPI')
            im.verify()
        for n in r.source_csv.split(';'):
            if not (out/base.safe_name(n)).is_file():raise ValueError('Figure provenance')
    qa=base.read(out/'figure_qa.json')
    if qa['status']!='VERIFIED' or qa['visual_qa']!='NOT_AVAILABLE; independent visual review after download':raise ValueError('Figure QA missing')
    rerender=out/'phase2b_report_render_v2';rm=base.read(rerender/'render_manifest.json')
    if (rm['status']!='VERIFIED' or rm['source_experiment']!=P2B.name or
        rm['original_renderer_sha256']!=base.sha(root/'training/weather_ai_phase2b/evaluation.py') or
        rm['layout_wrapper_sha256']!=base.sha(root/'training/weather_ai_phase2c/evaluation.py') or
        not rm['original_pngs_unchanged'] or len(rm['qa'])!=14 or
        not all(row['title_bounds_within_canvas'] for row in rm['qa'])):raise ValueError('Phase2B rerender provenance/QA')
    original_tables={f.name for f in (root/P2B).glob('*.csv')} - {'figure_index.csv'}
    if set(rm['csv_sha256'])!=original_tables:raise ValueError('Phase2B rerender CSV coverage')
    for name,h in rm['csv_sha256'].items():
        if h!=base.sha(root/P2B/base.safe_name(name)) or h!=base.sha(rerender/base.safe_name(name)):raise ValueError('Phase2B rerender changed CSV')
    if {f.name for f in (rerender/'figures').glob('*.png')}!={row['figure'] for row in rm['qa']}:raise ValueError('Phase2B rerender figure coverage')
    for row in rm['qa']:
        with Image.open(rerender/'figures'/base.safe_name(row['figure'])) as im:
            if im.format!='PNG' or min(im.info.get('dpi',(0,0)))<299.9:raise ValueError('Phase2B rerender DPI')
            im.verify()
    return dict(status='VERIFIED',files=len(m['files']),smoke=smoke(out),scope='hash/identity/schema/fixture; no local full evaluation')


def import_result(archive,checksum,dry_run=False,root=ROOT):
    from pipelines.weather.era5_state_dataset import protection_guard
    root=Path(root);archive=Path(archive);info=base.read(checksum)
    if archive.stat().st_size!=info['bytes'] or base.sha(archive)!=info['sha256']:raise ValueError('ZIP checksum mismatch; stop')
    guard=protection_guard(root);runtime=root/'.runtime/weather_ai_kaggle/imports';runtime.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='phase2c_',dir=runtime) as tmp:
        tmp=Path(tmp);out=tmp/'payload';out.mkdir();base.extract_safe(archive,out)
        result=validate_result(out,root)
        target=root/'reports/weather_ai/phase2c'/EXPERIMENT;models=root/'artifacts/weather/research/weather_ai/phase2c'/EXPERIMENT
        if target.exists() or models.exists():raise FileExistsError('Never overwrite an existing experiment')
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
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['freeze','local-tests','prepare','verify-input','verify-archive','notebook','worker','import','preparation-report'])
    p.add_argument('path',nargs='?',type=Path);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--checksum',type=Path)
    p.add_argument('--stage',choices=['verify','all','fit','evaluate','package'],default='all');p.add_argument('--checkpoint',type=Path)
    p.add_argument('--max-new-fits',type=int);p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    if a.command=='freeze':r=freeze(a.root);r={k:v for k,v in r.items() if k!='files'}
    elif a.command=='local-tests':r=local_tests(a.root)
    elif a.command=='prepare':r=prepare(a.path,a.root)
    elif a.command=='verify-input':r=verify_input(a.path)
    elif a.command=='verify-archive':r=verify_archive(a.path,a.root)
    elif a.command=='notebook':r=notebook(a.root)
    elif a.command=='worker':r=worker(a.root,a.stage,a.checkpoint,a.max_new_fits)
    elif a.command=='preparation-report':
        from training.weather_ai_phase2c.evaluation import preparation_report
        r=preparation_report(a.root,a.path)
    else:r=import_result(a.path,a.checksum,a.dry_run,a.root)
    print(json.dumps(r,indent=2))


if __name__=='__main__':main()

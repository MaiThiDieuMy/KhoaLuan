from pathlib import Path
import json, hashlib

folder=Path('kaggle/weather_ai/phase2')
guide=(folder/'README_KAGGLE.md').read_text(encoding='utf-8')
paragraphs=[p for p in guide.split('\n\n') if p and not p.startswith(('#','|','```','-'))]
def paragraph(key): return next(p for p in paragraphs if key in p)
cells=[]
def md(s): cells.append(dict(cell_type='markdown',metadata={},source=s.splitlines(keepends=True)))
def code(s): cells.append(dict(cell_type='code',execution_count=None,outputs=[],metadata={},source=s.strip().splitlines(keepends=True)))
def section(n,title,text): md(f'## {n}. {title}\n\n{text}')

md('# PHASE 2 — Kaggle-first Weather AI\n\n'+guide.split('## File')[0].split('\n\n',1)[1])
section(1,'Introduction & Research Questions',paragraph('B0 persistence')+'\n\n$X(t_0)=S[t_0-(L-1)6h,\\ldots,t_0]$, $Y(t_0)=S[t_0+6h,\\ldots,t_0+H6h]$.\n\nResearch questions: MAE/RMSE and rain detection versus Persistence/Climatology? Value of history/rolling/calendar at each lead? Conclusions require actual Kaggle evidence.')
code('''# Configure all input and execution paths in this cell only.
from pathlib import Path
import os, sys, json, zipfile, hashlib, importlib.util
INPUT_PATH = None  # e.g. Path('/kaggle/input/YOUR-DATASET/weather_ai_phase2_input.zip')
EXPERIMENT_ID = 'phase2_kaggle_v3_20261122'
RUN_STAGE = 'all'  # all, train, evaluate, package
MAX_NEW_HEADS = None  # e.g. 14 for a bounded training session; no target/lead is dropped
CHECKPOINT_PATH = None  # attached saved checkpoint ZIP under /kaggle/input/...
INSTALL_DEPENDENCIES = True
WORKSPACE = Path('/kaggle/working/weather_ai_phase2_workspace_v5')
assert RUN_STAGE in ('all','train','evaluate','package'), 'Invalid RUN_STAGE'
assert Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'), 'Run on Kaggle.'
if INPUT_PATH is None:
    choices = list(Path('/kaggle/input').rglob('weather_ai_phase2_input.zip'))
    if not choices: choices = [p.parent for p in Path('/kaggle/input').rglob('dataset_upload_manifest.json')]
    if len(choices) != 1: raise FileNotFoundError('Attach one prepared Dataset or set INPUT_PATH. Found: '+str(choices))
    INPUT_PATH = choices[0]
INPUT_PATH = Path(INPUT_PATH)
if not INPUT_PATH.exists() or not INPUT_PATH.resolve().is_relative_to(Path('/kaggle/input')):
    raise FileNotFoundError('INPUT_PATH must reference the attached Dataset under /kaggle/input.')
def input_bytes(name):
    if INPUT_PATH.is_dir(): return (INPUT_PATH/name).read_bytes()
    with zipfile.ZipFile(INPUT_PATH) as z: return z.read(name)
module_bytes = input_bytes('kaggle/weather_ai/phase2/pipeline.py')
if hashlib.sha256(module_bytes).hexdigest() != 'PIPELINE_HASH': raise ValueError('Notebook/Dataset code version mismatch.')
bootstrap_file = Path('/kaggle/working/weather_ai_handoff_bootstrap.py')
bootstrap_file.write_bytes(module_bytes)
spec = importlib.util.spec_from_file_location('weather_ai_handoff_bootstrap', bootstrap_file)
bootstrap = importlib.util.module_from_spec(spec); spec.loader.exec_module(bootstrap)
'''.replace('PIPELINE_HASH',hashlib.sha256((folder/'pipeline.py').read_bytes()).hexdigest()))
section(2,'Environment & Reproducibility',paragraph('Dependency installation') if 'Dependency installation' in guide else paragraph('INSTALL_DEPENDENCIES=True'))
code('''from IPython.display import display, HTML
import subprocess, csv, html
requirements = input_bytes('kaggle/weather_ai/phase2/requirements_kaggle.txt').decode('utf-8')
RUNTIME = Path('/kaggle/working/weather_ai_runtime_v5')
os.environ['WEATHER_AI_RUNTIME_DIR'] = str(RUNTIME)
WORKER_PYTHON = bootstrap.prepare_runtime(requirements, RUNTIME, allow_install=INSTALL_DEPENDENCIES)
print('Isolated runtime:', WORKER_PYTHON)
print((RUNTIME/'dependency_imports.json.log').read_text())
# Copy and hash using stdlib only; array/schema checks run in the clean worker.
WORKSPACE = bootstrap.install(INPUT_PATH, WORKSPACE, verify=False)
OUT = WORKSPACE/'reports/weather_ai/phase2'/EXPERIMENT_ID
DATA = WORKSPACE/'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
os.environ['MPLCONFIGDIR'] = '/kaggle/working/.matplotlib'
os.environ['OMP_NUM_THREADS'] = '4'
def run_worker(stage, checkpoint=None, max_new_heads=None):
    launcher = "import sys,runpy;sys.path[:0]="+repr([str(WORKSPACE),str(WORKSPACE/'kaggle')])+";runpy.run_module('weather_ai.phase2.worker',run_name='__main__')"
    command = [str(WORKER_PYTHON),'-I','-u','-c',launcher,stage,'--workspace',str(WORKSPACE),'--experiment-id',EXPERIMENT_ID]
    if checkpoint: command += ['--checkpoint',str(checkpoint)]
    if max_new_heads is not None: command += ['--max-new-heads',str(max_new_heads)]
    log = RUNTIME/(stage+'_worker.log')
    with log.open('w',encoding='utf-8') as stream:
        stream.write(json.dumps(command)+'\\n'); stream.flush()
        process = subprocess.Popen(command,env=bootstrap.worker_environment(RUNTIME),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8')
        for line in process.stdout:
            print(line,end=''); stream.write(line); stream.flush()
        code = process.wait()
    if code: raise RuntimeError('Kaggle worker failed; see '+str(log))
def display_table(path, limit=40):
    path=Path(path)
    if not path.exists(): print('NOT_AVAILABLE:',path); return
    with path.open(encoding='utf-8',newline='') as f:
        reader=csv.DictReader(f); fields=reader.fieldnames or []
        rows=[]
        for i,row in enumerate(reader):
            if i>=limit: break
            rows.append(row)
    table='<table><thead><tr>'+''.join('<th>'+html.escape(x)+'</th>' for x in fields)+'</tr></thead><tbody>'
    table+=''.join('<tr>'+''.join('<td>'+html.escape(str(row.get(x,'')))+'</td>' for x in fields)+'</tr>' for row in rows)+'</tbody></table>'
    display(HTML(table)); print('Source:',path,'; preview rows:',len(rows))
''')
section(3,'Dataset Loading & Integrity Verification',paragraph('Output `.runtime'))
code('''run_worker('verify')
print((WORKSPACE/'kaggle_preflight_verification.json').read_text())
print((DATA/'schema.json').read_text())
''')
section(4,'Data Distribution & Exploratory Analysis',paragraph('`tp` mm'))
code('''preflight=json.loads((WORKSPACE/'kaggle_preflight_verification.json').read_text())
print(preflight)
display_table(WORKSPACE/'reports/weather_ai/phase1/era5_surface_6h_v1_20261121/observed_ranges.csv')
''')
section(5,'Temporal Split Validation',paragraph('embargo 360h')+'\n\nNo random split; labels must not overlap across splits. Previously observed history overlap is permitted.')
code('''print('Common cohort:', preflight['common_origins'])
assert preflight['cross_split_label_intervals_disjoint']
print('Cross-split target intervals disjoint. Full Phase1 QC/scaler verification precedes fitting in the isolated worker.')
''')
section(6,'Persistence Baseline',paragraph('B0 persistence'))
code("print(json.loads(input_bytes('kaggle/weather_ai/phase2/config.json'))['seasonal_persistence'])")
section(7,'Seasonal Climatology',paragraph('seed 20261122, 2 trials/head'))
code("print(json.loads(input_bytes('kaggle/weather_ai/phase2/config.json'))['climatology'])")
section(8,'LightGBM Training',paragraph('MAX_NEW_HEADS=14'))
code('''if RUN_STAGE in ('all','train'):
    run_worker('train',checkpoint=CHECKPOINT_PATH,max_new_heads=MAX_NEW_HEADS)
elif CHECKPOINT_PATH and not OUT.exists(): run_worker('restore',checkpoint=CHECKPOINT_PATH)
TRAIN_COMPLETE=(OUT/'training_complete.json').exists()
print({'training_complete':TRAIN_COMPLETE,'status':'KAGGLE_EXPERIMENT_RUNNING'})
''')
section(9,'Hyperparameter Experiments',paragraph('seed 20261122, 2 trials/head')+'\n\nAll trial configurations, failures, weights and learning curves are retained; no test tuning.')
code('''registry=OUT/'trials/trial_registry.csv'
if registry.exists(): display_table(registry)
else: print('NOT_AVAILABLE: no completed trials.')
if (OUT/'selection_lock.json').exists(): print((OUT/'selection_lock.json').read_text())
''')
section(10,'Forecast Evaluation',paragraph('MAE/RMSE/Bias')+'\n\nMAE=mean(|e|); RMSE=sqrt(mean(e^2)); Bias=mean(e); skill=1-loss_model/loss_baseline. Different physical units are not pooled.')
code('''if RUN_STAGE in ('all','evaluate'):
    if TRAIN_COMPLETE: run_worker('evaluate')
    else: print('NOT_AVAILABLE: resume the training checkpoint before evaluation.')
EVALUATION_COMPLETE=(OUT/'verification.json').exists() and not (OUT/'RUN_INCOMPLETE.json').exists()
if EVALUATION_COMPLETE: display_table(OUT/'model_comparison.csv')
''')
section(11,'Rain Event Verification',paragraph('MAE/RMSE/Bias')+'\n\nPOD=h/(h+m); FAR=f/(h+f); CSI=h/(h+m+f); ETS adjusts for expected random hits. Zero denominators remain NOT_AVAILABLE with counts.')
code("if EVALUATION_COMPLETE: display_table(OUT/'metrics/rain_event_metrics.csv',limit=24)\nelse: print('NOT_AVAILABLE: no accepted evaluation.')")
section(12,'Ablation Study',paragraph('seed 20261122, 2 trials/head'))
code("if EVALUATION_COMPLETE: display_table(OUT/'metrics/ablation_results.csv',limit=28)\nelse: print('NOT_AVAILABLE: no accepted ablation results.')")
section(13,'Paired Statistical Comparison',paragraph('MAE/RMSE/Bias')+'\n\nDelta loss=model-baseline; negative favors model. Calendar origin-block bootstrap 30/60 days, 1000 replicas, exploratory nominal CI95%; correlated grid/lead cases stay together.')
code("if EVALUATION_COMPLETE:\n    display_table(OUT/'metrics/paired_comparison.csv',limit=28)\n    display_table(OUT/'metrics/paired_rain_comparison.csv',limit=16)\nelse: print('NOT_AVAILABLE: no paired comparisons.')")
section(14,'Scientific Figures',paragraph('Completed ZIP')+'\n\nPNG >=300 DPI: distributions/coverage/rain, models/MAE/RMSE/Bias/skill/cases/residuals, trials/ablation/importance/learning curves/paired CIs. Figure index links source CSV and regeneration script. No fabricated experimental figures.')
code('''if EVALUATION_COMPLETE:
    from IPython.display import Image, display
    display_table(OUT/'figure_index.csv')
    with (OUT/'figure_index.csv').open(encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f): display(Image(filename=str(OUT/'figures'/row['figure']),width=900))
else: print('NOT_AVAILABLE: figures are rendered only on Kaggle after evaluation.')
''')
section(15,'Research Findings & Limitations',paragraph('Lifecycle:')+'\n\nVERIFIED / EXPERIMENTAL / PROPOSED / NOT_AVAILABLE; report non-improvements and missing evidence. No operational independence or 15-day skill claim from output length alone.')
code('''if EVALUATION_COMPLETE:
    from IPython.display import Markdown, display
    display(Markdown((OUT/'results_report.md').read_text(encoding='utf-8')))
    display(Markdown((OUT/'phase2_conclusion.md').read_text(encoding='utf-8')))
else: print('NOT_AVAILABLE: no accepted findings; continue the Kaggle experiment.')
''')
section(16,'Artifact Packaging & Verification',paragraph('Completed ZIP')+'\n\nSaved model artifacts, feature order/units/target/lead/scaler/library hashes, inference adapter and fixture accompany reports/CSV/PNG. Download results ZIP/checksum from the saved Notebook version Output tab.')
code('''if RUN_STAGE in ('all','package') and EVALUATION_COMPLETE:
    run_worker('package')
else: print('KAGGLE_EXPERIMENT_RUNNING: save/download the checkpoint and resume; no completed result is claimed.')
for path in Path('/kaggle/working').glob('*.zip'): print(path.name,path.stat().st_size)
''')
for i,c in enumerate(cells): c['id']=f'weather-ai-{i:02d}'
nb=dict(cells=cells,nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3'),language_info=dict(name='python',version='3.13'),weather_ai=dict(status='PREPARED_FOR_KAGGLE',dataset='era5_surface_6h_v1_20261121',no_local_training=True)))
(folder/'weather_ai_phase2.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
print('Notebook cells:',len(cells))

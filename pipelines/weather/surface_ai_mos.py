"""Research-only AI forecast → model-bound correction → probability exchange.

No fitting or production routing. A missing calibration remains unavailable.
Old B2/TCN corrections are rejected for Surface v3 rather than relabelled.
"""
import numpy as np
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile

from pipelines.weather.surface_forecast import ForecastCube, Provenance, valid_hash, SHAPE
from pipelines.weather.surface_probability import ProbabilityForecast


def corrected_forecast(base: ForecastCube, residual, *, binding, model_version):
    base.validate()
    if binding.get('base_model_version')!=base.provenance.model_version:
        raise ValueError('AI-MOS must match its own base model; no old-model weight transfer')
    for key in ['parameters_sha256','OOF_cohort_sha256','selection_lock_sha256']:
        if not valid_hash(binding.get(key)):raise ValueError('Missing accepted correction lineage: '+key)
    if binding.get('residual_sign')!='reference-forecast' or binding.get('fit_kind')!='accepted_chronological_OOF':
        raise ValueError('Prefix-safe out-of-sample correction contract required')
    delta=np.asarray(residual,dtype=float)
    if delta.shape!=SHAPE or not np.isfinite(delta).all():raise ValueError('Complete finite correction required')
    if not np.isfinite(base.values).all():raise ValueError('Missing base cells cannot be filled by correction')
    provenance=Provenance(source='Independent_AI_MOS',source_version=binding['parameters_sha256'],
        model_version=model_version,input_hashes={**base.provenance.input_hashes,'base_forecast':base.sha256(),
            'correction':binding['parameters_sha256'],'OOF_cohort':binding['OOF_cohort_sha256'],
            'selection_lock':binding['selection_lock_sha256']},initial_state_source=base.provenance.initial_state_source,
        independent_ai=True)
    # Original values/QC immutable. New physical flags are computed, not hidden by clipping.
    return ForecastCube.create(run_id=base.run_id,issue_time=base.issue_time,produced_at=base.produced_at,
        available_at=base.available_at,mode=base.mode,values=base.values+delta,qc=base.qc,provenance=provenance)


def probabilistic_forecast(corrected: ForecastCube, *, model_version, calibration=None, **products):
    for record in (calibration or {}).values():
        if record.source_model_version!=corrected.provenance.model_version:
            raise ValueError('Probabilistic calibration belongs to a different corrected forecast')
    return ProbabilityForecast.create(point=corrected,model_version=model_version,calibration=calibration,
        raw_prediction_sha256=corrected.sha256(),**products)


def require_operational_history(valid_hours, available_hours, cutoff_hour, qc):
    """No substitution of valid_time for available_at; fail closed, no ECMWF fallback."""
    h=np.asarray(valid_hours);a=np.asarray(available_hours)
    if h.shape!=(8,) or a.shape!=h.shape or h.dtype.kind not in 'iu' or a.dtype.kind not in 'iu':
        raise ValueError('Eight actual state delivery timestamps required')
    if np.any(np.diff(h)!=6) or h[-1]>cutoff_hour or np.any(a>cutoff_hour) or np.any(a<h) or np.any(qc):
        raise ValueError('State history unavailable, late, gapped or QC rejected; forecast unavailable')
    return dict(status='INPUT_DELIVERY_CHECK_ONLY',operational_approval=False,
        remaining='Source/feature equivalence, domain shift, model inference timing and prospective skill require evidence')


ROOT=Path(__file__).resolve().parents[2]
ACCEPTED='reports/weather_ai/ai_mos_oof_runs/surface_l8_ai_mos_oof_v1_20261124_run01'
REVIEW='reports/weather_ai/ai_mos_oof_reviews/surface_l8_ai_mos_oof_v1_20261124_run01'
OOF_PIN='c02d70358add702e01e0aa23d533337072b845dbd8c9afe15df90fe72a7f3ff6'
OOF_ARCHIVE='bccbde13da74282ba1ea0916b7ae1e0465e8adb138c1cf47c0b596991c4b8da9'


PROTOCOL='''# Surface L8 AI-MOS: locked Kaggle execution

PREPARED_FOR_KAGGLE is software readiness, not measured correction skill.
Use accepted Surface L8_neighbor three-seed mean OOF only. Seven targets,
60 leads6..360h,18 exact lat/lon grids; first4 instantaneous, last3 previous6h.
ERA5 exact float64 reference; raw mean float32; no external NWP predictors.
Residual=reference-forecast. Identity, offset with shrinkage30/120/365 days,
conditional ridge alpha .01/.1/1,13 predictors declared in config. This small
engineering grid is locked before new weather fitting, not a scientific optimum.
Offset shrinkage uses distinct origin-days as an engineering scale, not an iid
sample size. Ridge standardized centered normal equations use a mean squared
residual objective plus alpha coefficient penalty; intercept unpenalized.
All natural-prevalence fit cases are used. Fit2020, selection2021 only.
Reference scales for dimensionless mean7 MAE are fit2020 only. Select best offset
and best ridge using Phase5B rain Pareto guard(MAE/RMSE/mean4threshold CSI), then
primary score/fixed candidate order; select global among identity and those two.
If selection denominator is undefined, fail closed; never rank a subset silently.
Lock candidate/parameters before refitting both controls2020-21. No future labels
or2022/23 used in correction selection or feature statistics. No projection arm;
keep negative forecasts and physical flags. Identity always retained if chosen
correction regresses. Analytic fits have no epochs, no fictitious learning curves.
No raw base models retrained, no old B2/TCN weights relabelled as Surface.

probability_fit2022H1(664), excluded July1-15 embargo(60),
probability_selection July16-Dec31(676), retrospective_audit2023(1400).
Keep all5604 input origins/role masks; embargo is explicitly excluded, not missing.
Purge by max actual label hour=origin+360, strictly before next role origin.
OOF base family selected from exposed2024;2023base errors previously read.
All new2023 evaluation is locked retrospective, not blind/prospective discovery.

Matched metrics raw/offset/ridge on full support: MAE/RMSE/Bias7x60, groups
6-24h/2-3d/4-7d/8-15d,H1/4/12/28/60, origin-month/calendar season/grid.
Rain .1/1/5/10mm per6h H/M/F/C/POD/FAR/CSI/ETS, intensity bins; denominator0 NA
with reason. Count physical valid-time/grid labels separately from forecast cases.
Calendar moving-origin blocks30/60days,2000replicates, seed20261124+stable SHA key;
all grids/leads retained per origin, no iid row bootstrap. Role calendar gaps
fail closed; fit/refit periods are not bootstrapped. Save starts, draws and deltas.
Primary selected-minus-M0 retrospective7x4cells; other comparisons secondary.
Nominal unadjusted intervals, no confirmatory significance from CI signs.
All non-improvements retained. Point MAE is not rare-event detection or calibration.

This handoff fits no probability. Bind probability/calibration to the resulting
selected corrected model SHA; fit2022H1, select2022H2 after embargo, audit2023.
P10/P50/P90 all7, rain occurrence/exceedances are later tasks. CRPS unavailable
without a complete distribution. No full-distribution claim from3quantiles.
No transfer to frozen final Surface weights without a separate compatibility/
scientific gate. Actual available_at, operational initial-state equivalence/
domain shift, full-chain latency and independent prospective/station verification
remain unavailable. No production/RAG change, acquisition, soil, or warning release.

Run preflight,fit_select,refit_predict,evaluate,seal,package on Kaggle CPU4threads.
8GiB RAM,6h session. Resource estimate includes raw input copying, predictions,
export duplication and3GiB reserve; measured post-install guard required. A
resource failure pauses full scope. Download complete working run before session
end; rerun same input/RUN_ID verifies committed stages. New experiment uses new ID.
Local work is packaging, structural checks, small synthetic fixture tests and
bounded JSON-weight reload only; no full weather fitting/evaluation/bootstrap.
'''


def prepare(destination):
    from training.weather_ai_surface import ai_mos as a
    from training.weather_ai_surface.ai_mos_oof import archive_tree
    destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Use a fresh handoff destination')
    original=ROOT/ACCEPTED;manifest=a.read(original/'experiment_manifest.json');receipt=a.read(original/'import_receipt.json')
    if receipt.get('status')!='SURFACE_OOF_ACCEPTED_STRUCTURAL_AND_SMALL_RELOAD' or not receipt.get('imported') or receipt.get('input_manifest_sha256')!=OOF_PIN or receipt.get('archive_sha256')!=OOF_ARCHIVE:
        raise ValueError('Accepted Surface OOF authority mismatch')
    if receipt['production_guard']!='PASS' or receipt['cleanup']!='PASS':raise ValueError('Upstream acceptance not complete')
    review=a.read(ROOT/REVIEW/'experiment_manifest.json')
    # The post-run review binds the actual official receipt and original manifest.
    if a.sha(original/'import_receipt.json') not in json.dumps(review) or a.sha(original/'experiment_manifest.json') not in json.dumps(review):
        raise ValueError('Review does not bind accepted original authority')
    wanted=['config.json','downstream_roles.csv','model_registry.json','sources/input_manifest.json','sources/folds.parquet']
    wanted += [n for n in manifest['files'] if n.startswith('fits/') and n.endswith(('receipt.json','scaler.json','scaler_state_indices.npy'))]
    wanted += [f'oof/OOF_{year}/{name}' for year in range(2020,2024) for name in ['origin_hour.npy','mean.npy','reference.npy','receipt.json']]
    for name in wanted:
        if name not in manifest['files'] or a.sha(original/name)!=manifest['files'][name]:raise ValueError('Changed accepted original: '+name)
    cfg=a.read(original/'config.json')
    if cfg['selected_arm']!='L8_neighbor' or cfg['seeds']!=[20261124,20261125,20261126] or cfg['feature_contract']['channels']!=a.e.CHANNELS:raise ValueError('Base contract mismatch')
    folder=destination/'input';folder.mkdir(parents=True)
    bindings=dict(accepted_run=ACCEPTED,accepted_receipt=receipt,receipt_sha256=a.sha(original/'import_receipt.json'),
        original_manifest_sha256=a.sha(original/'experiment_manifest.json'),review_manifest_sha256=a.sha(ROOT/REVIEW/'experiment_manifest.json'),
        verified_payload={n:manifest['files'][n] for n in wanted},prior_source_input_sha256=OOF_PIN,
        reference_authority='accepted canonical float64 OOF reference',seed_mean_authority='official accepted 3seed mean identity',
        legacy_corrections_reused=False)
    a.write(folder/'upstream_bindings.json',bindings);a.write(folder/'config.json',a.config())
    for year in range(2020,2024):
        for name in ['origin_hour.npy','mean.npy','reference.npy','receipt.json']:
            target=folder/'baseline'/str(year)/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(original/f'oof/OOF_{year}'/name,target)
    shutil.copy2(original/'downstream_roles.csv',folder/'downstream_roles.csv')
    for name in a.SOURCE+['training/weather_ai_surface/ai_mos_oof.py','kaggle/weather_ai/phase2/pipeline.py']:
        target=folder/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,target)
    requirements=(ROOT/'.runtime/weather_ai_surface_ai_mos_oof/handoff_v1_20261124_attempt05/input/requirements.txt').read_text(encoding='utf-8')
    requirements='\n'.join(line for line in requirements.splitlines() if not line.startswith(('torch','--extra-index-url')))+'\n'
    (folder/'requirements.txt').write_text(requirements,encoding='utf-8');(folder/'PROTOCOL.md').write_text(PROTOCOL,encoding='utf-8')
    # No losses, fitting or bootstrap: identity/roles/finite lightweight acceptance only.
    data=a.Data(folder)
    try:
        if len(data.hours)!=receipt['origins']:raise ValueError('Accepted origin count mismatch')
    finally:data.close()
    a.write(folder/'input_manifest.json',dict(id=a.ID,status='PREPARED_FOR_KAGGLE',files={str(p.relative_to(folder)).replace('\\','/'):a.sha(p) for p in folder.rglob('*') if p.is_file()}))
    pin=a.sha(folder/'input_manifest.json');path=destination/(a.ID+'_input.zip');archive_tree(folder,path)
    notebook=ROOT/'kaggle/weather_ai/ai_mos/v1/weather_ai_surface_ai_mos.ipynb';notebook.parent.mkdir(parents=True,exist_ok=True)
    notebook.write_text(json.dumps(make_notebook(pin,path.name),indent=1),encoding='utf-8')
    result=dict(status='PREPARED_FOR_KAGGLE',input_zip=str(path),input_dir=str(folder),input_manifest_sha256=pin,notebook=str(notebook),
        archive_sha256=a.sha(path),archive_bytes=path.stat().st_size,weather_fitting=False,full_evaluation=False,production_approval=False)
    a.write(destination/'preparation_receipt.json',result);return result


def make_notebook(pin,filename):
    from training.weather_ai_surface.ai_mos import ID
    setup=f'''from pathlib import Path
import os,sys,time,json,hashlib,zipfile,shutil,subprocess,importlib.util
INPUT=None  # ZIP or Kaggle's automatically extracted dataset directory
RUN_ID={ID+'_run01'!r}
PIN={pin!r}
ROOT=Path('/kaggle/working')/({ID!r}+'_'+PIN[:10])
RUNTIME=Path('/kaggle/working/{ID}_runtime')
if INPUT is None:
    choices=list(Path('/kaggle/input').rglob({filename!r}))
    if not choices:
        choices=[p.parent for p in Path('/kaggle/input').rglob('input_manifest.json') if hashlib.sha256(p.read_bytes()).hexdigest()==PIN]
    if len(choices)!=1:raise RuntimeError('Attach exactly this prepared dataset ZIP/extracted folder or set INPUT: '+str(choices))
    INPUT=choices[0]
INPUT=Path(INPUT)
def payload(name):
    if INPUT.is_dir():return (INPUT/name).read_bytes()
    with zipfile.ZipFile(INPUT) as z:return z.read(name)
raw=payload('input_manifest.json')
assert hashlib.sha256(raw).hexdigest()==PIN,'Notebook/input version mismatch'
manifest=json.loads(raw)
ROOT.mkdir(parents=True,exist_ok=True)
for name,digest in {{**manifest['files'],'input_manifest.json':PIN}}.items():
    p=(ROOT/name).resolve()
    assert p.is_relative_to(ROOT.resolve()) and not p.is_symlink(),'Unsafe input path'
    content=payload(name);assert hashlib.sha256(content).hexdigest()==digest,name
    if p.exists():assert hashlib.sha256(p.read_bytes()).hexdigest()==digest,'Existing input differs: '+name
    else:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
spec=importlib.util.spec_from_file_location('ai_mos_bootstrap',ROOT/'kaggle/weather_ai/phase2/pipeline.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)
os.environ['PIP_NO_CACHE_DIR']='1';os.environ['WEATHER_AI_RUNTIME_DIR']=str(RUNTIME)
PYTHON=bootstrap.prepare_runtime((ROOT/'requirements.txt').read_text(),RUNTIME,allow_install=True)
os.environ['WEATHER_AI_SESSION_DEADLINE']=str(time.time()+6*3600)
print('Input verified. CPU analytic correction only. No Surface model retraining.',ROOT)
'''
    runner='''def worker(stage):
    args=['--root',str(ROOT),'--run-id',RUN_ID,'--stage',stage]
    code="import sys,runpy;sys.path.insert(0,"+repr(str(ROOT))+");sys.argv=['ai_mos']+"+repr(args)+";runpy.run_module('training.weather_ai_surface.ai_mos',run_name='__main__')"
    log=ROOT.parent/('surface_ai_mos_'+stage+'.log')
    env=bootstrap.worker_environment(RUNTIME)
    env['OMP_NUM_THREADS']='4';env['OPENBLAS_NUM_THREADS']='4';env['MKL_NUM_THREADS']='4'
    with log.open('a',encoding='utf-8') as stream:
        p=subprocess.Popen([str(PYTHON),'-I','-u','-c',code],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for line in p.stdout:print(line,end='');stream.write(line);stream.flush()
        rc=p.wait()
    if rc==75:raise RuntimeError('PAUSED: retain/download whole working run, resume same input/RUN_ID. No reduced scope.')
    if rc:raise RuntimeError('Stage '+stage+' failed; see printed traceback and '+str(log))
worker('preflight')
'''
    cells=[dict(cell_type='markdown',metadata={},source=['# Surface L8 AI-MOS — accepted OOF only\nCPU4threads; no GPU required. Run top to bottom. No new base forecasts or probability fits.']),
        dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=setup.splitlines(True)),
        dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=runner.splitlines(True))]
    for stage in ['fit_select','refit_predict','evaluate','seal','package']:
        cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=[f"worker('{stage}')"]))
    cells.append(dict(cell_type='markdown',metadata={},source=['Download weather_ai_surface_ai_mos_results.zip and weather_ai_surface_ai_mos_results.checksum.json from /kaggle/working. Keep logs. Technical acceptance precedes probability fitting; no operational approval.']))
    return dict(nbformat=4,nbformat_minor=5,metadata=dict(kernelspec=dict(display_name='Python 3',language='python',name='python3')),cells=cells)


def import_ai_mos(archive,checksum,trusted_input_dir,input_sha256,destination=None,execute=False):
    from training.weather_ai_surface import ai_mos as a
    from pipelines.weather.surface_artifacts import extract_verified
    archive=Path(archive);trusted=Path(trusted_input_dir);side=a.read(checksum)
    if side['sha256']!=a.sha(archive) or side['bytes']!=archive.stat().st_size:raise ValueError('Result archive checksum')
    if a.sha(trusted/'input_manifest.json')!=input_sha256:raise ValueError('Trusted input pin mismatch')
    a.verify_files(trusted);check_production_guard();cfg=a.read(trusted/'config.json');values=0;fixtures=0
    with tempfile.TemporaryDirectory(prefix='surface_ai_mos_import_') as temp:
        folder=Path(temp)/'result';extract_verified(archive,folder)
        completion=a.read(folder/'completion.json')
        if completion.get('input_manifest_sha256')!=input_sha256 or completion.get('status')!='SURFACE_AI_MOS_COMPLETED_PENDING_ACCEPTANCE':raise ValueError('Completion input authority')
        for name in ['input_manifest.json','config.json','downstream_roles.csv','upstream_bindings.json','PROTOCOL.md']:
            if a.sha(folder/name)!=a.sha(trusted/name):raise ValueError('Input changed: '+name)
        for name in a.SOURCE+['training/weather_ai_surface/ai_mos_oof.py','requirements.txt']:
            if a.sha(folder/'sources'/name)!=a.sha(trusted/name):raise ValueError('Source snapshot mismatch: '+name)
        for p in (trusted/'baseline').rglob('*'):
            if p.is_file() and a.sha(p)!=a.sha(folder/p.relative_to(trusted)):raise ValueError('Raw baseline/reference changed')
        data=a.Data(trusted)
        try:
            lock=a.read(folder/'selection_lock.json');rows=pd_read(folder/'selection_trials.csv')
            if lock['post_roles_used'] or lock['fit_origin_sha256']!=a.fingerprint(data.role_hours('mos_fit')) or lock['selection_origin_sha256']!=a.fingerprint(data.role_hours('mos_selection')):raise ValueError('Selection role lineage')
            if a.sha(folder/'selection_trials.csv')!=lock['selection_trials_sha256']:raise ValueError('Selection table lock')
            chosen=a.v.choose_candidates([r for r in rows if r['arm'] in ['M0']+list(lock['controls'].values())])[0]
            if chosen!=lock['selected']:raise ValueError('Saved-table selection rule differs')
            for role in ['mos_selection']+a.POST:
                h,p,_=data.load(role);names=[x['arm'] for x in cfg['candidates']] if role=='mos_selection' else ['M0','OFFSET','RIDGE']
                for name in names:
                    modelpath=folder/'models'/('prefit' if role=='mos_selection' else 'refit')/(name+'.json');model=a.read(modelpath)
                    fit_h=data.role_hours('mos_fit') if role=='mos_selection' else np.r_[data.role_hours('mos_fit'),data.role_hours('mos_selection')]
                    if model['fit_origin_sha256']!=a.fingerprint(fit_h) or model['max_fit_label_hour']!=int(max(fit_h))+360 or model['features']!=a.FEATURES or model['residual_sign']!='reference-forecast' or model['base_model']!=cfg['base_model']:raise ValueError('Correction weights lineage')
                    if role!='mos_selection' and model['selection_lock_sha256']!=a.sha(folder/'selection_lock.json'):raise ValueError('Refit occurred without matching selection lock')
                    with a.mapped(folder/'predictions'/role/f'{name}.npy') as prediction:
                        if prediction.shape!=p.shape or prediction.dtype!=np.float32:raise ValueError('Output shape/dtype')
                        for k in range(0,len(h),32):
                            if not np.isfinite(prediction[k:k+32]).all():raise ValueError('Missing corrected values')
                            if name=='M0' and not np.array_equal(prediction[k:k+32],p[k:k+32]):raise ValueError('Identity changed')
                        ix=np.unique([0,len(h)-1]);expected=a.apply(p[ix],h[ix],model,cfg)
                        if not np.allclose(expected,prediction[ix],rtol=1e-5,atol=1e-4):raise ValueError('Small JSON-weight reload fixture mismatch')
                        values+=int(prediction.size);fixtures+=int(expected.size)
            binding=a.read(folder/'probabilistic_binding.json');selected='M0' if lock['selected']=='M0' else lock['selected'].split('_')[0]
            if binding['selected_stream']!=selected or binding['parameters_sha256']!=a.sha(folder/'models/refit'/f'{selected}.json') or binding['selection_lock_sha256']!=a.sha(folder/'selection_lock.json') or binding['operational_approval']:raise ValueError('Probability binding mismatch')
        finally:data.close()
        check_production_guard()
        if execute:
            if destination is None:raise ValueError('Explicit destination required')
            destination=Path(destination)
            if destination.exists():raise FileExistsError('Accepted results immutable')
            destination.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(folder,destination)
    result=dict(status='SURFACE_AI_MOS_IMPORTED_STRUCTURAL_SMALL_JSON_RELOAD' if execute else 'SURFACE_AI_MOS_DRY_RUN_PASS',
        imported=execute,prediction_values_checked=values,fixture_values=fixtures,archive_sha256=a.sha(archive),input_manifest_sha256=input_sha256,
        full_metric_recomputation=False,local_fitting=False,probabilistic_fitted=False,final_transfer_accepted=False,
        production_guard='PASS',cleanup='PASS',operational_approval=False)
    if execute:a.write(destination/'import_receipt.json',result)
    return result


def check_production_guard():
    from training.weather_ai_surface import ai_mos as a
    guard=a.read(ROOT/'reports/weather_ai/phase7_reviews/phase7_full20_v1_20261124/production_guard.json')
    if len(guard['files'])<3:raise ValueError('Production guard missing')
    for name,digest in guard['files'].items():
        if a.sha(ROOT/name)!=digest:raise ValueError('Production guard changed: '+name)
    return 'PASS'


def pd_read(path):
    import pandas as pd
    return pd.read_csv(path).to_dict('records')


def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='command',required=True)
    build=sub.add_parser('prepare');build.add_argument('--destination',type=Path,required=True)
    imp=sub.add_parser('import');imp.add_argument('--archive',type=Path,required=True);imp.add_argument('--checksum',type=Path,required=True)
    imp.add_argument('--trusted-input-dir',type=Path,required=True);imp.add_argument('--input-sha256',required=True)
    imp.add_argument('--destination',type=Path);imp.add_argument('--execute-import',action='store_true')
    args=p.parse_args()
    result=prepare(args.destination) if args.command=='prepare' else import_ai_mos(args.archive,args.checksum,args.trusted_input_dir,args.input_sha256,args.destination,args.execute_import)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

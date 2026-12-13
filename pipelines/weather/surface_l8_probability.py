"""Trusted M0 probabilistic handoff/import and read-only research inference adapter."""
from pathlib import Path
import argparse
import json
import shutil
import tempfile

import numpy as np
import pandas as pd

from training.weather_ai_probabilistic import surface_l8 as s
from pipelines.weather import surface_ai_mos as mos

ROOT=Path(__file__).resolve().parents[2]
ACCEPTED=ROOT/'reports/weather_ai/ai_mos_runs/surface_l8_ai_mos_v1_20261124_run01'
OOF=ROOT/'reports/weather_ai/ai_mos_oof_runs/surface_l8_ai_mos_oof_v1_20261124_run01'

PROTOCOL='''# Surface L8 M0 probabilistic experiment

Source=accepted surface_l8_ai_mos_v1_20261124__M0. No base/OOF/AI-MOS or ECMWF
MOS refit. Exact18grids,7physical targets,60leads6..360h. First4instant;last3
previous6h. Canonical reference float64,point/products float32. Missing is NaN,
never zero. Forecast/reference exact UTC origin+lead and native grid order.

Fit2022H1(664origins),selection2022H2(676,after July1-15 embargo),audit2023(1400).
Fit label-tail strictly before selection origin; never use selection or audit
labels in fitted parameters/quantile scales. No refit on2022H2 after selection.
These periods/family were exposed earlier; retrospective research, not blind.

Exactly2quantile candidates, no hyperparameter search: Q_empirical(reference
quantiles perlead pooled18grids),Q_conditional(six non-rain targets: M0+empirical
residual P10/P50/P90 perlead; rain: observed amount quantiles within4 fit-only
M0-amount bins perlead). Quantile minimum100cases/30distinct origin-days; thin
rain bin falls back to empirical perlead with explicit reason. Rain uses its
own zero/trace-containing amount distribution, no Gaussian/exponential assumption.
Sort quantiles and clamp only tp/SSR>=0 as explicit registered arms. Td quantiles
are min(Td,T) at equal alpha; STR remains signed. Preserve unprojected conditional
bank. These are marginals, no joint-distribution/cross-variable trajectory claim.
Select by mean3alpha pinball2022H2,per-target except T/Td chosen jointly by mean
pinball/std_fit for that pair. Tie1e-12 prefers empirical. No correction point
change; quantile P50 and raw point remain distinct products.

Rain P(Y>0) separate from P(Y>=.1/1/5/10mm per6h). Fit perlead pooledgrid
empirical frequencies baseline and monotone isotonic of fixed M0/(1+M0).
No labels in score transformation. Reuse Phase6B isotonic/PAVA code, not its
fitted weights. Physical(time,grid) keys unique perlead. Before fit, require
>=100positive and100negative physical labels,>=30positive and30negative valid
days,>=3occupied fixed30day blocks in each class. Isotonic also needs>=20unique
score values and no complete/quasi score separation. These are predeclared
engineering support gates, not agronomic thresholds or independent-sample proof.
Record unique physical labels,valid days,positive-day episodes and block occupancy;
effective iid sample size NOT_AVAILABLE. Repeated origin/lead/grid positions must
never be called independent storms. Fit-support failure => NaN for that event/lead
in every bank. Isotonic fit failure => conditional abstention, never raw score
masquerading as a probability. Constant empirical frequency is a valid baseline,
not evidence of a skillful conditional detector. Preserve reasons and masks.

Equal-weight descending PAVA on available events includes occurrence; unsupported
events stay NaN, are never imputed by coherence projection. Retain raw bank.
Select rain bank perlead using mean Brier on the empirical-supported event subset
in2022H2; conditional eligible only if all those events present. No ranking a
smaller subset or filling unsupported rare events. No cutoff optimization; this
run supplies probabilities, not operational rain alerts. Conditional score outside
fit knot range is endpoint-clamped and documented, not extrapolated probability.

Metrics both selected/candidates and empirical controls: pinball eachalpha,
strict/weak quantile coverage, inclusive P10-P90 coverage and width, Brier/AP/AUC/
10equal-bin reliability/ECE perlead/group/month/calendar-season/grid. Report
availability/universe/abstentions; zero denominators and empty bins => NA/reason.
Compare quantile raw/projected on same support. Report physical flags and all
regressions. M0 MAE/RMSE/Bias and fixed rain contingency remain separate point
diagnostics; quantile/probability improvement never implies point/extreme skill.
CRPS NOT_AVAILABLE:3quantiles and5event probabilities do not define complete CDF.

Retrospective2023 paired moving calendar-origin30/60day blocks,2000replicates,
seed20261124+SHA key; keep all grids/leads/alphas oforigin together. Save draws,
starts,deltas/undefined counts. Primary selected-minus-empirical group pinball
7x4 and Brier5x4; nominal unadjusted, no confirmatory significance from CI signs.
Fit/predict stages record partial commits; same input/RUN_ID resumes verified
stages. Checkpoint ZIP binds input/config/run; safe extraction, no downloaded
Python/pickle execution by trusted importer. CPU4threads,RAM8GiB,6h session;
post-install free disk guard includes results+export+checkpoint+safety, never
reduce scope to fit. Actual runtime/peak remains unavailable before Kaggle.

After accepted results only: prepare frozen final L8 transfer with exact feature/
scaler/binding and no retune on exposed years. Operational adapter requires actual
available_at,8consecutive6h states,valid physical units/QC,domain compatibility;
missing/late states => forecast unavailable. No production modification. No
acquisition,upper-air/Aurora restart,or new research branch. Prospective/station
verification,Weather Context/Agro-RAG/Decision Engine final acceptance remain pending.
'''


def prepare(destination):
    destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Fresh handoff directory required')
    receipt=s.read(ACCEPTED/'import_receipt.json');binding=s.read(ACCEPTED/'probabilistic_binding.json')
    original=s.read(ACCEPTED/'experiment_manifest.json');oof=s.read(OOF/'import_receipt.json')
    if receipt['status']!='SURFACE_AI_MOS_IMPORTED_STRUCTURAL_SMALL_JSON_RELOAD' or not receipt['imported'] or receipt['cleanup']!='PASS':raise ValueError('AI-MOS not accepted')
    if oof['status']!='SURFACE_OOF_ACCEPTED_STRUCTURAL_AND_SMALL_RELOAD' or not oof['imported']:raise ValueError('OOF authority missing')
    if binding['corrected_model_version']!=s.MODEL or binding['selected_stream']!='M0' or s.read(ACCEPTED/'selection_lock.json')['selected']!='M0':raise ValueError('Wrong selected M0 binding')
    source_cfg=s.read(ACCEPTED/'config.json');upstream=s.read(ACCEPTED/'upstream_bindings.json')
    if s.sha(OOF/'import_receipt.json')!=upstream['receipt_sha256'] or s.sha(OOF/'experiment_manifest.json')!=upstream['original_manifest_sha256']:
        raise ValueError('OOF acceptance differs from the authority used by M0')
    for name in ['config.json','upstream_bindings.json','probabilistic_binding.json']:
        if s.sha(ACCEPTED/name)!=original['files'][name]:raise ValueError('Changed accepted input authority: '+name)
    for key in ['channels','units','latitude','longitude','leads']:
        if source_cfg[key]!=s.config()[key]:raise ValueError('Source target/grid/lead/unit contract: '+key)
    for name,digest in [('models/refit/M0.json',binding['parameters_sha256']),('selection_lock.json',binding['selection_lock_sha256'])]:
        if s.sha(ACCEPTED/name)!=digest or original['files'][name]!=digest:raise ValueError('M0 authority changed')
    mos.check_production_guard();folder=destination/'input';folder.mkdir(parents=True)
    cfg=s.config();s.write(folder/'config.json',cfg)
    authorities={}
    for role in s.ROLES:
        phash=binding[role+'_origin_sha256'];year=2023 if role=='retrospective_audit' else 2022
        for name in [f'baseline/{year}/origin_hour.npy',f'baseline/{year}/reference.npy',f'predictions/{role}/M0.npy']:
            if s.sha(ACCEPTED/name)!=original['files'][name]:raise ValueError('Accepted M0/reference changed: '+name)
            authorities[name]=original['files'][name]
        h=np.load(ACCEPTED/f'baseline/{year}/origin_hour.npy',allow_pickle=False);roles=s.a.role_table(h)
        keep=roles.role.to_numpy()==role;hh=h[keep]
        if s.a.fingerprint(hh)!=phash:raise ValueError('M0 role hash')
        dest=folder/'inputs'/role;dest.mkdir(parents=True)
        s.save(dest/'origin_hour.npy',hh);shutil.copy2(ACCEPTED/f'predictions/{role}/M0.npy',dest/'point.npy')
        with s.mapped(ACCEPTED/f'baseline/{year}/reference.npy') as y:s.save(dest/'reference.npy',y[keep])
    h=np.load(ACCEPTED/'baseline/2022/origin_hour.npy',allow_pickle=False);s.save(folder/'inputs/excluded_embargo_origins.npy',h[s.a.role_table(h).role.to_numpy()=='excluded_embargo'])
    s.write(folder/'binding.json',dict(source_model=s.MODEL,selected_stream='M0',AI_MOS_binding=binding,
        AI_MOS_receipt=receipt,OOF_receipt=oof,accepted_manifest_sha256=s.sha(ACCEPTED/'experiment_manifest.json'),
        AI_MOS_receipt_sha256=s.sha(ACCEPTED/'import_receipt.json'),OOF_receipt_sha256=s.sha(OOF/'import_receipt.json'),
        role_hashes={r:binding[r+'_origin_sha256'] for r in s.ROLES},required_original_files=authorities))
    for name in s.SOURCE+['kaggle/weather_ai/phase2/pipeline.py']:
        dest=folder/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,dest)
    requirements=(ROOT/'.runtime/weather_ai_surface_ai_mos/handoff_v1_20261124/input/requirements.txt').read_text(encoding='utf-8')
    (folder/'requirements.txt').write_text(requirements,encoding='utf-8');(folder/'PROTOCOL.md').write_text(PROTOCOL,encoding='utf-8')
    data=s.Data(folder);rows,cont=s.input_qc(data,cfg)
    pd.DataFrame(rows).to_csv(destination/'rain_support_by_lead.csv',index=False);pd.DataFrame(cont).to_csv(destination/'target_coverage_by_lead.csv',index=False)
    summary=pd.DataFrame(rows);fit=summary[summary.role=='probability_fit']
    counts=fit.groupby('event').agg(supported_leads=('supported','sum'),score_supported_leads=('score_supported','sum'),
        min_positive_labels=('positive_physical_labels','min'),min_positive_valid_days=('positive_valid_days','min'),min_positive_30day_blocks=('positive_30day_blocks','min'))
    counts.to_csv(destination/'fit_support_summary.csv')
    s.write(folder/'input_manifest.json',dict(id=s.ID,status='PREPARED_FOR_KAGGLE',files={p.relative_to(folder).as_posix():s.sha(p) for p in folder.rglob('*') if p.is_file()}))
    pin=s.sha(folder/'input_manifest.json')
    from training.weather_ai_surface.ai_mos_oof import archive_tree
    archive=destination/(s.ID+'_input.zip');archive_tree(folder,archive)
    notebook=ROOT/'kaggle/weather_ai/surface_l8_probability/v1/weather_ai_surface_l8_probability.ipynb';notebook.parent.mkdir(parents=True,exist_ok=True)
    notebook.write_text(json.dumps(make_notebook(pin,archive.name),indent=1),encoding='utf-8')
    result=dict(status='PREPARED_FOR_KAGGLE',input_zip=str(archive),input_dir=str(folder),notebook=str(notebook),input_manifest_sha256=pin,
        bytes=archive.stat().st_size,sha256=s.sha(archive),weather_fitting=False,Kaggle_executed=False,
        support_by_event=counts.reset_index().to_dict('records'),operational_approval=False)
    s.write(destination/'preparation_receipt.json',result);return result


def make_notebook(pin,filename):
    nb=mos.make_notebook(pin,filename)
    setup=''.join(nb['cells'][1]['source']).replace('surface_l8_ai_mos_v1_20261124',s.ID).replace('CPU analytic correction only. No Surface model retraining.','CPU probabilistic postprocessing only; M0 frozen.')
    setup=setup.replace('INPUT=None  # ZIP or Kaggle',"CHECKPOINT=None  # attach an exported checkpoint ZIP to resume the same RUN_ID\nINPUT=None  # ZIP or Kaggle")
    runner=''.join(nb['cells'][2]['source']).replace('def worker(stage):','def worker(stage,checkpoint=None):').replace("    code=", "    if checkpoint is not None:args+=['--checkpoint',str(checkpoint)]\n    code=")
    runner=runner.replace('training.weather_ai_surface.ai_mos','training.weather_ai_probabilistic.surface_l8').replace('surface_ai_mos_','surface_l8_probability_')
    runner=runner.replace("worker('preflight')","if CHECKPOINT is not None:worker('restore',CHECKPOINT)\nworker('preflight')")
    nb['cells'][0]['source']=['# Surface L8 M0 probabilistic — accepted source only\nCPU4threads. Unsupported rain events abstain. Run top to bottom.']
    nb['cells'][1]['source']=setup.splitlines(True);nb['cells'][2]['source']=runner.splitlines(True)
    nb['cells']=nb['cells'][:3]
    for stage in ['fit','predict_selection','select','predict_audit','evaluate','seal','package']:
        nb['cells'].append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=[f"worker('{stage}')"]))
    nb['cells'].append(dict(cell_type='markdown',metadata={},source=["Download weather_ai_surface_l8_probability_results.zip and weather_ai_surface_l8_probability_results.checksum.json. To pause after a worker returns, export: `worker('checkpoint', ROOT.parent/('surface_l8_probability_checkpoint_'+str(time.time_ns())+'.zip'))`. Keep checkpoint and matching input; restore with CHECKPOINT on the same RUN_ID. No operational approval."]))
    return nb


def forecast(point,model_records,lock,parameters_sha256,fit_cohort_sha256):
    """Bound research inference only. No live retrieval or production routing."""
    from pipelines.weather.surface_probability import ProbabilityForecast,Calibration
    point.validate()
    if point.provenance.model_version!=s.MODEL or lock['source_model']!=s.MODEL or lock['audit_used']:
        raise ValueError('Wrong model/selection binding; final-model transfer not accepted')
    p=point.values.reshape(1,60,7,18).astype(np.float32);banks=s.predict(p,model_records);q,prob=s.selected(banks,lock)
    meta={f'quantile:{t}':Calibration('empirical','calibration_fit',s.MODEL,fit_cohort_sha256,parameters_sha256) for t in s.a.e.CHANNELS}
    if np.isfinite(prob[...,0]).any():meta['rain_occurrence_gt0']=Calibration('other_frozen','calibration_fit',s.MODEL,fit_cohort_sha256,parameters_sha256)
    if np.isfinite(prob[...,1:]).any():meta['rain_exceedance']=Calibration('other_frozen','calibration_fit',s.MODEL,fit_cohort_sha256,parameters_sha256)
    return ProbabilityForecast.create(point=point,model_version=s.ID,raw_prediction_sha256=point.sha256(),
        quantiles=q[0].reshape(60,7,6,3,3),rain_occurrence=prob[0,:,:,0].reshape(60,6,3),
        rain_exceedance=prob[0,:,:,1:].reshape(60,6,3,4),calibration=meta,
        uncertainty_flags=('EXPERIMENTAL','NO_OPERATIONAL_WARNING_APPROVAL','PARTIAL_RAIN_ABSTENTION'))


def import_result(archive,checksum,trusted_input_dir,input_sha256,destination=None,execute=False):
    from pipelines.weather.surface_artifacts import extract_verified
    archive=Path(archive);trusted=Path(trusted_input_dir);side=s.read(checksum)
    if s.sha(archive)!=side['sha256'] or archive.stat().st_size!=side['bytes']:raise ValueError('ZIP checksum')
    if s.sha(trusted/'input_manifest.json')!=input_sha256:raise ValueError('Input pin')
    s.a.verify_files(trusted);mos.check_production_guard();values=0
    with tempfile.TemporaryDirectory(prefix='surface_l8_probability_import_') as tmp:
        folder=Path(tmp)/'result';extract_verified(archive,folder);receipt=s.read(folder/'scientific_receipt.json')
        if receipt['status']!='PROBABILISTIC_COMPLETE_PENDING_ACCEPTANCE' or receipt['input_manifest_sha256']!=input_sha256 or receipt['source_model']!=s.MODEL:raise ValueError('Scientific receipt binding')
        for name in ['input_manifest.json','config.json','binding.json','PROTOCOL.md']:
            if s.sha(folder/name)!=s.sha(trusted/name):raise ValueError('Input differs: '+name)
        for name in s.SOURCE+['requirements.txt']:
            if s.sha(folder/'sources'/name)!=s.sha(trusted/name):raise ValueError('Source differs: '+name)
        for path in (trusted/'inputs').rglob('*'):
            if path.is_file() and s.sha(path)!=s.sha(folder/path.relative_to(trusted)):raise ValueError('Point/reference/keys changed')
        cfg=s.read(trusted/'config.json');data=s.Data(trusted);lock=s.read(folder/'selection_lock.json')
        if lock['audit_used'] or lock['source_model']!=s.MODEL or lock['fit_origin_sha256']!=s.a.fingerprint(data.hours['probability_fit']) or lock['selection_origin_sha256']!=s.a.fingerprint(data.hours['probability_selection']):raise ValueError('Selection lineage')
        if s.sha(folder/'selection_lock.json')!=receipt['selection_lock_sha256']:raise ValueError('Selection lock hash')
        records=s.models(folder)
        for model in records:
            if model['source_model']!=s.MODEL or model['fit_origin_sha256']!=lock['fit_origin_sha256']:raise ValueError('Fit model lineage')
        for name,digest in lock['model_hashes'].items():
            if s.sha(folder/name)!=digest:raise ValueError('Fitted parameters changed after lock')
        for role in ['probability_selection','retrospective_audit']:
            h,p,_=data.load(role);ix=np.array([0,len(h)-1]);expected=s.predict(p[ix],records);q,prob=s.selected(expected,lock)
            for name,fixture in [('Q_selected',q),('P_selected',prob)]:
                with s.mapped(folder/'predictions'/role/(name+'.npy')) as saved:
                    if saved.shape!=(len(h),*fixture.shape[1:]):raise ValueError('Product dimensions')
                    if not np.allclose(saved[ix],fixture,equal_nan=True,rtol=1e-5,atol=1e-4):raise ValueError('Small model reload fixture')
                    if name=='Q_selected':
                        for start in range(0,len(h),32):
                            part=saved[start:start+32]
                            if not np.isfinite(part).all() or np.any(np.diff(part,axis=-1)<0) or np.any(part[:,:,4:6]<0) or np.any(part[:,:,1]>part[:,:,0]):raise ValueError('Quantile physical/noncrossing contract')
                    else:
                        for start in range(0,len(h),32):
                            part=saved[start:start+32];finite=part[np.isfinite(part)]
                            if np.isinf(part).any() or np.any((finite<0)|(finite>1)) or not np.array_equal(s.coherent(part),part,equal_nan=True):raise ValueError('Probability/abstention/coherence contract')
                    values+=int(fixture.size)
        mos.check_production_guard()
        if execute:
            if destination is None or Path(destination).exists():raise ValueError('Fresh explicit destination')
            shutil.copytree(folder,destination)
    result=dict(status='SURFACE_L8_PROBABILITY_STRUCTURAL_AND_SMALL_RELOAD_ACCEPTED' if execute else 'DRY_RUN_PASS',
        imported=execute,fixture_values=values,input_manifest_sha256=input_sha256,archive_sha256=s.sha(archive),
        local_fitting=False,full_metric_recomputation=False,cleanup='PASS',production_guard='PASS',final_transfer=False,operational=False)
    if execute:s.write(Path(destination)/'import_receipt.json',result)
    return result


def main():
    parser=argparse.ArgumentParser();subs=parser.add_subparsers(dest='command',required=True)
    p=subs.add_parser('prepare');p.add_argument('--destination',type=Path,required=True)
    p=subs.add_parser('import');p.add_argument('--archive',type=Path,required=True);p.add_argument('--checksum',type=Path,required=True)
    p.add_argument('--trusted-input-dir',type=Path,required=True);p.add_argument('--input-sha256',required=True)
    p.add_argument('--destination',type=Path);p.add_argument('--execute-import',action='store_true')
    x=parser.parse_args();result=prepare(x.destination) if x.command=='prepare' else import_result(x.archive,x.checksum,x.trusted_input_dir,x.input_sha256,x.destination,x.execute_import)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

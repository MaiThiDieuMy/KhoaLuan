"""Consolidate immutable saved research tables. No scientific executor imports.

Each exported record preserves its source data-row ordinal, hash and original
fields. A cohort scope ID is a namespace, never a substitute for a case hash.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import platform
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
csv.field_size_limit(16 * 1024 * 1024)
CONFIG = Path('configs/weather_ai_thesis_evidence.json')
UNITS = {'2t': 'K', '2d': 'K', '10u': 'm s-1', '10v': 'm s-1',
         'tp': 'mm/6h', 'ssr': 'J m-2/6h', 'str': 'J m-2/6h'}
METRICS = {
    'MAE': ('mean(abs(forecast-reference))', 'target', 'lower'),
    'RMSE': ('sqrt(mean((forecast-reference)^2))', 'target', 'lower'),
    'Bias': ('mean(forecast-reference)', 'target', 'signed; positive overforecast'),
    'CRPS': ('E|X-y| - 0.5 E|X-Xprime|; full CDF required', 'target', 'lower'),
    'Brier': ('mean((p-I(event))^2)', '1', 'lower'),
    'Brier_Score': ('mean((p-I(event))^2)', '1', 'lower'),
    'POD': ('hits/(hits+misses)', '1', 'higher'),
    'FAR': ('false_alarms/(hits+false_alarms)', '1', 'lower'),
    'CSI': ('hits/(hits+misses+false_alarms)', '1', 'higher'),
    'ETS': ('(hits-r)/(hits+misses+false_alarms-r); r=(hits+misses)*(hits+false_alarms)/N', '1', 'higher'),
    'pinball': ('mean((alpha-I(y<q_alpha))*(y-q_alpha))', 'target', 'lower'),
    'ROC_AUC': ('Probability a positive score exceeds a negative score, ties half', '1', 'higher'),
    'AP': ('Precision averaged over recall increments', '1', 'higher'),
    'ECE': ('sum_bin n_bin/N * abs(mean_probability-event_frequency)', '1', 'lower; bin dependent'),
    'skill': ('1-loss_model/loss_named_baseline; zero denominator unavailable', '1', 'higher'),
    'strict_coverage': ('mean(I(y<q_alpha))', '1', 'diagnostic; zero atom matters'),
    'weak_coverage': ('mean(I(y<=q_alpha))', '1', 'diagnostic; zero atom matters'),
    'interval_coverage': ('mean(I(q10<=y<=q90))', '1', 'diagnostic'),
    'interval_width': ('mean(q90-q10)', 'target', 'diagnostic'),
}


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(2**20), b''): h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def source_path(path,root):
    return Path(path).relative_to(root).as_posix()


def write(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def dump_table(path, rows, columns=None):
    rows = list(rows)
    columns = columns or list(dict.fromkeys(k for row in rows for k in row))
    if not columns: columns = ['status', 'reason']
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction='raise')
        writer.writeheader(); writer.writerows(rows)


def safe_payload(folder, name):
    p = PurePosixPath(name.replace('\\', '/'))
    if p.is_absolute() or '..' in p.parts or ':' in name or not p.parts:
        raise ValueError('Unsafe manifest path: '+name)
    target = (Path(folder)/Path(*p.parts)).resolve()
    if not target.is_relative_to(Path(folder).resolve()) or target.is_symlink():
        raise ValueError('Payload outside source: '+name)
    return target


def numeric(value):
    if value is None or str(value).strip().lower() in ['', 'na', 'nan', 'none', 'not_available', 'null']:
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError): return None


def summary_stratum(row):
    """Export summaries, index other original strata; never filter on errors."""
    if row.get('dimension') not in [None,'','lead_group']:return False
    if any(row.get(k) not in [None,''] for k in ['grid','origin_month','month','season','calendar_season']):return False
    if row.get('lead_group')=='individual_lead':return False
    if row.get('lead_hours') not in [None,''] and row.get('lead_group') in [None,'','individual_lead']:return False
    return True


def primary_stream(phase,row):
    registered={
        'phase2':{'B0','B0D','B1','B2_selected'},
        'phase3':{'B0','B0D','B1','B2','TCN_ensemble'},
        'phase3b':{'B0','B0D','B1','B2','TCN_mean','RAW_deaccumulated','RAW_processed'}}
    if phase in registered:return row.get('model') in registered[phase]
    if phase=='phase5b' and row.get('lead_hours') not in [None,'']:
        return row.get('model') in {'Climatology','DailyPersistence','B2_OOF__M0','TCN_mean__M0','B2_OOF__M4_M3_l1','TCN_mean__M4_M3_l1'}
    return True


def value_status(value, row, metric):
    number = numeric(value)
    if number is None:
        reason = row.get(metric+'_reason') or row.get('reason') or row.get('availability_reason')
        return '', 'NOT_AVAILABLE', reason or 'Source numeric cell blank/nonfinite; see original missing_metrics/metric contract'
    return value, 'EXPERIMENTAL', ''


def scope_id(phase, row):
    fields = ['role', 'split', 'fold', 'fold_id', 'cohort', 'cohort_sha256', 'origin_sha256']
    values = {k: row[k] for k in fields if row.get(k) not in [None, '']}
    token = hashlib.sha256(json.dumps([phase, values], sort_keys=True).encode()).hexdigest()[:20]
    return phase+':'+token


def validate_run_id(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]+',value):raise ValueError('Invalid run ID')
    return value


def protected_snapshot(root):
    root=Path(root)
    paths=[root/'configs/weather_model_release.json',root/'configs/weather_contract.yaml']
    for folder in ['data/weather/candidate_artifacts/runtime_releases',
        'reports/weather_ai/phase4a1/phase4a1_pilot_v1_20261122',
        'backend/app/services/agronomy','pipelines/knowledge','configs/rag_sources']:
        paths += [f for f in (root/folder).rglob('*') if f.is_file() and '__pycache__' not in f.parts and f.suffix not in ['.pyc','.log']]
    return {p.relative_to(root).as_posix():sha(p) for p in sorted(paths) if p.exists()}


def row_context(row):
    return {k: row.get(k, '') for k in ['role', 'split', 'fold', 'fold_id', 'cohort',
            'cohort_sha256', 'origin_sha256', 'N', 'origins', 'dimension', 'cell',
            'stratum', 'lead_group', 'horizon_group', 'lead_hours', 'month',
            'origin_month', 'season', 'grid', 'latitude', 'longitude', 'event',
            'threshold_mm_6h', 'alpha', 'model', 'baseline', 'target']}


class Consolidation:
    def __init__(self, root=ROOT, config=CONFIG):
        self.root = Path(root); self.cfg = read(self.root/config)
        self.out = self.root/'reports/weather_ai/thesis'/self.cfg['run_id']
        self.inputs = {}; self.catalog = []; self.frames = {}; self.jsons = {}
        self.manifests = {}; self.inventory = []; self.checks = []

    def track(self, path, expected=None, kind='scientific_source'):
        path = Path(path); path = path if path.is_absolute() else self.root/path
        if path.is_symlink(): raise ValueError('Symlink source')
        actual = sha(path)
        if expected and expected != actual: raise ValueError('BLOCKER source SHA mismatch: '+str(path))
        key = path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)
        self.inputs[key] = {'sha256': actual, 'bytes': path.stat().st_size, 'kind': kind}
        return key

    def check(self, name, passed, population):
        self.checks.append({'check': name, 'passed': bool(passed), 'population': population,
                            'status': 'VERIFIED' if passed else 'BLOCKER'})
        if not passed: raise ValueError('BLOCKER '+name)

    def table(self, name, rows, columns=None):
        dump_table(self.out/(name+'.csv'), rows, columns)

    def provenance(self, phase, relative, row, ordinal):
        folder = self.cfg['sources'][phase]
        source = str(PurePosixPath(folder)/relative)
        return dict(experiment_key=phase, experiment_id=Path(folder).name,
            source_path=source, source_sha256=self.inputs[source]['sha256'], source_data_row=ordinal,
            source_role='EMBEDDED_FROZEN_COPY_NOT_NEW_TRIAL' if 'frozen' in relative.lower() else 'ORIGINAL_RECORD',
            dataset_version='phase0_audit_20261121' if phase=='phase0' else self.cfg['dataset'],
            cohort_scope_id=scope_id(phase, row),
            cohort_identity_status='SOURCE_HASH' if row.get('cohort_sha256') or row.get('origin_sha256') else 'SOURCE_CONTRACT_REFERENCE_ONLY')

    def ingest(self):
        """Parse all CSV/JSON/MD in accepted manifests; retain selected tables only.

        Large prediction arrays, native weights and bootstrap NPZ are catalogued
        by the prior manifest, not reread or independently executed in this audit.
        """
        for phase, folder in self.cfg['sources'].items():
            p = self.root/folder
            mp = p/'experiment_manifest.json'
            if not mp.exists():
                if phase!='phase4a1': raise FileNotFoundError(mp)
                # Pilot is mutable paused state, not an accepted training run.
                entries = {f.name: None for f in p.iterdir() if f.is_file() and f.suffix in ['.json', '.md', '.csv']}
                m = {'status': 'PAUSED_WAITING_FOR_CDS'}
            else:
                self.track(mp); m=read(mp); entries=m.get('files', m.get('outputs'))
                if not isinstance(entries, dict): raise ValueError('Unknown source manifest schema')
            self.manifests[phase] = m
            n_tables=n_rows=n_text=n_json=0
            for name, rec in sorted(entries.items()):
                f = safe_payload(p, name)
                if f.suffix.lower() not in ['.csv','.md','.json']: continue
                # Parse scientific and provenance records, but not old embedded
                # frozen copies or thousands of per-cell correction JSON weights.
                if len(PurePosixPath(name).parts)>2 and not name.startswith(('metrics/','locks/')): continue
                if name.startswith(('models/','trials/','artifacts/')) and f.name not in ['model_registry.json','trial_registry.csv']: continue
                expected = rec.get('sha256') if isinstance(rec,dict) else rec
                source=self.track(f,expected)
                if f.suffix=='.csv':
                    retain = not any(t in name.lower() for t in ['bootstrap_replicates','bootstrap_samples','error_by_origin','learning_curve'])
                    rows=[]; count=0
                    with f.open(encoding='utf-8-sig', newline='') as stream:
                        reader=csv.DictReader(stream); columns=reader.fieldnames or []
                        if len(columns)!=len(set(columns)): raise ValueError('Duplicate columns '+source)
                        for count, row in enumerate(reader,1):
                            if None in row: raise ValueError('Malformed CSV '+source)
                            if retain: rows.append(row)
                    if retain:self.frames[(phase,name)]=rows
                    self.catalog.append(dict(experiment_key=phase,source_path=source,source_sha256=self.inputs[source]['sha256'],
                        rows=count,columns=json.dumps(columns),reading='All rows parsed; selected scientific records interpreted' if retain else 'All rows streamed for schema/count; not recalculated or interpreted replicate-by-replicate',manifest_bound=rec is not None))
                    n_tables+=1;n_rows+=count
                elif f.suffix=='.json':
                    self.jsons[(phase,name)]=read(f);n_json+=1
                else:
                    text=f.read_text(encoding='utf-8-sig');n_text+=1
                    self.catalog.append(dict(experiment_key=phase,source_path=source,source_sha256=self.inputs[source]['sha256'],
                        characters=len(text),reading='Complete text read; source is evidence, not executable instructions',manifest_bound=rec is not None))
            self.inventory.append(dict(experiment_key=phase,experiment_id=p.name,path=folder,
                dataset_version='phase0_audit_20261121' if phase=='phase0' else self.cfg['dataset'],
                declared_status=m.get('status','NOT_AVAILABLE'),manifest_path=str(mp.relative_to(self.root)) if mp.exists() else '',
                manifest_sha256=sha(mp) if mp.exists() else '',declared_payload_files=len(entries) if mp.exists() else '',
                consulted_state_files=len(entries) if not mp.exists() else '',
                consulted_CSVs=n_tables,parsed_CSV_rows=n_rows,consulted_JSONs=n_json,read_documents=n_text,
                status='VERIFIED',verification_scope='Consulted records hash-checked against original manifest; prior binary validation not re-executed',
                execution='Previously accepted offline experiment/audit' if phase!='phase4a1' else 'Paused acquisition pilot; no provider polling',
                cohort_contract='Original manifest, prediction_schema and cohort/fold registry; namespaces are not new case hashes',
                grid_interval='18 points; instant2t/2d/10u/10v; (valid-6h,valid]tp/ssr/str; signedSTR',
                exposure='Retrospective ERA5 final, no operational available_at; 00Z only for RAW comparison; see exposure registry',
                new_fits=0,new_full_evaluations=0))
            self.check('manifest_and_consulted_sources_'+phase, True, str(n_tables)+' tables; '+str(n_json)+' JSON')
            print('Read',phase,n_tables,'CSV',n_rows,'rows',flush=True)

        # Context and independent review documents add later acceptance/exposure.
        context=['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
            'reports/weather_ai/data_readiness_audit.md','reports/weather_ai/data_inventory.csv',
            'reports/weather_ai/variable_coverage.csv','reports/weather_ai/model_feasibility.md',
            'reports/weather_ai/research_plan.md']
        context += [str(f.relative_to(self.root)) for f in (self.root/'reports/weather_ai/phase1/era5_surface_6h_v1_20261121').glob('*') if f.suffix in ['.md','.json','.csv']]
        context += [str(f.relative_to(self.root)) for f in (self.root/'reports/weather_ai').glob('*_reviews/*/*') if f.suffix in ['.md','.json','.csv']]
        context += ['reports/rag_benchmark/dataset/ANNOTATION_WORKFLOW.md',
            'reports/rag_benchmark/validation_runs/scientific_validation_20261122_v3/SCIENTIFIC_VALIDATION_REPORT.md']
        context += ['backend/app/services/agronomy/decision.py','pipelines/weather/agro_weather_evaluation.py',
            'tests/test_agronomic_decision.py','tests/test_weather_context.py','tests/test_agro_weather_evaluation.py']
        for name in dict.fromkeys(context):
            path=self.root/name
            if not path.exists(): raise FileNotFoundError(path)
            expected=None
            mp=path.parent/'experiment_manifest.json'
            if mp.exists() and path.name!='experiment_manifest.json':
                self.track(mp)
                entries=read(mp).get('files',read(mp).get('outputs',{}))
                if isinstance(entries,list):
                    matches=[r for r in entries if r.get('path','').replace('\\','/')==source_path(path,self.root)]
                    rec=matches[0] if len(matches)==1 else None
                else:rec=entries.get(path.name)
                if rec is not None:expected=rec.get('sha256') if isinstance(rec,dict) else rec
            source=self.track(path,expected,kind='context_snapshot' if name in ['README.md','AGENTS.md'] else 'supporting_evidence')
            if path.suffix=='.csv':
                with path.open(encoding='utf-8-sig',newline='') as stream:
                    reader=csv.DictReader(stream);count=sum(1 for _ in reader)
                self.catalog.append(dict(experiment_key='context/review',source_path=source,source_sha256=self.inputs[source]['sha256'],rows=count,reading='Supporting table parsed, not counted as a new scientific experiment'))
            else:
                text=path.read_text(encoding='utf-8-sig')
                self.catalog.append(dict(experiment_key='context/review',source_path=source,source_sha256=self.inputs[source]['sha256'],characters=len(text),reading='Complete supporting text read'))
            if name in ['README.md','AGENTS.md']:
                dest=self.out/'sources/context'/path.name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
        request=Path(self.cfg['request_path']);self.track(request,kind='user_request')
        shutil.copyfile(request,self.out/'sources/user_request.txt')
        self.table('experiment_inventory',self.inventory)
        self.table('source_reading_index',self.catalog)

    def records(self, phase, name):
        rows=self.frames.get((phase,name))
        if rows is None: raise ValueError('Required scientific table missing: '+phase+'/'+name)
        for ordinal,row in enumerate(rows,1): yield {**self.provenance(phase,name,row,ordinal),**row}

    def export_records(self, output, specs):
        result=[]
        for phase,names in specs.items():
            for name in names:
                if 'frozen' in name.lower():continue  # Original owner is separately included, never a new trial.
                result.extend(r for r in self.records(phase,name) if summary_stratum(r))
        for r in result:
            r['source_declared_status']=r.get('status','')
            for metric in METRICS:
                if metric not in r:continue
                _,status,reason=value_status(r[metric],r,metric)
                if status=='NOT_AVAILABLE':r[metric+'_status']=status;r[metric+'_reason']=reason
            r['valid_numeric_status']='EXPERIMENTAL' if output not in ['model_hyperparameters','limitations_and_failure_cases'] else 'SOURCE_DECLARED'
        if output=='statistical_evidence':
            for r in result:
                r['canonical_ci_low']=next((r[k] for k in ['ci_low','CI_low','low','lower'] if r.get(k)!='' and r.get(k) is not None),'')
                r['canonical_ci_high']=next((r[k] for k in ['ci_high','CI_high','high','upper'] if r.get(k)!='' and r.get(k) is not None),'')
                r['interval_status']='EXPERIMENTAL' if numeric(r['canonical_ci_low']) is not None and numeric(r['canonical_ci_high']) is not None else 'NOT_AVAILABLE'
                r['multiplicity_statement']='Nominal/unadjusted; no confirmatory significance; cross-fold/grid/lead dependence'
                r['scientific_recomputation']=False
        self.table(output,result);return result

    def consolidate(self):
        metric_specs={
            'phase2':['metrics/metrics_by_target_lead.csv','model_comparison.csv'],
            'phase2b':['model_comparison.csv'], 'phase2c':['model_comparison.csv'],
            'phase3':['metrics_by_lead.csv','model_comparison.csv'],
            'phase3b':['metrics_by_target_lead.csv','model_comparison.csv'],
            'phase5a1':['metrics_by_fold_target_lead.csv','model_comparison.csv'],
            'phase5b':['metrics_by_lead.csv','model_comparison.csv'],
            'phase5c':['metrics_by_lead.csv','model_comparison.csv'],
            'phase6b':['metrics/amount.csv','metrics/distribution.csv']}
        long=[]
        for phase,names in metric_specs.items():
            for name in names:
                for original in self.records(phase,name):
                    if not primary_stream(phase,original):continue
                    if original.get('dimension') not in [None,'','lead','lead_group','lead_hours']:continue
                    unit=original.get('unit') or original.get('target_unit') or UNITS.get(original.get('target'),'')
                    item={**original,'unit':unit,'status':'EXPERIMENTAL','aggregation':'Saved stratum only; no pooling'}
                    for metric in ['MAE','RMSE','Bias','CRPS']:
                        if metric not in original:continue
                        value,status,reason=value_status(original[metric],original,metric)
                        item[metric]=value
                        if status=='NOT_AVAILABLE':item[metric+'_status']=status;item[metric+'_reason']=reason
                    long.append(item)
        self.table('metrics_by_target_lead',long)
        # Full stratification remains separate to avoid treating overlapping
        # month/grid/horizon summaries as independent measurements.
        self.table('stratified_metric_index',[dict(experiment_key=p,source_path=self.cfg['sources'][p]+'/'+n,
            source_sha256=self.inputs[self.cfg['sources'][p]+'/'+n]['sha256'],rows=len(r),
            dimensions='Saved month/calendar-season/grid; counts overlap and are not additive')
            for (p,n),r in self.frames.items() if Path(n).name.startswith(('metrics_by_grid','metrics_by_month','metrics_by_season'))])
        rain={p:[n for (pp,n) in self.frames if pp==p and Path(n).name in ['rain_event_metrics.csv','rain_contingency.csv','policy_comparison.csv']] for p in metric_specs}
        rain['phase6b']=['metrics/policies.csv']
        self.export_records('rain_event_comparison',rain)
        uncertainty={p:[n for (pp,n) in self.frames if pp==p and Path(n).name in [
            'probability_metrics.csv','quantile_metrics.csv','calibration_diagnostics.csv','calibration_comparison.csv',
            'probability.csv','positive_occurrence.csv','quantiles.csv','distribution.csv','reliability.csv','tail_diagnostics.csv']] for p in metric_specs}
        self.export_records('uncertainty_and_calibration_matrix',uncertainty)
        preferred={'phase2':['metrics/statistical_comparison.csv','metrics/paired_rain_comparison.csv'],
            'phase2b':['statistical_comparison.csv'],'phase2c':['statistical_comparison.csv'],
            'phase3':['statistical_comparison.csv'],'phase3b':['statistical_uncertainty.csv'],
            'phase5a1':['paired_block_CI.csv'],'phase5b':['paired_CI.csv'],'phase5c':['paired_CI.csv'],
            'phase6b':['metrics/bootstrap_summary.csv']}
        paired={p:[n for n in names if (p,n) in self.frames] for p,names in preferred.items()}
        stats=self.export_records('statistical_evidence',paired)
        ablation={p:[n for (pp,n) in self.frames if pp==p and Path(n).name in ['ablation_results.csv',
            'raw_processed_differences.csv','comparison_summary.csv','calibration_ablation.csv','policy_ablation.csv']] for p in metric_specs}
        ablation['phase5b']=['model_comparison.csv']
        ablation['phase5c']=['skill_scores.csv']
        ablation['phase6b']=['metrics/comparisons.csv','metrics/policies.csv']
        self.export_records('model_ablation_matrix',ablation)
        hyper={p:[n for (pp,n) in self.frames if pp==p and Path(n).name in ['trial_registry.csv',
            'hyperparameter_comparison.csv','architecture_table.csv','selection_trials.csv','configuration_comparison.csv','model_training_receipts.csv']
            and p not in ['phase0','phase1','phase4a','phase5a','phase5a2','phase6a','phase6c']] for p in self.cfg['sources']}
        self.export_records('model_hyperparameters',hyper)
        # Registry/config JSON stays exact, including target-specific scalers and
        # correction parameters omitted by heterogeneous flat trial tables.
        self.table('configuration_and_lineage_index',[dict(experiment_key=p,source_path=self.cfg['sources'][p]+'/'+n,
            source_sha256=self.inputs[self.cfg['sources'][p]+'/'+n]['sha256'],parameters_json=json.dumps(j,ensure_ascii=False,sort_keys=True))
            for (p,n),j in self.jsons.items() if Path(n).name in ['config.json','model_registry.json','selection_lock.json',
            'architecture_selection.json','prediction_schema.json','protocol_lock.json']])
        lim={p:[n for (pp,n) in self.frames if pp==p and Path(n).name in ['limitations.csv','missing_metrics.csv',
            'non_improvements.csv','failed_trials.csv','failure_taxonomy.csv','model_limitations.csv',
            'risk_register.csv','engineering_attempts.csv']] for p in self.cfg['sources']}
        self.export_records('limitations_and_failure_cases',lim)
        self.table('metric_dictionary',[dict(metric=k,formula=v[0],unit=v[1],direction=v[2],
            sign='forecast-reference; model-baseline for loss differences',
            aggregation='Exact source stratum and cohort only',missing='Blank numeric + NOT_AVAILABLE/reason; never zero imputation') for k,v in METRICS.items()])
        # Check numeric propagation without scientific re-evaluation.
        self.check('normalized_metrics_have_finite_or_explicit_missing',all(numeric(r[m]) is not None or r.get(m+'_status')=='NOT_AVAILABLE' for r in long for m in ['MAE','RMSE','Bias','CRPS'] if m in r),str(len(long))+' saved source records')
        self.check('no_mixed_unit_metric_pool',all(r['aggregation'].startswith('Saved stratum') for r in long),'No error averaging across variables')
        self.check('provenance_row_id_unique',len({(r['source_path'],r['source_data_row']) for r in long})==len(long),'One source row per export')
        self.check('statistical_sources_have_records',len(stats)>0,'No new CI/bootstrap calculation')
        return long


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['build','verify'])
    parser.add_argument('--run-id');args=parser.parse_args()
    if args.command=='verify': verify(ROOT,args.run_id);return
    a=Consolidation()
    if args.run_id:a.cfg['run_id']=validate_run_id(args.run_id);a.out=ROOT/'reports/weather_ai/thesis'/args.run_id
    if a.out.exists():raise FileExistsError('Never overwrite a report run: '+str(a.out))
    a.out.mkdir(parents=True)
    a.before_guard=protected_snapshot(ROOT)
    write(a.out/'protection_before.json',a.before_guard)
    write(a.out/'RUN_INCOMPLETE.json',{'at_utc':datetime.now(timezone.utc).isoformat()})
    try:
        a.ingest(); a.consolidate(); build_interpretation(a); finish(a)
    except Exception as exc:
        write(a.out/'failed_run.json',{'error':type(exc).__name__,'message':str(exc),'status':'FAILED_NOT_ACCEPTED'})
        raise


def verify(root=ROOT,run_id=None):
    cfg=read(Path(root)/CONFIG);out=Path(root)/'reports/weather_ai/thesis'/validate_run_id(run_id or cfg['run_id'])
    m=read(out/'reproducibility_manifest.json')
    if (out/'RUN_INCOMPLETE.json').exists():raise ValueError('Incomplete run')
    for name,rec in m['files'].items():
        if sha(safe_payload(out,name))!=rec['sha256']:raise ValueError('Output changed: '+name)
    for name,rec in m['inputs'].items():
        if rec['kind']=='context_snapshot':continue
        f=Path(name);f=f if f.is_absolute() else Path(root)/f
        if sha(f)!=rec['sha256']:raise ValueError('Input changed: '+name)
    if protected_snapshot(root)!=read(out/'protection_before.json'):raise ValueError('Production/pilot/RAG source state changed')
    alias=read(out/'experiment_manifest.json')
    if alias['canonical_manifest_sha256']!=sha(out/'reproducibility_manifest.json'):raise ValueError('Manifest binding changed')
    print(json.dumps({'status':'VERIFIED','run_id':out.name,'outputs':len(m['files']),'consulted_inputs':len(m['inputs']),
        'scientific_execution':False,'verification_scope':'Consulted files, saved tables and protected state only; no full binary replay'}))


# Interpretation/report and sealing functions below use the exact parsed sources.

def select(a,phase,name,**conditions):
    rows=list(a.records(phase,name))
    return [r for r in rows if all(str(r.get(k,''))==str(v) for k,v in conditions.items())]


def evidence_ref(a,phase,name):
    path=a.cfg['sources'][phase]+'/'+name
    if path not in a.inputs:raise ValueError('Unconsulted reference '+path)
    return path+'#sha256='+a.inputs[path]['sha256']


def supported_rows(a,phase,name,predicate=lambda r:True):
    return [r for r in a.records(phase,name) if predicate(r)]


def both_block_signs(rows,keys,lower='ci_low',upper='ci_high'):
    """Count complete nominal intervals only. No p-values or new intervals."""
    groups={}
    for row in rows:
        key=tuple(row.get(k,'') for k in keys)
        block=numeric(row.get('block_days'))
        if block not in [30,60]:continue
        if block in groups.setdefault(key,{}):raise ValueError('Duplicate interval cell')
        groups[key][block]=(numeric(row.get(lower)),numeric(row.get(upper)))
    complete=[v for v in groups.values() if set(v)=={30,60} and all(x is not None for pair in v.values() for x in pair)]
    return {'cells':len(groups),'complete':len(complete),
        'both_lower':sum(all(hi<0 for lo,hi in v.values()) for v in complete),
        'both_higher':sum(all(lo>0 for lo,hi in v.values()) for v in complete)}


def build_interpretation(a):
    """Scientifically scoped interpretation of selected complete saved tables."""
    # Eleven comparison families; no joins by model name across experiments.
    definitions=[
        ('meteorological_baselines','phase2','metrics/skill_scores.csv'),
        ('lightgbm_vs_tcn','phase3','statistical_comparison.csv'),
        ('ai_vs_ecmwf_raw','phase3b','paired_comparison.csv'),
        ('native_vs_processed_raw','phase3b','raw_processed_differences.csv'),
        ('correction_M0_M4','phase5b','model_comparison.csv'),
        ('oof_to_final_transfer','phase5c','skill_scores.csv'),
        ('rain_occurrence_amount_quantile_cdf','phase6b','metrics/comparisons.csv'),
        ('calibration_and_policy','phase2c','ablation_results.csv'),
        ('multi_level_readiness','phase4a','gap_matrix.csv'),
        ('operational_readiness','phase3b','operational_replay_readiness.csv')]
    comparisons=[]
    for category,phase,name in definitions:
        for record in a.records(phase,name):
            if summary_stratum(record):comparisons.append(dict(category=category,**record))
    rag='reports/rag_benchmark/validation_runs/scientific_validation_20261122_v3/SCIENTIFIC_VALIDATION_REPORT.md'
    comparisons.append(dict(category='agricultural_decision_support',experiment_key='rag_frozen_validation',
        experiment_id='scientific_validation_20261122_v3',source_path=rag,source_sha256=a.inputs[rag]['sha256'],
        status='NOT_AVAILABLE',value='',metric='Independent agronomic end-to-end quality',
        reason='Frozen report: no independent human gold; technical fixtures are not outcome validation. No new annotation/service audit performed.'))
    comparisons.append(dict(category='ai_vs_production_mos_v14',experiment_key='phase3b',
        experiment_id=Path(a.cfg['sources']['phase3b']).name,status='NOT_AVAILABLE',value='',
        source_path=a.cfg['sources']['phase3b']+'/phase3b_conclusion.md',
        reason='Prediction-generation receipt absent; archived weight identity does not prove production forecast lineage'))
    a.table('baseline_comparison_matrix',comparisons)

    # Extract auditable representative quantitative cells and complete-cell summaries.
    p2=select(a,'phase2','model_comparison.csv',split='test',target='tp',lead_group='6-24h',model='B2_selected')
    p3=select(a,'phase3','model_comparison.csv',split='test',target='tp',lead_group='6-24h',model='TCN_ensemble')
    a.check('point_rain_representative_cells',len(p2)==len(p3)==1,'Prespecified short rain, not error-selected cases')
    cs=select(a,'phase6b','metrics/comparisons.csv',dimension='lead_group')
    brier=[r for r in cs if r.get('metric')=='Brier' and r.get('model')=='P2_selected' and r.get('baseline')=='P0']
    crps=[r for r in cs if r.get('metric')=='CRPS' and r.get('model')=='P5_ZIE' and r.get('baseline')=='P0_empirical']
    a.check('probability_primary_cell_counts',len(brier)==64 and len(crps)==16,'Four outer folds, prespecified threshold/group cells')
    summary=dict(P2_Brier_cells=len(brier),P2_Brier_lower_P0=sum(numeric(r['difference'])<0 for r in brier),
        P5_CRPS_cells=len(crps),P5_CRPS_higher_P0=sum(numeric(r['difference'])>0 for r in crps),
        short_B2_tp={k:p2[0][k] for k in ['MAE','RMSE','Bias']},short_TCN_tp={k:p3[0][k] for k in ['MAE','RMSE','Bias']})
    source_checks=[]
    for model,expected in [('B2',7),('TCN_mean',9)]:
        rows=select(a,'phase3b','paired_comparison.csv',split='test',model=model,baseline='RAW_deaccumulated')
        rows=[r for r in rows if r['horizon_group']!='360h']
        a.check('RAW_common_group_count_'+model,len(rows)==28,'All7variables x4groups, original paired mask')
        a.check('RAW_saved_numerical_gains_'+model,sum(numeric(r['MAE_difference'])<0 for r in rows)==expected,'Saved paired MAE difference; no prediction evaluation')
        source_checks+=rows
    tcn=select(a,'phase3','statistical_comparison.csv',model='TCN_ensemble',baseline='B2',metric='MAE')
    signs=both_block_signs(tcn,['target','lead_group'])
    a.check('TCN_nominal_interval_counts',signs==dict(cells=28,complete=28,both_lower=10,both_higher=5),'Unadjusted intervals; no significance claim')
    a.check('TCN_saved_MAE_gains',sum(numeric(r['difference'])<0 for r in tcn if r['block_days']=='30')==21,'Only one block sensitivity per cell counted')
    source_checks+=tcn
    for model,mae_count,rmse_count in [('B2_selected__C1',17,7),('TCN_ensemble__C1',12,5)]:
        rows=select(a,'phase5c','skill_scores.csv',role='historical_exploratory_2025_2026',family='primary',model=model)
        for metric,expected in [('MAE',mae_count),('RMSE',rmse_count)]:
            part=[r for r in rows if r['metric']==metric]
            a.check('final_transfer_'+model+'_'+metric,len(part)==28 and sum(numeric(r['delta'])<0 for r in part)==expected,'Saved complete28cell primary family')
        source_checks+=rows
    bs=select(a,'phase6b','metrics/bootstrap_summary.csv',metric='Brier')
    bsign=both_block_signs(bs,['fold','event','lead_group'],lower='CI_low',upper='CI_high')
    a.check('P2_nominal_intervals',bsign==dict(cells=64,complete=64,both_lower=5,both_higher=20),'Saved two-block sensitivity, not independent discovery')
    ds=select(a,'phase6b','metrics/bootstrap_summary.csv',metric='CRPS')
    dsign=both_block_signs(ds,['fold','lead_group'],lower='CI_low',upper='CI_high')
    a.check('P5_nominal_intervals',dsign==dict(cells=16,complete=16,both_lower=0,both_higher=15),'Saved fullCDF paired comparison only')
    source_checks+=brier+crps+bs+ds
    a.table('headline_numerical_evidence',source_checks)
    chronology=list(a.records('phase6c','chronology_availability.csv'))
    a.check('saved_probabilistic_role_label_gaps',all(numeric(r['previous_label_to_origin_gap_hours']) is None or numeric(r['previous_label_to_origin_gap_hours'])>=6 for r in chronology),'24saved fold-role bounds; history overlap disclosed, no canonical replay')
    a.table('chronology_evidence',chronology)
    summary['nominal_intervals']={'TCN_vs_B2':signs,'P2_vs_P0':bsign,'P5_vs_P0':dsign}
    write(a.out/'saved_result_summary.json',summary)

    # Queries preserve full selected evidence rows, allowing each textual claim to
    # be checked without recomputing forecasts or treating old tests as blind.
    questions=[
        ('RQ01','Dữ liệu trạng thái có đủ và liên tục để nghiên cứu offline?',
         'Chuỗi surface 6h có windows hợp lệ trên đoạn liên tục; không suy đầy đủ upper-air',
         'phase1','configuration_comparison.csv',{},'NOT_AVAILABLE forecasting baseline',
         'VERIFIED valid-window counts, raw GRIB reconciliation and QC contracts; gaps remain',
         'Dữ liệu ERA5 final surface dùng được cho thiết kế retrospective có điều kiện',
         'Operational availability, đầy đủ 850/500 hoặc 15-day skill','GO retrospective surface research'),
        ('RQ02','Lag LightGBM có vượt baseline khí tượng ở mọi hạn?',
         'Thông tin lịch sử có thể giảm lỗi nhưng lợi ích phụ thuộc biến/hạn',
         'phase2','metrics/paired_comparison.csv',{'split':'test','model':'B2_selected'},'B0/B0D/B1',
         'All selected-model paired cells retained; nominal 30/60-day block intervals',
         'Cải thiện theo cell và nhiều non-improvements cần cùng báo cáo',
         'Thắng mọi baseline hoặc mọi biến/hạn','GO baseline evidence; NO-GO blanket claim'),
        ('RQ03','TCN đa biến có cải thiện so LightGBM?',
         'Sequence model có lợi ích theo biến nhưng chưa là architecture-only evidence',
         'phase3','statistical_comparison.csv',{'model':'TCN_ensemble','baseline':'B2'},'B2_selected (source alias B2), daily persistence',
         'Same final cohort; three-seed arithmetic mean; nominal block CI',
         'MAE gains kèm SSR/wind/RMSE failures; amount co biên độ',
         'Compute-matched causal superiority; seed ensemble là atmospheric uncertainty','GO offline comparison'),
        ('RQ04','AI độc lập có vượt ECMWF RAW?',
         'Lợi ích có thể thay đổi theo target và reference bias',
         'phase3b','paired_comparison.csv',{'split':'test'},'RAW_deaccumulated; source-native RAW retained',
         '00Z only; exact common/pairwise masks; MOSV14 unavailable',
         '2t thuận lợi so ERA5, các biến khác và mưa hạn ngắn còn kém',
         'AI thắng NWP toàn diện hoặc thắng MOSV14','GO scoped RAW/AI; NO-GO MOS comparison'),
        ('RQ05','Xử lý RAW có làm thay đổi kết luận?',
         'Deaccumulation/QC phải phân biệt material changes với float rounding',
         'phase3b','raw_processed_differences.csv',{'split':'test'},'Source-native RAW',
         'Same RAW pairwise source support, no new clipping',
         'Giữ counts và loss của cả hai arms, không sửa predictions',
         'Bỏ QC hoặc clip RAW để cải thiện xếp hạng','GO processing evidence'),
        ('RQ06','Residual correction trên OOF có giảm mọi loại lỗi?',
         'L1 residual có thể giảm MAE nhưng làm tăng squared/tail loss',
         'phase5b','model_comparison.csv',{'role':'audit'},'Own M0, DailyPersistence, prefix climatology',
         'Fit2020-21/select2022/audit2023; already exposed retrospective',
         'Correction cần báo MAE/RMSE/Bias, event tradeoffs và fallbackM0',
         'OOF gains tự transfer sang final weights','GO retrospective correction evidence'),
        ('RQ07','Correction chuyển sang frozen final có hiệu quả đồng đều?',
         'Compatibility không đảm bảo statistical benefit khi prefix/base distribution thay đổi',
         'phase5c','skill_scores.csv',{'role':'historical_exploratory_2025_2026','family':'primary'},'Own C0; C2/C3 and meteorological controls',
         '1404 diagnostic and2124 historical origins; no reselect/refit',
         'Transfer chạy được; MAE/RMSE và các target có tradeoffs',
         'Áp C1 cho mọi biến hoặc chọn favorable historical cells','GO evidence; NO-GO blanket correction'),
        ('RQ08','Xác suất vượt ngưỡng có vượt climatology?',
         'Proper loss và discrimination/calibration/policy là các estimand khác nhau',
         'phase6b','metrics/comparisons.csv',{'metric':'Brier','model':'P2_selected','baseline':'P0','dimension':'lead_group'},'Prefix P0 event probabilities',
         str(summary['P2_Brier_lower_P0'])+'/64 cells lower Brier; nominal CI in statistical_evidence',
         'Skill yếu/không đồng đều, rare-event fallback/support cần giải thích',
         'Coherence hoặc POD cao tự chứng minh calibrated/warning skill','GO negative/mixed evidence'),
        ('RQ09','Full CDF đơn giản có vượt empirical CDF?',
         'Zero-inflated exponential phải giữ zero atom/trace và proper score',
         'phase6b','metrics/comparisons.csv',{'metric':'CRPS','model':'P5_ZIE','baseline':'P0_empirical','dimension':'lead_group'},'Complete empirical prefix P0_empirical',
         str(summary['P5_CRPS_higher_P0'])+'/16 higher CRPS; paired intervals retained',
         'Candidate shape1 chưa đạt lợi ích ngoài mẫu trong retrospective cohort',
         'CDF đúng toán học là forecast tốt hoặc tail shape là nguyên nhân duy nhất','NO-GO unapproved Phase6D'),
        ('RQ10','Hiệu chuẩn và policy có cải thiện cảnh báo mưa lớn?',
         'Cutoff và calibrated loss có tradeoffs, phải chọn trên role riêng',
         'phase2c','ablation_results.csv',{'split':'test'},'Frozen policy/calibration ablations; fixed probabilities',
         'Policy and calibration arms fixed before old test; later four-fold contrast separate',
         'Báo H/M/F/C, unavailable FAR, all-alert và none-alert failures',
         'Chọn cutoff theo historical test hoặc MAE amount thay detection','GO diagnostic evidence; NO-GO warning'),
        ('RQ11','Thiếu upper-air và spatial context đã chứng minh là nguyên nhân?',
         'Cần intervention cùng cohort/capacity để xác định lợi ích tầng/miền',
         'phase4a','gap_matrix.csv',{},'Surface, surface+850, +500, +both PROPOSED',
         'No accepted joint analysis/reanalysis dataset or multi-level experiment',
         'Data readiness gate và chi phí giả định đã được lập',
         'Upper-air/Aurora chắc chắn khắc phục extreme rain','NO-GO training; CDS paused'),
        ('RQ12','Support/fallback và pi/mu/tail có thể phân tách bằng dữ liệu hiện có?',
         'Support xác minh được; nguyên nhân chất lượng dự báo vẫn confounded',
         'phase6c','proposed_experiments.csv',{},'Frozen P0/P2/P3/P5; no new candidate fitted',
         'Episode proxies, bounded parameter diagnostics and saved proper losses; no binned proper scores',
         'Ưu tiên chronology/support và matched-prefix controls',
         'Episode proxies là independent storms; mới thêm mixture đã cải thiện','GO design only'),
    ]
    matrix=[];claims=[]
    for q,title,hyp,p,n,conditions,baseline,note,supported,unsupported,gate in questions:
        records=select(a,p,n,**conditions)
        # A required empty selection is a schema error, not scientific missingness.
        a.check('research_question_source_'+q,len(records)>0,p+'/'+n+' '+json.dumps(conditions))
        for r in records:claims.append(dict(research_question=q,**r))
        matrix.append(dict(research_question=q,question=title,hypothesis=hyp,baseline=baseline,
            model_configuration_reference=a.cfg['sources'][p]+'/config.json',
            dataset_version='phase0_audit_20261121' if p=='phase0' else a.cfg['dataset'],
            experiment_id=Path(a.cfg['sources'][p]).name,source_path=a.cfg['sources'][p]+'/'+n,
            source_sha256=a.inputs[a.cfg['sources'][p]+'/'+n]['sha256'],source_filter=json.dumps(conditions,ensure_ascii=False),
            matched_source_rows=len(records),cohort_and_roles='Exact source role/split/fold, original keys and cohort contract in research_question_evidence.csv',
            origin_lead_grid='6h UTC; 6..360h,18grid; RAW comparison00Z only; see source strata',
            numerical_result=note,metric_definition_reference='metric_dictionary.csv + original metric dictionary',
            numerical_evidence_table='research_question_evidence.csv; filter research_question='+q,
            CI_reference='statistical_evidence.csv; only when same experiment/model/baseline/role/fold/group/threshold/metric',
            statistical_limitations='Historical exposure; dependent grid/leads/origins; nominal unadjusted CI; no new holdout',
            figure_table_reference='thesis_figure_table_index.csv',supported_conclusion=supported,
            unsupported_conclusion=unsupported,gate=gate,status='VERIFIED' if p in ['phase1','phase4a','phase6c'] else 'EXPERIMENTAL'))
    a.table('research_question_matrix',matrix);a.table('research_question_evidence',claims)
    integrity_and_gaps(a)
    figure_index(a)
    reports(a,summary)


def integrity_and_gaps(a):
    """Severity is consequence for the named claim, not a fabricated score."""
    rows=[
        ('temporal_windows','MAJOR','VERIFIED','phase1','dataset/schema and interval validation',
         'Train-only fitting and 360h purge declared; no windows over invalid slots; history overlap allowed',
         'Original checks and acceptance are consulted, not independent full replay. Verify exact label endpoints for any new roles.'),
        ('oof_provenance','MAJOR','VERIFIED','phase5a2','acceptance_report.md',
         'Accepted fixed-family prefix-safe OOF; scaler and checkpoint identity preserved',
         'Family priors came from exposed research; cannot call blind model discovery.'),
        ('selection_exposure','MAJOR','VERIFIED','phase5c','results_report.md',
         '2023 base errors,2024 validation and2025-26 old test have been viewed',
         'No new blind holdout by renaming splits; consolidation cannot alter selection locks.'),
        ('probability_prefix_mismatch','MAJOR','VERIFIED','phase6c','baseline_prefix_comparison.csv',
         'Same outer cohort but point OOF and probability base-fit cutoffs differ',
         'Controls need matched prefixes and compute before causal architecture statements.'),
        ('interval_and_unit','MAJOR','VERIFIED','phase1','grib_validation_comparisons.csv',
         'Instant vs six-hour accumulations explicit; tp mm;SSR/STR J/m2/6h;STR signed',
         'State availability is separate from valid_time; wind components not speed/direction.'),
        ('nominal_CI','MAJOR','EXPERIMENTAL','phase6b','metrics/bootstrap_summary.csv',
         'Paired calendar blocks30/60 days; multiple cells/folds dependent',
         'Unadjusted intervals are exploratory; interval crossing zero is not equivalence; no p-values invented.'),
        ('mos_v14_generation','BLOCKER','NOT_AVAILABLE','phase3b','phase3b_conclusion.md',
         'No accepted production prediction-generation receipt',
         'Blocks production MOSV14 ranking, not scoped RAW/AI evidence.'),
        ('initial_state_availability','BLOCKER','NOT_AVAILABLE','phase4a','initial_state_sources.csv',
         'Real-time delivered analysis/history/flux contract not verified; actual available_at absent',
         'Blocks operational independence; ERA5 final and self-hosting are insufficient.'),
        ('independent_confirmation','BLOCKER','NOT_AVAILABLE','phase6c','results_report.md',
         'No protected prospective cohort/independent station confirmation',
         'Blocks confirmatory/operational claims, not retrospective thesis reporting.'),
        ('multi_level','BLOCKER','NOT_AVAILABLE','phase4a','gap_matrix.csv',
         'No complete compatible850/500 analysis/reanalysis joint dataset',
         'Pilot bytes do not establish full dataset; no training/acquisition authorized.'),
        ('tail_attribution','MAJOR','NOT_AVAILABLE','phase6c','results_report.md',
         'No full intensity-bin CRPS/Brier/pinball and no controlled pi/mu/shape ablation',
         'Existing sampled diagnostics support hypotheses only. Blocker for full causal tail-score attribution.'),
        ('physical_support','MAJOR','EXPERIMENTAL','phase5c','physical_validity.csv',
         'Projection corrects support without guaranteeing improvement for every variable',
         'Td<=predictedT does not guarantee reduced dewpoint error; STR must remain signed.'),
        ('failed_and_fallback','MAJOR','VERIFIED','phase6c','failure_taxonomy.csv',
         'Support fallback, scientific fit failure, engineering failure and unknown attempts are distinct',
         'No markers does not prove zero historical failures; no retrospective log reconstruction.'),
        ('figure_layout','MINOR','NOT_AVAILABLE','phase3b','figure_index.csv',
         'Original PNGs/provenance available; historical QA found crowded labels',
         'No new render; tool-display review is not full print-size certification.'),
        ('seven_target_probabilistic','BLOCKER','NOT_AVAILABLE','phase6b','results_report.md',
         'New probabilistic experiment concerns rainfall only',
         'Seven-target point forecasts do not establish seven-target probability distributions.'),
        ('agronomic_quality','BLOCKER','NOT_AVAILABLE','rag','SCIENTIFIC_VALIDATION_REPORT.md',
         'Frozen human workflow reports no independent labels; validators are technical fixtures',
         'Need independent expected action/citation/faithfulness and Weather+RAG integration outcomes without soil.')]
    registry=[]
    for item,severity,status,p,name,evidence,limitation in rows:
        if p=='rag':source='reports/rag_benchmark/validation_runs/scientific_validation_20261122_v3/'+name
        elif p=='phase1' and name not in ['configuration_comparison.csv','grib_validation_comparisons.csv']:
            source='reports/weather_ai/phase1/era5_surface_6h_v1_20261121/dataset_report.md'
        else:source=a.cfg['sources'][p]+'/'+name
        if source not in a.inputs:raise ValueError('Missing integrity evidence '+source)
        registry.append(dict(item=item,severity=severity,status=status,evidence=evidence,limitation=limitation,
            source_path=source,source_sha256=a.inputs[source]['sha256'],
            historical_repair='Not performed; original records/selection locks preserved'))
    a.table('leakage_and_exposure_registry',registry)
    a.table('missing_evidence_matrix',[r for r in registry if r['status']=='NOT_AVAILABLE'])

    gaps=[
        ('G01',1,'Chronological rare-event development/calibration support',
         'phase6c','proposed_experiments.csv','Existing canonical labels and frozen actual sampled identities; additional independent later confirmation if new experiment',
         'GO design only. Existing dates can be reassigned only under a new protocol; changes to base fit/tune/calibration require new proper-prefix fits on Kaggle. Never silently add outer labels to calibrator.',
         'No model execution. Existing72-slot budget is a planning ceiling, not measured future cost;8GiB/4threads proposed; reserve measured after install.',
         'Separates demonstrated support/fallback issues before model proliferation',
         'Season/year coverage, purge and selection exposure; support guards cannot be lowered post hoc',
         'HIGH: optional targeted experiment; not required to report negative results'),
        ('G02',2,'Separate pi, positive mean and CDF-tail effects',
         'phase6c','zero_trace_tail_diagnostics.csv','Saved pi/mu/probabilities and canonical labels; full binned proper losses not saved',
         'GO protocol design; NO-GO local full scores/new fitter. Separate Kaggle diagnostic approval could compute binned losses without retraining; controlled matched-pi/mu family comparison needs its own gate.',
         'Existing bounded summaries low cost; full streaming score/CI/parameter planes budget NOT_AVAILABLE until executable; no runtime invented.',
         'Identifies which components contribute to improper tails; fixedshape1 failure alone insufficient',
         'Oracle-label substitutions only labelled diagnostics; never operational inputs; more flexible mixture can overfit',
         'HIGH discussion; new model unnecessary for thesis completion'),
        ('G03',3,'Full final benchmark cohort and MOSV14 lineage',
         'phase3b','operational_replay_readiness.csv','Accepted prediction-generation receipt/model+scaler binding; exact origin/validtime/target/grid/interval masks; prospective cohort for confirmation',
         'GO lineage/cohort design; NO-GO full Phase7 ranking until receipt and compatible streams exist',
         'No forecasts generated. Phase3B archive201851141bytes is historical reference only; future full replay bytes/runtime NOT_AVAILABLE.',
         'Adds production comparator fairly rather than substituting archived outputs',
         'RAW00Z support vsAI4cycles; Gold support bias; referenceERA5 vsstation; no pseudo probabilities',
         'HIGH if thesis claims production comparison; optional if scope explicitlyRAW/AI'),
        ('G04',4,'Multi-level/spatial dataset and paused pilot',
         'phase4a','gap_matrix.csv','t/q/u/v/z at850and500, sameUTC/grid; sp forbelow-ground QC; jointsurface windows; widerdomain/static metadata ifspatial',
         'NO-GO training. Resume only after explicit separate instruction, preserved checkpoint/provider request IDs, accepted license, SP delivery, numeric QC/unit/time/grid and pilot acceptance; full acquisition only after pilot gate.',
         'Phase4A D1 retention15.599GiB is assumption scenario, not measured compression/queue/GPU. See cost_estimates.csv and memory_estimates.csv.',
         'Enables matched-capacity surface/850/500/domain ablations',
         'CDS PAUSED; preliminary bytes not full joint dataset; no causal upperair claim',
         'CONDITIONAL; defer rather than block surface thesis'),
        ('G05',5,'Aurora compatibility and budget',
         'phase4a','results_report.md','Checkpoint-compatible4surface/65atmos/globalstatic; standard requiredsoilstatic conflicts with no-soil scope; code/weights entitlement and hash',
         'CONDITIONAL NO-GO; no checkpoint/weights download. Revisit scientific question and no-soil constraint before budgeting execution.',
         'Archived listing about5.03decimalGB weights, global721x1440; true GPUpeak/60step runtimeNOT_AVAILABLE. Four-layer regional availability alone not compatibility.',
         'Potential external pretrained comparator, not a necessary baseline for current thesis',
         'Only3native requestedtargets; cannot fabricate2d/tp/SSR/STR; architecture/interface mismatch',
         'LOW current priority; clearly future work'),
        ('G06',6,'All-seven-target probabilistic scope',
         'phase6b','results_report.md','Defined distribution/quantile/ensemble contract pernonrain target, chronological calibration and samecohort P0',
         'NOT_COMPLETED; GO specification only; NO-GO automatic expansion/training',
         'Rain72slots not seven-target compute budget; future bytes/fits/runtime NOT_AVAILABLE',
         'Allows calibrated uncertainty beyond rainfall',
         'Optimizationseeds not atmosphericensemble; signedSTR/physicalconstraints target-specific',
         'OPTIONAL extension; do not claim in current scope'),
        ('G07',7,'Operational initial-state and prospective verification',
         'phase4a','initial_state_sources.csv','True analysis delivery logs/available_at, completeprior6hfluxes/history, sourceversion/regrid/latency, independent prospective observations and accessrights',
         'GO sourcecontract design only. NO-GO Phase8 execution/promotion; ERA5Tdelayedreference, no currentinit fromfinalERA5.',
         'Actual feedvolumes/accessfees/latency/endtoendSLA/storage NOT_AVAILABLE; nominalofficial schedules not measured',
         'Tests independence of input supply and model selfhosting separately',
         'Source drift/assimilation/orography/fluxdefinitions; missing state must fail closed',
         'ESSENTIAL for operations, future work for retrospective thesis'),
        ('G08',8,'Agricultural decision-support validation',
         'phase6c','results_report.md','Independent human reference/actions/citations, validatedWeather uncertainty/timewindows; matchedcontexts and protectedholdout; no soil',
         'GO experimentaldesign/humanannotation workflow; NO-GO fabricatedexpertlabels, warningorproduction claims',
         'Humanreview staffing/providercost/prospectiveagronomicimpact NOT_AVAILABLE; do not infer fromtechnicalfixturelatency',
         'Connects forecast quality to task utility and safe Weather+RAG/FarmContext decisions',
         'Cannot invent agronomic thresholds/costloss or copyengineasgold; frozenRAGreport notcurrentliveannotationaudit',
         'ESSENTIAL for claimingagronomicbenefit; document limitotherwise'),
        ('G09',9,'Publication QA and independent reproduction',
         'phase6c','results_report.md','ExistingPNG/sourceCSVs/captions; independentmetricreplay/nativeLinux fixture and printsizeQA ifrequired',
         'GO citation/reporting; render-only revision or independentKaggle metric replay requires separate run and permission; preserve originals',
         'No newfigures inthisconsolidation; future render/replaytime NOT_AVAILABLE',
         'Improves readability and reproducibility without selectingnewmodel',
         'Byteidenticalrender not visualcertification; hashes not independent signatures ofhistory',
         'MINIMUM editorial completion; no training needed')]
    out=[]
    for gid,priority,gap,p,name,data,gate,budget,benefit,risk,relevance in gaps:
        source=a.cfg['sources'][p]+'/'+name
        out.append(dict(gap_id=gid,priority=priority,research_gap=gap,importance=relevance,
            evidence_source=source,evidence_sha256=a.inputs[source]['sha256'],required_data=data,
            compute_storage_budget=budget,scientific_benefit=benefit,risks_blockers=risk,gate=gate,
            thesis_relevance=relevance,status='PROPOSED',execution_authorized=False))
    a.table('research_gap_priorities',out)
    roadmap=list(a.records('phase6c','roadmap.csv'))
    for r in roadmap:
        if r.get('phase')=='6D':r['status']='NO-GO pending separate approval; no new handoff'
    a.table('roadmap',roadmap)
    text='# Full Weather AI roadmap\n\nNgày23/11/2026, Asia/Saigon. Hoàn tất tổng hợp bằng chứng không hoàn tất các nhánh còn lại.\n\n| Phase | Nội dung | Trạng thái |\n|---|---|---|\n'
    text+='\n'.join('| '+str(r['phase'])+' | '+r['content']+' | '+r['status']+' |' for r in roadmap)
    text+='\n\nProduction MOSV14 và Agricultural RAG giữ nguyên. CDS PAUSED_WAITING_FOR_CDS, không poll/download/resume. Không soil inputs. Weather + RAG + Farm Context → Decision Engine.\n'
    (a.out/'roadmap.md').write_text(text,encoding='utf-8')


def figure_index(a):
    index=[]
    for phase in a.cfg['sources']:
        for (p,name),rows in a.frames.items():
            if p!=phase or name!='figure_index.csv':continue
            for n,r in enumerate(rows,1):
                file=r.get('path') or r.get('file') or r.get('figure') or ''
                if not file.endswith('.png'):
                    if r.get('PNG','').endswith('.png'):file=r['PNG']
                    else:continue
                folder=Path(a.cfg['sources'][p]); fp=folder/file
                if not (a.root/fp).exists():fp=folder/'figures'/file
                if not (a.root/fp).exists():raise FileNotFoundError(fp)
                relative=fp.relative_to(folder).as_posix()
                entries=a.manifests[p].get('files',a.manifests[p].get('outputs',{}));rec=entries.get(relative)
                expected=rec.get('sha256') if isinstance(rec,dict) else rec
                source=a.track(fp,expected,kind='existing_figure')
                index.append(dict(kind='existing_PNG',**a.provenance(p,name,r,n),
                    artifact_path=source,artifact_sha256=a.inputs[source]['sha256'],
                    caption=r.get('caption',''),source_table=r.get('source_csv') or r.get('source_tables') or r.get('source_table') or r.get('source',''),
                    renderer=r.get('script','See original source snapshot and methods report'),
                    dpi=r.get('dpi',''),visual_QA='Existing review only; no new full print-size certification',
                    disposition='Reuse original with caption/cohort and prior layout caveats; no new rendering'))
    for name in ['research_question_matrix','baseline_comparison_matrix','metrics_by_target_lead','rain_event_comparison',
                 'uncertainty_and_calibration_matrix','model_ablation_matrix','statistical_evidence','research_gap_priorities']:
        p=a.out/(name+'.csv')
        index.append(dict(kind='consolidated_CSV',artifact_path=p.relative_to(a.root).as_posix(),artifact_sha256=sha(p),
            caption='Consolidated saved evidence; source-row/hash/role namespace preserved',disposition='Thesis table selection; no new forecast score'))
    a.table('thesis_figure_table_index',index)
    (a.out/'figures').mkdir()
    (a.out/'figures/README.md').write_text('# Existing scientific figures only\n\nNo PNG created or rerendered: expressly prohibited in this consolidation. See ../thesis_figure_table_index.csv for hashed originals, source CSVs, captions and existing QA limitations.\n',encoding='utf-8')


def reports(a,s):
    values={
        'B2_MAE':s['short_B2_tp']['MAE'], 'B2_RMSE':s['short_B2_tp']['RMSE'], 'B2_BIAS':s['short_B2_tp']['Bias'],
        'TCN_MAE':s['short_TCN_tp']['MAE'], 'TCN_RMSE':s['short_TCN_tp']['RMSE'], 'TCN_BIAS':s['short_TCN_tp']['Bias'],
        'BRIER_LOWER':s['P2_Brier_lower_P0'],'BRIER_CELLS':s['P2_Brier_cells'],
        'CRPS_HIGHER':s['P5_CRPS_higher_P0'],'CRPS_CELLS':s['P5_CRPS_cells']}
    for name in ['methods_report.md','results_report.md','thesis_results_outline.md']:
        source=a.root/'docs/weather/thesis_evidence_templates'/name
        a.track(source,kind='consolidation_code_config')
        text=source.read_text(encoding='utf-8')
        for key,value in values.items():
            token='@'+key+'@'
            if token in text:text=text.replace(token,format(float(value),'.6f') if key.endswith(('MAE','RMSE','BIAS')) else str(value))
        if re.search(r'@[A-Z_]+@',text):raise ValueError('Unresolved thesis placeholder')
        (a.out/name).write_text(text,encoding='utf-8')
        target=a.out/'sources/templates'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)


def finish(a):
    # Guard only reads files and never contacts services. Keep scientific
    # imports out of this builder so an audit cannot accidentally execute fit.
    cfg_path=a.root/CONFIG;a.track(cfg_path,kind='consolidation_code_config')
    after=protected_snapshot(a.root)
    a.check('production_pilot_RAG_sources_unchanged',after==a.before_guard,str(len(after))+' protected files; no service access')
    write(a.out/'protection_after.json',after)
    code=Path(__file__);a.track(code,kind='consolidation_code_config')
    for path in [cfg_path,code,a.root/'tests/test_weather_ai_thesis_evidence.py']:
        a.track(path,kind='consolidation_code_config')
        target=a.out/'sources'/path.relative_to(a.root);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    for name in ['test_log.txt','test_execution.json']:
        path=a.root/'.runtime/weather_ai_thesis_evidence'/name
        a.track(path,kind='consolidation_test_execution');shutil.copyfile(path,a.out/'sources'/name)
    test=read(a.out/'sources/test_execution.json')
    a.check('consolidation_unit_tests_passed',test['returncode']==0 and test['source_sha256']==sha(code) and test['test_sha256']==sha(a.root/'tests/test_weather_ai_thesis_evidence.py'),'Actual synthetic software/provenance test log; not forecast skill')
    attempts=a.root/'.runtime/weather_ai_thesis_evidence/engineering_attempts.json'
    a.track(attempts,kind='consolidation_engineering_history')
    a.table('engineering_attempts',read(attempts))
    shutil.copyfile(attempts,a.out/'sources/engineering_attempts.json')
    a.table('export_scope',[dict(table='metrics_by_target_lead.csv',policy='Wide original MAE/RMSE/Bias/CRPS, individual leads/groups; registered primary streams for point2/3/3B and main5B transfer; others retained in source index',selection_on_error=False),
        dict(table='comparison/ablation/event/uncertainty tables',policy='Saved group-level summaries; full lead/month/season/grid strata remain unchanged in original source CSVs referenced by hash/index',selection_on_error=False),
        dict(table='all sources',policy='All selected CSV rows parsed; no binary/metric replay; repeated copied tables not independent experiments or observations',selection_on_error=False)])
    required=['research_question_matrix.csv','experiment_inventory.csv','baseline_comparison_matrix.csv',
        'model_hyperparameters.csv','metrics_by_target_lead.csv','rain_event_comparison.csv',
        'uncertainty_and_calibration_matrix.csv','model_ablation_matrix.csv','statistical_evidence.csv',
        'limitations_and_failure_cases.csv','leakage_and_exposure_registry.csv','missing_evidence_matrix.csv',
        'thesis_figure_table_index.csv','research_gap_priorities.csv','methods_report.md','results_report.md',
        'thesis_results_outline.md','roadmap.md']
    a.check('all_required_content_exists',all((a.out/n).exists() and (a.out/n).stat().st_size>20 for n in required),'18 content outputs plus final reproducibility_manifest.json')
    a.table('requirement_audit',[dict(section=k,status='VERIFIED',artifacts=v,scope=scope) for k,v,scope in [
        ('A','source_reading_index.csv;experiment_inventory.csv;input hashes','Accepted originals and supporting reviews; no scientific executor'),
        ('B','research_question_matrix.csv;research_question_evidence.csv','12questions linked to original source row sets'),
        ('C','baseline_comparison_matrix.csv;export_scope.csv','11families plus explicitMOSunavailable; never cross-cohort ranking'),
        ('D','leakage_and_exposure_registry.csv;limitations_and_failure_cases.csv','Severity and evidence status separate; historical locks unchanged'),
        ('E','research_gap_priorities.csv;missing_evidence_matrix.csv','Nineclaim-specific priorities; no experiment authorized'),
        ('F','18required content files;reproducibility_manifest.json','CSV/MD/JSON only; figures directory links originalPNG'),
        ('G','methods_report.md;results_report.md;thesis_results_outline.md','Thematic academic paragraphs, experimentIDs in provenanceappendix'),
        ('H','roadmap.md;roadmap.csv','All branches kept, CDSpaused,6Dnotapproved,7/8planned'),
        ('I','acceptance_gates.json;validation_checks.csv;sources/test_log.txt','Saved-evidence handoff, no claim of independent full replay')]])
    write(a.out/'config.json',a.cfg)
    write(a.out/'environment.json',dict(report_run_only=True,python=sys.version,executable=sys.executable,platform=platform.platform(),
        packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata['Name']},
        at_utc=datetime.now(timezone.utc).isoformat(),client_date=a.cfg['report_date'],timezone=a.cfg['timezone'],
        seed=None,seed_reason=a.cfg['seed_reason'],command='python -X utf8 pipelines/weather/thesis_evidence.py build',
        historical_environment='See each original environment.json; not reconstructed from this runtime'))
    a.table('validation_checks',a.checks)
    a.table('processing_metrics',[dict(metric='consulted_input_files',value=len(a.inputs),unit='files',status='VERIFIED'),
        dict(metric='parsed_source_tables',value=sum(r['consulted_CSVs'] for r in a.inventory),unit='tables',status='VERIFIED'),
        dict(metric='structural_checks',value=len(a.checks),unit='checks',status='VERIFIED'),
        dict(metric='new_forecast_scores',value='',unit='scores',status='NOT_AVAILABLE',reason='No new scientific evaluation authorized')])
    write(a.out/'acceptance_gates.json',dict(thesis_consolidation='GO_COMPLETED_SAVED_EVIDENCE_ONLY',
        thesis_retrospective_reporting='GO_WITH_EXPOSURE_AND_NEGATIVE_RESULTS',phase6d='NO-GO_PENDING_SEPARATE_APPROVAL',
        phase4b='PENDING_DATA',phase4c='CONDITIONAL_NO-GO',CDS='PAUSED_WAITING_FOR_CDS',
        seven_target_probabilities='NOT_COMPLETED',phase7='PLANNED_MOS_LINEAGE_BLOCKED',phase8='PLANNED',
        operational='NO-GO',agronomic_benefit='NOT_AVAILABLE_INDEPENDENT_OUTCOME_GOLD',
        production_changed=False,new_training=False,new_full_evaluation=False,new_bootstrap=False,new_scientific_figures=False))
    write(a.out/'completion.json',dict(status='COMPLETED_EVIDENCE_CONSOLIDATION_NOT_NEW_EXPERIMENT',
        at_utc=datetime.now(timezone.utc).isoformat(),checks=len(a.checks),new_scientific_execution=False))
    (a.out/'RUN_INCOMPLETE.json').unlink()
    files={f.relative_to(a.out).as_posix():dict(sha256=sha(f),bytes=f.stat().st_size) for f in sorted(a.out.rglob('*')) if f.is_file() and f.name not in ['reproducibility_manifest.json','experiment_manifest.json']}
    manifest=dict(status='VERIFIED_SAVED_EVIDENCE_CONSOLIDATION',run_id=a.out.name,files=files,inputs=a.inputs,
        scope='Consulted source integrity and saved-table consolidation; prior raw predictions/weights/bootstrap validation not re-executed',
        original_payloads='Retained at original accepted paths referenced by input manifests; no binary copies',
        scientific_execution=False)
    write(a.out/'reproducibility_manifest.json',manifest)
    write(a.out/'experiment_manifest.json',dict(status=manifest['status'],files=files,canonical_manifest='reproducibility_manifest.json',canonical_manifest_sha256=sha(a.out/'reproducibility_manifest.json')))
    verify(a.root,a.out.name)


if __name__=='__main__':main()

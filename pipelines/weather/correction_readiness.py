"""Phase5A: read-only forecast lineage/support audit, never correction training.

build writes a new immutable research report; verify checks sources and outputs.
render-audit is Kaggle-only and renders availability counts, never forecast skill.
No inference, residual fitting, forecast metric recomputation, network or pickle.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path('configs/weather_ai_phase5a.json')
DATASET = Path('data/weather/research/era5_state/era5_surface_6h_v1_20261121')
EXPERIMENTS = {
    'phase2': 'phase2_kaggle_v2_20261122',
    'phase2b': 'phase2b_kaggle_v1_20261122',
    'phase2c': 'phase2c_kaggle_v1_20261122',
    'phase3': 'phase3_kaggle_v1_20261122',
    'phase3b': 'phase3b_kaggle_v1_20261122',
}
CHANNELS = ['2t', '2d', '10u', '10v', 'tp', 'ssr', 'str']
UNITS = ['K', 'K', 'm s-1', 'm s-1', 'mm/6h', 'J m-2/6h', 'J m-2/6h']
SPLITS = ['train_diagnostic', 'validation', 'test']
PILOT = Path('data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + '\n', encoding='utf-8')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(4 * 1024**2), b''):
            h.update(chunk)
    return h.hexdigest()


def hour(value):
    return int(pd.Timestamp(value, tz='UTC').value // 3_600_000_000_000)


def utc(value):
    return pd.Timestamp(int(value) * 3600, unit='s', tz='UTC').isoformat()


def classification(phase, split):
    """Conservative learned-model lineage; deterministic baselines marked separately."""
    if split == 'train_diagnostic':
        return ('IN_FIT_PERIOD_NOT_OOF', 'NOT_AVAILABLE',
                'TCN uses all train origins; LightGBM samples train cases. No held-out fold receipt; unsampled rows do not establish OOF.')
    if split == 'validation':
        return ('WEIGHT_FIT_OUT_OF_SAMPLE_SELECTION_EXPOSED', 'NOT_AVAILABLE',
                'Base head/history/architecture/early stopping used full validation; Phase2B/2C additionally calibrate/select here. A later split cannot undo upstream exposure.')
    if split == 'test':
        return ('HISTORICAL_TEST_ALREADY_REVIEWED', 'NOT_AVAILABLE',
                'Exploratory scoring only; never residual fitting, normalization, tuning or winner selection.')
    raise ValueError('Unknown split')


def role_eligible(is_oof, selection_exposed, is_test, label_end, next_label_start):
    return bool(is_oof and not selection_exposed and not is_test and label_end < next_label_start)


def raw_schema_status(columns):
    keys = {'run_time_utc','valid_time_utc','lead_time_hours','latitude','longitude','target','era5_value'}
    if not keys.issubset(columns):
        return 'NOT_AVAILABLE', 'Missing exact key/reference columns: '+','.join(sorted(keys-set(columns)))
    if 'source_deaccumulated_raw_value' not in columns:
        return 'NOT_AVAILABLE', 'No source_deaccumulated_raw_value; tigge_value is not an interchangeable native RAW source'
    return 'VERIFIED', 'Schema supports RAW adapter; payload train alignment/deduplication/reference checks still NOT_AVAILABLE'


def task_contract(phase, namespace, model, shape, contract):
    if shape == (7,18):
        return 'seven_target_point', ','.join(CHANNELS), ','.join(UNITS)
    if shape == (18,):
        if phase == 'phase2b' and model in ['S2','S3']:
            return 'SSR_point', 'ssr', contract['ssr_unit']
        if phase == 'phase2b' and model in ['R2','R2_conditional_amount']:
            return 'rain_point_or_conditional_mean', 'tp', contract['rain_amount_unit']
        raise ValueError('Scalar output has no verified task metadata: '+model)
    if shape == (18,4):
        if namespace == 'decisions':
            return 'four_event_decisions', 'tp events .1/1/5/10mm6h', 'bool'
        if phase == 'phase2b' and model in ['R3_quantile','R3_raw_quantile']:
            if contract['quantile_levels'] != [.1,.5,.9,.95]:
                raise ValueError('Quantile axis changed')
            return 'four_unconditional_quantiles', 'tp', contract['rain_amount_unit']
        return 'four_event_probabilities', 'tp events .1/1/5/10mm6h', '1'
    raise ValueError('Undocumented output axes')


def require_disjoint_labels(left, right, horizon=360):
    left, right = np.asarray(left), np.asarray(right)
    if not len(left) or not len(right):
        raise ValueError('Empty temporal role')
    if int(left.max()) + horizon >= int(right.min()) + 6:
        raise ValueError('Labels overlap or touch across roles')


def proposed_folds(origins, years):
    """Only index arithmetic. No data fit; inner/outer label intervals disjoint."""
    origins = np.asarray(origins, dtype=np.int64)
    rows, assignments = [], []
    for year in years:
        inner_fit = origins[origins < hour(f'{year-1}-07-01')]
        inner_tune = origins[(origins >= hour(f'{year-1}-07-16')) & (origins < hour(f'{year}-01-01'))]
        outer_refit = origins[origins < hour(f'{year}-01-01')]
        outer_predict = origins[(origins >= hour(f'{year}-01-16')) & (origins < hour(f'{year+1}-01-01'))]
        require_disjoint_labels(inner_fit, inner_tune)
        require_disjoint_labels(inner_tune, outer_predict)
        require_disjoint_labels(outer_refit, outer_predict)
        for role, values in [('inner_fit', inner_fit), ('inner_tune', inner_tune), ('outer_refit', outer_refit), ('outer_predict', outer_predict)]:
            rows.append(dict(fold=f'OOF_{year}', role=role, origins=len(values), first_origin=utc(values.min()),
                             last_origin=utc(values.max()), last_label=utc(values.max()+360),
                             status='VERIFIED', meaning='Measured eligible canonical indices for PROPOSED jobs; no OOF predictions generated'))
            assignments.extend(dict(fold=f'OOF_{year}', role=role, origin_hour=int(v), origin_utc=utc(v)) for v in values)
    return rows, assignments


def post_test_support(times, good, last_test_origin, L=28, H=60):
    rows = []
    for i in range(L-1, len(times)-H):
        if times[i] < hour('2026-07-01'):
            continue
        sl = slice(i-L+1, i+H+1)
        if good[sl].all() and np.all(np.diff(times[sl]) == 6):
            rows.append(dict(origin_hour=int(times[i]), origin_utc=utc(times[i]),
                             target_end=utc(times[i+H]),
                             labels_disjoint_from_old_test=bool(times[i]+6 > last_test_origin+H*6),
                             status='VERIFIED', reason='Canonical eligibility only, not indexed in frozen cohorts; not certified blind/prospective'))
    return rows


def safe_output(root, run_id):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', run_id):
        raise ValueError('Unsafe run ID')
    return root / 'reports/weather_ai/phase5a' / run_id


def protective_snapshot(root):
    from pipelines.weather.era5_state_dataset import protection_guard
    return dict(production=protection_guard(root), pilot={p.relative_to(root).as_posix(): sha(p)
                for p in sorted((root/PILOT).rglob('*')) if p.is_file()})


def markdown(frame):
    rows = [['NOT_AVAILABLE' if pd.isna(v) else str(v) for v in r] for r in frame.itertuples(index=False, name=None)]
    return '\n'.join(['| '+' | '.join(frame.columns)+' |', '| '+' | '.join(['---']*len(frame.columns))+' |'] + ['| '+' | '.join(r)+' |' for r in rows])


def audit(root, config, out):
    inputs, checks, file_inventory, arrays, origin_rows = {}, [], [], [], []
    start_guard = protective_snapshot(root)
    write(out/'sources/protection_before.json', start_guard)

    def track(path, expected=None, role='source'):
        path = Path(path)
        p = root/path
        actual = sha(p)
        if expected and actual != expected:
            raise ValueError('Checksum mismatch: '+str(path))
        inputs[path.as_posix()] = dict(bytes=p.stat().st_size, sha256=actual, role=role)
        return actual

    # Explicit current-context snapshots; never read .env or execute downloaded code.
    docs = [Path('AGENTS.md'), Path('README.md'), Path('docs/weather/WEATHER_AI_RESEARCH_REPORTING.md'),
            Path('reports/weather_ai/research_plan.md'), Path('reports/weather_ai/data_readiness_audit.md'),
            Path('reports/weather_ai/model_feasibility.md'),
            Path('reports/weather_ai/phase1/era5_surface_6h_v1_20261121/dataset_report.md'),
            Path('reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/results_interpretation.md'),
            Path('reports/weather_ai/phase3_reviews/phase3_kaggle_v1_20261122/results_interpretation.md'),
            Path('reports/weather_ai/phase4a/phase4a_readiness_v4_20261122/phase4b_protocol.md')]
    for rel in docs + [CONFIG, Path('pipelines/weather/correction_readiness.py'), Path('tests/test_weather_ai_phase5a.py')]:
        track(rel, role='context/code/config snapshot')
        p = out/'sources/snapshot'/rel
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root/rel, p)
    for rel in [Path('reports/weather_ai/data_inventory.csv'), Path('reports/weather_ai/variable_coverage.csv')]:
        track(rel, role='Phase0 metadata inventory')
        pd.read_csv(root/rel)

    track(DATASET/'manifest.json')
    dm = read(root/DATASET/'manifest.json')
    for name, item in dm['files'].items():
        track(DATASET/name, item['sha256'], 'canonical dataset payload')
    schema = read(root/DATASET/'schema.json')
    if schema['channels'] != CHANNELS or schema['units'] != UNITS or schema['shape'][1:] != [7,6,3]:
        raise ValueError('Canonical channel/unit/grid shape contract changed')
    write(out/'sources/dataset_schema.json', schema)
    times = np.load(root/DATASET/'valid_hour.npy', allow_pickle=False)
    qc = np.load(root/DATASET/'qc.npy', allow_pickle=False)
    good = (qc == 0).reshape(len(times), -1).all(axis=1)
    states = np.load(root/DATASET/'states.npy', mmap_mode='r', allow_pickle=False)
    win = pd.read_parquet(root/DATASET/'windows.parquet')
    common = win[(win.L == 28) & (win.H == 60)].copy()
    if common.duplicated(['split','origin_hour']).any():
        raise ValueError('Duplicate canonical origin')
    canonical = {s: common[common.split==s].origin_hour.to_numpy(dtype=np.int64) for s in ['train','validation','test']}
    for split in ['train','validation','test']:
        rows = common[common.split==split]
        for row in rows.itertuples(index=False):
            i = int(row.origin_index)
            if i < 27 or i+60 >= len(times):
                raise ValueError('Canonical window exceeds timeline')
            if row.origin_hour != times[i] or row.target_end_hour != times[i+60]:
                raise ValueError('Canonical window timestamp differs')
            if row.x_start_index != i-27 or row.y_start_index != i+1 or row.y_end_index != i+60:
                raise ValueError('Canonical X/Y index contract differs')
            if not good[i-27:i+61].all() or not np.all(np.diff(times[i-27:i+61])==6):
                raise ValueError('Canonical window crosses QC gap')
        checks.append(dict(check='all_canonical_windows_identity_QC_continuity',experiment=split,result='PASS',checked=len(rows),status='VERIFIED'))
    require_disjoint_labels(canonical['train'], canonical['validation'])
    require_disjoint_labels(canonical['validation'], canonical['test'])
    baseline_origins = {}
    verified_references = set()
    reference_hashes = {}
    for phase, expid in EXPERIMENTS.items():
        rel = Path('reports/weather_ai')/phase/expid
        track(rel/'experiment_manifest.json')
        track(rel/'import_receipt.json')
        receipt = read(root/rel/'import_receipt.json')
        if receipt['status'] != 'RESULTS_IMPORTED_AND_VERIFIED':
            raise ValueError('Unaccepted experiment: '+expid)
        manifest = read(root/rel/'experiment_manifest.json')
        for name, item in manifest['files'].items():
            fp = rel/name
            digest = track(fp, item['sha256'], 'sealed original '+expid)
            if (root/fp).stat().st_size != item['bytes']:
                raise ValueError('Byte count mismatch: '+name)
            file_inventory.append(dict(experiment=expid, path=fp.as_posix(), bytes=item['bytes'], sha256=digest, status='VERIFIED'))
        if phase == 'phase3b':
            # RAW is a separate baseline; formal MOS V14 lineage remains blocked.
            checks.append(dict(check='all_original_hashes_and_import_receipt',experiment=expid,result='PASS',checked=len(manifest['files']),status='VERIFIED'))
            continue
        contract = read(root/rel/'models/inference_contract.json')
        if contract['channels'] != CHANNELS or contract['units'] != UNITS:
            raise ValueError('Frozen inference unit/channel metadata differs')
        if contract['latitude'] != schema['latitude'] or contract['longitude'] != schema['longitude']:
            raise ValueError('Frozen inference exact grid metadata differs')
        for name in ['models/inference_contract.json','models/model_registry.json','selection_lock.json','validation_roles.json']:
            if name in manifest['files']:
                metadata = read(root/rel/name)
                dst = out/'sources/frozen_metadata'/phase/name
                dst.parent.mkdir(parents=True,exist_ok=True)
                write(dst,metadata)
        for split in SPLITS:
            orel = rel/f'predictions/origins_{split}.parquet'
            od = pd.read_parquet(root/orel)
            oh = od.origin_hour.to_numpy(dtype=np.int64)
            ix = pd.Index(times).get_indexer(oh)
            if len(np.unique(oh)) != len(oh) or np.any(ix < 0) or np.any(np.diff(oh) <= 0):
                raise ValueError('Bad origin identity: '+str(orel))
            if not np.array_equal(pd.to_datetime(od.origin_utc, utc=True).astype('int64').to_numpy()//3_600_000_000_000, oh):
                raise ValueError('Origin timestamp mismatch')
            if split in baseline_origins and not np.array_equal(baseline_origins[split], oh):
                raise ValueError('Experiments have different origin ordering')
            baseline_origins[split] = oh
            reference_candidates = [name for name in manifest['files'] if name.endswith(f'/reference_{split}.npy')]
            if not reference_candidates:
                raise ValueError('No reference lineage in sealed experiment')
            for name in reference_candidates:
                digest = manifest['files'][name]['sha256']
                if split in reference_hashes and digest != reference_hashes[split]:
                    raise ValueError('Cross-experiment reference bytes differ')
                reference_hashes[split] = digest
            if split != 'train_diagnostic' and not np.array_equal(oh, canonical[split]):
                raise ValueError('Frozen origins differ from canonical')
            if split == 'train_diagnostic' and not np.isin(oh, canonical['train']).all():
                raise ValueError('Diagnostic origin outside training period')
            for origin_index in ix:
                seg = slice(origin_index-27,origin_index+61)
                if origin_index < 27 or origin_index+60 >= len(times) or not good[seg].all() or not np.all(np.diff(times[seg]) == 6):
                    raise ValueError('Canonical forecast window crosses missing state/gap')
            cls, eligible, reason = classification(phase, split)
            origin_rows.append(dict(experiment=expid, split=split, origins=len(oh), first_origin=utc(oh[0]), last_origin=utc(oh[-1]),
                last_valid_time=utc(oh[-1]+360), issue_hours_utc=','.join(map(str,sorted(set(oh%24)))),
                cohort_sha256=hashlib.sha256(oh.astype('<i8').tobytes()).hexdigest(), classification=cls,
                clean_residual_fit_status=eligible, reason=reason, status='VERIFIED'))
            for name in manifest['files']:
                # Read every saved forecast array in these payload namespaces, not directory-name assumptions about data content.
                if not name.endswith(f'__{split}.npy') or name.split('/')[0] not in ['predictions','probabilities','decisions']:
                    continue
                a = np.load(root/rel/name, mmap_mode='r', allow_pickle=False)
                if a.shape[0] != len(oh) or a.shape[1] != 60 or a.dtype.kind not in 'fbu':
                    raise ValueError('Forecast array shape/dtype invalid: '+name)
                model = Path(name).stem.rsplit('__',1)[0]
                task, targets, units = task_contract(phase,name.split('/')[0],model,a.shape[2:],contract)
                finite = sum(int(np.isfinite(a[j:j+64]).sum()) for j in range(0,len(a),64))
                if finite != a.size:
                    raise ValueError('Nonfinite sealed forecast: '+name)
                is_baseline = phase=='phase2' and model in ['B0','B0_daily','B1','B1_rain_probability']
                arrays.append(dict(experiment=expid, model_version=expid+':'+model, model=model, split=split,
                    path=(rel/name).as_posix(), shape=json.dumps(list(a.shape)), dtype=str(a.dtype), origins=len(oh),
                    finite_values=finite, total_values=int(a.size), bytes=(root/rel/name).stat().st_size,
                    sha256=inputs[(rel/name).as_posix()]['sha256'], task=task, targets=targets,units=units,
                    classification='DETERMINISTIC_OR_TRAIN_CLIMATOLOGY_BASELINE' if is_baseline else cls,
                    eligible_clean_residual_fit=False, status='VERIFIED', reason='Baseline comparator, not learned-AI residual support' if is_baseline else reason,
                    identity_contract='prediction_identity_contract.json; same split origin axis; units depend on task',
                    available_at_status='NOT_AVAILABLE; ERA5 final retrospective; origin is not delivery time'))
                del a
            # Independently reconcile frozen reference with canonical future state, without forecast losses.
            refname = f'predictions/reference_{split}.npy'
            if refname in manifest['files'] and split not in verified_references:
                ref = np.load(root/rel/refname, mmap_mode='r', allow_pickle=False)
                if ref.shape != (len(oh),60,7,18):
                    raise ValueError('Reference axes differ')
                for j in range(0,len(oh),32):
                    indices = ix[j:j+32,None]+np.arange(1,61)
                    expected = np.asarray(states[indices]).reshape(-1,60,7,18)
                    if not np.array_equal(ref[j:j+32], expected):
                        raise ValueError('Reference is not exact canonical state')
                verified_references.add(split)
                del ref
        checks.append(dict(check='all_original_hashes_and_import_receipt', experiment=expid, result='PASS', checked=len(manifest['files']), status='VERIFIED'))
    checks.append(dict(check='cross_experiment_reference_byte_identity',result='PASS',checked=len(reference_hashes),status='VERIFIED'))

    # Audit original training source bytes, record the selection/fit path as evidence.
    evidence = []
    for phase, source in [('phase2','training/weather_ai_baseline/experiment.py'),('phase3','training/weather_ai_phase3/experiment.py')]:
        p = Path('reports/weather_ai')/phase/EXPERIMENTS[phase]/'sources/code_snapshot'/source
        text = (root/p).read_text(encoding='utf-8')
        for lineno, line in enumerate(text.splitlines(),1):
            if any(token in line for token in ['early_stopping(', 'validation_MAE', "origins('train')", "origins('validation')", 'train_diagnostic', 'best_epoch', 'val_score', 'validation_case_MAE']):
                evidence.append(dict(path=p.as_posix(), sha256=inputs[p.as_posix()]['sha256'], line=lineno, text=line.strip(), status='VERIFIED'))

    fold_rows, assignments = proposed_folds(canonical['train'], config['outer_fold_years'])
    pd.DataFrame(assignments).to_parquet(out/'proposed_fold_origin_indices.parquet', index=False)
    # Count potential conditional groups without reading outcomes or fitting offsets.
    outer_hours = np.array([r['origin_hour'] for r in assignments if r['role']=='outer_predict'])
    outer_stamps = pd.to_datetime(outer_hours*3600,unit='s',utc=True)
    cond = pd.DataFrame(dict(origin=outer_hours,day=outer_stamps.strftime('%Y-%m-%d'),
                             quarter=outer_stamps.quarter,origin_hour=outer_stamps.hour))
    conditional = cond.groupby(['quarter','origin_hour']).agg(origins=('origin','nunique'),origin_days=('day','nunique')).reset_index()
    conditional['meets_origin_day_minima'] = (conditional.origins>=config['conditional_bias']['minimum_distinct_origins']) & (conditional.origin_days>=config['conditional_bias']['minimum_distinct_origin_days'])
    conditional['status'] = 'VERIFIED'
    conditional['reason'] = 'Proposed outer indices only, no forecasts/residuals generated; conditional lead/hour cells still require runtime cohort validation'
    conditional.to_csv(out/'proposed_conditional_support.csv',index=False)
    post = post_test_support(times, good, canonical['test'].max())
    val = canonical['validation']
    calibration = val[val < hour(config['validation_calibration_end'])]
    selection = val[val >= hour(config['validation_selection_start'])]
    require_disjoint_labels(calibration, selection)
    val_roles = [dict(role=role, origins=len(values), first_origin=utc(values[0]), last_origin=utc(values[-1]),
                      last_label=utc(values[-1]+360), label_overlap=False, upstream_selection_exposed=True,
                      clean_stack_validation=False, status='VERIFIED', reason='Measured temporal support; only exploratory with current frozen bases')
                 for role,values in [('calibration_candidate',calibration),('selection_candidate',selection)]]
    val_roles.append(dict(role='purged_between_candidates', origins=len(val)-len(calibration)-len(selection),
                         upstream_selection_exposed=True, clean_stack_validation=False, status='VERIFIED', reason='360h origin embargo'))
    table = lambda name, rows: pd.DataFrame(rows).to_csv(out/name, index=False)
    table('residual_data_availability.csv', arrays)
    table('source_file_inventory.csv', file_inventory)
    table('origin_coverage.csv', origin_rows)
    table('lineage_evidence.csv', evidence)
    table('oof_fold_support.csv', fold_rows)
    table('validation_role_support.csv', val_roles)
    table('post_test_support.csv', post)
    coverage = []
    for split, oh in {**canonical, 'train_diagnostic':baseline_origins['train_diagnostic']}.items():
        stamps = pd.to_datetime(oh*3600,unit='s',utc=True)
        for month, n in pd.Series(stamps.strftime('%Y-%m')).value_counts().sort_index().items():
            coverage.append(dict(split=split, origin_month=month, origins=int(n), targets=7, grid_points=18,
                full_horizon_hours=360, model='NOT_AVAILABLE', status='VERIFIED', basis='canonical eligibility; not independent cases or generated OOF'))
    table('monthly_support.csv', coverage)
    table('grid_support.csv', [dict(latitude=la,longitude=lo,train_origins=len(canonical['train']),validation_origins=len(val),test_origins=len(canonical['test']),status='VERIFIED')
                               for la in schema['latitude'] for lo in schema['longitude']])
    gold = []
    for p in sorted((root/'data/training/tigge_era5_correction').glob('year=*/month=*/training_rows.parquet')):
        pf = pq.ParquetFile(p)
        availability, reason = raw_schema_status(pf.schema_arrow.names)
        rel = p.relative_to(root)
        track(rel, role='separate RAW baseline; schema/row count only, no residual fit')
        gold.append(dict(path=rel.as_posix(),rows=pf.metadata.num_rows,columns=json.dumps(pf.schema_arrow.names),
                         status='VERIFIED',raw_schema_status=availability,reason=reason,
                         payload_eligibility='NOT_AVAILABLE; train joint key/reference/duplicate checks required on Kaggle'))
    table('raw_source_inventory.csv', gold)
    # Anchor immutable production and paused pilot to previously accepted handoff.
    guard_rel = Path('.runtime/weather_ai_kaggle/phase3b_upload_v4_20261122/payload/sources/protection_guard.json')
    track(guard_rel, role='sealed prior protection checkpoint')
    sealed = read(root/guard_rel)
    if start_guard['production'] != sealed['production']:
        raise ValueError('Production differs from accepted handoff')
    pilot_sealed = {(PILOT/p).as_posix():v['sha256'] for p,v in sealed['pilot'].items()}
    if start_guard['pilot'] != pilot_sealed:
        raise ValueError('Pilot differs from paused accepted handoff')
    pause = Path('reports/weather_ai/phase4a1/phase4a1_pilot_v1_20261122/pause_checkpoints/pause_20261122T124503Z/experiment_manifest.json')
    track(pause, role='pause checkpoint manifest')
    track(PILOT/'acquisition_state.json', role='local state only; no remote status query')
    write(out/'sources/pilot_local_state.json', read(root/PILOT/'acquisition_state.json'))
    end_guard = protective_snapshot(root)
    if start_guard != end_guard:
        raise ValueError('Protected source changed during audit')
    write(out/'sources/protection_after.json', end_guard)
    checks.extend([dict(check=n, result='PASS', checked=v, status='VERIFIED') for n,v in [
        ('canonical_reference_exact_reconciliation',len(verified_references)),('all_saved_forecast_arrays_finite_and_axes',len(arrays)),
        ('original_temporal_labels_disjoint',2),('proposed_fold_label_purges',len(config['outer_fold_years'])*3),
        ('validation_candidate_label_purge',1),('production_unchanged',len(end_guard['production'])),('paused_pilot_unchanged',len(end_guard['pilot']))]])
    table('validation_checks.csv', checks)
    processing = [dict(metric=k, value=v, unit=u, population=pop, status='VERIFIED', model='NOT_AVAILABLE') for k,v,u,pop in [
        ('sealed_original_files_verified',len(file_inventory),'files','five imported experiment manifests'),
        ('forecast_arrays_audited',len(arrays),'arrays','predictions/probabilities/decisions split payloads in Phase2/2B/2C/3'),
        ('complete_canonical_states',int(good.sum()),'states','all canonical state timestamps'),
        ('incomplete_canonical_states',int((~good).sum()),'states','all canonical state timestamps'),
        ('train_origins',len(canonical['train']),'origins','canonical L28 H60'),
        ('validation_origins',len(val),'origins','canonical L28 H60'),('historical_test_origins',len(canonical['test']),'origins','canonical L28 H60'),
        ('train_diagnostic_origins',len(baseline_origins['train_diagnostic']),'origins','shared diagnostic cohort'),
        ('eligible_clean_AI_residual_forecast_arrays',sum(r['eligible_clean_residual_fit'] for r in arrays),'arrays','audited learned-AI payloads; excludes unverified external data'),
        ('proposed_outer_prediction_origins',sum(r['origins'] for r in fold_rows if r['role']=='outer_predict'),'origins','measured train-only eligible indices, NOT generated predictions'),
        ('post_test_eligible_origins',len(post),'origins','QC/timestamps only; no existing forecast'),
        ('post_test_label_disjoint_origins',sum(r['labels_disjoint_from_old_test'] for r in post),'origins','not certified blind or prospective'),
        ('raw_source_files',len(gold),'files','Gold parquet footers; separate RAW arm only'),
        ('raw_source_files_with_deaccumulated_column',sum(r['raw_schema_status']=='VERIFIED' for r in gold),'files','schema only, no train payload eligibility claim'),
        ('raw_source_files_missing_deaccumulated_column',sum(r['raw_schema_status']=='NOT_AVAILABLE' for r in gold),'files','do not substitute processed tigge_value')]]
    table('processing_metrics.csv', processing)
    failed = []
    for p in sorted((root/'reports/weather_ai/phase5a').glob('*/failed_run.json')):
        if p.parent == out:
            continue
        rel = p.relative_to(root)
        track(rel,role='retained failed audit attempt, not scientific model fit')
        failed.append(dict(path=rel.as_posix(),sha256=sha(p),status='VERIFIED',failure=read(p)['error'],
                           scope='Audit implementation failure; not a model trial failure; incomplete report is not accepted'))
    table('audit_attempts.csv',failed)
    write(out/'sources/input_hashes.json', inputs)
    return dict(inputs=inputs, checks=checks, processing=processing, arrays=arrays, origins=origin_rows,
                folds=fold_rows, val_roles=val_roles, post=post, canonical_counts={k:len(v) for k,v in canonical.items()},
                sealed_files=len(file_inventory), forecast_bytes=sum(r['bytes'] for r in arrays),
                dataset_bytes=sum(v['bytes'] for v in dm['files'].values()))


def documentation(out, config, result):
    """Prespecified research design plus measured data-only results, no model metric fabrication."""
    counts = {r['metric']:r['value'] for r in result['processing']}
    # Count metrics retain their actual denominator/population; never infer rates or independent samples.
    processing = pd.DataFrame(result['processing'])
    processing['numerator'] = processing['value']
    processing['denominator'] = None
    processing['denominator_reason'] = 'Count, not rate; population scope is explicit, no independent-sample denominator implied'
    processing.to_csv(out/'processing_metrics.csv',index=False)
    write(out/'training_readiness.json', dict(phase5a='COMPLETED_READ_ONLY_AUDIT',
        phase5b_correction_training='NO_GO_CURRENT_SAVED_SUPPORT',
        phase5b_package_prepared=False, operational='NO_GO',
        oof_job_design='GO_DESIGN_ONLY_NOT_EXECUTED',
        reason='No verified OOF AI predictions. Existing validation is upstream selection-exposed; historical test cannot fit/select.',
        unblock=['Generate nested train-prefix OOF with new base replicas and per-fold scaler/selection receipts on Kaggle',
                 'Verify keys, references, label purges and complete generation lineage before correction fitting',
                 'Lock meta calibration/selection and frozen/prospective evaluation cohorts in a new protocol',
                 'Re-audit support and obtain a new training-readiness GO before Phase5B package/execution'], status='VERIFIED'))
    common = f"Ngày báo cáo {config['report_date']}, Asia/Saigon; experiment `{config['experiment_id']}`; dataset `{config['dataset']}`.\n\n"
    (out/'methods_report.md').write_text('# Phase 5A — phương pháp kiểm toán\n\n'+common+'''
**VERIFIED:** chỉ đọc canonical states/QC/window indices, NPY numeric arrays với
`allow_pickle=False`, Parquet và JSON/text. Kiểm SHA256/byte count toàn payload
của năm manifest đã import; không execute mã trong artifact. Kiểm toàn bộ axis,
finite count, timestamp/order/uniqueness của bốn nguồn AI, reference exact so
canonical và temporal label purge. Không tính forecast losses, residual parameters,
inference, bootstrap, training hoặc scientific PNG tại local.

`source_file_inventory.csv` khóa toàn original; `residual_data_availability.csv`
khóa từng array và model/task/split; `origin_coverage.csv` khóa origin ordering;
`prediction_identity_contract.json` giải thích key/unit/interval. Số grid/lead
không là số mẫu độc lập. Monthly/grid support là khả năng tạo dữ liệu, không skill.

Phân loại dựa trên source snapshot thực dùng, selection locks/registries và split
payload, không chỉ tên thư mục. `lineage_evidence.csv` ghi code hash/line excerpt.
TCN train diagnostic là in-fit; LightGBM lấy mẫu cases nên diagnostic có thể trộn
rows đã fit và rows chưa được sample, không có receipt held-out fold. Cả hai không
được dùng như OOF. Validation ngoài gradient-fit nhưng đã dùng early stopping/
chọn head/history/architecture; Phase2B/2C còn calibration/policy selection.

OOF absence chỉ được xác nhận trong sealed imported scopes được kiểm; không khẳng
định không tồn tại bất kỳ file OOF ngoài scope. Phần RAW train mới kiểm schema,
row count và hash; joint eligibility chưa được xác minh bằng payload tại Phase5A.

Run deterministic, seed=null. Environment của audit tách khỏi môi trường Kaggle
gốc. Input SHA, snapshot code/config/tests và command được giữ. Build mới không
ghi đè run cũ; lỗi giữ failed_run.json. Verify chỉ hash, render-audit khóa trên
Kaggle. Publication render phải dùng ID riêng, không sửa original hay manifest.
''',encoding='utf-8')
    (out/'results_report.md').write_text('# Phase 5A — kết quả thực tế và nghiệm thu\n\n'+common+
        markdown(pd.DataFrame(result['processing'])[['metric','value','unit','population']])+'''

**VERIFIED:** không có array forecast AI nào trong các imported scopes đủ receipt
để coi là clean OOF residual training. Có dữ liệu khí tượng train và saved weights
để **thiết kế** tạo OOF; chưa có OOF forecasts/labels hợp lệ đã ghép. Đây là thiếu
generation lineage/support, không phải thiếu toàn bộ ERA5 hoặc bằng chứng correction
không có khả năng khoa học. Không cộng copies/seed arrays thành số origin độc lập.

**VERIFIED:** 67/99 Gold files thiếu source_deaccumulated_raw_value; 32 có cột.
Trong train trước2024, chỉ2018-11 và2022-05 có schema cột này; không đồng nghĩa
đã đủ tất cả target/lead/grid/finite/reference payload. Không thay bằng processed
tigge_value hoặc tự download/reconstruct trong Phase5A. RQ5 cần matched temporal
development support riêng và báo giới hạn mùa; train RAW bias chưa được fit.

**VERIFIED:** 512 train diagnostics không đại diện toàn 9274 train origins. Các
validation forecasts 1404 origins ngoài weight fit nhưng selection-exposed; chia
H1/H2 có purge chỉ xử lý label overlap, không xóa upstream selection leakage.
`validation_role_support.csv` ghi counts đo thật và flag này. Một nhánh validation-
only với current frozen models chỉ được mô tả post-selection exploratory, không
đủ để cấp clean-stack training-readiness GO trong protocol này.

**VERIFIED:** `oof_fold_support.csv`/Parquet lưu actual eligible train indices của
4 fold được đề xuất, purge giữa inner fit/tune và outer prediction. Counts là số
job có thể sinh, không phải dự báo đã có. Source TCN hiện khóa full-train scaler/
cohort nên cần adapter fold/scaler mới; chạy nguyên loader cũ sẽ không prefix-safe.
Final selected heads/checkpoints dùng validation 2024 cũng không được giả làm
historical prefix-only model. Frozen models gốc giữ nguyên để so sánh; OOF replicas
phải có version mới, ghi training-length/distribution mismatch.

**VERIFIED:** canonical có phần sau test origin cutoff; `post_test_support.csv`
đếm QC-valid origins và label-disjoint subset. Old test labels kéo dài đến
2026-07-15 18Z nên phần này rất ngắn, không tự là untouched holdout, không đủ đa
mùa, không prospective. Chưa có forecasts ở đó trong frozen indexed cohorts;
không tự mở test hoặc chạy inference để vá gate.

**NOT_AVAILABLE:** correction MAE/RMSE/Bias/skill, event metrics, paired CI, runtime,
learning curves, improvement/non-improvement, inference cost và scientific figures
mới vì chưa chạy experiment. Không lấy kết quả Phase3B làm kết quả correction.
`model_comparison.csv` numeric blank, không điền zero. Historical unlogged attempts
không có count; không tự kết luận 0 failures. Failures của audit hiện tại được log
riêng, không đổi thành scientific failures của model.

**PROPOSED:** protocol M0–M4, RAW bias comparator, nested OOF, Kaggle budget và
prospective confirmation được khóa trong các tài liệu kèm theo. Không train tại
local, không full evaluate/render, không package Phase5B khi gate chưa đạt.

**GO:** hoàn tất Phase5A read-only readiness/audit và thiết kế OOF.
**NO-GO hiện tại:** Phase5B correction training và preparation package do thiếu
verified clean residual support. Cần một lượt engineering tạo OOF riêng trên
Kaggle, nghiệm thu lại support/lineage rồi mới GO. Không giả lập labels hoặc tự
chọn đường validation/test để buộc GO.
**NO-GO operational:** không có actual available_at/cutoff, nguồn state vận hành,
prospective holdout, independent station verification hoặc correction skill.
MOS V14/RAG không đổi; CDS pilot giữ PAUSED_WAITING_FOR_CDS, không poll/download.
''',encoding='utf-8')
    (out/'leakage_oof_feasibility.md').write_text('# Leakage và thiết kế nested OOF\n\n'+common+'''
**VERIFIED:** xem residual_data_availability, origin_coverage, lineage_evidence và
validation_checks. Không dùng in-fit diagnostics, không dùng historical test để
fit/tune. Cần OOF cho cả LightGBM và TCN nếu muốn residual học từ train. B0/B0D/B1
là comparators; baseline predictions không thay forecasts OOF của learned AI.

**PROPOSED:** bốn outer folds 2020–2023, predict Jan16–Dec31 của năm fold. Trong
mỗi fold: inner fit trước Jul1 năm trước; tune Jul16–Dec31 năm trước; refit toàn
prefix trước Jan1 năm fold với hyperparameters/epoch đã chọn inner tune; freeze;
generate chỉ outer predictions. Mọi nhãn fit/tune kết thúc trước nhãn outer.
Scaler/target transform/climatology/imputer fit riêng prefix; TCN chọn epoch trên
inner tune rồi refit fixed epoch. Không dùng normalization L28_H60 full-train gốc
hoặc final hyperparameter/checkpoint đã chọn từ future validation như prefix-safe.

OOF replicas có model_version mới. LGB thử hai candidates mỗi target: L4 và L28
với cùng preset31leaves/depth8/lambda_l2=5; không nhân thêm parameter sweep. TCN
L8/L28 width32, Huber cố định như research prior đã công bố, seed đầu cho inner
selection và 3 seed fixed cho refit. Đây là thiết kế nghiên cứu mới có prior từ
historical research, không tuyên bố tái tạo quá khứ hoàn toàn mù. All OOF payload
phải có fold, fitted_until (max label time), selection_until, scaler hash,
source/config/data hashes, origin/valid/lead, task/unit/interval, model hashes,
finite masks, reference provenance và receipt. Require fitted_until và
selection_until ≤ minimum outer origin, và labels disjoint. Forecast history ≤ origin; label
availability tại historical replay vẫn NOT_AVAILABLE (ERA5 final retrospective).

Meta correction dùng OOF2020–2021 để fit, OOF2022 Jan16–Dec31 để tune;
OOF2023 Jan16–Dec31 là development audit sau lock, không chọn lại bằng audit.
Purge 360h kiểm timestamp thật. Sau lock có thể refit M1/M2/M3 trên OOF2020–2022;
phải giữ audit2023 riêng hoặc khai báo sau đó đã đưa vào final development fit.
Chuyển từ prefix replicas sang final frozen B2/TCN có distribution shift: báo
base error theo fold/training length, không tuyên bố perfect stationarity. Clean
full-stack validation 2024 cần base selection/checkpoint khóa bằng train-only;
current frozen2024 chỉ exploratory vì base selection đã xem nó.

Validation-only fallback: candidate calibration trước Jul1 2024, selection từ
Jul16 2024 có label purge; counts thật trong CSV. Với current base chỉ cho nghiên
cứu post-selection có disclosure, không làm clean support cho gate này. Không
chạy fallback trong Phase5A. Historical test2025–Jun2026 chỉ score sau lock và ghi
exploratory; không mở như unseen holdout. July extension không được mặc định blind.
''',encoding='utf-8')
    (out/'correction_experiment_protocol.md').write_text('# Protocol correction — PROPOSED, chưa triển khai fitting\n\n'+common+'''
RQ1–6: kiểm global bias; conditional vs global; ML residual vs simple; tradeoff
amount/event/support; AI temperature advantage vs separately bias-corrected RAW;
stability theo lead/time/grid. Không giả định gains.

`e=p−y`, residual target `r=y−p`. Mỗi base version có correction riêng; M0 frozen
B2/TCN_mean và relevant R2/R3/probability arms được giữ như registered comparators.

| Arm | Contract |
|---|---|
| M0 | frozen independent AI, không fit correction |
| M1 | per-target constant `p−mean_trainOOF(p−y)`; mean là squared-loss offset, không bảo đảm MAE giảm; median-offset là ablation chọn validation |
| M2 | mean residual theo target/lead-group/calendar-quarter/valid UTC hour; shrink `w=n_days/(n_days+60)` về parent, minimum120 distinct origins AND60 origin-days, fallback target+lead+hour → target+lead → target; sparse groups never fit tiny cells |
| M3 | lead-conditioned LightGBM predicts residual, `p+rhat`; hai candidate configs fixed trước tune, no test selection |
| M4 | t/d projection Td≤T; tp/SSR support≥0 như separate arm sau contract/QC check; giữ signed STR. Báo unprojected và projected, không sửa originals |

M2 grid-effect là ablation riêng với cùng support/shrinkage, không fit toàn bộ
target×60lead×month×hour×18grid cells không đủ samples. Calendar quarters không
đại diện mùa khí hậu địa phương. Không nhân18 grids/60leads thành n độc lập.
M3 feature allowlist: same AI base forecast at given lead (cross-target optional
ablation), history last4/8/28 states kết thúc tại origin, trailing means/std,
origin/lead/known valid calendar, exact lat/lon. Future AI trajectory là output
tính tại origin, nếu dùng phải schema/version riêng; không future observed state.
Ban `era5_value(t0+h)`, target_error, gold feature_*, TIGGE/ECMWF future forecast,
MOS outputs, centered smoothing, future issues, future scalers. Past ERA5 final
chỉ perfect-initial-condition retrospective, không gọi real-time available.

Prespec M3 pilot: objective regression_l1 vs regression_l2, num_leaves15,
min_data_in_leaf200, max_bin127, lr.05, lambda_l2=5, threads4, cap160 rounds,
earlystop20; deterministic seeds fixed, fit budget180k rows/target/base/fold,
tune40k, same prechosen cases shared arms. Save sampling identities/probabilities;
simple M1/M2 use full same development cohort, báo khác compute/sample exposure.
Hyperparameter selection multi-target scaled MAE dùng train-only scales, báo cả
RMSE/Bias/event/support. Không chọn rainfall winner chỉ bằng MAE. Gate quyết định
event tradeoff phải predeclare theo use case, Phase5A không bịa agronomic thresholds.

RAW comparator là nhánh tách: `RAW_deaccumulated` và RAW+M1 fit chỉ development RAW
forecasts/reference đúng identities. Có thể fit RAW từ historical train00Z vì đó
là NWP forecasts, nhưng phải audit duplicate/reference/provenance đầy đủ, purge và
cùng development time support với AI khi trả lời RQ5; thêm all-valid-train RAW
sensitivity công bố counts khác. Không fit RAW offset trên test; không bỏ nó khỏi
common cohort. RAW không là input AI correction. Báo 2t bias reduction và losses
trên observations độc lập khi có; ERA5 advantage không chứng minh dynamics hơn NWP.

Rain point amount ≠ occurrence probability. Không dùng residual point như calibrated
probability; giữ R1/Phase2C như frozen comparator. Probability calibration cần
chronological role/cross-fitting riêng vì full2024 đã được dùng trước đó; quantile
rearrangement/support không tự chứng minh full distribution. STR không clamp.

Selection protocol: chọn M1/M2/M3 bằng OOF meta tune2022, audit2023 sau lock;
validation2024 với current frozen base chỉ exploratory diagnostics. Không thay
winner khi nhìn historical test. Predeclare non-improvements/failed trials, fixed
budget/seed, training curves và feature ablation M1→M2→M3; calendar/history/grid/
projection tách riêng cùng cohorts. Prospective confirmation sau freeze registry,
cutoff và analysis delivery, đủ mùa/sự kiện mới kết luận vận hành.
''',encoding='utf-8')
    (out/'cohort_selection_plan.md').write_text('# Cohort và evaluation — PROPOSED\n\n'+common+'''
Key `(experiment,model_version,origin,valid=origin+lead,lead,target,lat,lon,interval)`.
Giữ cả grid/lead/target của origin trong split. Exact coordinates, no rounding,
no regrid/fill, same ERA5 reference/unit/interval. Normalize only meta fit; per-fold
base normalization prefix-only. Store union/intersection/model-native masks, keys
and cohort hash/count; retain incomplete origins, report complete-subset sensitivity
without claiming representative. Never filter based on forecast errors.

AI vs AI dùng all4cycles; RAW comparison dùng common00Z và native coverage riêng;
không trộn21xx AIorigins với529 RAWissues. Historical Phase3B cohort giữ frozen;
test RAW missing2025-03-30/31 và predictor-complete Gold không toàn native archive.
MOSV14 BLOCKED prediction-generation lineage; không tự đưa bảng nghi vấn vào rank.

Primary compare M1/M2/M3/M4 vs their M0, Persistence/DailyPersistence/Climatology và
frozen relevant rain candidates trên same valid cohort. RAW/RAW+M1 separate arm
cho RQ5 cùng reference. Save native/pairwise/common counts, retained/rejected keys
and reasons, fold/split lineage. Origin month primary stratification; valid-time
month sensitivity labeled riêng. Leads6..360, groups6–24/2–3d/4–7d/8–15d và exact360;
by target/month/calendar DJF/MAM/JJA/SON/grid, intensity bins cho tp. Không suy
calendar seasons thành local wet/dry seasons. Report samples/missing denominators.

Paired block bootstrap calendar30/60days,2000 replicates, all grid/leads of origin
together; paired loss differences, CI/counts; event CSI/POD/FAR/ETS CI recompute
contingency per block, not transfer MAE significance. Nominal exploratory CI vs
multiple comparisons, no iid rows, no model choice on test. Probability reliability,
sharpness, BS/BSS vs train-only probability climatology. Full CRPS only registered
ensemble/distribution; finite quantiles report pinball/coverage, no fake CRPS.

Future operational shadow: freeze model/correction/config and evaluation before
collecting new outcomes; record state_valid_at, observed_available_at, serve_at,
cutoff and effective lead, no future data. Multi-season prospective assessment
and independent gauges/stations if available; current finalERA5 is retrospective.
No operational date/skill guarantee while source/delivery unverified.
''',encoding='utf-8')
    budget = [
        dict(job='OOF_LightGBM',jobs=4,fit_cap_per_job=21,iteration_cap=160,seed_policy='fixed20261122; inner selection then prefix refit',walltime_cap_hours=4),
        dict(job='OOF_TCN',jobs=4,fit_cap_per_job=5,iteration_cap=30,seed_policy='2 inner candidates seed20261122; selected refit3seeds',walltime_cap_hours=6),
        dict(job='M3_meta_tuning',jobs=1,fit_cap_per_job=28,iteration_cap=160,seed_policy='2objectives x7targets x2bases; fixed seed',walltime_cap_hours=4),
        dict(job='M3_locked_refit',jobs=1,fit_cap_per_job=14,iteration_cap=160,seed_policy='7targets x2bases; fixed selection',walltime_cap_hours=2),
        dict(job='evaluate_bootstrap_render_export',jobs=1,fit_cap_per_job=0,iteration_cap=None,seed_policy='bootstrap20261122',walltime_cap_hours=6)]
    for r in budget:
        r.update(status='PROPOSED', measured_runtime_hours=None, GPU='T4 for TCN; CPU4threads elsewhere',
                 RAM_required_GiB=8, free_disk_after_install_required_GiB=10,
                 reason='Predeclared safety caps/estimates, not measured feasibility or SLA; staged checkpoints, never reduce scientific scope silently')
    pd.DataFrame(budget).to_csv(out/'kaggle_resource_budget.csv',index=False)
    (out/'kaggle_resource_budget.md').write_text('# Kaggle budget — PROPOSED; chưa đủ support để execution\n\n'+common+
        f"**VERIFIED:** canonical payload {result['dataset_bytes']:,} bytes; audited forecast arrays total {result['forecast_bytes']:,} bytes (includes repeated tasks/versions; not optimized upload size).\n\n"+'''
CSV budget caps:4 outer folds,84 LightGBM heads (2 candidate×7 +7refit per fold),
20 TCN fits,600 epoch maximum,42 meta-residual heads maximum. TCN five fits/fold
gồm2 inner candidates và3 fixed-seed prefix refits; không 10architecture sweep.
Stored float32 OOF mean arrays require `N_oof×60×7×18×4` bytes/base plus origin,
float64 reference/masks, fold weights/checkpoints and logs. Save selected seed
outputs or sufficient NPZ fixtures to reproduce mean, count storage separately.
M0–M4 val/test arrays projected by this same byte formula before package creation.

Minimum8GiB RAM/10GiB free **after** dependency install là planning guard, không
peak đã đo. Runtime binary-wheel isolated venv reuse approved runtime pattern;
avoid pip cache/duplicate ZIP extraction, GPU telemetry/disk measurement and
checkpoint every committed fit/epoch. Verify/evaluate/package have separate measured
budgets. Abort with logs/failed marker if over cap; no lower threshold or drop
targets/horizons/ablation invisibly. Actual GPUtime/peakRAM/disk và total walltime
NOT_AVAILABLE until Kaggle. No package/notebook/training implementation in Phase5A
while current data-support gate NO-GO. OOF generation needs separately scoped
engineering work and acceptance before correction fitting.
''',encoding='utf-8')
    write(out/'prediction_identity_contract.json', dict(dataset=config['dataset'], channels=CHANNELS, units=UNITS,
        grid='schema.json exact lat-major flatten [6,3] ->18', axis_point=['origin','lead1..60','channel','grid'],
        axis_rain=['origin','lead','grid'], axis_probability=['origin','lead','grid','threshold .1/1/5/10mm6h'],
        axis_quantile=['origin','lead','grid','quantile .1/.5/.9/.95'],
        issue_time='state origin for AI retrospective; RAW native NWP issue; neither is actual delivery timestamp',
        valid_time='origin + 6*(lead_index+1) hours', interval='instant first4; (valid-6h,valid] last3',
        reference='same canonical final ERA5; not independent station observations',
        scalar_rain_or_ssr_task='R2/conditional amount tp mm/6h; S2/S3 SSR Jm-2/6h',
        decision='boolean event; not rainfall amount', probabilities='dimensionless p(event)',
        available_at=None, operational_replay=False,
        feature_allowlist=['registered independent AI forecast','history ending_at_origin','trailing statistics','known calendar','lead','exact grid'],
        banned=['future ERA5 reference','target_error','Gold feature_*','TIGGE/ECMWF forecast','MOS14 predictions','soil','test-fit statistics']))
    (out/'deployment_contract_proposal.md').write_text('# Deployment contract — PROPOSED / NO-GO hiện tại\n\n'+common+'''
Separate self-host independent AI service: validate source/version and origin-state
delivery; run frozen base → version-matched correction → explicit physical arm →
outputs/masks/logs. Request specifies state origin, model/base/correction version,
grid, unit, input availability cutoff, horizon. Reject unknown grid/unit/version,
history gaps or late inputs; do not fabricate zero. Correction never consumes
future NWP/ERA5; ERA5 final availability cannot stand in for live analysis source.
Save raw and corrected forecasts, state/source checksums, interval, quality and
uncertainty contract, processing latency and actual available_at. Parent/base
hash mismatch rejects correction. Seed mean is point forecast, not atmospheric
ensemble. No correction fallback silently changes task/probability semantics.

Shadow only after new acceptance: independent initial-state source latency/drift,
prospective observations, operational load/availability and rollback verified.
No connection/change to active MOSV14 or RAG, no soil input. Existing release
unchanged. Alerting rainfall requires separate event skill/use-case decision gate,
not data availability or MAE alone. No operational15day claim.
''',encoding='utf-8')
    dictionary = [
        ('MAE','mean(abs(p-y))','target unit','lower'),('RMSE','sqrt(mean((p-y)^2))','target unit','lower'),
        ('Bias','mean(p-y)','target unit','signed; positive=forecast too high'),
        ('skill','1-loss_model/loss_baseline','1','higher'),('POD','hits/(hits+misses)','1','higher'),
        ('FAR','false_alarms/(hits+false_alarms)','1','lower; differs from POFD'),
        ('CSI','hits/(hits+misses+false_alarms)','1','higher'),
        ('ETS','(hits-hr)/(hits+misses+false_alarms-hr); hr=(hits+misses)*(hits+false_alarms)/N','1','higher'),
        ('Brier','mean((p_event-I(y>=q))^2)','1','lower'),('Brier_skill','1-BS_model/BS_train_climatology','1','higher'),
        ('pinball','mean(max(tau*(y-qhat),(tau-1)*(y-qhat)))','target unit','lower'),
        ('quantile_coverage','mean(y<=qhat_tau)','1','compare tau; zero atom caveat'),
        ('CRPS','E|X-y|-.5E|X-Xprime|','target unit','lower; valid distribution required'),
        ('negative_rate','count(forecast<0)/valid_forecasts','1','tp/SSR support check, not STR'),
        ('dewpoint_violation_rate','count(Td>T)/valid_pairs','1','lower'),
        ('paired_loss_delta','loss_corrected-loss_M0','loss unit','negative favors correction'),
        ('latency','elapsed serving time, declared batch/device/warmup','ms','lower; measured not estimated'),
        ('origin_count','count distinct origin identities','origins','coverage, not skill'),
        ('array_count','count decoded numeric payload arrays','arrays','audit, not independent samples')]
    pd.DataFrame([dict(metric=n,formula=f,unit=u,sign_direction=s,aggregation='same named cohort/split/target/lead/time/grid; all counts logged',
        denominator_zero='numeric blank + NOT_AVAILABLE + reason',status='PROPOSED' if n not in ['origin_count','array_count'] else 'VERIFIED') for n,f,u,s in dictionary]).to_csv(out/'metric_dictionary.csv',index=False)
    dd = pd.read_csv(out/'metric_dictionary.csv',keep_default_na=False)
    pd.concat([dd,pd.DataFrame([dict(metric=r['metric'],formula='count qualifying items in declared population; see processing_metrics.csv',
        unit=r['unit'],sign_direction='coverage/audit only; no skill direction',aggregation=r['population'],
        denominator_zero='Not applicable to counts; no inferred rate',status='VERIFIED') for r in result['processing']])],ignore_index=True).to_csv(out/'metric_dictionary.csv',index=False)
    pd.DataFrame([dict(model=m,split='NOT_AVAILABLE',MAE=None,RMSE=None,Bias=None,skill=None,status='NOT_AVAILABLE',
        reason='Phase5A data/lineage audit; correction experiment not executed; no model winner') for m in ['M0_frozen_reference','M1_global','M2_conditional','M3_residual','M4_projection','RAW_plus_bias']]).to_csv(out/'model_comparison.csv',index=False)
    pd.DataFrame([dict(configuration=m,cohort='PROPOSED shared OOF meta roles; frozen exploratory history',status='PROPOSED',result=None,
                           reason='No configuration fitted/evaluated') for m in ['M0','M1','M2','M3','M4']]).to_csv(out/'configuration_comparison.csv',index=False)
    limitations = [
        ('OOF support','NOT_AVAILABLE','No verified saved AI OOF; original diagnostics are not a substitute'),
        ('Clean full-stack validation','NOT_AVAILABLE','Full2024 already used upstream selection/early stop; H1/H2 split insufficient'),
        ('Blind historical test','NOT_AVAILABLE','Historical2025–2026 test reviewed before this protocol'),
        ('Operational skill','NOT_AVAILABLE','FinalERA5 initial states, no true available_at, live source/independent observations or prospective evaluation'),
        ('Correction effect','NOT_AVAILABLE','No correction fits, metrics, statistical significance or inference timing measured'),
        ('RAW train payload eligibility','NOT_AVAILABLE','Hash/footers verified, not exact joint payload/reference/duplicates for train'),
        ('MOSV14 benchmark','NOT_AVAILABLE','Missing original prediction generation receipt remains blocked'),
        ('Upper-air causal effects','NOT_AVAILABLE','Pilot paused; no joint matched counterfactual study'),
        ('Historical unlogged failures','NOT_AVAILABLE','No inferred zero count'),
        ('Audit rendering','PROPOSED','Kaggle-only render-audit; no local PNG per user execution constraint'),
        ('OOF/final model distribution','PROPOSED','Prefix replica vs final model training length/checkpoint differs; audit and report'),
        ('Scientific non-improvement','NOT_AVAILABLE','Not tested; do not describe unrun configurations as failed or successful')]
    pd.DataFrame([dict(item=a,status=s,reason=r) for a,s,r in limitations]).to_csv(out/'limitations.csv',index=False)
    figures = [
        ('audit_01_role_counts','origin_coverage.csv','Origins by audited split; repeated experiment copies displayed separately, no forecast skill','audit'),
        ('01_bias','raw predictions','Bias before/after correction by variable/lead, same split/version/unit','scientific'),
        ('02_loss','raw predictions','MAE/RMSE and paired deltas vs M0/RAW/RAW+bias, common cohort','scientific'),
        ('03_rain','contingency and intensity CSV','POD/FAR/CSI/ETS and heavy-rain bias, thresholds .1/1/5/10mm6h','scientific'),
        ('04_stability','month/grid/lead tables','Heatmaps of losses/deltas/coverage; calendar season labels','scientific'),
        ('05_physical','range/violation tables','tp/SSR support and Td>T; signed STR untouched','scientific'),
        ('06_CI','paired block bootstrap tables','30/60day block nominal CI plus counts and multiplicity disclosure','scientific'),
        ('07_ablation','trial/ablation registry','M1/M2/M3/projection/calendar/grid/history ablations with shared cohort','scientific'),
        ('08_learning','training logs','Actual train/tune curves and failed/capped trials, not audit surrogates','scientific'),
        ('09_probability','probability predictions','Reliability/BS/BSS/pinball/coverage only matching registered task','scientific'),
        ('10_cost','runtime telemetry','Measured stage time/RAM/disk and inference batch/device/version','scientific')]
    pd.DataFrame([dict(figure=n,source_table=s,caption=c,kind=k,status='PROPOSED',PNG=None,dpi_required=300,
        dataset=config['dataset'],model_version='NOT_AVAILABLE' if k=='audit' else 'PROPOSED',
        execution='Kaggle only; new render ID preserves sealed inputs',reason='Not rendered in local data-readiness phase') for n,s,c,k in figures]).to_csv(out/'figure_index.csv',index=False)
    (out/'figures/README.md').write_text('PNG chưa tạo: user yêu cầu scientific figures chạy Kaggle. Audit count renderer có trong source snapshot, chỉ chạy Kaggle với output ID riêng. Không hình/learning curve/skill giả. figure_index.csv là expected-artifact plan.\n',encoding='utf-8')
    (out/'expected_artifacts.md').write_text('# Expected artifacts — PROPOSED\n\n'+common+'''
Kaggle sau gate mới: manifest input/config/code/environment (package versions,
CUDA/device), frozen weights/base hashes; fold receipts/scalers/OOF origins/keys;
raw base/corrected/reference/probability/quantile predictions với masks và units;
selection locks; M1/M2 parameters/group counts/fallback; M3 model files/schema;
all trials/learning curves/failed markers/capped runs; metric dictionary, raw
contingencies and intensity bins, paired loss arrays/bootstrap seeds; cohort
keys/hashes/native coverage; model/ablation comparison, time/grid tables; >=300DPI
figures/sourceCSV/caption-index, visual QA full size; telemetry/inference fixtures;
reproduction script and test log, imported receipt. Nothing published/promoted
without separate gate. Current Phase5A has counts/lineage/proposed indices only.
''',encoding='utf-8')
    roadmap = [('0','Data Audit','COMPLETED'),('1','ERA5 Surface Dataset','COMPLETED'),('2','ML Baselines','COMPLETED offline'),
        ('2B','Rainfall/SSR','COMPLETED offline'),('2C','Rain Policy/Calibration','COMPLETED offline'),('3','Surface TCN','COMPLETED offline'),
        ('3B','ECMWF RAW vs Independent AI','COMPLETED offline RAW/AI; MOSV14 BLOCKED lineage'),
        ('4A','Multi-level Readiness','COMPLETED'),('4A.1','ERA5 Pressure Pilot','PAUSED_WAITING_FOR_CDS'),
        ('4B','Multi-level Kaggle Training','PENDING DATA'),('4C','Aurora','CONDITIONAL NO-GO'),
        ('5A','Independent AI MOS/Bias/Residual Readiness','COMPLETED data audit; CURRENT handoff'),
        ('5B','Kaggle Correction Experiments','PLANNED; current saved-support training NO-GO, requires accepted OOF/calibration'),
        ('6','P10/P50/P90, occurrence/amount, Brier/CRPS/coverage/calibration','PLANNED'),
        ('7','Final ECMWF RAW/MOSV14/AI Benchmark','PLANNED'),
        ('8','Initial-state source, ERA5T verification, MLOps, registry/retraining, self-host','PLANNED')]
    pd.DataFrame(roadmap,columns=['phase','content','status']).to_csv(out/'roadmap.csv',index=False)
    (out/'roadmap.md').write_text('# Full Weather AI roadmap\n\n'+common+markdown(pd.DataFrame(roadmap,columns=['phase','content','status']))+
        '\n\nOffline completion is not operational approval. Weather + RAG + Farm Context → Decision Engine. Independent AI remains independent; MOSV14/RAG unchanged; no soil. CDS remains paused.\n',encoding='utf-8')
    (out/'handoff.md').write_text('# Phase5A — bàn giao 10 câu hỏi\n\n'+common+f'''
1. **VERIFIED:** historical forecasts gồm512 diagnostic origins (in-fit period,
   không OOF),1404 validation origins (ngoài weight-fit nhưng selection-exposed),
   2124 historical test origins đã review; deterministic baselines, point AI,
   probabilities, quantiles và boolean decisions có contract riêng. Audit
   {counts['forecast_arrays_audited']} arrays; không cộng copies thành origins.
2. **NO-GO hiện tại:** chưa đủ clean saved residual support theo protocol mới.
   Có ERA5/weights, không có OOF lineage. Có thể fit post-selection exploratory
   trên validation về kỹ thuật, nhưng không gọi là clean-stack validation.
3. **PROPOSED:** cần tạo nested OOF trên Kaggle;4fold2020–2023 có
   {counts['proposed_outer_prediction_origins']} eligible origins, chưa generate.
4. **VERIFIED:** validation candidate split668 calibration/676 selection,
   bỏ60 origins embargo, labels disjoint. **Selection exposure vẫn còn**. Chỉ
   exploratory với current frozen bases; clean stack cần train-only base
   selection/scaler/checkpoints hoặc prospective data sau lock.
5. **PROPOSED:** M0→M1→M2→M3, M4 projection riêng, same cohort/units/interval;
   RAW vs RAW+bias separate comparator. No ECMWF forecast input cho AI; MOSV14
   blocked lineage. OOF meta2020–21 fit,2022 tune,2023 audit; test exploratory.
6. **PROPOSED:** MAE/RMSE/Bias/skill, paired30/60day CI, rain contingency
   .1/1/5/10mm6h, intensity bins/physical support/time-grid-lead stability/cost;
   probability BS/reliability, valid quantile pinball/coverage; no pseudoCRPS.
   PNG>=300DPI trên Kaggle; figure_index và metric_dictionary khóa yêu cầu.
   **NOT_AVAILABLE:** new forecast metrics/figures/learning curves, chưa chạy.
7. **PROPOSED:**84 LGB base heads,20 TCN fits tối đa600epochs,42 meta heads;
   CPU4threads/T4, RAM8GiB/disk10GiB after install planning guards, stage caps
   trong resource CSV. Actual peaks/runtime NOT_AVAILABLE. Audit local18 tests
   là kiểm chương trình, không dùng làm Kaggle scientific evidence.
8. **NO-GO Phase5B correction execution/package** từ existing support. **GO
   OOF engineering design**; tạo/kiểm generation receipts trên Kaggle rồi re-audit
   để gate mới. Không buộc GO bằng test hoặc fake residual labels.
9. **NO-GO operational:** finalERA5 retrospective, chưa có actual available_at,
   independent live state source/prospective confirmation/correction skill.
   Không promote, cảnh báo mưa lớn hoặc tuyên bố15day operational skill.
10. Full roadmap tại roadmap.md/CSV: giữ đủ0,1,2,2B,2C,3,3B,4A,4A.1,
    4B,4C,5A,5B,6,7,8. CDS paused; MOSV14/RAG unchanged, không soil inputs.
''',encoding='utf-8')


def seal(out, inputs):
    files = {p.relative_to(out).as_posix():dict(bytes=p.stat().st_size,sha256=sha(p))
             for p in sorted(out.rglob('*')) if p.is_file() and p.name not in ['experiment_manifest.json','manifest_checksum.json','failed_run.json']}
    write(out/'experiment_manifest.json',dict(status='VERIFIED_DATA_READINESS_AUDIT',phase='5A',inputs=inputs,files=files,
        scope='No training/inference/full forecast evaluation/scientific rendering/network; Phase5B current support NO-GO'))
    write(out/'manifest_checksum.json',dict(sha256=sha(out/'experiment_manifest.json'),file='experiment_manifest.json'))


def verify(root, out):
    m = read(out/'experiment_manifest.json')
    if sha(out/'experiment_manifest.json') != read(out/'manifest_checksum.json')['sha256']:
        raise ValueError('Manifest checksum mismatch')
    for name, item in m['inputs'].items():
        if sha(root/name) != item['sha256']:
            raise ValueError('Input changed: '+name)
    for name, item in m['files'].items():
        if sha(out/name) != item['sha256'] or (out/name).stat().st_size != item['bytes']:
            raise ValueError('Output changed: '+name)
    return dict(status='VERIFIED', inputs=len(m['inputs']), outputs=len(m['files']))


def render_audit(out, destination):
    # No host environment spoofing: only create Kaggle audit PNG from sealed CSV.
    if not Path('/kaggle/working').is_dir():
        raise RuntimeError('Audit/scientific PNG execution is Kaggle-only per Phase5A request')
    source = out/'origin_coverage.csv'
    m = read(out/'experiment_manifest.json')
    if sha(source) != m['files']['origin_coverage.csv']['sha256']:
        raise ValueError('Figure source CSV changed')
    if destination.exists():
        raise FileExistsError('New render ID required')
    destination.mkdir(parents=True)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    data = pd.read_csv(source)
    fig, ax = plt.subplots(figsize=(10,5), layout='constrained')
    piv = data.pivot(index='experiment',columns='split',values='origins')
    piv.plot.bar(ax=ax)
    ax.set(title='Saved historical prediction support by split',xlabel='Frozen experiment version',ylabel='Distinct forecast origins per experiment')
    ax.tick_params(axis='x',rotation=12)
    fig.suptitle('ERA5 surface6h v1 | Phase5A availability audit | model NOT_AVAILABLE',fontsize=10)
    fig.savefig(destination/'audit_01_role_counts.png',dpi=300)
    plt.close(fig)
    shutil.copyfile(source,destination/'origin_coverage.csv')
    write(destination/'render_manifest.json',dict(source_sha256=sha(source),png_sha256=sha(destination/'audit_01_role_counts.png'),
        caption='Counts are observed saved support; repeated versions are not independent data. No forecast skill or OOF generation.',
        status='VERIFIED',visual_QA='NOT_AVAILABLE until human/tool inspection',environment=dict(python=sys.version,matplotlib=matplotlib.__version__)))


def build(root, config_path, run_id):
    config = read(root/config_path)
    if config['phase'] != '5A' or config['history'] != 28 or config['horizon'] != 60 or config['purge_hours'] != 360:
        raise ValueError('Unsupported audit contract; new source version required')
    if config_path != CONFIG:
        raise ValueError('Use the explicitly snapshotted Phase5A config path')
    out = safe_output(root,run_id)
    if out.exists():
        raise FileExistsError('Immutable run; use a new run ID')
    for p in [out/'sources',out/'figures']:
        p.mkdir(parents=True)
    config['experiment_id'] = run_id
    write(out/'config.json',config)
    try:
        result = audit(root,config,out)
        documentation(out,config,result)
        # Synthetic data tests only; no forecasting experiments execute locally.
        command = [sys.executable,'-m','pytest','tests/test_weather_ai_phase5a.py','-q','-p','no:cacheprovider']
        completed = subprocess.run(command,cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (out/'sources/tests.log').write_text(json.dumps(command)+'\n'+completed.stdout+completed.stderr,encoding='utf-8')
        if completed.returncode:
            raise RuntimeError('Phase5A synthetic tests failed; retained tests.log')
        write(out/'environment.json',dict(python=sys.version,executable=sys.executable,OS=platform.platform(),
            UTC=datetime.now(timezone.utc).isoformat(),report_date=config['report_date'],timezone=config['timezone'],
            packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','pytest']},
            command=sys.argv,seed=None,hardware_runtime_scope='Read-only audit environment, not historical Kaggle training environment'))
        seal(out,result['inputs'])
        return dict(path=str(out),**verify(root,out))
    except Exception as error:
        write(out/'failed_run.json',dict(status='FAILED_NOT_COMPLETE',error=repr(error),UTC=datetime.now(timezone.utc).isoformat()))
        raise


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('command',choices=['build','verify','render-audit'])
    p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--run-id',default='phase5a_readiness_v4_20261122')
    p.add_argument('--config',type=Path,default=CONFIG)
    p.add_argument('--render-out',type=Path)
    a = p.parse_args()
    out = safe_output(a.root,a.run_id)
    if a.command == 'build':
        r = build(a.root,a.config,a.run_id)
    elif a.command == 'verify':
        r = verify(a.root,out)
    else:
        if a.render_out is None:
            p.error('--render-out required')
        render_audit(out,a.render_out)
        r = dict(status='AUDIT_RENDERED',path=str(a.render_out))
    print(json.dumps(r,ensure_ascii=False))


if __name__ == '__main__':
    main()

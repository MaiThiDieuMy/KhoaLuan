"""Phase6A read-only provenance, chronological support and mathematical audit.

No estimator fitting, predictive loss evaluation, acquisition or service writes.
Figures describe label support only. Future scientific experiments remain Kaggle-only.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import traceback

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from pipelines.weather.transfer_readiness import (
    Audit, CANONICAL, RUNS, array_qc, mapped, origin_identity, read,
    role_boundary, sha, tree_features, write,
)
from pipelines.weather.correction_readiness import protective_snapshot
from training.weather_ai_baseline.experiment import features, feature_names

DEFAULT_ID = 'phase6a_readiness_v4_20261123'
OLD = Path('reports/weather_ai/phase5c_readiness/post5b_transfer_phase6_readiness_v1_20261123')
ROLES = ['base_fit', 'base_tune', 'calibration_fit', 'calibration_selection', 'policy_selection', 'outer_evaluation']
GROUPS = {'all_6_360h': (0, 60), '6_24h': (0, 4), 'day2_3': (4, 12), 'day4_7': (12, 28), 'day8_15': (28, 60)}
EVENTS = ['exact_zero', 'trace', 'gt0', 'ge0.1', 'ge1', 'ge5', 'ge10']


def hour(date):
    return int(pd.Timestamp(date, tz='UTC').timestamp() // 3600)


def planned_roles(year, frame):
    """Six non-refitted roles. Observed history may overlap; target labels may not."""
    y = year - 1
    bounds = [(None, f'{y}-01-01'), (f'{y}-01-16', f'{y}-04-01'),
              (f'{y}-04-16', f'{y}-07-01'), (f'{y}-07-16', f'{y}-10-01'),
              (f'{y}-10-16', f'{year}-01-01'), (f'{year}-01-16', f'{year+1}-01-01')]
    result = {}
    for role, (lo, hi) in zip(ROLES, bounds):
        mask = frame.origin_hour.lt(hour(hi))
        if lo:
            mask &= frame.origin_hour.ge(hour(lo))
        selected = frame.loc[mask].sort_values('origin_hour').copy()
        if selected.empty:
            raise ValueError('Empty role: ' + role)
        origin_identity(selected.origin_hour.to_numpy())
        result[role] = selected
    for left, right in zip(ROLES[:-1], ROLES[1:]):
        if not role_boundary(int(result[left].origin_hour.max()), int(result[right].origin_hour.min()))['disjoint']:
            raise ValueError('Overlapping target intervals')
    return result


def event_mask(y, event):
    if event == 'exact_zero':
        return y == 0
    if event == 'trace':
        return (y > 0) & (y < .1)
    if event == 'gt0':
        return y > 0
    return y >= float(event[2:])


def validate_windows(states, times, qc, frame):
    origins = frame.origin_index.to_numpy(np.int64)
    if frame.origin_hour.duplicated().any() or not np.array_equal(times[origins], frame.origin_hour):
        raise ValueError('Origin identity mismatch')
    for offset in range(0, len(origins), 32):
        ix = origins[offset:offset+32, None] + np.arange(-27, 61)
        if ix.min() < 0 or ix.max() >= len(times):
            raise ValueError('Window exceeds state support')
        if not np.all(times[ix] == times[origins[offset:offset+32], None] + np.arange(-27, 61)*6):
            raise ValueError('Window crosses time gap')
        if np.any(qc[ix]) or not np.isfinite(states[ix]).all():
            raise ValueError('Incomplete required state/QC')
    return len(origins)


def label_support(y, origins, valid_hours):
    """Counts, never forecast scores. Days with any positive/negative case may overlap."""
    if y.ndim != 3 or not np.isfinite(y).all() or (y < 0).any():
        raise ValueError('Rain reference must be finite nonnegative [origin,lead,grid]')
    rows = []
    for event in EVENTS:
        p = event_mask(y, event)
        n = ~p
        pdays = np.unique(origins[np.any(p, axis=(1, 2))] // 24)
        ndays = np.unique(origins[np.any(n, axis=(1, 2))] // 24)
        vp = np.unique(valid_hours[np.any(p, axis=2)] // 24)
        vn = np.unique(valid_hours[np.any(n, axis=2)] // 24)
        rows.append(dict(event=event, N=int(p.size), positive_cases=int(p.sum()), negative_cases=int(n.sum()),
                         positive_fraction=float(p.mean()), positive_origin_days=len(pdays), negative_origin_days=len(ndays),
                         positive_valid_days=len(vp), negative_valid_days=len(vn), origins=len(origins),
                         origin_days=len(np.unique(origins//24)), status='VERIFIED'))
    if rows[0]['positive_cases'] + rows[1]['positive_cases'] + rows[3]['positive_cases'] != y.size:
        raise ValueError('Zero/trace/wet partition does not reconcile')
    return rows


def support_eligible(row, rules):
    known = {k: v for k, v in rules.items() if k != 'unique_probabilities'}
    return all(row[k] >= v for k, v in known.items())


def _cdf_args(pi, mu):
    if not np.isfinite(pi) or not 0 <= pi <= 1 or not np.isfinite(mu) or mu <= 0:
        raise ValueError('Invalid zero-inflated exponential parameters')


def zie_cdf(x, pi, mu):
    _cdf_args(pi, mu)
    x = np.asarray(x, dtype=float)
    return np.where(x < 0, 0., 1. - pi*np.exp(-np.maximum(x, 0)/mu))


def zie_quantile(alpha, pi, mu):
    _cdf_args(pi, mu)
    if not 0 < alpha < 1:
        raise ValueError('Finite quantile requires 0<alpha<1')
    return 0. if alpha <= 1-pi else float(-mu*np.log((1-alpha)/pi))


def zie_crps(y, pi, mu):
    """Analytic full-CDF score. Only synthetic unit fixtures run in Phase6A."""
    _cdf_args(pi, mu)
    if not np.isfinite(y) or y < 0:
        raise ValueError('Nonnegative finite reference required')
    return float(y + 2*pi*mu*np.expm1(-y/mu) + pi*pi*mu/2)


class Readiness(Audit):
    def phase(self, name):
        run = 'phase5c_transfer_v1_20261123_run01' if name == 'phase5c' else RUNS[name]
        return self.root/'reports/weather_ai'/name/run


def inventory(a):
    """Rehash originals against their manifests; inspect complete cached arrays."""
    for phase in list(RUNS) + ['phase5c']:
        folder = a.phase(phase)
        for name in ['dataset_report.md', 'dataset_manifest.json', 'experiment_manifest.json', 'import_receipt.json',
                     'acceptance_receipt.json', 'methods_report.md', 'results_report.md', 'selection_lock.json',
                     'validation_roles.json', 'config.json']:
            if (folder/name).is_file():
                a.track(folder/name, snapshot=True)
        for review in a.root.joinpath('reports/weather_ai', phase+'_reviews').glob('*/results_interpretation.md'):
            a.track(review, snapshot=True)
    for phase in ['phase2b', 'phase2c', 'phase3', 'phase3b', 'phase5b', 'phase5c']:
        receipt = read(a.phase(phase)/'import_receipt.json')
        a.check(phase+'_accepted', receipt['status'] == 'RESULTS_IMPORTED_AND_VERIFIED', 1)
    a.check('OOF_accepted', read(a.phase('phase5a2')/'acceptance_receipt.json')['status'] == 'GO_RESEARCH_OOF_ACCEPTED', 1)
    catalogue = pd.read_csv(a.root/OLD/'probability_lineage_matrix.csv')
    a.track(OLD/'probability_lineage_matrix.csv')
    qcs = []
    for row in catalogue.to_dict('records'):
        path = a.root/row['path']
        a.track(path, row['sha256'])
        a.payload(row['phase'], path.relative_to(a.phase(row['phase'])).as_posix())
        if row['kind'] not in ['probability', 'quantile']:
            continue  # Four additional R2 catalog rows have scalar axes; audited separately.
        with mapped(path) as values:
            q = array_qc(values, row['kind'])
        a.check(path.stem+'_finite_support', q['nonfinite'] == q['negative'] == 0 and (row['kind'] != 'probability' or q['above_one'] == 0), q['values'])
        if row['kind'] == 'quantile':
            q['above_one'] = None  # Not a probability constraint for rainfall amounts.
        coherent = row['model'].startswith(('R1_probability__', 'R3_quantile__', 'C1_frozen__', 'C5_', 'C6_', 'C7_', 'C8_', 'C_selected__'))
        if coherent:
            a.check(path.stem+'_coherence', q['crossing_cases'] == 0, q['cases'])
        qcs.append(dict(phase=row['phase'], model=row['model'], kind=row['kind'], path=row['path'], **q))
    a.table('frozen_stream_inventory', catalogue)
    a.table('frozen_array_qc', qcs)
    model_rows = []
    for phase in ['phase2b', 'phase2c']:
        folder = a.phase(phase)
        registry_name = 'models/model_registry.json' if phase == 'phase2b' else 'models/policy_calibration_registry.json'
        a.payload(phase, registry_name)
        a.track(folder/registry_name, snapshot=True)
        registry = read(folder/registry_name)
        if phase == 'phase2b':
            for key, record in registry['heads'].items():
                a.payload(phase, record['artifact'])
                a.track(folder/record['artifact'], record['sha256'])
                names = tree_features(folder/record['artifact'])
                a.check(key+'_feature_names', names == record['feature_order'] == feature_names(4), len(names))
                model_rows.append(dict(phase=phase, model=key, path=str(folder.relative_to(a.root)/record['artifact']),
                                       sha256=record['sha256'], features=len(names), metadata=json.dumps(record, sort_keys=True)))
            a.table('frozen_2b_calibrators', [dict(model='q'+str(k), record=json.dumps(v)) for k, v in enumerate(registry['calibrators'])])
            a.table('frozen_2b_cutoffs', [dict(record=json.dumps(registry['decision_cutoffs']))])
        else:
            a.check('phase2c_selected_C8', registry['selected_variant'] == 'C8_project_raw', 1)
            a.table('frozen_2c_calibrators', [dict(model=k, record=json.dumps(v)) for k, v in registry['calibrators'].items()])
            a.table('frozen_2c_policies', [dict(model=k, record=json.dumps(v)) for k, v in registry['policies'].items()])
        a.payload(phase, 'selection_lock.json')
        lock = read(folder/'selection_lock.json')
        a.check(phase+'_registry_binding', lock['registry_sha256'] == sha(folder/registry_name), 1)
        a.check(phase+'_declares_no_test_selection', lock['test_used_for_selection'] is False, 1,
                'Historical metadata declaration, not proof that development never inspected test')
        a.payload(phase, 'models/inference_contract.json')
        contract = read(folder/'models/inference_contract.json')
        a.check(phase+'_grid_channels', contract['latitude'] == [14.75,14.5,14.25,14.,13.75,13.5] and contract['longitude'] == [108.75,109.,109.25] and contract['units'][4] == 'mm/6h', 1)
        if phase == 'phase2c':
            for key, head in contract['classifier_heads'].items():
                weight = folder/'models'/head['path']  # Contract paths are relative to models/.
                a.payload(phase, weight.relative_to(folder).as_posix())
                a.check('phase2c_q'+key+'_weight_binding', sha(weight) == head['sha256'] == read(a.phase('phase2b')/'models/model_registry.json')['heads']['R1_q'+key]['sha256'], 1)
                a.check('phase2c_q'+key+'_features', tree_features(weight) == head['feature_order'] == feature_names(4), 68)
        a.payload(phase, 'validation_roles.json')
        a.payload(phase, 'predictions/origins_validation.parquet')
        valid_origins = pd.read_parquet(folder/'predictions/origins_validation.parquet').origin_hour.to_numpy()
        previous = None
        for role, rec in read(folder/'validation_roles.json').items():
            actual = valid_origins[(valid_origins >= rec['first_hour']) & (valid_origins <= rec['last_hour'])]
            a.check(phase+role+'_actual_membership', len(actual) == rec['origins'] and int(actual.min()) == rec['first_hour'] and int(actual.max()) == rec['last_hour'], len(actual))
            if previous is not None:
                a.check(phase+role+'_label_disjoint', role_boundary(previous, int(actual.min()))['disjoint'], len(actual))
            previous = int(actual.max())
    a.table('frozen_weight_inventory', model_rows)
    extra_qc = []
    for split in ['train_diagnostic', 'validation', 'test']:
        paths = [a.phase('phase2b')/f'predictions/{n}__{split}.npy' for n in ['R1_raw_probability', 'R1_probability', 'R2_conditional_amount', 'R2']]
        # Names are bound by the original source/manifest, not guessed from directory labels.
        for path in paths:
            a.payload('phase2b', path.relative_to(a.phase('phase2b')).as_posix())
        with ExitStack() as stack:
            raw, prob, conditional, amount = [stack.enter_context(mapped(p)) for p in paths]
            a.check(split+'_R2_product', np.array_equal(amount, prob[..., 0]*conditional), amount.size)
            for name, x in [('R2', amount), ('R2_conditional_amount', conditional)]:
                a.check(name+split+'_positive_finite', np.isfinite(x).all() and (x >= 0).all(), x.size)
                extra_qc.append(dict(model=name, split=split, values=int(x.size), minimum=float(x.min()), maximum=float(x.max()), nonfinite=int((~np.isfinite(x)).sum()), negative=int((x<0).sum()), status='VERIFIED'))
            for variant, original in [('C0_raw', paths[0]), ('C1_frozen', paths[1]), ('C_selected', None)]:
                p = a.phase('phase2c')/f'probabilities/{variant}__{split}.npy'
                a.payload('phase2c', p.relative_to(a.phase('phase2c')).as_posix())
                other = original or a.phase('phase2c')/f'probabilities/C8_project_raw__{split}.npy'
                a.check(variant+split+'_byte_binding', sha(p) == sha(other), 1)
    a.table('conditional_amount_qc', extra_qc)
    for n in ['calibration_role_audit.csv', 'frozen_decision_policies.csv']:
        a.track(OLD/n)
        shutil.copyfile(a.root/OLD/n, a.out/('prior_'+n))
    return catalogue, qcs


def support_audit(a, cfg):
    canonical = a.root/CANONICAL
    a.track(canonical/'manifest.json')
    for n, r in read(canonical/'manifest.json')['files'].items():
        a.track(canonical/n, r['sha256'], role='canonical')
    schema = read(canonical/'schema.json')
    a.check('rain_unit_interval', schema['units'][4] == 'mm/6h' and schema['timestep_hours'] == 6 and schema['shape'][1:] == [7, 6, 3] and not schema['operational_replay'], 1)
    frame = pd.read_parquet(canonical/'windows.parquet')
    frame = frame[(frame.L == 28) & (frame.H == 60)].sort_values('origin_hour')
    oldfold = a.df('phase5a1', 'oof_fold_registry.csv')
    a.payload('phase5a1', 'oof_prediction_manifest.csv')
    a.check('existing_OOF_point_only', set(a.df('phase5a1', 'oof_prediction_manifest.csv').model) == {'B2_OOF', 'TCN_s20261122', 'TCN_s20261123', 'TCN_s20261124', 'TCN_mean'}, 20)
    registries, indices, support, boundaries, p0rows, adapters = [], [], [], [], [], []
    with mapped(canonical/'states.npy') as states, mapped(canonical/'valid_hour.npy') as times, mapped(canonical/'qc.npy') as qc:
        a.check('all_canonical_required_windows', validate_windows(states, times, qc, frame) == len(frame), len(frame))
        for year in cfg['outer_years']:
            roles = planned_roles(year, frame)
            old = oldfold[(oldfold.fold_id == f'OOF_{year}') & (oldfold.role == 'outer_predict')].iloc[0]
            outer = roles['outer_evaluation']
            a.check(f'{year}_matches_point_OOF_origins', origin_identity(outer.origin_hour.to_numpy()) == old.cohort_hash, len(outer))
            for left, right in zip(ROLES[:-1], ROLES[1:]):
                boundaries.append(dict(fold=year, before=left, after=right, **role_boundary(int(roles[left].origin_hour.max()), int(roles[right].origin_hour.min())), status='VERIFIED'))
            fit = roles['base_fit']
            p0ix = np.unique((fit.origin_index.to_numpy()[:, None] + np.arange(1, 61)).ravel())
            p0hour = times[p0ix]
            a.check(f'{year}_P0_prefix_labels', int(p0hour.max()) < int(roles['base_tune'].origin_hour.min()), len(p0ix))
            pd.DataFrame(dict(state_index=p0ix, valid_hour=p0hour)).to_parquet(a.out/f'sources/p0_prefix_{year}.parquet', index=False)
            dt = pd.to_datetime(p0hour, unit='h', utc=True)
            for month in range(1, 13):
                for utc in [0, 6, 12, 18]:
                    n = int(((dt.month == month) & (dt.hour == utc)).sum())
                    p0rows.append(dict(fold=year, month=month, utc_hour=utc, unique_states_per_grid=n, eligible=n >= cfg['p0_min_unique_states'], status='VERIFIED'))
            for role, part in roles.items():
                origin = part.origin_hour.to_numpy(np.int64)
                oi = part.origin_index.to_numpy(np.int64)
                registries.append(dict(fold=year, role=role, origins=len(part), first_hour=int(origin.min()), last_hour=int(origin.max()), max_label_hour=int(origin.max()+360), origin_sha256=origin_identity(origin), model_status='PROPOSED_NOT_GENERATED', evidence_status='VERIFIED'))
                ix = part[['origin_hour', 'origin_index', 'x_start_index', 'y_start_index', 'y_end_index']].copy()
                ix['fold'] = year; ix['role'] = role; indices.append(ix)
                yi = oi[:, None] + np.arange(1, 61)
                rain = np.asarray(states[yi, 4]).reshape(len(oi), 60, 18)
                vh = times[yi]
                dates = pd.to_datetime(origin, unit='h', utc=True)
                seasons = np.array(['DJF' if m in [12, 1, 2] else 'MAM' if m < 6 else 'JJA' if m < 9 else 'SON' for m in dates.month])
                selections = [('pooled', 'all', np.ones(len(oi), bool), slice(None))]
                selections += [('origin_season', s, seasons == s, slice(None)) for s in ['DJF', 'MAM', 'JJA', 'SON']]
                selections += [('grid', str(g), np.ones(len(oi), bool), slice(g, g+1)) for g in range(18)]
                selections += [('origin_year', str(y), dates.year == y, slice(None)) for y in np.unique(dates.year)]
                selections += [('origin_month', str(m), dates.month == m, slice(None)) for m in range(1, 13)]
                for dimension, cell, om, grid in selections:
                    if not om.any():
                        continue
                    for group, (lo, hi) in GROUPS.items():
                        if dimension == 'origin_month' and group != 'all_6_360h':
                            continue
                        for row in label_support(rain[om, lo:hi, grid], origin[om], vh[om, lo:hi]):
                            support.append(dict(fold=year, role=role, dimension=dimension, cell=cell, lead_group=group, **row))
            # Tiny, past-only adapter probes; no fitted forecast or score.
            for L in cfg['history_candidates']:
                ix = outer.origin_index.to_numpy()[:2]
                x = features(states.reshape(len(states), 7, 18), times, ix, np.array([1, 60]), np.array([0, 17]), L)
                a.check(f'{year}_L{L}_adapter', x.shape == (2, len(feature_names(L))) and np.isfinite(x).all(), x.size)
                adapters.append(dict(fold=year, L=L, rows=2, features=x.shape[1], feature_names=json.dumps(feature_names(L)), feature_sha256=__import__('hashlib').sha256(x.astype('<f8').tobytes()).hexdigest(), max_history_hour=int(times[ix].max()), minimum_lead=6, maximum_lead=360, status='VERIFIED'))
        # Frozen stream origin/reference binding independently checked against canonical.
        for phase in ['phase2b', 'phase2c']:
            for split in ['train_diagnostic', 'validation', 'test']:
                name = f'predictions/origins_{split}.parquet'
                a.payload(phase, name)
                pf = pd.read_parquet(a.phase(phase)/name)
                a.check(phase+split+'_origin_identity', np.array_equal(times[pf.origin_index.to_numpy()], pf.origin_hour), len(pf))
                suffix = f'reference_{split}.npy'
                candidates = list(a.phase(phase).glob('**/'+suffix))
                if len(candidates) != 1:
                    raise ValueError('Ambiguous/missing original reference ' + phase+split)
                rp = candidates[0]; a.payload(phase, rp.relative_to(a.phase(phase)).as_posix())
                with mapped(rp) as ref:
                    for j in range(0, len(pf), 32):
                        ii = pf.origin_index.to_numpy()[j:j+32, None] + np.arange(1, 61)
                        expected = np.asarray(states[ii]).reshape(len(ii), 60, 7, 18)
                        # Original baseline contract is [origin,lead,target,grid].
                        a.check(phase+split+f'_reference_{j}', np.array_equal(ref[j:j+32], expected), expected.size)
    pd.concat(indices, ignore_index=True).to_parquet(a.out/'fold_origin_indices.parquet', index=False)
    a.table('fold_registry', registries); a.table('purge_checks', boundaries)
    a.table('P0_unique_state_support', p0rows); a.table('feature_adapter_checks', adapters)
    table = a.table('rain_support', support)
    eligibility = []
    for row in table[(table.role == 'calibration_fit') & (table.dimension == 'pooled') & (table.lead_group == 'all_6_360h') & (~table.event.isin(['exact_zero', 'trace']))].to_dict('records'):
        for method, rules in cfg['calibration_support'].items():
            eligibility.append(dict(fold=row['fold'], event=row['event'], method=method, label_support_eligible=support_eligible(row, rules),
                                    unique_probability_support='NOT_AVAILABLE: predictions not generated', executable_eligibility='PROPOSED_RUNTIME_CHECK',
                                    fallback='Platt then identity' if method == 'isotonic' else 'identity', rules=json.dumps(rules), **{k: row[k] for k in ['positive_cases', 'negative_cases', 'positive_origin_days', 'negative_origin_days', 'positive_valid_days', 'negative_valid_days']}))
    a.table('calibrator_eligibility', eligibility)
    return table, pd.DataFrame(registries)


def planning_tables(a, cfg, folds):
    candidates = [
        ('P0', 'Prefix empirical probability/full empirical CDF', 'Unique fit-label states; month/hour/grid -> hour/grid -> grid', 'none', 'BS/BSS; CRPS only complete empirical CDF'),
        ('P1', 'Frozen R1/Phase2C replay', 'Existing physical L4 features; exposed 2024/2025-26 only', 'none; no new selection', 'BS/reliability/event diagnostics; separate replay cohort'),
        ('P2', '4 direct exceedance binary heads', 'All7 past-state variables, L4 or L28 + trailing statistics + known calendars/grid/lead', 'binary logloss', 'BS/BSS/AP/AUC/reliability'),
        ('P3', 'Y>0 binary + positive conditional mean gamma', 'Same pure historical features; includes trace positive amounts', 'binary logloss; positive exponential NLL y/mu+log(mu)', 'Point amount MAE/RMSE/Bias/events; support/trace'),
        ('P4', '3 unconditional-on-event conditional-on-features quantile heads', 'Same features; all labels including zero', 'pinball .1/.5/.9', 'Pinball; weak/strict coverage; P10-P90 interval'),
        ('P5', 'Zero-inflated exponential full CDF', 'Shared calibrated P3 pi, positive mean mu; shape=1 fixed', 'no additional fits', 'CRPS/Brier/quantile coherence; tail adequacy not assumed')]
    a.table('candidate_matrix', [dict(candidate=p, definition=d, features=f, selection_loss=l, metrics=m, status='PROPOSED', horizon='6..360h', cohort='Exact same fold origins/18 grids/interval', seed=cfg['future_seed']) for p,d,f,l,m in candidates])
    a.table('configuration_comparison', [dict(L=L, features=7*L+40, leaves=15, depth=6, lambda_l2=5, maximum_rounds=240, seed=cfg['future_seed'], cohort='Common L28/H60', status='PROPOSED_NOT_FIT') for L in cfg['history_candidates']])
    metrics = [
        ('Brier', 'mean((p-I(Y>=q))^2)', '1', 'lower', 'none'), ('Brier_skill', '1-BS_model/BS_P0', '1', 'higher', 'BS_P0=0'),
        ('ROC_AUC', 'P(score_positive>score_negative)+0.5*P(tie)', '1', 'higher', 'single class'),
        ('AP', 'sum_k (Recall_k-Recall_(k-1))*Precision_k; grouped probability ties', '1', 'higher', 'no positives; report prevalence; not trapezoidal PR-AUC'),
        ('ECE', 'sum_b n_b/N*abs(mean(p_b)-mean(event_b));10 fixed equal-width bins', '1', 'lower', 'empty bins remain unavailable; p=1 in final bin'),
        ('calibration_intercept_slope', 'diagnostic logistic event ~ intercept+slope*logit(clipped p)', '1', 'intercept0/slope1 reference', 'separation/constant p/single class/support failure; diagnostic only, never fit evaluation calibrator'),
        ('sharpness', 'probability histogram counts per fixed reliability bin', 'cases', 'descriptive', 'empty cohort'),
        ('MAE', 'mean(abs(f-y))', 'mm/6h', 'lower', 'no valid cases'), ('RMSE', 'sqrt(mean((f-y)^2))', 'mm/6h', 'lower', 'no valid cases'), ('Bias', 'mean(f-y)', 'mm/6h', 'signed; positive overforecast', 'no valid cases'),
        ('POD', 'H/(H+M)', '1', 'higher', 'H+M=0'), ('FAR', 'F/(H+F)', '1', 'lower', 'H+F=0'), ('CSI', 'H/(H+M+F)', '1', 'higher', 'H+M+F=0'),
        ('ETS', '(H-Hrandom)/(H+M+F-Hrandom); Hrandom=(H+M)*(H+F)/N', '1', 'higher', 'denominator0'),
        ('pinball', 'mean((alpha-I(y<Qalpha))*(y-Qalpha))', 'mm/6h', 'lower', 'no valid cases'),
        ('quantile_coverage', 'mean(y<Qalpha) and mean(y<=Qalpha), separately', '1', 'descriptive vs alpha; atom can span alpha', 'no valid cases'),
        ('interval_coverage_width', 'mean(Q.1<=y<=Q.9); mean(Q.9-Q.1)', '1; mm/6h', 'joint calibration/sharpness, not width alone', 'crossed/unavailable quantiles'),
        ('CRPS_ZIE', 'y+2*pi*mu*expm1(-y/mu)+pi^2*mu/2', 'mm/6h', 'lower', 'invalid CDF parameters/reference'),
        ('CRPS_empirical', 'mean|x_i-y| - sum_i(2*i-n-1)*sort(x)_i/n^2; i=1..n', 'mm/6h', 'lower', 'no complete empirical CDF'),
        ('crossings', 'count(any(diff probabilities>0)) or count(any(diff quantiles<0))', 'cases', 'zero is coherent, not proof of skill', 'missing cohort'),
        ('cost_loss', '(C*(H+F)+L*M)/N; normalized L=1; L/C=1,5,10,20 hypothetical', '1', 'lower', 'not an agronomic or real economic threshold'),
        ('support_fraction', 'positive_cases/N', '1', 'descriptive', 'N=0'),
    ]
    a.table('metric_dictionary', [dict(metric=n, formula=f, unit=u, direction=s, unavailable_rule=r, aggregation='Paired cohort, fold/lead/group/origin-year/month/calendar-season/grid; no iid claim', status='PROPOSED; CRPS math verified by synthetic tests') for n,f,u,s,r in metrics])
    a.table('model_comparison', [dict(candidate=p, metric='new probabilistic skill', value=None, status='NOT_AVAILABLE', reason='No Phase6B training/evaluation executed', cohort='Planned chronological support') for p,*_ in candidates])
    rqs = [
        ('RQ1','P0/P1/P2','BS/BSS/AP','probability_lead.csv; 01_brier_skill.png'),
        ('RQ2','P2 raw/Platt/isotonic with raw/PAVA arms','BS/reliability/ECE/slope','calibration.csv; 02_reliability.png'),
        ('RQ3','P3 vs own point M0/DailyPersistence/prefix amount climatology','MAE/RMSE/Bias/contingency/intensity','amount_events.csv; 03_tradeoffs.png'),
        ('RQ4','P4 raw/rearranged','pinball/strict+weak coverage/width','quantiles.csv; 04_coverage.png'),
        ('RQ5','P5 vs P0 complete empirical CDF','CRPS/derived probabilities/quantiles/trace','distribution.csv; 05_crps.png'),
        ('RQ6','all compatible pairs','per-fold/lead/year/month/grid/calendar-season effects','stability.csv; 06_stability.png'),
        ('RQ7','P2 fixed0.5/independent CSI/nested-OR/cost-loss','H/M/F/C POD/FAR/CSI/ETS/declared utility','policy_trials.csv; 07_policy.png')]
    a.table('thesis_experiment_matrix', [dict(research_question=q, models=m, metric=k, tables_figures=t, hyperparameters='config.json fixed two histories, one seed', features='7-channel history only; no forecast inputs', horizon='6..360h', roles='base_fit/base_tune/calibration_fit/calibration_selection/policy_selection/outer_evaluation', baseline='P0 prefix; compatible frozen point baseline only', statistical_test='paired origin-calendar blocks30/60 days,2000 reps; nominal unadjusted', gate='No winner from outer errors; no operational claim; report non-improvements', reproducibility='raw predictions/reference/keys/masks/cohort SHA/weights/trials/calibrators/selection locks/replicates/PNG+sourceCSV+code', status='PROPOSED') for q,m,k,t in rqs])
    outer = int(folds[folds.role == 'outer_evaluation'].origins.sum())
    projected_values = outer*60*18*(6*4 + 6 + 5)  # 6 probability banks, 2x3 quantiles, five scalar streams.
    canonical_bytes = sum(v['bytes'] for k,v in a.inputs.items() if v['role'] == 'canonical')
    a.table('resource_budget', [
        dict(item='base_fit_cap', value=72, unit='fits', status='PROPOSED', basis='4folds*2histories*9heads; no tune-refit'),
        dict(item='boosting_round_cap', value=17280, unit='rounds', status='PROPOSED', basis='72*240 maximum, early stopping may reduce'),
        dict(item='calibrator_fit_cap', value=40, unit='fits', status='PROPOSED', basis='4folds*5events*2methods; support-gated, global only'),
        dict(item='canonical_hashed_bytes', value=canonical_bytes, unit='bytes', status='VERIFIED', basis='Exact immutable canonical files; package allowlist not yet constructed'),
        dict(item='outer_array_lower_budget', value=projected_values*4, unit='bytes', status='PROPOSED', basis='Measured origin count *60*18*35 scalar float32 planes; excludes calibration role arrays/headers'),
        dict(item='working_disk_reserve', value=canonical_bytes + projected_values*4*6 + cfg['future_resources']['safety_bytes'], unit='bytes', status='PROPOSED', basis='Canonical +6x outer array allowance for other roles/staging/checkpoint/export +4GiB; executable preflight must recompute actual package/stage needs'),
        *[dict(item=k, value=v, unit=k.split('_')[-1], status='PROPOSED', basis='Gate requirement, not measured peak/runtime') for k,v in cfg['future_resources'].items() if k != 'safety_bytes'],
        dict(item='actual_runtime_peak', value=None, unit='bytes/seconds', status='NOT_AVAILABLE', basis='Phase6B not run')])
    exposure = [
        ('R1','train<=2023; select Q1 2024; sigmoid fit Q2; policy H2', 'Final trained streams, not chronological probability OOF'),
        ('R2','same R1 exposure + gamma tuning Q1 2024', 'p(Y>=.1)*E[Y|Y>=.1]; trace omitted, not P(Y>0), not full CDF'),
        ('R3','unconditional quantile heads selected Q1 2024', '.1/.5/.9/.95 finite quantiles, not full distribution'),
        ('Phase2C','calibration fit Q2; calibration selection Q3; decision Q4 2024', 'Selected C8_project_raw; P1_selected and P3_selected retained as different decision arms'),
        ('Point OOF','2020-2023 point replicas accepted Phase5A.2', 'No probability/quantile OOF; 2023 base errors viewed'),
        ('New OOF plan','2020-2023 retrospective; new heads/calibration required', 'No generated predictions; protocol influenced by prior research'),
        ('2024/final historical test','2024 selection-exposed;2025-26 repeatedly viewed', 'Replay/exploratory only, not fresh blind confirmation')]
    a.table('selection_exposure', [dict(stream=s, exposure=e, limit=l, status='VERIFIED' if s != 'New OOF plan' else 'PROPOSED') for s,e,l in exposure])
    limits = [('new_skill','No new probabilistic experiment'), ('prospective','No unseen prospective holdout'), ('availability','ERA5 final available_at unknown; not operational replay'), ('independent_reference','ERA5 reanalysis, not independent stations'), ('rare_calibrator','Unique probability ties/fit separation unknown until new predictions'), ('distribution','Exponential tails a candidate assumption, not validated rainfall physics'), ('MOSV14','Prediction-generation lineage still blocked'), ('six_other_targets','No probabilistic models for 2t/2d/10u/10v/SSR/STR in this rain-priority plan'), ('runtime','No measured Phase6B walltime/true peak'), ('failed_scientific_trials','Not run; historical missing attempts cannot be assigned zero'), ('seven_targets','All7 historical channels retained as input and roadmap; rain-only outputs do not complete Phase6')]
    a.table('limitations', [dict(item=k, reason=v, status='NOT_AVAILABLE') for k,v in limits])
    phases = [('0','Data Audit','COMPLETED'),('1','ERA5 Surface Dataset','COMPLETED'),('2','LightGBM','COMPLETED offline'),('2B','Rain/SSR','COMPLETED offline'),('2C','Rain Policy/Calibration','COMPLETED offline'),('3','Surface TCN','COMPLETED offline'),('3B','ECMWF RAW/AI; MOSV14 lineage','COMPLETED offline RAW/AI; MOSV14 BLOCKED'),('4A','Multi-level readiness','COMPLETED'),('4A.1','ERA5 pressure pilot','PAUSED_WAITING_FOR_CDS'),('4B','Multi-level Kaggle training','PENDING DATA'),('4C','Aurora','CONDITIONAL NO-GO'),('5A','Correction readiness','COMPLETED'),('5A.1','OOF generation','ACCEPTED research'),('5A.2','OOF acceptance','COMPLETED'),('5B','Bias/residual correction','COMPLETED offline, mixed'),('5C','Final transfer','COMPLETED offline, no blanket benefit'),('6A','Probabilistic readiness','CURRENT data/contract audit'),('6B','Probabilistic Kaggle experiments','NOT STARTED'),('7','Full RAW/MOSV14/AI benchmark','PLANNED'),('8','Initial analysis/ERA5T/MLOps/retraining/self-host','PLANNED')]
    a.table('roadmap', [dict(phase=p, content=c, status=s) for p,c,s in phases])


def render(out, destination=None):
    """Reproducible data-only support plots; no forecast result curves."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out = Path(out); dest = Path(destination) if destination else out/'figures'
    dest.mkdir(parents=True, exist_ok=True)
    support = pd.read_csv(out/'rain_support.csv')
    s = support[(support.role == 'outer_evaluation') & (support.dimension == 'pooled') & (support.lead_group == 'all_6_360h')]
    idx = []
    fig, ax = plt.subplots(figsize=(10, 5.5), layout='constrained')
    z = s[s.event.isin(['exact_zero','trace','ge0.1'])].pivot(index='fold', columns='event', values='positive_fraction')
    z[['exact_zero','trace','ge0.1']].plot.bar(stacked=True, ax=ax, color=['#6b7280','#e4b24c','#3273a8'])
    ax.set(title='Rain reference composition — planned outer evaluation', xlabel='Retrospective outer year', ylabel='Fraction of origin × lead × grid cases (1)', ylim=(0,1))
    ax.tick_params(axis='x', rotation=0); ax.legend(['Exact zero','Trace (0, 0.1)','Rain ≥0.1 mm/6h'], loc='upper left', bbox_to_anchor=(1,1), fontsize=8)
    fig.suptitle('Phase6A | ERA5 surface 6h v1 | model NOT_AVAILABLE', fontsize=11)
    fig.savefig(dest/'01_reference_composition.png', dpi=300); plt.close(fig)
    idx.append(dict(file='01_reference_composition.png', source='rain_support.csv', caption='Canonical labels only, all60leads/18grids; repeated overlapping cases are not independent storms. Exact zero + trace + >=.1 partitions all cases.', split='planned outer_evaluation', unit='fraction', dpi=300))
    fig, ax = plt.subplots(figsize=(10,6.5))
    fig.subplots_adjust(left=.12, right=.97, bottom=.29, top=.85)
    c = support[(support.role == 'calibration_fit') & (support.dimension == 'pooled') & (support.lead_group == 'all_6_360h') & support.event.isin(['gt0','ge0.1','ge1','ge5','ge10'])]
    labels=['gt0','ge0.1','ge1','ge5','ge10']
    display_labels=['Y > 0','Y ≥ 0.1','Y ≥ 1','Y ≥ 5','Y ≥ 10']
    for fold, f in c.groupby('fold'):
        ax.plot(display_labels, f.set_index('event').loc[labels, 'positive_origin_days'], marker='o', label=str(fold))
    ax.axhline(30, color='#b84639', linestyle='--', label='Platt minimum: 30 positive origin days')
    ax.axhline(60, color='#6b7280', linestyle=':', label='Isotonic minimum: 60 positive origin days')
    ax.set(title='Calibration label support — global event heads', xlabel='Rain event threshold (mm/6h)', ylabel='Distinct origin days with any positive case (days)')
    ax.legend(fontsize=8, title='Outer fold / support guards', ncol=2, loc='upper center', bbox_to_anchor=(.5,-.16)); fig.suptitle('Phase6A | ERA5 surface 6h v1 | model NOT_AVAILABLE', fontsize=11, y=.98)
    fig.savefig(dest/'02_calibration_support.png', dpi=300); plt.close(fig)
    idx.append(dict(file='02_calibration_support.png', source='rain_support.csv', caption='Legend years denote outer folds; calibration_fit is Apr16-Jun30 of the previous year, with15-day label tail. Label support only; eligibility also needs negative cases/days, valid days and isotonic unique predictions. Days are not independent storms.', split='planned calibration_fit', unit='days', dpi=300))
    fig, ax = plt.subplots(figsize=(10,6.5))
    fig.subplots_adjust(left=.12, right=.97, bottom=.29, top=.85)
    for fold, f in c.groupby('fold'):
        ax.plot(display_labels, f.set_index('event').loc[labels, 'positive_valid_days'], marker='o', label=str(fold))
    ax.axhline(20, color='#b84639', linestyle='--', label='Platt: minimum 20 positive valid days')
    ax.axhline(40, color='#6b7280', linestyle=':', label='Isotonic: minimum 40 positive valid days')
    ax.set(title='Calibration label support at verification time', xlabel='Rain event threshold (mm/6h)', ylabel='Distinct valid days with any positive case (days)')
    ax.legend(fontsize=8, title='Outer fold / support guards', ncol=2, loc='upper center', bbox_to_anchor=(.5,-.16)); fig.suptitle('Phase6A | ERA5 surface 6h v1 | model NOT_AVAILABLE', fontsize=11, y=.98)
    fig.savefig(dest/'03_calibration_valid_days.png', dpi=300); plt.close(fig)
    idx.append(dict(file='03_calibration_valid_days.png', source='rain_support.csv', caption='Outer-fold labels refer to calibration_fit in the previous year. Valid-day support exposes overlap from15-day forecasts. Three folds fail20-day Platt support at10mm; isotonic needs40 days and other guards. Days are not independent storms.', split='planned calibration_fit', unit='days', dpi=300))
    return [dict(**r, source_sha256=sha(out/r['source']), dataset='era5_surface_6h_v1_20261121', model_version='NOT_AVAILABLE') for r in idx]


def reports(a, cfg, qcrows, support, folds):
    pooled = support[(support.role == 'calibration_fit') & (support.dimension == 'pooled') & (support.lead_group == 'all_6_360h') & (support.event == 'ge10')]
    eligibility = pd.read_csv(a.out/'calibrator_eligibility.csv')
    calendar = folds.copy()
    for k in ['first_hour', 'last_hour', 'max_label_hour']:
        calendar[k+'_UTC'] = pd.to_datetime(calendar[k], unit='h', utc=True).astype(str)
    a.table('chronology_calendar', calendar)
    a.table('processing_metrics', [
        dict(metric='frozen_probability_quantile_arrays', numerator=len(qcrows), denominator=len(qcrows), value=len(qcrows), unit='arrays', source='frozen_array_qc.csv', status='VERIFIED'),
        dict(metric='cached_scalar_values_QC', numerator=sum(x['values'] for x in qcrows), denominator=sum(x['values'] for x in qcrows), value=sum(x['values'] for x in qcrows), unit='related scalar values', source='frozen_array_qc.csv', status='VERIFIED'),
        dict(metric='planned_outer_origins', numerator=int(folds[folds.role == 'outer_evaluation'].origins.sum()), denominator=int(folds[folds.role == 'outer_evaluation'].origins.sum()), value=int(folds[folds.role == 'outer_evaluation'].origins.sum()), unit='origins, not independent storms', source='fold_registry.csv', status='VERIFIED'),
        dict(metric='label_eligible_calibrators', numerator=int(eligibility.label_support_eligible.sum()), denominator=len(eligibility), value=float(eligibility.label_support_eligible.mean()), unit='fraction of proposed method/event/fold cells', source='calibrator_eligibility.csv', status='VERIFIED'),
        dict(metric='new_fitted_models', numerator=0, denominator=None, value=0, unit='models', source='Readiness-only execution', status='VERIFIED')])
    methods = '''# Phase6A - methods and data contract

Report date: **23 November2026, Asia/Saigon**. **VERIFIED** scope: read-only
hashes, metadata, complete cached-array QC, canonical label support and small
past-only feature probes. No estimator fit or new forecast-loss evaluation runs
locally. The report environment differs from historical Kaggle environments.
Input hashes retain canonical states, masks and raw lineage without copying raw
GRIB or211M OOF rows. Fold indices and unique P0 state indices reproduce counts.

## Identity, units and QC

Origin is the last historical state. Valid time=origin+lead, lead6..360h. Actual
issue/served time and available_at are NOT_AVAILABLE. ERA5 final supports a
retrospective perfect-initial-condition experiment, not operational replay.
Rain is already mm/6h over(valid-6h,valid]; do not multiply by1000 again.
The exact18-grid layout is6 latitudes x3 longitudes, latitude-major, per schema.
No rounding coordinates, regridding, filling or clipping.

All common L28/H60 windows are rechecked for6h continuity, complete7-channel
finite/QC states, past-only history and exact origin indices. Canonical references
for Phase2B/2C are compared bit-exact across all saved splits. Zero, trace(0,.1)
and Y>=.1 partition labels; Y>0 includes trace and differs from Y>=.1.
Counts are correlated origin xlead xgrid cases, not independent storms. Positive
and negative days may overlap. Calendar DJF/MAM/JJA/SON do not establish local
climate seasons. Support is stratified by role, lead-group, origin-year/month,
calendar-season and grid; no error-based filtering.

## Features and chronological roles

PROPOSED trees use all7 physical past-state fields, L4/L28, trailing mean/min/
max/std, and known lead/grid/calendar:68/236 features. No tree scaler, Gold,
TIGGE, MOS, own/future forecasts or soil. Future observations are labels only.
Known valid-time calendars are permitted; accumulations end no later than origin.
L4 instantaneous states span18h and their oldest accumulation extends to24h
before origin; L28 spans162h and its accumulation history extends to168h.
Tiny adapter tests change future values and require identical inputs. Any future
scaler requires a protocol revision and unique fit-state identities, not a scaler
selected using2024. All required windows share L28/H60 eligibility.

For outer yearY: fit before Jan1(Y-1); tune Jan16-Mar31(Y-1); calibration fit
Apr16-Jun30; calibration selection Jul16-Sep30; policy selection Oct16-Dec31;
outer evaluation Jan16-Dec31(Y). Every previous max label must precede the next
first origin. Observed history overlap and cross-fold prefix reuse are disclosed;
folds are not independent. No refit after tuning. New probability/quantile OOF is
NOT_GENERATED. Existing point OOF is only a lineage-safe comparator and has a
different base training prefix; comparisons are not architecture-only or
compute-matched.2023 base errors,2024 and2025-26 have already been inspected.
Frozen R1/2C replay belongs only to compatible exposed final periods, never
merged with new prefix OOF to select a winner or called fresh confirmation.

P0 empirical climatology/CDF uses unique canonical fit-label states, not repeated
origin-lead labels. Hierarchy month/hour/grid -> hour/grid -> grid, minimum20
unique states. All event thresholds share membership for coherence. Insufficient
grid fallback fails closed. Preserve full empirical values/counts for full-CDF
CRPS. Phase6A stores indices/support, not a fitted climatology.

## Metric references

Definitions, units, signs and unavailable-denominator rules are in
metric_dictionary.csv. Proper scoring rules: [Gneiting & Raftery2007](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf).
Calibration cannot be assessed through ECE alone; see [scikit-learn calibration](https://scikit-learn.org/stable/modules/calibration.html).
AP uses weighted recall increments, distinct from trapezoidal PR-AUC:
[official AP definition](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html).
Objectives were checked against [LightGBM4.6 parameters](https://lightgbm.readthedocs.io/en/v4.6.0/Parameters.html).
The small grid is a locked proposal, not an assertion of optimal parameters.
'''
    protocol = '''# Phase6B ? locked probabilistic research protocol

**PROPOSED, not an executable handoff.** No new forecasts or scores have been
produced. Config, candidate and thesis matrices bind this protocol. Mathematical
unit fixtures verify software/CDF identities, not meteorological skill.

## Candidate budget and selection

One seed20261123; histories L4/L28; common L28/H60 support; 9 heads per history
per fold, 4 folds: at most72 model fits and17,280 boosting rounds. Each fit has
max240 rounds and early stopping20. No after-tuning refit. Nine heads comprise
four binary exceedances (.1/1/5/10), a separate Y>0 binary head, a positive-only
conditional-mean gamma head, and unconditional-on-event quantiles .1/.5/.9.
P95 is not registered in this new grid. P5 shares P3 heads; no extra dispersion fit.

Uniform sampling without replacement, natural prevalence: at most180k fit and40k
tune cases. Positive amount sampling uses Y>0 including trace. No class weighting
or oversampling. Seed for each fold/head/history/role is base seed plus stable
SHA256 key modulo2^31, never Python hash. Record actual sampled keys and counts.
Objective selection on base_tune only: binary logloss, positive exponential NLL
`y/mu+log(mu)` for mean, pinball for quantiles. Loss ties within1e-12 prefer L4,
then earlier stopping iteration. Save every trial, failures, curves and selection.

Base classifiers require at least100 positive/negative cases and30 positive/
negative origin-days; otherwise use P0 event probability. Amount requires100
positive cases and30 positive origin-days; otherwise prefix positive mean, and
fail closed if no positive prefix support. Recheck these after sampling. These
are PROPOSED engineering safeguards, not agronomic thresholds or guarantees of
sampling independence. Do not transfer full-role support to sampled fits silently.

## Calibration and decisions

Fit global calibrators per event on calibration_fit, separate from base fit/tune.
At most40 fits: 4 folds x5 events x2 methods. Platt has positive slope, clipped
logit epsilon1e-7. Isotonic needs all case/day guards in config and at least20
unique predicted probability values. Label counts alone do not verify the latter.
Isotonic failure/insufficient support -> eligible Platt -> identity. Record
fallback reason and separation/constant-score failures. No per-grid/lead fits.

Preserve raw, Platt and isotonic banks, each before/after equal-weight descending
PAVA. Select the coherent bank using mean four-threshold Brier/P0 ratio on
calibration_selection; tie1e-12 prefers raw, Platt, isotonic in that order. If a
P0 denominator is zero, mark unavailable and retain uncalibrated fallback rather
than rank a silently altered subset. Select Y>0 calibration separately by its
Brier/P0 ratio; never substitute Y>=.1. Quantile raw and sorted/nonnegative arms
remain separate. No outer-error selection of projection or calibration.

Policy selection alone chooses threshold-specific cutoff from the fixed config
grid by CSI, tie fewer false alarms then higher cutoff. Preserve fixed0.5,
independent decisions, and nested-OR `d_j = OR_{k>=j}(p_k>=c_k)` as separate arms.
Do not apply the overly restrictive cumulative-max cutoff rule from Phase2B.
Require Platt-style class/day support for policy selection, else fixed0.5 with
unavailable selection reason. Coherent probabilities do not require nondecreasing
cutoffs. Cost-loss sensitivity L/C=1,5,10,20, L=1, is hypothetical research utility;
choose decisions using policy_selection and compare always/never alert. It is
not a real farm cost or a new warning threshold.

## Full distribution and zero atom

P3 point mean is `pi*mu`, where pi=P(Y>0), mu=E[Y|Y>0]. Unlike old R2, trace is
included. P5 is a zero-inflated exponential with positive shape fixed to1:

- F(x)=0 for x<0; F(x)=1-pi*exp(-x/mu) for x>=0; mu>0, pi in[0,1].
- Atom at0 is1-pi. For q>0, P(Y>=q)=pi*exp(-q/mu); P(Y>=0)=1 differs from pi.
- Trace mass is pi*(1-exp(-.1/mu)).
- Qalpha=0 if alpha<=1-pi; otherwise -mu*log((1-alpha)/pi).
- CRPS = y+2*pi*mu*expm1(-y/mu)+pi^2*mu/2, y>=0.

The analytic score follows E|X-y|-.5E|X-X'|. Synthetic quadrature tests integrate
the complete CDF, including the zero atom. **VERIFIED** mathematical validity
requires passing tests; tail adequacy remains NOT_AVAILABLE until experiment.
Exponential tails are a deliberately simple candidate assumption, not validated
rain physics. Gamma regression objective supplies a conditional mean, not a
fitted gamma dispersion or a justified full gamma CDF. Finite R1 exceedances and
R3 quantiles do not supply full-distribution CRPS. P0 complete empirical CDF is
a valid comparator only with its full support/counts retained.

## Evaluation and uncertainty on Kaggle

Identity=(experiment,model_version,origin,valid_time,lead,target,lat,lon,interval),
with event threshold, quantile alpha or distribution-parameter axes as applicable.
All18 grids stay with an
origin. References are exact canonical float64; probabilities/quantiles/scalars
are float32 with explicit event/alpha/unit contracts. No regrid, fill, rounding
coordinates, error-based case dropping or modification of frozen predictions.
Amount comparators: accepted prefix-safe point OOF M0, DailyPersistence and P0
prefix amount climatology on the same cohort. Frozen final R1/2C replay uses
separate compatible exposed final periods, not the new OOF cohort.

Evaluate by target, individual lead, four lead groups, origin-year/month,
calendar-season and grid. Rain amount bins [0,.1),[.1,1),[1,5),[5,10),>=10, plus
zero/trace checks. Store H/M/F/C and all contingency metrics; no-warning FAR is NA.
ROC-AUC single-class, AP no-positive, empty reliability bins, zero skill
reference denominator and invalid calibration slope/intercept are NA with counts
and reasons. Reliability uses10 fixed equal-width bins, p=1 in final bin. Report
strict and weak quantile coverage because a zero atom can span alpha, inclusive
P10-P90 coverage and width. Evaluation calibration slope/intercept is diagnostic,
never a new calibration fit used to change outer predictions.

Paired calendar origin blocks30/60 days,2000 replicates,95% nominal intervals,
stable comparison-key seeds. Keep all grid/lead values of an origin in its block;
do not bridge calendar gaps or use iid row bootstrap. Primary Brier family is
4folds x4thresholds x4leadgroups=64 cells (selected P2 vs P0); P5 vs P0 CRPS is
16 cells. Calibration/amount/quantile/policy comparisons are secondary. Record
effects, block identities, seeds, replicates and undefined replicate counts.
Intervals are unadjusted; no confirmatory significance or p-values inferred
from CI signs. Cross-fold dependence and multiple comparisons remain explicit.
Report all non-improvements; rank compatible forecast types with their own
losses, not mean errors across incompatible units/tasks.

## Executable, resources and acceptance gates

RAM8GiB/4threads/6h session is a PROPOSED budget, not measured runtime. Byte
reserve uses actual origin counts and declared output shapes, but the executable
preflight must recompute actual package+staging+all-role predictions+checkpoints+
export duplication+safety after install. If insufficient, checkpoint/pause;
never drop leads/grid/seed or reduce scope silently. Resume the same RUN_ID and
hashes, verify committed stages. New independent experiments need new IDs.

Package allowlist includes canonical inputs, required baselines/replay/receipts
and pinned source, not the whole repository, .env or211M OOF Parquet. Trainer,
calibration runner, evaluator, bootstrap, notebook and importer are NOT_AVAILABLE
in Phase6A. Execution GO requires their tests, sealed input/manifest, prefix and
role guards, notebook and measured resource preflight. Preparation GO is not
execution approval.

Future trusted importer verifies safe extraction/path and bounded sizes, source/
result/input hashes, exact cohort/reference/units, all probability/quantile
contracts, unchanged baselines, fixed small reload fixtures, cleanup and
production/pilot guards; never execute downloaded Python/pickle. Keep raw
predictions for every arm, keys/reference/masks, sampled identities, weights,
calibrator knots/coefficients/fallbacks, trials/curves/locks, all metrics/NA reasons,
raw bootstrap, runtime/environment/failures, PNG>=300DPI, captions/source CSV and
render scripts. Full evaluation/bootstrap/scientific result rendering stays on
Kaggle. Local support plots are data-only; independent post-run review follows.
'''
    summary = f'''# Phase6A - readiness results and next-stage decision

Report date **23 November2026, Asia/Saigon**. Dataset `era5_surface_6h_v1_20261121`.

## Verified evidence

**VERIFIED**: {len(qcrows)} complete cached probability/quantile arrays,
{sum(x['values'] for x in qcrows):,} related scalar values, plus6 R2 amount arrays
in conditional_amount_qc.csv. These are not independent observations. Hashes,
manifests/receipts, text-weight feature names, alias bindings and canonical
references were checked. Raw crossing counts remain visible; coherence is not skill.

**VERIFIED**: {len(folds)} fold-role cohorts and
{int(folds[folds.role=='outer_evaluation'].origins.sum()):,} outer origins matching
accepted point-OOF support. All20 adjacent role boundaries have disjoint labels.
Required28-history/60-future windows cover18grid x7channels with valid timestamps,
finite data and QC. Zero/trace/wet categories reconcile. These are verified
indices for PROPOSED probability OOF; no new predictions were generated.

Old R2 computes P(Y>=.1)*E[Y|Y>=.1], excluding trace from its amount formula;
it is not P(Y>0). R3 finite quantiles do not identify a full CDF. Phase2C retains
selected C8_project_raw and distinct P1_selected/P3_selected policy arms.
Train_diagnostic is in-fit.2024 is selection/calibration/policy-exposed;2025-26
was repeatedly inspected. Declared no-test-selection metadata is not proof of
blind development. Accepted point OOF is not probability/quantile OOF.

## Rare-event label support

Calibration-fit event Y>=10mm/6h, by proposed outer fold:

{chr(10).join('- '+str(int(r.fold))+': '+str(int(r.positive_cases))+' positive cases; '+str(int(r.positive_origin_days))+' origin-days; '+str(int(r.positive_valid_days))+' valid-days.' for r in pooled.itertuples())}

**VERIFIED**: {int(eligibility.label_support_eligible.sum())}/{len(eligibility)}
method xevent xfold cells pass label-only support rules. Rain_support.csv retains
positive/negative cases and origin/valid days by lead/year/month/season/grid.
These overlapping cases/days are not independent storms. At10mm the first three
folds fail the20-positive-valid-day Platt guard; all four fail the40-day isotonic
guard. Do not relax these locked guards after inspecting support. Unique predicted
probability counts and separation remain NOT_AVAILABLE until new predictions
exist. Isotonic/Platt must recheck guards at runtime; pooled support never licenses
thousands of fragile cell-specific fits. Both calibration plots are data-only.

## Proposed experiment and limitations

**PROPOSED**: at most72 base fits and40 global calibrator fits, two histories,
one seed, prefix P0 and six separate roles. No new candidate is added from outer
errors. P5 full CDF/CRPS mathematical identities are checked with synthetic unit
fixtures, not real-data score results. Its exponential tail adequacy is unknown.
All7 weather variables remain historical inputs; probabilistic outputs for the
six non-rain variables are NOT_AVAILABLE in this rain-priority plan.

**VERIFIED coverage limitation:** the earliest base-fit role contains538 eligible
origins from2014 and1432 from2018. It has no2015-2017 origins. The first/last date
extent does not establish continuous training coverage; no windows bridge those
gaps. Per-year support is retained rather than treating missing years as zeros.

New Brier/pinball/CRPS gains, learning curves, prospective holdout, independent
station verification, actual available_at, Phase6B executable/package/notebook,
measured runtime/peak and MOSV14 generation lineage are **NOT_AVAILABLE**.
Model comparison has blank numeric cells with reasons. Phase5C amount-MAE gains
do not establish probability skill or heavy-rain detection. No learning curves
or new model metrics were invented. Limits and non-improvements from accepted
phases are retained in source snapshots rather than rewritten.

## Gates

**GO Phase6A** when validation, local unit tests, visual QA and manifest seal pass.
**GO Phase6B preparation**; **NO-GO execution currently**, until the executable
trainer/calibration/evaluator/importer, sealed notebook/input, adapter guards and
measured resource preflight pass. **NO-GO operational use, promotion, heavy-rain
warnings or blanket15-day skill claims**. Production MOSV14/RAG are unchanged;
CDS remains paused; no soil or acquisition. Full roadmap keeps4B pending data,
Aurora conditional NO-GO and Phase7/8 planned. Readiness completion does not
complete probabilistic forecasting for seven targets.

Engineering audit stops retain failed markers/logs and are distinct from
scientific trials that have not run. See engineering_attempts.csv and test logs.
Original raw data and sealed earlier phases are unchanged. Documentation encoding
was repaired in a report-only refresh from saved tables; separate source snapshots
and report_generation.json distinguish audit and reporting code versions.
'''
    for name, text in [('methods_report.md', methods), ('probabilistic_protocol.md', protocol), ('results_report.md', summary)]:
        (a.out/name).write_text(text, encoding='utf-8')
    (a.out/'handoff.md').write_text(f'''# Phase6A — bàn giao readiness

Ngày **23/11/2026, Asia/Saigon**. Đây là audit dữ liệu và khóa protocol,
không phải thí nghiệm dự báo mới.

- **VERIFIED:** {len(qcrows)} array probability/quantile ({sum(x['values'] for x in qcrows):,} giá trị liên quan),
  thêm 6 array R2 amount; {len(folds)} fold-role cohorts; {int(folds[folds.role=='outer_evaluation'].origins.sum()):,} outer origins khớp OOF.
- **VERIFIED:** {int(eligibility.label_support_eligible.sum())}/{len(eligibility)} ô phương pháp × event × fold qua label support.
  Tại ngưỡng 10 mm/6h, số valid days có mưa của bốn fold là {'/'.join(str(int(v)) for v in pooled.positive_valid_days)}.
  Ba fold đầu không đủ điều kiện Platt đã khóa; cả bốn không đủ isotonic.
  Đây không phải số trận mưa độc lập. Predictions/ties/separation còn phải kiểm.
- **PROPOSED:** tối đa 72 base fits và 40 calibrator fits; hai history,
  một seed, sáu role thời gian; chỉ chạy khoa học trên Kaggle.
- **NOT_AVAILABLE:** probability/quantile OOF mới, skill mới, runtime/peak,
  executable notebook/package, prospective holdout và actual available_at.

**GO Phase6A sau seal; GO chuẩn bị Phase6B. NO-GO chạy Phase6B hiện tại**
cho tới khi executable, sealed input/notebook, adapter tests và preflight đạt.
Không phải yêu cầu chạy lại Phase5C. Không training local, download, resume CDS,
thay MOSV14/RAG hoặc dùng soil. Không tuyên bố khả năng vận hành hay skill15 ngày.

Đọc `results_report.md` và `methods_report.md` cho bằng chứng; protocol mới ở
`probabilistic_protocol.md`. Các bảng trọng tâm: `candidate_matrix.csv`,
`selection_exposure.csv`, `fold_registry.csv`, `rain_support.csv`,
`calibrator_eligibility.csv`, `metric_dictionary.csv`, `thesis_experiment_matrix.csv`,
`resource_budget.csv` và `roadmap.csv`. `readiness_gates.json` là gate cuối.

Input hashes, source snapshots, test log và manifest khóa bằng chứng. `verify`
kiểm cả gói; `render --destination <new-directory>` tái tạo hình data-only từ CSV.
Figures và captions không phải forecast results. Bảy biến vẫn giữ trong roadmap;
plan ưu tiên mưa không tự hoàn tất xác suất cho sáu biến còn lại.
''', encoding='utf-8')
    write(a.out/'readiness_gates.json', dict(phase6a='GO_PENDING_FINAL_SEAL', phase6b_preparation='GO', phase6b_execution='NO_GO_EXECUTABLE_HANDOFF_NOT_AVAILABLE', operational='NO_GO', training_executed=False, acquisition=False, cds='PAUSED_WAITING_FOR_CDS'))


def build(root, out, config):
    if out.exists():
        raise FileExistsError('New run ID required; never overwrite audit evidence')
    (out/'sources').mkdir(parents=True)
    write(out/'RUN_INCOMPLETE.json', dict(status='RUNNING_READINESS_ONLY'))
    try:
        a = Readiness(root, out)
        before = protective_snapshot(root); write(out/'sources/protection_before.json', before)
        cfg = read(config); write(out/'config.json', cfg)
        for n in ['AGENTS.md', 'README.md', 'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
                  'configs/weather_ai_phase6a.json', 'pipelines/weather/probabilistic_readiness.py',
                  'tests/test_weather_ai_probabilistic_readiness.py', 'pipelines/weather/transfer_readiness.py',
                  'pipelines/weather/correction_readiness.py', 'training/weather_ai_baseline/experiment.py',
                  'training/weather_ai_phase2b/experiment.py', 'training/weather_ai_phase2c/experiment.py']:
            a.track(n, role='context/code_snapshot', snapshot=True)
        write(out/'environment.json', dict(at_utc=datetime.now(timezone.utc).isoformat(), report_date=cfg['report_date'], timezone='Asia/Saigon', python=sys.version, executable=sys.executable, platform=platform.platform(), command=sys.argv, packages={n: importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','matplotlib','pytest','lightgbm']}, scope='Local readiness environment, not previous Kaggle runtimes'))
        _, qcs = inventory(a)
        print('Frozen streams/weights/roles inspected', flush=True)
        support, folds = support_audit(a, cfg)
        print('Chronological support counted', flush=True)
        planning_tables(a, cfg, folds); reports(a, cfg, qcs, support, folds)
        physical_support(root, out)
        a.table('figure_index', render(out))
        a.check('production_pilot_unchanged', before == protective_snapshot(root), 1)
        a.table('validation_checks', a.checks)
        write(out/'input_hashes.json', a.inputs)
        record_report_generation(out, scope='Readiness build: saved count reports and unique-state physical QC; no fitting or forecast metric evaluation')
        print('AUDIT_BUILT_UNSEALED', len(a.checks), 'checks', flush=True)
    except Exception as exc:
        write(out/'failed_run.json', dict(status='FAILED', reason=str(exc), traceback=traceback.format_exc()))
        raise


def verify(root, out):
    manifest = read(out/'experiment_manifest.json')
    for name, record in manifest['files'].items():
        if sha(out/name) != record['sha256']:
            raise ValueError('Changed output: '+name)
    for name, record in read(out/'input_hashes.json').items():
        if record['role'] != 'context/code_snapshot' and sha(root/name) != record['sha256']:
            raise ValueError('Changed frozen input: '+name)
    if protective_snapshot(root) != read(out/'sources/protection_before.json'):
        raise ValueError('Protection guard changed')
    print('VERIFIED', len(manifest['files']), 'outputs;', len(read(out/'input_hashes.json')), 'inputs')


def physical_support(root, out):
    """Supplemental QC on unique states, never count repeated fold membership twice."""
    frame = pd.read_parquet(out/'fold_origin_indices.parquet')
    unique_origins = np.unique(frame.origin_index.to_numpy(np.int64))
    ix = np.unique((unique_origins[:, None]+np.arange(-27,61)).ravel())
    cfg = read(root/CANONICAL/'schema.json')
    with mapped(root/CANONICAL/'states.npy') as states, mapped(root/CANONICAL/'qc.npy') as qc:
        x = np.asarray(states[ix]).reshape(len(ix),7,18)
        q = np.asarray(qc[ix]).reshape(len(ix),7,18)
        rows = [dict(target=name, unit=cfg['units'][j], unique_states=len(ix), grid_points=18,
                     values=len(ix)*18, minimum=float(x[:,j].min()), maximum=float(x[:,j].max()),
                     nonfinite=int((~np.isfinite(x[:,j])).sum()), nonzero_qc=int((q[:,j]!=0).sum()),
                     negative=int((x[:,j]<0).sum()), status='VERIFIED',
                     negative_semantics='Signed allowed' if name in ['10u','10v','str'] else 'Physical support diagnostic')
                for j,name in enumerate(cfg['channels'])]
        pd.DataFrame(rows).to_csv(out/'canonical_physical_support.csv',index=False)
        write(out/'canonical_physical_pairs.json',dict(unique_required_states=len(ix), Td_greater_T=int((x[:,1]>x[:,0]).sum()),
              values_per_target=int(len(ix)*18), purpose='QC only; no reference masks or raw values modified'))
        flagged = np.argwhere(x[:,1]>x[:,0])
        with mapped(root/CANONICAL/'valid_hour.npy') as times:
            pd.DataFrame([dict(state_index=int(ix[i]),valid_hour=int(times[ix[i]]),grid=int(g),
                               latitude=cfg['latitude'][g//3],longitude=cfg['longitude'][g%3],
                               T_K=float(x[i,0,g]),Td_K=float(x[i,1,g]),difference_K=float(x[i,1,g]-x[i,0,g]),
                               status='VERIFIED_FLAG_NOT_MODIFIED') for i,g in flagged]).to_csv(out/'dewpoint_reference_flags.csv',index=False)
        (out/'physical_qc_notes.md').write_text(
            f'# Canonical physical QC\n\nVERIFIED: union of proposed role windows contains {len(ix):,} unique states, '
            f'{len(ix)*18:,} values per target. Finite/QC checks pass, and rain/SSR have no negative values. '
            f'There are {len(flagged)} Td>T reference flags; identities/values are in dewpoint_reference_flags.csv. '
            'Do not silently project, drop or reinterpret reference labels. Their meteorological/packing cause is NOT_AVAILABLE. '
            'Wind components and STR are signed; negative counts are not physical failures. '
            'This population is the new historical role-window union, not all final2024/2025-26 references.\n',encoding='utf-8')


def record_report_generation(out, scope):
    target = out/'sources/reporting_source/probabilistic_readiness.py'
    target.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(__file__, target)
    inputs = ['frozen_array_qc.csv','rain_support.csv','fold_registry.csv','calibrator_eligibility.csv','config.json']
    write(out/'report_generation.json', dict(at_utc=datetime.now(timezone.utc).isoformat(), source_sha256=sha(__file__),
          inputs={n: sha(out/n) for n in inputs}, scope=scope))


def seal(root, out):
    if (out/'experiment_manifest.json').exists():
        raise FileExistsError('Sealed report is immutable')
    result = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'pytest', '-q', 'tests/test_weather_ai_probabilistic_readiness.py'], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8')
    (out/'sources/test_log.txt').write_text(result.stdout, encoding='utf-8')
    write(out/'sources/test_execution.json', dict(exit_code=result.returncode, at_utc=datetime.now(timezone.utc).isoformat(), scope='Local unit/mathematical/adapter tests, no scientific experiment'))
    if result.returncode:
        raise RuntimeError('Tests failed; retain evidence')
    if not (out/'figure_review.csv').is_file():
        raise ValueError('Visual QA record required')
    if not pd.read_csv(out/'validation_checks.csv').status.eq('PASS').all():
        raise ValueError('Audit validation did not pass')
    from PIL import Image
    figures = pd.read_csv(out/'figure_index.csv')
    reviews = pd.read_csv(out/'figure_review.csv').set_index('file')
    for row in figures.to_dict('records'):
        if row['file'] not in reviews.index or reviews.loc[row['file'],'visual_status'] != 'PASS_TOOL_RESOLUTION':
            raise ValueError('Missing visual review')
        with Image.open(out/'figures'/row['file']) as img:
            if img.format != 'PNG' or min(img.info.get('dpi',(0,0))) < 299:
                raise ValueError('Figure format/DPI')
        if sha(out/row['source']) != row['source_sha256']:
            raise ValueError('Figure source changed')
    generation = read(out/'report_generation.json')
    if sha(__file__) != generation['source_sha256'] or sha(out/'sources/reporting_source/probabilistic_readiness.py') != generation['source_sha256']:
        raise ValueError('Refresh reports after changing reporting code')
    for name, record in read(out/'input_hashes.json').items():
        if record['role'] != 'context/code_snapshot' and sha(root/name) != record['sha256']:
            raise ValueError('Frozen input changed')
    if protective_snapshot(root) != read(out/'sources/protection_before.json'):
        raise ValueError('Protected state changed')
    gates = read(out/'readiness_gates.json'); gates['phase6a'] = 'GO_READINESS_COMPLETED'; write(out/'readiness_gates.json', gates)
    (out/'RUN_INCOMPLETE.json').unlink()
    write(out/'completion.json', dict(status='COMPLETED_READINESS_ONLY', training=False, full_scientific_evaluation=False, at_utc=datetime.now(timezone.utc).isoformat()))
    files = {p.relative_to(out).as_posix(): dict(bytes=p.stat().st_size, sha256=sha(p)) for p in sorted(out.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
    write(out/'experiment_manifest.json', dict(status='COMPLETED_READINESS_ONLY', files=files, config_sha256=sha(out/'config.json'), seed_policy=read(out/'config.json')['audit_seed_reason']))
    verify(root, out)


def main():
    cli = argparse.ArgumentParser(__doc__)
    cli.add_argument('command', choices=['build','seal','verify','render','reports'])
    cli.add_argument('--root', type=Path, default=ROOT)
    cli.add_argument('--run-id', default=DEFAULT_ID)
    cli.add_argument('--destination', type=Path)
    args = cli.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+', args.run_id):
        raise ValueError('Unsafe run ID')
    out = args.root/'reports/weather_ai/phase6a'/args.run_id
    if args.command == 'build':
        build(args.root, out, args.root/'configs/weather_ai_phase6a.json')
    elif args.command == 'seal':
        seal(args.root, out)
    elif args.command == 'verify':
        verify(args.root, out)
    elif args.command == 'reports':
        if (out/'experiment_manifest.json').exists() or (out/'failed_run.json').exists():
            raise ValueError('Report refresh allowed only for an unsealed successful audit')
        a = Readiness(args.root, out)
        for phase, name in [('phase2b','models/model_registry.json'),('phase2c','models/inference_contract.json')]:
            record = read(a.phase(phase)/name)
            if record['feature_source_sha256'] != sha(args.root/'training/weather_ai_baseline/experiment.py'):
                raise ValueError('Frozen feature source differs from audited adapter')
        reports(a, read(out/'config.json'), pd.read_csv(out/'frozen_array_qc.csv').to_dict('records'), pd.read_csv(out/'rain_support.csv'), pd.read_csv(out/'fold_registry.csv'))
        physical_support(args.root, out)
        a.table('figure_index', render(out))
        record_report_generation(out, scope='Documentation/count refresh from saved tables and supplemental unique-state canonical physical QC; Phase2B/2C feature source SHA binding PASS; no fitting or forecast metric evaluation')
    else:
        if args.destination is None or args.destination.resolve().is_relative_to(out.resolve()):
            raise ValueError('Render into a new directory outside immutable experiment')
        verify(args.root, out); render(out, args.destination)


if __name__ == '__main__':
    main()

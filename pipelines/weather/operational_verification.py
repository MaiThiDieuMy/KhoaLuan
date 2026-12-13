"""Offline verification of issued Surface TCN packets against exact ERA5 states.

No network, fitting, inference, promotion, database writes or modification of
issued packets. Publication times, flux intervals and missing probabilities
are retained. Learning ERA5T and final editions are not silently merged.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import numpy as np

from pipelines.research_completion import ROOT, finish, freeze, read, sha, table, verify, write
from pipelines.weather.surface_forecast import ForecastCube

TARGETS = ('2t', '2d', '10u', '10v', 'tp', 'ssr', 'str')
UNITS = ('K', 'K', 'm s-1', 'm s-1', 'mm', 'J m-2', 'J m-2')
INPUT_UNITS = ('K', 'K', 'm s-1', 'm s-1', 'mm/6h', 'J m-2/6h', 'J m-2/6h')
LAT = (14.75, 14.5, 14.25, 14., 13.75, 13.5)
LON = (108.75, 109., 109.25)
EVENTS = (('gt0', 0., False), ('ge0.1', .1, True), ('ge1', 1., True), ('ge5', 5., True), ('ge10', 10., True))
ALPHAS = (.1, .5, .9)


def utc(value):
    result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Timezone-aware time required')
    return result.astimezone(timezone.utc)


def repo_path(value):
    path = Path(value).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('Stored path outside repository; explicit import required')
    return path


def interval(origin, lead, target):
    end = origin + timedelta(hours=int(lead))
    return (end if target in TARGETS[:4] else end - timedelta(hours=6), end)


def eligible(origin, lead, target, available_at, clock):
    start, end = interval(origin, lead, target)
    return start >= available_at and end <= clock


def point_scores(prediction, reference, valid):
    mask = np.asarray(valid, bool) & np.isfinite(prediction) & np.isfinite(reference)
    delta = np.asarray(prediction)[mask] - np.asarray(reference)[mask]
    return dict(N=int(mask.sum()), MAE=float(np.abs(delta).mean()) if len(delta) else None,
                RMSE=float(np.sqrt(np.square(delta).mean())) if len(delta) else None,
                Bias=float(delta.mean()) if len(delta) else None)


def probability_scores(probability, observed):
    valid = np.isfinite(probability) & np.isfinite(observed)
    p, y = np.asarray(probability)[valid], np.asarray(observed)[valid]
    if np.any((p < 0) | (p > 1)):
        raise ValueError('Probability outside [0,1]')
    forecast = p >= .5
    truth = y.astype(bool)
    hit, miss = int((forecast & truth).sum()), int((~forecast & truth).sum())
    false, correct = int((forecast & ~truth).sum()), int((~forecast & ~truth).sum())
    return dict(N=len(p), Brier=float(np.square(p - y).mean()) if len(p) else None,
        hits=hit, misses=miss, false_alarms=false, correct_negatives=correct,
        POD=hit / (hit + miss) if hit + miss else None, FAR=false / (hit + false) if hit + false else None,
        CSI=hit / (hit + miss + false) if hit + miss + false else None)


def load_references(root, clock):
    references, paths, inventory = {}, [], []
    for p in sorted(Path(root).glob('states/*/*/receipt.json')):
        receipt = read(p)
        packet = p.parent / 'states.npz'
        if receipt['schema'] != 'surface_learning_states_v1' or sha(packet) != receipt['states_sha256']:
            raise ValueError('Learning reference checksum/schema changed')
        if (tuple(receipt['targets']) != TARGETS or tuple(receipt['units']) != UNITS or
            tuple(receipt['latitude']) != LAT or tuple(receipt['longitude']) != LON):
            raise ValueError('Reference grid/target/unit contract differs')
        with np.load(packet, allow_pickle=False) as z:
            values, hours, qc = z['values'].copy(), z['valid_hours'].copy(), z['qc'].copy()
        if values.shape != (4, 7, 6, 3) or qc.shape != values.shape or hours.shape != (4,) or not np.all(np.diff(hours) == 6):
            raise ValueError('Reference daily six-hour shape differs')
        if utc(receipt['prepared_at']) > clock:
            inventory.append(dict(day=receipt['day'], expver=receipt['expver'], status='NOT_AVAILABLE_AT_AUDIT_CLOCK'))
            continue
        edition = str(receipt['expver'])
        for i, hour in enumerate(hours):
            key = (edition, int(hour))
            if key in references:
                raise ValueError('Duplicate reference edition/hour; do not overwrite')
            references[key] = dict(values=values[i], qc=qc[i], receipt=p, available_at=receipt['prepared_at'])
        paths += [p, packet]
        inventory.append(dict(day=receipt['day'], expver=edition, states=len(hours), first_hour=int(hours[0]), last_hour=int(hours[-1]),
            status='VERIFIED_LOCAL_REFERENCE', prepared_at=receipt['prepared_at'], states_sha256=sha(packet)))
    return references, paths, inventory


def load_packet(folder):
    metadata = read(folder / 'integration_manifest.json')
    for name in ('point.json', 'uncertainty.npz', 'receipt.json'):
        if sha(folder / name) != metadata['files'].get(name):
            raise ValueError('Issued packet integrity mismatch: ' + str(folder))
    receipt = read(folder / 'receipt.json')
    point = read(folder / 'point.json')
    cube = ForecastCube.from_document(point)
    if cube.sha256() != receipt['source_forecast_sha256']:
        raise ValueError('Logical point identity does not match saved probability receipt')
    if (tuple(point['targets']) != TARGETS or tuple(point['units']) != UNITS or
        tuple(point['latitude']) != LAT or tuple(point['longitude']) != LON or point['leads'] != list(range(6, 361, 6))):
        raise ValueError('Issued packet grid/feature/lead contract differs')
    if point['mode'] != 'shadow' or any(receipt.get(k) is not False for k in ['source_approved', 'operational_approval', 'agronomic_use_allowed', 'base_inference', 'fitting', 'selection_changed']):
        raise ValueError('Expected unchanged experimental approval contract')
    if point['provenance']['model_version'] != receipt['binding']['target_final_M0_model']:
        raise ValueError('Issued model differs from frozen final transfer binding')
    values, qc = np.asarray(point['values'], float), np.asarray(point['qc'])
    with np.load(folder / 'uncertainty.npz', allow_pickle=False) as z:
        q, p = z['quantiles'].copy(), z['probabilities'].copy()
    if values.shape != (60, 7, 6, 3) or qc.shape != values.shape or q.shape != (60, 7, 18, 3) or p.shape != (60, 18, 5):
        raise ValueError('Issued value/probability shape differs')
    origin = utc(point['issue_time'])
    if utc(receipt['probability_available_at']) < utc(point['available_at']):
        raise ValueError('Probability publication precedes point availability')
    packet = dict(folder=folder, point=point, receipt=receipt, values=values, qc=qc, quantiles=q.reshape(60, 7, 6, 3, 3),
        probabilities=p.reshape(60, 6, 3, 5), origin=origin, point_available=utc(point['available_at']),
        probability_available=utc(receipt['probability_available_at']))
    return packet


def input_state_pairs(candidate, reference, *, index, channel, packet_id, origin,
                      input_sha256, reference_edition, primary):
    """Keep all grid cells for an actually matched input timestamp, including QC exclusions.

    These are input-source differences, never errors of a future TCN forecast.
    Synthetic values used in unit tests do not enter the research output.
    """
    hour = int(candidate['valid_hours'][index])
    source = candidate['values'][index, channel]
    actual = reference['values'][channel]
    source_qc = candidate['qc'][index, channel]
    actual_qc = reference['qc'][channel]
    if any(v.shape != (len(LAT), len(LON)) for v in (source, actual, source_qc, actual_qc)):
        raise ValueError('Input pair grid differs')
    result = []
    for yi, latitude in enumerate(LAT):
        for xi, longitude in enumerate(LON):
            a, b = float(source[yi, xi]), float(actual[yi, xi])
            valid = bool(source_qc[yi, xi] == actual_qc[yi, xi] == 0 and np.isfinite(a) and np.isfinite(b))
            result.append(dict(packet_id=packet_id, origin=origin, valid_hour=hour,
                interval_start_hour=hour if channel < 4 else hour-6, interval_end_hour=hour,
                target=TARGETS[channel], unit=UNITS[channel], latitude=latitude, longitude=longitude,
                ifs_input_value=a if np.isfinite(a) else None, era5_reference_value=b if np.isfinite(b) else None,
                ifs_minus_era5=a-b if valid else None, ifs_qc=int(source_qc[yi, xi]), era5_qc=int(actual_qc[yi, xi]),
                common_qc_valid=valid, primary_origin_publication=primary, reference_edition=reference_edition,
                input_sha256=input_sha256, reference_receipt_sha256=sha(reference['receipt']),
                comparison_role='INPUT_SOURCE_DIFFERENCE_NOT_FORECAST_ERROR'))
    return result


def run(output, clock, store=None, lake=None, reference_edition='0005'):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    store = Path(store or ROOT / '.runtime/weather_ai_current')
    lake = Path(lake or ROOT / 'data/weather/learning/era5_surface18')
    references, input_paths, ref_inventory = load_references(lake, clock)
    paths = sorted(store.glob('*/integration_manifest.json'))
    packets = [load_packet(p.parent) for p in paths]
    if not packets:
        raise ValueError('No issued forecasts; do not manufacture an operational cohort')
    input_paths += [Path(__file__), ROOT / 'pipelines/research_completion.py', ROOT / 'configs/weather_model_release.json',
        ROOT / 'configs/weather_contract.yaml', ROOT / 'configs/weather_ai_prospective.json',
        ROOT / 'pipelines/weather/surface_operations.py', ROOT / 'training/weather_ai_probabilistic/surface_l8.py']
    for packet in packets:
        input_paths += list(packet['folder'].glob('*'))
        checkpoints = packet['receipt']['binding']['checkpoints']
        if len(checkpoints) != 3:
            raise ValueError('Three frozen TCN members required')
        for checkpoint in checkpoints:
            weight = repo_path(ROOT / checkpoint['path'])
            if sha(weight) != checkpoint['sha256']:
                raise ValueError('Frozen TCN weights changed')
            input_paths.append(weight)
    primary = {}
    for packet in sorted(packets, key=lambda a: (a['point_available'], a['folder'].name)):
        key = (packet['point']['issue_time'], packet['point']['provenance']['model_version'])
        primary.setdefault(key, packet['folder'].name)
    inventory, missing, matches, raw_pairs, scores, probability_rows, reliability = [], [], [], [], [], [], []
    input_deltas = {name: [] for name in TARGETS}
    input_pairs = []
    physical, unique_origin_hours = [], set()
    total_mature, total_unissued, total_matched = 0, 0, 0
    for packet in packets:
        folder, point, receipt = packet['folder'], packet['point'], packet['receipt']
        origin = packet['origin']
        is_primary = primary[(point['issue_time'], point['provenance']['model_version'])] == folder.name
        # An issued-folder alias need not equal its generation run ID.
        run_key = str(point['run_id']).removeprefix('ifs-experiment:')
        if len(run_key) != 64 or any(c not in '0123456789abcdef' for c in run_key):
            raise ValueError('Unexpected generation run ID; no guessed lineage')
        prospective = ROOT / '.runtime/weather_ai_prospective' / run_key
        candidate = None
        if (prospective / 'experiment_manifest.json').exists():
            source_manifest = read(prospective / 'experiment_manifest.json')
            candidate_path = repo_path(source_manifest['inputs']['candidate_run'])
            delivery_path = candidate_path / 'delivery_receipt.json'
            delivery = read(delivery_path)
            payload = repo_path(delivery['payload_path'])
            if sha(payload) != delivery['payload_sha256'] or tuple(delivery['channels']) != TARGETS or tuple(delivery['units']) != INPUT_UNITS:
                raise ValueError('IFS input state hash or unit contract differs')
            if point['provenance']['input_hashes']['initial_state'] != delivery['payload_sha256']:
                raise ValueError('IFS history differs from forecast generation provenance')
            with np.load(payload, allow_pickle=False) as z:
                candidate = {k: z[k].copy() for k in z.files}
            if candidate['values'].shape != (8, 7, 6, 3) or not np.all(np.diff(candidate['valid_hours']) == 6):
                raise ValueError('IFS history must contain eight continuous six-hour states')
            if int(candidate['valid_hours'][-1]) != int(origin.timestamp() // 3600):
                raise ValueError('IFS input cutoff differs from forecast origin')
            if np.any(candidate['available_hours'] > utc(delivery['runtime_cutoff']).timestamp() / 3600):
                raise ValueError('Input state was unavailable at recorded inference cutoff')
            input_paths += [prospective / 'experiment_manifest.json', delivery_path, payload]
        q = packet['quantiles']
        p = packet['probabilities']
        physical.append(dict(packet_id=folder.name, nonfinite_point_values=int((~np.isfinite(packet['values'])).sum()),
            negative_precipitation=int((packet['values'][:, 4] < 0).sum()), negative_shortwave=int((packet['values'][:, 5] < 0).sum()),
            dewpoint_above_temperature=int((packet['values'][:, 1] > packet['values'][:, 0]).sum()),
            qc_flagged_values=int(np.count_nonzero(packet['qc'])),
            quantile_crossings=int(np.sum(np.isfinite(q[..., 0]) & np.isfinite(q[..., 1]) & (q[..., 0] > q[..., 1]))) + int(np.sum(np.isfinite(q[..., 1]) & np.isfinite(q[..., 2]) & (q[..., 1] > q[..., 2]))),
            out_of_range_probabilities=int(np.sum(np.isfinite(p) & ((p < 0) | (p > 1)))),
            missing_probabilities=int((~np.isfinite(p)).sum()), values_modified=False))
        mature = np.array([[eligible(origin, h, t, packet['point_available'], clock) for t in TARGETS] for h in range(6, 361, 6)])
        future = np.array([[interval(origin, h, t)[1] > clock for t in TARGETS] for h in range(6, 361, 6)])
        probability_eligible = np.array([[eligible(origin, h, t, packet['probability_available'], clock) for t in TARGETS] for h in range(6, 361, 6)])
        actual = np.full((60, 7, 6, 3), np.nan)
        actual_qc = np.ones((60, 7, 6, 3), np.uint8)
        edition_for_lead = []
        for li, h in enumerate(range(6, 361, 6)):
            hour = int(origin.timestamp() // 3600) + h
            edition = reference_edition if (reference_edition, hour) in references else None
            edition_for_lead.append(edition)
            if edition:
                reference = references[(edition, hour)]
                actual[li], actual_qc[li] = reference['values'], reference['qc']
            for ci, target in enumerate(TARGETS):
                start, end = interval(origin, h, target)
                status = ('DUPLICATE_ORIGIN_PUBLICATION' if not is_primary else 'NOT_PUBLISHED_AT_AUDIT_CLOCK' if packet['point_available'] > clock
                    else 'HORIZON_NOT_MATURE' if future[li, ci] else 'BEFORE_ACTUAL_PUBLICATION' if not mature[li, ci]
                    else 'REFERENCE_MISSING' if edition is None else 'MATCH_AVAILABLE_QC_PENDING')
                missing.append(dict(packet_id=folder.name, origin=point['issue_time'], lead_hours=h, target=target,
                    interval_start=start.isoformat(), interval_end=end.isoformat(), unit=UNITS[ci], grid_cells=18,
                    point_available_at=point['available_at'], probability_available_at=receipt['probability_available_at'],
                    maturity_status=status, reference_edition=edition, primary_origin_publication=is_primary))
        if candidate is not None:
            for i, hour in enumerate(candidate['valid_hours']):
                edition = reference_edition if (reference_edition, int(hour)) in references else None
                for ci, target in enumerate(TARGETS):
                    n, delta = 0, np.array([])
                    if edition:
                        ref = references[(edition, int(hour))]
                        valid = (candidate['qc'][i, ci] == 0) & (ref['qc'][ci] == 0) & np.isfinite(candidate['values'][i, ci]) & np.isfinite(ref['values'][ci])
                        delta = candidate['values'][i, ci][valid] - ref['values'][ci][valid]
                        n = len(delta)
                        if is_primary: input_deltas[target].extend(delta.tolist())
                        input_pairs.extend(input_state_pairs(candidate, ref, index=i, channel=ci,
                            packet_id=folder.name, origin=point['issue_time'], input_sha256=delivery['payload_sha256'],
                            reference_edition=edition, primary=is_primary))
                    matches.append(dict(packet_id=folder.name, origin=point['issue_time'], valid_hour=int(hour), target=target,
                        unit=UNITS[ci], interval_start_hour=int(hour) if ci < 4 else int(hour) - 6, interval_end_hour=int(hour),
                        reference_edition=edition, matched_grid_cells=n, paired_bias=float(delta.mean()) if n else None,
                        status='MATCHED' if n else 'REFERENCE_MISSING_OR_INVALID', primary_origin_publication=is_primary))
        baseline = np.broadcast_to(candidate['values'][-1], actual.shape) if candidate is not None else np.full_like(actual, np.nan)
        base_qc = np.broadcast_to(candidate['qc'][-1], actual.shape) if candidate is not None else np.ones_like(actual_qc)
        common = np.broadcast_to(mature[:, :, None, None], actual.shape).copy() & (actual_qc == 0) & (packet['qc'] == 0) & (base_qc == 0)
        common &= np.isfinite(actual) & np.isfinite(packet['values']) & np.isfinite(baseline) & is_primary
        if is_primary:
            total_mature += int(mature.sum() * 18)
            total_unissued += int(future.sum() * 18)
            total_matched += int(common.sum())
            unique_origin_hours.add(point['issue_time'])
        inventory.append(dict(packet_id=folder.name, path=folder.relative_to(ROOT).as_posix(), origin=point['issue_time'],
            model_version=point['provenance']['model_version'], point_available_at=point['available_at'],
            probability_available_at=receipt['probability_available_at'], forecast_end=(origin + timedelta(hours=360)).isoformat(),
            targets=7, grid_points=18, leads=60, point_values=packet['values'].size,
            input_eight_states_verified=candidate is not None, integrity_status='VERIFIED',
            primary_origin_publication=is_primary, mature_prospective_values=int(mature.sum() * 18),
            future_values=int(future.sum() * 18), matched_common_qc_values=int(common.sum()),
            source_approved=receipt['source_approved'], training=False, inference=False))
        for ci, target in enumerate(TARGETS):
            for label, lo, hi in [('6-24h', 6, 24), ('day2-3', 30, 72), ('day4-7', 78, 168), ('day8-15', 174, 360)]:
                leads = np.array([lo <= h <= hi for h in range(6, 361, 6)])
                mask = common[leads, ci]
                for model, forecast in [('TCN', packet['values']), ('persistence', baseline)]:
                    score = point_scores(forecast[leads, ci], actual[leads, ci], mask)
                    scores.append(dict(packet_id=folder.name, origin=point['issue_time'], model=model, target=target, unit=UNITS[ci],
                        lead_group=label, **score, status='EXPERIMENTAL_MATCHED' if score['N'] else 'NOT_AVAILABLE_NO_VALID_MATCHED_REFERENCE',
                        cohort='Identical TCN/persistence/reference common QC and actual publication mask', reference_editions=sorted({e for e in edition_for_lead if e})))
            qmask = np.broadcast_to(probability_eligible[:, ci, None, None], (60, 6, 3)) & (actual_qc[:, ci] == 0) & (packet['qc'][:, ci] == 0) & is_primary
            qmask &= np.isfinite(actual[:, ci]) & np.isfinite(q[:, ci]).all(axis=-1)
            delta = actual[:, ci, ..., None] - q[:, ci]
            for qi, alpha in enumerate(ALPHAS):
                loss = np.maximum(alpha * delta[..., qi], (alpha - 1) * delta[..., qi])
                probability_rows.append(dict(packet_id=folder.name, target=target, metric=f'pinball_{alpha}', value=float(loss[qmask].mean()) if qmask.any() else None,
                    N=int(qmask.sum()), unit=UNITS[ci], direction='lower', status='EXPERIMENTAL_MATCHED' if qmask.any() else 'NOT_AVAILABLE_NO_VALID_MATCHED_REFERENCE'))
            for name, values, direction in [('coverage_P10_P90', (actual[:, ci] >= q[:, ci, ..., 0]) & (actual[:, ci] <= q[:, ci, ..., 2]), 'near_0.8'),
                                            ('width_P10_P90', q[:, ci, ..., 2] - q[:, ci, ..., 0], 'descriptive')]:
                probability_rows.append(dict(packet_id=folder.name, target=target, metric=name, value=float(values[qmask].mean()) if qmask.any() else None,
                    N=int(qmask.sum()), unit='fraction' if name.startswith('coverage') else UNITS[ci], direction=direction,
                    status='EXPERIMENTAL_MATCHED' if qmask.any() else 'NOT_AVAILABLE_NO_VALID_MATCHED_REFERENCE'))
        for ei, (event, threshold, inclusive) in enumerate(EVENTS):
            mask = np.broadcast_to(probability_eligible[:, 4, None, None], (60, 6, 3)) & (actual_qc[:, 4] == 0) & (packet['qc'][:, 4] == 0) & is_primary
            mask &= np.isfinite(actual[:, 4]) & np.isfinite(p[..., ei])
            observed = actual[:, 4] >= threshold if inclusive else actual[:, 4] > threshold
            result = probability_scores(p[..., ei][mask], observed[mask])
            probability_rows.append(dict(packet_id=folder.name, target='tp', metric=event + ':Brier', value=result['Brier'], N=result['N'], unit='dimensionless', direction='lower', status='EXPERIMENTAL_MATCHED' if result['N'] else 'NOT_AVAILABLE_NO_VALID_MATCHED_REFERENCE'))
            raw_pairs.append(dict(packet_id=folder.name, event=event, event_threshold_mm=threshold, event_inclusive=inclusive,
                forecast_probability_threshold=.5, **result, status='EXPERIMENTAL_MATCHED' if result['N'] else 'NOT_AVAILABLE_NO_VALID_MATCHED_REFERENCE'))
            for b in range(5):
                lo, hi = b / 5, (b + 1) / 5
                binmask = mask & (p[..., ei] >= lo) & ((p[..., ei] <= hi) if b == 4 else (p[..., ei] < hi))
                n = int(binmask.sum())
                reliability.append(dict(packet_id=folder.name, event=event, bin_left=lo, bin_right=hi, N=n,
                    mean_probability=float(p[..., ei][binmask].mean()) if n else None,
                    observed_frequency=float(observed[binmask].mean()) if n else None, status='MEASURED' if n else 'EMPTY_NOT_ZERO_FREQUENCY'))
    inputs = freeze(ROOT, list(dict.fromkeys(input_paths)))
    table(output / 'operational_forecast_inventory.csv', inventory)
    table(output / 'reference_inventory.csv', ref_inventory, ['day', 'expver', 'states', 'first_hour', 'last_hour', 'status', 'prepared_at', 'states_sha256'])
    table(output / 'operational_missing_data.csv', missing)
    table(output / 'ifs_era5_matched_inputs.csv', matches, ['packet_id', 'origin', 'valid_hour', 'target', 'unit', 'interval_start_hour', 'interval_end_hour', 'reference_edition', 'matched_grid_cells', 'paired_bias', 'status', 'primary_origin_publication'])
    table(output / 'ifs_era5_input_pairs.csv', input_pairs, ['packet_id', 'origin', 'valid_hour',
        'interval_start_hour', 'interval_end_hour', 'target', 'unit', 'latitude', 'longitude',
        'ifs_input_value', 'era5_reference_value', 'ifs_minus_era5', 'ifs_qc', 'era5_qc', 'common_qc_valid',
        'primary_origin_publication', 'reference_edition', 'input_sha256', 'reference_receipt_sha256', 'comparison_role'])
    table(output / 'source_distribution_comparison.csv', [dict(target=t, N=len(input_deltas[t]), paired_bias=float(np.mean(input_deltas[t])) if input_deltas[t] else None,
        paired_rmse=float(np.sqrt(np.mean(np.square(input_deltas[t])))) if input_deltas[t] else None,
        status='EXPERIMENTAL_MATCHED' if input_deltas[t] else 'NOT_AVAILABLE_NO_MATCHED_INPUT_STATES') for t in TARGETS])
    table(output / 'operational_weather_metrics.csv', scores)
    table(output / 'operational_probability_metrics.csv', probability_rows)
    table(output / 'operational_rain_events.csv', raw_pairs)
    table(output / 'reliability.csv', reliability)
    table(output / 'physical_checks.csv', physical)
    table(output / 'metric_dictionary.csv', [
        dict(metric='MAE', formula='mean(abs(forecast-reference))', unit='target unit', direction='lower', denominator='finite common QC cells'),
        dict(metric='RMSE', formula='sqrt(mean((forecast-reference)^2))', unit='target unit', direction='lower', denominator='finite common QC cells'),
        dict(metric='Bias', formula='mean(forecast-reference)', unit='target unit', direction='toward zero', denominator='finite common QC cells'),
        dict(metric='Pinball', formula='mean(max(alpha*(reference-q),(alpha-1)*(reference-q)))', unit='target unit', direction='lower', denominator='finite reference and all three quantiles, probability publication mask'),
        dict(metric='Coverage_P10_P90', formula='mean(P10<=reference<=P90)', unit='fraction', direction='near 0.8', denominator='same three-quantile mask'),
        dict(metric='Width_P10_P90', formula='mean(P90-P10)', unit='target unit', direction='descriptive alongside coverage', denominator='same three-quantile mask'),
        dict(metric='Brier', formula='mean((p-y)^2)', unit='dimensionless', direction='lower', denominator='finite event probability and reference; missing p excluded'),
        dict(metric='POD', formula='hits/(hits+misses)', unit='fraction', direction='higher', denominator='actual positives; zero denominator unavailable'),
        dict(metric='FAR', formula='false_alarms/(hits+false_alarms)', unit='fraction', direction='lower', denominator='forecast positives using p>=0.5; zero denominator unavailable'),
        dict(metric='CSI', formula='hits/(hits+misses+false_alarms)', unit='fraction', direction='higher', denominator='contingency union; zero denominator unavailable')])
    monitor = []
    for name in ['ifs_status.json', 'era5_status.json', 'era5-final_status.json', 'era5_watcher.json']:
        p = ROOT / '.runtime/weather_ai_operations' / name
        if p.is_file():
            document = read(p)
            write(output / 'monitoring_snapshots' / name, document)
            monitor.append(dict(snapshot=name, observed_at_utc=started, job_status=document.get('status'),
                work_state=document.get('work_state'), result_status=(document.get('result') or {}).get('status'),
                duration_seconds=document.get('seconds'), heartbeat_at=document.get('heartbeat_at'),
                historical_success_rate=None, reason='Last local state only; no complete attempt denominator or service uptime proof'))
    table(output / 'monitoring_metrics.csv', monitor)
    write(output / 'weather_verification_manifest.json', dict(clock_utc=clock.isoformat(), source='IFS issued TCN',
        selection='First actual point publication for each origin/model, independent of errors; duplicates retained in inventory',
        point_publication='point.available_at', probability_publication='receipt.probability_available_at',
        reference='Local ERA5/ERA5T learning daily states; exact target, grid, valid time and prior-six-hour flux interval',
        reference_edition=reference_edition, edition_policy='Explicit single edition per verification run; no fallback or merging; originals not overwritten',
        missing_probabilities='Remain unavailable; never zero', metrics_sign='forecast - reference',
        uncertainty='No iid grid/lead bootstrap; insufficient independent origin support remains a limitation',
        input_source_output_ablation='NOT_EXECUTED_NO_COMPLETE_EIGHT_STATE_MATCHED_ERA5_INPUT_HISTORY',
        model_training=False, model_inference=False, provider_calls=False, active_release_changed=False))
    summary = dict(clock_utc=clock.isoformat(), packets=len(packets), unique_origins=len(unique_origin_hours), reference_states=len(references),
        reference_days=len({r['day'] for r in ref_inventory}), mature_prospectively_eligible_values=total_mature,
        future_values=total_unissued, matched_common_qc_values=total_matched,
        input_matched_grid_values=sum(r['matched_grid_cells'] for r in matches if r['primary_origin_publication']),
        forecast_skill='EXPERIMENTAL_MATCHED_LIMITED_COHORT' if total_matched else 'NOT_AVAILABLE_NO_MATCHED_LOCAL_REFERENCE',
        operational_approval=False, agronomic_validation=False)
    summary['physical_findings'] = {name: sum(r[name] for r in physical) for name in
        ['dewpoint_above_temperature', 'qc_flagged_values', 'quantile_crossings', 'out_of_range_probabilities', 'missing_probabilities']}
    write(output / 'verification_summary.json', summary)
    render(output, inventory)
    (output / 'methods_report.md').write_text(
        '# Methods\n\nFrozen IFS-issued TCN ensemble; no inference, fit or changed parameters. '
        'Read point/receipt/uncertainty against integration SHA256. Audit eight continuous input states and recorded units where delivery lineage exists. '
        'First actual publication per origin/model is selected before observing reference errors. All duplicate packets remain inventoried. '
        'Instant timestamps and full six-hour flux intervals must be at/after actual publication and at/before the audit clock. '
        'Quantile/event products use their own later availability time. Finite common-QC TCN/persistence/reference cells are paired. '
        'All seven fields use the same source-preserved grid, units and exact valid hour. One explicit reference edition per run; ERA5T is not ERA5 final. '
        'MAE/RMSE have target units, Bias=forecast-reference, pinball=mean max(alpha*e,(alpha-1)*e) with e=reference-quantile. '
        'Rain Brier=mean(p-y)^2; event contingency uses declared p>=0.5. Denominator zero yields unavailable, never zero skill. '
        'No probability interpolation or missing-to-zero. Origin/grid/lead correlations prohibit iid significance claims. '
        'ifs_era5_input_pairs.csv retains per-grid source values, units, intervals, QC exclusions and lineage; '
        'its differences are INPUT source differences, not future TCN forecast error or an output ablation. '
        'Live mutable monitoring states are copied once; their observed bytes are outputs, not immutable input assertions.\n', encoding='utf-8')
    text = (f'# Phase 6 — operational verification\n\nAudit clock {clock.isoformat()}. '
        f'{len(packets)} packets, {len(unique_origin_hours)} distinct selected origins; {len(references)} local ERA5/ERA5T states. '
        f'{total_mature} prospectively eligible mature values, {total_unissued} future values, {total_matched} common-QC reference matches. '
        'Maturity is elapsed valid time, not proof of reference availability. See inventories for every target/lead and excluded publication. '
        f'Observed physical/missingness counts across retained packets: {summary["physical_findings"]}. '
        'The point dewpoint/temperature violations remain QC-flagged; values are not clipped or silently repaired. '
        'Missing probability cells remain unavailable, including event/lead combinations without calibration support; never infer zero rain probability. '
        'Forecast and probability publication are distinct; intervals before publication are excluded. '
        'Current reference files may be earlier than all operational inputs/outputs; missing rows are retained. '
        f"Input pairing has {summary['input_matched_grid_values']} valid variable-grid cells; "
        'these may cover only part of an eight-state history, and spatial cells are correlated. '
        'Input-source ablation cannot be inferred from historical ERA5 test results. No complete paired eight-state ERA5 input cohort was executed here. '
        'Monitoring last status PASS with result WAITING is not a successful acquisition. Rates without complete attempt history remain unavailable. '
        'PARTIAL GO for retention/maturity integrity; BLOCKED for skill when matched cells are absent; NO-GO for agronomic deployment approval. '
        'Next: resume existing reference acquisition, rerun a new verification directory after genuine references arrive, then compare IFS-input and retrospective ERA5-input TCN with frozen weights.\n')
    (output / 'PHASE_6_WEATHER_REPORT.md').write_text(text, encoding='utf-8')
    (output / 'results_report.md').write_text(text, encoding='utf-8')
    (output / 'sources').mkdir()
    (output / 'sources/operational_verification.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT, output, inputs, started, dict(phase=6, status=summary['forecast_skill']))
    return summary


def render(output, inventory):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    chosen = sorted([r for r in inventory if r['primary_origin_publication']], key=lambda r: r['origin'])
    figure_data = [dict(origin=r['origin'], mature=r['mature_prospective_values'], matched=r['matched_common_qc_values'], future=r['future_values']) for r in chosen]
    table(output / 'maturity_figure.csv', figure_data)
    fig, ax = plt.subplots(figsize=(10, 5))
    x = np.arange(len(chosen))
    ax.bar(x, [r['mature'] for r in figure_data], color='white', edgecolor='black', hatch='//', label='Mature eligible')
    ax.bar(x, [r['future'] for r in figure_data], bottom=[r['mature'] for r in figure_data], color='lightgrey', edgecolor='black', hatch='xx', label='Future')
    ax.plot(x, [r['matched'] for r in figure_data], 'ko', label='Matched common QC')
    ax.set_xticks(x, [r['origin'][5:16] for r in figure_data], rotation=45, ha='right', fontsize=8)
    ax.set(ylabel='Forecast cells (correlated; not independent samples)', title='Issued Surface TCN | maturity and local reference coverage')
    ax.legend(fontsize=8)
    fig.tight_layout()
    (output / 'figures').mkdir()
    fig.savefig(output / 'figures/maturity.png', dpi=300)
    plt.close(fig)
    table(output / 'figure_index.csv', [dict(figure='figures/maturity.png', source_csv='maturity_figure.csv', dpi=300,
        caption='Measured eligible/future/matched cells; elapsed time is not skill', model='Frozen L8 neighbour TCN mean',
        dataset='Saved issued IFS input and local delayed ERA5 archive')])


def diagnose(source, output):
    """Explain missing references, physical anomalies and probability abstention.

    All findings come from issued values and frozen calibrator parameters.
    No correction, refitting or changed approval is performed.
    """
    import pandas as pd
    source, output = Path(source).resolve(), Path(output).resolve()
    checked = verify(source, archived_code=True)
    if not checked['verified']: raise ValueError('Verification source is not intact: '+json.dumps(checked))
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    inventory = pd.read_csv(source/'operational_forecast_inventory.csv')
    missing = pd.read_csv(source/'operational_missing_data.csv')
    references = pd.read_csv(source/'reference_inventory.csv')
    parameters_root = ROOT/'reports/weather_ai/probabilistic_runs/surface_l8_m0_probability_v1_20261124_run01'
    inputs = [source/'artifact_manifest.json', source/'operational_forecast_inventory.csv',
              source/'operational_missing_data.csv', source/'reference_inventory.csv', Path(__file__)]
    dewpoint, probability, parameters = [], [], {}
    for row in inventory.to_dict('records'):
        packet = load_packet(ROOT/row['path'])
        inputs.extend(packet['folder']/name for name in ('point.json', 'receipt.json', 'uncertainty.npz', 'integration_manifest.json'))
        for li, yi, xi in np.argwhere(packet['values'][:, 1] > packet['values'][:, 0]):
            temperature = float(packet['values'][li, 0, yi, xi])
            dew = float(packet['values'][li, 1, yi, xi])
            dewpoint.append(dict(packet_id=row['packet_id'], origin=packet['origin'].isoformat(),
                lead_hours=(int(li)+1)*6, valid_time=(packet['origin']+timedelta(hours=(int(li)+1)*6)).isoformat(),
                latitude=LAT[yi], longitude=LON[xi], temperature_K=temperature, dewpoint_K=dew,
                dewpoint_minus_temperature_K=dew-temperature,
                temperature_qc=int(packet['qc'][li, 0, yi, xi]), dewpoint_qc=int(packet['qc'][li, 1, yi, xi]),
                diagnosis='ISSUED_POINT_FIELDS_VIOLATE_TD_LE_T; not a reference mismatch',
                observed_forecast_error=None, values_modified=False))
        for li in range(60):
            relative = f'models/lead{(li+1)*6:03d}/parameters.json'
            expected = packet['receipt']['binding']['parameter_hashes'][relative]
            path = parameters_root/relative
            if relative not in parameters:
                if sha(path) != expected: raise ValueError('Calibrator hash changed')
                parameters[relative] = read(path); inputs.append(path)
            elif sha(path) != expected: raise ValueError('Packet calibrator differs')
            selected_bank = packet['receipt']['selection_lock']['probability_banks'][li]
            for ei, (event, threshold, inclusive) in enumerate(EVENTS):
                definition = parameters[relative]['events'][ei]
                if definition['event'] != event: raise ValueError('Event order differs')
                calibrator = definition.get('calibrator') or {}
                supported = (definition.get('frequency') is not None if selected_bank == 'P_empirical'
                             else calibrator.get('status') == 'FITTED')
                values = packet['probabilities'][li, ..., ei]
                absent = int((~np.isfinite(values)).sum())
                probability.append(dict(packet_id=row['packet_id'], lead_hours=(li+1)*6,
                    event=event, threshold_mm_6h=threshold, selected_bank=selected_bank,
                    available_cells=int(np.isfinite(values).sum()), missing_cells=absent,
                    parameter_supported=supported, support_reason=definition.get('abstain_conditional_reason'),
                    fit_support_reason=(definition.get('support') or {}).get('reason'),
                    calibrator_status=calibrator.get('status'),
                    diagnosis='EXPECTED_ABSTENTION' if absent == 18 and not supported else
                              'AVAILABLE' if absent == 0 and supported else 'REQUIRES_INVESTIGATION',
                    probability_zero_imputed=False, parameter_sha256=expected))
    table(output/'dewpoint_cases.csv', dewpoint)
    table(output/'probability_support_diagnosis.csv', probability)
    reasons = missing.groupby('maturity_status', sort=True).agg(rows=('grid_cells', 'size'), grid_cells=('grid_cells', 'sum')).reset_index()
    reasons.to_csv(output/'reference_missing_reasons.csv', index=False, encoding='utf-8-sig')
    pframe = pd.DataFrame(probability)
    events = pframe.groupby('event', sort=False).agg(available_cells=('available_cells', 'sum'),
        missing_cells=('missing_cells', 'sum'), unsupported_packet_leads=('parameter_supported', lambda s: int((~s).sum()))).reset_index()
    events.to_csv(output/'probability_missing_by_event.csv', index=False, encoding='utf-8-sig')
    eligible_rows = missing[missing['maturity_status'].isin(['REFERENCE_MISSING', 'MATCH_AVAILABLE_QC_PENDING'])]
    first = min(pd.to_datetime(eligible_rows['interval_end'], utc=True)) if len(eligible_rows) else None
    last = datetime.fromtimestamp(int(references['last_hour'].max())*3600, timezone.utc) if len(references) else None
    summary = dict(first_eligible_output_valid_time=first.isoformat() if first is not None else None,
        latest_reference_valid_time=last.isoformat() if last else None,
        references_stop_before_first_eligible_output=bool(last and first is not None and last < first.to_pydatetime()),
        dewpoint_cases=len(dewpoint), dewpoint_max_excess_K=max((r['dewpoint_minus_temperature_K'] for r in dewpoint), default=None),
        missing_probability_cells=int(pframe['missing_cells'].sum()),
        unexpected_probability_packet_lead_events=int((pframe['diagnosis']=='REQUIRES_INVESTIGATION').sum()),
        matched_output_forecast_skill=None, model_weights_changed=False, predictions_changed=False,
        approval_changed=False, training=False, independent_agronomic_correctness=None)
    write(output/'diagnostic_summary.json', summary)
    write(output/'source_verification.json', checked)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    (output/'figures').mkdir()
    fig, ax = plt.subplots(figsize=(7.2, 3.7))
    ax.bar(events['event'], events['missing_cells'], color='#526878')
    ax.set(xlabel='Rain event (mm / 6 h)', ylabel='Missing probability cells', title='Issued TCN probability availability | 19 packets')
    fig.tight_layout(); fig.savefig(output/'figures/missing_probabilities.png', dpi=300); plt.close(fig)
    fig, ax = plt.subplots(figsize=(7.2, 3.7))
    ax.scatter([r['lead_hours'] for r in dewpoint], [r['dewpoint_minus_temperature_K'] for r in dewpoint], color='#526878')
    ax.set(xlabel='Lead time (h)', ylabel='Dewpoint minus temperature (K)', title='Issued TCN physical inconsistencies | no values corrected')
    fig.tight_layout(); fig.savefig(output/'figures/dewpoint_excess.png', dpi=300); plt.close(fig)
    table(output/'figure_index.csv', [dict(path='figures/missing_probabilities.png', source='probability_missing_by_event.csv', dpi=300,
        caption='Missing values remain absent. Counts are correlated packet/lead/grid cells, not independent samples.'),
        dict(path='figures/dewpoint_excess.png', source='dewpoint_cases.csv', dpi=300,
        caption='Each point is an issued grid/lead anomaly; overplotting can occur. No observed-error or causal training claim.')])
    (output/'methods_report.md').write_text('Read-only diagnosis of issued packets and original calibrator parameters. '
        'Verify packet hashes and each selected parameter SHA256. Compare valid-time ranges before attributing missing references. '
        'Physical constraint Td<=T is checked on native K values. Probability abstention is compared with the selected bank and its saved support guard. '
        'Counts are not independent observations; no model fitting, correction or operational promotion. Seed is null: deterministic audit.', encoding='utf8')
    (output/'results_report.md').write_text('# Weather diagnosis\n\n'+json.dumps(summary, indent=2)+'\n\n'
        'VERIFIED: refer to CSV for exact reasons and grid coordinates. NOT_AVAILABLE: output forecast skill because the reference window does not overlap eligible output times. '
        'Input-source comparisons are not output forecast errors. Physical inconsistency establishes an invalid relationship in issued fields, not its training-level cause. '
        'Expected probability abstention is preserved; no zero filling. NO-GO for operational skill claims or automatic retraining from these diagnostics alone.', encoding='utf8')
    (output/'sources').mkdir(exist_ok=True)
    (output/'sources/operational_verification.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT, output, freeze(ROOT, list(dict.fromkeys(inputs))), started, dict(phase=5, status='VERIFIED_DIAGNOSTICS_NOT_FORECAST_SKILL'))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['run', 'verify', 'diagnose'])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--clock', type=utc)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--reference-edition', choices=['0001', '0005'], default='0005')
    args = parser.parse_args()
    if args.command == 'run' and args.clock is None:
        parser.error('A frozen --clock with timezone is required')
    try:
        if args.command == 'diagnose':
            if args.source is None: parser.error('diagnose requires --source verification output')
            result = diagnose(args.source, args.output)
        else: result = run(args.output, args.clock, reference_edition=args.reference_edition) if args.command == 'run' else verify(args.output)
    except Exception as error:
        if args.output.is_dir() and not (args.output / 'artifact_manifest.json').exists() and not (args.output / 'failed_run.json').exists():
            write(args.output / 'failed_run.json', dict(status='INCOMPLETE_NOT_ACCEPTED', error_type=type(error).__name__))
        raise
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == 'verify' and not result['verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

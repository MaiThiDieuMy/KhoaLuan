"""Phase 4A: local metadata evidence and proposed contracts. No acquisition or fit.

Run from repository root. The byte-verified Phase 0 full scan is reused; bounded
ecCodes header probes are explicitly not described as another complete decode.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATASET = Path('data/weather/research/era5_state/era5_surface_6h_v1_20261121')
P3 = Path('reports/weather_ai/phase3/phase3_kaggle_v1_20261122')
FROZEN = Path('reports/weather_ai/baselines/phase3_frozen_v1_20261122')
PRUNE = {'.git', 'node_modules', '__pycache__', '.pytest_cache', '.venv',
         'venv', 'site-packages', 'dist'}
RAW_EXT = {'.grib', '.grib2', '.grb', '.grb2', '.nc', '.nc4', '.netcdf'}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2,
                                   allow_nan=False) + '\n', encoding='utf-8')


def table(path, records, columns=None):
    records = list(records)
    keys = columns or list(dict.fromkeys(k for row in records for k in row))
    if not keys:
        keys = ['status', 'reason']
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for row in records:
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                        for k, v in row.items()})


def grid(domain):
    """Use exact quarter-degree integer coordinates, never a rounded join."""
    values = [domain[k] * 4 for k in ['north', 'south', 'west', 'east', 'step']]
    if any(v != int(v) for v in values) or domain['step'] != .25:
        raise ValueError('Contract requires exact quarter-degree grid')
    n, s, w, e, step = map(int, values)
    if n < s or e < w or not step:
        raise ValueError('Invalid bounds')
    return np.arange(n, s - 1, -step) / 4, np.arange(w, e + 1, step) / 4


def exact_subgrid(target_lat, target_lon, domain):
    lat, lon = grid(domain)
    if not set(target_lat).issubset(lat) or not set(target_lon).issubset(lon):
        raise ValueError('Coordinates do not match exactly')
    return [int(np.where(lat == x)[0][0]) for x in target_lat], [int(np.where(lon == x)[0][0]) for x in target_lon]


def independent_pressure(metadata):
    return (metadata.get('typeOfLevel') == 'isobaricInhPa'
            and metadata.get('dataType') == 'an'
            and metadata.get('class') == 'ea'
            and metadata.get('stepType') == 'instant')


def geopotential(value, short_name, unit):
    if short_name == 'z' and unit in {'m**2 s**-2', 'm2 s-2', 'm^2 s^-2'}:
        return np.asarray(value)
    if short_name == 'gh' and unit in {'gpm', 'geopotential metre'}:
        return np.asarray(value) * 9.80665
    raise ValueError('Unverified geopotential/height contract')


def pressure_qc(values, surface_pressure_pa, level_hpa, variable):
    """Return flags without replacing observations. q has no arbitrary high cap."""
    values, sp = np.broadcast_arrays(np.asarray(values), np.asarray(surface_pressure_pa))
    flags = np.zeros(values.shape, dtype=np.uint8)
    flags[~np.isfinite(values)] |= 1
    flags[~np.isfinite(sp) | (sp <= 0)] |= 2
    flags[level_hpa * 100 > sp] |= 4
    if variable == 'q':
        flags[(values < 0) | (values > 1)] |= 8
    if variable == 't':
        flags[values <= 0] |= 8
    return flags


def support_indices(origins, n_time, history=28, horizon=60):
    origins = np.asarray(origins, dtype=int)
    if np.any(origins < history - 1) or np.any(origins + horizon >= n_time):
        raise ValueError('Window outside timeline')
    x = origins[:, None] - np.arange(history - 1, -1, -1)
    y = origins[:, None] + np.arange(1, horizon + 1)
    return x, y


def valid_windows(origins, hours, good, history=28, horizon=60):
    x, y = support_indices(origins, len(hours), history, horizon)
    all_indices = np.concatenate([x, y], axis=1)
    continuous = np.all(np.diff(hours[all_indices], axis=1) == 6, axis=1)
    return continuous & np.all(good[all_indices], axis=1)


def label_disjoint(origins_a, origins_b, hours, horizon=60):
    ya = hours[np.asarray(origins_a)[:, None] + np.arange(1, horizon + 1)]
    yb = hours[np.asarray(origins_b)[:, None] + np.arange(1, horizon + 1)]
    return not np.intersect1d(ya, yb).size


def estimate(domain, timestamps, channels, raw_fields, assumptions):
    lat, lon = grid(domain)
    cells = len(lat) * len(lon)
    n = int(timestamps)
    processed = n * cells * channels * assumptions['processed_float_bytes']
    qc = n * cells * channels * assumptions['qc_bytes_per_value']
    lineage = n * cells * channels * assumptions['lineage_bytes_per_value']
    lo = n * raw_fields * (cells * assumptions['grib_bits_low'] / 8 + assumptions['grib_header_bytes_low'])
    hi = n * raw_fields * (cells * assumptions['grib_bits_high'] / 8 + assumptions['grib_header_bytes_high'])
    return dict(grid_cells=cells, timestamps=n, processed_channels=channels,
                raw_fields_per_6h=raw_fields, raw_low_bytes=int(lo), raw_high_bytes=int(hi),
                processed_values_bytes=processed, qc_bytes=qc, lineage_bytes=lineage,
                retained_high_bytes=int((hi + processed + qc + lineage) * assumptions['retention_multiplier']),
                status='PROPOSED', reason='Arithmetic scenario; no measured GRIB ratio/queue/activation memory')


def discover(root, extensions):
    found = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in PRUNE)
        for name in sorted(files):
            p = Path(base) / name
            if p.suffix.lower() in extensions:
                found.append(p.relative_to(root).as_posix())
    return sorted(found)


def context_files(root):
    paths = ['AGENTS.md', 'README.md', 'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md',
             'docs/weather/WEATHER_AI_PHASE4A_DESIGN.md', 'configs/weather_ai_phase4a.json',
             'reports/weather_ai/research_plan.md', 'reports/weather_ai/data_readiness_audit.md',
             'reports/weather_ai/data_inventory.csv', 'reports/weather_ai/variable_coverage.csv',
             'reports/weather_ai/model_feasibility.md', str(DATASET / 'schema.json'),
             str(DATASET / 'manifest.json'), str(DATASET / 'normalization.json'),
             'reports/weather_ai/phase1/era5_surface_6h_v1_20261121/dataset_report.md',
             str(FROZEN / 'baseline_registry.json'), str(FROZEN / 'train_origins.parquet'),
             str(P3 / 'predictions/origins_validation.parquet'), str(P3 / 'predictions/origins_test.parquet'),
             'pipelines/weather/multilevel_readiness.py', 'tests/test_weather_ai_multilevel_readiness.py']
    for folder in ['phase2', 'phase2b', 'phase2c', 'phase3']:
        for experiment in sorted((root / 'reports/weather_ai' / folder).glob('*')):
            if not experiment.is_dir():
                continue
            for pattern in ['*.md', '*manifest.json', '*receipt.json', 'models/*registry.json',
                            'models/*contract.json']:
                paths.extend(p.relative_to(root).as_posix() for p in experiment.glob(pattern) if p.is_file())
    paths.extend(p.relative_to(root).as_posix() for p in (root / P3).glob('*.csv'))
    for phase in ['phase2b_reviews', 'phase2c_reviews', 'phase3_reviews']:
        paths.extend(p.relative_to(root).as_posix() for p in (root / 'reports/weather_ai' / phase).rglob('*.md'))
    return sorted(set(p.replace('\\', '/') for p in paths))


def header_probes(root, raw_rows, out):
    import eccodes as ec
    # One representative for every source/definition; cap each decode explicitly.
    picked = {}
    for row in raw_rows:
        if row['kind'] != 'GRIB':
            continue
        defs = json.loads(row['phase0_metadata'])
        for d in defs:
            k = (row['source'], d.get('typeOfLevel'), d.get('level'), d.get('shortName'), d.get('grid_md5'))
            picked.setdefault(k, row['path'])
    paths = sorted(set(picked.values()))
    records = []
    keys = ['shortName', 'typeOfLevel', 'level', 'units', 'class', 'dataType', 'stepType',
            'startStep', 'endStep', 'dataDate', 'dataTime', 'validityDate', 'validityTime',
            'Ni', 'Nj', 'numberOfPoints', 'md5GridSection', 'number',
            'latitudeOfFirstGridPointInDegrees', 'latitudeOfLastGridPointInDegrees',
            'longitudeOfFirstGridPointInDegrees', 'longitudeOfLastGridPointInDegrees']
    for rel in paths:
        with (root / rel).open('rb') as f:
            for index in range(64):
                g = ec.codes_grib_new_from_file(f)
                if g is None:
                    break
                try:
                    row = dict(path=rel, message_index=index, status='VERIFIED', scope='bounded header probe, maximum64/file')
                    for k in keys:
                        try:
                            row[k] = ec.codes_get(g, k)
                        except ec.CodesInternalError:
                            row[k] = None
                    records.append(row)
                finally:
                    ec.codes_release(g)
    table(out / 'grib_header_probes.csv', records)
    return len(paths), len(records)


def raw_audit(root, out):
    old = pd.read_csv(root / 'reports/weather_ai/data_inventory.csv', keep_default_na=False)
    mapping = {r['path']: r for r in old.to_dict('records') if r['kind'] in ['GRIB', 'NetCDF']}
    paths = discover(root, RAW_EXT)
    rows, errors = [], []
    for rel in paths:
        p = root / rel
        previous = mapping.get(rel)
        before = p.stat()
        actual = digest(p)
        after = p.stat()
        same = bool(previous and actual == previous['sha256'] and before.st_size == int(previous['bytes'])
                    and before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns)
        row = dict(path=rel, kind=previous['kind'] if previous else p.suffix,
                   source=previous['source'] if previous else 'NOT_AVAILABLE', bytes=before.st_size,
                   sha256=actual, phase0_sha256=previous['sha256'] if previous else None,
                   hash_match=same, status='VERIFIED' if same else 'NOT_AVAILABLE',
                   scope='all current raw file bytes; inherited full-scan metadata only on match',
                   phase0_variables=previous['variables'] if same else None,
                   phase0_metadata=previous['metadata'] if same else None)
        rows.append(row)
        if not same:
            errors.append(rel)
    missing = sorted(set(mapping) - set(paths))
    table(out / 'raw_inventory.csv', rows)
    write_json(out / 'raw_scan_scope.json', dict(pruned_directories=sorted(PRUNE), extensions=sorted(RAW_EXT),
               includes_runtime=True, no_pickle_loaded=True, missing_since_phase0=missing,
               changed_or_new=errors, metadata_reused_only_after_hash_match=True))
    if errors or missing:
        raise ValueError(f'Raw corpus differs from locked full audit; inspect scope JSON: {len(errors)} changed/new, {len(missing)} missing')
    return rows


def coverage_tables(root, out, raw):
    old = pd.read_csv(root / 'reports/weather_ai/variable_coverage.csv', keep_default_na=False)
    # The source table contains both historical and probe rows; preserve all raw rows.
    selected = old[old.source.str.startswith(('ERA5', 'TIGGE'))].copy()
    selected['phase0_status'] = selected['status']
    selected['phase0_units'] = selected['units']
    selected['status'] = selected['status'].replace({'MISSING':'NOT_AVAILABLE','UNKNOWN':'NOT_AVAILABLE'})
    selected['phase4a_reason'] = ['confirmed local absence; raw corpus byte-identical to full audit' if s == 'MISSING' else
                                  'not verified in original scan; not inferred from filenames' if s == 'UNKNOWN' else
                                  'full-scan metadata inherited after raw SHA256 revalidation'
                                  for s in selected['phase0_status']]
    selected.loc[selected.units.isin(['UNKNOWN','MISSING']), 'units'] = None
    selected['evidence'] = 'Phase0 complete metadata scan + Phase4A raw byte SHA256 match; not a new complete decode'
    table(out / 'variable_level_coverage.csv', selected.to_dict('records'))
    upper = selected[(selected.typeOfLevel == 'isobaricInhPa') & (selected.status == 'VERIFIED')].copy()
    upper['independent_state_eligible'] = [independent_pressure(r) for r in upper.to_dict('records')]
    table(out / 'upper_air_inventory.csv', upper.to_dict('records'))
    rows = []
    for source in ['ERA5_historical', 'TIGGE_historical']:
        for level in [850, 500]:
            for var in ['t', 'q', 'u', 'v', 'z', 'gh']:
                match = upper[(upper.source == source) & (pd.to_numeric(upper.level) == level) & (upper.shortName == var)]
                present = len(match) > 0
                rows.append(dict(source=source, variable=var, level_hpa=level,
                    present=int(present), independent_state_eligible=int(present and source.startswith('ERA5')),
                    records=sum(float(x) for x in match.records if x != ''),
                    status='VERIFIED' if present else 'NOT_AVAILABLE',
                    reason='forecast is not reanalysis input' if present and source.startswith('TIGGE') else
                           ('confirmed absent from byte-verified local raw corpus' if not present else 'reanalysis'),
                    evidence='variable_level_coverage.csv; raw_inventory.csv'))
    table(out / 'gap_matrix.csv', rows)
    gaps = []
    for row in selected.to_dict('records'):
        if row['source'] not in ['ERA5_historical', 'TIGGE_historical']:
            continue
        for field, axis in [('valid_gap_ranges_at_cadence', 'valid'), ('issue_gap_ranges_at_cadence', 'issue')]:
            if row.get(field):
                for start, end, count in json.loads(row[field]):
                    gaps.append(dict(source=row['source'], variable=row['shortName'], level=row['level'],
                                     typeOfLevel=row['typeOfLevel'], axis=axis, start=start, end=end,
                                     missing_timestamps=count, cadence_hours=row.get('cadence_hours') if axis == 'valid' else row.get('issue_cadence_hours'),
                                     status='VERIFIED', evidence='byte-verified Phase0 full scan'))
    table(out / 'source_gaps.csv', gaps)
    return selected, upper


def processed_audit(root, out):
    import pyarrow.parquet as pq
    rows = []
    # Distinct from raw product absence: schema alone does not prove label semantics.
    for base in ['data/weather', 'data/canonical']:
        if not (root / base).exists():
            continue
        for rel in discover(root / base, {'.parquet'}):
            p = root / base / rel
            meta = pq.ParquetFile(p)
            rows.append(dict(path=p.relative_to(root).as_posix(), rows=meta.metadata.num_rows,
                columns=meta.schema_arrow.names, status='VERIFIED',
                scope='footer schema/count only; no claim that arbitrary column values are analysis',
                pressure_state_proof='NOT_AVAILABLE unless independently traced to reanalysis raw'))
    table(out / 'processed_schema_inventory.csv', rows)
    return len(rows)


def alignment(root, out, config):
    base = root / DATASET
    manifest = read_json(base / 'manifest.json')
    payloads = []
    for name, entry in manifest['files'].items():
        sha = digest(base / name)
        if sha != entry['sha256']:
            raise ValueError('Dataset payload mismatch: ' + name)
        payloads.append(dict(path=(DATASET / name).as_posix(), sha256=sha, bytes=(base / name).stat().st_size, status='VERIFIED'))
    table(out / 'canonical_payload_checks.csv', payloads)
    hours = np.load(base / 'valid_hour.npy', allow_pickle=False)
    qc = np.load(base / 'qc.npy', allow_pickle=False)
    good = ~np.any(qc != 0, axis=(1, 2, 3))
    timestamps = pd.to_datetime(hours, unit='h', utc=True)
    monthly = pd.DataFrame(dict(month=timestamps.strftime('%Y-%m'), complete=good.astype(int)))
    monthly = monthly.groupby('month').agg(expected_states=('complete', 'size'), complete_states=('complete', 'sum')).reset_index()
    monthly['missing_states'] = monthly.expected_states - monthly.complete_states
    monthly['status'] = 'VERIFIED'
    monthly['source'] = 'canonical qc.npy/valid_hour.npy, all seven variables and18cells'
    table(out / 'temporal_coverage_monthly.csv', monthly.to_dict('records'))
    segments = []
    edges = np.r_[0, np.where(np.diff(good.astype(int)) != 0)[0] + 1, len(good)]
    for a, b in zip(edges[:-1], edges[1:]):
        segments.append(dict(start=timestamps[a].isoformat(), end=timestamps[b - 1].isoformat(),
                             states=int(b - a), complete=bool(good[a]), status='VERIFIED'))
    table(out / 'canonical_segments.csv', segments)
    rows, origin_sets, history_union = [], {}, set()
    for split in ['train', 'validation', 'test']:
        p = root / (FROZEN / 'train_origins.parquet' if split == 'train' else P3 / f'predictions/origins_{split}.parquet')
        origins = pd.read_parquet(p)
        indices = origins.origin_index.to_numpy(dtype=int)
        assert origins.origin_hour.is_unique
        assert np.array_equal(hours[indices], origins.origin_hour)
        ok = valid_windows(indices, hours, good)
        if not ok.all():
            raise ValueError('Frozen cohort no longer satisfies surface contract')
        x, y = support_indices(indices, len(hours))
        unique = np.unique(x)
        history_union.update(unique.tolist())
        origin_sets[split] = indices
        rows.append(dict(split=split, frozen_surface_origins=len(indices), surface_window_valid=int(ok.sum()),
                         unique_required_upper_history_times=len(unique), upper_history_start=timestamps[unique[0]].isoformat(),
                         upper_history_end=timestamps[unique[-1]].isoformat(),
                         currently_eligible_multilevel_origins=0, rejected_missing_upper_air=len(indices),
                         reason='no local ERA5 pressure-level reanalysis; structural rejection, not a model experiment',
                         status='VERIFIED', history_steps=28, horizon_steps=60,
                         origin_file=p.relative_to(root).as_posix(), origin_sha256=digest(p)))
        table(out / f'required_upper_history_{split}.csv', [dict(valid_time=timestamps[i].isoformat(), valid_hour=int(hours[i]), split=split, status='VERIFIED') for i in unique])
    checks = []
    boundaries = dict(train=(None,'2024-01-01'),validation=('2024-01-16','2025-01-01'),test=('2025-01-16','2026-07-01'))
    for split,indices in origin_sets.items():
        lo,hi=boundaries[split]
        actual=timestamps[indices]
        passed=bool((actual < pd.Timestamp(hi,tz='UTC')).all() and (lo is None or (actual >= pd.Timestamp(lo,tz='UTC')).all()))
        assert passed
        checks.append(dict(check='origin_boundaries_'+split,passed=passed,status='VERIFIED',policy=f'[{lo},{hi}) UTC; no random split'))
    for a, b in [('train', 'validation'), ('validation', 'test'), ('train', 'test')]:
        passed = label_disjoint(origin_sets[a], origin_sets[b], hours)
        assert passed
        checks.append(dict(check=f'label_disjoint_{a}_{b}', passed=passed, status='VERIFIED',
                           policy='history overlap allowed; future labels never overlap; H60/360h origin embargo'))
    table(out / 'alignment_summary.csv', rows)
    table(out / 'leakage_checks.csv', checks)
    return dict(timeline=len(hours), complete=int(good.sum()), missing=int((~good).sum()),
                unique_upper_history_union=len(history_union), splits=rows, payloads=len(payloads),
                segments=segments)


def blueprints(config, out):
    variables = dict(t='temperature', q='specific_humidity', u='u_component_of_wind', v='v_component_of_wind', z='geopotential')
    rows, batch_rows = [], []
    for scope in ['pilot', 'full']:
        start = pd.Timestamp(config['pilot_start'] if scope == 'pilot' else config['request_start'])
        end = pd.Timestamp(config['pilot_end'] if scope == 'pilot' else config['request_end'])
        times = pd.date_range(start, end, freq='6h')
        month_keys = times.strftime('%Y-%m')
        for domain in config['domains']:
            d = domain['id']
            if d == 'D2' and scope == 'pilot':
                continue
            # D0 reuses canonical surface; expanded domains require new surface fields.
            channels, fields = (11, 11) if d == 'D0' else (18, 33)
            row = dict(scope=scope, domain=d, **estimate(domain, len(times), channels, fields, config['storage_assumptions']))
            row['lat_count'], row['lon_count'] = map(len, grid(domain))
            row['processed_gib'] = row['processed_values_bytes'] / 1024 ** 3
            row['retained_high_gib'] = row['retained_high_bytes'] / 1024 ** 3
            for speed in config['storage_assumptions']['network_mbps']:
                row[f'transfer_high_hours_{speed}mbps'] = row['raw_high_bytes'] * 8 / (speed * 10 ** 6) / 3600
            row.update(provider_queue_seconds=None, monetary_cost=None, actual_gpu_peak_bytes=None,
                       monetary_reason='no quote/account billing or measured runtime; do not substitute zero',
                       packed_formula='n_times*n_fields*(n_cells*bits/8+header);12/24bit+128/512B; values+QC+lineage; retentionx2')
            rows.append(row)
            requests = []
            periods = sorted(set(month_keys))
            for month in periods:
                subset = times[month_keys == month]
                request = dict(dataset='reanalysis-era5-pressure-levels', product_type=['reanalysis'],
                    variable=list(variables.values()), pressure_level=['850', '500'],
                    year=[month[:4]], month=[month[5:]], day=sorted(set(subset.strftime('%d'))),
                    time=['00:00', '06:00', '12:00', '18:00'],
                    area=[domain[k] for k in ['north', 'west', 'south', 'east']],
                    grid=[.25, .25], data_format='grib', download_format='unarchived')
                requests.append(request)
                batch_rows.append(dict(scope=scope, domain=d, month=month, timestamps=len(subset),
                                       pressure_messages=len(subset) * 10, status='PROPOSED', executed=False))
            write_json(out / 'acquisition_blueprints' / f'{scope}_{d}.json', dict(
                status='PROPOSED', execute=False, requests=requests,
                auxiliary_single_level=dict(dataset='reanalysis-era5-single-levels', variable=['surface_pressure'],
                                             same_time_and_grid=True),
                expanded_surface=None if d == 'D0' else dict(instantaneous=['2m_temperature', '2m_dewpoint_temperature', '10m_u_component_of_wind', '10m_v_component_of_wind'],
                    hourly_accumulations=['total_precipitation', 'surface_net_solar_radiation', 'surface_net_thermal_radiation'],
                    request_every_hour=True, required_intervals='six complete prior hours per6h state; first request starts6h earlier'),
                retry_resume=dict(max_attempts=5, backoff='logged exponential with jitter; acquisition seed logged separately',
                                  atomic_partial=True, verify_sha256_and_decoded_headers_before_complete=True),
                limitations='Design schema; exact CDS form/API accepted fields must be confirmed by separate authorized pilot; no API call made'))
    table(out / 'acquisition_batches.csv', batch_rows)
    table(out / 'cost_estimates.csv', rows)
    memory = []
    for domain in config['domains']:
        cells = np.prod([len(x) for x in grid(domain)])
        for batch in config['storage_assumptions']['batch_origins']:
            # Values17 + masks10; sp auxiliary QC only, not a predictor.
            inputs = int(batch * 28 * cells * 27 * 4)
            targets = batch * 60 * 18 * 7 * 4
            memory.append(dict(domain=domain['id'], batch_origins=batch, input_bytes=inputs,
                               target_bytes=targets, total_tensor_mib=(inputs + targets) / 1024 ** 2,
                               activation_peak_bytes=None, optimizer_peak_bytes=None, status='PROPOSED',
                               reason='tensor lower bound only; excludes activations, grads, parameters, loader, caches'))
    table(out / 'memory_estimates.csv', memory)
    a = config['aurora']
    cells = int(np.prod(a['global_grid']))
    variable_levels = len(a['surface']) + len(a['atmospheric']) * len(a['levels_hpa'])
    table(out / 'aurora_resource_estimates.csv', [dict(
        scenario='recommended global batch1 physical float32 tensors', grid_cells=cells,
        input_bytes=cells * (a['history'] * variable_levels + len(a['static'])) * 4,
        one_step_output_bytes=cells * variable_levels * 4,
        listed_checkpoint_approx_decimal_gb=a['checkpoint_listing_approx_decimal_gb'],
        measured_gpu_peak_bytes=None, measured_runtime_seconds=None, status='PROPOSED',
        reason='tensor arithmetic, not GPU capacity estimate; excludes encoding/attention/activations/weights/optimizer')])
    return rows


def source_matrices(config, out):
    base = 'https://microsoft.github.io/aurora/'
    aurora = []
    def add(component, required, current, status, reason, url):
        aurora.append(dict(component=component, required=required, local_existing=current, status=status,
                           reason=reason, official_source=url, execution_gate='NO-GO'))
    add('surface', '2t,10u,10v,msl', '3/4 on18cells; msl absent', 'NOT_AVAILABLE', 'local ERA5 msl/global field missing', base+'models.html')
    add('static', 'lsm,slt,z', '0/3 verified compatible global statics', 'NOT_AVAILABLE', 'core excludes soil; slt contract needs a separate explicit scope decision; do not zero-fill', base+'batch.html')
    add('atmosphere', 't,u,v,q,z x13levels', '0/65 reanalysis fields', 'NOT_AVAILABLE', '850/500-only acquisition would give10/65, not standard pretrained contract', base+'models.html')
    add('levels_hpa', config['aurora']['levels_hpa'], [], 'NOT_AVAILABLE', 'all thirteen required in fixed order', base+'models.html')
    add('grid', 'recommended pretrained721x1440,0.25deg global', '6x3 local', 'NOT_AVAILABLE', 'small regional architecture capability does not prove pretrained skill or global compatibility', base+'models.html')
    add('history', '2 states6h apart', 'continuous canonical segments only', 'VERIFIED', 'local cadence available; global multisource state absent; not operational', base+'batch.html')
    add('units_order', 'physical unnormalized; lat descending; lon ascending[0,360); exact levels', 'surface units known', 'PROPOSED', 'adapter must preserve q,z units and signed winds; no adapter run', base+'batch.html')
    add('weights_remote', config['aurora']['checkpoint'], 'not downloaded or byte verified', 'VERIFIED', 'official code names checkpoint and HF revision; remote listing about5.03 decimalGB', 'https://huggingface.co/microsoft/aurora/tree/'+config['aurora']['hf_revision'])
    add('code_pin', 'exact compatible code commit/package version', None, 'NOT_AVAILABLE', 'official code/tool-text inspected; commit API inaccessible; source snapshots are not a git pin', 'https://github.com/microsoft/aurora/blob/main/aurora/model/aurora.py')
    add('license', 'MIT software/remote repo metadata; retain notice; upstream data terms independent', 'official text inspected', 'VERIFIED', 'does not resolve all operational/source rights', 'https://github.com/microsoft/aurora/blob/main/LICENSE.txt')
    add('hardware', 'measured memory/runtime for selected batch/grid', None, 'NOT_AVAILABLE', 'A10080GB tested finetune documentation is not minimum GPU requirement; no local fit or weights', base+'finetuning.html')
    add('output', 'base4surface+5x13atmos;6h autoregression', 'matched targets only2t,10u,10v', 'VERIFIED', 'no native2d,tp,ssr,str in this checkpoint; no fabricated missing metrics; 60steps untested', base+'models.html')
    add('adaptation', 'freeze code/weights/data, benchmark domain/source shift and rollout', None, 'PROPOSED', 'new training scope required; no weights/data/training authorized now', base+'beware.html')
    table(out / 'aurora_feasibility.csv', aurora)
    rows = [dict(source='GDAS/GFS true ANL', official_product='gdas/gfs.tHHz.pgrb2.0p25.anl',
       analysis_times_utc='00,06,12,18', cadence_hours=6, grid='0.25deg global',
       variables_levels='TMP,SPFH,UGRD,VGRD,HGT at850/500; surface instantaneous inventory; not proof of complete prior accumulated fluxes',
       actual_available_at=None, measured_latency_minutes=None, scheduled_latency_minutes=None,
       status='VERIFIED', evidence_scope='official text ANL inventory, not downloaded GRIB payload',
       retention='short rolling server; actual retention SLA NOT_AVAILABLE; persist own >=7day warm history',
       access='public official inventory; dated atmos subdirectory tool request failed; payload access not verified',
       license='NOAA/NWS public information terms; third-party/SLA limits still apply',
       shift='assimilation/model/orography/regrid/soil+flux definitions differ from ERA5',
       fallback='skip independent forecast if complete pre-cutoff state absent; report separately any labelled service fallback',
       gate='NO-GO ingestion now; PROPOSED availability/header/flux pilot',
       official_source='https://www.nco.ncep.noaa.gov/pmb/products/gfs/gdas.t00z.pgrb2.0p25.anl.shtml'),
       dict(source='ECMWF IFS analysis', official_product='od:oper:an', analysis_times_utc='00,06,12,18',
       cadence_hours=6, grid='access-dependent; not payload verified', variables_levels='need fields/levels via actual entitlement; not assumed from Open Data forecasts',
       actual_available_at=None, measured_latency_minutes=None, scheduled_latency_minutes=340,
       status='VERIFIED', evidence_scope='official pre-schedule table;00Z analysis scheduled05:40Z; schedule not measured delivery',
       retention='authenticated archive/entitlement unknown', access='account/analysis rights/fees NOT_AVAILABLE; Open Data forecast subset not analysis access',
       license='actual analysis entitlement terms must be checked', shift='operational IFS != ERA5 reanalysis; version and assimilation changes',
       fallback='same complete-state/cutoff gate; do not replace missing state with future forecast',
       gate='NO-GO until access+delivery+contract verified',
       official_source='https://confluence.ecmwf.int/spaces/DAC/pages/394237130/Pre-Schedule+Delivery'),
       dict(source='ERA5T/final', official_product='ERA5 preliminary/final reanalysis', analysis_times_utc='hourly',
       cadence_hours=1, grid='0.25deg regular CDS', variables_levels='surface and pressure-level reanalysis catalog; local only7surface',
       actual_available_at=None, measured_latency_minutes=None, scheduled_latency_minutes=None,
       status='VERIFIED', evidence_scope='official documentation:ERA5T~5days; final2-3months; not project delivery log',
       retention='historical archive', access='CDS account/API/license acceptance; no authenticated request made',
       license='CDS dataset CC-BY terms; source/version attribution', shift='preliminary can change; final uses later information',
       fallback='delayed verification/retraining only; cannot be current operational initialization',
       gate='GO delayed-reference design; NO-GO current state',
       official_source='https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation')]
    table(out / 'initial_state_sources.csv', rows)
    availability = []
    for r in rows:
        availability.append(dict(source=r['source'], actual_available_at=None, actual_first_seen=None,
            poll_interval_seconds=None, measured_latency_seconds=None, status='NOT_AVAILABLE',
            reason='no polling/download/operational ingestion in Phase4A; official schedule is not actual availability',
            proposed_log='valid_time,product_reference,first_seen,complete_at,validated_at,revision,sha256,poll_interval,censoring',
            requirement='every predictor available_at<=service cutoff; origin state time distinct from serving time'))
    table(out / 'source_availability.csv', availability)
    contract=[]
    units=dict(t='K',q='kg kg-1',u='m s-1',v='m s-1',z='m2 s-2')
    for level in config['pressure_levels_hpa']:
        for var in config['pressure_variables']:
            contract.append(dict(variable=var,level_hpa=level,unit=units[var],step_type='instant',
                cadence_hours=6,required_product='ERA5 reanalysis',status='PROPOSED',
                interval='instant at valid_time',available_at='null historical; never valid_time substitute',
                qc='finite; physically valid q/T; below_ground p*100>sp; provenance and duplicates resolved; no clipping',
                lineage='source/version/request_id/raw_sha256/message_offset/metadata/grid/unit conversion/QC'))
    contract.append(dict(variable='sp',level_hpa=None,unit='Pa',step_type='instant',cadence_hours=6,
        required_product='ERA5 single-level reanalysis',status='PROPOSED',interval='instant at valid_time',
        available_at='null historical',qc='positive finite; same grid/time',lineage='same raw lineage; auxiliary QC, not new predictor'))
    table(out/'pressure_input_contract.csv',contract)
    design=(out/'sources/context/docs/weather/WEATHER_AI_PHASE4A_DESIGN.md').read_text(encoding='utf-8')
    urls=sorted(set(re.findall(r'https://[^\s)]+',design)))
    table(out/'source_evidence.csv',[dict(url=url,status='VERIFIED',scope='official documentation or model code/tool-text inspected; not downloaded weather/weight payload',
        snapshot_folder='sources/external_evidence',limitations='tool-text excerpts may omit page content; exact code commit and actual availability not verified') for url in urls])
    return aurora, rows


def configuration_tables(config, out):
    rows = [dict(arm='M0', status='VERIFIED', role='frozen Phase3 point-mean reference', levels='surface', domain='D0', seeds=3,
                 new_fits=0, capacity='accepted original20455params; not a capacity-matched causal control', cohort='new intersection re-score only after data gate')]
    for arm in config['phase4b']['core_new_arms'] + config['phase4b']['spatial_new_arms']:
        level = 'surface+850+500' if arm.startswith('M3') else 'surface+850' if arm.startswith('M1') else 'surface+500' if arm.startswith('M2') else 'surface'
        rows.append(dict(arm=arm, status='PROPOSED', role='spatial2x2control' if 'spatial' in arm else 'level/capacity matched control',
                         levels=level, domain='D1' if arm.endswith('D1') else 'D0', seeds=3, new_fits=3,
                         capacity='same input slots/masks,width32,kernel,dilations,loss,optimizer and budget within contrast; count params before run',
                         cohort='one frozen common valid intersection for each preregistered contrast; paired subset sensitivity if different'))
    rows.append(dict(arm='M5 Aurora', status='PROPOSED', role='conditional separate contract/domain/compute; not architecture-only comparison',
                     levels='13levels', domain='global recommended pretrained', seeds=None, new_fits=None,
                     capacity='NOT_AVAILABLE', cohort='common2t/10u/10v only if future gates satisfied'))
    table(out / 'configuration_comparison.csv', rows)
    table(out / 'model_comparison.csv', [dict(model='Phase4B all proposed challengers', split='NOT_AVAILABLE', metric='MAE/RMSE/Bias/skill/rain/CRPS',
          value=None, unit=None, status='NOT_AVAILABLE', reason='data-readiness phase; no predictions, training or forecasting evaluation executed')])
    metrics = [
       ('raw_hash_match_rate', 'matched_current_raw_files/discovered_raw_files', 'fraction', 'all current raw files', 'higher'),
       ('complete_state_rate', 'all7variables_and18cells_QC0_states/timeline_states', 'fraction', 'canonical timeline', 'higher'),
       ('incomplete_state_rate', 'not_all7variables_and18cells_QC0_states/timeline_states', 'fraction', 'canonical timeline; complement of complete_state_rate', 'lower'),
       ('multilevel_retention', 'origins_with_complete_surface_and_upper_history/frozen_origins', 'fraction', 'per split,L28,H60', 'higher'),
       ('raw_packed_estimate', 'n_time*n_fields*(n_cells*bits/8+header_bytes)', 'byte', 'acquisition scenario', 'neither; estimated'),
       ('input_tensor_estimate', 'batch*28*grid_cells*27*4', 'byte', 'values17+masks10; excludes activations', 'neither; estimated'),
       ('MAE', 'mean(abs(forecast-reference))', 'target unit', 'paired origin/lead/variable/grid cohort', 'lower; NOT_AVAILABLE Phase4A'),
       ('RMSE', 'sqrt(mean((forecast-reference)^2))', 'target unit', 'same cohort', 'lower; NOT_AVAILABLE Phase4A'),
       ('Bias', 'mean(forecast-reference)', 'target unit', 'same cohort', 'positive=overprediction; NOT_AVAILABLE Phase4A'),
       ('skill', '1-loss_model/loss_baseline', '1', 'name loss/baseline;denominator0=unavailable', 'higher'),
       ('POD', 'hits/(hits+misses)', '1', 'same rain threshold/6h interval;denominator0=unavailable', 'higher'),
       ('FAR', 'false_alarms/(hits+false_alarms)', '1', 'same event;NOT probability of false detection', 'lower'),
       ('CSI', 'hits/(hits+misses+false_alarms)', '1', 'same event', 'higher'),
       ('ETS', '(hits-random_hits)/(hits+misses+false_alarms-random_hits);random_hits=(hits+misses)*(hits+false_alarms)/N', '1', 'same event', 'higher'),
       ('Brier', 'mean((p-event)^2)', '1', 'only real probability products;NOT_AVAILABLE Phase4A', 'lower'),
       ('CRPS', 'mean_m|x_m-y|-sum_mn|x_m-x_n|/(2*M^2)', 'target unit', 'requires atmospheric distribution;optimization seeds not such ensemble', 'lower')]
    table(out / 'metric_dictionary.csv', [dict(metric=a, formula=b, unit=c, aggregation=d, direction_sign=e,
          status='PROPOSED' if a in ['raw_packed_estimate','input_tensor_estimate','MAE','RMSE','Bias','skill','POD','FAR','CSI','ETS','Brier','CRPS'] else 'VERIFIED') for a,b,c,d,e in metrics])


def render(report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    config = read_json(report / 'config.json')
    figures = report / 'figures'
    figures.mkdir(exist_ok=True)
    index = []
    common = f"Dataset: {config['dataset']} | model: NOT_AVAILABLE"
    def save(fig, name, title, source, caption, split, unit):
        fig.suptitle(title, fontsize=13)
        fig.text(.5, .014, common+'\n'+f"Phase4A {config['run_id']} | split: {split}", ha='center', va='bottom', fontsize=7)
        fig.tight_layout(rect=(0, .08, 1, .93))
        fig.savefig(figures / name, dpi=320, metadata={'Software': 'Phase4A reproducible metadata renderer'})
        plt.close(fig)
        index.append(dict(figure='figures/'+name, title=title, caption=caption, source_table=source,
                          split=split, dataset=config['dataset'], model='NOT_AVAILABLE', unit=unit, dpi=320,
                          status='VERIFIED' if 'PROPOSED' not in title else 'PROPOSED'))
    g = pd.read_csv(report / 'gap_matrix.csv')
    labels, arrays = [], []
    for source in ['ERA5_historical','TIGGE_historical']:
        for level in [850,500]:
            labels.append(source.replace('_historical','')+' '+str(level)+'hPa')
            arrays.append([int(g[(g.source==source)&(g.level_hpa==level)&(g.variable==v)].present.iloc[0]) for v in ['t','q','u','v','z','gh']])
    fig, ax = plt.subplots(figsize=(10,4.6))
    im=ax.imshow(arrays,vmin=0,vmax=1,cmap='Blues',aspect='auto')
    ax.set_xticks(range(6),['t','q','u','v','z','gh']);ax.set_yticks(range(4),labels)
    ax.set_xlabel('Variable (z and gh have different units)');ax.set_ylabel('Product / pressure level')
    for i,row in enumerate(arrays):
        for j,val in enumerate(row):ax.text(j,i,'Present' if val else 'Absent',ha='center',va='center',color='white' if val else 'black')
    fig.colorbar(im,ax=ax,ticks=[0,1],label='Local presence (0/1)')
    save(fig,'01_upper_coverage.png','VERIFIED local raw coverage; TIGGE is forecast', 'gap_matrix.csv',
         'Byte-verified inherited full-scan metadata. Present TIGGE fields are ineligible as independent reanalysis history. Absence is local, not provider availability.', 'all historical raw', 'binary presence')
    t = pd.read_csv(report / 'temporal_coverage_monthly.csv')
    fig,ax=plt.subplots(figsize=(11,4.5));x=pd.to_datetime(t.month)
    ax.bar(x,t.expected_states,width=25,color='#d8dce3',label='Timeline slots')
    ax.bar(x,t.complete_states,width=25,color='#147d92',label='Complete seven-variable states')
    ax.set_xlabel('Month (UTC)');ax.set_ylabel('6h states (18 cells each)');ax.legend(loc='lower left',bbox_to_anchor=(0,1.01),ncol=2,fontsize=8,frameon=False)
    save(fig,'02_temporal_coverage.png','VERIFIED canonical surface completeness','temporal_coverage_monthly.csv',
         'All7variables x18cells must pass QC. Counts are state timestamps, not independent weather events. First month starts at06Z.', 'all timeline', '6h timestamps')
    s = pd.read_csv(report / 'canonical_segments.csv');fig,ax=plt.subplots(figsize=(11,3.9))
    for r in s.to_dict('records'):
        start=pd.Timestamp(r['start']);end=pd.Timestamp(r['end'])+pd.Timedelta(hours=6)
        ax.barh(0,(end-start).total_seconds()/86400,left=start.to_pydatetime(),height=.5,color='#147d92' if r['complete'] else '#d26740')
    import matplotlib.dates as mdates
    ax.xaxis_date();ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
    ax.set_yticks([0],['Canonical surface']);ax.set_xlabel('UTC year');ax.set_ylabel('Source')
    ax.plot([],[],color='#147d92',lw=8,label='Complete');ax.plot([],[],color='#d26740',lw=8,label='QC/missing gap');ax.legend(loc='lower left',bbox_to_anchor=(0,1.01),ncol=2,fontsize=8,frameon=False)
    save(fig,'03_data_gaps.png','VERIFIED continuous runs and gaps; no bridging','canonical_segments.csv; source_gaps.csv',
         'Canonical gaps include hourly accumulation completeness. Detailed source/variable/issue gap intervals remain in source_gaps.csv; no interpolation used.', 'all timeline','UTC time')
    fig,ax=plt.subplots(figsize=(8.2,6.5))
    for d,color in zip(config['domains'],['#bd401d','#147d92','#7662ab']):
        la,lo=grid(d)
        ax.add_patch(Rectangle((d['west'],d['south']),d['east']-d['west'],d['north']-d['south'],fill=False,color=color,lw=2,label=f"{d['id']}: {len(la)}x{len(lo)}"))
    schema=read_json(report/'sources/context'/DATASET/'schema.json')
    lon,lat=np.meshgrid(schema['longitude'],schema['latitude']);ax.scatter(lon,lat,s=12,c='#bd401d',label='18 fixed targets')
    ax.set_xlim(99,121);ax.set_ylim(4,26);ax.set_aspect('equal');ax.set_xlabel('Longitude (degrees east)');ax.set_ylabel('Latitude (degrees north)');ax.legend(loc='upper left')
    save(fig,'04_spatial_domains.png','PROPOSED domains; VERIFIED target coordinates','config.json; sources/context/'+str(DATASET/'schema.json'),
         'Geographic rectangles, not a terrain/coastline map. D1 is a context pilot, D2 footprint sensitivity only. No optimal domain or skill claimed.', 'fixed target grid; proposed input domains','degrees')
    c=pd.read_csv(report/'cost_estimates.csv');c=c[c.scope=='full'];m=pd.read_csv(report/'memory_estimates.csv');m=m[m.batch_origins==8]
    fig,axes=plt.subplots(1,2,figsize=(11,4.8))
    axes[0].bar(c.domain,c.processed_gib,label='Float32 values');axes[0].bar(c.domain,c.retained_high_gib-c.processed_gib,bottom=c.processed_gib,label='Additional QC/lineage/raw/retention scenario')
    axes[0].set_ylabel('GiB (2^30 bytes)');axes[0].set_xlabel('Full-coverage input domain');axes[0].legend(fontsize=7)
    for i,v in enumerate(c.retained_high_gib):axes[0].text(i,v+.4,f'{v:.2f}',ha='center',fontsize=8)
    axes[1].bar(m.domain,m.total_tensor_mib,color='#147d92');axes[1].set_ylabel('MiB (2^20 bytes)');axes[1].set_xlabel('Domain; batch8, L28, H60')
    axes[1].set_title('Input+target tensor lower bound; excludes activations',fontsize=9)
    for i,v in enumerate(m.total_tensor_mib):axes[1].text(i,v+.8,f'{v:.2f}',ha='center',fontsize=8)
    save(fig,'05_resource_estimates.png','PROPOSED arithmetic scenarios; not measured RAM/GPU peaks','cost_estimates.csv; memory_estimates.csv',
         'D0 acquires10upper+sp only; expanded domains include new7surface+10upper+sp. Retention uses raw high scenario plus values/QC/lineage times2. Tensor footprint excludes optimizer/activations/cache.', 'proposed full coverage','GiB/MiB')
    a=pd.read_csv(report/'alignment_summary.csv');fig,ax=plt.subplots(figsize=(9,4.8));x=np.arange(len(a));w=.24
    ax.bar(x-w,a.frozen_surface_origins,w,label='Frozen surface origins')
    ax.bar(x,a.currently_eligible_multilevel_origins,w,label='Currently valid multi-level')
    ax.bar(x+w,a.rejected_missing_upper_air,w,label='Blocked: absent ERA5 upper-air')
    for i,n in enumerate(a.currently_eligible_multilevel_origins):ax.text(i,n+max(a.frozen_surface_origins)*.01,str(n),ha='center')
    ax.set_xticks(x,a.split);ax.set_ylabel('Forecast origins (all18targets,60leads)');ax.set_xlabel('Temporal split; L28/H60');ax.legend(fontsize=8)
    save(fig,'06_alignment_rejections.png','VERIFIED current alignment gate; no model evaluation','alignment_summary.csv',
         'Surface cases validate against original dataset QC/times. Zero upper-air cases reflects absent local ERA5 pressure-level inputs, not a measured forecast failure. Counts are correlated origins.', 'train/validation/test','forecast origins')
    table(report/'figure_index.csv',index)
    return index


ROADMAP = '''| Phase | Nội dung | Trạng thái |
|---|---|---|
| 0 | Data Audit | COMPLETED |
| 1 | ERA5 Surface Dataset | COMPLETED |
| 2 | ML Baselines | COMPLETED |
| 2B | Rainfall & SSR Research | COMPLETED |
| 2C | Decision Policy & Calibration | COMPLETED |
| 3 | Surface TCN | COMPLETED, offline only |
| 4A | Multi-level Data Readiness, Aurora & Initial-State Feasibility | CURRENT — readiness deliverable completed; no acquisition/training |
| 4B | Multi-level Kaggle Experiments | PENDING DATA |
| 5 | MOS/Bias/Residual Correction for independent AI forecast | PLANNED |
| 6 | Probabilistic P10/P50/P90, rain occurrence/amount, calibration, Brier/CRPS/coverage | PLANNED |
| 7 | ECMWF RAW/MOS V14/AI Full Benchmark | PLANNED |
| 8 | Operational initial state, ERA5T verification, MLOps, registry/retraining, self-host | PLANNED |
'''


def reports(out, config, summary, raw, estimates, probes, processed_count, guard):
    design = (out/'sources/context/docs/weather/WEATHER_AI_PHASE4A_DESIGN.md').read_text(encoding='utf-8')
    (out/'methods_report.md').write_text(design+'\n\n## Actual audit execution\n\n'
        'See environment.json, raw_scan_scope.json, grib_header_probes.csv and input_checks.csv. '
        'All raw bytes rehashed; inherited metadata only reused on exact match. Bounded probes do not repeat the original full decode. '
        'Canonical masks/times/window identities checked directly; no training, weights, network or full forecasting evaluator in this module. '
        'Processed footer inspection proves schema/count only, not arbitrary value semantics.\n',encoding='utf-8')
    sections = design.split('\n## ')
    for name, headings in [('acquisition_contract.md',['2.','3.']),('spatial_experiment_design.md',['4.']),
                           ('aurora_contract.md',['5.']),('operational_initial_state_design.md',['6.']),
                           ('phase4b_protocol.md',['7.']),('resource_assumptions.md',['8.'])]:
        text = '\n\n'.join('## '+s for s in sections[1:] if any(s.startswith(h) for h in headings))
        (out/name).write_text('# '+name.replace('_',' ').replace('.md','')+'\n\n'+text+'\n\nFull context: methods_report.md; config.json.\n',encoding='utf-8')
    raw_grib=sum(r['kind']=='GRIB' for r in raw)
    raw_nc=sum(r['kind']=='NetCDF' for r in raw)
    cost = next(x for x in estimates if x['scope']=='full' and x['domain']=='D1')
    result=f'''# Phase 4A — kết quả readiness/design

Ngày {config['report_date']}, Asia/Saigon. Experiment `{config['run_id']}`.
**VERIFIED** là bằng chứng local byte/metadata hoặc tài liệu chính thức với scope ghi rõ.
**PROPOSED** là thiết kế/ước tính chưa chạy. Không có forecast experiment mới.

## Corpus và khả năng ghép

**VERIFIED:** {len(raw)} raw files ({raw_grib} GRIB, {raw_nc} NetCDF) khớp SHA256 Phase0;
{sum(r['bytes'] for r in raw):,} bytes. Không có raw file mới/thay đổi trong scope đã quét.
Ba NetCDF là SciPy fixtures đã audit, không phải ERA5. ecCodes đọc trực tiếp
{probes[1]} headers từ {probes[0]} files, tối đa64/file; đây chỉ là spot check.
Full message/time/duplicate counts kế thừa scan Phase0 sau kiểm hash, không gọi là full decode mới.
{processed_count} Parquet footers được kiểm schema/count; không coi schema là chứng minh analysis.

**VERIFIED:** TIGGE historical có t/q/u/v ở850 và gh ở500, class ti/control forecast,
member0; không có đủ t/q/u/v/z ở cả hai tầng. `gh` gpm khác `z` m²/s².
**NOT_AVAILABLE — confirmed local absence:** ERA5 pressure-level reanalysis; sp hỗ trợ
below-ground QC và msl trong raw ERA5 đã audit. Không lấy TIGGE/Gold future forecasts thay thế.
Xem upper_air_inventory.csv, gap_matrix.csv, variable_level_coverage.csv và raw_inventory.csv.

**VERIFIED:** dataset surface có {summary['timeline']:,} timeline states, {summary['complete']:,}
complete states, {summary['missing']:,} incomplete slots. {summary['payloads']} payloads khớp manifest.
Các đoạn/gap, numerator/denominator và tháng nằm trong CSV; không fill hoặc tạo windows qua gap.
Frozen L28/H60 cohort vẫn hợp lệ: train/validation/test =
{' / '.join(str(r['frozen_surface_origins']) for r in summary['splits'])} origins.
Upper-air history support cần {' / '.join(str(r['unique_required_upper_history_times']) for r in summary['splits'])}
unique timestamps theo split, union **{summary['unique_upper_history_union']}**.
**0** origins có đủ ERA5 upper-air hiện tại ở cả3splits; đây là gate do thiếu nguồn,
không là model failure. Future surface labels giữa các split không trùng; history đã quan trắc được phép overlap.
`available_at` thật **NOT_AVAILABLE**: chỉ retrospective final ERA5, không operational replay.

## Thiết kế chốt và ước tính

**PROPOSED:** t,q,u,v,z cùng cả850/500hPa, instantaneous6h; sp cùng thời gian/lưới để
QC dưới địa hình; surface7biến giữ contract cũ. Không dùng sp/soil làm predictor mới trong đối chứng chính.
q là specific humidity kg/kg; z m²/s², chỉ chuyển gh[gpm]×9.80665 khi metadata xác nhận.
Full2014-01-01 00Z→2026-07-31 18Z gồm18.380 request times; pilot train-only7ngày28times.
Giữ old surface gaps; đủ upper-air không tự biến gap surface thành mẫu mới.

**PROPOSED:** D0 6×3=18cells; D1 41×41=1681cells,9–19°N/104–114°E là pilot context
ưu tiên; D2 81×81=6561cells,5–25°N/100–120°E chỉ sensitivity/cost. .25° exact subgrid,
target18điểm giữ nguyên. Không có bằng chứng D1/D2 có skill hơn; below-ground masks và
boundary halo là điều kiện gate. Spatial RF31cells, không coi D2 tự thêm context cho cùng RF.

**PROPOSED:** full D1 raw packed scenario {cost['raw_low_bytes']/1024**3:.3f}–{cost['raw_high_bytes']/1024**3:.3f}GiB,
float32 values {cost['processed_gib']:.3f}GiB, raw+values+QC+lineage retention×2
{cost['retained_high_gib']:.3f}GiB. Đây là phép tính có giả định12/24bit và header128/512B;
không phải compression ratio đã đo, không gồm provider staging/index/ZIP/cache overhead.
Transfer50Mbps ideal {cost['transfer_high_hours_50mbps']:.3f}h, chưa gồm queue/retry.
Chi phí tiền, queue thực, activation/GPU peak/runtime **NOT_AVAILABLE**, không gán0.
cost_estimates.csv và memory_estimates.csv có pilot/full từng domain và batch1/8/32.

**PROPOSED Phase4B:** M0 frozen; matched-capacity S0/M1/M2/M3 với cùng5biến ở mỗi tầng;
spatial2×2 controls cùng architecture tách domain và upper-air.8newarms×3seeds=24fits,
không gồm M0/M5. L28/H60(prefix1/4/12/28/60), same cohort/labels, train-only normalization,
validation selection; historical test đã xem là exploratory. Không tạo Kaggle training hay chạy fit ở4A.

## Aurora và initial state

**VERIFIED official contract / NOT_AVAILABLE local:** AuroraPretrained0.25 cần4surface,
3static,5atmos×13levels,2history và recommended global721×1440. Local chỉ3/4surface
trên18cells,0/65atmos,0/3compatibleglobalstatics. slt là soil static bắt buộc của contract
chuẩn nhưng không được cấp phép làm input ở scope hiện tại; không fill giả hoặc bỏ rồi gọi tương thích.
HF revision được ghi trong config; weights khoảng5.03decimalGB theo listing, chưa tải/hash.
Code git pin, measured GPU peak và60step rollout **NOT_AVAILABLE**. Output native chỉ khớp
2t/10u/10v trong7targets; không tạo metric tp/2d/SSR/STR. Aurora execution **NO-GO**.

**VERIFIED official docs:** GDAS/GFS có ANL inventory850/500; phân biệt với forecast f000.
ECMWF od:oper:an có lịch00Z→05:40Z (340min nominal), không phải delivery đo tại dự án;
analysis entitlement chưa xác minh. ERA5T~5ngày, final2–3tháng là delayed reference.
**NOT_AVAILABLE:** actual available_at/latency, payload rights/access/header check,7day history
đầy đủ và tp/SSR/STR6h không dùng future forecast. Cần source-shift và field/flux adapter
validation; tự host model không tự cung cấp state. Operational **NO-GO** hiện tại.

## Giới hạn, thất bại và tính tái lập

Không có metric forecast/learning curve/prediction/trial mới; model_comparison ghi
NOT_AVAILABLE. Không suy Phase3 có lợi upper-air nhân quả hoặc15day skill.
Official web snapshots là tool-text, không raw HTTP full source/git checkout. GitHub commit API,
dated NOAA atmos directory không đọc được; không suy sản phẩm không tồn tại. LICENSE path
đầu tiên404 được sửa sang LICENSE.txt. Actual requests/billing/GPU chưa đo.
Historic unlogged attempts không thể đếm0; failed build marker được giữ nếu có.
Production guard so với baseline: **{len(guard)} protected files unchanged**;
không sửa MOS V14, RAG, old experiments hoặc raw/Gold. Xem protection_guard.json.
6PNG>=300DPI sinh từ CSV/config khóa bởi render; CSV nguồn/captions nằm trong figure_index.csv.
Visual QA và test log được lưu riêng, không đồng nhất byte reproduction với layout approval.

## Gates và full roadmap

**GO có điều kiện — acquisition design:** pilot upper-air+sp sau một lệnh thực hiện riêng,
kiểm account/license/header/unit/time/grid/below-ground/size; full acquisition chỉ sau pilot pass.
Gate này không tải dữ liệu. **NO-GO Phase4B training** khi joint dataset chưa có;
**NO-GO Aurora execution** và **NO-GO operational/promote**. Phase4A readiness deliverable
đã hoàn tất trong phạm vi đã nêu; trạng thái roadmap vẫn CURRENT theo yêu cầu.

{ROADMAP}
'''
    (out/'results_report.md').write_text(result,encoding='utf-8')
    (out/'phase4a_conclusion.md').write_text('# Phase4A conclusion\n\n'+result[result.index('## Gates'):],encoding='utf-8')
    table(out/'gate_report.csv', [dict(branch=b, decision=d, status=s, conditions=c) for b,d,s,c in [
        ('ERA5 pressure-level pilot acquisition','CONDITIONAL GO','PROPOSED','separate execution instruction; accepted account/license;28time D0/D1 pilot; exact metadata/QC and size checks'),
        ('ERA5 full acquisition','HOLD','PROPOSED','pilot accepted; measured size/queue/resource budget; no request executed'),
        ('Phase4B Kaggle training','NO-GO','VERIFIED','missing compatible reanalysis upper-air and below-ground QC; lock cohort/manifest before fit'),
        ('Aurora execution','NO-GO','VERIFIED','global inputs/statics/code pin/weights/resource/output gate; soil static not authorized'),
        ('operational independent forecasting','NO-GO','VERIFIED','actual available_at, complete7day history+flux, source-shift and prospective evaluation absent'),
        ('MOS V14/RAG production','UNCHANGED','VERIFIED','production guard equality; no promote')]])
    (out/'gate_report.md').write_text((out/'phase4a_conclusion.md').read_text(encoding='utf-8'),encoding='utf-8')


def verify(report, check_inputs=True):
    manifest=read_json(report/'experiment_manifest.json')
    errors=[]
    for rel,expected in manifest['outputs'].items():
        p=report/rel
        if not p.is_file() or digest(p)!=expected['sha256']:
            errors.append('output:'+rel)
    if check_inputs:
        for r in manifest['inputs']:
            p=ROOT/r['path']
            if not p.is_file() or digest(p)!=r['sha256']:
                errors.append('input:'+r['path'])
    if errors:
        raise ValueError('Manifest verification failed: '+str(errors[:20]))
    return dict(status='VERIFIED', outputs=len(manifest['outputs']), inputs=len(manifest['inputs']), check_inputs=check_inputs)


def build(config_path, report_date, run_id, external_evidence):
    from pipelines.weather.era5_state_dataset import protection_guard
    config=read_json(config_path)
    if report_date != config['report_date'] or run_id != config['run_id']:
        raise ValueError('Use a new config with matching report date/run ID, not an unrecorded override')
    for flag in ['allow_weather_download','allow_weights_download','allow_training','allow_production_changes']:
        if config[flag]:raise ValueError('Phase4A permissions forbid '+flag)
    out=ROOT/'reports/weather_ai/phase4a'/run_id
    if out.exists():raise FileExistsError('Immutable run exists; choose a new run/config ID')
    out.mkdir(parents=True)
    write_json(out/'INCOMPLETE.json',dict(status='RUNNING',started_at=datetime.now(timezone.utc).isoformat()))
    try:
        before=protection_guard(ROOT)
        if before!=read_json(ROOT/FROZEN/'baseline_registry.json')['production_guard']:
            raise ValueError('Production guard differs from frozen baseline')
        write_json(out/'config.json',config)
        inputs=[]
        for rel in context_files(ROOT):
            p=ROOT/rel
            if not p.is_file():raise FileNotFoundError('Required context: '+rel)
            dest=out/'sources/context'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,dest)
            inputs.append(dict(path=rel,bytes=p.stat().st_size,sha256=digest(p),status='VERIFIED',scope='snapshot read; original immutable'))
        external=[]
        for p in sorted(Path(external_evidence).resolve().iterdir()):
            if not p.is_file() or p.suffix not in ['.txt', '.json', '.log']:
                continue
            dest=out/'sources/external_evidence'/p.name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
            external.append(dict(path=p.relative_to(ROOT).as_posix(),bytes=p.stat().st_size,sha256=digest(p),status='VERIFIED',scope='official documentation tool-text or observed local test/development log; not payload or git source pin'))
        if len(external)<7:raise ValueError('Missing official evidence snapshots')
        inputs.extend(external)
        raw=raw_audit(ROOT,out)
        inputs.extend(dict(path=r['path'],bytes=r['bytes'],sha256=r['sha256'],status='VERIFIED',scope='raw byte revalidation') for r in raw)
        print(f'Raw hash revalidation PASS: {len(raw)} files',flush=True)
        coverage,upper=coverage_tables(ROOT,out,raw)
        probes=header_probes(ROOT,raw,out)
        print(f'Bounded ecCodes probes: {probes}',flush=True)
        processed_count=processed_audit(ROOT,out)
        summary=alignment(ROOT,out,config)
        for r in pd.read_csv(out/'canonical_payload_checks.csv').to_dict('records'):
            if r['path'] not in {x['path'] for x in inputs}:inputs.append(dict(**r,scope='canonical payload manifest verified'))
        estimates=blueprints(config,out)
        source_matrices(config,out)
        configuration_tables(config,out)
        after=protection_guard(ROOT)
        assert before==after
        write_json(out/'protection_guard.json',dict(before=before,after=after,unchanged=before==after,status='VERIFIED'))
        metrics=[]
        for name,num,den,unit,scope in [
            ('raw_hash_match_rate',len(raw),len(raw),'fraction','all current raw files'),
            ('complete_state_rate',summary['complete'],summary['timeline'],'fraction','all7vars18cells,canonical6h'),
            ('incomplete_state_rate',summary['missing'],summary['timeline'],'fraction','QC/missing canonical slots')]:
            metrics.append(dict(metric=name,numerator=num,denominator=den,value=num/den,unit=unit,scope=scope,
                                split='all',status='VERIFIED',evidence='raw_inventory.csv' if name.startswith('raw') else 'temporal_coverage_monthly.csv'))
        for r in summary['splits']:
            metrics.append(dict(metric='multilevel_retention',numerator=0,denominator=r['frozen_surface_origins'],value=0,
                unit='fraction',scope='confirmed absent local ERA5 pressure-level history',split=r['split'],status='VERIFIED',evidence='alignment_summary.csv'))
        table(out/'processing_metrics.csv',metrics)
        table(out/'input_checks.csv',inputs)
        limitations=[
            ('forecast_skill','NOT_AVAILABLE','Phase4A does not train/evaluate; RQ1-3 are hypotheses'),
            ('upper_air_local','NOT_AVAILABLE','confirmed absent from raw full inventory byte revalidation; TIGGE forecast is ineligible'),
            ('processed_semantics','NOT_AVAILABLE','footer schema is not independent proof of product semantics; traced canonical manifests only'),
            ('actual_availability','NOT_AVAILABLE','no polling/payload ingestion; valid_time is not available_at'),
            ('actual_cost_runtime','NOT_AVAILABLE','estimates exclude provider queue, staging, indexes, ZIP/cache and measured GPU activations; no quote/invoice'),
            ('code_pin_aurora','NOT_AVAILABLE','GitHub commit API request failed; official tool-text is not exact source revision'),
            ('noaa_dated_directory','NOT_AVAILABLE','dated atmos directory inaccessible in browser tool; does not prove product absent'),
            ('license_lookup','VERIFIED','initial LICENSE URL404; corrected official LICENSE.txt MIT evidence retained'),
            ('historical_failures','NOT_AVAILABLE','only saved attempts known; cannot assert zero unlogged historical failures'),
            ('soil_static','NOT_AVAILABLE','Aurora slt required but soil predictors not authorized; standard checkpoint incompatible'),
            ('below_ground','PROPOSED','expanded850hPa below terrain requires sp masks; pilot cannot silently mask all domain or fill observations'),
            ('historical_test','EXPERIMENTAL','already examined; future confirmatory holdout needs locked prospective protocol'),
            ('source_shift','PROPOSED','same units/grid do not prove GDAS/IFS analysis matches ERA5 distribution'),
            ('full_grib_rescan','NOT_AVAILABLE','bounded new header probe only; full coverage inherits old scan after exact hash'),
            ('aurora_weights','NOT_AVAILABLE','remote listing only; weights not downloaded or hashed')]
        table(out/'limitations.csv',[dict(item=a,status=b,reason=c) for a,b,c in limitations])
        reports(out,config,summary,raw,estimates,probes,processed_count,before)
        render(out)
        packages={}
        for name in ['numpy','pandas','pyarrow','eccodes','matplotlib','pytest']:
            packages[name]=importlib.metadata.version(name)
        write_json(out/'environment.json',dict(started=read_json(out/'INCOMPLETE.json')['started_at'],
             finished=datetime.now(timezone.utc).isoformat(), report_date=report_date,timezone='Asia/Saigon',
             python=sys.version,executable=sys.executable,os=platform.platform(),packages=packages,
             all_distributions=dict(sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions() if d.metadata['Name'])),
             command=sys.argv,seed=None,seed_reason=config['seed_reason'],mode=config['mode'],
             original_phase_environments='preserved original artifact context, not overwritten by report-run environment',
             original_hardware_not_logged='NOT_AVAILABLE where not present in original manifests'))
        write_json(out/'verification_log.json',dict(status='VERIFIED',raw_files=len(raw),raw_hash_mismatch=0,
             new_or_missing_raw=0,probe_files=probes[0],probe_messages=probes[1],processed_footer_files=processed_count,
             canonical_payloads=summary['payloads'],timeline=summary['timeline'],complete=summary['complete'],missing=summary['missing'],
             unique_required_upper_history=summary['unique_upper_history_union'],new_scientific_fits=0,weather_data_downloads=0,
             weight_downloads=0,production_unchanged=True,full_metric_recomputation=False))
        (out/'INCOMPLETE.json').unlink()
        seal(out,inputs)
        print(json.dumps(verify(out),indent=2),flush=True)
    except BaseException as e:
        write_json(out/'failed_run.json',dict(status='FAILED',exception=type(e).__name__,reason=str(e),
                   at=datetime.now(timezone.utc).isoformat(),note='not a completed research experiment'))
        raise
    return out


def seal(report, inputs):
    outputs={p.relative_to(report).as_posix():dict(bytes=p.stat().st_size,sha256=digest(p))
             for p in sorted(report.rglob('*')) if p.is_file() and p.name not in ['experiment_manifest.json','manifest_verification.json']}
    write_json(report/'experiment_manifest.json',dict(status='VERIFIED',phase='4A',
               experiment=report.name,inputs=inputs,outputs=outputs,
               excludes=['experiment_manifest.json self hash','manifest_verification.json verification receipt'],
               no_training=True,no_download=True,original_artifacts_immutable=True))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('build');p.add_argument('--config',type=Path,default=ROOT/'configs/weather_ai_phase4a.json')
    p.add_argument('--run-id',required=True);p.add_argument('--report-date',required=True)
    p.add_argument('--external-evidence',type=Path,required=True)
    for cmd in ['verify','render']:
        p=sub.add_parser(cmd);p.add_argument('report',type=Path)
    a=parser.parse_args()
    if a.command=='build':build(a.config,a.report_date,a.run_id,a.external_evidence)
    elif a.command=='verify':
        result=verify(a.report);write_json(a.report/'manifest_verification.json',result);print(json.dumps(result,indent=2))
    else:
        verify(a.report,check_inputs=False)
        before={p.name:digest(p) for p in (a.report/'figures').glob('*.png')}
        render(a.report)
        after={p.name:digest(p) for p in (a.report/'figures').glob('*.png')}
        if before!=after:raise ValueError('Renderer changed sealed PNG bytes; use a new report version')
        print('6 sealed PNG reproduced byte-identically')


if __name__=='__main__':
    main()

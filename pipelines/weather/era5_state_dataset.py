"""Versioned ERA5-only retrospective state dataset; no forecast/model imports.

Build: python -m pipelines.weather.era5_state_dataset build --version NAME
Verify: python -m pipelines.weather.era5_state_dataset verify --dataset PATH
Arrays are stored once. Window indices materialize X/Y on demand, without
duplicating overlapping tensors or fitting any forecasting model.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re

import eccodes as ec
import numpy as np
import pandas as pd

CHANNELS = ('2t', '2d', '10u', '10v', 'tp', 'ssr', 'str')
RAW_UNITS = ('K', 'K', 'm s**-1', 'm s**-1', 'm', 'J m**-2', 'J m**-2')
UNITS = ('K', 'K', 'm s-1', 'm s-1', 'mm/6h', 'J m-2/6h', 'J m-2/6h')
PARAM_IDS = (167, 168, 165, 166, 228, 176, 177)
LAT = np.array([14.75, 14.5, 14.25, 14., 13.75, 13.5])
LON = np.array([108.75, 109., 109.25])
L_VALUES = (4, 8, 28)
H_VALUES = (1, 4, 12, 28, 60)
STEP = 6  # integer hours since Unix epoch; UTC everywhere
MISSING_INSTANT, MISSING_INTERVAL, INVALID_VALUE = 1, 2, 4
AUDIT_FILES = ('data_readiness_audit.md', 'data_inventory.csv',
               'variable_coverage.csv', 'model_feasibility.md', 'research_plan.md')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2,
                                    allow_nan=False) + '\n', encoding='utf-8')


def hour(value):
    t = pd.Timestamp(value)
    if t.tzinfo is None:
        t = t.tz_localize('UTC')
    if t.minute or t.second or t.microsecond or t.nanosecond:
        raise ValueError('Timestamp must be an exact hour')
    return int(t.timestamp() // 3600)


def iso(value):
    return pd.Timestamp(int(value) * 3600, unit='s', tz='UTC').isoformat()


@lru_cache(maxsize=200000)
def grib_hour(date, time):
    return hour(datetime.strptime(f'{date:08d}{time:04d}', '%Y%m%d%H%M'))


def split_for_origin(t):
    """Phase 0 origin split, fixed 360-hour embargo, labels may enter embargo.

    History from the preceding split is permitted (already observed history).
    Train/validation label supports must remain disjoint; checked on real times.
    Test origins end before July 2026; targets may extend into July 2026.
    """
    if t < hour('2024-01-01'):
        return 'train'
    if hour('2024-01-16') <= t < hour('2025-01-01'):
        return 'validation'
    if hour('2025-01-16') <= t < hour('2026-07-01'):
        return 'test'
    return None


def grid_order(lat, lon):
    expected = [(a, b) for a in LAT for b in LON]
    actual = list(zip(lat.tolist(), lon.tolist()))
    if len(actual) != 18 or len(set(actual)) != 18 or set(actual) != set(expected):
        raise ValueError('Grid differs from audited exact 18 coordinates')
    return np.array([actual.index(p) for p in expected])


def read_source(task):
    """Decode every original message, preserving offsets and duplicate lineage."""
    root, source = task
    path = Path(root) / source['path']
    if sha256(path) != source['sha256']:
        raise ValueError(f'Phase 0 source hash changed: {path}')
    values, records, metadata, orders = [], [], {}, {}
    with path.open('rb') as f:
        ordinal = 0
        while True:
            g = ec.codes_grib_new_from_file(f)
            if g is None:
                break
            try:
                ordinal += 1
                var = ec.codes_get(g, 'shortName')
                if var not in CHANNELS:
                    raise ValueError(f'Unexpected ERA5 variable {var}')
                c = CHANNELS.index(var)
                grid = ec.codes_get(g, 'md5GridSection')
                # The grid-section digest covers coordinates and scan order.
                if grid not in orders:
                    orders[grid] = grid_order(ec.codes_get_array(g, 'latitudes'),
                                             ec.codes_get_array(g, 'longitudes'))
                header = {k: ec.codes_get(g, k) for k in
                          ('class', 'stream', 'expver', 'dataType', 'typeOfLevel',
                           'level', 'units', 'stepType', 'stepUnits', 'paramId')}
                expected = dict(zip(('class', 'stream', 'expver', 'dataType',
                                     'typeOfLevel', 'level', 'units', 'stepType',
                                     'stepUnits', 'paramId'),
                                    ('ea', 'oper', '0001', 'an' if c < 4 else 'fc',
                                     'surface', 0, RAW_UNITS[c],
                                     'instant' if c < 4 else 'accum', 1, PARAM_IDS[c])))
                if header != expected:
                    raise ValueError(f'Unaudited product contract: {path}: {header}')
                metadata[var] = {**header, 'grid_md5': grid}
                if ec.codes_get(g, 'minute') or ec.codes_get(g, 'second'):
                    raise ValueError('Non-hour source reference time')
                issue = grib_hour(ec.codes_get(g, 'dataDate'), ec.codes_get(g, 'dataTime'))
                valid = grib_hour(ec.codes_get(g, 'validityDate'), ec.codes_get(g, 'validityTime'))
                start, end = int(ec.codes_get(g, 'startStep')), int(ec.codes_get(g, 'endStep'))
                if valid != issue + end or end - start != (0 if c < 4 else 1):
                    raise ValueError('Invalid source interval or valid time')
                if c < 4 and (start != 0 or end != 0 or valid % 6):
                    raise ValueError('Instant source is not six-hour analysis')
                if c >= 4 and (issue % 24 not in (6, 18) or not 1 <= end <= 12):
                    raise ValueError('Unexpected ERA5 internal short-forecast cycle')
                v = np.asarray(ec.codes_get_values(g), dtype=np.float64)[orders[grid]]
                # ecCodes missingValue can be a finite sentinel: never treat it as data.
                if ec.codes_get(g, 'numberOfMissing'):
                    sentinel = ec.codes_get(g, 'missingValue')
                    v[v == sentinel] = np.nan
                records.append((c, issue, valid, issue + start, issue + end,
                                ec.codes_get_message_offset(g), ordinal))
                values.append(v)
            finally:
                ec.codes_release(g)
    if sha256(path) != source['sha256']:
        raise ValueError(f'Source mutated while reading: {path}')
    return np.asarray(records, dtype=np.int64), np.asarray(values), metadata


def aggregate_interval(lookup, t, channel):
    """Return a masked six-hour sum only for all six exact preceding hours."""
    ids = [lookup.get((channel, h), -1) for h in range(t - 5, t + 1)]
    return ids if all(i >= 0 for i in ids) else None


def canonicalize(records, raw_values):
    lookup, primary, duplicates = {}, np.empty(len(records), dtype=np.int64), 0
    for i, row in enumerate(records):
        key = int(row[0]), int(row[2])
        old = lookup.get(key)
        if old is None:
            lookup[key] = i
            primary[i] = i
        else:
            if not np.array_equal(raw_values[old], raw_values[i], equal_nan=True):
                raise ValueError(f'Conflicting decoded duplicate at {key}')
            if not np.array_equal(records[old, 1:5], row[1:5]):
                raise ValueError(f'Conflicting duplicate interval/reference at {key}')
            primary[i] = old
            duplicates += 1
    inst = records[records[:, 0] < 4, 2]
    times = np.arange(inst.min(), inst.max() + STEP, STEP, dtype=np.int64)
    states = np.full((len(times), 7, 6, 3), np.nan, dtype=np.float64)
    qc = np.zeros(states.shape, dtype=np.uint8)
    lineage = np.full((len(times), 7, 6), -1, dtype=np.int64)
    for i, t in enumerate(times):
        for c in range(7):
            ids = ([lookup[(c, t)]] if (c, t) in lookup else None) if c < 4 else aggregate_interval(lookup, t, c)
            if ids is None:
                qc[i, c] = MISSING_INSTANT if c < 4 else MISSING_INTERVAL
                continue
            lineage[i, c, :len(ids)] = ids
            source = raw_values[ids]
            valid = np.isfinite(source).all(axis=0)
            value = np.sum(source, axis=0) * (1000. if c == 4 else 1.)
            value[~valid] = np.nan
            states[i, c] = value.reshape(6, 3)
            qc[i, c] = np.where(valid, 0, INVALID_VALUE).reshape(6, 3)
    return times, states, qc, lineage, primary, duplicates


def make_windows(times, qc, l, h):
    if len(times) != len(qc) or not np.all(np.diff(times) == STEP):
        raise ValueError('Canonical timeline must explicitly retain missing ticks')
    good = (qc == 0).reshape(len(times), -1).all(axis=1)
    bad_prefix = np.r_[0, np.cumsum(~good)]
    accepted, counts = [], {}
    for i, t in enumerate(times):
        split = split_for_origin(int(t))
        reason = None
        if split is None:
            reason = 'outside_split_or_embargo'
        elif i < l - 1:
            reason = 'insufficient_history_at_archive_start'
        elif i + h >= len(times):
            reason = 'insufficient_future_at_archive_end'
        elif bad_prefix[i + 1] != bad_prefix[i - l + 1]:
            reason = 'invalid_or_missing_history'
        elif bad_prefix[i + h + 1] != bad_prefix[i + 1]:
            reason = 'invalid_or_missing_target'
        if reason:
            counts[(split or 'excluded', reason)] = counts.get((split or 'excluded', reason), 0) + 1
        else:
            accepted.append((f'L{l}_H{h}_{int(t)}', l, h, split, i, i - l + 1,
                             i + 1, i + h, int(t), int(times[i + h])))
    columns = ['sample_id', 'L', 'H', 'split', 'origin_index', 'x_start_index',
               'y_start_index', 'y_end_index', 'origin_hour', 'target_end_hour']
    return pd.DataFrame(accepted, columns=columns), [
        dict(L=l, H=h, split=s, reason=r, count=n) for (s, r), n in sorted(counts.items())]


def fit_normalization(states, windows):
    """Unique states participating in TRAIN INPUTS only, per channel over grid."""
    used = np.zeros(len(states), dtype=bool)
    for row in windows[windows.split.eq('train')].itertuples():
        used[row.x_start_index:row.origin_index + 1] = True
    if not used.any() or not np.isfinite(states[used]).all():
        raise ValueError('No valid train inputs for normalization')
    v = states[used]
    mean, std = v.mean(axis=(0, 2, 3)), v.std(axis=(0, 2, 3))
    return dict(mean=mean.tolist(), std=std.tolist(),
                scale=np.where(std == 0, 1., std).tolist(),
                constant_channel=(std == 0).tolist(),
                state_indices=np.flatnonzero(used).tolist(),
                value_count_per_channel=int(used.sum() * 18), ddof=0,
                policy='unique training input states only; no Y, validation or test')


class StateDataset:
    """Memory-mapped canonical data and explicitly indexed supervised windows."""
    def __init__(self, path, l, h, split):
        self.path = Path(path)
        self.states = np.load(self.path / 'states.npy', mmap_mode='r', allow_pickle=False)
        self.times = np.load(self.path / 'valid_hour.npy', allow_pickle=False)
        self.windows = pd.read_parquet(self.path / 'windows.parquet', filters=[
            ('L', '=', l), ('H', '=', h), ('split', '=', split)])
        self.normalization = json.loads((self.path / 'normalization.json').read_text(encoding='utf-8'))[f'L{l}_H{h}']

    def __len__(self):
        return len(self.windows)

    def __getitem__(self, index):
        row = self.windows.iloc[index]
        return (self.states[row.x_start_index:row.origin_index + 1],
                self.states[row.y_start_index:row.y_end_index + 1])

    def batch(self, indices, normalize=False):
        pairs = [self[int(i)] for i in indices]
        if not pairs:
            raise ValueError('Batch must contain at least one sample')
        x, y = np.stack([a for a, _ in pairs]), np.stack([b for _, b in pairs])
        if normalize:
            mean = np.array(self.normalization['mean'])[None, None, :, None, None]
            scale = np.array(self.normalization['scale'])[None, None, :, None, None]
            x, y = (x - mean) / scale, (y - mean) / scale
        return x, y


def validate_windows(times, states, qc, windows, normalizations):
    checks = dict(unique_sample_identity=not windows.sample_id.duplicated().any(),
                  explicit_six_hour_timeline=bool(np.all(np.diff(times) == STEP)),
                  finite_iff_qc_valid=bool(np.array_equal(np.isfinite(states), qc == 0)),
                  no_future_input=True, no_gap_windows=True, correct_shapes=True,
                  exact_horizon=True, split_membership=True, train_only_normalization=True)
    good = (qc == 0).reshape(len(times), -1).all(axis=1)
    bad_prefix = np.r_[0, np.cumsum(~good)]
    for row in windows.itertuples():
        checks['no_future_input'] &= row.origin_index < row.y_start_index
        checks['no_gap_windows'] &= bad_prefix[row.y_end_index + 1] == bad_prefix[row.x_start_index]
        checks['correct_shapes'] &= row.origin_index - row.x_start_index + 1 == row.L and row.y_end_index - row.y_start_index + 1 == row.H
        checks['exact_horizon'] &= times[row.y_end_index] - times[row.origin_index] == row.H * STEP
        checks['split_membership'] &= split_for_origin(row.origin_hour) == row.split
    boundaries = []
    for (l, h), group in windows.groupby(['L', 'H']):
        norm = normalizations[f'L{l}_H{h}']
        expected_norm = fit_normalization(states, group)
        checks['train_only_normalization'] &= norm == expected_norm
        for previous, following in [('train', 'validation'), ('validation', 'test')]:
            a, b = group[group.split.eq(previous)], group[group.split.eq(following)]
            if a.empty or b.empty:
                raise ValueError('Empty required split')
            # Accumulation targets have support (origin, end]; compare interval
            # START of next first label, not only its valid timestamp.
            end, start = int(a.target_end_hour.max()), int(b.origin_hour.min())
            boundaries.append(dict(L=int(l), H=int(h), previous=previous,
                                   following=following, previous_label_end=iso(end),
                                   next_label_interval_start=iso(start),
                                   gap_hours=start - end, passed=bool(end <= start)))
    checks['disjoint_cross_split_labels'] = all(r['passed'] for r in boundaries)
    # Each origin has one split regardless of L/H or spatial cell.
    checks['origin_grid_grouping'] = int(windows.groupby('origin_hour').split.nunique().max()) == 1
    if not all(checks.values()):
        raise ValueError(f'Dataset validation failed: {checks}')
    return {k: bool(v) for k, v in checks.items()}, boundaries


def independent_grib_checks(root, output, records, sources, lineage, times, windows):
    """Reopen byte offsets; derive times/intervals anew, use scalar sums.

    Deliberately does not call canonicalize/aggregate_interval/read_source.
    Checks first train, first validation, first test and final test H60 sample.
    """
    values = np.load(output / 'states.npy', mmap_mode='r', allow_pickle=False)
    group = windows[(windows.L == 28) & (windows.H == 60)]
    selected = [group[group.split.eq(s)].iloc[0] for s in ('train', 'validation', 'test')]
    selected.append(group[group.split.eq('test')].iloc[-1])
    rows, sample_examples = [], []
    for sample in selected:
        sample_examples.append(dict(sample_id=sample.sample_id, split=sample.split,
                                    origin=iso(sample.origin_hour),
                                    X_shape=[28, 7, 6, 3], Y_shape=[60, 7, 6, 3]))
        for state_i in (sample.x_start_index, sample.origin_index,
                        sample.y_start_index, sample.y_end_index):
            t = int(times[state_i])
            for c, channel in enumerate(CHANNELS):
                ids = lineage[state_i, c]
                ids = ids[ids >= 0]
                decoded, endpoints, refs = [], [], []
                for raw_id in ids:
                    record = records.iloc[int(raw_id)]
                    path = Path(root) / sources[int(record.source_id)]['path']
                    with path.open('rb') as f:
                        f.seek(int(record.byte_offset))
                        g = ec.codes_grib_new_from_file(f)
                        if g is None:
                            raise ValueError('Independent GRIB offset not readable')
                        try:
                            assert ec.codes_get(g, 'shortName') == channel
                            ref = grib_hour(ec.codes_get(g, 'dataDate'), ec.codes_get(g, 'dataTime'))
                            a, b = int(ec.codes_get(g, 'startStep')), int(ec.codes_get(g, 'endStep'))
                            assert b - a == (0 if c < 4 else 1)
                            endpoints.append(ref + b)
                            lat, lon = ec.codes_get_array(g, 'latitudes'), ec.codes_get_array(g, 'longitudes')
                            v = ec.codes_get_values(g)
                            # Coordinate dictionary independent of builder ordering.
                            mapping = {(float(la), float(lo)): float(x) for la, lo, x in zip(lat, lon, v)}
                            decoded.append(mapping)
                            refs.append(dict(path=sources[int(record.source_id)]['path'],
                                             sha256=sources[int(record.source_id)]['sha256'],
                                             byte_offset=int(record.byte_offset),
                                             ordinal=int(record.ordinal), issue_time=iso(ref),
                                             interval_start=iso(ref + a), interval_end=iso(ref + b)))
                        finally:
                            ec.codes_release(g)
                assert endpoints == ([t] if c < 4 else list(range(t - 5, t + 1)))
                expected = np.array([sum(d[(float(la), float(lo))] for d in decoded)
                                     * (1000. if c == 4 else 1.) for la in LAT for lo in LON]).reshape(6, 3)
                error = float(np.max(np.abs(expected - values[state_i, c])))
                if error > 1e-8:
                    raise ValueError(f'Independent raw sample mismatch: {error}')
                rows.append(dict(sample_id=sample.sample_id, channel=channel,
                                 valid_time=iso(t), unit=UNITS[c], source_messages=refs,
                                 grid_values_verified=18, max_absolute_error=error,
                                 first_grid_raw_aggregate=float(expected[0, 0]),
                                 first_grid_canonical=float(values[state_i, c, 0, 0])))
    return dict(method='independent offset reopen, scalar coordinate sums, all 18 cells',
                samples=sample_examples, comparisons=rows,
                max_absolute_error=max(r['max_absolute_error'] for r in rows))


def protection_guard(root):
    """Hash current release plus configs without loading model artifacts."""
    root = Path(root)
    files = [root / 'configs/weather_model_release.json', root / 'configs/weather_contract.yaml']
    releases = root / 'data/weather/candidate_artifacts/runtime_releases'
    if releases.exists():
        files += [p for p in releases.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    return {p.relative_to(root).as_posix(): sha256(p) for p in files if p.is_file()}


def coverage_reports(times, qc, windows, report):
    stamps = pd.to_datetime(times * 3600, unit='s', utc=True)
    good = (qc == 0).reshape(len(times), -1).all(axis=1)
    state_month = pd.DataFrame({'month': stamps.strftime('%Y-%m'), 'complete': good})
    monthly = state_month.groupby('month').agg(ticks=('complete', 'size'), complete_states=('complete', 'sum')).reset_index()
    monthly['missing_states'] = monthly.ticks - monthly.complete_states
    monthly.to_csv(report / 'state_month_coverage.csv', index=False)
    w = windows.copy()
    stamp = pd.to_datetime(w.origin_hour * 3600, unit='s', utc=True)
    w['month'] = stamp.dt.strftime('%Y-%m')
    w['season'] = stamp.dt.month.map({12:'DJF',1:'DJF',2:'DJF',3:'MAM',4:'MAM',5:'MAM',6:'JJA',7:'JJA',8:'JJA',9:'SON',10:'SON',11:'SON'})
    for label in ('month', 'season'):
        result = w.groupby(['L', 'H', 'split', label]).size().rename('samples').reset_index()
        if label == 'month':
            # Explicit zero rows: a missing month must not disappear from coverage.
            idx = pd.MultiIndex.from_product([L_VALUES, H_VALUES,
                ['train','validation','test'], monthly.month], names=['L','H','split','month'])
            result = result.set_index(['L','H','split','month']).reindex(idx, fill_value=0).reset_index()
        result.to_csv(report / f'window_{label}_coverage.csv', index=False)
    counts = windows.groupby(['L', 'H', 'split']).size().rename('samples').reset_index()
    counts.to_csv(report / 'sample_counts.csv', index=False)
    grids = []
    for row in counts.to_dict('records'):
        for lat in LAT:
            for lon in LON:
                grids.append(dict(**row, latitude=lat, longitude=lon,
                                  input_grid_points=18, target_grid_points=18))
    pd.DataFrame(grids).to_csv(report / 'grid_coverage.csv', index=False)
    return counts


def verify_dataset(path):
    path = Path(path)
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    for name, info in manifest['files'].items():
        if sha256(path / name) != info['sha256']:
            raise ValueError(f'Dataset checksum mismatch: {name}')
    times = np.load(path / 'valid_hour.npy', allow_pickle=False)
    states = np.load(path / 'states.npy', mmap_mode='r', allow_pickle=False)
    qc = np.load(path / 'qc.npy', mmap_mode='r', allow_pickle=False)
    windows = pd.read_parquet(path / 'windows.parquet')
    normalizations = json.loads((path / 'normalization.json').read_text(encoding='utf-8'))
    checks, _ = validate_windows(times, states, qc, windows, normalizations)
    if states.shape != (len(times), 7, 6, 3):
        raise ValueError('Invalid canonical tensor shape')
    for l in L_VALUES:
        for h in H_VALUES:
            for split in ('train','validation','test'):
                ds = StateDataset(path, l, h, split)
                x, y = ds.batch([0, len(ds)-1], normalize=True)
                if x.shape != (2,l,7,6,3) or y.shape != (2,h,7,6,3) or not (np.isfinite(x).all() and np.isfinite(y).all()):
                    raise ValueError('Loader shape/normalization check failed')
    return dict(files_verified=len(manifest['files']), samples=len(windows), checks=checks,
                loader_configurations_verified=45)


def write_report(report, schema, counts, rejected, validation, raw_check, result):
    """Durable report generated from measured output, not prewritten counts."""
    table = ['| L | H | Train | Validation | Test |', '|---:|---:|---:|---:|---:|']
    for (l,h), group in counts.groupby(['L','H']):
        numbers = dict(zip(group.split,group.samples))
        table.append(f"| {l} | {h} | {numbers['train']} | {numbers['validation']} | {numbers['test']} |")
    segment_text = '\n'.join(f"- `{s['start']}` → `{s['end']}`: {s['states']:,} states." for s in schema['segments'])
    rejection = pd.DataFrame(rejected).groupby('reason')['count'].sum().to_dict()
    rejected_text = '\n'.join(f'- `{k}`: {v:,} origin/configuration pairs.' for k,v in rejection.items())
    checks_text = '\n'.join(f'- **VERIFIED** `{k}`: PASS.' for k,v in validation['checks'].items() if v)
    example = raw_check['samples'][0]
    tp = next(r for r in raw_check['comparisons'] if r['sample_id']==example['sample_id'] and r['channel']=='tp')
    first_source = tp['source_messages'][0]
    text = f"""# PHASE 1 — ERA5 Weather State Dataset

Version: **{schema['version']}**. Dataset: `data/weather/research/era5_state/{schema['version']}/`.

**VERIFIED**: đã materialize canonical tensor và chỉ mục windows cho toàn bộ 15 cấu hình L/H. Không training model, không tải thêm dữ liệu. Không sửa raw, Gold, MOS V14, release hoặc Agricultural RAG.

## Schema và provenance

- `states.npy`: float64 `{schema['shape']}` theo `[time,channel,latitude,longitude]`, dữ liệu vật lý chưa normalize.
- Channel order: `{list(CHANNELS)}`. Units: `{list(UNITS)}`. `tp` đổi m → mm bằng ×1000; radiation giữ tổng J m⁻² trên 6 h. `str` có dấu, không clip; không fill hoặc impute.
- Latitude giảm dần `{LAT.tolist()}`; longitude tăng dần `{LON.tolist()}`; đúng 18 điểm audit, độ phân giải 0.25°. Không regrid hay làm tròn tọa độ.
- `valid_hour.npy`: integer hours since Unix epoch, UTC, cadence 6 h. Timeline có cả mốc thiếu, giá trị NaN và QC khác 0; chúng là missing slots, không phải trạng thái được nội suy.
- `qc.npy`: cùng shape với states; 0 hợp lệ, bit 1 thiếu instant, bit 2 thiếu ít nhất một hourly interval, bit 4 GRIB missing/nonfinite tại grid. Mọi ô không hợp lệ có NaN. Cửa sổ cần toàn bộ 7×18 input/target hợp lệ.
- `time_metadata.parquet`: state_index, UTC valid_time, interval `(t−6h,t]` cho accum, complete_state, available_at=null. Instant interval là `[t,t]`, phân biệt bằng channel trong schema.
- `lineage.npy [time,7,6]` dẫn tới `raw_lineage.parquet.record_id`; instant dùng slot 0, accum slots 0…5 theo thứ tự giờ. -1 là không có reference/slot không dùng. Với khoảng thiếu giờ, không tạo giá trị sum; tra các giờ hiện có trong raw lineage. `primary_record_id` giữ quan hệ mọi bản sao tới record chính.
- `raw_lineage.parquet`: source_id, ordinal, byte_offset, channel_index, reference/valid/start/end hour; `sources.json` chứa path/SHA256 và metadata nguồn/unit/level/stepType/class/stream/expver. Mỗi byte offset có thể mở lại từ GRIB gốc.
- Đã đọc lại **{validation['raw_messages']:,} messages / {len(validation['production_guard'])} production guard files**; **{validation['unique_raw_messages']:,} unique messages**, **{validation['exact_duplicate_messages']:,} exact duplicates**, 0 conflicting duplicates. Source count và đầy đủ SHA256 nằm trong manifest/sources.json.
- `windows.parquet`: sample_id, L, H, split, origin_index, x_start_index, y_start_index, y_end_index, origin_hour, target_end_hour. Identity `(version,L,H,origin)`; toàn bộ grid luôn cùng split.
- `StateDataset.batch(indices)` materialize X `[B,L,7,6,3]`, Y `[B,H,7,6,3]`; `normalize=True` dùng đúng scaler train của L/H. Không lưu lặp 15 bản tensor chồng lấn.

## Coverage và sample counts

**VERIFIED**: {validation['canonical_ticks']:,} ticks trong timeline; **{validation['complete_states']:,} complete states**, {validation['invalid_states']:,} invalid/missing states. Ba đoạn liên tục:

{segment_text}

{chr(10).join(table)}

Tổng **{result['samples']:,} sample/configuration pairs**; các windows chồng lấn và grid tương quan, không phải số mẫu iid. `sample_counts.csv`, `state_month_coverage.csv`, `window_month_coverage.csv`, `window_season_coverage.csv`, `grid_coverage.csv` ghi chi tiết. Coverage tháng có cả dòng zero; DJF/MAM/JJA/SON chỉ là calendar bins, không tự gán mùa khí hậu địa phương. Mỗi sample có đủ 18 điểm.

Rejection được đếm cho từng tick×configuration, theo precedence: ngoài split/embargo → thiếu history ở đầu archive → thiếu future ở cuối archive → history invalid → target invalid. Một origin chỉ nhận một lý do đầu tiên; không cộng chồng lý do:

{rejected_text}

`rejected_samples.csv` tách theo L/H/split/lý do. Accepted + rejected = {validation['canonical_ticks']:,} × 15; reconciliation **{validation['rejected_count_reconciliation']}**. `observed_ranges.csv` ghi min/max/quantiles/negative counts từ dữ liệu thật; không áp ngưỡng vật lý tùy ý và không sửa số liệu để khớp range.

## Temporal split, purge và normalization

**VERIFIED**: train origins <2024-01-01; validation [2024-01-16,2025-01-01); test [2025-01-16,2026-07-01), UTC. Fixed embargo 360 h ở hai biên năm cho mọi H, không random split. Nhãn train/validation có thể nằm trong embargo; test H=60 cuối cùng kết thúc 2026-07-15 18Z. Đây là split theo origin đúng Phase 0, không ép label cutoff bằng origin cutoff.

**VERIFIED**: so cả interval support `(origin, last_target]`, không chỉ timestamp. Tất cả biên L/H không chồng nhãn; bảng timestamp/gap thực ở `split_label_boundaries.csv`. History đã quan trắc từ split trước được phép dùng; protocol này không yêu cầu toàn bộ raw history/label disjoint giữa splits. Tất cả X kết thúc đúng origin, Y bắt đầu origin+6h, kết thúc origin+H×6h; không đi qua gap.

**VERIFIED**: `normalization.json` lưu mean/std/scale, ddof=0, số giá trị và danh sách state_indices dùng fit cho từng L/H. Chỉ dùng **unique train X states** trên thời gian/grid, không dùng Y, validation hoặc test và không tăng trọng số do windows lặp. Constant channel có scale=1. Bound fit và thống kê được ghi trong validation.json. Canonical tensor giữ đơn vị vật lý; normalization chỉ áp khi loader được yêu cầu. Đây là preprocessing, chưa fit forecasting model hoặc climatology.

{checks_text}

`verification.json`: kiểm checksum {result['files_verified']} dataset payload files, kiểm toàn bộ windows, rồi materialize batch đầu/cuối có normalization ở **45 L/H/split configurations**. Tests synthetic riêng kiểm interval, missing/nonfinite masking, conflict duplicate, gaps, split/purge, future-statistic mutation và loader.

## Đối chiếu độc lập với GRIB

**VERIFIED**: mở lại byte offset GRIB, tự đọc reference/start/end, tự map tọa độ và cộng scalar theo giờ; không gọi hàm aggregation của builder. Kiểm bốn samples L28/H60 (đầu train, đầu validation, đầu test, cuối test), mỗi sample kiểm oldest X, origin, first Y, last Y, cả 7 channels và 18 cells. Chi tiết **{len(raw_check['comparisons'])} channel-state comparisons / {len(raw_check['comparisons'])*18:,} values**, max absolute difference **{raw_check['max_absolute_error']}** trong đơn vị từng biến: `grib_sample_checks.json`.

Ví dụ `{example['sample_id']}`, origin `{example['origin']}`, X `{example['X_shape']}`, Y `{example['Y_shape']}`. Ở `{tp['valid_time']}`, grid (14.75,108.75), tổng sáu giờ tp×1000 = **{tp['first_grid_raw_aggregate']:.12g} mm/6h**, canonical = **{tp['first_grid_canonical']:.12g}**. Message đầu: `{first_source['path']}`, offset {first_source['byte_offset']}, ordinal {first_source['ordinal']}; SHA256 `{first_source['sha256']}`. JSON chứa cả sáu interval/nguồn và các biến còn lại.

## Manifest, tái lập và giới hạn

`manifest.json` khóa version, source count, hash năm input Phase 0, hash builder, package versions, size/SHA256 từng payload. `sources.json` khóa toàn bộ raw nguồn. `dataset_manifest.json` trong report giữ hash của manifest và bản sao metadata. Builder từ chối version đã tồn tại; build lỗi để lại BUILD_INCOMPLETE.json và không được sử dụng. Kiểm lại:

```powershell
python -m pipelines.weather.era5_state_dataset verify --dataset data/weather/research/era5_state/{schema['version']}
python -m pytest tests/test_era5_state_dataset.py -q
```

**UNKNOWN**: available_at lịch sử thực, skill, độ đại diện ERA5 so với trạm, compute LightGBM và distribution shift operational. Đây là **retrospective perfect-initial-condition experiment dùng ERA5 final**, không phải operational replay; valid_time không chứng minh thông tin sẵn có tại thời điểm chạy. Metadata `fc` của ba biến accum là short forecast nội bộ ERA5 cho khoảng giờ đã kết thúc, không phải TIGGE future forecast.

**MISSING trong corpus audit**: upper-air ERA5 và archive state feed thực có available_at. **PROPOSED**: Phase 2 chỉ dùng dataset này để fit/đánh giá Persistence, Climatology train-only và LightGBM lag-only; rolling origin, chỉ số và benchmark công bằng theo research_plan.md. Test lịch sử đã được xem trong nghiên cứu MOS, không gọi blind test; cần prospective xác nhận riêng.

## Gate Phase 2

**GO — Persistence, Climatology, LightGBM baseline surface offline**, qua gate dữ liệu; LightGBM còn phải xác minh runtime trước khi training. Chưa chạy bất kỳ baseline hoặc chấm skill nào. **NO-GO — operational replay/15-day operational claim, multi-level hoặc Aurora chuẩn**: thiếu input/availability/validation tương ứng. H=60 chỉ chứng minh có đủ nhãn 15 ngày cho thí nghiệm, không chứng minh forecast có skill.
"""
    (report / 'dataset_report.md').write_text(text, encoding='utf-8')


def build(root, version, workers=4):
    root = Path(root).resolve()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', version):
        raise ValueError('Version must be a simple directory name')
    output = root / 'data/weather/research/era5_state' / version
    report = root / 'reports/weather_ai/phase1' / version
    if output.exists() or report.exists():
        raise FileExistsError('Version is immutable: use a new version for another build')
    audit = root / 'reports/weather_ai'
    audit_hashes = {n: sha256(audit / n) for n in AUDIT_FILES}
    inventory = pd.read_csv(audit / 'data_inventory.csv')
    coverage = pd.read_csv(audit / 'variable_coverage.csv')
    # Also consume the narrative contracts, never infer variables from directories.
    for name in ('data_readiness_audit.md','model_feasibility.md','research_plan.md'):
        (audit / name).read_text(encoding='utf-8')
    selected = inventory[(inventory.source == 'ERA5_historical') &
                         (inventory.kind == 'GRIB') & (inventory.status == 'VERIFIED')]
    sources = selected[['path','sha256','bytes','messages_or_rows']].sort_values('path').to_dict('records')
    if not sources or set(coverage[coverage.source.eq('ERA5_historical')].shortName) != set(CHANNELS):
        raise ValueError('Phase 0 historical surface coverage contract changed')
    for source in sources:
        if not source['path'].startswith('data/raw/era5/historical/') or '..' in Path(source['path']).parts:
            raise ValueError('Only audited historical ERA5 raw paths are allowed')
    before_guard = protection_guard(root)
    output.mkdir(parents=True)
    report.mkdir(parents=True)
    # An interrupted/failed build retains this marker and never looks published.
    write_json(output / 'BUILD_INCOMPLETE.json', {'version':version, 'status':'INCOMPLETE'})
    tables, values = [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for source_id, (record, value, metadata) in enumerate(pool.map(read_source,
                [(str(root), s) for s in sources], chunksize=1)):
            source = sources[source_id]
            if len(record) != int(source['messages_or_rows']):
                raise ValueError('Message count differs from Phase 0')
            source['metadata'] = metadata
            tables.append(np.c_[record, np.full(len(record), source_id, dtype=np.int64)])
            values.append(value)
            if source_id % 25 == 0:
                print(f'Decoded {source_id + 1}/{len(sources)} source files', flush=True)
    records, raw_values = np.concatenate(tables), np.concatenate(values)
    del tables, values
    times, states, qc, lineage, primary, duplicates = canonicalize(records, raw_values)
    print(f'Canonicalized {len(times)} ticks; {(qc == 0).all(axis=(1,2,3)).sum()} complete states', flush=True)
    raw_records = pd.DataFrame(records, columns=['channel_index','issue_hour','valid_hour',
        'interval_start_hour','interval_end_hour','byte_offset','ordinal','source_id'])
    raw_records['record_id'] = np.arange(len(records))
    raw_records['primary_record_id'] = primary
    raw_records.to_parquet(output / 'raw_lineage.parquet', index=False)
    write_json(output / 'sources.json', sources)
    for name, array in [('states',states), ('qc',qc), ('valid_hour',times), ('lineage',lineage)]:
        np.save(output / f'{name}.npy', array, allow_pickle=False)
    time_table = pd.DataFrame({'state_index':np.arange(len(times)),
        'valid_time':pd.to_datetime(times * 3600, unit='s', utc=True),
        'accumulation_start':pd.to_datetime((times - 6) * 3600, unit='s', utc=True),
        'accumulation_end':pd.to_datetime(times * 3600, unit='s', utc=True),
        'complete_state':(qc == 0).all(axis=(1,2,3)),
        'available_at':pd.Series(pd.NaT, index=range(len(times)), dtype='datetime64[ns, UTC]')})
    time_table.to_parquet(output / 'time_metadata.parquet', index=False)
    all_windows, rejected, normalizations = [], [], {}
    for l in L_VALUES:
        for h in H_VALUES:
            window, reasons = make_windows(times, qc, l, h)
            all_windows.append(window)
            rejected.extend(reasons)
            norm = fit_normalization(states, window)
            norm['fit_first_valid_time'] = iso(times[norm['state_indices'][0]])
            norm['fit_last_valid_time'] = iso(times[norm['state_indices'][-1]])
            # Validation re-computes the same core statistics; bounds are separately reported.
            normalizations[f'L{l}_H{h}'] = norm
    windows = pd.concat(all_windows, ignore_index=True)
    # Extra bounds are metadata; exact train index/statistics checks use the core fields.
    core_norm = {k:{a:b for a,b in v.items() if not a.startswith('fit_')} for k,v in normalizations.items()}
    checks, boundaries = validate_windows(times, states, qc, windows, core_norm)
    windows.to_parquet(output / 'windows.parquet', index=False)
    write_json(output / 'normalization.json', core_norm)
    counts = coverage_reports(times, qc, windows, report)
    pd.DataFrame(rejected).to_csv(report / 'rejected_samples.csv', index=False)
    pd.DataFrame(boundaries).to_csv(report / 'split_label_boundaries.csv', index=False)
    raw_check = independent_grib_checks(root, output, raw_records, sources, lineage, times, windows)
    write_json(report / 'grib_sample_checks.json', raw_check)
    good = (qc == 0).all(axis=(1,2,3))
    padded = np.r_[False,good,False].astype(int)
    starts, ends = np.flatnonzero(np.diff(padded)==1), np.flatnonzero(np.diff(padded)==-1)-1
    segments = [dict(start=iso(times[a]), end=iso(times[b]), states=int(b-a+1)) for a,b in zip(starts,ends)]
    ranges = []
    for c, name in enumerate(CHANNELS):
        v = states[:,c][qc[:,c] == 0]
        ranges.append(dict(channel=name, unit=UNITS[c], count=len(v), minimum=float(v.min()),
                           maximum=float(v.max()), mean=float(v.mean()),
                           negative_values=int((v<0).sum()),
                           q01=float(np.quantile(v,.01)), q50=float(np.quantile(v,.5)), q99=float(np.quantile(v,.99))))
    pd.DataFrame(ranges).to_csv(report / 'observed_ranges.csv', index=False)
    for s in sources:
        if sha256(root / s['path']) != s['sha256']:
            raise ValueError('Raw source changed after materialization')
    after_guard = protection_guard(root)
    if before_guard != after_guard:
        raise ValueError('Production release/config files changed during build')
    checks.update(raw_source_hashes_unchanged=True, production_hashes_unchanged=True,
                  raw_grib_independent_comparison=True)
    schema = dict(version=version, experiment='retrospective_perfect_initial_condition',
        operational_replay=False, available_at='UNKNOWN/null; never substituted by valid_time',
        channels=list(CHANNELS), units=list(UNITS), raw_units=list(RAW_UNITS),
        latitude=LAT.tolist(), longitude=LON.tolist(),
        shape=list(states.shape), dtype=str(states.dtype),
        X_shape='[batch,L,7,6,3]', Y_shape='[batch,H,7,6,3]', timestep_hours=6,
        interval='instant at t for first four channels; (t-6h,t] for last three',
        normalization='per L/H unique train X states, per-channel over time/grid; ddof=0',
        qc_bits={'1':'missing instant message','2':'missing one or more hourly intervals',
                 '4':'nonfinite or GRIB missing at one or more required grid values'},
        lineage='lineage.npy [state,channel,slot] -> raw_lineage.record_id; -1 unused/missing; '
                'slots 0..5 chronological for accum, slot 0 for instant; primary_record_id maps exact duplicates',
        source_product='ERA5 final reanalysis class ea/stream oper/expver 0001; '
                       'an instantaneous and fc internal one-hour intervals; no TIGGE/MOS/Gold inputs',
        splits={'train':'origin < 2024-01-01 UTC',
                'validation':'2024-01-16 <= origin < 2025-01-01 UTC',
                'test':'2025-01-16 <= origin < 2026-07-01 UTC'},
        purge='fixed 360-hour origin embargo at Jan 2024/2025 for all H; labels may enter embargo; '
              'cross-split labels disjoint, observed history overlap explicitly permitted',
        target_end='test H60 may end 2026-07-15 18Z; origin cutoff is not label cutoff',
        no_imputation=True, clipping=False, segments=segments)
    write_json(output / 'schema.json', schema)
    validation = dict(checks=checks, normalization=normalizations,
        canonical_ticks=len(times), complete_states=int(good.sum()), invalid_states=int((~good).sum()),
        raw_messages=len(records), unique_raw_messages=int(len(records)-duplicates),
        exact_duplicate_messages=duplicates, conflicting_duplicates=0, segments=segments,
        production_guard=after_guard, audit_inputs=audit_hashes,
        rejected_count_reconciliation=bool(len(windows)+sum(r['count'] for r in rejected)==len(times)*15))
    if not validation['rejected_count_reconciliation']:
        raise ValueError('Accepted/rejected counts do not reconcile')
    write_json(report / 'validation.json', validation)
    manifest = dict(version=version, created_at=datetime.now(timezone.utc).isoformat(),
        status='VERIFIED', audit_inputs=audit_hashes, source_count=len(sources),
        builder_sha256=sha256(Path(__file__)), samples=len(windows),
        packages={n:importlib.metadata.version(n) for n in ('numpy','pandas','pyarrow','eccodes')},
        files={p.name:dict(bytes=p.stat().st_size, sha256=sha256(p)) for p in sorted(output.iterdir())
               if p.is_file() and p.name != 'BUILD_INCOMPLETE.json'})
    write_json(output / 'manifest.json', manifest)
    result = verify_dataset(output)
    write_json(report / 'verification.json', result)
    # This marker is a file inside this newly created output, never a raw path.
    (output / 'BUILD_INCOMPLETE.json').unlink()
    write_json(report / 'dataset_manifest.json', dict(dataset_path=output.relative_to(root).as_posix(),
        manifest_sha256=sha256(output / 'manifest.json'), manifest=manifest))
    write_report(report, schema, counts, rejected, validation, raw_check, result)
    print(json.dumps(dict(dataset=str(output), reports=str(report), verification=result), indent=2), flush=True)
    return output, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('--root', type=Path, default=Path('.'))
    b.add_argument('--version', required=True)
    b.add_argument('--workers', type=int, default=4)
    v = sub.add_parser('verify')
    v.add_argument('--dataset', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'build':
        build(args.root, args.version, args.workers)
    else:
        print(json.dumps(verify_dataset(args.dataset), indent=2))


if __name__ == '__main__':
    main()

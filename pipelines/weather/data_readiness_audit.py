"""Read-only Phase 0 inventory. No downloader, training, or production imports.

Full GRIB messages and Parquet columns are inspected; local scratch evidence is
kept outside the deliverables so the five requested reports stay reviewable.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import pickle
import re
import zipfile

import eccodes as ec
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

VERSION = 1
EXT = {'.grib', '.grib2', '.grb', '.grb2', '.nc', '.nc4', '.netcdf', '.parquet', '.zip'}
PRUNE = {'.git', 'node_modules', '__pycache__', '.pytest_cache', '.venv', 'venv', 'site-packages', 'dist'}
GRID_KEYS = ['gridType', 'Ni', 'Nj', 'numberOfPoints',
             'latitudeOfFirstGridPointInDegrees', 'latitudeOfLastGridPointInDegrees',
             'longitudeOfFirstGridPointInDegrees', 'longitudeOfLastGridPointInDegrees',
             'iDirectionIncrementInDegrees', 'jDirectionIncrementInDegrees',
             'iScansNegatively', 'jScansPositively']


def get(g, key, default=None):
    try:
        return ec.codes_get(g, key)
    except ec.CodesInternalError:
        return default


def family(path):
    s = str(path).replace('\\', '/')
    if '/raw/tigge/' in s:
        return 'TIGGE_' + ('historical' if '/historical/' in s else 'probe')
    if '/raw/era5/' in s:
        return 'ERA5_' + ('historical' if '/historical/' in s else 'probe')
    if '/tigge_era5_correction/' in s:
        return 'Gold'
    if '/canonical/' in s:
        return 'canonical_' + ('probe' if '/probe/' in s else 'historical')
    if '/era5/' in s:
        return 'ERA5_operational_validation'
    return 'derived_or_archive'


def digest_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


@lru_cache(maxsize=200000)
def stamp(date, time):
    if time % 100:
        raise ValueError(f'Non-hour GRIB timestamp requires minute-resolution audit: {date} {time}')
    return int(pd.Timestamp(datetime.strptime(f'{date:08d}{time:04d}', '%Y%m%d%H%M'), tz='UTC').timestamp() // 3600)


def iso(hour):
    return pd.Timestamp(hour * 3600, unit='s', tz='UTC').isoformat()


def cache_files(scratch):
    return [p for p in scratch.glob('*.pickle') if re.fullmatch(r'[0-9a-f]{64}\.pickle', p.name)]


def ranges(values, step):
    """Inclusive missing ranges on an explicitly chosen cadence."""
    vals = sorted(set(values))
    missing = []
    for a, b in zip(vals, vals[1:]):
        if b - a > step:
            missing.append([iso(a + step), iso(b - step), (b - a) // step - 1])
    return missing


def months(values, start='2014-01', end='2026-07'):
    present = {iso(t)[:7] for t in values}
    return [str(p) for p in pd.period_range(start, end, freq='M') if str(p) not in present]


def scan_grib(path):
    groups = {}
    definitions = {}
    with path.open('rb') as f:
        while (g := ec.codes_grib_new_from_file(f)) is not None:
            try:
                # Every message's resolved parameter, vertical definition,
                # product, table version and entire encoded grid section are
                # checked. Unit/name/grid dimensions are deterministic within
                # that definition; cache their direct ecCodes read, not a
                # filename-based inference or a first-message assumption.
                dynamic = {k: get(g, k) for k in ['paramId', 'typeOfLevel', 'level', 'stepType',
                           'stepUnits', 'dataType', 'class', 'stream', 'expver',
                           'numberOfForecastsInEnsemble']}
                grid_hash = get(g, 'md5GridSection')
                definition = (*dynamic.values(), grid_hash, get(g, 'centre'),
                              get(g, 'tablesVersion'), get(g, 'localTablesVersion'))
                if definition not in definitions:
                    meta = {**dynamic, 'shortName': get(g, 'shortName'), 'units': get(g, 'units'),
                            **{k: get(g, k) for k in GRID_KEYS}, 'grid_md5': grid_hash}
                    definitions[definition] = (json.dumps(meta, sort_keys=True), meta)
                key, meta = definitions[definition]
                if key not in groups:
                    groups[key] = {'meta': meta, 'records': [], 'missing_values': 0,
                                   'nonfinite_values': 0, 'value_count': 0,
                                   'min': float('inf'), 'max': float('-inf')}
                v = groups[key]
                issue = stamp(get(g, 'dataDate'), get(g, 'dataTime'))
                valid = stamp(get(g, 'validityDate'), get(g, 'validityTime'))
                start, end = get(g, 'startStep'), get(g, 'endStep')
                member = get(g, 'number', -1)
                vals = ec.codes_get_values(g)
                missing = int(get(g, 'numberOfMissing', 0))
                v['missing_values'] += missing
                v['nonfinite_values'] += int((~np.isfinite(vals)).sum())
                v['value_count'] += len(vals)
                usable = vals[np.isfinite(vals)]
                if missing:
                    usable = usable[usable != get(g, 'missingValue', 9999)]
                if usable.size:
                    v['min'] = min(v['min'], float(usable.min()))
                    v['max'] = max(v['max'], float(usable.max()))
                # Compare decoded values, so different GRIB packing is not
                # incorrectly classified as a scientific disagreement.
                value_hash = hashlib.blake2b(vals.astype('<f8').tobytes(), digest_size=16).digest()
                v['records'].append((issue, valid, start, end, member, value_hash))
            finally:
                ec.codes_release(g)
    return {'kind': 'GRIB', 'groups': groups}


def scan_table(path, frame=None):
    df = frame if frame is not None else (pq.ParquetFile(path).read().to_pandas() if path.suffix == '.parquet' else pd.read_csv(path))
    cols = list(df.columns)
    times = {}
    for c in cols:
        if c in {'run_time_utc', 'valid_time_utc', 'issue_time', 'run_time', 'valid_time',
                 'interval_start_utc', 'interval_end_utc', 'interval_start', 'interval_end', 'time'}:
            ts = pd.to_datetime(df[c], utc=True, errors='coerce').dropna()
            times[c] = sorted(set((ts.astype('int64') // 3_600_000_000_000).tolist()))
    keycols = [c for c in ['run_time_utc', 'run_time', 'issue_time', 'valid_time_utc',
                          'valid_time', 'lead_time_hours', 'latitude', 'longitude', 'target',
                          'short_name', 'type_of_level', 'level', 'interval_start_utc', 'interval_end_utc'] if c in cols]
    dup = int(df.duplicated(keycols).sum()) if keycols else None
    categorical = {}
    for c in ['target', 'short_name', 'type_of_level', 'level', 'units', 'unit', 'field_kind', 'lead_time_hours']:
        if c in cols:
            categorical[c] = [str(x) for x in sorted(df[c].dropna().unique(), key=str)]
    coords = {}
    for c in ['latitude', 'longitude']:
        if c in cols:
            coords[c] = sorted(float(x) for x in df[c].dropna().unique())
    nulls = {c: int(df[c].isna().sum()) for c in cols}
    nonfinite = {c: int(np.isinf(df[c].to_numpy()).sum()) for c in df.select_dtypes(include='number')}
    # Values in long tables are separated by their actual meteorological key.
    variables = []
    cat = 'target' if 'target' in cols else ('short_name' if 'short_name' in cols else None)
    if cat:
        by = [cat] + ([c for c in ['type_of_level', 'level', 'units'] if c in cols] if cat == 'short_name' else [])
        for label, sub in df.groupby(by, dropna=False, observed=True):
            label = label if isinstance(label, tuple) else (label,)
            record = dict(zip(by, [str(x) for x in label]))
            unit_col = next((c for c in ['units', 'unit'] if c in cols), None)
            if unit_col:
                actual_units = sub[unit_col].dropna().unique()
                record['units'] = str(actual_units[0]) if len(actual_units) == 1 else 'UNKNOWN_MULTIPLE_UNITS'
            record['rows'] = len(sub)
            record['nulls'] = {c: int(sub[c].isna().sum()) for c in cols if c in {'value', 'tigge_value', 'era5_value', 'target_error'} or c.startswith('feature_')}
            tcol = next((c for c in ['valid_time_utc', 'valid_time'] if c in cols), None)
            if tcol:
                record['valid_hours'] = sorted(set(pd.to_datetime(sub[tcol], utc=True).astype('int64') // 3_600_000_000_000))
            # Repeated verifying states in different forecast issues are not
            # independent samples. Check their value consistency explicitly.
            if 'era5_value' in cols and tcol and {'latitude', 'longitude'} <= set(cols):
                ref = sub.groupby([tcol, 'latitude', 'longitude'], observed=True)['era5_value'].agg(['min', 'max', 'count'])
                record['reference_unique_states'] = len(ref)
                record['reference_repeated_rows'] = int((ref['count'] - 1).clip(lower=0).sum())
                record['reference_conflicting_states'] = int(((ref['max'] - ref['min']).abs() > 1e-6).sum())
            variables.append(record)
    return {'kind': 'Parquet' if path.suffix == '.parquet' else 'CSV', 'rows': len(df),
            'columns': cols, 'dtypes': {c: str(df[c].dtype) for c in cols}, 'times': times,
            'categorical': categorical, 'coords': coords, 'nulls': nulls,
            'nonfinite': nonfinite, 'duplicate_rows': dup, 'identity_columns': keycols,
            'variables': variables}


def worker(args):
    name, scratch = args
    p = Path(name)
    st = p.stat()
    cache = Path(scratch) / (hashlib.sha256(name.encode()).hexdigest() + '.pickle')
    signature = (VERSION, st.st_size, st.st_mtime_ns)
    if cache.exists():
        with cache.open('rb') as f:
            old = pickle.load(f)
        if old.get('signature') == signature:
            return str(cache)
    result = {'path': p.as_posix(), 'bytes': st.st_size, 'signature': signature,
              'mtime_ns': st.st_mtime_ns, 'source': family(p), 'sha256': digest_file(p)}
    try:
        if p.suffix.lower() in {'.grib', '.grib2', '.grb', '.grb2'}:
            result.update(scan_grib(p))
        elif p.suffix.lower() in {'.parquet', '.csv'}:
            result.update(scan_table(p))
        elif p.suffix.lower() == '.zip':
            with zipfile.ZipFile(p) as z:
                result.update(kind='ZIP', members=[{'name': i.filename, 'bytes': i.file_size,
                              'crc32': i.CRC} for i in z.infolist()])
        else:
            import xarray as xr
            with xr.open_dataset(p) as ds:
                result.update(kind='NetCDF', dimensions=dict(ds.sizes), variables={k: dict(v.attrs) for k, v in ds.variables.items()})
        result['status'] = 'VERIFIED'
    except Exception as exc:
        result.update(status='UNKNOWN', error=f'{type(exc).__name__}: {exc}')
    result['unchanged_during_read'] = (p.stat().st_size, p.stat().st_mtime_ns) == signature[1:]
    with cache.open('wb') as f:
        pickle.dump(result, f, protocol=5)
    return str(cache)


def discover():
    paths = []
    for base, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if d not in PRUNE]
        for name in files:
            p = Path(base) / name
            is_weather_csv = False
            if p.suffix.lower() == '.csv':
                try:
                    with p.open(encoding='utf-8-sig', newline='') as f:
                        header = set(next(csv.reader(f), []))
                    is_weather_csv = ({'latitude', 'longitude'} <= header
                        and bool(header & {'valid_time', 'valid_time_utc', 'issue_time', 'run_time_utc'})
                        and bool(header & {'era5_value', 'tigge_value', 'raw_value', 'corrected_value', 'value'}))
                except (UnicodeError, OSError, csv.Error):
                    pass
            if p.suffix.lower() in EXT or is_weather_csv:
                paths.append(p.as_posix())
    return sorted(paths)


def verified_composites(paths):
    """Reuse metadata only after proving exact byte-for-byte concatenation.

    Local TIGGE downloads retain monthly streams and their smaller streams.
    Names propose candidates; SHA256 equality, not the names, proves reuse.
    """
    composites = {}
    for name in paths:
        p = Path(name)
        match = re.fullmatch(r'tigge_\d{4}-\d{2}_(surface|pressure_850hpa|pressure_500hpa)\.grib2', p.name)
        if not match:
            continue
        sources = sorted(x for x in p.parent.glob('tigge_*_' + match[1] + '.grib2')
                         if x != p and not re.match(r'tigge_\d{4}-\d{2}_', x.name))
        if not sources or sum(x.stat().st_size for x in sources) != p.stat().st_size:
            continue
        h = hashlib.sha256()
        for source in sources:
            with source.open('rb') as f:
                for b in iter(lambda: f.read(4 * 1024 * 1024), b''): h.update(b)
        if h.hexdigest() == digest_file(p):
            composites[name] = [x.as_posix() for x in sources]
    return composites


def compose_verified(name, components, scratch):
    p = Path(name)
    st = p.stat()
    cp = scratch / (hashlib.sha256(name.encode()).hexdigest() + '.pickle')
    if cp.exists():
        with cp.open('rb') as f: old = pickle.load(f)
        if old.get('signature') == (VERSION, st.st_size, st.st_mtime_ns): return
    groups = {}
    concat_hash = hashlib.sha256()
    for component in components:
        with (scratch / (hashlib.sha256(component.encode()).hexdigest() + '.pickle')).open('rb') as f:
            leaf = pickle.load(f)
        if leaf['status'] != 'VERIFIED' or leaf.get('kind') != 'GRIB':
            worker((name, scratch.as_posix()))
            return
        if digest_file(component) != leaf['sha256']:
            raise RuntimeError('Component changed after inspection: ' + component)
        with open(component, 'rb') as f:
            for b in iter(lambda: f.read(4 * 1024 * 1024), b''): concat_hash.update(b)
        for key, v in leaf['groups'].items():
            if key not in groups:
                groups[key] = {**v, 'records': list(v['records'])}
            else:
                a = groups[key]
                a['records'].extend(v['records'])
                for c in ['missing_values', 'nonfinite_values', 'value_count']: a[c] += v[c]
                a['min'] = min(a['min'], v['min']); a['max'] = max(a['max'], v['max'])
    sha = digest_file(p)
    if sha != concat_hash.hexdigest(): raise RuntimeError('Composite byte proof changed: ' + name)
    result = dict(path=name, bytes=st.st_size, signature=(VERSION, st.st_size, st.st_mtime_ns),
                  mtime_ns=st.st_mtime_ns, source=family(p), sha256=sha, kind='GRIB',
                  groups=groups, status='VERIFIED', components=components,
                  verification_method='Exact SHA256 of concatenated ecCodes-inspected component streams',
                  unchanged_during_read=(p.stat().st_size, p.stat().st_mtime_ns)==(st.st_size, st.st_mtime_ns))
    with cp.open('wb') as f: pickle.dump(result, f, protocol=5)


def verify_coordinate_grids(scratch):
    representatives = {}
    for cp in cache_files(scratch):
        with cp.open('rb') as f: r = pickle.load(f)
        if r.get('kind') != 'GRIB': continue
        hashes = {v['meta']['grid_md5'] for v in r['groups'].values()}
        for h in hashes:
            if h not in representatives or len(hashes) == 1: representatives[h] = r['path']
    proofs = {}
    for expected, path in representatives.items():
        with open(path, 'rb') as f:
            while (g := ec.codes_grib_new_from_file(f)) is not None:
                try:
                    if get(g, 'md5GridSection') != expected: continue
                    lat = ec.codes_get_array(g, 'latitudes')
                    lon = ec.codes_get_array(g, 'longitudes')
                    pairs = np.column_stack([lat, lon]).astype('<f8')
                    proofs[expected] = dict(path=path, coordinate_sha256=hashlib.sha256(pairs.tobytes()).hexdigest(),
                                            coordinates=pairs.tolist(), shapeOfTheEarth=get(g, 'shapeOfTheEarth'),
                                            radius=get(g, 'radius'))
                    break
                finally: ec.codes_release(g)
    (scratch / 'coordinate_grid_proofs.json').write_text(json.dumps(proofs, indent=2), encoding='utf-8')
    return proofs


def summarize(scratch, output):
    inventory, coverage = [], []
    raw = {}
    tables = defaultdict(lambda: {'files': 0, 'rows': 0, 'times': defaultdict(set), 'variables': set(), 'nulls': Counter(), 'duplicates': 0})
    errors = []
    active_paths = load_paths(scratch)
    table_vars = {}
    feature_vars = {}
    grid_proofs = verify_coordinate_grids(scratch)
    for cp in sorted(cache_files(scratch)):
        with cp.open('rb') as f:
            r = pickle.load(f)
        if r['path'] not in active_paths:
            continue
        # Older evidence snapshots predate per-target unit projection. Read
        # the actual unit column rather than infer it from the target name.
        if r.get('kind') in {'Parquet', 'CSV'} and 'target' in r.get('columns', []):
            uc = next((c for c in ['units', 'unit'] if c in r['columns']), None)
            if uc and any('units' not in v for v in r['variables']):
                if r['kind'] == 'Parquet':
                    pairs = pq.ParquetFile(r['path']).read(columns=['target', uc]).group_by(['target', uc]).aggregate([]).to_pylist()
                else:
                    pairs = pd.read_csv(r['path'], usecols=['target', uc]).drop_duplicates().to_dict('records')
                unit_map = defaultdict(set)
                for pair in pairs: unit_map[str(pair['target'])].add(str(pair[uc]))
                for v in r['variables']:
                    us = unit_map.get(v.get('target'), set())
                    v['units'] = next(iter(us)) if len(us) == 1 else 'UNKNOWN_MULTIPLE_UNITS'
                with cp.open('wb') as f: pickle.dump(r, f, protocol=5)
        row = {k: r.get(k) for k in ['path', 'source', 'kind', 'status', 'bytes', 'sha256', 'unchanged_during_read', 'error', 'verification_method', 'components']}
        if r.get('groups') is not None:
            row['messages_or_rows'] = sum(len(v['records']) for v in r['groups'].values())
            row['variables'] = ';'.join(sorted({v['meta']['shortName'] for v in r['groups'].values()}))
            row['metadata'] = json.dumps([v['meta'] for v in r['groups'].values()], sort_keys=True)
            issues, valids = set(), set()
            local_duplicates = 0
            for v in r['groups'].values():
                m = v['meta']
                coord_hash = grid_proofs.get(m['grid_md5'], {}).get('coordinate_sha256')
                grouping = {**m}
                if coord_hash:
                    grouping.pop('grid_md5')
                    grouping['coordinate_sha256'] = coord_hash
                k = (r['source'], json.dumps(grouping, sort_keys=True))
                if k not in raw:
                    raw[k] = {'meta': m, 'source': r['source'], 'files': 0, 'records': 0,
                              'cells': {}, 'valids': set(), 'issues': set(), 'leads': set(),
                              'members': set(), 'duplicates': 0, 'conflicts': 0,
                              'missing_values': 0, 'nonfinite_values': 0, 'value_count': 0}
                    raw[k]['raw_grid_md5s'] = set()
                    raw[k]['file_paths'] = set()
                    raw[k]['coordinate_sha256'] = coord_hash
                a = raw[k]
                a['raw_grid_md5s'].add(m['grid_md5'])
                a['file_paths'].add(r['path'])
                a['files'] = len(a['file_paths'])
                a['records'] += len(v['records'])
                local = set()
                for issue, valid, start, end, member, vh in v['records']:
                    ident = (issue, valid, start, end, member)
                    if ident in local:
                        local_duplicates += 1
                    local.add(ident)
                    old = a['cells'].get(ident)
                    if old is not None:
                        a['duplicates'] += 1
                        a['conflicts'] += old != vh
                    else:
                        a['cells'][ident] = vh
                    a['valids'].add(valid); a['issues'].add(issue); a['leads'].add(end); a['members'].add(member)
                    issues.add(issue); valids.add(valid)
                for c in ['missing_values', 'nonfinite_values', 'value_count']:
                    a[c] += v[c]
            row.update(issue_start=iso(min(issues)) if issues else '', issue_end=iso(max(issues)) if issues else '',
                       valid_start=iso(min(valids)) if valids else '', valid_end=iso(max(valids)) if valids else '',
                       issue_count=len(issues), valid_count=len(valids), duplicate_rows_within_file=local_duplicates)
        elif r.get('kind') in {'Parquet', 'CSV'}:
            row.update(messages_or_rows=r['rows'], variables=';'.join(r['categorical'].get('target', r['categorical'].get('short_name', []))),
                       metadata=json.dumps({k: r[k] for k in ['dtypes', 'categorical', 'coords', 'nulls', 'nonfinite', 'identity_columns']}, sort_keys=True),
                       duplicate_rows_within_file=r['duplicate_rows'])
            for label, fields in [('issue', ['run_time_utc', 'run_time', 'issue_time']), ('valid', ['valid_time_utc', 'valid_time', 'time'])]:
                t = next((r['times'][c] for c in fields if c in r['times']), [])
                row[label + '_start'] = iso(min(t)) if t else ''
                row[label + '_end'] = iso(max(t)) if t else ''
                row[label + '_count'] = len(t)
            if r['source'] == 'Gold':
                row['expected_rows_18grid_60lead_7target_known_issues'] = row['issue_count'] * 18 * 60 * 7
                row['missing_rows_within_known_issues'] = row['expected_rows_18grid_60lead_7target_known_issues'] - r['rows'] + (r['duplicate_rows'] or 0)
            a = tables[r['source']]
            a['files'] += 1; a['rows'] += r['rows']; a['duplicates'] += r['duplicate_rows'] or 0
            for c, t in r['times'].items(): a['times'][c].update(t)
            a['variables'].update(r['categorical'].get('target', r['categorical'].get('short_name', [])))
            a['nulls'].update(r['nulls'])
            for c in r['columns']:
                if not c.startswith('feature_'):
                    continue
                fk = (r['source'], c)
                if fk not in feature_vars:
                    feature_vars[fk] = {'files': 0, 'records': 0, 'missing_values': 0}
                feature_vars[fk]['files'] += 1
                feature_vars[fk]['records'] += r['rows']
                feature_vars[fk]['missing_values'] += r['nulls'][c]
            for variable in r['variables']:
                label = variable.get('target', variable.get('short_name'))
                key = (r['source'], label, variable.get('type_of_level', ''), variable.get('level', ''), variable.get('units', 'UNKNOWN'))
                if key not in table_vars:
                    table_vars[key] = {'files': 0, 'rows': 0, 'times': set(), 'nulls': Counter(),
                                       'reference_repeated_rows_within_file': 0, 'reference_conflicting_states_within_file': 0}
                tv = table_vars[key]
                tv['files'] += 1; tv['rows'] += variable['rows']
                tv['times'].update(variable.get('valid_hours', [])); tv['nulls'].update(variable['nulls'])
                for c in ['reference_repeated_rows', 'reference_conflicting_states']:
                    tv[c + '_within_file'] += variable.get(c, 0)
        elif r.get('kind') == 'ZIP':
            row['messages_or_rows'] = len(r['members'])
            row['metadata'] = 'ZIP directory inspected; internal weather payload validation in archive_members.json'
        else:
            row['metadata'] = json.dumps({k: r[k] for k in ['dimensions', 'variables'] if k in r}, default=str)
        if r['status'] == 'UNKNOWN': errors.append(row)
        inventory.append(row)
    state_sets = {}
    for a in raw.values():
        m = a['meta']; vals = a['valids']; issues = a['issues']
        sk = m['shortName'] + ':' + str(m['level'])
        state_sets.setdefault(a['source'], {}).setdefault(sk, set()).update(vals)
        cadence = 1 if m['class'] == 'ea' and m['stepType'] == 'accum' else 6
        cov = dict(status='VERIFIED', source=a['source'], **m, files=a['files'], records=a['records'],
                   unique_message_identities=len(a['cells']), duplicate_messages=a['duplicates'],
                   conflicting_duplicate_messages=a['conflicts'], missing_values=a['missing_values'],
                   nonfinite_values=a['nonfinite_values'], value_count=a['value_count'],
                   issue_start=iso(min(issues)), issue_end=iso(max(issues)), issue_count=len(issues),
                   valid_start=iso(min(vals)), valid_end=iso(max(vals)), valid_count=len(vals),
                   lead_hours=sorted(a['leads']), member_ids=sorted(a['members']),
                   missing_issue_months_201401_202607=months(issues),
                   missing_valid_months_201401_202607=months(vals),
                   issue_gap_ranges_24h=ranges(issues, 24), valid_gap_ranges_at_cadence=ranges(vals, cadence),
                   cadence_hours=cadence)
        cov['start_end_steps'] = sorted({(i[2], i[3]) for i in a['cells']})
        cov['raw_grid_md5s'] = sorted(a['raw_grid_md5s'])
        cov['coordinate_sha256'] = a['coordinate_sha256']
        cov['interval_durations_hours'] = sorted({i[3] - i[2] for i in a['cells']})
        cov['issue_hours_utc'] = sorted({i % 24 for i in issues})
        cov['valid_hours_utc'] = sorted({i % 24 for i in vals})
        issue_cadence = 24 if m['class'] == 'ti' else (12 if m['dataType'] == 'fc' else 6)
        cov['issue_cadence_hours'] = issue_cadence
        cov['issue_gap_ranges_at_cadence'] = ranges(issues, issue_cadence)
        cov['issue_plus_endstep_mismatch'] = sum(i + end != valid for i, valid, start, end, member in a['cells']) if m['stepUnits'] == 1 else 'UNKNOWN'
        if a['source'].startswith('ERA5'):
            ref = defaultdict(set)
            for (issue, valid, start, end, member), vh in a['cells'].items():
                ref[(valid, end - start)].add(vh)
            cov['conflicting_reference_states'] = sum(len(v) > 1 for v in ref.values())
        if m['class'] == 'ti':
            by_issue = defaultdict(set)
            for issue, valid, start, end, member in a['cells']:
                by_issue[issue].add(end)
            expected = set(range(6, 361, 6))
            cov['missing_6h_leads_6_to_360'] = sum(len(expected - leads) for leads in by_issue.values())
            cov['issues_incomplete_60_steps'] = [iso(t) for t, leads in sorted(by_issue.items()) if expected - leads]
        coverage.append(cov)
    for (src, var, typ, lev, unit), tv in table_vars.items():
        vals = tv.pop('times')
        table_cov = dict(status='VERIFIED', source=src, shortName=var, typeOfLevel=typ or 'UNKNOWN',
                             level=lev or 'UNKNOWN', units=unit, **tv,
                             valid_start=iso(min(vals)) if vals else '', valid_end=iso(max(vals)) if vals else '',
                             valid_count=len(vals), missing_valid_months_201401_202607=months(vals),
                             cadence_hours=6, valid_gap_ranges_at_cadence=ranges(vals, 6))
        if src == 'Gold':
            issue_count = len(tables['Gold']['times']['run_time_utc'])
            table_cov['expected_rows_18grid_60lead_known_issues'] = issue_count * 18 * 60
            table_cov['missing_rows_within_known_issues'] = issue_count * 18 * 60 - tv['rows']
        coverage.append(table_cov)
    for (src, var), tv in feature_vars.items():
        coverage.append(dict(status='VERIFIED', source=src, shortName=var, typeOfLevel='table_column',
                             level='UNKNOWN', units='UNKNOWN', **tv))
    era5_pressure = [v for v in raw.values() if v['source'].startswith('ERA5') and v['meta']['typeOfLevel'] == 'isobaricInhPa']
    if not era5_pressure and not errors:
        for level in [850, 500]:
            for variable in ['t', 'q', 'u', 'v', 'z', 'gh']:
                coverage.append(dict(status='MISSING', source='ERA5_pressure_required', shortName=variable,
                                     typeOfLevel='isobaricInhPa', level=level, units='UNKNOWN', files=0,
                                     records=0, evidence='No ERA5 pressure-level message in discovered local GRIB corpus'))
    if not errors:
        era5_names = {v['meta']['shortName'] for v in raw.values() if v['source'].startswith('ERA5')}
        era5_names.update(k[1] for k in table_vars if k[0].startswith('ERA5'))
        for variable in ['sp', 'msl', 'tcc', 'tcw']:
            if variable not in era5_names:
                coverage.append(dict(status='MISSING', source='ERA5_surface_required', shortName=variable,
                                     typeOfLevel='surface', level='UNKNOWN', units='UNKNOWN', files=0,
                                     records=0, evidence='No ERA5 reference variable in inspected GRIB or ERA5 table payload'))
    output.mkdir(parents=True, exist_ok=True)
    def csv_write(rows, dest):
        converted = [{k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in row.items()} for row in rows]
        pd.DataFrame(converted).to_csv(dest, index=False, encoding='utf-8-sig')
    csv_write(inventory, output / 'data_inventory.csv')
    csv_write(coverage, output / 'variable_coverage.csv')
    summary = {'audit_utc': datetime.now(timezone.utc).isoformat(), 'inventory_files': len(inventory),
               'raw': [v for v in coverage if v.get('grid_md5')], 'coverage': coverage,
               'tables': {k: {**a, 'times': {c: sorted(t) for c, t in a['times'].items()}, 'variables': sorted(a['variables'])} for k, a in tables.items()},
               'errors': errors, 'state_times': {s: {v: sorted(t) for v, t in vs.items()} for s, vs in state_sets.items()}}
    (scratch / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, default=str), encoding='utf-8')
    hist = state_sets.get('ERA5_historical', {})
    if all(k + ':0' in hist for k in ['2t', '2d', '10u', '10v', 'tp', 'ssr', 'str']):
        common = set.intersection(*(hist[k + ':0'] for k in ['2t', '2d', '10u', '10v']))
        full = {t for t in common if all(all(h in hist[k + ':0'] for h in range(t - 5, t + 1)) for k in ['tp', 'ssr', 'str'])}
        segments = []
        for t in sorted(full):
            if not segments or t - segments[-1][-1] != 6: segments.append([t])
            else: segments[-1].append(t)
        windows = {f'L={L},H={H}': sum(max(0, len(s) - (L - 1) - H) for s in segments)
                   for L in [2, 4, 8, 28] for H in [1, 4, 12, 28, 60]}
        state_summary = dict(complete_state_count=len(full), segments=[[iso(s[0]), iso(s[-1]), len(s)] for s in segments],
                             missing_ranges_6h=ranges(full, 6), windows=windows,
                             note='Temporal availability before split/purge, reference conflict resolution and operational available_at gating; not independent samples')
        (scratch / 'state_window_summary.json').write_text(json.dumps(state_summary, indent=2), encoding='utf-8')
    changed = []
    for row in inventory:
        p = Path(row['path'])
        cp = scratch / (hashlib.sha256(row['path'].encode()).hexdigest() + '.pickle')
        with cp.open('rb') as f: r = pickle.load(f)
        if not p.exists() or (p.stat().st_size, p.stat().st_mtime_ns) != r['signature'][1:]: changed.append(row['path'])
    (scratch / 'integrity.json').write_text(json.dumps(dict(files_checked=len(inventory), changed_after_scan=changed), indent=2), encoding='utf-8')
    print('SUMMARIZED', len(inventory), 'files;', len(coverage), 'coverage rows;', len(errors), 'errors', flush=True)


def load_paths(scratch):
    return set(json.loads((scratch / 'paths.json').read_text(encoding='utf-8')))


def supplemental(scratch, output):
    """Verify archive copies and collapse Gold references across partitions."""
    known = {}
    cached = []
    active = load_paths(scratch)
    for cp in cache_files(scratch):
        with cp.open('rb') as f:
            r = pickle.load(f)
        if r['path'] in active:
            known[r['sha256']] = r
            cached.append(r)
    time_checks = {}
    for r in cached:
        if r.get('kind') not in {'Parquet', 'CSV'}:
            continue
        cols = r['columns']
        ic = next((c for c in ['run_time_utc', 'run_time', 'issue_time'] if c in cols), None)
        vc = next((c for c in ['valid_time_utc', 'valid_time'] if c in cols), None)
        if not ic or not vc or 'lead_time_hours' not in cols:
            continue
        need = [ic, vc, 'lead_time_hours']
        if r['kind'] == 'Parquet':
            batches = (b.to_pandas() for b in pq.ParquetFile(r['path']).iter_batches(batch_size=131072, columns=need))
        else:
            batches = pd.read_csv(r['path'], usecols=need, chunksize=131072)
        errors = nulls = total = 0
        for b in batches:
            issue = pd.to_datetime(b[ic], utc=True, errors='coerce')
            valid = pd.to_datetime(b[vc], utc=True, errors='coerce')
            lead = pd.to_numeric(b.lead_time_hours, errors='coerce')
            null = issue.isna() | valid.isna() | lead.isna()
            nulls += int(null.sum()); total += len(b)
            errors += int(((issue + pd.to_timedelta(lead, unit='h') != valid) & ~null).sum())
        time_checks[r['path']] = dict(time_relation_rows_checked=total, issue_plus_lead_mismatch_rows=errors, missing_time_or_lead_rows=nulls)
    (scratch / 'table_time_checks.json').write_text(json.dumps(time_checks, indent=2), encoding='utf-8')
    archive_rows = []
    for r in cached:
        if r.get('kind') != 'ZIP':
            continue
        with zipfile.ZipFile(r['path']) as z:
            for i in z.infolist():
                if Path(i.filename).suffix.lower() not in EXT - {'.zip'}:
                    continue
                data = z.read(i)
                sha = hashlib.sha256(data).hexdigest()
                match = known.get(sha)
                row = dict(path=r['path'] + '!' + i.filename, source='archive_payload',
                           kind=Path(i.filename).suffix, status='UNKNOWN', bytes=len(data), sha256=sha)
                if match:
                    row.update(status=match['status'], byte_identical_to=match['path'],
                               messages_or_rows=match.get('rows'), variables=';'.join(match.get('categorical', {}).get('target', [])))
                elif Path(i.filename).suffix == '.parquet':
                    t = scan_table(Path(i.filename), pq.ParquetFile(io.BytesIO(data)).read().to_pandas())
                    row.update(status='VERIFIED', messages_or_rows=t['rows'], variables=';'.join(t['categorical'].get('target', [])),
                               metadata=json.dumps({k: t[k] for k in ['dtypes', 'categorical', 'coords', 'nulls', 'duplicate_rows', 'times']}, sort_keys=True))
                archive_rows.append(row)
    (scratch / 'archive_members.json').write_text(json.dumps(archive_rows), encoding='utf-8')
    inv_path = output / 'data_inventory.csv'
    inv = pd.read_csv(inv_path)
    # Re-running supplement never appends an archive payload twice.
    inv = inv[~inv['path'].str.contains('!', regex=False)]
    physical_rows = inv.set_index('path').to_dict('index')
    for row in archive_rows:
        if 'byte_identical_to' not in row: continue
        base = physical_rows[row['byte_identical_to']]
        for col in ['issue_start', 'issue_end', 'valid_start', 'valid_end', 'issue_count', 'valid_count',
                    'metadata', 'duplicate_rows_within_file']:
            row[col] = base.get(col)
        row['kind'] = str(base['kind']) + ' (ZIP member)'
        row['verification_method'] = 'ZIP CRC and SHA256 byte identity to inspected physical file'
    (scratch / 'archive_members.json').write_text(json.dumps(archive_rows, default=str), encoding='utf-8')
    for col in ['time_relation_rows_checked', 'issue_plus_lead_mismatch_rows', 'missing_time_or_lead_rows']:
        inv[col] = inv.path.map(lambda p: time_checks.get(p, {}).get(col))
    pd.concat([inv, pd.DataFrame(archive_rows)], ignore_index=True).to_csv(inv_path, index=False, encoding='utf-8-sig')
    refs = []
    issue_owners = defaultdict(list)
    lead_counts = Counter()
    gold_files = sorted(Path('data/training/tigge_era5_correction').rglob('*.parquet'))
    for p in gold_files:
        pf = pq.ParquetFile(p)
        cols = ['run_time_utc', 'valid_time_utc', 'lead_time_hours', 'target', 'latitude', 'longitude', 'era5_value']
        df = pf.read(columns=cols).to_pandas()
        for t in df.run_time_utc.unique(): issue_owners[str(t)].append(p.as_posix())
        group = df.groupby(['target', 'valid_time_utc', 'latitude', 'longitude'], observed=True).era5_value.agg(['min', 'max', 'count']).reset_index()
        refs.append(group)
        lead_counts.update({int(k): int(v) for k, v in df.lead_time_hours.value_counts().items()})
    ref = pd.concat(refs, ignore_index=True)
    reduced = ref.groupby(['target', 'valid_time_utc', 'latitude', 'longitude'], observed=True).agg({'min': 'min', 'max': 'max', 'count': 'sum'}).reset_index()
    ref_summary = {}
    for target, df in reduced.groupby('target', observed=True):
        times = sorted(set(df.valid_time_utc.astype('int64') // 3_600_000_000_000))
        conflict = ((df['max'] - df['min']).abs() > 1e-6)
        ref_summary[target] = dict(unique_grid_time_states=len(df), repeated_reference_rows=int((df['count']-1).clip(lower=0).sum()),
                                   conflicting_states=int(conflict.sum()), max_spread=float((df['max']-df['min']).max()),
                                   valid_count=len(times), valid_start=iso(min(times)), valid_end=iso(max(times)),
                                   valid_gap_ranges_6h=ranges(times, 6))
    reduced.to_pickle(scratch / 'gold_reference_states.pkl')
    (scratch / 'gold_reference_summary.json').write_text(json.dumps(dict(targets=ref_summary,
        overlapping_issue_partitions={t: ps for t, ps in issue_owners.items() if len(ps) > 1},
        lead_row_counts=dict(lead_counts)), indent=2), encoding='utf-8')
    attach_gold_coverage(output, ref_summary)
    print('SUPPLEMENTED', len(archive_rows), 'archive members;', len(reduced), 'unique Gold reference states', flush=True)


def attach_gold_coverage(output, ref_summary):
    path = output / 'variable_coverage.csv'
    coverage = pd.read_csv(path, keep_default_na=False)
    for target, values in ref_summary.items():
        mask = (coverage.source == 'Gold') & (coverage.shortName == target)
        for field in ['unique_grid_time_states', 'repeated_reference_rows', 'conflicting_states', 'max_spread']:
            coverage.loc[mask, 'gold_reference_' + field + '_global'] = values[field]
    coverage.to_csv(path, index=False, encoding='utf-8-sig')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--scratch', type=Path, default=Path('.runtime/weather_ai_audit'))
    ap.add_argument('--output', type=Path, default=Path('reports/weather_ai'))
    ap.add_argument('--summarize-only', action='store_true')
    ap.add_argument('--supplement-only', action='store_true')
    args = ap.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    if args.supplement_only:
        supplemental(args.scratch, args.output)
        return
    if not args.summarize_only:
        paths = discover()
        (args.scratch / 'paths.json').write_text(json.dumps(paths), encoding='utf-8')
        print('DISCOVERED', len(paths), 'files', flush=True)
        composites = verified_composites(paths)
        leaves = [p for p in paths if p not in composites]
        print('BYTE-VERIFIED COMPOSITES', len(composites), 'streams; inspecting', len(leaves), 'leaf files', flush=True)
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(worker, (p, args.scratch.as_posix())): p for p in leaves}
            for i, fut in enumerate(as_completed(futures), 1):
                cp = fut.result()
                if i % 20 == 0 or i == len(leaves):
                    print('SCANNED', i, '/', len(leaves), futures[fut], flush=True)
        for name, components in composites.items(): compose_verified(name, components, args.scratch)
    summarize(args.scratch, args.output)


if __name__ == '__main__':
    main()

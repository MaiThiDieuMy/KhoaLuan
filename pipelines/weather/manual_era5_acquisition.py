"""Manual, missing-only ERA5 acquisition. Import and dry-run never contact CDS.

Execution is a separate operator action, NOT authorized by preparation/review.
One stable request per invocation; uncertain POST outcomes never auto-resubmit.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import logging
import os
from pathlib import Path
import shutil
import time
from datetime import datetime, timezone


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(2**20), b''):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, obj):
    """Atomic state update; only acquisition-owned state may be updated."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('x', encoding='utf-8') as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def coordinates(area):
    n, w, s, e = area
    # All contract coordinates are exact binary quarters; never round a source grid.
    if any(float(x)*4 != int(float(x)*4) for x in area) or n < s or e < w:
        raise ValueError('Quarter-degree rectangular grid required')
    return {(y/4, x/4) for y in range(int(s*4), int(n*4)+1)
            for x in range(int(w*4), int(e*4)+1)}


def requested_hours(request):
    return {int(datetime(int(y), int(m), int(d), int(t[:2]), tzinfo=timezone.utc).timestamp()//3600)
            for y, m, d, t in itertools.product(request['year'], request['month'],
                                                request['day'], request['time'])}


def dry_run(plan):
    """Local-only manifest reconciliation, no filesystem writes or client imports."""
    seen = set()
    outputs = set()
    by_family = {}
    for row in plan['requests']:
        req = row['request']
        if row['id'] != digest({'dataset': row['dataset'], 'request': req}):
            raise ValueError('Request fingerprint mismatch')
        if row['id'] in seen or row['output'] in outputs:
            raise ValueError('Duplicate request/output')
        seen.add(row['id']); outputs.add(row['output'])
        if Path(row['output']).is_absolute() or '..' in Path(row['output']).parts:
            raise ValueError('Unsafe output')
        hours = requested_hours(req)
        if digest(sorted(hours)) != row['hours_sha256'] or len(hours) != row['timestamps']:
            raise ValueError('Cartesian time expansion mismatch')
        if row['overfetch_timestamps'] or row['existing_payload_overlap_points']:
            raise ValueError('Plan reacquires verified identities')
        pts = coordinates(req['area'])
        if len(pts) != row['grid_points']:
            raise ValueError('Grid mismatch')
        key = (row['family'], row['tile'])
        old = by_family.setdefault(key, set())
        if old & hours:
            raise ValueError('Temporal duplicate in family/tile')
        old.update(hours)
    return {'status': 'PASS', 'requests': len(seen), 'provider_calls': 0,
            'estimated_uncompressed_float64_bytes': sum(r['uncompressed_float64_bytes'] for r in plan['requests'])}


UNITS = {'t': {'K'}, 'q': {'kg kg**-1'}, 'u': {'m s**-1'}, 'v': {'m s**-1'},
         'z': {'m**2 s**-2'}, 'sp': {'Pa'}, '2t': {'K'}, '2d': {'K'},
         '10u': {'m s**-1'}, '10v': {'m s**-1'}, 'tp': {'m'},
         'ssr': {'J m**-2'}, 'str': {'J m**-2'}}


def numerical_qc(path, row):
    """Whole-file metadata, exact coordinate/identity, finite and interval checks.

    This is acquisition QC only. Joint sp/pressure below-ground QC stays pending.
    Does not clip physically suspicious finite values; records observed extrema.
    """
    import eccodes as ec
    import numpy as np
    expected_hours = requested_hours(row['request'])
    expected_grid = coordinates(row['request']['area'])
    levels = list(map(int, row['request'].get('pressure_level', [0])))
    expected = set(itertools.product(expected_hours, row['short_names'], levels))
    allowed_versions = set(row.get('allowed_expvers', ['0001']))
    if not allowed_versions or not allowed_versions <= {'0001', '0005'}:
        raise ValueError('Only explicit final ERA5 or preliminary ERA5T versions supported')
    seen = set(); versions = set(); extrema = {}; flags = {'negative_tp': 0, 'negative_sp': 0, 'negative_q': 0}
    with Path(path).open('rb') as stream:
        while True:
            g = ec.codes_grib_new_from_file(stream)
            if g is None:
                break
            try:
                get = lambda k: ec.codes_get(g, k)
                var = get('shortName')
                h = int(datetime.strptime(f"{int(get('validityDate')):08d}{int(get('validityTime')):04d}",
                                          '%Y%m%d%H%M').replace(tzinfo=timezone.utc).timestamp()//3600)
                level = int(get('level')) if 'pressure_level' in row['request'] else 0
                key = (h, var, level)
                if key not in expected or key in seen:
                    raise ValueError('Unexpected or duplicate identity')
                version = str(get('expver')).zfill(4)
                if get('class') != 'ea' or get('units') not in UNITS[var] or version not in allowed_versions:
                    raise ValueError('Wrong product/version/unit')
                versions.add(version)
                duration = int(get('endStep')) - int(get('startStep'))
                if row['family'] == 'surface_hourly':
                    if get('stepType') != 'accum' or get('dataType') != 'fc' or duration != 1 or int(get('stepUnits')) != 1:
                        raise ValueError('Expected one-hour ERA5 internal-forecast accumulation')
                elif get('stepType') != 'instant' or get('dataType') != 'an' or duration != 0 or int(get('endStep')) != 0:
                    raise ValueError('Expected ERA5 instantaneous analysis')
                if 'pressure_level' in row['request'] and get('typeOfLevel') != 'isobaricInhPa':
                    raise ValueError('Wrong pressure coordinate')
                lat = ec.codes_get_array(g, 'latitudes'); lon = ec.codes_get_array(g, 'longitudes')
                pairs = list(zip(lat.tolist(), lon.tolist()))
                if set(pairs) != expected_grid or len(pairs) != len(expected_grid):
                    raise ValueError('Exact grid mismatch')
                values = ec.codes_get_values(g)
                if int(get('numberOfMissing')) or not np.isfinite(values).all():
                    raise ValueError('Missing/nonfinite GRIB values')
                lo, hi = float(values.min()), float(values.max())
                prior = extrema.setdefault(f'{var}:{level}', [lo, hi])
                prior[0] = min(prior[0], lo); prior[1] = max(prior[1], hi)
                if var in {'tp', 'sp', 'q'}:
                    flags['negative_'+var] += int((values < 0).sum())
                seen.add(key)
            finally:
                ec.codes_release(g)
    if seen != expected:
        raise ValueError('Missing GRIB messages')
    result = {'status': 'PASS_ACQUISITION_QC', 'messages': len(seen), 'extrema': extrema,
              'flags': flags, 'below_ground_qc': 'PENDING_JOINT_DATASET_QC', 'qc_version': 1}
    if allowed_versions != {'0001'}:
        result.update(observed_expvers=sorted(versions), preliminary_reference='0005' in versions)
    return result


def validate_existing(target, receipt, row):
    if not receipt.exists():
        raise ValueError('Existing file lacks immutable QC receipt; never overwrite')
    r = read(receipt)
    if r['request_id'] != row['id'] or r['sha256'] != sha(target) or r['bytes'] != target.stat().st_size:
        raise ValueError('Existing checksum/identity mismatch')
    if r['qc']['status'] != 'PASS_ACQUISITION_QC' or numerical_qc(target, row) != r['qc']:
        raise ValueError('Existing payload QC mismatch')
    return r


def finalize(partial, target):
    """Atomic no-replace publication on the same local filesystem."""
    os.link(partial, target)  # fails if target already exists; unlike os.replace
    Path(partial).unlink()


def request_lock(path):
    """OS-owned lease: a crash/reboot releases it without deleting saved jobs."""
    handle=Path(path).open('a+b')
    try:
        handle.seek(0);handle.write(b'0');handle.flush();handle.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise RuntimeError('REQUEST_IS_LOCKED_BY_ANOTHER_PROCESS') from None
    return handle


def run_one(plan, row, output, *, client_factory, sleep=time.sleep, adopt_job=None, return_when_pending=False):
    """Manual execution core. Client injected in tests; no implicit POST retry."""
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    target = (output/row['output']).resolve()
    if not target.is_relative_to(output):
        raise ValueError('Output traversal')
    target.parent.mkdir(parents=True, exist_ok=True)
    receipt = target.with_suffix('.receipt.json')
    state_path = target.with_suffix('.job.json')
    lock = request_lock(target.with_suffix('.lock'))
    try:
        if target.exists():
            return validate_existing(target, receipt, row)
        state = read(state_path) if state_path.exists() else {'request_id': row['id'], 'plan_sha256': digest(plan)}
        if state['request_id'] != row['id'] or state['plan_sha256'] != digest(plan):
            raise ValueError('Resume binding mismatch')
        if state.get('status') == 'SUBMITTING_UNCERTAIN' and not adopt_job:
            raise ValueError('Uncertain POST: adopt verified existing job, never automatically resubmit')
        job = state.get('job_id') or row.get('existing_job_id') or adopt_job
        client = client_factory()
        if job:
            remote = client.get_remote(job)
            if remote.collection_id != row['dataset'] or remote.request != row['request']:
                raise ValueError('Existing remote job request mismatch')
        else:
            state.update(status='SUBMITTING_UNCERTAIN')
            save(state_path, state)  # persisted BEFORE POST
            remote = client.submit(row['dataset'], row['request'])
            job = remote.request_id
        state.update(job_id=job, status='SUBMITTED_OR_RESUMED')
        save(state_path, state)
        failures = 0
        for poll in range(60):
            try:
                remote = client.get_remote(job)
                status = remote.status
                failures = 0
            except Exception as exc:
                state.update(last_error_type=type(exc).__name__, status='TRANSIENT_GET_FAILURE')
                save(state_path, state)
                if return_when_pending:
                    return {'status': 'WAITING_PROVIDER_STATUS', 'job_id': job, 'request_id': row['id']}
                failures += 1
                if failures >= 5:
                    raise RuntimeError('GET retries exhausted; resume saved job') from None
                sleep(min(60, 5*2**(failures-1)))
                continue
            state.update(status=status, observations=poll+1)
            save(state_path, state)
            if status in {'failed', 'rejected', 'dismissed', 'cancelled'}:
                raise RuntimeError('Provider terminal state; no automatic replacement submission')
            if status == 'successful':
                break
            if status not in {'accepted', 'running', 'queued'}:
                raise RuntimeError('Unknown provider state; inspect saved job manually')
            if return_when_pending:
                return {'status': 'WAITING_PROVIDER_JOB', 'job_id': job, 'request_id': row['id']}
            sleep(min(60, 10*2**min(poll, 3)))
        else:
            raise RuntimeError('Poll budget exhausted; resume saved job later')
        # Unique partial attempts retain interrupted bytes for inspection; never overwrite them.
        for attempt in range(5):
            partial = target.with_suffix(f'.attempt-{time.time_ns()}.partial')
            try:
                remote.download(str(partial))
                break
            except Exception as exc:
                state.update(last_error_type=type(exc).__name__, status='DOWNLOAD_RETRY', attempt=attempt+1)
                save(state_path, state)
                if return_when_pending:
                    raise RuntimeError('Download interrupted; resume saved job later') from None
                if attempt == 4:
                    raise RuntimeError('Download retry budget exhausted; same job retained') from None
                sleep(min(60, 5*2**attempt))
        qc = numerical_qc(partial, row)
        record = {'request_id': row['id'], 'job_id': job, 'plan_sha256': digest(plan),
                  'sha256': sha(partial), 'bytes': partial.stat().st_size, 'qc': qc,
                  'retrieved_at_utc': datetime.now(timezone.utc).isoformat(), 'available_at': None}
        if receipt.exists():
            raise ValueError('Orphan receipt requires manual reconciliation')
        save(receipt, record)
        finalize(partial, target)
        state.update(status='FINALIZED'); save(state_path, state)
        return record
    except Exception as exc:
        # Never serialize provider exceptions, signed URLs, tokens or client configuration.
        error = target.with_suffix(f'.error-{time.time_ns()}.json')
        save(error, {'type': type(exc).__name__, 'request_id': row['id'],
                     'at_utc': datetime.now(timezone.utc).isoformat(), 'status': 'FAILED_OR_PAUSED'})
        raise
    finally:
        lock.close()  # OS releases the lease even on process death; file may remain.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--request-id')
    parser.add_argument('--storage-clearance', type=Path)
    parser.add_argument('--adopt-job')
    args = parser.parse_args()
    plan = read(args.plan)
    summary = dry_run(plan)
    if not args.execute:
        print(json.dumps(summary, indent=2)); return
    if not args.request_id or not args.storage_clearance:
        parser.error('Execution requires one --request-id and a new storage-clearance record')
    clearance = read(args.storage_clearance)
    if clearance.get('plan_sha256') != digest(plan) or clearance.get('status') != 'RECONCILED_NO_DUPLICATE_ACQUISITION' or not clearance.get('reviewer') or not clearance.get('storage_inventory_sha256'):
        raise ValueError('Unobserved storage must be reconciled before future execution')
    row = next(r for r in plan['requests'] if r['id'] == args.request_id)
    output = Path(plan['output_root'])
    base = output
    while not base.exists():
        base = base.parent
    if shutil.disk_usage(base).free < plan['storage_reserve_bytes']:
        raise RuntimeError('Insufficient disk reserve; do not reduce cohort')
    # Import provider only past all explicit execution and local preflight gates.
    logging.disable(logging.CRITICAL)
    from ecmwf.datastores import Client
    def factory():
        return Client(url='https://cds.climate.copernicus.eu/api', progress=False,
                      maximum_tries=1, timeout=60, cleanup=False)
    try:
        result = run_one(plan, row, output, client_factory=factory, adopt_job=args.adopt_job)
        print(json.dumps(result, indent=2))
    except Exception as exc:
        raise SystemExit('Acquisition stopped: '+type(exc).__name__+'; inspect local job/error state; no automatic resubmission') from None


if __name__ == '__main__':
    main()

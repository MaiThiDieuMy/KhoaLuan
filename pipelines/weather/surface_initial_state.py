"""Collect an unapproved IFS initial-state candidate, never a production forecast.

python -m pipelines.weather.surface_initial_state collect --origin latest --output DIR

Step-zero IFS fields are a different product from ERA5 analyses. Previous-cycle
0..6h fluxes keep their forecast provenance. Delivery/format checks cannot approve
that domain transfer, create an InitialStateApproval, or call model inference.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import sys
from urllib.error import HTTPError, URLError
from http.client import RemoteDisconnected
import time
from urllib.request import Request, urlopen

import numpy as np

from pipelines.weather import surface_forecast as f

ROOT = Path(__file__).resolve().parents[2]
BASE = 'https://data.ecmwf.int/forecasts'
SOURCE = 'ECMWF_IFS_oper_step0_and_prior_cycle_6h_candidate'
UNITS = ('K', 'K', 'm s-1', 'm s-1', 'mm/6h', 'J m-2/6h', 'J m-2/6h')
RAW_UNITS = ('K', 'K', 'm s**-1', 'm s**-1', 'm', 'J m**-2', 'J m**-2')
PARAM_IDS = (167, 168, 165, 166, 228, 176, 177)
DOCS = ['https://www.ecmwf.int/en/forecasts/datasets/open-data',
        'https://confluence.ecmwf.int/spaces/DAC/pages/738041083/ECMWF+open+data+getting+the+data']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def origin_time(value):
    result = f.utc(datetime.fromisoformat(value), 'origin')
    if result.hour % 6 or result.minute or result.second or result.microsecond:
        raise ValueError('Origin must be an exact six-hour UTC boundary')
    return result


def source_url(issue, step):
    stamp = issue.strftime('%Y%m%d%H0000')
    return f'{BASE}/{issue:%Y%m%d}/{issue:%H}z/ifs/0p25/oper/{stamp}-{step}h-oper-fc'


def request_plan(origin):
    return [dict(state_index=i, target=target, valid=origin-timedelta(hours=(7-i)*6),
                 issue=origin-timedelta(hours=(7-i)*6+(6 if c >= 4 else 0)),
                 step=6 if c >= 4 else 0)
            for i in range(8) for c, target in enumerate(f.TARGETS)]


def index_field(rows, target, issue, step):
    selected = [r for r in rows if r.get('param') == target and r.get('levtype') == 'sfc'
                and r.get('type') == 'fc' and r.get('stream') == 'oper'
                and str(r.get('step')) == str(step) and str(r.get('date')) == issue.strftime('%Y%m%d')
                and str(r.get('time')).zfill(4) == issue.strftime('%H%M')]
    if len(selected) != 1:
        raise ValueError(f'Expected exactly one indexed field: {target}')
    row = selected[0]
    if any(type(row.get(k)) is not int for k in ('_offset', '_length')) or row['_offset'] < 0 or not 0 < row['_length'] <= 4_000_000:
        raise ValueError('Invalid or excessive indexed byte range')
    return row


def grid_indices(header):
    """Exact native cells only; no nearest-neighbour substitution/interpolation."""
    expected = {'gridType': 'regular_ll', 'Ni': 1440, 'Nj': 721,
                'iDirectionIncrementInDegrees': .25, 'jDirectionIncrementInDegrees': .25,
                'iScansNegatively': 0, 'jScansPositively': 0,
                'jPointsAreConsecutive': 0, 'alternativeRowScanning': 0}
    if any(header.get(k) != v for k, v in expected.items()):
        raise ValueError('Unsupported native grid or scanning order')
    first_lat = header['latitudeOfFirstGridPointInDegrees']
    first_lon = header['longitudeOfFirstGridPointInDegrees']
    indices = []
    for lat in f.LATITUDE:
        for lon in f.LONGITUDE:
            j = (first_lat-lat)/.25
            i = ((lon-first_lon) % 360)/.25
            if j != int(j) or i != int(i) or not 0 <= j < 721 or not 0 <= i < 1440:
                raise ValueError('Missing exact training coordinate')
            indices.append(int(j)*1440+int(i))
    return np.array(indices, dtype=np.int64)


def validate_field(header, target, valid, issue):
    c = f.TARGETS.index(target)
    expected = {'shortName': target, 'paramId': PARAM_IDS[c], 'units': RAW_UNITS[c],
                'class': 'od', 'stream': 'oper', 'dataType': 'fc', 'stepUnits': 1,
                'stepType': 'instant' if c < 4 else 'accum', 'startStep': 0,
                'endStep': 0 if c < 4 else 6,
                'dataDate': int(issue.strftime('%Y%m%d')), 'dataTime': int(issue.strftime('%H%M')),
                'validityDate': int(valid.strftime('%Y%m%d')), 'validityTime': int(valid.strftime('%H%M')),
                'typeOfLevel': 'heightAboveGround' if c < 4 else 'surface',
                'level': (2 if c < 2 else 10) if c < 4 else 0}
    if valid != issue+timedelta(hours=expected['endStep']) or any(header.get(k) != v for k, v in expected.items()):
        raise ValueError(f'Source parameter/unit/height/time/interval mismatch: {target}')


def decode(path, target, valid, issue):
    import eccodes as ec
    with Path(path).open('rb') as stream:
        g = ec.codes_grib_new_from_file(stream)
        if g is None:
            raise ValueError('Missing GRIB message')
        try:
            keys = ('shortName', 'paramId', 'units', 'class', 'stream', 'dataType', 'stepUnits',
                    'stepType', 'startStep', 'endStep', 'dataDate', 'dataTime', 'validityDate', 'validityTime',
                    'typeOfLevel', 'level', 'gridType', 'Ni', 'Nj', 'iDirectionIncrementInDegrees',
                    'jDirectionIncrementInDegrees', 'iScansNegatively', 'jScansPositively',
                    'jPointsAreConsecutive', 'alternativeRowScanning', 'latitudeOfFirstGridPointInDegrees',
                    'longitudeOfFirstGridPointInDegrees', 'md5GridSection', 'generatingProcessIdentifier')
            header = {k: ec.codes_get(g, k) for k in keys}
            validate_field(header, target, valid, issue)
            full = np.asarray(ec.codes_get_values(g), dtype=np.float64)
            if full.size != header['Ni']*header['Nj']:
                raise ValueError('Incomplete native grid')
            values = full[grid_indices(header)]
            if not np.isfinite(values).all() or np.any(values == ec.codes_get(g, 'missingValue')):
                raise ValueError('Missing exact-cell value')
            if target == 'tp':
                values = values*1000  # metres of water -> mm; preserve full 0..6h interval
        finally:
            ec.codes_release(g)
        other = ec.codes_grib_new_from_file(stream)
        if other is not None:
            ec.codes_release(other)
            raise ValueError('Byte range contains more than one GRIB message')
    return values.reshape(6, 3), header


class Delivery:
    def __init__(self, raw):
        self.raw = raw
        self.indexes = {}
        self.calls = []
        self.bytes = 0

    def read(self, url, *, byte_range=None):
        for attempt in range(3):
            try:return self._read(url,byte_range=byte_range)
            except HTTPError as error:
                if error.code not in {429,500,502,503,504} or attempt==2:raise
            except (URLError,RemoteDisconnected,TimeoutError,ConnectionError):
                if attempt==2:raise
            self.calls.append(dict(url=url,status='TRANSIENT_RETRY',attempt=attempt+1,
                received_at_utc=datetime.now(timezone.utc).isoformat()))
            time.sleep(attempt+1)

    def _read(self, url, *, byte_range=None):
        headers = {'Accept-Encoding': 'identity', 'User-Agent': 'AgroWeather-initial-state-research/1'}
        limit = 1_500_000
        if byte_range:
            start, length = byte_range
            headers['Range'] = f'bytes={start}-{start+length-1}'
            limit = length
        if self.bytes+limit > 128_000_000:
            raise ValueError('Bounded acquisition byte budget exceeded')
        try:
            with urlopen(Request(url, headers=headers), timeout=25) as response:
                if byte_range and (response.status != 206 or not response.headers.get('Content-Range', '').startswith(f'bytes {start}-{start+length-1}/')):
                    raise ValueError('Server did not honor the exact byte range')
                content = response.read(limit+1)
                if len(content) > limit or (byte_range and len(content) != length):
                    raise ValueError('Incomplete or excessive HTTP body')
                received = datetime.now(timezone.utc)
                receipt = dict(url=url, status=response.status, received_at_utc=received.isoformat(),
                               bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
                               last_modified=response.headers.get('Last-Modified'),
                               availability_semantics='actual local receipt; not inferred original provider publication')
                self.bytes += len(content)
                self.calls.append(receipt)
                return content, receipt
        except HTTPError as error:
            self.calls.append(dict(url=url, status=error.code, received_at_utc=datetime.now(timezone.utc).isoformat()))
            raise

    def index(self, issue, step):
        url = source_url(issue, step)+'.index'
        if url not in self.indexes:
            content, receipt = self.read(url)
            rows = [json.loads(line) for line in content.decode('utf-8').splitlines() if line.strip()]
            path = self.raw/f'{issue:%Y%m%d%H}-{step}h.index'
            with path.open('xb') as stream:
                stream.write(content)
            self.indexes[url] = (rows, receipt)
        return self.indexes[url][0]


def candidate_arrays(values, hours, available):
    shape = (8, 7, 6, 3)
    if values.shape != shape or available.shape != shape or hours.shape != (8,):
        raise ValueError('Exactly eight complete states required')
    if hours.dtype.kind not in 'iu' or np.any(np.diff(hours) != 6) or not np.isfinite(values).all() or not np.isfinite(available).all():
        raise ValueError('Missing/cadence/nonfinite input')
    if np.any(values[:, 1] > values[:, 0]) or np.any(values[:, 4:6] < 0):
        raise ValueError('Physical QC failed; no clipping or filling')
    valid = np.broadcast_to(hours[:, None, None, None], shape)
    if np.any(available < valid):
        raise ValueError('Receipt precedes valid time')
    starts = valid.copy()
    starts[:, 4:] -= 6
    return dict(values=values, valid_hours=hours, available_hours=available,
                qc=np.zeros(shape, dtype=np.uint8), interval_start_hours=starts, interval_end_hours=valid)


def normalise_dewpoint(values):
    """Explicit input-only support projection; raw bytes/values stay retained."""
    result=np.array(values,copy=True);result[:,1]=np.minimum(result[:,1],result[:,0])
    changed=np.argwhere(result[:,1]!=values[:,1]);rows=[]
    for state,lat,lon in changed:
        rows.append(dict(state_index=int(state),latitude=f.LATITUDE[lat],longitude=f.LONGITUDE[lon],
            target='2d',unit='K',raw_value=float(values[state,1,lat,lon]),
            processed_value=float(result[state,1,lat,lon]),rule='Td=min(Td,T)'))
    return result,rows


def publish_delivery(output,raw,selected,values,available,lineage,calls,*,normalise=False,recovery=None):
    original=values.copy();normalisation=[]
    if normalise:values,normalisation=normalise_dewpoint(values)
    hours=np.array([int((selected-timedelta(hours=(7-i)*6)).timestamp()//3600) for i in range(8)],dtype=np.int64)
    arrays=candidate_arrays(values,hours,available)
    payload=output/'candidate_state.npz';np.savez_compressed(payload,**arrays)
    np.save(output/'raw_input_values.npy',original,allow_pickle=False)
    with (output/'input_normalisation.csv').open('x',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=['state_index','latitude','longitude','target','unit','raw_value','processed_value','rule'])
        writer.writeheader();writer.writerows(normalisation)
    receipt=dict(status='VERIFIED_DELIVERY_CANDIDATE_NOT_APPROVED',decision='NO_GO_SOURCE_DOMAIN_VALIDATION_REQUIRED',
        source=SOURCE,product_version='IFS_OpenData_oper_0p25_fc_step0_plus_prior_6h',
        origin_time=selected.isoformat(),runtime_cutoff=datetime.now(timezone.utc).isoformat(),
        shape=list(values.shape),channels=list(f.TARGETS),units=list(UNITS),latitude=list(f.LATITUDE),longitude=list(f.LONGITUDE),
        payload_path=str(payload.resolve()),payload_sha256=sha(payload),finite_values=int(np.isfinite(values).sum()),grib_messages=len(lineage),
        downloaded_bytes=sum(r.get('bytes',0) for r in calls),observed_delivery=True,source_approved=False,operational_approval=False,
        training_source='ERA5 analyses plus aggregated internal short-forecast hourly fluxes',
        input_normalisation=dict(enabled=normalise,rule='Td=min(Td,T)' if normalise else 'identity',
            changed_values=len(normalisation),max_absolute_change_K=float(np.max(np.abs(values-original))),
            raw_values_sha256=sha(output/'raw_input_values.npy'),changes_sha256=sha(output/'input_normalisation.csv')),
        recovery=recovery,missing_evidence=['Matched IFS-input versus ERA5-input evaluation with the same frozen model and valid cohort.',
            'Prospective forecast/reference evaluation and an explicit source acceptance receipt.'],
        scientific_metrics=None,inference_executed=False,docs=DOCS)
    write(output/'delivery_receipt.json',receipt);write(output/'lineage.json',lineage);write(output/'http_receipts.json',calls)
    report(output,raw,arrays,receipt)
    return receipt


def recover_downloaded(source,raw,origin,output,*,normalise=False):
    """Resume after QC failure from complete, hash-bound HTTP receipts; no fetch."""
    if output.exists():raise ValueError('Recovery needs a new output directory')
    failed=source/'failed_run.json';calls=json.loads(failed.read_text(encoding='utf-8'))['http_calls']
    selected=origin_time(origin);values=np.empty((8,7,6,3));available=np.empty_like(values);lineage=[]
    for item in request_plan(selected):
        target,issue,valid=item['target'],item['issue'],item['valid']
        path=raw/f'{valid:%Y%m%d%H}-{target}.grib2';digest=sha(path)
        matches=[r for r in calls if r.get('status')==206 and r.get('sha256')==digest and r['url']==source_url(issue,item['step'])+'.grib2']
        if not matches:raise ValueError('Complete saved bytes and original receipt required for recovery')
        http=matches[-1];field,header=decode(path,target,valid,issue);c=f.TARGETS.index(target)
        values[item['state_index'],c]=field;available[item['state_index'],c]=datetime.fromisoformat(http['received_at_utc']).timestamp()/3600
        lineage.append(dict(target=target,valid_time=valid.isoformat(),source_issue=issue.isoformat(),raw_path=str(path.resolve()),
            raw_sha256=digest,header=header,delivery=http,initial_state_scope='IFS step-zero field' if c<4 else 'previous-cycle forecast 0..6h flux'))
    output.mkdir(parents=True)
    return publish_delivery(output,raw,selected,values,available,lineage,calls,normalise=normalise,
        recovery=dict(failed_run_sha256=sha(failed),source_directory=str(source.resolve()),provider_calls=0))


def collect(output, origin, raw, *, normalise=False):
    if output.exists() or raw.exists():
        raise ValueError('Use new output and raw directories; acquisition never overwrites a run')
    output.mkdir(parents=True)
    raw.mkdir(parents=True)
    delivery = Delivery(raw)
    try:
        now = datetime.now(timezone.utc)
        if origin == 'latest':
            boundary = now.replace(hour=now.hour//6*6, minute=0, second=0, microsecond=0)
            for lag in range(3):  # bounded publication probe, never an endless retry
                selected = boundary-timedelta(hours=6*lag)
                try:
                    rows = delivery.index(selected, 0)
                except HTTPError as error:
                    if error.code == 404:
                        continue
                    raise
                for target in f.TARGETS[:4]:
                    index_field(rows, target, selected, 0)
                break
            else:
                raise ValueError('No available origin within three bounded publication probes')
        else:
            selected = origin_time(origin)
        if selected > now:
            raise ValueError('Cannot collect future initial states')
        values = np.empty((8, 7, 6, 3), dtype=np.float64)
        available = np.empty_like(values)
        lineage = []
        for item in request_plan(selected):
            target, issue, valid = item['target'], item['issue'], item['valid']
            entry = index_field(delivery.index(issue, item['step']), target, issue, item['step'])
            data, receipt = delivery.read(source_url(issue, item['step'])+'.grib2',
                                          byte_range=(entry['_offset'], entry['_length']))
            path = raw/f'{valid:%Y%m%d%H}-{target}.grib2'
            with path.open('xb') as stream:
                stream.write(data)
            field, header = decode(path, target, valid, issue)
            c = f.TARGETS.index(target)
            values[item['state_index'], c] = field
            available[item['state_index'], c] = datetime.fromisoformat(receipt['received_at_utc']).timestamp()/3600
            lineage.append(dict(target=target, valid_time=valid.isoformat(), source_issue=issue.isoformat(),
                                raw_path=str(path.resolve()), raw_sha256=sha(path), header=header, delivery=receipt,
                                initial_state_scope='IFS step-zero field' if c < 4 else 'previous-cycle forecast 0..6h flux'))
            if c == 6:
                print(json.dumps(dict(state=item['state_index']+1, total=8, valid_time=valid.isoformat(), downloaded_bytes=delivery.bytes)), flush=True)
        return publish_delivery(output,raw,selected,values,available,lineage,delivery.calls,normalise=normalise)
    except Exception as error:
        write(output/'failed_run.json', dict(status='FAILED_NO_APPROVAL', error_type=type(error).__name__,
                                            message=str(error)[:500], http_calls=delivery.calls))
        raise


def report(output, raw, arrays, receipt):
    """Measured data-processing evidence only; no invented scientific scoring."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rows = []
    for i, hour in enumerate(arrays['valid_hours']):
        for c, target in enumerate(f.TARGETS):
            for a, lat in enumerate(f.LATITUDE):
                for b, lon in enumerate(f.LONGITUDE):
                    rows.append(dict(origin=receipt['origin_time'], valid_time=datetime.fromtimestamp(int(hour)*3600, timezone.utc).isoformat(),
                                     target=target, latitude=lat, longitude=lon, unit=UNITS[c], value=arrays['values'][i, c, a, b],
                                     interval_start_hour=int(arrays['interval_start_hours'][i, c, a, b]), interval_end_hour=int(hour),
                                     observed_available_hour=arrays['available_hours'][i, c, a, b], source=SOURCE, model='NOT_AVAILABLE'))
    def table(name, items):
        with (output/name).open('x', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(items[0])); writer.writeheader(); writer.writerows(items)
    table('initial_state_values.csv', rows)
    metrics = []
    fig, axes = plt.subplots(4, 2, figsize=(11, 10), constrained_layout=True)
    for c, (target, ax) in enumerate(zip(f.TARGETS, axes.flat)):
        x = arrays['values'][:, c].reshape(8, 18)
        for i, h in enumerate(arrays['valid_hours']):
            metrics.append(dict(target=target, valid_hour=int(h), spatial_min=float(x[i].min()), spatial_mean=float(x[i].mean()), spatial_max=float(x[i].max()), unit=UNITS[c], cells=18))
        ax.plot(range(8), x.mean(axis=1), color='#127154', label='18-cell mean')
        ax.fill_between(range(8), x.min(axis=1), x.max(axis=1), color='#d8eadd', label='Spatial min-max')
        ax.set_title(target); ax.set_ylabel(UNITS[c]); ax.set_xlabel('Six-hour state index, oldest to newest'); ax.legend(fontsize=7); ax.grid(alpha=.2)
    axes.flat[-1].set_visible(False)
    fig.suptitle('Measured IFS initial-state candidate; no model inference or source approval\nOrigin '+receipt['origin_time'])
    fig.savefig(output/'initial_state_diagnostics.png', dpi=300); plt.close(fig)
    table('figure_values.csv', metrics)
    table('processing_metrics.csv', [dict(metric=k, value=receipt[k], unit=u, status='VERIFIED') for k, u in [('finite_values', 'state-target-cells'), ('grib_messages', 'messages'), ('downloaded_bytes', 'bytes')]])
    table('model_comparison.csv', [dict(metric=k, value='', status='NOT_AVAILABLE', reason='No paired model/source-domain experiment in this delivery phase') for k in ['MAE', 'RMSE', 'forecast_skill', 'domain_transfer_error']])
    registry_path = ROOT/'reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124/model_registry.json'
    registry = json.loads(registry_path.read_text(encoding='utf-8'))
    feature = registry['feature_contract']
    assert feature['channels'] == list(f.TARGETS) and feature['latitude'] == list(f.LATITUDE) and feature['longitude'] == list(f.LONGITUDE)
    write(output/'source_compatibility.json', dict(status='STRUCTURAL_FORMAT_MATCH_ONLY', source_approved=False,
          model_registry_sha256=sha(registry_path),
          training_feature_contract_sha256=hashlib.sha256(json.dumps(feature, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest(),
          feature_contract=feature, domain_equivalence='NOT_AVAILABLE', paired_domain_metrics=None,
          reason='IFS step-zero/prior-cycle flux is not the ERA5 source declared in the frozen training contract.'))
    table('source_contract_comparison.csv', [
        dict(axis='channels_grid_cadence', training='7 channels;18 native cells;6h', candidate='7 channels;18 native cells;6h', status='VERIFIED_FORMAT_MATCH'),
        dict(axis='instant_source', training='ERA5 class=ea,dataType=an', candidate='IFS class=od,dataType=fc,endStep=0', status='VERIFIED_DIFFERENT_SOURCE'),
        dict(axis='flux_source', training='Sum of6 complete ERA5 internal forecast hourly fluxes', candidate='IFS previous-cycle0..6h accumulated flux', status='VERIFIED_DIFFERENT_SOURCE'),
        dict(axis='domain_equivalence', training='Frozen ERA5-trained model', candidate='No matched reference experiment', status='NOT_AVAILABLE')])
    write(output/'figure_index.json', dict(file='initial_state_diagnostics.png', dpi=300, source='figure_values.csv', caption='Actual eight IFS candidate states,18 native cells. Spatial range is not forecast uncertainty. No reference observations or skill claim.'))
    write(output/'environment.json', dict(python=sys.version, platform=platform.platform(), packages={p:importlib.metadata.version(p) for p in ['numpy', 'eccodes', 'matplotlib']}, seed=None, seed_policy='Deterministic acquisition and decoding, no fitting/sampling.'))
    (output/'methods_report.md').write_text('# Initial-state delivery methods\n\nFetch exactly4 instantaneous step-zero IFS fields and3 previous-cycle0..6h accumulated fields for each of8 six-hour states. Verify exact native18-cell grid,GRIB parameter/height/units/intervals and actual local receipt. Preserve signed STR; convert only tp metres to mm. Reject missing/nonfinite data and physical QC failures; no interpolation,clipping or filling. Runtime source approval and inference are not performed. Reproduce collection with the maintained surface_initial_state CLI and a new output/raw directory; provider rolling retention means source bytes may later be unavailable. Saved GRIB/index files and the NPZ payload preserve this run.\n', encoding='utf-8')
    (output/'results_report.md').write_text(f'# Initial-state delivery results\n\nVERIFIED: {receipt["finite_values"]} values,56 GRIB messages,8 states x7 targets x18 cells. Origin: {receipt["origin_time"]}. Actual local receipt is recorded per field; it is not original publication time.\n\nNO-GO for current AI serving: source-domain validation is missing. IFS step-zero and prior-cycle fluxes are not ERA5 training inputs. Source approval=false; no inference,training,release change or new prediction skill claim. The required next experiment is a frozen,matched IFS-input/ERA5-input comparison plus prospective forecast/reference evaluation.\n', encoding='utf-8')
    sources = ['pipelines/weather/surface_initial_state.py', 'pipelines/weather/surface_runtime.py', 'pipelines/weather/forecast_engine.py', 'pipelines/weather/era5_state_dataset.py', 'tests/test_surface_initial_state.py', registry_path.relative_to(ROOT).as_posix(), 'README.md', 'configs/weather_model_release.json', 'configs/weather_contract.yaml', 'data/weather/geography/binh_dinh_geography_metadata.json']
    for name in sources:
        dest = output/'sources'/name; dest.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(ROOT/name, dest)
    write(output/'experiment_manifest.json', dict(status='VERIFIED_DELIVERY_NOT_DOMAIN_APPROVAL', recorded_at_utc=datetime.now(timezone.utc).isoformat(),
                                                source_sha256={p:sha(ROOT/p) for p in sources},
                                                files={p.relative_to(output).as_posix():sha(p) for p in output.rglob('*') if p.is_file()},
                                                raw_directory=str(raw.resolve()), raw_sha256={p.name:sha(p) for p in raw.iterdir() if p.is_file()},
                                                config=dict(origin=receipt['origin_time'], history_steps=8, timeout_seconds=25, maximum_body_bytes=4_000_000, maximum_total_bytes=128_000_000, production_approval=False),
                                                GO='COLLECT_AND_DECODE_CANDIDATE_ONLY', NO_GO='CURRENT_AI_MODEL_SERVING'))


def reconstruct(source, output):
    """Reproduce measured tables/figure from verified saved bytes; zero HTTP."""
    if output.exists():
        raise ValueError('Reconstruction needs a new output directory')
    manifest = json.loads((source/'experiment_manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        path = (source/name).resolve()
        if not path.is_relative_to(source.resolve()) or sha(path) != expected:
            raise ValueError('Saved processing evidence changed')
    receipt = json.loads((source/'delivery_receipt.json').read_text(encoding='utf-8'))
    payload = Path(receipt['payload_path'])
    if sha(payload) != receipt['payload_sha256'] or receipt['source_approved'] is not False or receipt['inference_executed'] is not False:
        raise ValueError('Not an immutable unapproved delivery candidate')
    raw = payload.parent
    for name, expected in manifest['raw_sha256'].items():
        path = (raw/name).resolve()
        if not path.is_relative_to(raw.resolve()) or sha(path) != expected:
            raise ValueError('Saved raw bytes changed')
    with np.load(payload, allow_pickle=False) as packet:
        arrays = candidate_arrays(packet['values'], packet['valid_hours'], packet['available_hours'])
        if set(packet.files) != set(arrays) or any(not np.array_equal(packet[k], arrays[k]) for k in arrays):
            raise ValueError('Saved candidate QC/interval arrays changed')
    output.mkdir(parents=True)
    for name in ('delivery_receipt.json', 'lineage.json', 'http_receipts.json'):
        shutil.copy2(source/name, output/name)
    if (source/'tests.xml').exists():
        shutil.copy2(source/'tests.xml', output/'tests.xml')
    write(output/'reconstruction.json', dict(source_directory=str(source.resolve()), source_manifest_sha256=sha(source/'experiment_manifest.json'), provider_calls=0))
    report(output, raw, arrays, receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['collect', 'render','recover'])
    parser.add_argument('--origin', default='latest')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--raw-dir', type=Path)
    parser.add_argument('--from-run', type=Path)
    parser.add_argument('--normalise-dewpoint',action='store_true',help='Preserve raw; apply Td=min(Td,T) only to a new input packet')
    args = parser.parse_args()
    if args.command == 'render':
        if not args.from_run:
            parser.error('render requires --from-run')
        receipt = reconstruct(args.from_run.resolve(), args.output.resolve())
    elif args.command=='recover':
        if not args.from_run or not args.raw_dir or args.origin=='latest':parser.error('recover requires from-run, raw-dir and exact origin')
        receipt=recover_downloaded(args.from_run.resolve(),args.raw_dir.resolve(),args.origin,args.output.resolve(),normalise=args.normalise_dewpoint)
    else:
        raw = args.raw_dir or ROOT/'.runtime/weather_ai_initial_state'/args.output.name
        receipt = collect(args.output.resolve(), args.origin, raw.resolve(),normalise=args.normalise_dewpoint)
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()

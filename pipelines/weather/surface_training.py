"""Manual local Surface candidate jobs, data coverage and measured comparisons.

The admin API only reads receipts/enqueues jobs. A local worker runs candidates
in a subprocess; it never changes serving weights, approvals or release locks.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import threading
import time
import uuid
from datetime import date, datetime, timezone
from functools import lru_cache

import numpy as np
from pipelines.weather import surface_operations as ops

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
LAKE = ROOT / 'data/weather/learning/era5_surface18'
STATE = ROOT / '.runtime/weather_surface_training'
MODEL = ROOT / 'reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124'
POLICY = ROOT / 'configs/weather_surface_training.json'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''): h.update(block)
    return h.hexdigest()


def stamp(): return datetime.now(timezone.utc).isoformat()
def day(hour): return datetime.fromtimestamp(int(hour) * 3600, timezone.utc).date().isoformat()


def split_origins(hours):
    """Exact L8/H60 windows. Gaps never become synthetic training support."""
    hours = sorted(set(map(int, hours)))
    available = set(hours)
    mature = [h for h in hours if all(h + 6 * i in available for i in range(-7, 61))]
    a, b = int(len(mature) * .6), int(len(mature) * .8)
    train, val, test = mature[:a], mature[a:b], mature[b:]
    if val: train = [h for h in train if h + 360 < val[0] + 6]
    if test: val = [h for h in val if h + 360 < test[0] + 6]
    return dict(train=train, validation=val, test=test), len(mature)


def records():
    result = []
    for p in sorted((LAKE / 'states').glob('*/*/receipt.json')):
        try: value = ops.read(p)
        except (ValueError, OSError): value = {}
        result.append((p, value))
    return result


def _range(start_day=None, end_day=None):
    if (start_day is None) != (end_day is None):
        raise ValueError('Hãy chọn đủ ngày bắt đầu và ngày kết thúc.')
    if start_day is None: return None, None
    for value in [start_day, end_day]:
        if not isinstance(value, str): raise ValueError('Ngày phải có dạng YYYY-MM-DD.')
        try: parsed = date.fromisoformat(value)
        except ValueError as error: raise ValueError('Ngày phải có dạng YYYY-MM-DD.') from error
        if parsed.isoformat() != value: raise ValueError('Ngày phải có dạng YYYY-MM-DD.')
    if start_day > end_day: raise ValueError('Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.')
    return start_day, end_day


def _inventory(start_day=None, end_day=None):
    start_day, end_day = _range(start_day, end_day)
    selected = {}; invalid = 0; editions = {}; latest = None
    for p, r in records():
        receipt_day = p.parent.parent.name
        if start_day and not start_day <= receipt_day <= end_day: continue
        if (r.get('schema') != 'surface_learning_states_v1' or not (p.parent/'states.npz').is_file()
                or r.get('shape') != [4, 7, 6, 3] or r.get('day') != receipt_day
                or r.get('expver') not in {'0001', '0005'}):
            invalid += 1; continue
        editions[r['expver']] = editions.get(r['expver'], 0) + 1
        if r.get('retrieved_at'): latest = max(latest or r['retrieved_at'], r['retrieved_at'])
        previous = selected.get(receipt_day)
        if previous is None or r['expver'] == '0001': selected[receipt_day] = (p, r)
    return selected, invalid, editions, latest


def _span(hours):
    return dict(count=len(hours), first_day=day(min(hours)) if hours else None,
                last_day=day(max(hours)) if hours else None)


@lru_cache(maxsize=1)
def minimum_contiguous_days():
    return next(d for d in range(17, 367) if all(split_origins(range(0, d*24, 6))[0].values()))


def selection_bindings():
    """Small lineage files and the exact baseline; large arrays are sealed by prepare."""
    paths = [POLICY, MODEL/'model_registry.json', MODEL/'selection_lock.json',
             BASE/'manifest.json', BASE/'normalization.json',
             ROOT/'pipelines/weather/surface_training.py', ROOT/'training/weather_ai_surface/model.py',
             ROOT/'training/weather_ai_phase3/model.py', ROOT/'configs/weather_model_release.json']
    registry = MODEL/'model_registry.json'
    if registry.is_file():
        members = ops.read(registry).get('models', [])
        member = next((r for r in members if r.get('trial_id') == 'L8_neighbor' and r.get('seed') == 20261124), None)
        if member: paths.append(MODEL/member['weights'])
    return {p.relative_to(ROOT).as_posix(): sha(p) if p.is_file() else None for p in paths}


def training_plan(start_day=None, end_day=None):
    """Read-only preview. Its identity seals dates, roles, receipts and policy.

    A different date window is a different evaluation cohort, never a better
    score on the same test. Training and both measured models use exact IDs.
    """
    selected, invalid, _, _ = _inventory(start_day, end_day)
    days = sorted(selected)
    start_day = start_day or (days[0] if days else None)
    end_day = end_day or (days[-1] if days else None)
    hours = sorted(h for d in days for h in ops.day_hours(d))
    roles, mature = split_origins(hours)
    reasons = []
    if not days: reasons.append('Khoảng ngày đã chọn chưa có ngày dữ liệu tải hoàn tất.')
    elif not mature:
        reasons.append('Chưa có mẫu đủ 8 mốc lịch sử và 60 mốc tương lai. Một mẫu cần 17 ngày liên tục.')
    elif not all(roles.values()):
        reasons.append('Đã có mẫu đủ nhãn nhưng chưa tách được ba tập không chồng nhãn 15 ngày.')
    if invalid: reasons.append(f'Có {invalid} biên nhận chưa hoàn chỉnh trong khoảng đã chọn; cần kiểm tra dữ liệu.')
    if not (BASE/'valid_hour.npy').is_file(): reasons.append('Chưa truy cập được bộ lịch sử để lấy phần train đã chấp nhận.')
    cfg = ops.read(POLICY)
    if cfg.get('automatic_promotion') is not False: raise ValueError('Automatic promotion forbidden')
    receipts = [dict(day=d, edition=r['expver'], receipt_sha256=sha(p),
                     states_sha256=r.get('states_sha256')) for d, (p, r) in sorted(selected.items())]
    bindings = selection_bindings()
    if any(value is None for value in bindings.values()):
        reasons.append('Chưa truy cập đủ model gốc hoặc hồ sơ cấu hình để khóa lượt huấn luyện.')
    identity = dict(schema='surface_training_selection_v1', start_day=start_day, end_day=end_day,
                    roles=roles, receipts=receipts, bindings=bindings)
    selection_id = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    minimum_days = minimum_contiguous_days()
    return dict(selection_id=selection_id, start_day=start_day, end_day=end_day,
        days=len(days), states=len(hours), values=len(hours)*126, mature_origins=mature,
        missing_days_between=((date.fromisoformat(end_day)-date.fromisoformat(start_day)).days+1-len(days)) if start_day else 0,
        splits={k:_span(v) for k,v in roles.items()}, ready=not reasons, reasons=reasons,
        minimum_contiguous_days=minimum_days, replay_limit=cfg['replay_origins'],
        training_parameters=dict(epochs=cfg.get('epochs', 3), threads=cfg.get('threads', 2),
                                 timeout_seconds=cfg.get('timeout_seconds', 7200), device='cpu'),
        evaluation=dict(cohort_id=selection_id, frozen_on_submit=True, purge_hours=360,
            selection_metric='validation_scaled_mae', comparison_metric='test_scaled_mae',
            baseline='frozen_single_L8_neighbor_seed20261124_not_serving_ensemble',
            scope='development_chronological; repeated runs expose test; no final held-out claim',
            different_window_is_different_cohort=True), _identity=identity)


def preview(start_day=None, end_day=None):
    value = training_plan(start_day, end_day)
    value.pop('_identity')
    return value


def public_job(job):
    value = dict(job)
    if value.get('selection'): value['selection'] = {k:v for k,v in value['selection'].items() if k != '_identity'}
    return value


def release_policy():
    return dict(automatic_training=False, automatic_promotion=False, approval='manual',
        baseline='Một trọng số TCN gốc; chưa phải toàn bộ model đang phục vụ',
        criteria=[
            dict(id='paired', label='Ứng viên và bản đối chứng được đo trên cùng dữ liệu cố định'),
            dict(id='mae', label='MAE chuẩn hóa thấp hơn; MAE và RMSE từng biến không tăng'),
            dict(id='serving', label='So sánh đủ với cả ba trọng số của model đang phục vụ'),
            dict(id='prospective', label='Kiểm chứng dự báo IFS mới, mưa và độ hiệu chuẩn'),
            dict(id='release', label='Có gói phát hành, chạy thử và bản quay lui; quản trị viên duyệt áp dụng')],
        replacement='Chỉ đổi cho các lượt dự báo mới sau khi đủ cổng và được duyệt; không ghi lại dự báo đã lưu.',
        current_capability='local_candidate_only')


def comparison_assessment(results, cohort_id=None):
    """Software comparison gates, not a claim of significant forecasting skill."""
    a, b = results['baseline'], results['candidate']
    paired = a['n_per_target'] == b['n_per_target'] and a['n_per_target'] > 0
    finite = all(np.isfinite(x).all() for row in [a,b] for x in [row['mae'],row['rmse'],row['bias'],row['scaled_mae']])
    better = bool(finite and b['scaled_mae'] < a['scaled_mae'])
    no_regression = bool(finite and all(np.all(np.asarray(b[k]) <= np.asarray(a[k])) for k in ['mae','rmse']))
    targets = ['2t','2d','10u','10v','tp','ssr','str']
    metrics = [dict(target=target, unit=['K','K','m/s','m/s','mm/6h','MJ/m²/6h','MJ/m²/6h'][i],
                    **{k:dict(baseline=float(a[k][i])/(1e6 if i>=5 else 1),
                              candidate=float(b[k][i])/(1e6 if i>=5 else 1)) for k in ['mae','rmse','bias']})
               for i,target in enumerate(targets)]
    return dict(cohort_id=cohort_id, comparison_status='BETTER' if paired and better and no_regression else 'NOT_BETTER',
        baseline_scaled_mae=a['scaled_mae'], candidate_scaled_mae=b['scaled_mae'],
        relative_mae_change=(b['scaled_mae']/a['scaled_mae']-1) if a['scaled_mae']>0 else None,
        checks=[dict(id='paired', label='Cùng bộ dữ liệu so sánh, đủ giá trị hữu hạn',status='PASS' if paired and finite else 'FAIL'),
                dict(id='mae', label='MAE chuẩn hóa của ứng viên thấp hơn',status='PASS' if better else 'FAIL'),
                dict(id='guardrails',label='MAE và RMSE cả bảy biến không tăng',status='PASS' if no_regression else 'FAIL'),
                dict(id='serving',label='So với cả ba trọng số đang phục vụ',status='NOT_EVALUATED'),
                dict(id='prospective',label='Dự báo IFS mới, sự kiện mưa và hiệu chuẩn',status='NOT_EVALUATED'),
                dict(id='release',label='Gói phát hành, chạy thử, bản quay lui và phê duyệt',status='NOT_EVALUATED')],
        metrics=metrics, promotion_allowed=False,
        promotion_reason='Lượt này tạo một ứng viên nghiên cứu. Điểm tốt hơn một trọng số gốc chưa đủ thay model ba trọng số đang phục vụ.')


def coverage():
    """Receipt-level inventory; full tensor/checksum QC runs before training."""
    base = dict(first_day=None, last_day=None, states=0)
    historical_hours = set()
    if (BASE / 'valid_hour.npy').exists():
        axis = np.load(BASE / 'valid_hour.npy', mmap_mode='r', allow_pickle=False)
        base = dict(first_day=day(axis[0]), last_day=day(axis[-1]), states=len(axis))
        historical_hours = set(map(int, axis))
        del axis
    selected, invalid, editions, latest_download = _inventory()
    days = set(selected); hours = {h for d in days for h in ops.day_hours(d)}
    roles, mature = split_origins(hours)
    gaps = ((datetime.fromisoformat(max(days)) - datetime.fromisoformat(min(days))).days + 1 - len(days)) if days else 0
    state = ops.read(ops.STATE / 'era5_status.json') if (ops.STATE / 'era5_status.json').exists() else {}
    start = ops.read(LAKE / 'collection_start.json') if (LAKE / 'collection_start.json').exists() else {}
    watcher = ops.read(ops.STATE / 'era5_watcher.json') if (ops.STATE / 'era5_watcher.json').exists() else {}
    worker = ops.read(STATE / 'worker.json') if (STATE / 'worker.json').exists() else {}
    heartbeat = worker.get('heartbeat_at')
    worker_online = bool(heartbeat and 0 <= (datetime.now(timezone.utc) - datetime.fromisoformat(heartbeat)).total_seconds() <= 90)
    jobs = [ops.read(p) for p in sorted((STATE / 'jobs').glob('*.json'), reverse=True)[:10]]
    reasons = []
    if not all(roles.values()): reasons.append('Chưa đủ chuỗi ERA5 mới liên tục để chia train/validation/test sau purge nhãn 360 giờ.')
    if not base['states']: reasons.append('Chưa truy cập được bộ ERA5 lịch sử để lấy train replay.')
    if invalid: reasons.append('Có receipt chưa hoàn chỉnh; cần kiểm tra lại dữ liệu.')
    return dict(at_utc=stamp(), historical=base,
        inventory=dict(total_states=len(historical_hours | hours), overlap_states=len(historical_hours & hours)),
        daily=dict(first_day=min(days) if days else None, last_day=max(days) if days else None,
            complete_days=len(days), missing_days_between=gaps, editions=editions, last_download_at=latest_download,
            collection_start_day=start.get('first_new_day'), latest_advertised_day=state.get('result', {}).get('latest_advertised_day'),
            job_status=state.get('status', 'NEVER_RUN'), work_state=state.get('work_state'),
            pending_since=state.get('pending_since'), last_checked_at=state.get('finished_at'),
            watcher_heartbeat_at=watcher.get('heartbeat_at')),
        training=dict(ready=not reasons, reasons=reasons, mature_origins=mature,
            split_counts={k: len(v) for k, v in roles.items()}, worker_online=worker_online,
            worker_heartbeat_at=heartbeat, automatic_promotion=False,
            evaluation_scope='Local single-member candidate vs frozen member on new ERA5; not live IFS skill'),
        jobs=[public_job(j) for j in jobs], plan=preview(), release_policy=release_policy())


def enqueue(mode, actor='admin', *, start_day=None, end_day=None, selection_id=None):
    if not isinstance(mode, str) or mode not in {'fine_tune', 'retrain'}: raise ValueError('Unsupported training mode')
    with ops.lease(STATE / 'submission'):
        status = coverage()
        selection = None
        if start_day is not None or end_day is not None or selection_id is not None:
            if not selection_id: raise ValueError('Hãy kiểm tra bộ dữ liệu trước khi xác nhận huấn luyện.')
            selection = training_plan(start_day, end_day)
            if selection_id != selection['selection_id']: raise ValueError('Dữ liệu hoặc cấu hình đã đổi. Hãy đọc lại bản xem trước và xác nhận lại.')
            if not selection['ready']: raise ValueError(' '.join(selection['reasons']))
        else:
            if not status['training']['ready']: raise ValueError(' '.join(status['training']['reasons']))
            # Legacy callers still get a sealed selection of all completed days.
            selection = training_plan()
            if not selection['ready']: raise ValueError(' '.join(selection['reasons']))
        if not status['training']['worker_online']: raise ValueError('Worker local chưa chạy. Mở task KhoaLuan-Surface-Training trên máy local.')
        pending = [ops.read(p) for p in (STATE/'jobs').glob('*.json')]
        if any(j['status'] in {'QUEUED', 'RUNNING'} for j in status['jobs'] + pending): raise ValueError('Đã có tác vụ huấn luyện đang chờ hoặc đang chạy.')
        key = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '_' + uuid.uuid4().hex[:8]
        record = dict(job_id=key, mode=mode, actor=str(actor)[:120], status='QUEUED', created_at=stamp(), phase='Đang chờ worker local')
        if selection: record['selection'] = selection
        ops.save(STATE / 'jobs' / (key + '.json'), record)
        return public_job(record)


def prepare(folder, selection=None):
    """Seal actual bytes and copy new tensors; no historical validation/test replay."""
    import pandas as pd
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=False)
    candidates = records() if selection is None else list(_inventory(selection['start_day'], selection['end_day'])[0].values())
    if selection:
        current = training_plan(selection['start_day'], selection['end_day'])
        if current['selection_id'] != selection['selection_id']: raise ValueError('SELECTED_DATA_CHANGED_BEFORE_TRAINING')
    selected = {}
    for p, _ in candidates:
        r = ops.verify_state(p.parent)
        if r['day'] not in selected or r['expver'] == '0001': selected[r['day']] = (p, r)
    chunks = []; hours = []; bindings = {}
    for p, r in sorted(selected.values(), key=lambda row: row[1]['day']):
        with np.load(p.parent / 'states.npz', allow_pickle=False) as z:
            chunks.extend(z['values']); hours.extend(z['valid_hours'])
        bindings[p.relative_to(ROOT).as_posix()] = sha(p)
        bindings[(p.parent / 'states.npz').relative_to(ROOT).as_posix()] = r['states_sha256']
    if selection:
        current = training_plan(selection['start_day'], selection['end_day'])
        if current['selection_id'] != selection['selection_id']: raise ValueError('SELECTED_DATA_CHANGED_DURING_SNAPSHOT')
        sealed = {row['day']: row for row in selection['_identity']['receipts']}
        for selected_day, (p, r) in selected.items():
            expected = sealed[selected_day]
            if sha(p) != expected['receipt_sha256'] or r['states_sha256'] != expected['states_sha256']:
                raise ValueError('SELECTED_DATA_CHANGED_DURING_SNAPSHOT')
    roles, _ = split_origins(hours)
    if selection and roles != selection['_identity']['roles']: raise ValueError('SELECTED_SPLITS_CHANGED')
    if not all(roles.values()): raise ValueError('NEW_CHRONOLOGICAL_SPLITS_NOT_READY')
    values = np.asarray(chunks, dtype=np.float32); hours = np.asarray(hours, dtype=np.int64)
    np.savez_compressed(folder / 'new_states.npz', values=values, hours=hours)
    table = pd.read_parquet(BASE / 'windows.parquet')
    old = table[(table.L == 28) & (table.H == 60) & (table.split == 'train')]
    cfg = ops.read(POLICY)
    if cfg.get('automatic_promotion') is not False: raise ValueError('Automatic promotion forbidden')
    # Fixed ordered replay selection; never draw from old validation/test.
    replay = old.origin_index.to_numpy(dtype=np.int64)
    replay = replay[np.linspace(0, len(replay) - 1, min(cfg['replay_origins'], len(replay)), dtype=int)]
    if max(old.target_end_hour) >= min(hours): raise ValueError('Historical/new label roles overlap')
    for name in ['valid_hour.npy', 'states.npy', 'qc.npy', 'windows.parquet', 'normalization.json', 'manifest.json']:
        bindings[(BASE / name).relative_to(ROOT).as_posix()] = sha(BASE / name)
    for name in ['model_registry.json', 'selection_lock.json']: bindings[(MODEL / name).relative_to(ROOT).as_posix()] = sha(MODEL / name)
    members = [r for r in ops.read(MODEL / 'model_registry.json')['models'] if r['trial_id'] == 'L8_neighbor']
    member = next(r for r in members if r['seed'] == 20261124)
    weight = MODEL / member['weights']
    if sha(weight) != member['weights_sha256']: raise ValueError('BASELINE_WEIGHTS_CHANGED')
    bindings[weight.relative_to(ROOT).as_posix()] = member['weights_sha256']
    for name in ['pipelines/weather/surface_training.py', 'training/weather_ai_surface/model.py',
                 'training/weather_ai_phase3/model.py', 'configs/weather_surface_training.json',
                 'configs/weather_model_release.json', 'configs/weather_contract.yaml',
                 'data/weather/geography/binh_dinh_geography_metadata.json']:
        bindings[name] = sha(ROOT / name)
    import shutil
    for name in bindings:
        if name.endswith('.py') or name.startswith('configs/'):
            target=folder/'sources'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,target)
    snapshot = dict(schema='surface_local_candidate_input_v1', created_at=stamp(), roles=roles,
        selection=selection, evaluation_cohort_id=selection['selection_id'] if selection else None,
        replay_indices=replay.tolist(), member=member, config=cfg, bindings=bindings,
        new_states_sha256=sha(folder / 'new_states.npz'), new_data_editions={r['day']: r['expver'] for _, r in selected.values()},
        old_validation_test_used_for_training=False, test_scope='development_chronological; repeated runs expose test; no final held-out claim')
    ops.save(folder / 'snapshot.json', snapshot)
    return snapshot


def fit_models(model, baseline, train_batches, score, *, epochs, learning_rate, folder, progress=lambda **kw: None):
    """Validation selects epoch; test is only evaluated after that selection."""
    import torch
    from training.weather_ai_phase3.model import save_weights, load_weights
    optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)
    history = []
    baseline.eval()
    with torch.inference_mode(): baseline_metrics = score(baseline, 'test')
    best = float('inf'); best_epoch = None
    for epoch in range(1, epochs + 1):
        model.train(); total = 0.; count = 0
        for x, past, future, target in train_batches():
            optimizer.zero_grad(set_to_none=True)
            prediction = model(x, past, future)
            scale = model.scale[None, None, :, None, None]
            loss = torch.nn.functional.smooth_l1_loss(prediction / scale, target / scale)
            if not torch.isfinite(loss): raise ValueError('NONFINITE_TRAINING_LOSS')
            loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); optimizer.step()
            total += float(loss.detach()) * len(x); count += len(x)
        if not count: raise ValueError('EMPTY_TRAINING_COHORT')
        model.eval()
        with torch.inference_mode(): validation = score(model, 'validation')['scaled_mae']
        if validation < best:
            best = validation; best_epoch = epoch; save_weights(model, Path(folder) / 'weights.npz')
        row = dict(epoch=epoch, train_loss=total / count, validation_scaled_mae=validation)
        history.append(row); progress(**row)
    load_weights(model, Path(folder) / 'weights.npz'); model.eval()
    with torch.inference_mode(): candidate_metrics = score(model, 'test')
    return dict(best_epoch=best_epoch, history=history, baseline=baseline_metrics, candidate=candidate_metrics)


def train(job_id):
    """Local CPU candidate, explicitly requested; preserves all serving files."""
    if not job_id or any(c not in '0123456789TZ_' + 'abcdef' for c in job_id): raise ValueError('Invalid job id')
    job_path = STATE / 'jobs' / (job_id + '.json'); job = ops.read(job_path)
    if job['status'] != 'RUNNING': raise ValueError('Worker claim required')
    import torch
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt
    from training.weather_ai_surface.model import SurfaceTCN
    from training.weather_ai_phase3.model import contexts, load_weights
    folder = STATE / 'runs' / job_id
    snapshot = prepare(folder, job.get('selection')); cfg = snapshot['config']
    torch.set_num_threads(cfg['threads']); torch.manual_seed(cfg['seed']); torch.use_deterministic_algorithms(True)
    norm = ops.read(BASE / 'normalization.json')['L28_H60']; architecture = snapshot['member']['architecture']
    baseline = SurfaceTCN(architecture, norm['mean'], norm['scale'])
    load_weights(baseline, MODEL / snapshot['member']['weights'], snapshot['member']['weights_sha256'])
    model = SurfaceTCN(architecture, norm['mean'], norm['scale'])
    if job['mode'] == 'fine_tune': model.load_state_dict(baseline.state_dict())
    old_states = np.load(BASE / 'states.npy', mmap_mode='r', allow_pickle=False)
    old_qc = np.load(BASE / 'qc.npy', mmap_mode='r', allow_pickle=False)
    old_hours = np.load(BASE / 'valid_hour.npy', mmap_mode='r', allow_pickle=False)
    with np.load(folder / 'new_states.npz', allow_pickle=False) as z: new_states=z['values']; new_hours=z['hours']
    lookup = {int(h): i for i, h in enumerate(new_hours)}

    def batch(origins, old=False):
        axis = old_hours if old else new_hours; values = old_states if old else new_states
        ids = np.array(origins, dtype=int) if old else np.array([lookup[int(h)] for h in origins])
        xi = ids[:, None] - np.arange(7, -1, -1)[None]; yi = ids[:, None] + np.arange(1, 61)[None]
        if xi.min() < 0 or yi.max() >= len(axis): raise ValueError('WINDOW_BOUNDS')
        if not np.array_equal(axis[xi], axis[ids, None] - np.arange(7, -1, -1)[None] * 6) or not np.array_equal(axis[yi], axis[ids, None] + np.arange(1, 61)[None] * 6): raise ValueError('WINDOW_GAP')
        if old and (np.any(old_qc[xi]) or np.any(old_qc[yi])): raise ValueError('REPLAY_QC')
        x=np.array(values[xi], dtype=np.float32); y=np.array(values[yi], dtype=np.float32)
        if not np.isfinite(x).all() or not np.isfinite(y).all(): raise ValueError('NONFINITE_BATCH')
        past, future = contexts(axis[ids], 8)
        return [torch.as_tensor(v, dtype=torch.float32) for v in (x, past, future, y)]

    size=cfg['batch_size']
    def train_batches():
        for origins, old in [(snapshot['replay_indices'], True), (snapshot['roles']['train'], False)]:
            for i in range(0, len(origins), size): yield batch(origins[i:i + size], old)

    def score(network, role):
        total=np.zeros(7); squared=np.zeros(7); bias=np.zeros(7); count=0
        origins=snapshot['roles'][role]
        raw_path=folder/(role+'_baseline_predictions.npz' if network is baseline else role+'_candidate_predictions.npz')
        predictions=[]; references=[]
        for i in range(0, len(origins), size):
            x, past, future, y=batch(origins[i:i+size]); prediction=network(x,past,future).numpy(); target=y.numpy()
            error=prediction-target
            total+=np.abs(error).sum(axis=(0,1,3,4)); squared+=(error**2).sum(axis=(0,1,3,4)); bias+=error.sum(axis=(0,1,3,4)); count+=len(x)*60*18
            if role=='test': predictions.append(prediction); references.append(target)
        if not count: raise ValueError('EMPTY_EVALUATION_COHORT')
        if role=='test': np.savez_compressed(raw_path, prediction=np.concatenate(predictions), reference=np.concatenate(references), origin_hours=np.array(origins))
        mae=total/count
        return dict(n_per_target=count, mae=mae.tolist(), rmse=np.sqrt(squared/count).tolist(), bias=(bias/count).tolist(), scaled_mae=float(np.mean(mae/np.array(norm['scale']))))

    def progress(**row):
        current=ops.read(job_path); current.update(phase='Đang huấn luyện', progress=row); ops.save(job_path,current)
    results=fit_models(model, baseline, train_batches, score, epochs=cfg['epochs'], learning_rate=cfg['learning_rate'], folder=folder, progress=progress)
    for name, digest in snapshot['bindings'].items():
        if sha(ROOT / name)!=digest: raise ValueError('INPUT_OR_CODE_CHANGED_DURING_TRAINING')
    table=[]
    for index, target in enumerate(['2t','2d','10u','10v','tp','ssr','str']):
        for metric in ['mae','rmse','bias']:
            a=results['baseline'][metric][index]; b=results['candidate'][metric][index]
            table.append(dict(target=target, metric=metric, baseline=a, candidate=b, delta=b-a, n=results['candidate']['n_per_target'], unit=['K','K','m/s','m/s','mm/6h','J/m2/6h','J/m2/6h'][index], direction='zero' if metric=='bias' else 'lower'))
    with (folder/'metrics.csv').open('x',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(table[0])); writer.writeheader(); writer.writerows(table)
    results['assessment'] = comparison_assessment(results, snapshot.get('evaluation_cohort_id'))
    results['evaluation_cohort_id'] = snapshot.get('evaluation_cohort_id')
    results.update(status='RESEARCH_CANDIDATE_ONLY', mode=job['mode'], seed=cfg['seed'], baseline_identity='frozen_single_L8_neighbor_seed20261124_not_serving_ensemble',
        automatic_promotion=False, new_era5_only_evaluation=True, scope=snapshot['test_scope'], environment=dict(python=sys.version, torch=torch.__version__, platform=platform.platform(), device='cpu'), finished_at=stamp())
    ops.save(folder/'results.json',results)
    figure, axes=plt.subplots(1,2,figsize=(10,4),layout='constrained')
    axes[0].plot([r['epoch'] for r in results['history']],[r['train_loss'] for r in results['history']],label='Train scaled Huber')
    axes[0].plot([r['epoch'] for r in results['history']],[r['validation_scaled_mae'] for r in results['history']],label='Validation scaled MAE');axes[0].set_xlabel('Epoch');axes[0].legend()
    axes[1].bar(['Frozen member','Local candidate'],[results['baseline']['scaled_mae'],results['candidate']['scaled_mae']],color=['#718178','#117052']);axes[1].set_ylabel('Test scaled MAE (lower is better)')
    figure.savefig(folder/'comparison.png',dpi=180);plt.close(figure)
    (folder/'METHODS.md').write_text('# Methods and figure caption\n\nManual CPU pilot, L8 neighbor architecture, fixed seed and hyperparameters in snapshot.json. New ERA5 only: ordered 60/20/20 roles with label-end purge360h. Old train-only replay, fixed normalization; no old validation/test in fitting. Adam and scaled Huber, gradient clipping1. Validation scaled MAE selects the epoch; test is used only after selection. The baseline is one frozen seed, not the serving ensemble. Preliminary ERA5T editions are recorded. Repeated tests are development-exposed. No automatic promotion.\n\nFigure comparison.png: left, actual train Huber and validation MAE by epoch (different losses); right, selected candidate and frozen-member scaled MAE on identical test origins. Raw predictions and per-target physical-unit metrics are saved. This experiment does not measure IFS source transfer or field irrigation outcomes.\n',encoding='utf-8')
    (folder/'RESULTS.md').write_text('# Local Weather candidate\n\nEXPERIMENTAL: new ERA5 chronological development comparison against a frozen single member. See snapshot.json for train/validation/test origins, purge and byte identities; metrics.csv and *_predictions.npz for actual test results. Validation selects epoch; repeated test reuse is development exposure. No ensemble, IFS operational skill or agronomic effectiveness claim. Serving release unchanged.\n',encoding='utf-8')
    ops.save(folder/'evidence_manifest.json',{p.relative_to(folder).as_posix():sha(p) for p in folder.rglob('*') if p.is_file()})
    return dict(output=folder.relative_to(ROOT).as_posix(),best_epoch=results['best_epoch'],baseline_scaled_mae=results['baseline']['scaled_mae'],candidate_scaled_mae=results['candidate']['scaled_mae'],scope=results['scope'],assessment=results['assessment'],evaluation_cohort_id=results['evaluation_cohort_id'],automatic_promotion=False)


def work_once():
    for path in sorted((STATE/'jobs').glob('*.json')):
        job=ops.read(path)
        if job['status']!='QUEUED': continue
        job.update(status='RUNNING',started_at=stamp(),phase='Kiểm tra và chụp dữ liệu'); ops.save(path,job)
        try:
            cfg=ops.read(POLICY)
            with (STATE/(job['job_id']+'.log')).open('x',encoding='utf-8') as log:
                completed=subprocess.run([sys.executable,'-X','utf8','-m','pipelines.weather.surface_training','train','--job-id',job['job_id']],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,timeout=cfg['timeout_seconds'],check=False,**({'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}))
            if completed.returncode:
                log_text=(STATE/(job['job_id']+'.log')).read_text(encoding='utf-8',errors='replace')[-8000:]
                known=['SELECTED_DATA_CHANGED_BEFORE_TRAINING','SELECTED_DATA_CHANGED_DURING_SNAPSHOT',
                       'SELECTED_SPLITS_CHANGED','NEW_CHRONOLOGICAL_SPLITS_NOT_READY',
                       'INPUT_OR_CODE_CHANGED_DURING_TRAINING','BASELINE_WEIGHTS_CHANGED']
                raise RuntimeError(next((code for code in known if code in log_text),'TRAINING_PROCESS_FAILED'))
            result=ops.read(STATE/'runs'/job['job_id']/'results.json')
            job=ops.read(path)
            job.update(status='COMPLETED',phase='Đã lưu ứng viên và kết quả so sánh',result=dict(best_epoch=result['best_epoch'],baseline_scaled_mae=result['baseline']['scaled_mae'],candidate_scaled_mae=result['candidate']['scaled_mae'],assessment=result.get('assessment'),evaluation_cohort_id=result.get('evaluation_cohort_id'),automatic_promotion=False))
        except subprocess.TimeoutExpired:
            job.update(status='FAILED',phase='Tác vụ dừng',error='TRAINING_TIMEOUT')
        except Exception as error:
            job.update(status='FAILED',phase='Tác vụ dừng',error=str(error) if isinstance(error, RuntimeError) else 'TRAINING_FAILED')
        job['finished_at']=stamp();ops.save(path,job); return job
    return None


def worker():
    with ops.lease(STATE/'worker_lock'):
        # A previous worker terminated without finishing. Never auto-resubmit.
        for p in (STATE/'jobs').glob('*.json'):
            job=ops.read(p)
            if job['status']=='RUNNING': job.update(status='FAILED',error='WORKER_INTERRUPTED',finished_at=stamp());ops.save(p,job)
        stop=threading.Event()
        def heartbeat():
            while not stop.is_set():
                ops.save(STATE/'worker.json',dict(heartbeat_at=stamp(),pid=os.getpid(),status='WATCHING'))
                stop.wait(5)
        thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
        try:
            while True: work_once();time.sleep(5)
        finally: stop.set();thread.join(timeout=6)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['status','worker','train']);parser.add_argument('--job-id')
    args=parser.parse_args()
    if args.command=='worker': worker()
    else: print(json.dumps(coverage() if args.command=='status' else train(args.job_id),ensure_ascii=False,allow_nan=False))


if __name__=='__main__': main()

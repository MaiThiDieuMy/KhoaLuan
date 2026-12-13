"""One controlled rain-loss experiment; local packaging, Kaggle-only science.

Frozen Surface/Phase3 modules are reused without modification. No providers,
credentials, test targets, new architecture search or production promotion.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time
import traceback
import zipfile
import hashlib
import io
import stat
from pathlib import PurePosixPath

import numpy as np
import pandas as pd
import torch
from torch.nn import functional as F

from training.weather_ai_phase3 import model as old
from training.weather_ai_surface import experiment as base
from training.weather_ai_surface import evaluation as metrics
from training.weather_ai_surface.model import SurfaceTCN, feature_contract

VERSION = 'rain_tail_sensitivity_v1'
SOURCES = ('training/weather_ai_phase3/model.py', 'training/weather_ai_surface/__init__.py',
           'training/weather_ai_surface/model.py', 'training/weather_ai_surface/experiment.py',
           'training/weather_ai_surface/evaluation.py', 'training/weather_ai_surface/rain_sensitivity.py')
read, write, sha = base.read, base.write, base.sha


def safe(root, name):
    root = Path(root).resolve(); path = (root / name).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError('Path outside artifact: ' + name)
    return path


def files(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(Path(root).rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


def verify(root):
    root = Path(root); seal = read(root / 'rain_sensitivity_input.json')
    for name, digest in seal['files'].items():
        if sha(safe(root, name)) != digest:
            raise ValueError('Input changed: ' + name)
    cfg = read(root / 'config.json')
    if cfg['version'] != VERSION or cfg['architecture']['L'] != 8 or cfg['feature_contract'] != feature_contract():
        raise ValueError('Different experiment contract')
    # The imported executable must be the sealed executable, not a stale repo copy.
    for module in (sys.modules[__name__], base, old, metrics, sys.modules[SurfaceTCN.__module__]):
        path = Path(module.__file__).resolve()
        if not path.is_relative_to(root.resolve()) or sha(path) != seal['files'][path.relative_to(root.resolve()).as_posix()]:
            raise ValueError('Run from the sealed bundle, not another source tree: ' + str(path))
    return cfg


def channel_losses(prediction, reference, scale):
    """Same Huber quadratic region; only rain's abs(z)>1 tail changes."""
    if prediction.shape != reference.shape or prediction.ndim != 5 or prediction.shape[2] != 7:
        raise ValueError('Expected matching [origin,lead,7,lat,lon]')
    if scale.shape != (7,) or not torch.isfinite(scale).all() or (scale <= 0).any():
        raise ValueError('Positive finite train-only scales required')
    z = (prediction - reference) / scale[None, None, :, None, None]
    huber = F.huber_loss(z, torch.zeros_like(z), reduction='none', delta=1.)
    per_channel = huber.mean((0, 1, 3, 4))
    return torch.stack([(.5 * z[:, :, c].square()).mean() if c == 4 else per_channel[c] for c in range(7)])


def prepare(output, protocol='configs/development_rain_sensitivity_v1.json'):
    """Read/copy audited inputs only; no model inference or fit on local weather."""
    out = Path(output).resolve()
    if out.exists() or out.with_suffix('.zip').exists():
        raise FileExistsError('Use a new output; previous artifacts are immutable')
    plan = read(protocol); dataset = Path(plan['dataset']); baseline = Path(plan['baseline_artifact'])
    registry = read(baseline / 'model_registry.json'); recipe = read(plan['training_recipe_source'])
    original = read(baseline / 'experiment_manifest.json'); data_seal = read(dataset / 'manifest.json')
    historical_input = read(baseline / 'sources/input_manifest.json')
    if sha(baseline / 'sources/input_manifest.json') != read(baseline / 'preflight.json')['input_sha256']:
        raise ValueError('Historical input receipt changed')
    if sha(plan['training_recipe_source']) != read(baseline / 'preflight.json')['config_sha256']:
        raise ValueError('Historical training recipe changed')
    for name in ('model_registry.json', 'selection_lock.json', 'preflight.json'):
        if sha(baseline / name) != original['files'][name]:
            raise ValueError('Original baseline receipt changed: ' + name)
    for name in ('states.npy', 'qc.npy', 'valid_hour.npy', 'windows.parquet', 'normalization.json', 'schema.json'):
        if (sha(dataset / name) != data_seal['files'][name]['sha256']
                or sha(dataset / name) != historical_input['files']['canonical/' + name]):
            raise ValueError('Original canonical input changed: ' + name)
    for name in ('training/weather_ai_surface/model.py', 'training/weather_ai_surface/experiment.py',
                 'training/weather_ai_phase3/model.py'):
        archived = baseline / 'sources' / name
        if (not archived.is_file() or sha(archived) != sha(name)
                or sha(archived) != historical_input['files'][name]):
            raise ValueError('Historical model/training code differs: ' + name)
    table = pd.read_parquet(dataset / 'windows.parquet')
    table = table[(table.L == 28) & (table.H == 60) & table.split.isin(['train', 'validation'])]
    counts = table.groupby('split').size().to_dict()
    if counts != plan['expected_origins']:
        raise ValueError('Common L28/H60 cohort changed')
    last = int(table.y_end_index.max()) + 1
    norm = read(dataset / 'normalization.json')['L28_H60']
    if registry['mean'] != norm['mean'] or registry['scale'] != norm['scale']:
        raise ValueError('Train scaler mismatch')
    records = [r for r in registry['models'] if r['trial_id'] == plan['baseline_arm']]
    if [r['seed'] for r in records] != plan['seeds']:
        raise ValueError('Matched seed population changed')
    architecture=next(a for a in recipe['candidates'] if a['trial_id']==plan['baseline_arm'])
    if recipe['seeds']!=plan['seeds'] or any(r['architecture']!=architecture for r in records):
        raise ValueError('Baseline architecture or seed recipe mismatch')
    out.mkdir(parents=True)
    try:
        (out / 'canonical').mkdir(); (out / 'baseline').mkdir()
        for name in ('states.npy', 'qc.npy', 'valid_hour.npy'):
            a = np.load(dataset / name, mmap_mode='r', allow_pickle=False)
            np.save(out / 'canonical' / name, a[:last], allow_pickle=False)
        table.to_parquet(out / 'canonical/windows.parquet', index=False)
        write(out / 'canonical/normalization.json', {'L28_H60': norm})
        shutil.copyfile(dataset / 'schema.json', out / 'canonical/schema_original.json')
        copied = []
        for record in records:
            name = record['model_id']; weights = baseline / record['weights']
            pred = baseline / 'predictions/validation' / (name + '.npy')
            receipt = read(pred.with_suffix('.json'))
            if sha(weights) != record['weights_sha256'] or sha(pred) != receipt['sha256']:
                raise ValueError('Saved baseline model/prediction changed: ' + name)
            if receipt['selection_lock_sha256'] != sha(baseline / 'selection_lock.json'):
                raise ValueError('Baseline prediction selection binding changed')
            shutil.copyfile(weights, out / 'baseline' / (name + '.npz'))
            shutil.copyfile(pred, out / 'baseline' / (name + '.npy'))
            copied.append({**record, 'weights': 'baseline/' + name + '.npz',
                           'prediction': 'baseline/' + name + '.npy', 'prediction_sha256': receipt['sha256']})
        for name in SOURCES:
            target = out / name; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(name, target)
        for name in ('preflight.json', 'selection_lock.json', 'model_registry.json'):
            shutil.copyfile(baseline / name, out / 'baseline' / name)
        shutil.copyfile(plan['training_recipe_source'], out / 'baseline/recipe.json')
        shutil.copyfile(protocol, out / 'protocol.json')
        cfg = {key: recipe[key] for key in ('seeds', 'max_epochs', 'early_stopping_patience',
               'minimum_validation_improvement', 'learning_rate', 'weight_decay', 'batch_origins',
               'prediction_batch_origins', 'threads', 'torch_version', 'session_seconds', 'resources', 'bootstrap')}
        cfg.update(version=VERSION, architecture=records[0]['architecture'], baseline_records=copied,
                   loss_implementation='channel_losses: rain=0.5*z^2; other6=Huber(delta1); equal channel mean',
                   candidate_trial_id=plan['candidate_trial_id'], expected_origins=counts,
                   feature_contract=feature_contract(), rain_thresholds=plan['rain_event_thresholds_mm_6h'],
                   numerical_parity_tolerance_train_scales=1e-4,
                   automatic_promotion=False, test_targets_in_bundle=False,
                   primary='mean matched seed RMSE; tp; day8-15; validation')
        write(out / 'config.json', cfg)
        (out / 'Rain_loss_sensitivity.ipynb').write_text(json.dumps(notebook(), indent=2), encoding='utf8')
        write(out / 'lineage.json', dict(original_dataset=str(dataset), original_dataset_manifest_sha256=sha(dataset / 'manifest.json'),
              baseline_manifest_sha256=sha(baseline / 'experiment_manifest.json'),
              original_data_files=data_seal['files'], original_state_count=int(read(dataset / 'schema.json')['shape'][0]),
              bundled_state_count=last, truncation='prefix ending at last validation target; no test targets/windows',
              protocol_sha256=sha(protocol), training_executed=False, baseline_retrained=False))
        write(out / 'rain_sensitivity_input.json', dict(version=VERSION, files=files(out),
              at=datetime.now(timezone.utc).isoformat(), status='PREPARED_NOT_TRAINED'))
        archive = shutil.make_archive(str(out), 'zip', root_dir=out)
        return dict(status='PREPARED_NOT_TRAINED', root=str(out), archive=archive,
                    archive_sha256=sha(archive), bytes=Path(archive).stat().st_size, origins=counts, fits=3)
    except BaseException:
        write(out / 'PREPARATION_FAILED.json', dict(traceback=traceback.format_exc()))
        raise


class Data(base.Data):
    """Same batch implementation, a train/validation-only data contract."""
    def __init__(self, root):
        self.root = Path(root); p = self.root / 'canonical'
        self.states = np.load(p / 'states.npy', mmap_mode='r', allow_pickle=False)
        self.qc = np.load(p / 'qc.npy', mmap_mode='r', allow_pickle=False)
        self.hours = np.load(p / 'valid_hour.npy', allow_pickle=False)
        self.norm = read(p / 'normalization.json')['L28_H60']
        table = pd.read_parquet(p / 'windows.parquet')
        if set(table.split) != {'train', 'validation'} or set(table.L) != {28} or set(table.H) != {60}:
            raise ValueError('Only frozen train/validation L28/H60 windows allowed')
        self.origins = {s: table[table.split == s].origin_index.to_numpy(dtype=np.int64) for s in ('train', 'validation')}
        if {s: len(v) for s, v in self.origins.items()} != read(self.root / 'config.json')['expected_origins']:
            raise ValueError('Cohort count mismatch')
        for ids in self.origins.values():
            if np.any(np.diff(ids) <= 0) or ids.min() < 27 or ids.max() + 60 >= len(self.hours):
                raise ValueError('Invalid origin identity/range')
        if self.hours[self.origins['train'][-1]] + 360 >= self.hours[self.origins['validation'][0]] + 6:
            raise ValueError('Overlapping train/validation labels')


def environment():
    packages = {}
    for name in ('numpy', 'pandas', 'pyarrow', 'torch', 'matplotlib', 'psutil'):
        try: packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: packages[name] = None
    return dict(python=platform.python_version(), platform=platform.platform(), packages=packages,
                torch=torch.__version__, cuda=torch.version.cuda, at=datetime.now(timezone.utc).isoformat(),
                device=torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                command=sys.argv, seeds_policy='seed init; seed+epoch dropout and NumPy permutation; deterministic algorithms')


def preflight(root, output):
    base.require_kaggle(); root = Path(root); out = Path(output); cfg = verify(root)
    out.mkdir(parents=True, exist_ok=True)
    binding = sha(root / 'rain_sensitivity_input.json')
    if (out / 'binding.json').exists() and read(out / 'binding.json')['input_sha256'] != binding:
        raise ValueError('Output already belongs to different input')
    write(out / 'binding.json', dict(input_sha256=binding))
    dev = base.configure(cfg, 'cuda')
    if torch.version.cuda != read(root / 'baseline/preflight.json')['cuda']:
        raise ValueError('CUDA build differs from baseline; stop and explicitly revise paired environment protocol')
    import psutil
    if psutil.virtual_memory().available < cfg['resources']['available_ram_gib'] * 2**30 or shutil.disk_usage(out).free < cfg['resources']['free_disk_gib'] * 2**30:
        raise RuntimeError('Insufficient declared RAM/disk; no silent batch/scope change')
    data = Data(root); parity = []
    try:
        for record in cfg['baseline_records']:
            net = SurfaceTCN(record['architecture'], data.norm['mean'], data.norm['scale']).to(dev).eval()
            old.load_weights(net, root / record['weights'])
            with torch.inference_mode():
                x, pa, fu = data.batch(data.origins['validation'][:8], 8, dev, targets=False)
                pred = net(x, pa, fu).cpu().numpy().reshape(8, 60, 7, 18)
            archived = np.load(root / record['prediction'], mmap_mode='r', allow_pickle=False)
            if archived.shape != (len(data.origins['validation']), 60, 7, 18):
                raise ValueError('Baseline prediction shape/identity differs')
            error = float(np.max(np.abs(pred - archived[:8]) / np.asarray(data.norm['scale'])[None, None, :, None]))
            if not np.isfinite(error) or error > cfg['numerical_parity_tolerance_train_scales']:
                raise ValueError('Baseline numerical replay mismatch: ' + str(error))
            parity.append(dict(model=record['model_id'], origins=8, maximum_error_train_scales=error))
    finally: data.close()
    result = dict(status='GO_CONTROLLED_LOSS_EXPERIMENT', input_sha256=binding,
                  environment=environment(), baseline_forward_parity=parity,
                  parity_scope='eight validation origins per model, software replay only; not full fit reproducibility')
    if (out / 'preflight.json').exists():
        # Preserve prior receipts and prevent cross-runtime resume.
        prior = read(out / 'preflight.json')
        for key in ('torch', 'cuda', 'device', 'python'):
            if prior['environment'][key] != result['environment'][key]:
                raise ValueError('Resume runtime differs: ' + key)
        write(out / 'preflight_sessions' / (str(time.time_ns()) + '.json'), result)
    else: write(out / 'preflight.json', result)
    return result


def train(root, output, max_new_epochs=1):
    base.require_kaggle()
    if not isinstance(max_new_epochs, int) or max_new_epochs < 1:
        raise ValueError('Positive finite epoch budget required')
    root = Path(root); out = Path(output); cfg = verify(root)
    preflight(root, out); dev = base.configure(cfg, 'cuda'); data = Data(root)
    binding = sha(root / 'rain_sensitivity_input.json'); budget = 0; started = time.monotonic(); records = []
    try:
        for seed in cfg['seeds']:
            name = cfg['candidate_trial_id'] + '_s' + str(seed); folder = out / 'trials' / name
            folder.mkdir(parents=True, exist_ok=True)
            if (folder / 'complete.json').exists():
                record = read(folder / 'complete.json')
                if record['input_sha256'] != binding or sha(out / record['weights']) != record['weights_sha256']:
                    raise ValueError('Completed trial changed')
                records.append(record); continue
            torch.manual_seed(seed); np.random.seed(seed); torch.cuda.manual_seed_all(seed)
            net = SurfaceTCN(cfg['architecture'], data.norm['mean'], data.norm['scale']).to(dev)
            opt = torch.optim.AdamW(net.parameters(), lr=cfg['learning_rate'], weight_decay=cfg['weight_decay'], foreach=False)
            commits = sorted(folder.glob('epochs/e[0-9][0-9][0-9][0-9]/commit.json')); curves = []; best = 1e30; best_epoch = 0; bad = 0
            for path in commits:
                c = read(path)
                if c['input_sha256'] != binding: raise ValueError('Resume input changed')
                for name_, digest in c['files'].items():
                    if sha(safe(path.parent, name_)) != digest: raise ValueError('Committed checkpoint changed')
                curves.append(c['curve'])
            if [c['epoch'] for c in curves] != list(range(1, len(curves) + 1)):
                raise ValueError('Noncontiguous epochs')
            for partial in sorted((folder / 'epochs').glob('e*.partial')):
                destination = folder / 'failed_uncommitted'; destination.mkdir(exist_ok=True)
                partial.rename(destination / (partial.name + '_' + str(time.time_ns())))
            if commits:
                c = read(commits[-1]); best, best_epoch, bad = c['best'], c['best_epoch'], c['bad']
                old.load_weights(net, commits[-1].parent / 'weights.npz'); base.optimizer_load(opt, commits[-1].parent)
            for epoch in range(len(commits) + 1, cfg['max_epochs'] + 1):
                if bad >= cfg['early_stopping_patience']: break
                if budget >= max_new_epochs or time.monotonic() - started >= cfg['session_seconds'] - 300:
                    result = dict(status='PAUSED_AT_COMMITTED_EPOCH', new_epochs=budget, complete=False)
                    write(out / 'progress.json', result); return result
                torch.manual_seed(seed + epoch); torch.cuda.manual_seed_all(seed + epoch)
                ids = np.random.default_rng(seed + epoch).permutation(data.origins['train'])
                net.train(); total = 0.; seen = 0; tick = time.monotonic()
                for start in range(0, len(ids), cfg['batch_origins']):
                    x, pa, fu, y = data.batch(ids[start:start + cfg['batch_origins']], 8, dev)
                    opt.zero_grad(set_to_none=True); loss = channel_losses(net(x, pa, fu), y, net.scale).mean()
                    if not torch.isfinite(loss): raise FloatingPointError('Nonfinite loss')
                    loss.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(), 1., error_if_nonfinite=True); opt.step()
                    total += float(loss.detach().cpu()) * len(x); seen += len(x)
                val, mae = base.score(net, data, data.origins['validation'], cfg, dev)
                if val < best - cfg['minimum_validation_improvement']: best, best_epoch, bad = val, epoch, 0
                else: bad += 1
                curve = dict(epoch=epoch, model=name, train_rain_quadratic_other6_huber=total / seen,
                             validation_scaled_MAE=val, validation_MAE=mae, seconds=time.monotonic() - tick,
                             train_origins=seen, validation_origins=len(data.origins['validation']))
                tmp = folder / 'epochs' / f'e{epoch:04d}.partial'; tmp.mkdir(parents=True)
                old.save_weights(net, tmp / 'weights.npz'); base.optimizer_save(opt, tmp)
                write(tmp / 'commit.json', dict(curve=curve, best=best, best_epoch=best_epoch, bad=bad,
                      input_sha256=binding, files=files(tmp)))
                tmp.rename(tmp.with_suffix('')); curves.append(curve); budget += 1
                pd.DataFrame(curves).to_csv(folder / 'learning_curves.csv', index=False)
                print(json.dumps(dict(model=name, epoch=epoch, validation_scaled_MAE=val, seconds=curve['seconds'])), flush=True)
            path = folder / 'epochs' / f'e{best_epoch:04d}' / 'weights.npz'
            record = dict(model_id=name, seed=seed, best_epoch=best_epoch, validation_score=best,
                          weights=path.relative_to(out).as_posix(), weights_sha256=sha(path), input_sha256=binding)
            write(folder / 'complete.json', record); records.append(record)
        write(out / 'model_registry.json', dict(models=records, input_sha256=binding, test_used=False,
              checkpoint_selection='original mean7 validation MAE/train_scale; unchanged', automatic_promotion=False))
        result = dict(status='THREE_CANDIDATE_FITS_COMPLETE_PENDING_EVALUATION', fits=len(records), complete=True)
        write(out / 'progress.json', result); return result
    except BaseException:
        write(out / 'failures' / (str(time.time_ns()) + '.json'), dict(traceback=traceback.format_exc()))
        raise
    finally: data.close()


def event_values(counts):
    r = metrics.event_rates(counts); h, m, f, c = map(int, counts); n = h + m + f + c
    r.update(accuracy=(h + c) / n if n else None, prevalence=(h + m) / n if n else None,
             always_no_event_accuracy=(f + c) / n if n else None,
             balanced_accuracy=.5 * (h / (h + m) + c / (c + f)) if h + m and c + f else None)
    return r


def evaluate(root, output):
    base.require_kaggle(); root = Path(root); out = Path(output); cfg = verify(root)
    preflight(root, out); dev = base.configure(cfg, 'cuda')
    registry = read(out / 'model_registry.json'); binding = sha(root / 'rain_sensitivity_input.json')
    if registry['input_sha256'] != binding or len(registry['models']) != 3:
        raise ValueError('Complete matched fits required')
    destination = out / 'evaluation'
    if destination.exists(): raise FileExistsError('Evaluation exists; preserve it')
    destination.mkdir(); data = Data(root)
    try:
        ids = data.origins['validation']; shape = (len(ids), 60, 7, 18)
        yi = ids[:, None] + np.arange(1, 61)[None]
        reference = np.asarray(data.states[yi], dtype=np.float32).reshape(shape)
        if np.any(data.qc[yi]) or not np.isfinite(reference).all(): raise ValueError('Reference QC')
        np.save(destination / 'reference.npy', reference, allow_pickle=False)
        np.savez(destination / 'identities.npz', origin_index=ids, origin_hour=data.hours[ids],
                 valid_hour=data.hours[yi], lead_hour=np.arange(1, 61) * 6, latitude=old.LAT, longitude=old.LON)
        predictions = {}; candidates = []; baselines = []
        for record in registry['models']:
            if sha(out / record['weights']) != record['weights_sha256']: raise ValueError('Selected weights changed')
            net = SurfaceTCN(cfg['architecture'], data.norm['mean'], data.norm['scale']).to(dev).eval()
            old.load_weights(net, out / record['weights']); pred = np.empty(shape, dtype=np.float32)
            with torch.inference_mode():
                for start in range(0, len(ids), cfg['prediction_batch_origins']):
                    batch = ids[start:start + cfg['prediction_batch_origins']]
                    x, pa, fu = data.batch(batch, 8, dev, targets=False)
                    pred[start:start + len(batch)] = net(x, pa, fu).cpu().numpy().reshape(len(batch), 60, 7, 18)
            predictions['candidate_s' + str(record['seed'])] = pred; candidates.append(pred)
        for record in cfg['baseline_records']:
            pred = np.load(root / record['prediction'], allow_pickle=False)
            predictions['baseline_s' + str(record['seed'])] = pred; baselines.append(pred)
        predictions['candidate_mean_forecast'] = np.mean(candidates, axis=0, dtype=np.float64).astype(np.float32)
        predictions['baseline_mean_forecast'] = np.mean(baselines, axis=0, dtype=np.float64).astype(np.float32)
        continuous = []; events = []; physical = []
        for name, pred in predictions.items():
            if pred.shape != shape or not np.isfinite(pred).all(): raise ValueError('Forecast coverage mismatch: ' + name)
            np.save(destination / (name + '.npy'), pred, allow_pickle=False)
            physical.append(dict(model=name, finite_cells=int(pred.size), negative_rain=int((pred[:, :, 4] < 0).sum()),
                                 negative_ssr=int((pred[:, :, 5] < 0).sum()), total_cells=int(pred.size)))
            for group, (lo, hi) in metrics.GROUPS.items():
                for c, channel in enumerate(old.CHANNELS):
                    r = metrics.continuous(reference[:, lo:hi, c], pred[:, lo:hi, c])
                    continuous.append(dict(model=name, split='validation', target=channel, unit=old.UNITS[c],
                          lead_group=group, MSE=r['RMSE'] ** 2, abs_Bias=abs(r['Bias']), **r))
                for threshold in cfg['rain_thresholds']:
                    counts = metrics.contingency(reference[:, lo:hi, 4], pred[:, lo:hi, 4], threshold)
                    events.append(dict(model=name, split='validation', lead_group=group,
                          threshold_mm_6h=threshold, **event_values(counts)))
        pd.DataFrame(continuous).to_csv(destination / 'continuous.csv', index=False)
        seed_rows=pd.DataFrame([r for r in continuous if '_s' in r['model']])
        seed_rows['arm']=seed_rows.model.str.split('_s').str[0]
        seed_summary=seed_rows.groupby(['arm','split','target','unit','lead_group'])[['MAE','RMSE','Bias','abs_Bias','MSE']].agg(['mean','std'])
        seed_summary.columns=['_'.join(c) for c in seed_summary.columns]
        seed_summary.reset_index().to_csv(destination/'mean_seed_scores.csv',index=False)
        pd.DataFrame(events).to_csv(destination / 'rain_events.csv', index=False)
        pd.DataFrame(physical).to_csv(destination / 'physical_checks.csv', index=False)
        # Focused time/grid diagnostics for the channel changed by this ablation.
        diagnostics=[]
        origin_dates=pd.to_datetime(data.hours[ids],unit='h',origin='unix',utc=True)
        for name,pred in predictions.items():
            for group,(lo,hi) in metrics.GROUPS.items():
                y=reference[:,lo:hi,4];p=pred[:,lo:hi,4]
                for month in sorted(set(origin_dates.month)):
                    keep=np.asarray(origin_dates.month==month)
                    diagnostics.append(dict(model=name,lead_group=group,dimension='origin_month_UTC',value=int(month),
                          **metrics.continuous(y[keep],p[keep])))
                for grid in range(18):
                    diagnostics.append(dict(model=name,lead_group=group,dimension='grid',value=grid,
                          latitude=float(old.LAT[grid//3]),longitude=float(old.LON[grid%3]),
                          **metrics.continuous(y[:,:,grid],p[:,:,grid])))
        pd.DataFrame(diagnostics).to_csv(destination/'rain_time_grid.csv',index=False)
        comparisons = []; regressions = []; confidence = []; seed_bootstraps={}
        lookup = {(r['model'], r['target'], r['lead_group']): r for r in continuous}
        for member in [*['s' + str(seed) for seed in cfg['seeds']], 'mean_forecast']:
            for group in metrics.GROUPS:
                for channel in old.CHANNELS:
                    a, b = [lookup[(kind + '_' + member, channel, group)] for kind in ('candidate', 'baseline')]
                    for metric in ('MAE', 'RMSE', 'abs_Bias'):
                        delta = a[metric] - b[metric]
                        row = dict(member=member, target=channel, lead_group=group, metric=metric,
                                   baseline=b[metric], candidate=a[metric], delta=delta,
                                   skill=1 - a[metric] / b[metric] if b[metric] else None)
                        comparisons.append(row)
                        if delta > 0: regressions.append({**row, 'reason': 'point metric worsened; no posthoc tolerance'})
            a = predictions['candidate_' + member][:, 28:60, 4].astype(float) - reference[:, 28:60, 4]
            b = predictions['baseline_' + member][:, 28:60, 4].astype(float) - reference[:, 28:60, 4]
            moments = lambda v: np.stack([np.abs(v).mean((1, 2)), np.square(v).mean((1, 2)), v.mean((1, 2))], axis=1)
            for days in cfg['bootstrap']['block_days']:
                boot = metrics.bootstrap_moments(data.hours[ids], moments(a), moments(b), days,
                       cfg['bootstrap']['replicates'], metrics.stable_seed(cfg['seeds'][0], 'shared_origin_blocks_'+str(days)))
                np.savez_compressed(destination / f'paired_{member}_{days}d.npz', **{k: v for k, v in boot.items() if isinstance(v, np.ndarray)})
                if member!='mean_forecast':seed_bootstraps.setdefault(days,[]).append(boot)
                for index, metric in enumerate(('MAE','RMSE','Bias')):
                    interval=np.quantile(boot['deltas'][:,index],[.025,.975]).tolist() if len(boot['deltas']) else [None,None]
                    confidence.append(dict(member=member,target='tp',lead_group='day8-15',metric=metric,
                          block_days=days,blocks=len(np.unique(boot['blocks'])),replicates=len(boot['deltas']),
                          delta=float(boot['difference'][index]),ci_lower=interval[0],ci_upper=interval[1],
                          status=boot['status'],reason=boot['reason'],nominal_unadjusted=True))
        # Primary is mean seed RMSE, not the RMSE of the ensemble forecast.
        # Each seed uses exactly the same temporal draw; seeds are not resampled
        # as independent observations and grid/lead cells remain together.
        for days,boots in seed_bootstraps.items():
            if not all(np.array_equal(b['draw_counts'],boots[0]['draw_counts']) for b in boots):
                raise ValueError('Paired seed bootstrap draws differ')
            deltas=np.mean([b['deltas'] for b in boots],axis=0)
            difference=np.mean([b['difference'] for b in boots],axis=0)
            np.savez_compressed(destination/f'paired_mean_seed_scores_{days}d.npz',
                  draw_counts=boots[0]['draw_counts'],blocks=boots[0]['blocks'],deltas=deltas,difference=difference)
            for index,metric in enumerate(('MAE','RMSE','Bias')):
                interval=np.quantile(deltas[:,index],[.025,.975]).tolist() if len(deltas) else [None,None]
                confidence.append(dict(member='mean_seed_scores',target='tp',lead_group='day8-15',metric=metric,
                      block_days=days,blocks=len(np.unique(boots[0]['blocks'])),replicates=len(deltas),
                      delta=float(difference[index]),ci_lower=interval[0],ci_upper=interval[1],
                      status=boots[0]['status'],reason=boots[0]['reason'],nominal_unadjusted=True))
        event_lookup = {(r['model'], r['lead_group'], r['threshold_mm_6h']): r for r in events}
        unavailable = []
        for key, a in event_lookup.items():
            if not key[0].startswith('candidate_'): continue
            b = event_lookup[('baseline_' + key[0][len('candidate_'):], *key[1:])]
            for metric in ('POD', 'FAR', 'CSI', 'ETS'):
                if a[metric] is None or b[metric] is None:
                    unavailable.append(dict(model=key[0], lead_group=key[1], threshold=key[2], metric=metric,
                                            status='NOT_AVAILABLE', reason='zero contingency denominator'))
                elif (a[metric] - b[metric]) * (-1 if metric == 'FAR' else 1) < 0:
                    regressions.append(dict(model=key[0], lead_group=key[1], threshold=key[2], metric=metric,
                                            baseline=b[metric], candidate=a[metric], reason='event metric worsened'))
        pd.DataFrame(comparisons).to_csv(destination / 'comparison.csv', index=False)
        pd.DataFrame(confidence).to_csv(destination / 'paired_confidence.csv', index=False)
        pd.DataFrame(regressions, columns=sorted({k for r in regressions for k in r}) or ['reason']).to_csv(destination / 'regressions.csv', index=False)
        pd.DataFrame(unavailable, columns=['model', 'lead_group', 'threshold', 'metric', 'status', 'reason']).to_csv(destination / 'missing_metrics.csv', index=False)
        primary = [r for r in comparisons if r['member'] != 'mean_forecast' and r['target'] == 'tp'
                   and r['lead_group'] == 'day8-15' and r['metric'] == 'RMSE']
        delta = float(np.mean([r['delta'] for r in primary]))
        result = dict(status='EXPERIMENTAL_VALIDATION_ONLY', primary_mean_seed_RMSE_delta=delta,
                      primary_improved=delta < 0, guardrail_regressions=len(regressions), unavailable_event_metrics=len(unavailable),
                      decision='NO_AUTOMATIC_PROMOTION', reason='Review paired CI, all guardrails and event support before any adoption',
                      test_evaluated=False, automatic_promotion=False)
        write(destination / 'decision.json', result); write(destination / 'environment.json', environment())
        write(destination/'resources.json',dict(cuda_peak_allocated_bytes=torch.cuda.max_memory_allocated() if dev.type=='cuda' else None,
              cuda_peak_reserved_bytes=torch.cuda.max_memory_reserved() if dev.type=='cuda' else None,
              resource_scope='process cumulative CUDA allocator peak, including preflight/training when same session',
              training_seconds_from_epoch_logs=float(sum(pd.read_csv(p).seconds.sum() for p in (out/'trials').glob('*/learning_curves.csv') if 'seconds' in pd.read_csv(p).columns))))
        pd.DataFrame(metrics.metric_dictionary() + [dict(metric='MSE', formula='mean((forecast-reference)^2)', unit='target unit squared', direction='lower'),
             dict(metric='abs_Bias', formula='abs(mean(forecast-reference))', unit='target unit', direction='lower'),
             dict(metric='accuracy', formula='(hits+correct_negatives)/N', unit='1', direction='descriptive only'),
             dict(metric='balanced_accuracy', formula='0.5*(POD+correct_negatives/(correct_negatives+false_alarms))', unit='1', direction='higher; both classes required')]).to_csv(destination / 'metric_dictionary.csv', index=False)
        render(destination, continuous, out)
        (destination / 'methods_report.md').write_text('Validation-only paired loss ablation. See sealed protocol.json, config.json and lineage.json.\n'
             'References: ERA5 final, retrospective; targets are not field observations. Same 1404 origins, 60 leads, 18 grids, 7 variables.\n'
             'Baseline three archived seed forecasts, candidate three matched seeds. Mean seed scores differ from score of mean forecast.\n'
             'Checkpoint uses original mean7 scaled MAE. Primary adoption metric: rain RMSE day8–15.\n'
             'Nominal 30/60-day calendar-origin block resampling, 1000 draws; retain grid/lead dependence. Raw NPZ draws/moments retained.\n'
             'Rain thresholds are benchmark definitions, not agronomic limits. Missing denominator is unavailable, not zero.\n', encoding='utf8')
        (destination / 'results_report.md').write_text(json.dumps(result, indent=2) + '\n'
             'No probability/quantile skill, independent operational accuracy or test generalization is established here.\n'
             'Rain diagnostics use origin UTC month and exact grid; these months are not local climatic seasons. Other6 variables have aggregate lead guardrails only, not full spatial/seasonal error attribution.\n'
             'Inspect comparison.csv, regressions.csv, missing_metrics.csv and paired_*.npz before deciding.\n', encoding='utf8')
        write(destination / 'experiment_manifest.json', dict(input_sha256=binding, registry_sha256=sha(out / 'model_registry.json'), files=files(destination)))
        return result
    except BaseException:
        write(destination / 'FAILED.json', dict(traceback=traceback.format_exc())); raise
    finally: data.close()


def render(destination, rows, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 4.8)); groups = list(metrics.GROUPS)[:4]
    for model, color, label in [('baseline_mean_forecast', '#2878b5', 'Baseline forecast mean'),
                                 ('candidate_mean_forecast', '#e57b25', 'Candidate forecast mean')]:
        values = [next(r['RMSE'] for r in rows if r['model'] == model and r['target'] == 'tp' and r['lead_group'] == g) for g in groups]
        ax.plot(groups, values, 'o-', color=color, label=label)
    ax.set(title='Rain loss ablation — validation, 1404 origins × 18 grids', xlabel='Lead group', ylabel='Rain RMSE (mm / 6 h)')
    ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(destination / 'rain_rmse.png', dpi=300); plt.close(fig)
    curves = []
    fig, ax = plt.subplots(figsize=(9, 4.8))
    for path in sorted((output / 'trials').glob('*/learning_curves.csv')):
        table = pd.read_csv(path); curves.append(table)
        ax.plot(table.epoch, table.validation_scaled_MAE, label=path.parent.name.rsplit('_s', 1)[-1])
    ax.set(title='Candidate checkpoint selection — validation', xlabel='Epoch', ylabel='Mean7 MAE / train scale')
    ax.legend(title='Seed'); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(destination / 'learning_curves.png', dpi=300); plt.close(fig)
    pd.concat(curves).to_csv(destination / 'learning_curves.csv', index=False)
    pd.DataFrame([dict(file='rain_rmse.png', source='continuous.csv', caption='ERA5 final validation; paired identical cohort. Ensemble mean forecast scores, not mean seed scores; no operational claim.'),
                  dict(file='learning_curves.png', source='learning_curves.csv', caption='Actual candidate validation selection curves for all three seeds; checkpoint criterion unchanged from baseline.')]).to_csv(destination / 'figure_index.csv', index=False)


def archive(output):
    """Versioned snapshots preserve paused/failed outputs and checkpoint hashes."""
    out = Path(output); stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = out.parent / (out.name + '_' + stamp + '.zip')
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for name in files(out): z.write(out / name, name)
    return str(path)


def checked_zip_index(z):
    """Reject ambiguous/traversing archives before reading or extracting data."""
    entries=z.infolist();names=[i.filename for i in entries]
    if len(entries)>2048 or sum(i.file_size for i in entries)>2*1024**3:
        raise ValueError('Result archive exceeds finite import budget')
    if len({n.casefold() for n in names})!=len(names):raise ValueError('Duplicate archive member')
    for item in entries:
        path=PurePosixPath(item.filename)
        if ('\\' in item.filename or path.is_absolute() or '..' in path.parts
                or ':' in item.filename or item.is_dir() or stat.S_IFMT(item.external_attr>>16)==stat.S_IFLNK):
            raise ValueError('Unsafe result member: '+item.filename)
    return {i.filename:i for i in entries}


def audit_result(archive_path,bundle,output):
    """Audit existing Kaggle evidence, counts and CSV algebra, without inference.

    Raw forecasts remain in the supplied immutable ZIP; import only small
    evidence/checkpoints. No local Weather model rescoring or test evaluation.
    """
    archive_path=Path(archive_path).resolve();bundle=Path(bundle).resolve();out=Path(output).resolve()
    if out.exists():raise FileExistsError('Preserve prior audit; use a new output')
    seal=read(bundle/'rain_sensitivity_input.json');binding=sha(bundle/'rain_sensitivity_input.json')
    for name,digest in seal['files'].items():
        if sha(safe(bundle,name))!=digest:raise ValueError('Frozen input changed: '+name)
    cfg=read(bundle/'config.json');archive_hash=sha(archive_path);checks=[]
    with zipfile.ZipFile(archive_path) as z:
        entries=checked_zip_index(z);digests={}
        for name in entries:
            h=hashlib.sha256()
            with z.open(name) as stream:
                for block in iter(lambda:stream.read(4*1024**2),b''):h.update(block)
            digests[name]=h.hexdigest()
        def value(name):
            if entries[name].file_size>8*1024**2:raise ValueError('Oversize metadata: '+name)
            return json.loads(z.read(name))
        def checked(name,digest):
            if digests.get(name)!=digest:raise ValueError('Result hash differs: '+name)
            checks.append(dict(file=name,sha256=digest,status='VERIFIED'))
        registry=value('model_registry.json');gate=value('preflight.json')
        if (value('binding.json')['input_sha256']!=binding or registry['input_sha256']!=binding
                or gate['input_sha256']!=binding):raise ValueError('Result belongs to another input')
        if registry['test_used'] or registry['automatic_promotion']:raise ValueError('Unexpected test/promotion state')
        if gate['environment']['torch']!='2.9.1+cu126' or gate['environment']['cuda']!='12.6':
            raise ValueError('Different pinned runtime')
        parity=gate['baseline_forward_parity']
        if ({r['model'] for r in parity}!={r['model_id'] for r in cfg['baseline_records']}
                or any(r['origins']!=8 or not 0<=r['maximum_error_train_scales']<=cfg['numerical_parity_tolerance_train_scales'] for r in parity)):
            raise ValueError('Baseline numerical replay missing/failed')
        if [r['seed'] for r in registry['models']]!=cfg['seeds']:raise ValueError('Matched seed set differs')
        epoch_rows=[];selected=set()
        for record in registry['models']:
            name=record['model_id'];folder='trials/'+name
            if name!=cfg['candidate_trial_id']+'_s'+str(record['seed']):raise ValueError('Unexpected candidate')
            if value(folder+'/complete.json')!=record:raise ValueError('Trial complete record differs')
            paths=sorted(n for n in entries if n.startswith(folder+'/epochs/') and n.endswith('/commit.json'))
            best=1e30;best_epoch=0;bad=0
            for epoch,path in enumerate(paths,1):
                commit=value(path);curve=commit['curve']
                if path!=folder+f'/epochs/e{epoch:04d}/commit.json' or curve['epoch']!=epoch or commit['input_sha256']!=binding:
                    raise ValueError('Noncontiguous or unbound committed epoch')
                if bad>=cfg['early_stopping_patience']:raise ValueError('Epoch after stopping condition')
                for file,digest in commit['files'].items():checked(str(PurePosixPath(path).parent/file),digest)
                score=float(curve['validation_scaled_MAE'])
                if not np.isfinite(score) or curve['train_origins']!=cfg['expected_origins']['train'] or curve['validation_origins']!=cfg['expected_origins']['validation']:
                    raise ValueError('Invalid epoch measurement/cohort')
                if score<best-cfg['minimum_validation_improvement']:best,best_epoch,bad=score,epoch,0
                else:bad+=1
                if (commit['best'],commit['best_epoch'],commit['bad'])!=(best,best_epoch,bad):raise ValueError('Checkpoint selection differs from protocol')
                epoch_rows.append(curve)
            if len(paths)>cfg['max_epochs'] or (len(paths)<cfg['max_epochs'] and bad<cfg['early_stopping_patience']):
                raise ValueError('Fit did not finish its declared stopping rule')
            if record['best_epoch']!=best_epoch or record['validation_score']!=best:raise ValueError('Selected checkpoint differs')
            if record['weights']!=folder+f'/epochs/e{best_epoch:04d}/weights.npz':raise ValueError('Weights path is not the selected epoch')
            checked(record['weights'],record['weights_sha256']);selected.add(record['weights'])
        evaluation=value('evaluation/experiment_manifest.json')
        if evaluation['input_sha256']!=binding or evaluation['registry_sha256']!=digests['model_registry.json']:
            raise ValueError('Evaluation not bound to selected registry/input')
        for file,digest in evaluation['files'].items():checked('evaluation/'+file,digest)
        for record in cfg['baseline_records']:
            checked('evaluation/baseline_s'+str(record['seed'])+'.npy',record['prediction_sha256'])
        def table(name):return pd.read_csv(io.BytesIO(z.read('evaluation/'+name)))
        continuous=table('continuous.csv');comparison=table('comparison.csv');events=table('rain_events.csv');confidence=table('paired_confidence.csv')
        identities=np.load(io.BytesIO(z.read('evaluation/identities.npz')),allow_pickle=False)
        data=Data(bundle)
        try:
            ids=data.origins['validation'];yi=ids[:,None]+np.arange(1,61)[None]
            for key,expected in dict(origin_index=ids,origin_hour=data.hours[ids],valid_hour=data.hours[yi],lead_hour=np.arange(1,61)*6,latitude=old.LAT,longitude=old.LON).items():
                if not np.array_equal(identities[key],expected):raise ValueError('Forecast identity differs: '+key)
            # Data identity audit, not forecast scoring: reconstruct the exact
            # float32 reference file from sealed canonical states, no model call.
            reference=np.asarray(data.states[yi],dtype=np.float32).reshape(len(ids),60,7,18)
            if np.any(data.qc[yi]) or not np.isfinite(reference).all():raise ValueError('Reference QC')
            buffer=io.BytesIO();np.save(buffer,reference,allow_pickle=False)
            checked('evaluation/reference.npy',hashlib.sha256(buffer.getbuffer()).hexdigest())
        finally:data.close();identities.close()
        models={kind+'_'+member for kind in ('candidate','baseline') for member in [*['s'+str(s) for s in cfg['seeds']],'mean_forecast']}
        expected={(m,t,g) for m in models for t in old.CHANNELS for g in metrics.GROUPS}
        if set(zip(continuous.model,continuous.target,continuous.lead_group))!=expected or len(continuous)!=len(expected):
            raise ValueError('Incomplete or duplicate continuous scorecard')
        lookup={(r.model,r.target,r.lead_group):r for r in continuous.itertuples()}
        close=lambda a,b:bool(np.isclose(float(a),float(b),rtol=1e-10,atol=1e-12))
        for row in continuous.itertuples():
            lo,hi=metrics.GROUPS[row.lead_group]
            if row.N!=cfg['expected_origins']['validation']*(hi-lo)*18 or row.MAE<0 or row.RMSE+1e-10<row.MAE:
                raise ValueError('Invalid metric population/range')
            if not close(row.MSE,row.RMSE**2) or not close(row.abs_Bias,abs(row.Bias)):raise ValueError('Metric algebra differs')
        if len(comparison)!=4*7*5*3:raise ValueError('Comparison scope differs')
        for row in comparison.itertuples():
            a=lookup[('candidate_'+row.member,row.target,row.lead_group)];b=lookup[('baseline_'+row.member,row.target,row.lead_group)]
            if not all((close(row.candidate,getattr(a,row.metric)),close(row.baseline,getattr(b,row.metric)),close(row.delta,row.candidate-row.baseline))):
                raise ValueError('Before/after CSV inconsistent')
        if len(events)!=len(models)*len(metrics.GROUPS)*len(cfg['rain_thresholds']):raise ValueError('Event scope differs')
        event_lookup={};event_regressions=0;unavailable_events=0
        for row in events.to_dict('records'):
            counts=[row[k] for k in ('hits','misses','false_alarms','correct_negatives')]
            if any(x<0 or int(x)!=x for x in counts):raise ValueError('Invalid contingency count')
            expected=event_values(counts)
            lo,hi=metrics.GROUPS[row['lead_group']]
            if expected['N']!=cfg['expected_origins']['validation']*(hi-lo)*18:raise ValueError('Event population differs')
            for key in ('N','POD','FAR','CSI','ETS','accuracy','prevalence','balanced_accuracy','always_no_event_accuracy'):
                if (expected[key] is None and not pd.isna(row[key])) or (expected[key] is not None and not close(row[key],expected[key])):
                    raise ValueError('Event formula differs: '+key)
            event_lookup[(row['model'],row['lead_group'],row['threshold_mm_6h'])]=row
        if len(event_lookup)!=len(events):raise ValueError('Duplicate event rows')
        for (model,group,threshold),a in event_lookup.items():
            if not model.startswith('candidate_'):continue
            b=event_lookup[('baseline_'+model[len('candidate_'):],group,threshold)]
            for metric in ('POD','FAR','CSI','ETS'):
                if pd.isna(a[metric]) or pd.isna(b[metric]):unavailable_events+=1
                elif (a[metric]-b[metric])*(-1 if metric=='FAR' else 1)<0:event_regressions+=1
        for row in confidence.itertuples():
            file=f'evaluation/paired_{row.member}_{row.block_days}d.npz'
            with np.load(io.BytesIO(z.read(file)),allow_pickle=False) as raw:
                index=('MAE','RMSE','Bias').index(row.metric);deltas=raw['deltas'][:,index]
                if len(deltas)!=row.replicates or len(np.unique(raw['blocks']))!=row.blocks:raise ValueError('Bootstrap support differs')
                if not close(raw['difference'][index],row.delta):raise ValueError('Bootstrap point delta differs')
                if len(deltas):
                    limits=np.quantile(deltas,[.025,.975])
                    if not close(row.ci_lower,limits[0]) or not close(row.ci_upper,limits[1]):raise ValueError('Bootstrap CI differs from saved draws')
                elif not pd.isna(row.ci_lower) or not pd.isna(row.ci_upper):raise ValueError('Missing CI was fabricated')
        primary=comparison[(comparison.target=='tp')&(comparison.lead_group=='day8-15')&(comparison.metric=='RMSE')&(comparison.member!='mean_forecast')]
        source_decision=value('evaluation/decision.json')
        if len(primary)!=3 or not close(primary.delta.mean(),source_decision['primary_mean_seed_RMSE_delta']):raise ValueError('Primary aggregation differs')
        point_regressions=int((comparison.delta>0).sum())
        if source_decision['guardrail_regressions']!=point_regressions+event_regressions or source_decision['unavailable_event_metrics']!=unavailable_events:
            raise ValueError('Guardrail accounting differs')
        ci=confidence[(confidence.member=='mean_seed_scores')&(confidence.metric=='RMSE')]
        if len(ci)!=2:raise ValueError('Missing primary paired CI')
        primary_baseline=float(primary.baseline.mean());primary_candidate=float(primary.candidate.mean())
        crosses_zero=bool(((ci.ci_lower<=0)&(ci.ci_upper>=0)).any())
        blocked=primary.delta.mean()>=0 or crosses_zero or point_regressions+event_regressions>0 or unavailable_events>0
        result=dict(status='EXPERIMENTAL_VALIDATION_ONLY_AUDITED',input_sha256=binding,
              archive=str(archive_path),archive_sha256=archive_hash,archive_members=len(entries),
              seeds=cfg['seeds'],committed_epochs=len(epoch_rows),validation_origins=cfg['expected_origins']['validation'],
              primary_mean_seed_RMSE_baseline=primary_baseline,primary_mean_seed_RMSE_candidate=primary_candidate,
              primary_delta=float(primary.delta.mean()),primary_relative_reduction_percent=100*(1-primary_candidate/primary_baseline),
              primary_CI_contains_zero=crosses_zero,point_guardrail_regression_rows=point_regressions,event_guardrail_regression_rows=event_regressions,
              unavailable_event_comparison_rows=unavailable_events,
              decision='KEEP_BASELINE_NO_PROMOTION' if blocked else 'REVIEW_CANDIDATE_NO_AUTOMATIC_PROMOTION',
              reason='Paired CI, guardrail regression and event-support rules applied; counts are overlapping comparison rows, not independent failures',
              expert_or_operational_accuracy=False,new_training=False,new_model_inference=False,raw_forecasts_rescored_locally=False,
              raw_array_storage='Supplied ZIP retained at archive path; not duplicated in this audit')
        out.mkdir(parents=True)
        for name,item in entries.items():
            include=(name.startswith('evaluation/') and not name.endswith('.npy')) or name in selected
            include|=name.endswith(('commit.json','complete.json','learning_curves.csv')) or name in ('binding.json','preflight.json','model_registry.json','progress.json')
            if include:
                target=safe(out/'imported',name);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(name))
        pd.DataFrame(checks).drop_duplicates('file').to_csv(out/'verified_files.csv',index=False)
        primary.to_csv(out/'primary_seed_pairs.csv',index=False);ci.to_csv(out/'primary_paired_ci.csv',index=False)
        render_result_audit(out,comparison,ci)
        pd.DataFrame(epoch_rows).to_csv(out/'committed_learning_curves.csv',index=False)
        write(out/'audit_summary.json',result)
        for name in ('config.json','protocol.json','lineage.json','rain_sensitivity_input.json'):
            target=out/'sources'/name;target.parent.mkdir(exist_ok=True);shutil.copyfile(bundle/name,target)
        shutil.copyfile(bundle/'training/weather_ai_surface/rain_sensitivity.py',out/'sources/frozen_runner.py')
        shutil.copyfile(__file__,out/'sources/result_auditor.py')
    if sha(archive_path)!=archive_hash:raise ValueError('Source archive changed during audit')
    write(out/'audit_manifest.json',dict(archive_sha256=archive_hash,input_sha256=binding,files=files(out),
          at=datetime.now(timezone.utc).isoformat(),scope='trusted source/data identities and saved-metric reconciliation, no local model evaluation'))
    return result


def render_result_audit(out,comparison,ci):
    """Saved metric tables only: show the MAE tradeoff beside the uncertain gain."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rows=[]
    for metric in ('RMSE','MAE'):
        selected=comparison[(comparison.target=='tp')&(comparison.lead_group=='day8-15')&(comparison.metric==metric)&(comparison.member!='mean_forecast')]
        b=float(selected.baseline.mean());a=float(selected.candidate.mean())
        rows.append(dict(metric=metric,baseline_mean_seed_score=b,candidate_mean_seed_score=a,relative_change_percent=100*(a/b-1)))
    pd.DataFrame(rows).to_csv(out/'figure_tradeoff_source.csv',index=False)
    fig,(left,right)=plt.subplots(1,2,figsize=(11,4.6))
    bars=left.bar([r['metric'] for r in rows],[r['relative_change_percent'] for r in rows],color=['#17806b','#cc5f35'])
    for bar,row in zip(bars,rows):
        value=row['relative_change_percent'];left.annotate(f'{value:+.2f}%',(bar.get_x()+bar.get_width()/2,value),xytext=(0,5 if value>0 else -13),textcoords='offset points',ha='center')
    left.axhline(0,color='#45566b',linewidth=1);left.set(title='Mean of three matched seed scores',ylabel='Change from baseline (%)\nnegative = lower error',ylim=(-3,13))
    for index,row in enumerate(ci.sort_values('block_days').itertuples()):
        right.errorbar(row.delta,index,xerr=[[row.delta-row.ci_lower],[row.ci_upper-row.delta]],fmt='o',capsize=5,color=['#2878b5','#b06a1e'][index],label=f'{row.block_days}-day blocks')
    right.axvline(0,color='#45566b',linestyle='--');right.set(yticks=[0,1],yticklabels=['30-day blocks','60-day blocks'],ylim=(-.6,1.6),title='Paired nominal 95% CI crosses zero',xlabel='Candidate − baseline RMSE (mm / 6 h)')
    fig.suptitle('Rain loss ablation — validation day 8–15, 1404 origins × 18 grids',fontsize=12)
    fig.tight_layout();fig.savefig(out/'rain_tradeoff_and_uncertainty.png',dpi=300);plt.close(fig)
    pd.DataFrame([dict(file='rain_tradeoff_and_uncertainty.png',dpi=300,source='figure_tradeoff_source.csv; primary_paired_ci.csv',
         caption='ERA5 final retrospective validation, three paired seeds; mean seed score, not ensemble forecast score. RMSE decreases slightly while MAE increases. Nominal origin-block bootstrap intervals include zero; no operational or expert accuracy claim.')]).to_csv(out/'audit_figure_index.csv',index=False)


def runtime_setup_cell():
    """Official pinned wheel; execute in Kaggle, then restart the kernel.

    Kept outside the scientific contract so already uploaded bundles need no
    tensor/model re-upload. It never relaxes the frozen preflight version gate.
    """
    return '''# Run this cell ONCE before setup. Enable Kaggle Internet for installation.
# If installation occurs: Restart Kernel, then run the next (setup) cell.
# Do not Run All. Do not reinstall a runtime after training has started.
from pathlib import Path
from importlib import metadata
from datetime import datetime, timezone
import sys, platform, subprocess, json, time

working = Path('/kaggle/working')
assert working.is_dir() and platform.system() == 'Linux', 'Kaggle Linux only'
desired = '2.9.1+cu126'
try:
    installed = metadata.version('torch')
except metadata.PackageNotFoundError:
    installed = None
loaded = sys.modules.get('torch')
loaded_version = str(getattr(loaded, '__version__', '')) if loaded else None
print('Installed Torch:', installed, '| Kernel-loaded Torch:', loaded_version, flush=True)
changed = installed != desired
if changed:
    results = working / 'rain_sensitivity_results'
    started = list(results.glob('trials/*/epochs/*/commit.json'))
    unfinished = list(results.glob('trials/*/epochs/*.partial'))
    assert not started and not unfinished and not (results/'model_registry.json').exists(), \\
        'Training already started: preserve its runtime and checkpoints; do not reinstall'
    command = [sys.executable, '-m', 'pip', 'install', '--upgrade', '--no-cache-dir',
               '--only-binary=:all:', 'torch=='+desired,
               '--index-url', 'https://download.pytorch.org/whl/cu126']
    receipt = dict(before=installed, loaded_before=loaded_version, requested=desired,
                   command=command, source='https://pytorch.org/get-started/previous-versions/',
                   at=datetime.now(timezone.utc).isoformat(), scientific_input_changed=False)
    records = working / 'rain_runtime_setup'; records.mkdir(exist_ok=True)
    path = records / (str(time.time_ns())+'.json')
    try:
        subprocess.run(command, check=True)
        receipt['after'] = metadata.version('torch')
        assert receipt['after'] == desired, 'Installed distribution still differs from pinned version'
        receipt['status'] = 'INSTALLED_RESTART_KERNEL_REQUIRED'
    except BaseException as exc:
        receipt.update(status='INSTALL_FAILED', error=str(exc))
        raise
    finally:
        path.write_text(json.dumps(receipt, indent=2)+'\\n')
    print('Runtime receipt:', path, flush=True)
if changed or (loaded is not None and loaded_version != desired):
    print('INSTALLATION COMPLETE. Restart Kernel now; then run SETUP, not Run All.', flush=True)
else:
    print('Pinned Torch is already installed. Continue with SETUP.', flush=True)
'''


def notebook():
    """Self-contained setup accepts Kaggle's extracted dataset or one ZIP."""
    setup = '''from pathlib import Path
import os, sys, zipfile, stat
from IPython.display import FileLink, display
markers = list(Path('/kaggle/input').rglob('rain_sensitivity_input.json'))
if len(markers) == 1:
    root = markers[0].parent
elif not markers:
    archives = list(Path('/kaggle/input').rglob('rain_sensitivity_*.zip'))
    assert len(archives) == 1, 'Attach exactly one prepared rain_sensitivity ZIP/dataset'
    root = Path('/kaggle/working/rain_sensitivity_bundle')
    if not root.exists():
        root.mkdir()
        with zipfile.ZipFile(archives[0]) as z:
            assert sum(i.file_size for i in z.infolist()) < 512 * 1024**2
            for item in z.infolist():
                target = (root / item.filename).resolve()
                assert target.is_relative_to(root.resolve()), 'Unsafe ZIP path'
                assert stat.S_IFMT(item.external_attr >> 16) != stat.S_IFLNK, 'No symlinks'
            z.extractall(root)
else:
    raise RuntimeError('Multiple bundles attached; select one')
os.chdir(root); sys.path.insert(0, str(root))
from training.weather_ai_surface import rain_sensitivity as experiment
out = Path('/kaggle/working/rain_sensitivity_results')
print(experiment.preflight(root, out))
'''
    pilot = '''# First run: ONE committed epoch, not a complete scientific result.
try:
    result = experiment.train(root, out, max_new_epochs=1)
    print(result)
finally:
    display(FileLink(experiment.archive(out)))
'''
    resume = '''# Run this after the pilot succeeds. Same output: resumes completed epochs.
# A maximum of 90 NEW epochs, across three seeds; early stopping remains active.
# If paused by session limit, rerun THIS cell in the same session.
# Before ending a session, download the snapshot (checkpoints included).
try:
    result = experiment.train(root, out, max_new_epochs=90)
    print(result)
    if result.get('complete'):
        print(experiment.evaluate(root, out))
finally:
    display(FileLink(experiment.archive(out)))
'''
    cells = [dict(cell_type='markdown', metadata={}, source=[
        '# Controlled rain loss ablation\n',
        'Select GPU and attach the prepared input. No API keys or downloads are needed.\n',
        'Run RUNTIME installation first with Internet enabled. If installed, Restart Kernel, then SETUP, pilot and resume. Do not Run All.\n',
        'Runtime must match baseline PyTorch 2.9.1 / CUDA build 12.6; preflight stops on mismatch.\n',
        'For a new session, restore the downloaded result ZIP into `/kaggle/working/rain_sensitivity_results` before resuming.\n',
        'Keep existing checkpoints and evaluation; never rerun a completed evaluation.\n'])]
    for source in (runtime_setup_cell(), setup, pilot, resume):
        cells.append(dict(cell_type='code', execution_count=None, metadata={}, outputs=[], source=source.splitlines(keepends=True)))
    for index,cell in enumerate(cells):cell['id']='rain-stage-'+str(index)
    return dict(nbformat=4, nbformat_minor=5, metadata=dict(kernelspec=dict(display_name='Python 3', language='python', name='python3')), cells=cells)


def main():
    parser = argparse.ArgumentParser(description=__doc__); sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare'); p.add_argument('--output', required=True); p.add_argument('--protocol', default='configs/development_rain_sensitivity_v1.json')
    p = sub.add_parser('audit-result'); p.add_argument('--archive',required=True);p.add_argument('--bundle',required=True);p.add_argument('--output',required=True)
    for command in ('preflight', 'train', 'evaluate'):
        p = sub.add_parser(command); p.add_argument('--bundle', required=True); p.add_argument('--output', required=True)
        if command == 'train': p.add_argument('--max-new-epochs', type=int, default=1)
    args = parser.parse_args()
    if args.command == 'prepare': result = prepare(args.output, args.protocol)
    elif args.command=='audit-result':result=audit_result(args.archive,args.bundle,args.output)
    else:
        try:
            result = (train(args.bundle, args.output, args.max_new_epochs) if args.command == 'train'
                      else globals()[args.command](args.bundle, args.output))
        finally:
            if Path(args.output).is_dir(): print('Snapshot archive:', archive(args.output), flush=True)
    print(json.dumps(result, indent=2))


if __name__ == '__main__': main()

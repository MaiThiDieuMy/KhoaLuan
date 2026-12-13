"""Progressive TCN training, epoch-boundary resume and locked prediction (Kaggle)."""
from __future__ import annotations
import importlib.metadata
import os
from pathlib import Path
import platform
import shutil
import sys
import time
import traceback

import numpy as np
import pandas as pd
import psutil
import torch

from weather_ai.phase2 import pipeline as base
from weather_ai.phase3.pipeline import EXPERIMENT, DATASET, FOLDER, CANONICAL, BUNDLE, REGISTRY, CODE, SPLITS
from training.weather_ai_baseline.experiment import require_kaggle, CheckpointPause
from training.weather_ai_phase3.model import ForecastTCN, ResearchTCNPredictor, contexts, loss_value, save_weights, load_weights, receptive_field, VERSION, CHANNELS, UNITS, LAT, LON


def architecture(trial, cfg):
    return dict(L=trial['L'], width=trial['width'], dilations=trial['dilations'],
        kernel_size=cfg['kernel_size'], dropout=cfg['dropout'], decoder_width=cfg['decoder_width'])


def environment(device):
    return dict(at=base.stamp(), python=sys.version, executable=sys.executable, platform=platform.platform(), command=sys.argv,
        packages={n: importlib.metadata.version(n) for n in ('torch', 'numpy', 'pandas', 'pyarrow', 'scipy', 'matplotlib', 'lightgbm', 'psutil')},
        torch_cuda=torch.version.cuda, cudnn=torch.backends.cudnn.version(), device=str(device),
        device_name=torch.cuda.get_device_name(0) if device.type == 'cuda' else platform.processor(),
        cpu_logical=os.cpu_count(), ram_total=psutil.virtual_memory().total, ram_available=psutil.virtual_memory().available,
        gpu_memory_total=torch.cuda.get_device_properties(0).total_memory if device.type == 'cuda' else None,
        deterministic_algorithms=True, tf32=False, amp=False, threads=torch.get_num_threads())


def configure(root, device):
    require_kaggle(); cfg = base.read(Path(root) / FOLDER / 'config.json')
    if torch.__version__.split('+')[0] != cfg['torch_version']: raise RuntimeError('Kaggle PyTorch profile differs')
    if device == 'cuda' and not torch.cuda.is_available(): raise RuntimeError('CUDA requested but not available; do not silently change device')
    os.environ['CUBLAS_WORKSPACE_CONFIG'] = ':4096:8'; torch.set_num_threads(cfg['threads'])
    torch.use_deterministic_algorithms(True); torch.backends.cudnn.benchmark = False; torch.backends.cudnn.deterministic = True
    torch.backends.cuda.matmul.allow_tf32 = False; torch.backends.cudnn.allow_tf32 = False
    # Verify requested device really executes the operations, not just driver visibility.
    probe=torch.nn.Conv1d(2,4,3).to(device)
    with torch.inference_mode():
        result=probe(torch.ones(1,2,8,device=device))
        if not torch.isfinite(result).all():raise RuntimeError('Torch device convolution probe failed')
    return cfg, torch.device(device)


class CanonicalBatches:
    """Exact Phase1 factorized states. Input slices never include future labels."""
    def __init__(self, root):
        root = Path(root); self.root = root
        self.states = np.load(root / CANONICAL / 'states.npy', mmap_mode='r', allow_pickle=False)
        self.hours = np.load(root / CANONICAL / 'valid_hour.npy', allow_pickle=False)
        self.qc = np.load(root / CANONICAL / 'qc.npy', mmap_mode='r', allow_pickle=False)
        self.normalization = base.read(root / CANONICAL / 'normalization.json')['L28_H60']

    def origins(self, split): return pd.read_parquet(self.root / BUNDLE / f'origins_{split}.parquet').origin_index.to_numpy()

    def batch(self, origins, history, device, targets=True):
        origins = np.asarray(origins, dtype=np.int64); idx = origins[:, None] - np.arange(history - 1, -1, -1)[None]
        if idx.min() < 0 or np.any(self.qc[idx]) or not np.all(self.hours[idx] == self.hours[origins, None] - np.arange(history - 1, -1, -1)[None] * 6): raise ValueError('Invalid past-only history')
        x = np.array(self.states[idx], dtype=np.float32); past, future = contexts(self.hours[origins], history)
        values = [torch.from_numpy(a).to(device) for a in (x, past, future)]
        if targets:
            future_idx = origins[:, None] + np.arange(1, 61)[None]
            if future_idx.max() >= len(self.hours) or np.any(self.qc[future_idx]): raise ValueError('Invalid future labels')
            values.append(torch.from_numpy(np.array(self.states[future_idx], dtype=np.float32)).to(device))
        return values


def _optimizer_save(optimizer, path):
    state = optimizer.state_dict(); tensors = {}; scalars = {}
    for key, values in state['state'].items():
        scalars[str(key)] = {}
        for name, value in values.items():
            if torch.is_tensor(value): tensors[f'{key}/{name}'] = value.detach().cpu().numpy()
            else: scalars[str(key)][name] = value
    np.savez(path / 'optimizer.npz', **tensors)
    base.write(path / 'optimizer.json', dict(param_groups=state['param_groups'], scalars=scalars))


def _optimizer_load(optimizer, path):
    meta = base.read(path / 'optimizer.json'); state = {int(k): v for k, v in meta['scalars'].items()}
    with np.load(path / 'optimizer.npz', allow_pickle=False) as arrays:
        for key in arrays.files:
            param, name = key.split('/')
            if name not in ('exp_avg', 'exp_avg_sq', 'step') or not np.isfinite(arrays[key]).all(): raise ValueError('Optimizer tensor contract')
            state[int(param)][name] = torch.from_numpy(arrays[key].copy())
    optimizer.load_state_dict(dict(state=state, param_groups=meta['param_groups']))


def _commits(trial):
    return sorted(p for p in trial.glob('epochs/e[0-9][0-9][0-9][0-9]') if (p / 'epoch_commit.json').is_file())


def evaluate_validation(model, data, origins, cfg, device, strategy='scaled_mse'):
    require_kaggle(); model.eval(); absolute = np.zeros(7); count = 0; objective_sum=0.;origin_count=0
    with torch.inference_mode():
        for k in range(0, len(origins), cfg['prediction_batch_origins']):
            x, past, future, y = data.batch(origins[k:k+cfg['prediction_batch_origins']], model.architecture['L'], device)
            p = model(x, past, future)
            if not torch.isfinite(p).all(): raise FloatingPointError('Nonfinite validation predictions')
            absolute += (p - y).abs().double().sum(dim=(0, 1, 3, 4)).cpu().numpy(); count += y.shape[0] * 60 * 18
            objective_sum+=float(loss_value(p,y,model.scale,strategy,cfg['loss_weights'],cfg['huber_delta']).cpu())*y.shape[0];origin_count+=y.shape[0]
    mae = absolute / count
    return float(np.mean(mae / data.normalization['scale'])), mae, objective_sum/origin_count


def train_one(root, out, trial_config, seed, data, cfg, device, budget):
    require_kaggle(); model_id = trial_config['trial_id'] + '_s' + str(seed); folder = out / 'trials' / model_id
    folder.mkdir(parents=True, exist_ok=True); status_path = folder / 'status.json'
    if status_path.is_file() and base.read(status_path)['status'] == 'COMPLETE':
        record=base.read(status_path)
        if record['architecture']!=architecture(trial_config,cfg) or record['seed']!=seed or base.sha(out/base.safe_name(record['weights']))!=record['weights_sha256']:
            raise ValueError('Completed trial source/weights changed')
        return record
    arch = architecture(trial_config, cfg); torch.manual_seed(seed); np.random.seed(seed)
    if device.type == 'cuda': torch.cuda.manual_seed_all(seed); torch.cuda.reset_peak_memory_stats()
    model = ForecastTCN(arch, data.normalization['mean'], data.normalization['scale']).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg['learning_rate'], weight_decay=cfg['weight_decay'], foreach=False)
    fingerprint = dict(torch=torch.__version__, cuda=torch.version.cuda, device=device.type,
        name=torch.cuda.get_device_name(0) if device.type == 'cuda' else platform.processor(), architecture=arch, seed=seed)
    committed = _commits(folder); curves = []; start = 0; best = float('inf'); bad = 0; best_epoch = 0; elapsed = 0.
    if committed:
        last = committed[-1]; progress = base.read(last / 'epoch_commit.json')
        if progress['fingerprint'] != fingerprint: raise ValueError('Resume device/library/architecture differs; new experiment required')
        for n, i in progress['files'].items():
            if base.sha(last / base.safe_name(n)) != i['sha256']: raise ValueError('Committed checkpoint damaged')
        load_weights(model, last / 'weights.npz'); _optimizer_load(optimizer, last)
        start = progress['epoch']; best = progress['best_score']; best_epoch = progress['best_epoch']; bad = progress['bad_epochs']; elapsed = progress['elapsed_seconds']
        curves = [base.read(p / 'epoch_commit.json')['curve'] for p in committed]
    train = data.origins('train'); val = data.origins('validation'); diagnostic = data.origins('train_diagnostic')
    try:
        for epoch in range(start + 1, cfg['max_epochs'] + 1):
            if bad >= cfg['early_stopping_patience']: break
            if budget[0] is not None and budget[0] <= 0: raise CheckpointPause('Committed epoch budget reached; no scientific scope dropped')
            tick = time.perf_counter(); torch.manual_seed(seed + epoch)
            if device.type == 'cuda': torch.cuda.manual_seed_all(seed + epoch)
            order = np.random.default_rng(seed + epoch).permutation(train); losses = []; norms = []; zero = []; model.train()
            for k in range(0, len(order), cfg['batch_origins']):
                ids = order[k:k+cfg['batch_origins']]; x, past, future, y = data.batch(ids, arch['L'], device)
                optimizer.zero_grad(set_to_none=True); p = model(x, past, future)
                loss = loss_value(p, y, model.scale, trial_config['loss'], cfg['loss_weights'], cfg['huber_delta'])
                if not torch.isfinite(loss): raise FloatingPointError('Nonfinite training loss')
                loss.backward(); norm = torch.nn.utils.clip_grad_norm_(model.parameters(), cfg['gradient_clip_norm'], error_if_nonfinite=True)
                gradients = [v.grad for v in model.parameters() if v.grad is not None]
                zero.append(sum(int(torch.count_nonzero(g) == 0) for g in gradients) / len(gradients))
                optimizer.step(); losses.append((float(loss.detach().cpu()), len(ids))); norms.append(float(norm))
            score, val_mae, val_objective = evaluate_validation(model, data, val, cfg, device,trial_config['loss'])
            train_score, train_mae, train_objective = evaluate_validation(model, data, diagnostic, cfg, device,trial_config['loss'])
            if score < best - cfg['minimum_validation_improvement']: best = score; best_epoch = epoch; bad = 0
            else: bad += 1
            seconds = time.perf_counter() - tick; elapsed += seconds
            row = dict(model=model_id, epoch=epoch, train_objective=float(np.average([a for a, _ in losses], weights=[b for _, b in losses])),
                loss_strategy=trial_config['loss'], train_diagnostic_scaled_MAE=train_score, validation_scaled_MAE=score,
                train_diagnostic_objective=train_objective,validation_objective=val_objective,
                train_diagnostic_origins=len(diagnostic), validation_origins=len(val), training_origins=len(train),
                gradient_norm_min=min(norms), gradient_norm_mean=float(np.mean(norms)), gradient_norm_max=max(norms),
                near_zero_gradient_steps=int(np.sum(np.asarray(norms) < cfg['near_zero_gradient_diagnostic'])),
                zero_gradient_tensor_fraction=float(np.mean(zero)), gradient_steps=len(norms), seconds=seconds,
                max_gpu_allocated_bytes=int(torch.cuda.max_memory_allocated()) if device.type == 'cuda' else None,
                process_rss_bytes=psutil.Process().memory_info().rss, status='VERIFIED')
            row.update({f'validation_MAE_{name}': float(v) for name, v in zip(CHANNELS, val_mae)})
            row.update({f'train_diagnostic_MAE_{name}': float(v) for name, v in zip(CHANNELS, train_mae)})
            # One directory rename commits weights, optimizer, curve and progress together.
            epochs = folder / 'epochs'; epochs.mkdir(exist_ok=True); partial = epochs / f'e{epoch:04d}.partial_{time.time_ns()}'; partial.mkdir()
            save_weights(model, partial / 'weights.npz'); _optimizer_save(optimizer, partial)
            base.write(partial / 'epoch_commit.json', dict(epoch=epoch, best_score=best, best_epoch=best_epoch,
                bad_epochs=bad, fingerprint=fingerprint, elapsed_seconds=elapsed, curve=row, files=base.files(partial)))
            partial.rename(epochs / f'e{epoch:04d}'); curves.append(row)
            pd.DataFrame(curves).to_csv(folder / 'learning_curves.csv', index=False)
            base.write(status_path, dict(status='INCOMPLETE', model_id=model_id, last_completed_epoch=epoch))
            if budget[0] is not None: budget[0] -= 1
            print(model_id, 'epoch', epoch, 'val', score, 'grad', row['gradient_norm_mean'], flush=True)
        if not best_epoch: raise ValueError('No committed successful epoch')
        weights = folder / 'best_weights.npz'; shutil.copy2(folder / f'epochs/e{best_epoch:04d}/weights.npz', weights)
        record = dict(status='COMPLETE', model_id=model_id, trial_id=trial_config['trial_id'], family=trial_config['family'], seed=seed,
            architecture=arch, loss=trial_config['loss'], best_epoch=best_epoch, epochs=len(curves), validation_score=best,
            parameters=sum(p.numel() for p in model.parameters() if p.requires_grad),
            receptive_field=receptive_field(cfg['kernel_size'], arch['dilations']), seconds=elapsed,
            weights=weights.relative_to(out).as_posix(), weights_sha256=base.sha(weights), model_bytes=weights.stat().st_size,
            training_origins=len(train), output_values_per_origin=60*7*18, seed_selection='fixed; never test')
        base.write(status_path, record); return record
    except CheckpointPause: raise
    except BaseException:
        failure = dict(status='FAILED', at=base.stamp(), model_id=model_id, traceback=traceback.format_exc(), last_committed_epochs=len(_commits(folder)))
        failures = folder / 'failures'; failures.mkdir(exist_ok=True); base.write(failures / f'{time.time_ns()}.json', failure)
        base.write(status_path, failure); raise


def smoke_training(root, out, cfg, device):
    require_kaggle(); done = out / 'smoke_training/verification.json'
    if done.is_file(): return base.read(done)
    data = CanonicalBatches(root); ids = data.origins('train')[:cfg['smoke']['train_origins']]
    torch.manual_seed(cfg['seed']); trial = cfg['trials'][4]; arch = architecture(trial, cfg)
    model = ForecastTCN(arch, data.normalization['mean'], data.normalization['scale']).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg['learning_rate'], foreach=False); rows = []
    for epoch in range(1, cfg['smoke']['epochs'] + 1):
        x, past, future, y = data.batch(ids, arch['L'], device); opt.zero_grad(set_to_none=True)
        pred = model(x, past, future); loss = loss_value(pred, y, model.scale, 'scaled_mse', cfg['loss_weights'])
        if pred.shape != (len(ids), 60, 7, 6, 3) or not torch.isfinite(loss): raise ValueError('Kaggle smoke shape/loss')
        loss.backward(); norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True); opt.step()
        rows.append(dict(epoch=epoch, loss=float(loss.detach().cpu()), gradient_norm=float(norm), train_origins=len(ids),
            scope='engineering smoke, train-only; not scientific performance'))
    done.parent.mkdir(parents=True, exist_ok=True); pd.DataFrame(rows).to_csv(done.parent / 'smoke_curves.csv', index=False)
    base.write(done, dict(status='VERIFIED', train_indices=ids.tolist(), epochs=len(rows), shape=list(pred.shape),
        scientific_results=False, validation_used=False, test_used=False)); return base.read(done)


def train(root, device_name='cpu', max_new_epochs=None):
    require_kaggle(); root = Path(root); cfg, device = configure(root, device_name)
    if max_new_epochs is not None and max_new_epochs < 1: raise ValueError('Epoch budget must be positive')
    out = root / 'reports/weather_ai/phase3' / EXPERIMENT; out.mkdir(parents=True, exist_ok=True)
    lock = dict(config_sha256=base.sha(root / FOLDER / 'config.json'), code_sha256={n: base.sha(root / n) for n in CODE},
        frozen_registry_sha256=base.sha(root / REGISTRY), input_manifest_sha256=base.sha(root / 'dataset_upload_manifest.json'), test_used_for_selection=False)
    if (out / 'protocol_lock.json').is_file() and base.read(out / 'protocol_lock.json') != lock: raise ValueError('Resume source/config/input changed')
    base.write(out / 'protocol_lock.json', lock)
    if (out / 'training_complete.json').is_file(): return out
    for d in ('trials', 'models/weights', 'predictions', 'sources', 'figures', 'failures'): (out / d).mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / FOLDER / 'config.json', out / 'config.json')
    env = environment(device)
    if not (out / 'environment.json').is_file(): base.write(out / 'environment.json', env)
    session = out / 'sources/session_environments'; session.mkdir(exist_ok=True); base.write(session / f'{time.time_ns()}.json', env)
    base.write(out / 'RUN_INCOMPLETE.json', dict(status='INCOMPLETE', stage='training'))
    smoke_training(root, out, cfg, device); data = CanonicalBatches(root); budget = [max_new_epochs]; records = []
    for trial in cfg['trials']:
        records.append(train_one(root, out, trial, cfg['seed'], data, cfg, device, budget))
        pd.DataFrame([{k: v for k, v in r.items() if k != 'architecture'} for r in records]).to_csv(out / 'trial_registry.csv', index=False)
    selected = min(records, key=lambda r: (r['validation_score'], r['trial_id']))
    selection = dict(status='ARCHITECTURE_SELECTED_BY_VALIDATION', trial_id=selected['trial_id'], seed=cfg['seed'],
        selection_metric=cfg['selection'], test_used_for_selection=False, candidates=[dict(trial_id=r['trial_id'], score=r['validation_score']) for r in records])
    if (out / 'architecture_selection.json').is_file() and base.read(out / 'architecture_selection.json') != selection: raise ValueError('Selection changed on resume')
    base.write(out / 'architecture_selection.json', selection)
    selected_config = next(t for t in cfg['trials'] if t['trial_id'] == selected['trial_id'])
    for seed in cfg['repetition_seeds'][1:]:
        records.append(train_one(root, out, selected_config, seed, data, cfg, device, budget))
        pd.DataFrame([{k: v for k, v in r.items() if k != 'architecture'} for r in records]).to_csv(out / 'trial_registry.csv', index=False)
    if len(records) != cfg['scientific_fits'] or any(r['status'] != 'COMPLETE' for r in records): raise ValueError('Scientific scope incomplete')
    models = {}
    for r in records:
        dest = out / 'models/weights' / (r['model_id'] + '.npz'); shutil.copy2(out / r['weights'], dest)
        models[r['model_id']] = dict(architecture=r['architecture'], weights=dest.relative_to(out / 'models').as_posix(),
            sha256=base.sha(dest), parameters=r['parameters'], receptive_field=r['receptive_field'], seed=r['seed'],
            trial_id=r['trial_id'], model_version=EXPERIMENT + '__' + r['model_id'], best_epoch=r['best_epoch'])
    ids = [selected['trial_id'] + '_s' + str(s) for s in cfg['repetition_seeds']]
    base.write(out / 'models/model_registry.json', dict(experiment_id=EXPERIMENT, dataset=DATASET, models=models,
        selected_seed_ids=ids, point_ensemble='TCN_ensemble', ensemble_rule='arithmetic mean of all three predeclared seeds; not calibrated atmospheric probabilities'))
    base.write(out / 'models/inference_contract.json', dict(experiment_id=EXPERIMENT, dataset=DATASET, model_version=VERSION,
        model_source_sha256=base.sha(Path(__file__).with_name('model.py')), channels=list(CHANNELS), units=list(UNITS),
        latitude=LAT.tolist(), longitude=LON.tolist(), input_shape='[L,7,6,3], oldest to origin', output_shape=[60,7,6,3],
        timestep_hours=6, horizons=cfg['horizons'], interval='instant first4; complete (valid-6h,valid] last3',
        mean=data.normalization['mean'], scale=data.normalization['scale'], normalization_source='Phase1 L28_H60 train X only',
        operational_compatibility='NOT_AVAILABLE', spatial_encoder=False, probabilistic_head=False,
        fixture_normalized_atol=cfg['fixture_normalized_atol'], fixture_rtol=cfg['fixture_rtol'], libraries=env['packages'],
        supported_fixture_torch=cfg['local_fixture_torch'], serialization='NPZ tensors only; allow_pickle=False; trusted local architecture'))
    final_lock = dict(status='LOCKED_BEFORE_TEST', architecture_selection=selection, selected_seed_ids=ids,
        registry_sha256=base.sha(out / 'models/model_registry.json'), trial_registry_sha256=base.sha(out / 'trial_registry.csv'),
        test_used_for_selection=False, protocol=lock)
    if (out / 'selection_lock.json').is_file() and base.read(out / 'selection_lock.json') != final_lock: raise ValueError('Final model selection changed')
    base.write(out / 'selection_lock.json', final_lock)
    curves = pd.concat([pd.read_csv(out / 'trials' / r['model_id'] / 'learning_curves.csv') for r in records], ignore_index=True)
    curves.to_csv(out / 'learning_curves.csv', index=False)
    base.write(out / 'training_complete.json', dict(status='VERIFIED', scientific_fits=len(records), smoke_excluded=True, seeds=cfg['repetition_seeds'], test_used=False))
    return out


def predict(root, device_name='cpu'):
    require_kaggle(); root = Path(root); cfg, device = configure(root, device_name)
    out = root / 'reports/weather_ai/phase3' / EXPERIMENT
    if base.read(out / 'training_complete.json')['scientific_fits'] != cfg['scientific_fits']: raise ValueError('Incomplete training')
    if base.read(out / 'selection_lock.json')['test_used_for_selection']: raise ValueError('Selection leakage')
    if (out / 'predictions_lock.json').is_file():
        for n, h in base.read(out / 'predictions_lock.json')['sha256'].items():
            if base.sha(out / n) != h: raise ValueError('Locked predictions changed')
        return out
    data = CanonicalBatches(root); registry = base.read(out / 'models/model_registry.json'); models = registry['models']
    base.write(out / 'RUN_INCOMPLETE.json', dict(status='INCOMPLETE', stage='locked_prediction'))
    for split in SPLITS:
        ids = data.origins(split); shutil.copy2(root / BUNDLE / f'origins_{split}.parquet', out / f'predictions/origins_{split}.parquet')
        for model_id, record in models.items():
            model = ForecastTCN(record['architecture'], data.normalization['mean'], data.normalization['scale'])
            load_weights(model, out / 'models' / record['weights'], record['sha256']); model.to(device).eval()
            path = out / f'predictions/{model_id}__{split}.npy'
            if path.is_file():
                # Only fully committed prediction files are reusable after interruption.
                pin = path.with_suffix('.json')
                if pin.is_file() and base.read(pin)['sha256'] == base.sha(path): continue
                raise ValueError('Uncommitted prediction file; resume from an intact checkpoint/new run, do not silently overwrite')
            temp = path.with_suffix('.partial'); values = np.lib.format.open_memmap(temp, mode='w+', dtype='float32', shape=(len(ids),60,7,18))
            with torch.inference_mode():
                for k in range(0, len(ids), cfg['prediction_batch_origins']):
                    x, past, future = data.batch(ids[k:k+cfg['prediction_batch_origins']], record['architecture']['L'], device, targets=False)
                    p = model(x,past,future).cpu().numpy().reshape(-1,60,7,18)
                    if not np.isfinite(p).all(): raise FloatingPointError('Nonfinite prediction')
                    values[k:k+len(p)] = p
            values.flush(); del values; temp.replace(path); base.write(path.with_suffix('.json'),dict(sha256=base.sha(path), selection_lock_sha256=base.sha(out / 'selection_lock.json')))
        ensemble = out / f'predictions/TCN_ensemble__{split}.npy'
        arrays = [np.load(out / f'predictions/{name}__{split}.npy', mmap_mode='r', allow_pickle=False) for name in registry['selected_seed_ids']]
        values = np.lib.format.open_memmap(ensemble, mode='w+', dtype='float32', shape=arrays[0].shape)
        for k in range(0,len(ids),64): values[k:k+64] = np.mean([a[k:k+64] for a in arrays],axis=0,dtype=np.float64).astype(np.float32)
        values.flush(); del values
        print('Prediction committed', split, len(models), '+ fixed seed mean', flush=True)
    i = data.origins('validation')[0]; np.savez(out / 'models/smoke_input.npz', states=np.array(data.states[i-27:i+1]),
        valid_hours=data.hours[i-27:i+1], qc=np.array(data.qc[i-27:i+1]))
    np.savez(out / 'models/smoke_expected.npz', **{n:np.load(out / f'predictions/{n}__validation.npy',mmap_mode='r')[0].reshape(60,7,6,3) for n in list(models)+['TCN_ensemble']})
    base.write(out / 'models/smoke_verification.json', smoke(out))
    base.write(out / 'predictions_lock.json',dict(status='LOCKED',selection_lock_sha256=base.sha(out / 'selection_lock.json'),
        sha256={p.relative_to(out).as_posix():base.sha(p) for p in sorted((out / 'predictions').glob('*')) if p.is_file()},
        test_generation='one locked configuration; deterministic metric replay only, never iterative selection'))
    return out


def smoke(out):
    out=Path(out); registry=base.read(out / 'models/model_registry.json'); c=base.read(out / 'models/inference_contract.json')
    if torch.__version__.split('+')[0] not in c['supported_fixture_torch']: raise ValueError('Unverified local fixture PyTorch version')
    rows=[]; predictions={}; scale=np.asarray(c['scale'])[None,:,None,None]
    with np.load(out / 'models/smoke_input.npz',allow_pickle=False) as f, np.load(out / 'models/smoke_expected.npz',allow_pickle=False) as expected:
        for name,record in registry['models'].items():
            l=record['architecture']['L']; a=ResearchTCNPredictor(out,name)
            pred=a.predict(f['states'][-l:],f['valid_hours'][-l:],channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],qc=f['qc'][-l:],source='ERA5_final_compatible_6h')
            if pred.shape!=(60,7,6,3) or not np.allclose(pred/scale,expected[name]/scale,atol=c['fixture_normalized_atol'],rtol=c['fixture_rtol']): raise ValueError('Saved-weight fixture '+name)
            predictions[name]=pred;rows.append(dict(model=name,values=pred.size,max_normalized_abs_difference=float(np.max(np.abs(pred-expected[name])/scale))))
        mean=np.mean([predictions[n] for n in registry['selected_seed_ids']],axis=0)
        if not np.allclose(mean/scale,expected['TCN_ensemble']/scale,atol=c['fixture_normalized_atol'],rtol=c['fixture_rtol']): raise ValueError('Seed mean fixture')
    return dict(status='VERIFIED',values=sum(r['values'] for r in rows),models=len(rows),differences=rows,
        scope='single canonical validation origin per model; no operational availability or skill assertion')

"""Read-only frozen-final transfer. No estimator fitting or model selection API."""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
import hashlib
import os
import time

import numpy as np
import pandas as pd

from training.weather_ai_correction import experiment as frozen

CHANNELS = frozen.CHANNELS
UNITS = frozen.UNITS
BASES = ['B2_selected', 'TCN_ensemble']
ALIASES = dict(zip(BASES, frozen.BASES))
ARMS = ['C0', 'C1', 'C2', 'C3']
ROLES = ['diagnostic_2024', 'historical_exploratory_2025_2026']
GROUPS = frozen.GROUPS
STREAMS = [f'{b}__{a}' for b in BASES for a in ARMS] + ['DailyPersistence', 'Climatology']


def require_kaggle(root):
    if not (os.environ.get('KAGGLE_KERNEL_RUN_TYPE') and Path('/kaggle/input').is_dir()
            and Path(root).resolve().is_relative_to(Path('/kaggle/working'))):
        raise RuntimeError('Full scientific execution is Kaggle-only; local supports packaging and small fixtures')


def execution_budget():
    if time.time()>=float(os.environ.get('WEATHER_AI_SESSION_DEADLINE',time.time()+3600)):
        raise frozen.Pause('Session deadline; checkpoint and resume unchanged scope')


def identity(hours):
    a = np.asarray(hours)
    if a.ndim != 1 or a.dtype.kind not in 'iu' or not len(a) or int(a.max()) > np.iinfo(np.int64).max:
        raise ValueError('Invalid integer UTC origins')
    a = a.astype('<i8')
    if np.any(a % 6) or np.any(np.diff(a) <= 0):
        raise ValueError('Unsorted, duplicate or off-clock origins')
    return hashlib.sha256(a.tobytes()).hexdigest()


def feature_names():
    return frozen.names(28)


def feature_matrix(states, hours, frame, own, schema):
    """Independent adapter, checked numerically against the frozen 5B generator."""
    if (schema['channels'] != CHANNELS or schema['units'] != UNITS or schema['timestep_hours'] != 6
            or not np.array_equal(np.repeat(schema['latitude'], 3), frozen.LAT)
            or not np.array_equal(np.tile(schema['longitude'], 6), frozen.LON)):
        raise ValueError('Feature physical units/grid/channel contract')
    if set(frame.columns) != {'origin_hour', 'lead_step', 'grid'}:
        raise ValueError('Only known identity keys are allowed, never reference/observed future')
    for c in frame:
        if frame[c].dtype.kind not in 'iu':
            raise ValueError('Integer identity keys required')
    oh, lead, grid = [frame[c].to_numpy(dtype=np.int64) for c in ['origin_hour', 'lead_step', 'grid']]
    if np.any((lead < 1) | (lead > 60)) or np.any((grid < 0) | (grid >= 18)):
        raise ValueError('Lead/grid bounds')
    ix = pd.Index(hours).get_indexer(oh)[:, None] - np.arange(28)
    if ix.min() < 0 or not np.array_equal(hours[ix], oh[:, None] - np.arange(28)*6):
        raise ValueError('Missing origin/history or temporal gap')
    hist = states[ix, :, grid[:, None]]
    own = np.asarray(own)
    if own.shape != (len(frame),):
        raise ValueError('Own physical forecast alignment')
    pieces = [own[:, None], hist.reshape(len(frame), 196)]
    pieces += [fn(hist, axis=1) for fn in [np.mean, np.min, np.max, np.std]]
    pieces += [np.column_stack([frozen.LAT[grid], frozen.LON[grid], lead*6, np.log1p(lead*6)])]
    for h in [oh, oh + lead*6]:
        dt = pd.to_datetime(h*3600, unit='s', utc=True)
        a = 2*np.pi*((dt.dayofyear.to_numpy()-1)+dt.hour.to_numpy()/24)/np.where(dt.is_leap_year, 366, 365)
        d = 2*np.pi*dt.hour.to_numpy()/24
        pieces.append(np.column_stack([np.sin(a), np.cos(a), np.sin(d), np.cos(d)]))
    x = np.concatenate(pieces, axis=1).astype(np.float32)
    if x.shape != (len(frame), 237) or not np.isfinite(x).all():
        raise ValueError('Invalid feature values/shape')
    return x


class FinalTransferView:
    """mmap reads only; reference accessor cannot enter the feature path."""
    def __init__(self, root):
        self.root = Path(root)
        self.stack = ExitStack()
        self.schema = frozen.read(self.root/'inputs/canonical/schema.json')
        self.hours = self.load('inputs/canonical/valid_hour.npy')
        self.states = self.load('inputs/canonical/states.npy')
        self.flat = self.states.reshape(len(self.hours), 7, 18)
        self.qc = self.load('inputs/canonical/qc.npy')
        self.origins = {r: self.load(f'inputs/final/{r}/origin_hour.npy') for r in ROLES}
        for r, n in zip(ROLES, [1404, 2124]):
            identity(self.origins[r])
            if len(self.origins[r]) != n:
                raise ValueError('Exact locked cohort count')
        if self.origins[ROLES[0]][-1]+360 >= self.origins[ROLES[1]][0]:
            raise ValueError('Role labels overlap')
        self.bindings = frozen.read(self.root/'inputs/bindings.json')
        self.cache = {}

    def load(self, path):
        return self.stack.enter_context(frozen.mapped(self.root/path))

    def array(self, role, name):
        key = role, name
        if key not in self.cache:
            self.cache[key] = self.load(f'inputs/final/{role}/{name}.npy')
        a = self.cache[key]
        if a.shape != (len(self.origins[role]), 60, 7, 18):
            raise ValueError('Exact grid/lead/target/origin shape')
        if a.dtype != (np.float64 if name == 'reference' else np.float32):
            raise ValueError('Cache dtype contract')
        return a

    def check_windows(self, oh):
        ix = pd.Index(self.hours).get_indexer(oh)
        wi = ix[:, None] + np.arange(-27, 61)
        if (wi.min() < 0 or wi.max() >= len(self.hours) or
                not np.array_equal(self.hours[wi], np.asarray(oh)[:, None]+np.arange(-27, 61)*6)
                or np.any(self.qc[wi]) or not np.isfinite(self.flat[wi]).all()):
            raise ValueError('Missing/gap/QC history or labels; no imputation')
        return ix

    def reference(self, oh):
        ix = self.check_windows(oh)
        return self.flat[ix[:, None]+np.arange(1, 61)]

    def features(self, oh, own, target):
        keys = frozen.case_keys(oh)
        values = np.asarray(own[:, :, target]).reshape(-1)
        return feature_matrix(self.flat, self.hours, keys, values, self.schema)

    def close(self):
        self.cache.clear()
        self.stack.close()

    def __enter__(self): return self
    def __exit__(self, *args): self.close()


class FrozenCorrector:
    def __init__(self, root, base):
        import lightgbm as lgb
        self.root, self.base, self.models = Path(root), base, []
        for target in CHANNELS:
            folder = self.root/f'inputs/correction/models/{ALIASES[base]}/M3_l1/{target}'
            receipt = frozen.read(folder/'receipt.json')
            if (receipt['features'] != feature_names() or receipt['model_sha256'] != frozen.sha(folder/'model.txt')
                    or receipt['objective'] != 'regression_l1' or receipt['audit_access']):
                raise ValueError('Frozen correction identity/semantics')
            model = lgb.Booster(model_file=str(folder/'model.txt'))
            if model.feature_name() != feature_names() or model.num_trees() != receipt['best_iteration']:
                raise ValueError('Frozen selected stopping iteration/header')
            self.models.append(model)

    def predict(self, view, oh, values, timings=None):
        keys = frozen.case_keys(oh)
        result = np.asarray(values, dtype=np.float64).copy()
        for c, model in enumerate(self.models):
            own = values[:, :, c].reshape(-1)
            delta = np.empty(len(keys))
            for j in range(0, len(keys), 8192):
                f = keys.iloc[j:j+8192]
                t = time.perf_counter()
                x = feature_matrix(view.flat, view.hours, f, own[j:j+len(f)], view.schema)
                middle = time.perf_counter()
                delta[j:j+len(f)] = model.predict(x, num_threads=4)
                if timings is not None:
                    timings.append(dict(base=self.base, target=CHANNELS[c], rows=len(f),
                                        feature_seconds=middle-t, predict_seconds=time.perf_counter()-middle))
            result[:, :, c] += delta.reshape(len(oh), 60, 18)
        if not np.isfinite(result).all():
            raise ValueError('Nonfinite residual output')
        return result


def corrected_arms(raw, m0):
    # Project float64 parent BEFORE storage, exactly as frozen Phase5B did.
    return {'C0': np.asarray(m0, dtype=np.float32), 'C1': frozen.project(raw).astype(np.float32),
            'C2': np.asarray(raw, dtype=np.float32), 'C3': frozen.project(m0).astype(np.float32)}


def check_projection(c0, c1, c2, c3):
    if not np.array_equal(c1, frozen.project(c2)) or not np.array_equal(c3, frozen.project(c0)):
        raise ValueError('Physical projection identity failed')


def seed_mean(seeds):
    if len(seeds) != 3 or any(a.shape != seeds[0].shape for a in seeds):
        raise ValueError('Exactly three aligned optimization seeds required')
    # Match original Phase3 accumulator dtype/order, checked at preparation.
    return np.mean(np.stack([np.asarray(a, dtype=np.float64) for a in seeds]), axis=0).astype(np.float32)


def probe(view, oh, values):
    keys = pd.DataFrame(dict(origin_hour=np.repeat(int(oh), 4), lead_step=[1, 4, 28, 60], grid=[0, 5, 12, 17]))
    xs = []
    for c in range(7):
        own = values[0, keys.lead_step.to_numpy()-1, c, keys.grid.to_numpy()]
        x = feature_matrix(view.flat, view.hours, keys, own, view.schema)
        expected = frozen.features(view.flat, view.hours, keys, own, 28)
        if not np.array_equal(x, expected):
            raise ValueError('237-feature semantics differ from frozen Phase5B')
        xs.append(x)
    return np.stack(xs)

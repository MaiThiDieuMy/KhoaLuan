"""Own-grid causal multivariate TCN and pickle-free NPZ inference contract.

Local use is limited to tiny software fixtures or saved-weight smoke inference.
Weather-data training/evaluation are guarded in experiment/evaluation modules.
"""
from pathlib import Path
import hashlib
import json
import zipfile

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.nn import functional as F

CHANNELS = ('2t', '2d', '10u', '10v', 'tp', 'ssr', 'str')
UNITS = ('K', 'K', 'm s-1', 'm s-1', 'mm/6h', 'J m-2/6h', 'J m-2/6h')
LAT = np.array([14.75, 14.5, 14.25, 14., 13.75, 13.5])
LON = np.array([108.75, 109., 109.25])
VERSION = 'own_grid_causal_tcn_v1'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for b in iter(lambda: stream.read(4 * 1024 ** 2), b''): h.update(b)
    return h.hexdigest()


def calendar(hours):
    a = np.asarray(hours); dt = pd.to_datetime(a.ravel() * 3600, unit='s', utc=True)
    year = 2 * np.pi * ((dt.dayofyear.to_numpy() - 1) + dt.hour.to_numpy() / 24) / np.where(dt.is_leap_year, 366, 365)
    day = 2 * np.pi * dt.hour.to_numpy() / 24
    return np.stack([np.sin(year), np.cos(year), np.sin(day), np.cos(day)], axis=-1).reshape(*a.shape, 4).astype(np.float32)


def contexts(origins, history):
    origins = np.asarray(origins, dtype=np.int64)
    past = calendar(origins[:, None] - np.arange(history - 1, -1, -1)[None, :] * 6)
    lead = np.arange(1, 61); future = origins[:, None] + lead[None, :] * 6
    cyc = calendar(future)
    result = np.empty((len(origins), 60, 18, 8), dtype=np.float32)
    # Coordinates normalized by this fixed grid extent, never fitted on test.
    result[..., 0] = (np.repeat(LAT, 3) - 14.125) / .625
    result[..., 1] = (np.tile(LON, 6) - 109.) / .25
    result[..., 2] = lead[None, :, None] / 60
    result[..., 3] = np.log1p(lead * 6)[None, :, None] / np.log1p(360)
    result[..., 4:] = cyc[:, :, None, :]
    return past, result


def receptive_field(kernel, dilations):
    return 1 + 2 * (kernel - 1) * sum(dilations)


class CausalConv(nn.Conv1d):
    def forward(self, x):
        return super().forward(F.pad(x, (self.dilation[0] * (self.kernel_size[0] - 1), 0)))


class TimewiseLayerNorm(nn.Module):
    def __init__(self, width):
        super().__init__(); self.norm = nn.LayerNorm(width)

    def forward(self, x):
        return self.norm(x.transpose(1, 2)).transpose(1, 2)


class ResidualBlock(nn.Module):
    def __init__(self, inputs, width, kernel, dilation, dropout):
        super().__init__()
        self.layers = nn.Sequential(CausalConv(inputs, width, kernel, dilation=dilation), TimewiseLayerNorm(width),
            nn.ReLU(), nn.Dropout(dropout), CausalConv(width, width, kernel, dilation=dilation),
            TimewiseLayerNorm(width), nn.ReLU(), nn.Dropout(dropout))
        self.skip = nn.Conv1d(inputs, width, 1) if inputs != width else nn.Identity()

    def forward(self, x): return F.relu(self.layers(x) + self.skip(x))


class ForecastTCN(nn.Module):
    def __init__(self, architecture, mean, scale):
        super().__init__(); self.architecture = architecture
        width = architecture['width']; layers = []; inputs = 11
        if architecture['L'] not in (4, 8, 28) or not architecture['dilations'] or min(architecture['dilations']) < 1:
            raise ValueError('Unsupported architecture')
        for dilation in architecture['dilations']:
            layers.append(ResidualBlock(inputs, width, architecture['kernel_size'], dilation, architecture['dropout'])); inputs = width
        self.encoder = nn.Sequential(*layers)
        self.decoder = nn.Sequential(nn.Linear(width + 8, architecture['decoder_width']), nn.ReLU(), nn.Linear(architecture['decoder_width'], 7))
        self.register_buffer('mean', torch.as_tensor(mean, dtype=torch.float32))
        self.register_buffer('scale', torch.as_tensor(scale, dtype=torch.float32))
        if self.mean.shape != (7,) or self.scale.shape != (7,) or not torch.isfinite(self.mean).all() or not torch.isfinite(self.scale).all() or (self.scale <= 0).any():
            raise ValueError('Train scaler')
        # Bias from train statistics only; no future/test climatology.
        with torch.no_grad():
            bias = self.decoder[-1].bias; bias.zero_()
            for c in (4, 5):
                ratio = max(float(self.mean[c] / self.scale[c]), 1e-6)
                bias[c] = float(np.log(np.expm1(ratio))) if ratio < 20 else ratio

    def forward(self, physical, past_calendar, future_context):
        b, l = physical.shape[:2]
        if physical.shape != (b, self.architecture['L'], 7, 6, 3) or past_calendar.shape != (b, l, 4) or future_context.shape != (b, 60, 18, 8):
            raise ValueError('TCN tensor layout')
        normalized = (physical - self.mean[None, None, :, None, None]) / self.scale[None, None, :, None, None]
        x = normalized.reshape(b, l, 7, 18).permute(0, 3, 2, 1).reshape(b * 18, 7, l)
        cal = past_calendar[:, None, :, :].expand(b, 18, l, 4).reshape(b * 18, l, 4).transpose(1, 2)
        h = self.encoder(torch.cat([x, cal], dim=1))[:, :, -1].reshape(b, 18, -1)
        raw = self.decoder(torch.cat([h[:, None].expand(-1, 60, -1, -1), future_context], dim=-1))
        pieces = [F.softplus(raw[..., c]) * self.scale[c] if c in (4, 5) else raw[..., c] * self.scale[c] + self.mean[c] for c in range(7)]
        return torch.stack(pieces, dim=2).reshape(b, 60, 7, 6, 3)


def loss_value(prediction, reference, scale, strategy, weights, delta=1.):
    residual = (prediction - reference) / scale[None, None, :, None, None]
    weight = torch.as_tensor(weights, device=residual.device, dtype=residual.dtype).clone()
    if strategy == 'scaled_mse_rain2': weight[4] *= 2
    if strategy in ('scaled_mse', 'scaled_mse_rain2'): values = residual.square()
    elif strategy == 'scaled_huber': values = F.huber_loss(residual, torch.zeros_like(residual), reduction='none', delta=delta)
    else: raise ValueError('Loss strategy')
    per_channel = values.mean(dim=(0, 1, 3, 4))
    return (per_channel * weight).sum() / weight.sum()


def save_weights(model, path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix('.partial')
    with tmp.open('wb') as stream:
        np.savez(stream, **{k: v.detach().cpu().numpy() for k, v in model.state_dict().items()})
    tmp.replace(path)


def load_weights(model, path, expected_sha=None):
    if expected_sha and sha(path) != expected_sha: raise ValueError('Weight checksum')
    expected = model.state_dict()
    with zipfile.ZipFile(path) as z:
        if len(z.namelist()) != len(set(z.namelist())) or sum(i.file_size for i in z.infolist()) > 128 * 1024 ** 2:
            raise ValueError('Weight archive bounds')
    with np.load(path, allow_pickle=False) as f:
        if set(f.files) != set(expected): raise ValueError('Weight key schema')
        values = {}
        for k, reference in expected.items():
            a = f[k]
            if a.shape != tuple(reference.shape) or a.dtype != reference.cpu().numpy().dtype or not np.isfinite(a).all():
                raise ValueError('Weight tensor schema: ' + k)
            if k in ('mean','scale') and not np.array_equal(a,reference.cpu().numpy()):
                raise ValueError('Weight preprocessing buffer differs from train contract: ' + k)
            values[k] = torch.from_numpy(a.copy())
    model.load_state_dict(values, strict=True)
    return model


class ResearchTCNPredictor:
    def __init__(self, directory, model_id, device='cpu'):
        directory = Path(directory)
        self.root = directory / 'models' if (directory / 'models/inference_contract.json').is_file() else directory
        self.contract = json.loads((self.root / 'inference_contract.json').read_text(encoding='utf-8'))
        registry = json.loads((self.root / 'model_registry.json').read_text(encoding='utf-8'))
        c = self.contract
        if c['model_version'] != VERSION or c['model_source_sha256'] != sha(__file__) or c['operational_compatibility'] != 'NOT_AVAILABLE':
            raise ValueError('Inference architecture/source contract')
        self.record = registry['models'][model_id]; self.device = torch.device(device)
        self.model = ForecastTCN(self.record['architecture'], c['mean'], c['scale'])
        f = (self.root / self.record['weights']).resolve()
        if not f.is_relative_to(self.root.resolve()): raise ValueError('Weight path')
        load_weights(self.model, f, self.record['sha256']); self.model.to(self.device).eval()

    def predict(self, states, valid_hours, *, channels, units, latitude, longitude, qc, source, horizon=60):
        c = self.contract; x = np.asarray(states); hours = np.asarray(valid_hours); l = self.record['architecture']['L']
        if (list(channels) != list(CHANNELS) or list(units) != list(UNITS) or list(latitude) != LAT.tolist() or list(longitude) != LON.tolist() or source != 'ERA5_final_compatible_6h'):
            raise ValueError('Input source/channel/unit/grid')
        if x.shape != (l, 7, 6, 3) or not np.isfinite(x).all() or np.asarray(qc).shape != x.shape or np.any(qc): raise ValueError('Input QC/shape')
        if hours.shape != (l,) or hours.dtype.kind not in 'iu' or np.any(hours % 6) or not np.all(np.diff(hours) == 6): raise ValueError('Input chronology')
        if horizon not in (1, 4, 12, 28, 60): raise ValueError('Horizon contract')
        past, future = contexts(hours[-1:], l)
        with torch.inference_mode():
            result = self.model(torch.from_numpy(x[None].astype(np.float32)).to(self.device),
                torch.from_numpy(past).to(self.device), torch.from_numpy(future).to(self.device))[0, :horizon].cpu().numpy()
        if not np.isfinite(result).all(): raise ValueError('Nonfinite output')
        return result

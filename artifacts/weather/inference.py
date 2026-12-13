
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd
import sklearn

def make_features(frame, spec):
    required = spec['input_columns']
    missing = set(required)-set(frame.columns)
    if missing: raise ValueError(f'Missing inference columns: {sorted(missing)}')
    f = frame.copy()
    if f['target'].isna().any(): raise ValueError('Missing target')
    f['target'] = f['target'].astype(str).str.strip()
    unknown = set(f['target'])-set(spec['targets'])
    if unknown: raise ValueError(f'Unknown targets: {unknown}')
    numeric = [c for c in required if c != 'target']
    for c in numeric: f[c] = pd.to_numeric(f[c],errors='raise')
    if not np.isfinite(f[numeric].to_numpy(dtype=float)).all(): raise ValueError('NaN/Inf input')
    if not f.lead_time_hours.between(spec['min_lead_hours'],spec['max_lead_hours']).all():
        raise ValueError('Lead time outside trained range')
    if not f.run_month.between(1,12).all() or not f.run_day.between(1,31).all():
        raise ValueError('Invalid calendar fields')
    x = f[spec['base_columns']+spec['feature_columns']].copy()
    x['raw_tigge'] = f['tigge_value'].to_numpy()
    x['month_sin'] = np.sin(2*np.pi*f.run_month/12)
    x['month_cos'] = np.cos(2*np.pi*f.run_month/12)
    for i,target in enumerate(spec['targets']):
        x[f'target_{i}'] = (f['target']==target).astype('float32')
    return x[spec['model_columns']].astype('float32')

class WeatherCorrector:
    def __init__(self, artifact_dir):
        root = Path(artifact_dir)
        self.spec = json.loads((root/'model_spec.json').read_text())
        if sklearn.__version__ != self.spec['sklearn_version']:
            raise RuntimeError('Use the sklearn version in requirements-inference.txt')
        # Only load trusted joblib files.
        self.model = joblib.load(root/'weather_correction.joblib')
    def predict(self, frame):
        if frame.empty: raise ValueError('Empty inference request')
        x = make_features(frame,self.spec)
        target = frame['target'].astype(str).str.strip()
        scale = target.map(self.spec['target_scales']).to_numpy(dtype=float)
        enabled = target.map(self.spec['enabled_targets']).to_numpy(dtype=bool)
        error = self.model.predict(x.to_numpy())*scale
        error = np.where(enabled,error,0.0)
        corrected = frame['tigge_value'].to_numpy(dtype=float)+error
        for name,bounds in self.spec['target_bounds'].items():
            mask = (target==name).to_numpy()
            lo,hi = bounds
            corrected[mask] = np.clip(corrected[mask],-np.inf if lo is None else lo,np.inf if hi is None else hi)
        out = frame[['target','lead_time_hours','latitude','longitude']].copy()
        out['tigge_value'] = frame['tigge_value'].to_numpy()
        out['predicted_error'] = error
        out['corrected_value'] = corrected
        out['applied_correction'] = corrected-frame['tigge_value'].to_numpy(dtype=float)
        out['correction_enabled'] = enabled
        return out

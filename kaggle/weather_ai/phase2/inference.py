"""Research-only saved-weight adapter. No fitting or operational integration."""
from pathlib import Path
import json
import hashlib
import numpy as np


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(4*1024*1024),b''): h.update(block)
    return h.hexdigest()


class ResearchPredictor:
    def __init__(self, package):
        self.root=Path(package).resolve()
        self.model_directory=self.root/'models' if (self.root/'models/inference_contract.json').is_file() else self.root
        self.contract=json.loads((self.model_directory/'inference_contract.json').read_text(encoding='utf-8'))
        self.registry=json.loads((self.model_directory/'model_registry.json').read_text(encoding='utf-8'))
        if self.contract['operational_compatibility']!='NOT_AVAILABLE':
            raise ValueError('Unsupported operational compatibility assertion')

    def predict(self, states, valid_hours, *, channels, units, latitude, longitude, qc, source, leads=None):
        import lightgbm as lgb
        from training.weather_ai_baseline.experiment import features, feature_names
        import inspect
        c=self.contract
        if digest(inspect.getfile(features))!=c['feature_source_sha256']:
            raise ValueError('Inference feature source changed since training')
        values=np.asarray(states,dtype=np.float64); hours=np.asarray(valid_hours)
        if (list(channels)!=c['channels'] or list(units)!=c['units'] or
            list(latitude)!=c['latitude'] or list(longitude)!=c['longitude']):
            raise ValueError('Channel/unit/grid schema mismatch')
        if source!='ERA5_final_compatible_6h': raise ValueError('Unverified input source compatibility')
        if values.shape!=(28,7,6,3) or hours.shape!=(28,) or hours.dtype.kind not in 'iu':
            raise ValueError('Expected 28 complete historical states and integer UTC epoch hours')
        if not np.isfinite(values).all() or np.asarray(qc).shape!=values.shape or np.any(qc):
            raise ValueError('Missing/nonfinite/masked input')
        if not np.all(np.diff(hours)==6) or np.any(hours%6): raise ValueError('Non-contiguous 6h history')
        lead=np.asarray(leads if leads is not None else range(1,61))
        if lead.ndim!=1 or lead.dtype.kind not in 'iu' or not len(lead) or len(np.unique(lead))!=len(lead) or np.any((lead<1)|(lead>60)):
            raise ValueError('Supported unique lead steps: 1..60')
        flat=values.reshape(28,7,18); oi=np.full(len(lead)*18,27,dtype=int)
        ls=np.repeat(lead,18); grid=np.tile(np.arange(18),len(lead))
        result=np.empty((len(lead),7,18),dtype=np.float32)
        for ch,target in enumerate(c['channels']):
            r=self.registry['heads'][f'B2_selected__{target}']
            artifact=Path(r['artifact'])
            if artifact.parts[0]!='models': raise ValueError('Invalid model artifact namespace')
            model_path=(self.model_directory/Path(*artifact.parts[1:])).resolve()
            if not model_path.is_relative_to(self.model_directory) or digest(model_path)!=r['sha256']:
                raise ValueError('Model path/hash mismatch')
            expected=feature_names(r['L'],r['rolling'],r['calendar'])
            if expected!=r['feature_order']: raise ValueError('Unsupported feature contract')
            booster=lgb.Booster(model_file=str(model_path))
            if booster.feature_name()!=expected: raise ValueError('Saved weight feature order mismatch')
            x=features(flat,hours,oi,ls,grid,r['L'],r['rolling'],r['calendar'])
            pred=booster.predict(x,num_threads=1)*r['target_scale']+r['target_mean']
            if target=='tp': pred=np.maximum(pred,0)
            if not np.isfinite(pred).all(): raise ValueError('Nonfinite forecast')
            result[:,ch]=pred.reshape(len(lead),18)
        return result.reshape(len(lead),7,6,3)


def smoke(package):
    root=Path(package); predictor=ResearchPredictor(root)
    with np.load(predictor.model_directory/'smoke_input.npz',allow_pickle=False) as fixture:
        x,t,q=fixture['states'],fixture['valid_hours'],fixture['qc']
    c=predictor.contract
    actual=predictor.predict(x,t,channels=c['channels'],units=c['units'],latitude=c['latitude'],
                             longitude=c['longitude'],qc=q,source='ERA5_final_compatible_6h')
    expected=np.load(predictor.model_directory/'smoke_expected.npy',allow_pickle=False)
    if actual.shape!=expected.shape: raise ValueError('Smoke output shape mismatch')
    differences=[]
    for i,target in enumerate(c['channels']):
        tolerance=c['smoke_tolerance'][target]
        if not np.allclose(actual[:,i],expected[:,i],atol=tolerance['atol'],rtol=tolerance['rtol']):
            raise ValueError(f'Smoke prediction mismatch: {target}')
        differences.append(dict(target=target,unit=c['units'][i],max_abs_difference=float(np.max(np.abs(actual[:,i]-expected[:,i]))),**tolerance))
    return dict(status='VERIFIED',values=int(actual.size),shape=list(actual.shape),differences=differences,
                scope='one packaged ERA5-compatible research fixture; no operational compatibility claim')

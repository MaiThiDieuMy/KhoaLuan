"""Shared frozen Forecast Engine. Cached historical replay is never realtime.

Reuses accepted point/probability contracts and the existing delivered-state
adapter. No acquisition, model fitting, database writes or production routing.
"""
from pathlib import Path
from datetime import datetime,timezone
from functools import lru_cache
import argparse
import json
import time

import numpy as np

from pipelines.weather import surface_forecast as f
from pipelines.weather import surface_l8_transfer as transfer
from pipelines.weather.surface_probability import ProbabilityForecast,Calibration
from pipelines.weather import surface_runtime as runtime
from training.weather_ai_probabilistic import surface_l8 as s

RUN=transfer.ID+'_run01'
ROOT=transfer.ROOT
ACCEPTED=ROOT/'reports/weather_ai/final_transfer_runs'/RUN


class ForecastEngine:
    def __init__(self,folder,*,expected_manifest_sha256):
        self.root=Path(folder).resolve();self.manifest=s.read(self.root/'experiment_manifest.json')
        if s.sha(self.root/'experiment_manifest.json')!=expected_manifest_sha256:raise ValueError('Accepted engine source pin')
        self.verified=set();self.common=None
        for name in ['scientific_receipt.json','binding.json','selection_lock.json','config.json']:self.verify(name)
        receipt=s.read(self.root/'import_receipt.json');science=s.read(self.root/'scientific_receipt.json')
        if not receipt['imported'] or receipt['cleanup']!='PASS' or science['target_model']!=transfer.FINAL_M0:raise ValueError('Accepted frozen transfer required')
        if science['fitting'] or science['selection_changed'] or science['base_inference']:raise ValueError('Unexpected transfer execution')
        self.binding=s.read(self.root/'binding.json');self.lock=s.read(self.root/'selection_lock.json');self.config=s.read(self.root/'config.json')
        if self.binding['target_final_model']!=transfer.FINAL or self.lock['audit_used']:raise ValueError('Wrong final/selection binding')
        self.hours={}
        for role in transfer.ROLES:
            name=f'inputs/{role}/origin_hour.npy';self.verify(name);h=np.load(self.root/name,allow_pickle=False)
            if h.dtype!=np.int64 or np.any(np.diff(h)!=6):raise ValueError('Exact cached origin axis')
            self.hours[role]=h

    @classmethod
    def accepted(cls):
        receipt=s.read(ROOT/'reports/weather_ai/final_transfer_reviews'/RUN/'review_receipt.json')
        engine=cls(ACCEPTED,expected_manifest_sha256=receipt['original_result_manifest_sha256'])
        run='phase7_probability_common_v1_20261124_run01'
        folder=ROOT/'reports/weather_ai/probability_common_runs'/run
        review=ROOT/'reports/weather_ai/probability_common_reviews'/run/'experiment_manifest.json'
        if folder.exists() and review.exists():
            pin=s.read(review)['original_experiment_manifest_sha256']
            if s.sha(folder/'experiment_manifest.json')!=pin:raise ValueError('Accepted common-cohort manifest changed')
            imported=s.read(folder/'import_receipt.json')
            if not imported['imported'] or imported['cleanup']!='PASS':raise ValueError('Common-cohort import required')
            engine.common=dict(root=folder,manifest=s.read(folder/'experiment_manifest.json'),sha256=pin,verified=set())
        return engine

    def common_file(self,relative):
        data=self.common;path=data['root']/relative
        if relative not in data['verified']:
            if s.sha(path)!=data['manifest']['files'].get(relative):raise ValueError('Common cache changed: '+relative)
            data['verified'].add(relative)
        return path

    def common_origin(self,role,hour):
        if self.common is None or hour%24:return None
        hours=np.load(self.common_file(f'data/{role}/origin_hour.npy'),allow_pickle=False)
        ix=int(np.searchsorted(hours,hour))
        return ix if ix<len(hours) and hours[ix]==hour else None

    def verify(self,name):
        if name not in self.verified:
            path=(self.root/name).resolve()
            if not path.is_relative_to(self.root) or s.sha(path)!=self.manifest['files'].get(name):raise ValueError('Engine artifact changed: '+name)
            self.verified.add(name)

    def catalog(self):
        return dict(mode='retrospective',operational_inference='NO_GO_NO_VERIFIED_INITIAL_STATE',
            roles={r:dict(origins=len(h),first_run=self.run_id(r,int(h[0])),last_run=self.run_id(r,int(h[-1])),
                first_issue=datetime.fromtimestamp(int(h[0])*3600,timezone.utc).isoformat(),
                last_issue=datetime.fromtimestamp(int(h[-1])*3600,timezone.utc).isoformat()) for r,h in self.hours.items()})

    @staticmethod
    def run_id(role,hour):return 'surface_l8_'+role+'_'+str(int(hour))

    def identity(self,run_id):
        for role,h in self.hours.items():
            prefix='surface_l8_'+role+'_'
            if run_id.startswith(prefix):
                value=run_id[len(prefix):]
                if not value.isdigit():break
                hour=int(value);ix=int(np.searchsorted(h,hour))
                if ix<len(h) and h[ix]==hour:return role,ix,hour
        raise FileNotFoundError('No accepted cached origin with this identity')

    @lru_cache(maxsize=4)
    def probability(self,run_id):
        started=time.perf_counter();role,ix,hour=self.identity(run_id)
        values={};common_ix=self.common_origin(role,hour)
        for name,relative in [('point',f'inputs/{role}/point.npy'),('Q',f'predictions/{role}/Q_selected.npy'),('P',f'predictions/{role}/P_selected.npy')]:
            if common_ix is None:
                self.verify(relative);path=self.root/relative;selected=ix
            else:
                filename={'point':'point','Q':'Q_selected','P':'P_selected'}[name]
                path=self.common_file(f'data/{role}/{filename}.npy');selected=common_ix
            with s.mapped(path) as array:values[name]=array[selected].copy()
        transfer.contract(values['Q'][None],values['P'][None])
        issue=datetime.fromtimestamp(hour*3600,timezone.utc)
        point=f.ForecastCube.create(run_id=run_id,issue_time=issue,produced_at=datetime.now(timezone.utc),available_at=None,mode='retrospective',
            values=values['point'].reshape(f.SHAPE),provenance=f.Provenance('Independent_AI_MOS',self.binding['surface_manifest_sha256'],transfer.FINAL_M0,
                dict(point_cache=(self.manifest['files'][f'inputs/{role}/point.npy'] if common_ix is None else self.common['manifest']['files'][f'data/{role}/point.npy']),binding=self.manifest['files']['binding.json'],
                    selection_lock=self.manifest['files']['selection_lock.json']),generation_receipt_sha256=s.sha(self.root/'import_receipt.json'),
                initial_state_source='ERA5_final_retrospective',independent_ai=True))
        calibration={name:Calibration('other_frozen','calibration_fit',transfer.FINAL_M0,self.lock['fit_origin_sha256'],self.binding['selection_lock_sha256'])
            for name in [*[f'quantile:{target}' for target in f.TARGETS],'rain_occurrence_gt0','rain_exceedance']}
        product=ProbabilityForecast.create(point=point,quantiles=values['Q'].reshape(*f.SHAPE,3),rain_occurrence=values['P'][...,0].reshape(60,6,3),
            rain_exceedance=values['P'][...,1:].reshape(60,6,3,4),calibration=calibration,model_version=transfer.ID,
            raw_prediction_sha256=point.sha256(),uncertainty_flags=('EXPERIMENTAL','NO_OPERATIONAL_WARNING_APPROVAL','PARTIAL_RAIN_ABSTENTION','FROZEN_PREFIX_TO_FINAL_TRANSFER','CALIBRATION_LIMITATIONS'))
        self.last_timing=dict(seconds=time.perf_counter()-started,scope='cached loading/hash checks/product construction;not full-chain model inference',operational=False)
        return product

    def get(self,run_id):return self.probability(run_id).point

    def document(self,run_id):
        bank=self.probability(run_id);point=bank.point
        def clean(a):
            x=np.asarray(a).astype(object);x[~np.isfinite(a)]=None;return x.tolist()
        role,_,hour=self.identity(run_id);ix=self.common_origin(role,hour)
        support=None
        if ix is not None:
            with s.mapped(self.common_file(f'data/{role}/common_mask.npy')) as mask:
                support=dict(role=role,origin_hour=hour,common_target_values=int(mask[ix].sum()),
                    mask=mask[ix].reshape(f.SHAPE).tolist(),mask_semantics='external all20 comparison support,not AI QC; do not zero forecasts',
                    source_manifest_sha256=self.common['sha256'])
        return dict(contract='frozen_weather_engine_15d_v1',point=point.document(),benchmark_support=support,
            valid_times=[f.interval(point.issue_time,h,'2t')[1].isoformat() for h in f.LEADS],
            interval_targets=['tp','ssr','str'],interval_hours=6,quantile_alphas=[.1,.5,.9],
            quantiles=clean(bank.quantiles),rain_occurrence_gt0=clean(bank.rain_occurrence),rain_thresholds_mm_6h=[.1,1.,5.,10.],
            rain_exceedance=clean(bank.rain_exceedance),support=np.isfinite(bank.rain_exceedance).tolist(),
            abstention_reason='ge10: frozen fit support guard,6..300h;do not fill',
            calibration_status='EXPERIMENTAL_NOT_CALIBRATED_ALL_TARGETS_THRESHOLDS',calibration={k:vars(v) for k,v in bank.calibration.items()},
            chain=[transfer.FINAL,'M0_identity',transfer.ID],operational_approval=False,warning_approval=False,
            full_distribution_CRPS=None,limitations=list(bank.uncertainty_flags))


def delivered_initial_state(packet,metadata,*,approval:runtime.InitialStateApproval,origin_time,runtime_cutoff):
    """Read an existing delivery packet only; no provider or approval is invented."""
    packet=Path(packet);meta=s.read(metadata)
    if s.sha(packet)!=meta['payload_sha256']:raise ValueError('Delivery payload hash')
    if approval.source!=meta['source'] or approval.product_version!=meta['product_version']:raise ValueError('Source approval mismatch')
    with np.load(packet,allow_pickle=False) as data:
        if len(data['valid_hours'])!=8:raise ValueError('Final L8 requires exactly eight6h states')
        state=runtime.initial_state(data['values'],data['valid_hours'],data['available_hours'],data['qc'],data['interval_start_hours'],data['interval_end_hours'],
            origin_time=origin_time,runtime_cutoff=runtime_cutoff,approval=approval,payload_sha256=meta['payload_sha256'],
            channels=meta['channels'],units=meta['units'],latitude=meta['latitude'],longitude=meta['longitude'])
    return state


def infer_delivered(state,*,run_id,device='cpu'):
    """Gated shadow inference with the existing final3seed model implementation.

    No default source/approval exists. Calling this with a dataclass alone does
    not bypass per-record delivery/QC/interval checks. Never approves production.
    """
    started=time.perf_counter();state.source_approval.validate();binding=transfer.bind()
    expected_feature_sha=runtime.hashlib.sha256(runtime._canonical(binding['feature_contract'])).hexdigest()
    if state.source_approval.training_feature_contract_sha256!=expected_feature_sha:raise ValueError('Approved source differs from final training features')
    state=runtime.initial_state(state.values,state.valid_hours,state.available_hours,state.qc,state.interval_start_hours,state.interval_end_hours,
        origin_time=datetime.fromtimestamp(state.origin_hour*3600,timezone.utc),runtime_cutoff=datetime.fromtimestamp(state.runtime_cutoff_hour*3600,timezone.utc),
        approval=state.source_approval,payload_sha256=state.payload_sha256)
    if len(state.valid_hours)!=8:raise ValueError('Exactly8history states for selected final L8')
    if state.runtime_cutoff_hour>datetime.now(timezone.utc).timestamp()/3600:raise ValueError('Future delivery cutoff;no actual inference yet')
    import torch
    from training.weather_ai_surface.model import SurfaceTCN
    from training.weather_ai_phase3 import model as native
    registry=s.read(transfer.SURFACE/'model_registry.json');past,future=native.contexts(np.array([state.origin_hour],np.int64),8)
    physical=torch.from_numpy(np.array(state.values[None],dtype=np.float32)).to(device)
    pa=torch.from_numpy(past).to(device);fu=torch.from_numpy(future).to(device);predictions=[]
    loaded=time.perf_counter()
    with torch.inference_mode():
        for record in registry['models']:
            if record['trial_id']!='L8_neighbor':continue
            net=SurfaceTCN(record['architecture'],registry['mean'],registry['scale'])
            native.load_weights(net,transfer.SURFACE/record['weights'],record['weights_sha256']);net.to(device).eval()
            predictions.append(net(physical,pa,fu).cpu().numpy()[0])
    if len(predictions)!=3:raise ValueError('Three accepted final seeds required')
    value=np.mean(predictions,axis=0,dtype=np.float64).astype(np.float32);done=time.perf_counter();publication=datetime.now(timezone.utc)
    point=f.ForecastCube.create(run_id=run_id,issue_time=datetime.fromtimestamp(state.origin_hour*3600,timezone.utc),produced_at=publication,available_at=publication,
        mode='shadow',values=value,provenance=f.Provenance(state.source_approval.source,state.source_approval.product_version,transfer.FINAL,
            dict(initial_state=state.payload_sha256,source_delivery=state.source_approval.delivery_report_sha256,source_compatibility=state.source_approval.compatibility_report_sha256,
                feature_contract=expected_feature_sha,registry=s.sha(transfer.SURFACE/'model_registry.json')),initial_state_source=state.source_approval.source,independent_ai=True))
    product=transfer.forecast(point,s.models(transfer.PROB),s.read(transfer.PROB/'selection_lock.json'),binding)
    return product,dict(source_gate_and_binding_seconds=loaded-started,three_seed_load_and_predict_seconds=done-loaded,
        M0_and_probability_seconds=time.perf_counter()-done,total_seconds=time.perf_counter()-started,
        operational_approval=False,scope='actual delivered-state shadow inference only;Context/RAG/API latency not included')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['catalog','export']);parser.add_argument('--run-id');parser.add_argument('--output',type=Path)
    args=parser.parse_args();engine=ForecastEngine.accepted()
    result=engine.catalog() if args.command=='catalog' else engine.document(args.run_id)
    if args.output:s.write(args.output,result)
    else:print(json.dumps(result,ensure_ascii=False,allow_nan=False))


if __name__=='__main__':main()

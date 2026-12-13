"""Issued Surface forecasts with frozen uncertainty and an explicit refresh CLI.

Serving only reads immutable packets. ``refresh`` explicitly acquires eight IFS
states and runs saved weights; it never fits, calls CDS or grants skill approval.
"""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import time

import numpy as np

from pipelines.weather import surface_forecast as f
from pipelines.weather import surface_l8_transfer as transfer
from pipelines.weather import surface_prospective as issued
from pipelines.weather.surface_probability import ProbabilityForecast, Calibration
from training.weather_ai_probabilistic import surface_l8 as s

ROOT=transfer.ROOT
STORE=ROOT/'.runtime/weather_ai_current'


def refresh(delivery_run=None,origin='latest'):
    """One bounded acquisition -> saved-weight inference -> frozen probability."""
    if delivery_run is None:
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
        delivery_run=ROOT/'reports/weather_ai/initial_state_delivery'/('ifs_refresh_'+stamp)
        issued.d.collect(delivery_run,origin,ROOT/'.runtime/weather_ai_initial_state'/delivery_run.name,normalise=True)
    result=issued.run(Path(delivery_run))
    source=Path(result['output_directory']);destination=STORE/source.name
    if destination.exists():
        point,receipt=IssuedForecasts()._read(destination)
        if point.sha256()!=issued.verify_saved(source)[0].sha256():raise ValueError('Published point differs')
        return dict(status='ALREADY_PUBLISHED',run_id=point.run_id,output_directory=str(destination))
    delivery_receipt=s.read(Path(delivery_run)/'delivery_receipt.json')
    receipt=prepare(source,destination,delivery_receipt=delivery_receipt)
    return dict(status='FROZEN_FORECAST_PUBLISHED',run_id=receipt['run_id'],output_directory=str(destination),
        source_approved=receipt['source_approved'],probability_available_at=receipt['probability_available_at'])


def prepare(source, destination, *, delivery_receipt=None):
    """Apply saved probability parameters once to one saved 7560-value forecast."""
    source=Path(source).resolve();destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Use a new integration artifact directory')
    point,result=issued.verify_saved(source)
    if point.provenance.model_version!=transfer.FINAL_M0 or result['training'] or not result['inference']:
        raise ValueError('Existing frozen L8/M0 inference required')
    binding=transfer.bind();lock=s.read(transfer.PROB/'selection_lock.json')
    if point.provenance.input_hashes.get('M0')!=binding['identity_parameters_sha256']:
        raise ValueError('Saved forecast has another identity correction')
    if delivery_receipt is not None and delivery_receipt['payload_sha256']!=point.provenance.input_hashes['initial_state']:
        raise ValueError('Input delivery differs from point provenance')
    start=time.perf_counter()
    bank=s.predict(point.values.reshape(1,60,7,18).astype(np.float32),s.models(transfer.PROB))
    quantiles,probabilities=s.selected(bank,lock);transfer.contract(quantiles,probabilities)
    elapsed=time.perf_counter()-start
    # Probability availability is measured now; never backdate a new product.
    published=datetime.now(timezone.utc)
    destination.mkdir(parents=True)
    s.write(destination/'point.json',point.document())
    np.savez_compressed(destination/'uncertainty.npz',quantiles=quantiles[0],probabilities=probabilities[0])
    metadata=dict(schema='issued_surface_probability_v1',scope='EXPERIMENTAL_UNAPPROVED_IFS_INPUT',
        run_id=point.run_id,source_manifest_sha256=s.sha(source/'experiment_manifest.json'),
        source_forecast_sha256=point.sha256(),point_available_at=point.available_at.isoformat(),
        probability_produced_at=published.isoformat(),probability_available_at=published.isoformat(),
        source_approved=False,operational_approval=False,agronomic_use_allowed=False,
        base_inference=False,fitting=False,selection_changed=False,probability_forward_seconds=elapsed,
        binding=binding,selection_lock=lock,input_normalisation=(delivery_receipt or {}).get('input_normalisation'),
        files={name:s.sha(destination/name) for name in ['point.json','uncertainty.npz']})
    s.write(destination/'receipt.json',metadata)
    s.write(destination/'integration_manifest.json',dict(files={name:s.sha(destination/name)
        for name in ['point.json','uncertainty.npz','receipt.json']}))
    return metadata


class IssuedForecasts:
    def __init__(self,root=STORE):self.root=Path(root)

    def _read(self,folder):
        manifest=s.read(folder/'integration_manifest.json')
        for name in ['point.json','uncertainty.npz','receipt.json']:
            if s.sha(folder/name)!=manifest['files'].get(name):raise ValueError('Issued AI artifact changed')
        receipt=s.read(folder/'receipt.json')
        if (receipt['schema']!='issued_surface_probability_v1' or receipt['source_approved'] is not False
            or any(receipt[k] for k in ['operational_approval','agronomic_use_allowed','base_inference','fitting','selection_changed'])):
            raise ValueError('Experimental source/approval contract changed')
        point=f.ForecastCube.from_document(s.read(folder/'point.json'))
        if point.mode!='shadow' or point.provenance.model_version!=transfer.FINAL_M0 or point.sha256()!=receipt['source_forecast_sha256']:
            raise ValueError('Issued point identity mismatch')
        return point,receipt

    def latest(self,*,run_id=None,clock=None,allow_older=False):
        now=f.utc(clock or datetime.now(timezone.utc));candidates=[]
        if not self.root.is_dir():raise FileNotFoundError('NO_ISSUED_AI_FORECAST')
        for folder in self.root.iterdir():
            if not folder.is_dir() or not (folder/'integration_manifest.json').exists():continue
            # An invalid newest packet must not silently select an older source.
            point,receipt=self._read(folder)
            if run_id is not None and point.run_id!=run_id:continue
            available=f.utc(datetime.fromisoformat(receipt['probability_available_at']))
            if available>now:continue
            if point.issue_time+timedelta(hours=360)<=now:
                if run_id is not None:raise ValueError('ISSUED_AI_HORIZON_ENDED')
                continue
            candidates.append((point.issue_time,available,folder,point,receipt))
        if not candidates:raise FileNotFoundError('AI_RUN_NOT_FOUND_OR_NOT_AVAILABLE')
        _,available,folder,point,receipt=max(candidates,key=lambda x:(x[0],x[1]))
        if now-point.issue_time>timedelta(hours=36) and not allow_older:raise ValueError('ISSUED_AI_STALE_OVER_36_HOURS')
        if point.issue_time+timedelta(hours=360)<=now:raise ValueError('ISSUED_AI_HORIZON_ENDED')
        with np.load(folder/'uncertainty.npz',allow_pickle=False) as arrays:
            q=arrays['quantiles'].copy();p=arrays['probabilities'].copy()
        transfer.contract(q[None],p[None])
        binding=receipt['binding'];lock=receipt['selection_lock']
        calibration={name:Calibration('other_frozen','calibration_fit',transfer.FINAL_M0,
            lock['fit_origin_sha256'],binding['selection_lock_sha256']) for name in
            [*[f'quantile:{t}' for t in f.TARGETS],'rain_occurrence_gt0','rain_exceedance']}
        # Same raw point values/issue; envelope availability reflects the new probability application.
        product_point=replace(point,produced_at=available,available_at=available)
        product=ProbabilityForecast.create(point=product_point,quantiles=q.reshape(*f.SHAPE,3),
            rain_occurrence=p[...,0].reshape(60,6,3),rain_exceedance=p[...,1:].reshape(60,6,3,4),
            calibration=calibration,model_version=transfer.ID,raw_prediction_sha256=point.sha256(),
            uncertainty_flags=('EXPERIMENTAL','IFS_INPUT_DOMAIN_UNAPPROVED','NO_OPERATIONAL_WARNING_APPROVAL',
                'PARTIAL_RAIN_ABSTENTION','FROZEN_PREFIX_TO_FINAL_TRANSFER','CALIBRATION_LIMITATIONS'))
        receipt={**receipt,'serving':dict(status='OLDER_FORECAST' if now-point.issue_time>timedelta(hours=36) else 'FRESH',
            age_hours=(now-point.issue_time).total_seconds()/3600,valid_until=(point.issue_time+timedelta(hours=360)).isoformat(),
            remaining_hours=(point.issue_time+timedelta(hours=360)-now).total_seconds()/3600)}
        return product,receipt


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['prepare','refresh','status'])
    parser.add_argument('--source',type=Path);parser.add_argument('--destination',type=Path)
    parser.add_argument('--delivery-run',type=Path);parser.add_argument('--origin',default='latest')
    args=parser.parse_args()
    if args.command=='prepare':
        receipt=prepare(args.source,args.destination)
        print(json.dumps({k:receipt[k] for k in ['run_id','scope','probability_forward_seconds','probability_available_at','source_approved']},ensure_ascii=False))
    elif args.command=='refresh':print(json.dumps(refresh(args.delivery_run,args.origin)))
    else:
        product,receipt=IssuedForecasts().latest()
        print(json.dumps(dict(run_id=product.point.run_id,issue_time=product.point.issue_time.isoformat(),
            available_at=product.point.available_at.isoformat(),source_approved=receipt['source_approved']),ensure_ascii=False))


if __name__=='__main__':main()

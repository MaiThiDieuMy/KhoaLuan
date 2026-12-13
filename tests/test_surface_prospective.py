"""Forecast collection/cohort tests; synthetic errors are not research metrics."""
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import numpy as np
import pytest

from pipelines.weather import surface_prospective as p

ORIGIN=datetime(2026,11,27,6,tzinfo=timezone.utc)


def test_actual_publication_excludes_elapsed_times_and_partial_flux():
    mask=p.eligible(ORIGIN,ORIGIN+timedelta(hours=11))
    assert not mask[0].any()  # First lead already elapsed.
    assert mask[1,:4].all() and not mask[1,4:].any()  # Instant future, flux partially elapsed.
    assert mask[2].all()
    assert not p.eligible(ORIGIN,ORIGIN+timedelta(hours=361)).any()


def test_forecast_reference_plan_covers_full_horizon_not_eight_input_states():
    plan=p.reference_plan(ORIGIN,'a'*64)
    assert p.ref.acquisition.dry_run(plan)['provider_calls']==0
    assert sum(r['expected_messages'] for r in plan['requests'])==1320
    wanted={int(ORIGIN.timestamp()//3600)+h for h in p.f.LEADS}
    instant=set().union(*(p.ref.acquisition.requested_hours(r['request']) for r in plan['requests'] if r['family']=='surface_instant'))
    hourly=set().union(*(p.ref.acquisition.requested_hours(r['request']) for r in plan['requests'] if r['family']=='surface_hourly'))
    assert instant==wanted and len(hourly)==360
    assert min(hourly)==int(ORIGIN.timestamp()//3600)+1
    assert max(hourly)==int(ORIGIN.timestamp()//3600)+360
    assert plan==p.reference_plan(ORIGIN,'a'*64)


def test_forecast_metrics_share_exact_eligible_and_qc_cohort():
    reference=np.zeros(p.f.SHAPE)
    point=np.full(p.f.SHAPE,2.);baseline=np.ones(p.f.SHAPE)
    mask=np.ones(p.f.SHAPE,dtype=bool);mask[0]=False
    qc=np.zeros(p.f.SHAPE,dtype=np.uint16);baseline_qc=qc.copy()
    qc[1,0,0,0]=p.f.UPSTREAM_QC;baseline_qc[2,0,0,1]=p.f.UPSTREAM_QC
    rows,common=p.paired_metrics(point,baseline,reference,mask,qc,baseline_qc)
    selected=[r for r in rows if r['target']=='2t' and r['horizon']=='all']
    assert selected[0]['pairs']==selected[1]['pairs']==59*18-2
    assert selected[0]['MAE']==selected[0]['RMSE']==selected[0]['Bias']==2.
    assert selected[1]['MAE']==1.
    assert not common[1,0,0,0] and not common[2,0,0,1]
    assert all(r['pairs']+r['excluded_cells'] in [1080,216,288,576] for r in rows)


def test_no_future_cohort_is_unavailable_not_zero_error():
    a=np.zeros(p.f.SHAPE);qc=np.zeros(p.f.SHAPE,dtype=np.uint16)
    rows,common=p.paired_metrics(a,a,a,np.zeros(p.f.SHAPE,dtype=bool),qc,qc)
    assert not common.any()
    assert all(r['pairs']==0 and r['MAE']=='' and r['status']=='NOT_AVAILABLE' for r in rows)
    with pytest.raises(ValueError):p.paired_metrics(a[:-1],a,a,np.ones(p.f.SHAPE,dtype=bool),qc,qc)


def test_reference_sixty_lead_aggregation_preserves_units_and_signed_flux():
    hours=np.arange(6,361,6,dtype=np.int64)
    records={}
    for c,target in enumerate(p.f.TARGETS):
        values=hours if c<4 else np.arange(1,361)
        for h in values:records[target,int(h)]=np.full(18,[300,290,1,2,.001,100,-10][c])
    values,edition=p.ref.aggregate_reference(records,hours,{'0005'})
    assert values.shape==p.f.SHAPE and edition=='0005'
    assert np.allclose(values[:,4],6.) and np.all(values[:,6]==-60.)
    del records['tp',359]
    with pytest.raises(ValueError,match='Incomplete'):p.ref.aggregate_reference(records,hours,{'0005'})


def test_changed_model_pin_stops_before_inference(tmp_path):
    cfg=json.loads(p.CONFIG.read_text(encoding='utf-8'))
    cfg['model_files']['model_registry.json']='a'*64
    path=tmp_path/'config.json';path.write_text(json.dumps(cfg),encoding='utf-8')
    with pytest.raises(ValueError,match='Pinned'):p.bind(path)


def test_experiment_cannot_create_approval(tmp_path):
    cfg=json.loads(p.CONFIG.read_text(encoding='utf-8'));cfg['source_approved']=True
    path=tmp_path/'config.json';path.write_text(json.dumps(cfg),encoding='utf-8')
    with pytest.raises(ValueError,match='No source'):p.bind(path)


def test_prediction_before_actual_input_receipt_stops(tmp_path,monkeypatch):
    receipt=dict(source=p.d.SOURCE,source_approved=False,inference_executed=False,
        origin_time=ORIGIN.isoformat(),payload_sha256='a'*64)
    arrays=dict(available_hours=np.full((8,7,6,3),ORIGIN.timestamp()/3600+2))
    monkeypatch.setattr(p,'bind',lambda path:({},None,None,None))
    monkeypatch.setattr(p.ref,'load_candidate',lambda folder:(receipt,arrays))
    with pytest.raises(ValueError,match='not actually available'):
        p.run(tmp_path,tmp_path/'out',clock=lambda:ORIGIN+timedelta(hours=1))
    assert len(list((tmp_path/'out').glob('pending_*/failed_run.json')))==1
    assert not list((tmp_path/'out').glob('*/forecast.json'))


def test_saved_weight_predictor_matches_original_validation_fixture():
    """Bounded real historical forward check, never a new skill measurement."""
    binding=p.bind()
    folder=binding[-1]
    canonical=p.ROOT/'data/weather/research/era5_state/era5_surface_6h_v1_20261121'
    axis=np.load(canonical/'valid_hour.npy',allow_pickle=False)
    origin=np.load(folder/'predictions/validation/origin_hours.npy',allow_pickle=False)[0]
    indices=np.searchsorted(axis,origin-np.arange(7,-1,-1)*6)
    states=np.load(canonical/'states.npy',mmap_mode='r',allow_pickle=False)
    historical=np.load(folder/'predictions/validation/L8_neighbor_mean.npy',mmap_mode='r',allow_pickle=False)
    try:
        arrays=dict(values=np.array(states[indices]),valid_hours=axis[indices])
        seeds,actual=p.predict(arrays,binding)
        expected=np.asarray(historical[0]).reshape(p.f.SHAPE)
        scale=np.asarray(binding[1]['scale'])[None,:,None,None]
        assert seeds.shape==(3,*p.f.SHAPE)
        assert np.allclose(actual/scale,expected/scale,atol=1e-4,rtol=1e-4)
        assert np.array_equal(actual,np.mean(seeds,axis=0,dtype=np.float64).astype(np.float32))
    finally:
        states._mmap.close();historical._mmap.close()


def test_existing_issue_is_reused_without_second_prediction(tmp_path,monkeypatch):
    receipt=dict(source=p.d.SOURCE,source_approved=False,inference_executed=False,
        origin_time=ORIGIN.isoformat(),payload_sha256='a'*64)
    monkeypatch.setattr(p,'bind',lambda path:({},None,None,None))
    monkeypatch.setattr(p.ref,'load_candidate',lambda folder:(receipt,{}))
    config_sha=p.d.sha(p.CONFIG)
    key=p.Path(p.reference_plan(ORIGIN,config_sha)['output_root']).name
    (tmp_path/key).mkdir()
    monkeypatch.setattr(p,'verify_saved',lambda folder:(None,dict(input_payload_sha256='a'*64)))
    monkeypatch.setattr(p,'predict',lambda *args:pytest.fail('Existing forecast cannot be regenerated/backdated'))
    assert p.run(tmp_path,tmp_path)['status']=='ALREADY_STORED'


def setup_score(tmp_path,monkeypatch):
    folder=tmp_path/'issued';folder.mkdir()
    point=np.full(p.f.SHAPE,2.);baseline=np.ones(p.f.SHAPE);actual=np.zeros(p.f.SHAPE)
    qc=np.zeros(p.f.SHAPE,dtype=np.uint16)
    np.savez_compressed(folder/'predictions.npz',point=point,persistence=baseline,
        prospective_eligible=np.ones(p.f.SHAPE,dtype=bool),qc=qc,persistence_qc=qc)
    (folder/'reference_plan.json').write_text(json.dumps(dict(output_root=str(tmp_path/'raw'),requests=[])))
    monkeypatch.setattr(p,'verify_saved',lambda folder:(SimpleNamespace(issue_time=ORIGIN),{}))
    monkeypatch.setattr(p.ref,'fetch_validated',lambda plan:dict(status='REFERENCES_DOWNLOADED_RUN_COMPARE'))
    monkeypatch.setattr(p.ref,'read_reference',lambda paths,hours:(actual,'0005'))
    return folder


def test_full_future_verification_publishes_then_reuses_immutable_score(tmp_path,monkeypatch):
    folder=setup_score(tmp_path,monkeypatch)
    def archive(output,inputs,config):
        p.d.write(output/'experiment_manifest.json',dict(files={x.name:p.d.sha(x) for x in output.iterdir() if x.is_file()}))
    monkeypatch.setattr(p,'archive',archive)
    (folder/'experiment_manifest.json').write_text('{}')
    result=p.advance(folder)
    final=p.Path(result['output_directory'])
    assert result['status']=='EXPERIMENTAL_MATCHED_FORECAST_SCORED'
    assert result['preliminary_reference'] and result['paired_values']==7560
    assert (final/'forecast_metrics.csv').exists() and (final/'forecast_errors.png').exists()
    assert not list(tmp_path.glob('pending_verification_*'))
    assert p.advance(folder)['status']=='ALREADY_VERIFIED'


def test_failed_future_verification_never_marks_completed(tmp_path,monkeypatch):
    folder=setup_score(tmp_path,monkeypatch)
    (folder/'experiment_manifest.json').write_text('{}')
    def fail(*args):raise RuntimeError('no fake successful score')
    monkeypatch.setattr(p,'archive',fail)
    with pytest.raises(RuntimeError):p.advance(folder)
    assert not (tmp_path/'issued_verification').exists()
    assert len(list(tmp_path.glob('pending_verification_*/failed_run.json')))==1

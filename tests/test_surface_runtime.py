"""Injected software fixtures, no live source approval or model promotion."""
from datetime import datetime,timezone,timedelta
import numpy as np
import pytest
from pipelines.weather import surface_forecast as f,surface_runtime as r

ORIGIN=datetime(2026,1,2,tzinfo=timezone.utc)


def state(available_delta=1,source='fixture_analysis',approved=True):
    h=int(ORIGIN.timestamp()//3600)-np.arange(3,-1,-1)*6
    shape=(4,7,6,3);x=np.ones(shape);x[:,0]=290;x[:,1]=280;x[:,6]=-5
    ends=np.broadcast_to(h[:,None,None,None],shape).copy();starts=ends.copy();starts[:,4:]-=6
    approval=r.InitialStateApproval(source,'fixture','fixture','a'*64,'b'*64,'c'*64,approved)
    args=dict(values=x,valid_hours=h,available_hours=ends+available_delta,qc=np.zeros(shape,dtype=np.uint8),interval_start_hours=starts,
        interval_end_hours=ends,origin_time=ORIGIN,runtime_cutoff=ORIGIN+timedelta(hours=2),approval=approval,payload_sha256='d'*64)
    return args


def test_exact_actual_availability_and_signed_STR():
    s=r.initial_state(**state())
    assert s.values.shape==(4,7,6,3) and s.valid_hours[-1]==s.origin_hour
    assert s.values[0,6,0,0]==-5


@pytest.mark.parametrize('source',['ERA5_final','ERA5T','TIGGE','Gold','MOS'])
def test_retrospective_forecast_source_never_realtime_initialization(source):
    with pytest.raises(ValueError,match='operational initial'):r.initial_state(**state(source=source))


def test_unknown_delivery_future_or_missing_interval_fail_closed():
    with pytest.raises(ValueError,match='cutoff'):r.initial_state(**state(available_delta=3))
    args=state();args['available_hours']=np.full((4,7,6,3),np.nan)
    with pytest.raises(ValueError,match='available_at'):r.initial_state(**args)
    args=state();args['interval_start_hours'][0,4,0,0]+=1
    with pytest.raises(ValueError,match='intervals'):r.initial_state(**args)
    with pytest.raises(ValueError,match='not approved'):r.initial_state(**state(approved=False))
    with pytest.raises(ValueError,match='not approved'):r.initial_state(**state(approved='false'))


def test_shadow_inference_ledger_idempotency_and_monitoring(tmp_path):
    s=r.initial_state(**state())
    def predictor(x,h):
        assert x.shape==(4,7,6,3) and h[-1]==s.origin_hour
        return np.repeat(x[-1:],[60],axis=0)
    cube=r.shadow_inference(s,predictor,model_version='fixture',model_registry_sha256='e'*64,feature_contract_sha256='a'*64,
        produced_at=ORIGIN+timedelta(hours=2),available_at=ORIGIN+timedelta(hours=3),run_id='fixture')
    ledger=r.ShadowLedger(tmp_path/'shadow');assert ledger.put(cube)['status']=='STORED_SHADOW_ONLY'
    assert ledger.put(cube)['status']=='IDEMPOTENT' and ledger.get('fixture').sha256()==cube.sha256()
    result=ledger.monitor('fixture',at=ORIGIN+timedelta(hours=5),max_delivery_age_hours=1)
    assert result['stale'] and result['effective_last_valid_lead_hours']==355 and not result['production_release']
    changed=f.ForecastCube.create(run_id='fixture',issue_time=cube.issue_time,produced_at=cube.produced_at,available_at=cube.available_at,
        values=cube.values+1,mode='shadow',provenance=cube.provenance)
    with pytest.raises(ValueError,match='Immutable'):ledger.put(changed)


def test_predictor_not_called_without_feature_binding():
    s=r.initial_state(**state());called=[]
    with pytest.raises(ValueError,match='binding'):r.shadow_inference(s,lambda *a:called.append(a),model_version='fixture',
        model_registry_sha256='e'*64,feature_contract_sha256='f'*64,produced_at=ORIGIN+timedelta(hours=2),available_at=ORIGIN+timedelta(hours=3),run_id='fixture')
    assert called==[]


@pytest.fixture
def registration(tmp_path):
    """Explicit software-only acceptance fixture, not real model/source approval."""
    import json
    from dataclasses import asdict
    root=tmp_path/'registry';root.mkdir()
    artifact=root/'model.npz';artifact.write_bytes(b'software-fixture-not-a-real-model')
    approval=r.InitialStateApproval(**state()['approval'].__dict__)
    receipt=dict(status='SHADOW_MODEL_ACCEPTED',scope='shadow',production_approval=False,
        model_version='software-fixture',history_steps=4,feature_contract_sha256='a'*64,
        artifact_hashes={'point':r._file_sha(artifact)},source_approval_sha256=r.hashlib.sha256(r._canonical(asdict(approval))).hexdigest(),
        reviewer='SOFTWARE_FIXTURE_NOT_HUMAN_APPROVAL',selection_role='validation',evidence_sha256='e'*64)
    (root/'acceptance.json').write_text(json.dumps(receipt))
    doc=dict(schema='surface_shadow_registry_v1',scope='shadow',production_approval=False,model_version='software-fixture',history_steps=4,
        feature_contract_sha256='a'*64,source_approval=asdict(approval),artifacts={'point':{'path':'model.npz','sha256':r._file_sha(artifact)}},
        acceptance={'path':'acceptance.json','sha256':r._file_sha(root/'acceptance.json')})
    path=root/'registry.json';path.write_text(json.dumps(doc))
    return path,r._file_sha(path)


def cycle_fixture(tmp_path,registration,**overrides):
    path,hash_=registration
    coordinator=r.ShadowCoordinator(tmp_path/'cycles',r.ShadowLedger(tmp_path/'forecasts'))
    calls=[]
    def source(origin,cutoff,L):
        calls.append('source');assert origin==ORIGIN and L==4
        return r.initial_state(**state())
    def loader(reg):
        calls.append('loader');assert reg.model_version=='software-fixture'
        def predict(x,h):
            calls.append('predict');return np.repeat(x[-1:],60,axis=0)
        return predict
    args=dict(at=ORIGIN+timedelta(hours=2),schedule=r.ShadowSchedule(True,120,1),registry_path=path,registry_sha256=hash_,
        source_reader=source,model_loader=loader,clock=lambda:ORIGIN+timedelta(hours=3))
    args.update(overrides)
    return coordinator,args,calls


def test_registry_requires_trusted_hash_and_native_artifact_binding(registration):
    path,h=registration
    assert r.ShadowRegistration.load(path,expected_sha256=h).history_steps==4
    with pytest.raises(ValueError,match='Trusted registry'):r.ShadowRegistration.load(path,expected_sha256='0'*64)
    (path.parent/'model.npz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='artifact hash'):r.ShadowRegistration.load(path,expected_sha256=h)


@pytest.mark.parametrize('mutation,reason',[
    ('test_selection','Historical test'),('production','shadow-only'),('feature','feature mismatch'),
    ('path','Unsafe registry'),('receipt','receipt binding')])
def test_registry_rejects_unaccepted_or_unsafe_bindings(registration,mutation,reason):
    import json
    path,_=registration;doc=json.loads(path.read_text())
    if mutation in {'test_selection','receipt'}:
        receipt=path.parent/'acceptance.json';a=json.loads(receipt.read_text())
        a['selection_role' if mutation=='test_selection' else 'model_version']='test' if mutation=='test_selection' else 'different'
        receipt.write_text(json.dumps(a));doc['acceptance']['sha256']=r._file_sha(receipt)
    elif mutation=='production':doc['production_approval']=True
    elif mutation=='feature':doc['feature_contract_sha256']='f'*64
    else:doc['artifacts']['point']['path']='../model.npz'
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match=reason):r.ShadowRegistration.load(path,expected_sha256=r._file_sha(path))


def test_disabled_cycle_has_no_io_or_registry_load(tmp_path):
    coordinator=r.ShadowCoordinator(tmp_path/'cycles',r.ShadowLedger(tmp_path/'forecasts'))
    result=coordinator.cycle(at=ORIGIN,schedule=r.ShadowSchedule(),registry_path=tmp_path/'absent',registry_sha256='',source_reader=None,model_loader=None)
    assert result['status']=='DISABLED_NO_ACTION' and not list(tmp_path.iterdir())


def test_schedule_delivery_cutoff_and_explicit_monitoring_policy():
    schedule=r.ShadowSchedule(True,120,1)
    assert schedule.origin(ORIGIN+timedelta(hours=1,minutes=59))==ORIGIN-timedelta(hours=6)
    assert schedule.origin(ORIGIN+timedelta(hours=2))==ORIGIN
    with pytest.raises(ValueError):r.ShadowSchedule(True,360,1).origin(ORIGIN)
    with pytest.raises(ValueError):r.ShadowSchedule(True,0,float('nan')).origin(ORIGIN)


def test_scheduler_publish_idempotency_and_trace(tmp_path,registration):
    import json
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    result=coordinator.cycle(**args)
    assert result['status']=='STORED_SHADOW_ONLY' and calls==['source','loader','predict']
    assert result['monitoring']['effective_last_valid_lead_hours']==357
    assert not result['production_release'] and not list(coordinator.root.glob('*.lock'))
    calls.clear();again=coordinator.cycle(**args)
    assert again['status']=='IDEMPOTENT' and calls==[] and again['receipt']==result['receipt']
    events=[json.loads(p.read_text()) for p in coordinator.root.glob('*.event.*.json')]
    assert {'STATE_VALIDATED','MODEL_LOADED','PREDICTED','FORECAST_STORED','COMPLETE'}<={e['status'] for e in events}
    assert all(e['seconds']>=0 for e in events if 'seconds' in e)


def test_recovery_after_forecast_commit_does_not_repeat_inference(tmp_path,registration,monkeypatch):
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    publish=coordinator._publish
    def interrupted(*a):raise OSError('software injected crash after forecast commit')
    monkeypatch.setattr(coordinator,'_publish',interrupted)
    with pytest.raises(OSError):coordinator.cycle(**args)
    assert calls==['source','loader','predict'] and len(list(coordinator.ledger.root.glob('*.json')))==1
    calls.clear();monkeypatch.setattr(coordinator,'_publish',publish)
    recovered=coordinator.cycle(**args)
    assert recovered['status']=='RECOVERED_STORED_FORECAST' and not calls
    assert len(list(coordinator.root.glob('*.receipt.json')))==1


def test_other_lease_never_stolen_or_removed(tmp_path,registration):
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    run_id='surface-shadow:'+str(int(ORIGIN.timestamp()//3600))+':'+registration[1]
    coordinator.root.mkdir();lock=coordinator.root/(r.ShadowLedger._key(run_id)+'.lock');lock.write_text('other live or unverified process')
    with pytest.raises(FileExistsError):coordinator.cycle(**args)
    assert lock.read_text()=='other live or unverified process' and not calls


@pytest.mark.parametrize('bad_state',['availability','source','history'])
def test_scheduler_source_fails_before_model_load(tmp_path,registration,bad_state):
    from dataclasses import replace
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    original=r.initial_state(**state())
    if bad_state=='availability':original=replace(original,available_hours=np.full(original.values.shape,original.runtime_cutoff_hour+1))
    elif bad_state=='source':original=replace(original,source_approval=replace(original.source_approval,source='other_analysis'))
    else:
        h=int(ORIGIN.timestamp()//3600)-np.arange(7,-1,-1)*6;shape=(8,7,6,3)
        x=np.ones(shape);x[:,0]=290;x[:,1]=280;x[:,6]=-5
        end=np.broadcast_to(h[:,None,None,None],shape).copy();start=end.copy();start[:,4:]-=6
        original=r.initial_state(x,h,end+1,np.zeros(shape,dtype='uint8'),start,end,origin_time=ORIGIN,runtime_cutoff=args['at'],approval=original.source_approval,payload_sha256='d'*64)
    args['source_reader']=lambda *_:original
    with pytest.raises(ValueError):coordinator.cycle(**args)
    assert calls==[] and not coordinator.ledger.root.exists()
    assert not list(coordinator.root.glob('*.lock'))


def test_artifact_mutation_during_loader_stops_prediction(tmp_path,registration):
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    def loader(reg):
        Path(reg.artifacts[0][1]).write_bytes(b'mutated')
        return lambda *_:pytest.fail('must not predict after artifact mutation')
    from pathlib import Path
    args['model_loader']=loader
    with pytest.raises(ValueError,match='artifact hash'):coordinator.cycle(**args)
    assert not coordinator.ledger.root.exists()


def test_qc_failure_not_published_and_error_text_not_logged(tmp_path,registration):
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    args['model_loader']=lambda _:lambda *_:np.full(f.SHAPE,np.nan)
    with pytest.raises(ValueError,match='QC-rejected'):coordinator.cycle(**args)
    assert not coordinator.ledger.root.exists()
    args['model_loader']=lambda _:(_ for _ in ()).throw(RuntimeError('SECRET_SIGNED_URL'))
    with pytest.raises(RuntimeError):coordinator.cycle(**args)
    assert all('SECRET_SIGNED_URL' not in p.read_text() for p in coordinator.root.iterdir())


def test_missing_ledger_for_receipt_is_not_recomputed(tmp_path,registration):
    coordinator,args,calls=cycle_fixture(tmp_path,registration)
    coordinator.cycle(**args);calls.clear()
    next(coordinator.ledger.root.glob('*.json')).unlink()  # isolated fixture corruption
    with pytest.raises(ValueError,match='Missing forecast'):coordinator.cycle(**args)
    assert not calls


def test_event_identity_does_not_depend_on_windows_clock_resolution(tmp_path,registration,monkeypatch):
    coordinator,args,_=cycle_fixture(tmp_path,registration)
    monkeypatch.setattr(r.time,'time_ns',lambda:1)
    coordinator.cycle(**args);coordinator.cycle(**args)
    import json
    events=[json.loads(p.read_text()) for p in coordinator.root.glob('*.event.*.json')]
    assert len(events)==8 and sum(e['status']=='COMPLETE' for e in events)==2
    assert all(e['recorded_at_utc'].endswith('+00:00') for e in events)

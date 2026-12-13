"""Offline software fixtures; not weather samples, expert labels or forecasts."""
from pathlib import Path
import copy
import json
import sys

import numpy as np
import pandas as pd
import pytest
import requests

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipelines.weather import pressure_pilot as p,early_benchmark as b,multilevel_readiness as e


@pytest.fixture
def config():return e.read_json(e.ROOT/'configs/weather_ai_phase4a1.json')


def test_preregistered_pilot_only_two_exact_products(config):
    plan=p.requests_plan(config)
    assert len(plan)==2
    assert [x['expected_messages'] for x in plan]==[280,28]
    assert plan[0]['request']['pressure_level']==['850','500']
    assert len(plan[0]['request']['variable'])==5
    assert plan[1]['request']['variable']==['surface_pressure']
    assert plan[0]['request']['area']==[19,104,9,114]
    assert plan[0]['request']['product_type']==['reanalysis']


@pytest.mark.parametrize('change',[{'allow_full_acquisition':True},{'allow_training':True},
    {'allow_automatic_licence_acceptance':True},{'pilot_end':'2018-02-14T18:00:00Z'},
    {'pilot_start':'2025-01-08T00:00:00Z','pilot_end':'2025-01-14T18:00:00Z'},
    {'max_payload_bytes':64*1024**2+1},{'max_submissions':3},
    {'pressure_variables':['t','q','u','v']},{'pilot_start':'2018-01-08T06:00:00Z'}])
def test_caps_and_contract_cannot_silently_expand(config,change):
    config.update(change)
    with pytest.raises(ValueError):p.requests_plan(config)


def test_research_target_is_confined(config,tmp_path,monkeypatch):
    monkeypatch.setattr(p,'ROOT',tmp_path)
    config['raw_root']='data/weather/../../production'
    with pytest.raises(ValueError):p.locations(config)


def test_paused_pilot_blocks_network_and_resume_preserves_old_handles(config,tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(p,'ROOT',tmp_path)
    root,_=p.init(config)
    state=e.read_json(root/'acquisition_state.json')
    state.update(status='PAUSED_WAITING_FOR_CDS',status_before_pause='WAITING_PROVIDER')
    state['jobs']={'pressure':{'request_id':'original-pressure','status':'DOWNLOADED'},
                   'surface_pressure':{'request_id':'original-sp','status':'accepted'}}
    p.atomic_json(root/'acquisition_state.json',state)
    def forbidden(*args,**kwargs):raise AssertionError('Network must not be called')
    monkeypatch.setattr(p,'client_for',forbidden)
    with pytest.raises(RuntimeError,match='paused'):p.poll(config)
    with pytest.raises(RuntimeError,match='paused'):p.submit(config)
    assert e.read_json(root/'acquisition_state.json')['status']=='PAUSED_WAITING_FOR_CDS'
    p.resume(config)
    resumed=e.read_json(root/'acquisition_state.json')
    assert resumed['status']=='WAITING_PROVIDER'
    assert resumed['jobs']==state['jobs'] and resumed['submissions']==0 and resumed['http_calls']==0
    capsys.readouterr()


def test_init_idempotent_and_changed_config_refused(config,tmp_path,monkeypatch):
    monkeypatch.setattr(p,'ROOT',tmp_path)
    root,report=p.init(config)
    before=(root/'acquisition_state.json').read_bytes()
    assert p.init(config)==(root,report)
    assert (root/'acquisition_state.json').read_bytes()==before
    changed=copy.deepcopy(config);changed['http_timeout_seconds']=10
    with pytest.raises(ValueError):p.init(changed)


def test_transport_cap_persisted_without_real_http(config,tmp_path,monkeypatch):
    root=tmp_path;config['max_http_calls']=1
    p.atomic_json(root/'acquisition_state.json',dict(http_calls=0,events=[]))
    called=[]
    monkeypatch.setattr(requests.Session,'request',lambda *args,**kwargs:called.append(1) or 'response')
    session=p.BudgetSession(root,config)
    assert session.get('https://cds.climate.copernicus.eu/api/example?key=SECRET')=='response'
    with pytest.raises(RuntimeError,match='Hard HTTP-call cap'):session.get('https://cds.climate.copernicus.eu/api/example')
    assert len(called)==1
    assert 'SECRET' not in (root/'acquisition_state.json').read_text()


def test_errors_do_not_serialize_secret_or_signed_url():
    response=requests.Response();response.status_code=403
    error=requests.HTTPError('https://host/?token=SECRET',response=response)
    safe=p.safe_error(error)
    assert safe['status']=='NEEDS_USER_ACTION'
    assert 'SECRET' not in json.dumps(safe)


def test_asset_retry_cap_survives_poll_restart(config,tmp_path,monkeypatch):
    monkeypatch.setattr(p,'ROOT',tmp_path);root,_=p.init(config)
    state=e.read_json(root/'acquisition_state.json')
    state['jobs']['pressure']={'download_attempts':2}
    p.atomic_json(root/'acquisition_state.json',state)
    class Asset:
        content_length=100
        location='https://official.example/data'
    with pytest.raises(RuntimeError,match='Lifetime asset retry cap'):p.download_asset(root,config,'pressure',Asset())
    assert state['payload_bytes_received']==0


def frame():
    return pd.DataFrame(dict(run_time_utc=pd.to_datetime(['2025-01-16T00:00Z']),valid_time_utc=pd.to_datetime(['2025-01-16T06:00Z']),
        lead_time_hours=[6],latitude=[14.75],longitude=[108.75],target=['2t']))


def test_exact_identity_adapter_and_near_coordinate_rejection():
    f=frame();origin=int(f.run_time_utc.astype('int64').iloc[0]//3_600_000_000_000)
    schema=dict(latitude=[14.75,14.5,14.25,14,13.75,13.5],longitude=[108.75,109,109.25])
    keys,mask,targets,_,_=b.key_adapter(f,np.array([origin]),schema)
    assert keys.tolist()==[0] and mask.tolist()==[True] and targets.tolist()==[0]
    f.latitude+=1e-7
    with pytest.raises(ValueError):b.key_adapter(f,np.array([origin]),schema)


def test_reference_rounding_tolerance_is_not_forecast_error_metric():
    ref=np.array([[[[300.00001]]]])
    good,rows=b.reference_check(ref,[300],[0],[0])
    assert good.tolist()==[True]
    bad,rows=b.reference_check(ref,[301],[0],[0])
    assert bad.tolist()==[False] and rows[0]['reference_mismatches']==1
    assert not any(k in rows[0] for k in ['MAE','RMSE','skill'])


def test_invalid_future_identity_refused():
    f=frame();f.valid_time_utc+=pd.Timedelta(hours=6)
    with pytest.raises(ValueError):b.key_adapter(f,np.array([482496]),dict(latitude=[14.75],longitude=[108.75]))


def test_decode_and_independent_numeric_fixture(config,tmp_path,monkeypatch,capsys):
    """Synthetic ecCodes files test byte offset/terrain policy, not research data."""
    import eccodes as ec
    monkeypatch.setattr(p,'ROOT',tmp_path)
    root,report=p.init(config)
    state=e.read_json(root/'acquisition_state.json')
    def message(date,hour,var,level):
        g=ec.codes_grib_new_from_samples('regular_ll_sfc_grib1' if var=='sp' else 'regular_ll_pl_grib1')
        for key,value in [('Ni',41),('Nj',41),('latitudeOfFirstGridPointInDegrees',19.),('latitudeOfLastGridPointInDegrees',9.),
            ('longitudeOfFirstGridPointInDegrees',104.),('longitudeOfLastGridPointInDegrees',114.),
            ('iDirectionIncrementInDegrees',.25),('jDirectionIncrementInDegrees',.25),('jScansPositively',0),
            ('dataDate',date),('dataTime',hour*100),('step',0),('class','ea'),('dataType','an'),
            ('paramId',dict(t=130,q=133,u=131,v=132,z=129,sp=134)[var])]:ec.codes_set(g,key,value)
        if var!='sp':ec.codes_set(g,'level',level)
        value=dict(t=290.,q=.01,u=3.,v=-2.,z=50000.,sp=100000.)[var]
        values=np.full(1681,value)
        if var=='sp':values[0]=80000.
        ec.codes_set_values(g,values)
        return g
    for name in ['pressure','surface_pressure']:
        path=root/'raw'/f'{name}.grib'
        with path.open('wb') as f:
            for ts in pd.date_range(config['pilot_start'],config['pilot_end'],freq='6h'):
                for level in ([850,500] if name=='pressure' else [0]):
                    for var in (config['pressure_variables'] if name=='pressure' else ['sp']):
                        g=message(int(ts.strftime('%Y%m%d')),ts.hour,var,level)
                        try:ec.codes_write(g,f)
                        finally:ec.codes_release(g)
        state['jobs'][name]=dict(status='DOWNLOADED',raw_path=path.relative_to(tmp_path).as_posix(),sha256=e.digest(path),
            bytes=path.stat().st_size,request_id='synthetic-fixture-not-a-real-job',dataset=name,downloaded_at=p.now())
    state['status']='DOWNLOADED';p.atomic_json(root/'acquisition_state.json',state)
    p.decode_pilot(config)
    qc=np.load(root/'canonical/qc.npy',allow_pickle=False)
    assert qc.shape==(28,2,5,41,41)
    assert (qc[:,0,:,0,0]==4).all() and (qc[:,1,:,0,0]==0).all()
    receipt=p.verify_numeric(config)
    assert receipt['status']=='VERIFIED' and receipt['max_absolute_difference']==0
    assert receipt['comparisons']>=106
    with pytest.raises(FileExistsError):p.decode_pilot(config)
    capsys.readouterr()

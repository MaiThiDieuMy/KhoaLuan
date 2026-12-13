"""Synthetic software fixtures only; no local weather fitting/evaluation."""
import ast
from datetime import datetime,timezone,timedelta
from pathlib import Path
import shutil
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from training.weather_ai_probabilistic import surface_l8 as s
from pipelines.weather import surface_l8_probability as t
from pipelines.weather import surface_probability as interface


def point_cube():
    from pipelines.weather import surface_forecast as f
    now=datetime(2026,1,1,tzinfo=timezone.utc);values=synthetic(1)[0][0].reshape(f.SHAPE)
    return f.ForecastCube.create(run_id='fixture',issue_time=now,produced_at=now+timedelta(hours=1),available_at=None,
        mode='retrospective',values=values,provenance=f.Provenance('ERA5_AI','fixture',s.MODEL,{'fixture':'a'*64},initial_state_source='ERA5_final',independent_ai=True))


def synthetic(n=24):
    rng=np.random.default_rng(17);p=rng.normal(size=(n,60,7,18)).astype(np.float32)
    p[:,:,0]+=290;p[:,:,1]+=280;p[:,:,4:6]=np.abs(p[:,:,4:6]);p[:,:,6]=-np.abs(p[:,:,6])
    y=p.astype(float)+rng.normal(0,.3,p.shape);y[:,:,4:6]=np.maximum(y[:,:,4:6],0);y[:,:,1]=np.minimum(y[:,:,1],y[:,:,0])
    y[:,:,4,0]=15; y[:,:,4,1]=0
    return p,y


def test_support_not_replicated_independence_and_abstain():
    cfg=s.config();h=np.arange(1000,1000+6*24,6,dtype=np.int64);p,y=synthetic()
    r=s.support(p[:,0,4],y[:,0,4],h,6,'ge10',cfg)
    assert r['physical_labels']==24*18 and r['n_effective_independent'] is None
    assert not r['supported'] and 'valid_days' in r['reason']


def test_coherence_preserves_missing_events():
    p=np.broadcast_to([.6,.8,np.nan,.2,np.nan],(2,60,18,5)).copy()
    q=s.coherent(p)
    assert np.isnan(q[...,2]).all() and np.isnan(q[...,4]).all()
    assert np.allclose(q[0,0,0,:2],[.7,.7]) and (q[...,1]>=q[...,3]).all()


def test_physical_projection_is_explicit():
    p,_=synthetic(2);q=np.repeat(p[...,None],3,-1)
    q[...,0]+=2;q[...,2]-=2;q[:,:,4:6]-=5;q[:,:,1]+=30
    projected=s.project_quantiles(q)
    assert (np.diff(projected,axis=-1)>=0).all() and (projected[:,:,4:6]>=0).all()
    assert (projected[:,:,1]<=projected[:,:,0]).all() and np.array_equal(projected[:,:,6],np.sort(q[:,:,6],axis=-1))


def test_local_worker_guard(tmp_path):
    with pytest.raises(RuntimeError):s.require_kaggle(tmp_path)


def test_notebook_parse_checkpoint_and_extracted_input():
    nb=t.make_notebook('a'*64,'input.zip')
    for c in nb['cells']:
        if c['cell_type']=='code':ast.parse(''.join(c['source']))
    assert 'CHECKPOINT=None' in ''.join(nb['cells'][1]['source'])
    assert 'INPUT.is_dir()' in ''.join(nb['cells'][1]['source'])
    assert 'surface_l8_ai_mos_v1_20261124' not in ''.join(nb['cells'][1]['source'])


def test_partial_exceedance_interface_flag_and_order():
    probs=np.broadcast_to([.5,.3,np.nan,np.nan],(60,6,3,4)).copy()
    meta=interface.Calibration('empirical','calibration_fit',s.MODEL,'a'*64,'b'*64)
    kwargs=dict(point=point_cube(),model_version='fixture',raw_prediction_sha256='a'*64,rain_exceedance=probs,
        calibration={'rain_exceedance':meta})
    with pytest.raises(ValueError):interface.ProbabilityForecast.create(**kwargs)
    f=interface.ProbabilityForecast.create(**kwargs,uncertainty_flags=('NO_OPERATIONAL_WARNING_APPROVAL','PARTIAL_RAIN_ABSTENTION'))
    assert f.summary()['rain_exceedance_available_by_threshold']['5.0']==0
    probs[...,3]=.8
    with pytest.raises(ValueError):interface.ProbabilityForecast.create(**kwargs,uncertainty_flags=('NO_OPERATIONAL_WARNING_APPROVAL','PARTIAL_RAIN_ABSTENTION'))


def test_full_synthetic_worker_resume_package_import(tmp_path,monkeypatch):
    cfg=s.config();cfg['bootstrap_days']=[1,2];cfg['bootstrap_replicates']=8
    cfg['guards']=dict(cases=2,valid_days=2,occupied_30day_blocks=1,score_values=2)
    cfg['quantile_guards']=dict(cases=2,origin_days=2);cfg['role_counts']=[24,24,24]
    points={};truth={};hours={}
    for role,date in zip(s.ROLES,['2022-01-16','2022-07-16','2023-01-16']):
        points[role],truth[role]=synthetic();hours[role]=(pd.date_range(date,periods=24,freq='6h',tz='UTC').asi8//3_600_000_000_000).astype(np.int64)
    class Tiny:
        def __init__(self,root):self.root=Path(root);self.hours=hours
        def load(self,role):return hours[role],points[role],truth[role]
    root=tmp_path/'input';root.mkdir();s.write(root/'config.json',cfg)
    s.write(root/'binding.json',dict(source_model=s.MODEL,selected_stream='M0',role_hashes={r:s.a.fingerprint(h) for r,h in hours.items()}))
    (root/'PROTOCOL.md').write_text(t.PROTOCOL,encoding='utf-8')
    for role in s.ROLES:
        folder=root/'inputs'/role;s.save(folder/'origin_hour.npy',hours[role]);s.save(folder/'point.npy',points[role]);s.save(folder/'reference.npy',truth[role])
    for name in s.SOURCE+['requirements.txt']:
        dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(t.ROOT/name,dest)
    s.write(root/'input_manifest.json',dict(files={p.relative_to(root).as_posix():s.sha(p) for p in root.rglob('*') if p.is_file()}))
    monkeypatch.setattr(s,'Data',Tiny);monkeypatch.setattr(s,'require_kaggle',lambda root:None)
    monkeypatch.setattr(s,'software_tests',lambda root:SimpleNamespace(returncode=0,stdout='nested fixture test stub'))
    monkeypatch.setattr(t.mos,'check_production_guard',lambda:'PASS')
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=16*1024**3))
    monkeypatch.setattr(s.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*1024**3))
    run=s.ID+'_fixture'
    for stage in ['preflight','fit','predict_selection','select']:s.worker(root,run,stage)
    s.worker(root,run,'predict_selection') # later stages must not mutate committed raw products
    checkpoint=tmp_path/'checkpoint.zip';s.worker(root,run,'checkpoint',checkpoint)
    resumed=tmp_path/'resumed_input';shutil.copytree(root,resumed,ignore=shutil.ignore_patterns('runs'))
    s.worker(resumed,run,'restore',checkpoint);root=resumed
    s.worker(root,run,'fit') # restored committed lead models verified, never fitted again
    for stage in ['predict_audit','evaluate','seal','package']:s.worker(root,run,stage)
    archive=tmp_path/'weather_ai_surface_l8_probability_results.zip'
    result=t.import_result(archive,archive.with_suffix('.checksum.json'),root,s.sha(root/'input_manifest.json'),tmp_path/'accepted',True)
    assert result['imported'] and result['cleanup']=='PASS'
    out=root/'runs'/run;lock=s.read(out/'selection_lock.json');assert not lock['audit_used']
    assert len(pd.read_csv(out/'quantile_metrics.csv'))>0 and (out/'figures/pinball.png').exists()
    # Conditional gt0 complete separation abstains; never returns transformed raw score as calibrated probability.
    records=s.models(out);q=s.predict(points[s.ROLES[2]][:2],records)
    assert np.all(np.diff(q['Q_conditional'],axis=-1)>=0)
    product=t.forecast(point_cube(),records,lock,'a'*64,lock['fit_origin_sha256'])
    assert product.summary()['complete_all_seven_target_quantiles']
    assert product.summary()['full_distribution_CRPS'].startswith('NOT_AVAILABLE')
    # Native compact Data checks the same synthetic field/role contract.
    original=s.Data;monkeypatch.undo()
    actual=s.Data(root);assert len(actual.hours['probability_fit'])==24

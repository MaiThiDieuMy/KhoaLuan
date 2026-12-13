"""Synthetic software checks only; no ERA5 fitting or weather evaluation locally."""
from pathlib import Path
from types import SimpleNamespace
import ast
import hashlib
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from training.weather_ai_surface import ai_mos as a
from pipelines.weather import surface_ai_mos as transport


def test_feature_contract_known_inputs():
    cfg=a.config();h=np.array([438648,438654],dtype=np.int64)
    p=np.ones((2,60,7,18),dtype=np.float32)
    x=a.features(p,h,0,cfg)
    assert x.shape==(2160,13) and np.isfinite(x).all()
    assert np.array_equal(x[:,0],np.ones(2160))
    assert list(x[0,1:3])==pytest.approx([6/360,np.log(7)/np.log(361)])
    p[:,:,1]=1e6
    assert np.array_equal(a.features(p,h,0,cfg),x) # no other target/future truth input


def test_ridge_and_offset_sign_and_scaling():
    cfg=a.config();h=np.arange(438648,438648+8*6,6,dtype=np.int64)
    rng=np.random.default_rng(1);p=rng.normal(size=(8,60,7,18)).astype(np.float32);y=p.astype(float)+2
    s=a.sufficient(p,y,h,cfg)
    model=a.solve(s,h,dict(arm='OFFSET_30',kind='offset',value=30),cfg,'synthetic')
    corrected=a.apply(p,h,model,cfg)
    assert np.allclose(corrected-p,2*2/(2+30),atol=1e-6)
    ridge=a.solve(s,h,dict(arm='RIDGE_0.1',kind='ridge',value=.1),cfg,'synthetic')
    assert np.allclose(a.apply(p,h,ridge,cfg),y,atol=1e-6)
    identity=a.solve(s,h,dict(arm='M0',kind='identity',value=0),cfg,'synthetic')
    assert np.array_equal(a.apply(p,h,identity,cfg),p)


def test_actual_label_purge_and_embargo():
    h=pd.date_range('2022-06-30','2022-07-16',freq='6h',tz='UTC').asi8//3_600_000_000_000
    roles=a.role_table(h)
    assert (roles.role=='excluded_embargo').sum()==60
    a.boundary(h[:4],h[-1:])
    with pytest.raises(ValueError):a.boundary([0],[360])
    a.boundary([0],[366])


def test_selection_rejects_outer_role_and_undefined():
    r=dict(arm='M0',order=0,role='audit',primary_score=1,rain_MAE=1,rain_RMSE=1,rain_mean_CSI=0)
    with pytest.raises(ValueError):a.v.choose_candidates([r])
    r.update(role='selection',rain_mean_CSI=np.nan)
    with pytest.raises(ValueError):a.v.choose_candidates([r])


def test_rain_no_warning_na_and_physical_counts():
    r=a.v.rain(np.zeros(4),np.array([0,1,10,20]),10)
    assert r['hits']==0 and r['misses']==2 and r['FAR'] is None and r['CSI']==0


def test_bootstrap_calendar_and_pairing():
    h=np.arange(100*24,112*24,6,dtype=np.int64);p=np.ones((len(h),4,18));y=p*0
    s=a.v.origin_stats(p,y);stats=np.c_[s,s[:,1:]];events=a.v.origin_events(p,y,.1)
    d,ed,starts,draws=a.bootstrap(h,stats,events,events,2,20,7)
    assert d.shape==(20,3) and np.all(d==0) and np.all(ed[np.isfinite(ed)]==0)
    assert starts[0]==100 and draws.shape==(20,6)
    with pytest.raises(ValueError):a.bootstrap(h[np.r_[0:4,8:len(h)]],stats[np.r_[0:4,8:len(h)]],events[np.r_[0:4,8:len(h)]],events[np.r_[0:4,8:len(h)]],2,20,7)


def test_local_execution_rejected(tmp_path):
    with pytest.raises(RuntimeError):a.require_kaggle(tmp_path)


def test_notebook_zip_and_extracted_loader():
    notebook=transport.make_notebook('a'*64,'input.zip')
    for cell in notebook['cells']:
        if cell['cell_type']=='code':ast.parse(''.join(cell['source']))
    setup=''.join(notebook['cells'][1]['source'])
    assert 'INPUT.is_dir()' in setup and "rglob('input_manifest.json')" in setup and 'PIN' in setup


def test_full_fixture_worker_and_trusted_import(tmp_path,monkeypatch):
    """Exercise actual stage branches, plotting, package, structural importer on synthetic data."""
    cfg=a.config();cfg.update(bootstrap_days=[1,2],bootstrap_replicates=8,chunk_origins=12)
    rng=np.random.default_rng(9);roles={};points={};truth={}
    dates=['2020-01-16','2021-01-16','2022-01-16','2022-07-01','2022-07-16','2023-01-16']
    for role,date in zip(a.ROLES,dates):
        h=pd.date_range(date,periods=24,freq='6h',tz='UTC').asi8//3_600_000_000_000
        roles[role]=h.astype(np.int64)
        p=rng.normal(size=(24,60,7,18)).astype(np.float32)
        p[:,:,0:2]+=280;p[:,:,4:6]=np.abs(p[:,:,4:6]);p[:,:,6]=-np.abs(p[:,:,6])
        points[role]=p;truth[role]=p.astype(float)+.3
        truth[role][:,:,4,0]=15 # synthetic rare-event support, no real weather
    class Tiny:
        def __init__(self,root):self.root=Path(root);self.hours=np.concatenate(list(roles.values()))
        def role_hours(self,role):return roles[role]
        def load(self,role):
            rr=[role] if isinstance(role,str) else role
            return np.concatenate([roles[r] for r in rr]),np.concatenate([points[r] for r in rr]),np.concatenate([truth[r] for r in rr])
        def close(self):pass
    root=tmp_path/'input';root.mkdir();a.write(root/'config.json',cfg)
    a.write(root/'upstream_bindings.json',dict(fixture_only=True));(root/'PROTOCOL.md').write_text(transport.PROTOCOL)
    pd.DataFrame([dict(origin_hour=h,role=r) for r in a.ROLES for h in roles[r]]).to_csv(root/'downstream_roles.csv',index=False)
    (root/'baseline').mkdir();a.save(root/'baseline/fixture.npy',points['mos_fit'])
    for name in a.SOURCE+['training/weather_ai_surface/ai_mos_oof.py','requirements.txt']:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(transport.ROOT/name,target)
    a.write(root/'input_manifest.json',dict(files={str(p.relative_to(root)).replace('\\','/'):a.sha(p) for p in root.rglob('*') if p.is_file()}))
    monkeypatch.setattr(a,'Data',Tiny);monkeypatch.setattr(a,'require_kaggle',lambda root:None)
    monkeypatch.setattr(a,'software_tests',lambda root:SimpleNamespace(returncode=0,stdout='synthetic nested software test stub'))
    monkeypatch.setattr(transport,'check_production_guard',lambda:'PASS') # synthetic import has no production deployment
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=16*1024**3))
    monkeypatch.setattr(a.shutil,'disk_usage',lambda root:SimpleNamespace(free=20*1024**3))
    run=a.ID+'_fixture'
    for stage in ['preflight','fit_select','refit_predict','evaluate','seal','package']:a.worker(root,run,stage)
    a.worker(root,run,'fit_select') # verified idempotent completed stage
    archive=tmp_path/'weather_ai_surface_ai_mos_results.zip';side=archive.with_suffix('.checksum.json')
    pin=a.sha(root/'input_manifest.json')
    result=transport.import_ai_mos(archive,side,root,pin,destination=tmp_path/'accepted',execute=True)
    assert result['imported'] and result['cleanup']=='PASS' and result['fixture_values']>0
    out=root/'runs'/run
    lock=a.read(out/'selection_lock.json');assert not lock['post_roles_used']
    assert (out/'figures/retrospective_audit.png').exists()
    assert pd.read_csv(out/'rain_label_support.csv').unique_positive_labels.max()>0
    # Correction binding does not manufacture probability forecasts or final transfer approval.
    binding=a.read(out/'probabilistic_binding.json');assert not binding['final_weight_transfer_accepted'] and binding['CRPS'] is None
    a.write(out/'models/refit/M0.json',dict(bad=True))
    with pytest.raises(ValueError):a.worker(root,run,'fit_select')

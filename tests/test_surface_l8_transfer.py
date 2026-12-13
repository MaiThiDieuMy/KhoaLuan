"""Frozen transfer software checks. All numerical fixtures are synthetic."""
import ast
from datetime import datetime,timezone,timedelta
from pathlib import Path
import shutil
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pipelines.weather import surface_l8_transfer as t
from training.weather_ai_probabilistic import surface_l8 as s
from training.weather_ai_probabilistic import final_transfer as w


def fixture():
    rng=np.random.default_rng(19);p=rng.normal(size=(24,60,7,18)).astype('float32')
    p[:,:,0]+=290;p[:,:,1]+=280;p[:,:,4:6]=np.abs(p[:,:,4:6]);p[:,:,6]=-np.abs(p[:,:,6])
    y=p.astype('float64')+.2;y[:,:,4,0]=15;y[:,:,4,1]=0
    records=[]
    for j in range(60):
        events=[]
        for k,f in enumerate([.9,.7,.4,.2,.1]):
            available=k!=4 or j>=50
            events.append(dict(frequency=f if available else None,
                calibrator=dict(status='FITTED',type='isotonic',x=[0.,1.],y=[f/2,f]) if available else None))
        records.append(dict(empirical=[[280,290,300],[275,280,285],[-2,0,2],[-2,0,2],[0,1,3],[0,1,3],[-3,-2,-1]],
            residual=[[-1,0,1]]*7,rain_edges=[.5,1,2],rain_bins=[dict(quantiles=[0,1,3])]*4,events=events))
    lock=dict(source_model=s.MODEL,fit_origin_sha256='a'*64,audit_used=False,
        quantile_banks=['Q_conditional']*7,probability_banks=['P_conditional']*60)
    cfg=s.config();cfg.update(id=t.ID,source_model=t.FINAL_M0,bootstrap_days=[1,2],bootstrap_replicates=8,role_counts=[24,24])
    binding=dict(source_probability_model=s.MODEL,target_final_model=t.FINAL,target_final_M0_model=t.FINAL_M0,
        identity_parameters_sha256='b'*64,selection_lock_sha256='c'*64,channels=cfg['channels'],units=cfg['units'],
        feature_contract=dict(latitude=[14.75,14.5,14.25,14,13.75,13.5],longitude=[108.75,109,109.25]),
        cohorts={r:dict(origins=24) for r in t.ROLES})
    return p,y,records,lock,cfg,binding


def test_contract_and_explicit_typed_transfer():
    from pipelines.weather import surface_forecast as f
    p,_,records,lock,_,binding=fixture();now=datetime(2026,1,1,tzinfo=timezone.utc)
    point=f.ForecastCube.create(run_id='fixture',issue_time=now,produced_at=now+timedelta(hours=1),available_at=None,
        mode='retrospective',values=p[0].reshape(f.SHAPE),provenance=f.Provenance('ERA5_AI','fixture',t.FINAL,{'fixture':'d'*64},initial_state_source='ERA5_final',independent_ai=True))
    product=t.forecast(point,records,lock,binding)
    assert np.array_equal(product.point.values,point.values)
    assert product.point.provenance.model_version==t.FINAL_M0
    assert product.summary()['complete_all_seven_target_quantiles']
    assert product.summary()['rain_exceedance_available_by_threshold']['10.0']==10*18
    assert product.summary()['full_distribution_CRPS'].startswith('NOT_AVAILABLE')
    with pytest.raises(ValueError):t.forecast(point,records,lock,{**binding,'target_final_model':'old_TCN'})
    q,p=s.selected(s.predict(p[:1],records),lock);p[:,:1,:,4]=0
    with pytest.raises(ValueError,match='abstention'):t.contract(q,p)


@pytest.mark.parametrize('failure',['late','missing','gap','qc','units'])
def test_initial_state_abstains(failure):
    *_,binding=fixture();h=np.arange(0,48,6,dtype=np.int64);available=h.copy();quality=np.zeros((8,7,6,3),dtype=np.uint8)
    kwargs=dict(origin_hour=42,channels=binding['channels'],units=binding['units'],latitude=binding['feature_contract']['latitude'],
        longitude=binding['feature_contract']['longitude'],qc=quality,source='explicit_fixture_delivery',binding=binding)
    accepted=t.initial_state(np.ones((8,7,6,3)),h,available,42,**kwargs)
    assert not accepted['operational_approval'] and not accepted['domain_equivalence_verified']
    if failure=='late':available[-1]=43
    elif failure=='missing':available=None
    elif failure=='gap':h[1]+=1
    elif failure=='qc':quality[0,0,0,0]=1
    else:kwargs['units']=['unknown']*7
    with pytest.raises(ValueError):t.initial_state(np.ones((8,7,6,3)),h,available,42,**kwargs)


def test_notebook_has_only_frozen_stages():
    nb=t.notebook_content('a'*64,'fixture.zip');text='\n'.join(''.join(c['source']) for c in nb['cells'])
    for c in nb['cells']:
        if c['cell_type']=='code':ast.parse(''.join(c['source']))
    assert 'INPUT.is_dir()' in text and 'CHECKPOINT=None' in text
    assert "worker('fit')" not in text and "worker('select')" not in text
    assert 'training.weather_ai_probabilistic.final_transfer' in text
    assert t.ID+'_run01' in text


def test_synthetic_forward_evaluate_resume_package_import(tmp_path,monkeypatch):
    p,y,records,lock,cfg,binding=fixture();root=tmp_path/'input';root.mkdir()
    for name,obj in [('config.json',cfg),('binding.json',binding),('selection_lock.json',lock)]:s.write(root/name,obj)
    for lead,record in zip(range(6,361,6),records):s.write(root/f'models/lead{lead:03d}/parameters.json',record)
    for role,date in zip(t.ROLES,['2024-01-16','2025-01-16']):
        h=(pd.date_range(date,periods=len(p),freq='6h',tz='UTC').asi8//3_600_000_000_000).astype(np.int64)
        dest=root/'inputs'/role
        s.save(dest/'origin_hour.npy',h);s.save(dest/'point.npy',p);s.save(dest/'reference.npy',y)
    for name in t.SOURCE:
        dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(t.ROOT/name,dest)
    (root/'requirements.txt').write_text('fixture',encoding='utf-8');(root/'PROTOCOL.md').write_text(t.PROTOCOL,encoding='utf-8')
    t.forward(root);before=s.sha(root/'forward_contract_checks.csv');t.forward(root)
    assert s.sha(root/'forward_contract_checks.csv')==before
    assert s.read(root/'forward_receipt.json')['local_full_evaluation'] is False
    s.write(root/'input_manifest.json',dict(files={p.relative_to(root).as_posix():s.sha(p) for p in root.rglob('*') if p.is_file()}))
    monkeypatch.setattr(s,'require_kaggle',lambda root:None)
    monkeypatch.setattr(w,'software_tests',lambda root:SimpleNamespace(returncode=0,stdout='nested fixture stub'))
    monkeypatch.setattr(t.mos,'check_production_guard',lambda:'PASS')
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=16*1024**3))
    monkeypatch.setattr(s.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*1024**3))
    run=t.ID+'_fixture'
    with pytest.raises(ValueError,match='No training'):w.worker(root,run,'fit')
    w.worker(root,run,'preflight');checkpoint=tmp_path/'checkpoint.zip';w.worker(root,run,'checkpoint',checkpoint)
    resumed=tmp_path/'resumed';shutil.copytree(root,resumed,ignore=shutil.ignore_patterns('runs'))
    w.worker(resumed,run,'restore',checkpoint);w.worker(resumed,run,'preflight')
    for stage in ['evaluate','seal','package']:w.worker(resumed,run,stage)
    out=resumed/'runs'/run
    frame=pd.read_csv(out/'quantile_metrics.csv');assert set(frame.role)==set(t.ROLES)
    assert len(pd.read_csv(out/'paired_CI.csv').role.unique())==2
    assert len(pd.read_csv(out/'figure_index.csv'))==4
    archive=tmp_path/'weather_ai_surface_l8_transfer_results.zip'
    result=t.import_result(archive,archive.with_suffix('.checksum.json'),root,s.sha(root/'input_manifest.json'),tmp_path/'accepted',True)
    assert result['imported'] and result['cleanup']=='PASS' and not result['full_metric_recomputation']

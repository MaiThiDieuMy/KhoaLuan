"""Synthetic contract and cached-common-cohort fixtures; no real weather scoring."""
from pathlib import Path
from types import SimpleNamespace
import ast
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from pipelines.weather import forecast_engine as e
from training.weather_ai_probabilistic import common_cohort as c
from training.weather_ai_probabilistic import surface_l8 as s
from pipelines.weather import surface_l8_transfer as t


def arrays(n=8):
    p=np.ones((n,60,7,18),dtype=np.float32);p[:,:,0]=290;p[:,:,1]=280;p[:,:,6]=-1
    y=p.astype(np.float64);y[:,:,4,0]=12;y[:,:,4,1]=0
    q=np.stack([p-1,p,p+1],axis=-1);q[:,:,4:6]=np.maximum(q[:,:,4:6],0)
    prob=np.broadcast_to(np.array([.8,.6,.4,.2,.1],np.float32),(n,60,18,5)).copy();prob[:,:50,:,4]=np.nan
    mask=np.ones_like(p,bool);mask[0]=False;mask[-1,0,0,0]=False
    return p,y,q,prob,mask


def engine_folder(root):
    p,y,q,prob,_=arrays();root.mkdir()
    for role,day in zip(t.ROLES,['2024-01-16','2025-01-16']):
        h=(pd.date_range(day,periods=len(p),freq='6h',tz='UTC').asi8//3_600_000_000_000).astype(np.int64)
        for name,a in [('origin_hour',h),('point',p),('reference',y)]:s.save(root/'inputs'/role/(name+'.npy'),a)
        for name,a in [('Q_selected',q),('P_selected',prob)]:s.save(root/'predictions'/role/(name+'.npy'),a)
    s.write(root/'binding.json',dict(target_final_model=t.FINAL,surface_manifest_sha256='a'*64,selection_lock_sha256='b'*64))
    s.write(root/'selection_lock.json',dict(audit_used=False,fit_origin_sha256='c'*64));s.write(root/'config.json',s.config())
    s.write(root/'scientific_receipt.json',dict(target_model=t.FINAL_M0,fitting=False,selection_changed=False,base_inference=False))
    s.write(root/'import_receipt.json',dict(imported=True,cleanup='PASS'))
    s.write(root/'experiment_manifest.json',dict(files={p.relative_to(root).as_posix():s.sha(p) for p in root.rglob('*') if p.is_file()}))
    return e.ForecastEngine(root,expected_manifest_sha256=s.sha(root/'experiment_manifest.json'))


def test_engine_cached_output_is_explicit_replay_and_json_null(tmp_path):
    engine=engine_folder(tmp_path/'engine');catalog=engine.catalog();role=t.ROLES[0];run=catalog['roles'][role]['first_run']
    result=engine.document(run);json.dumps(result,allow_nan=False)
    assert result['point']['available_at'] is None and result['point']['mode']=='retrospective'
    assert result['valid_times'][-1]=='2024-01-31T00:00:00+00:00'
    assert result['rain_exceedance'][0][0][0][-1] is None
    assert result['rain_exceedance'][50][0][0][-1] is not None
    assert result['chain'][1]=='M0_identity' and result['warning_approval'] is False
    with pytest.raises(FileNotFoundError):engine.get('surface_l8_'+role+'_1')
    assert engine.probability(run) is engine.probability(run)


def test_changed_cached_payload_is_rejected(tmp_path):
    engine=engine_folder(tmp_path/'engine');name='predictions/'+t.ROLES[0]+'/Q_selected.npy'
    (engine.root/name).write_bytes(b'changed')
    with pytest.raises(ValueError,match='artifact changed'):engine.probability(engine.catalog()['roles'][t.ROLES[0]]['first_run'])


def test_api_uses_one_bound_packet_for_point_and_probability(tmp_path,monkeypatch):
    from datetime import datetime,timedelta,timezone
    from fastapi.testclient import TestClient
    from app.services.weather.surface_shadow import create_shadow_app
    engine=engine_folder(tmp_path/'engine');hour=int(engine.hours[t.ROLES[0]][0]);origin=datetime.fromtimestamp(hour*3600,timezone.utc)
    def second_read(_):raise AssertionError('A separate point lookup can race cache eviction')
    monkeypatch.setattr(engine,'get',second_read)
    app=create_shadow_app(engine,enabled=True,now=lambda:origin+timedelta(days=16),probability_loader=engine.probability)
    response=TestClient(app).get('/api/research/weather/surface15d',params=dict(run_id=engine.run_id(t.ROLES[0],hour),
        latitude=14.75,longitude=108.75,start=origin.isoformat(),end=(origin+timedelta(hours=360)).isoformat()))
    assert response.status_code==200 and len(response.json()['uncertainty']['values'])==60


def test_common_worker_full_fixture_checkpoint_export_import(tmp_path,monkeypatch):
    p,y,q,prob,mask=arrays();root=tmp_path/'input';root.mkdir();cfg=s.config();cfg.update(id=c.ID,bootstrap_days=[1,2],bootstrap_replicates=8)
    for role,day in zip(t.ROLES,['2024-01-16','2025-01-16']):
        h=(pd.date_range(day,periods=len(p),freq='24h',tz='UTC').asi8//3_600_000_000_000).astype(np.int64)
        for name,array in [('origin_hour',h),('point',p),('reference',y),('common_mask',mask),('Q_empirical',q+1),('Q_selected',q),('P_empirical',prob),('P_selected',prob)]:s.save(root/'data'/role/(name+'.npy'),array)
    for name,obj in [('config.json',cfg),('binding.json',{}),('matching_checks.csv',{})]:
        if name.endswith('.json'):s.write(root/name,obj)
        else:(root/name).write_text('fixture\n',encoding='utf-8')
    (root/'PROTOCOL.md').write_text(c.PROTOCOL,encoding='utf-8');(root/'requirements.txt').write_text('fixture',encoding='utf-8')
    for name in c.SOURCE:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(t.ROOT/name,target)
    s.write(root/'input_manifest.json',dict(files={p.relative_to(root).as_posix():s.sha(p) for p in root.rglob('*') if p.is_file()}))
    monkeypatch.setattr(s,'require_kaggle',lambda root:None)
    monkeypatch.setattr(c,'software_tests',lambda root:SimpleNamespace(returncode=0,stdout='fixture nested test stub'))
    monkeypatch.setattr(t.mos,'check_production_guard',lambda:'PASS')
    import psutil
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=16*2**30));monkeypatch.setattr(c.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*2**30))
    run=c.ID+'_fixture';c.worker(root,run,'preflight')
    checkpoint=tmp_path/'checkpoint.zip';c.worker(root,run,'checkpoint',checkpoint)
    restored=tmp_path/'restored';shutil.copytree(root,restored,ignore=shutil.ignore_patterns('runs'));c.worker(restored,run,'restore',checkpoint)
    for stage in ['preflight','evaluate','seal','package']:c.worker(restored,run,stage)
    out=restored/'runs'/run;d=pd.read_csv(out/'quantile_metrics.csv',low_memory=False)
    assert set(d.role)==set(t.ROLES)
    short=d[(d.dimension=='lead_group')&(d.stratum=='6_24h')&(d.target=='2t')]
    assert (short.N==7*4*18-1).all() # zero-support origin retained, plus one missing cell
    ci=pd.read_csv(out/'paired_CI.csv');assert len(ci)==192 and set(ci.role)==set(t.ROLES)
    assert len(pd.read_csv(out/'figure_index.csv'))==4
    archive=tmp_path/'weather_ai_probability_common_results.zip'
    result=c.import_result(archive,archive.with_suffix('.checksum.json'),root,s.sha(root/'input_manifest.json'),tmp_path/'accepted',True)
    assert result['imported'] and not result['full_metric_recomputation']


def test_benchmark_does_not_score_weather_on_local(tmp_path):
    with pytest.raises(RuntimeError):c.evaluate(tmp_path,tmp_path,{})


def test_notebook_and_source_closure():
    nb=t.notebook_content('a'*64,'fixture.zip')
    for cell in nb['cells']:
        if cell['cell_type']=='code':ast.parse(''.join(cell['source']))
    for name in c.SOURCE:assert (t.ROOT/name).is_file()

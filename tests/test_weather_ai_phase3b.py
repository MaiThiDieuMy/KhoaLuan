"""Small synthetic fixtures only: never score repository weather data here."""
import importlib.util
import json
from pathlib import Path, PurePosixPath
import stat
import zipfile

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('phase3b_tested_pipeline',ROOT/'kaggle/weather_ai/phase3b/pipeline.py')
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)


def test_continuous_sign_and_units():
    r=b.continuous([1,2,3],[2,2,1])
    assert r['N']==3 and r['MAE']==1 and r['RMSE']==pytest.approx(np.sqrt(5/3)) and r['Bias']==pytest.approx(-1/3)


def test_continuous_empty_is_missing():
    assert b.continuous([],[])==dict(N=0,MAE=None,RMSE=None,Bias=None)


def test_pair_orientation_keeps_both_named_baselines():
    assert b.orient_pair('B1','RAW_deaccumulated')==('RAW_deaccumulated','B1')
    assert b.orient_pair('B2','RAW_deaccumulated')==('B2','RAW_deaccumulated')
    assert b.orient_pair('B1','B2')==('B2','B1')
    assert b.orient_pair('B2','R2')==('R2','B2')


def test_fixed_model_palette_covers_every_scored_model():
    assert len(b.MODEL_COLORS)==len(b.MODEL_ORDER)==20
    assert len(set(b.MODEL_COLORS.values()))==20
    assert b.MODEL_COLORS['TCN_mean']=='#2ca02c'


def test_nonfinite_never_scored():
    with pytest.raises(ValueError):b.continuous([1],[np.nan])


def test_rain_contingency_and_ets():
    r=b.contingency([1,1,0,0],[1,0,1,0])
    assert r['hits']==r['misses']==r['false_alarms']==r['correct_negatives']==1
    assert r['POD']==r['FAR']==.5 and r['CSI']==pytest.approx(1/3) and r['ETS']==0


def test_no_alert_far_unavailable_not_zero():
    r=b.contingency([1,0],[0,0]);assert r['FAR'] is None and r['POD']==0 and r['CSI']==0


def test_no_cases_metrics_unavailable():
    r=b.contingency([],[]);assert all(r[k] is None for k in ['POD','FAR','CSI','ETS'])


def test_cohort_union_intersection_balanced():
    y=np.ones((2,60,7,18));p={n:y.copy() for n in b.PRIMARY}
    p['RAW_deaccumulated'][0,0,0,0]=np.nan
    masks,c=b.masks_for(y,p)
    assert c['union'].all() and c['intersection'].sum()==y.size-1
    assert not c['balanced_complete'][0].any() and c['balanced_complete'][1].all()
    assert masks['B2'].all()


def test_identity_hash_covers_origin_and_keys():
    m=np.ones((2,60,7,18),bool);hours=np.array([0,24])
    one=b.identity_hash(m,hours);m[0,0,0,0]=False
    assert one!=b.identity_hash(m,hours) and one!=b.identity_hash(np.ones_like(m),hours+24)


def test_calendar_block_fixed_delta_and_reproducibility():
    hours=np.r_[np.arange(20),np.arange(25,80)]*24;counts=np.arange(len(hours))%5+1
    r=b.block_ci(hours,counts*2.5,counts,30,200,71)
    assert r['low']==pytest.approx(2.5) and r['high']==pytest.approx(2.5)
    assert r==b.block_ci(hours,counts*2.5,counts,30,200,71)
    assert r['calendar_days']==80 and r['nonempty_days']==75 and r['available_replicates']==200


def test_block_short_calendar_is_unavailable():
    r=b.block_ci([0,24],[1,1],[1,1],30,200,2)
    assert r['low'] is None and r['high'] is None and r['available_replicates']==0


def test_block_no_cases_is_unavailable():
    assert b.block_ci([0],[0],[0],30,200,2)['low'] is None


def test_exact_key_reference_adapter():
    from pipelines.weather.early_benchmark import key_adapter,reference_check
    schema=dict(latitude=[14.75,14.5,14.25,14.,13.75,13.5],longitude=[108.75,109.,109.25])
    d=pd.DataFrame(dict(run_time_utc=pd.to_datetime(['2025-01-16'],utc=True),valid_time_utc=pd.to_datetime(['2025-01-16 06:00'],utc=True),
        lead_time_hours=[6],latitude=[14.75],longitude=[108.75],target=['tp']))
    hours=np.array([pd.Timestamp('2025-01-16',tz='UTC').value//3_600_000_000_000])
    keys,mask,ti,_,_=key_adapter(d,hours,schema);assert keys.tolist()==[4*18] and mask.all()
    ref=np.ones((1,60,7,18));assert reference_check(ref,[1],keys,ti)[0].all()
    assert not reference_check(ref,[2],keys,ti)[0].any()
    d.latitude+=1e-8
    with pytest.raises(ValueError):key_adapter(d,hours,schema)


def test_time_lead_mismatch_rejected():
    from pipelines.weather.early_benchmark import key_adapter
    d=pd.DataFrame(dict(run_time_utc=pd.to_datetime(['2025-01-16'],utc=True),valid_time_utc=pd.to_datetime(['2025-01-16 12:00'],utc=True),
        lead_time_hours=[6],latitude=[14.75],longitude=[108.75],target=['tp']))
    with pytest.raises(ValueError):key_adapter(d,[],dict(latitude=[14.75],longitude=[108.75]))


@pytest.mark.parametrize('name',['../outside','/abs','C:/x','a\\b','a/../b','CON','a./x'])
def test_unsafe_archive_names_rejected(name):
    with pytest.raises(ValueError):b.base.safe_name(name)


def test_zip_duplicate_rejected_before_write(tmp_path):
    z=tmp_path/'bad.zip'
    with zipfile.ZipFile(z,'w') as f:
        f.writestr('x','1');f.writestr('X','2')
    with pytest.raises(ValueError):b.base.extract_safe(z,tmp_path/'dest')
    assert not (tmp_path/'dest/x').exists()


def test_zip_symlink_rejected(tmp_path):
    z=tmp_path/'bad.zip';i=zipfile.ZipInfo('link');i.create_system=3;i.external_attr=(stat.S_IFLNK|0o777)<<16
    with zipfile.ZipFile(z,'w') as f:f.writestr(i,'target')
    with pytest.raises(ValueError):b.base.extract_safe(z,tmp_path/'dest')


def test_pickle_array_forbidden(tmp_path):
    p=tmp_path/'bad.npy';np.save(p,np.array([dict(secret='fixture')],object))
    with pytest.raises(ValueError):np.load(p,allow_pickle=False)


def test_config_forbids_training_download_production_and_soil():
    c=b.base.read(ROOT/b.CONFIG)
    assert all(c[k] is False for k in ['training_allowed','weather_download_allowed','CDS_polling_allowed','production_changes_allowed','soil_inputs_allowed','MOS_V14_scoring'])


def test_full_execution_guard_local(monkeypatch):
    # Explicitly simulate a local environment even when pytest runs on Kaggle.
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError):b.require_kaggle(ROOT)


class SyntheticKagglePath(PurePosixPath):
    """Model POSIX Kaggle paths without relying on the host Windows filesystem."""
    def resolve(self):return self
    def is_dir(self):return self==PurePosixPath('/kaggle/input')


def test_full_execution_guard_accepts_kaggle(monkeypatch):
    # Check only the guard; never invoke the real evaluator from this fixture.
    with monkeypatch.context() as m:
        m.setenv('KAGGLE_KERNEL_RUN_TYPE','Interactive')
        m.setattr(b,'Path',SyntheticKagglePath)
        assert b.require_kaggle(b.Path('/kaggle/working/synthetic_guard_fixture')) is None


def test_full_execution_guard_rejects_outside_working(monkeypatch):
    with monkeypatch.context() as m:
        m.setenv('KAGGLE_KERNEL_RUN_TYPE','Interactive')
        m.setattr(b,'Path',SyntheticKagglePath)
        with pytest.raises(RuntimeError):b.require_kaggle(b.Path('/outside_phase3b_guard_fixture'))


def test_bootstrap_headless_environment():
    env=b.base.worker_environment(ROOT,{'PYTHONPATH':'bad','PYTHONHOME':'bad','MPLBACKEND':'module://matplotlib_inline.backend_inline'})
    assert env['MPLBACKEND']=='Agg' and 'PYTHONPATH' not in env and 'PYTHONHOME' not in env


def test_dictionary_formula_sign():
    d={r['metric']:r for r in b.metric_dictionary()}
    assert d['Bias']['formula']=='mean(forecast-reference)'
    assert 'hits+false_alarms' in d['FAR']['formula'] and 'MSE' in d['MSE_skill']['formula']


@pytest.mark.parametrize('split',['validation','test'])
def test_synthetic_task_evaluation_reproduces_tables(tmp_path,split):
    """One SYNTHETIC origin, no real forecasts/plots/bootstrap, axis/task integration."""
    data=tmp_path/'input/data';data.mkdir(parents=True);out=tmp_path/'synthetic_tables'
    hours=np.array([pd.Timestamp('2024-02-01',tz='UTC').value//3_600_000_000_000])
    pd.DataFrame({'origin_hour':hours}).to_parquet(data/'origins_validation.parquet',index=False)
    y=np.ones((1,60,7,18),float);points={n:y.copy() for n in b.PRIMARY}
    for name,a in {'reference':y,**points}.items():np.save(data/f'{name}__validation.npy',a)
    _,cohorts=b.masks_for(y,points);np.savez_compressed(data/'cohorts_validation.npz',**cohorts)
    np.savez_compressed(data/'raw_qc_validation.npz',physical_constraint=np.zeros_like(y,bool),packing_bound=np.zeros_like(y))
    b.base.write(data/'schema.json',dict(latitude=[14.75,14.5,14.25,14.,13.75,13.5],longitude=[108.75,109.,109.25]))
    for name in ['R2','S1','S2','S3']:np.save(data/f'{name}__validation.npy',np.ones((1,60,18)))
    np.save(data/'R3_quantile__validation.npy',np.broadcast_to(np.array([.1,1,2,3]),(1,60,18,4)))
    for name in ['B1_probability','R1','Phase2C']:np.save(data/f'{name}__validation.npy',np.full((1,60,18,4),.5))
    for name in ['P0','P1_replay','P1_frozen','P1_selected','P3_selected']:np.save(data/f'{name}__validation.npy',np.ones((1,60,18,4),bool))
    if split=='test':
        for p in list(data.glob('*validation*')):p.rename(p.with_name(p.name.replace('validation','test')))
    cfg=b.base.read(ROOT/b.CONFIG);cfg['splits']=[split]
    names=b.evaluate_tables(tmp_path/'input',out,cfg)
    summary=pd.read_csv(out/'model_comparison.csv');assert summary.MAE.max()==0
    pr=pd.read_csv(out/'probability_metrics.csv');assert pr.Brier.min()==.25
    assert not summary.model.str.contains('MOS').any()
    ev=pd.read_csv(out/'rain_event_metrics.csv');assert set(ev.task)=={'point_threshold','frozen_decision'}
    # No fabricated CRPS or metric values from an absent MOS model.
    assert 'CRPS' not in summary and (out/'limitations.csv').read_text().find('MOS_V14')>=0
    for n in names:assert (out/n).exists()
    if split=='test':
        ci=pd.read_csv(out/'statistical_uncertainty.csv')
        assert set(ci.metric)=={'paired_MAE_difference','paired_MSE_difference','paired_Brier_difference'}
        assert ci.low.isna().all() and ci.high.isna().all()  # single calendar day < block

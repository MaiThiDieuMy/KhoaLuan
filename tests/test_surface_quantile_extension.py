"""Bounded mathematical/software fixtures. No model fitting or real forecast scoring."""
from pathlib import Path
import copy

import numpy as np
import pandas as pd
import pytest

from training.weather_ai_probabilistic import surface_extension as q


def test_locked_budget_and_no_extra_rain_architectures():
    cfg=q.protocol();q.validate_protocol(cfg)
    assert cfg['scientific_fits']==len(q.TARGETS)*len(q.ALPHAS)*4==72
    assert cfg['max_rounds_total']==72*240
    assert 'tp' not in cfg['targets'] and cfg['history']==28 and cfg['execution_ready'] is False
    bad=copy.deepcopy(cfg);bad['targets'].append('tp')
    with pytest.raises(ValueError,match='protocol'):q.validate_protocol(bad)


def test_sample_keys_without_replacement_natural_population():
    a=q.case_sample(3,4000,seed=11);b=q.case_sample(3,4000,seed=11)
    np.testing.assert_array_equal(a,b)
    assert len(a)==3240 and np.array_equal(a,np.arange(3240))
    s=q.case_sample(100,1000,seed=19)
    assert len(s)==len(np.unique(s))==1000 and np.all(np.diff(s)>0)
    assert q.support(s,np.arange(100,dtype=np.int64)*6)['cases']==1000


@pytest.mark.parametrize('n,b',[(0,10),(1,0),(-1,5),(1,1.5)])
def test_invalid_sample_contract(n,b):
    with pytest.raises(ValueError):q.case_sample(n,b,seed=1)


def test_pinball_independent_formula_and_units():
    y=np.array([0.,2.,-3.]);pred=np.array([[-1.,0.,1.],[1.,2.,3.],[-4.,-3.,-2.]])
    loss=q.pinball(pred,y)
    expected=np.array([[.1,0.,.1]]*3)
    np.testing.assert_allclose(loss,expected)
    np.testing.assert_allclose(q.pinball(pred*1000,y*1000),loss*1000)
    with pytest.raises(ValueError):q.pinball(pred,np.array([np.nan,2.,3.]))
    with pytest.raises(ValueError):q.pinball(pred,y,[.9,.5,.1])


def test_projection_preserves_signed_str_and_originals():
    raw=np.array([[3.,-2.,1.],[-3.,-5.,-4.]])
    original=raw.copy();ssr=q.projected(raw,'ssr');str_=q.projected(raw,'str')
    np.testing.assert_array_equal(raw,original)
    np.testing.assert_array_equal(ssr,[[0.,1.,3.],[0.,0.,0.]])
    np.testing.assert_array_equal(str_,[[-2.,1.,3.],[-5.,-4.,-3.]])
    with pytest.raises(ValueError,match='rainfall'):q.projected(raw,'tp')


def calibration_fixture():
    cfg=q.protocol();hours=np.arange(0,40*24,6,dtype=np.int64)
    ids=np.arange(len(hours),dtype=np.int64)*1080
    raw=np.broadcast_to([0.,1.,2.],(len(ids),3)).copy();y=np.linspace(0,3,len(ids))
    return cfg,hours,ids,raw,y


def test_offsets_fit_only_calibration_role_with_real_sample_counts():
    cfg,h,ids,raw,y=calibration_fixture()
    record=q.fit_offset(raw,y,ids,h,role='calibration_fit',cfg=cfg)
    assert record['status']=='FITTED_SOFTWARE_PARAMETERS' and record['support']['origin_days']==40
    expected=[np.quantile(y-raw[:,j],a,method='inverted_cdf') for j,a in enumerate(q.ALPHAS)]
    np.testing.assert_array_equal(record['delta'],expected)
    for role in ['outer_evaluation','base_tune','calibration_selection']:
        with pytest.raises(ValueError):q.fit_offset(raw,y,ids,h,role=role,cfg=cfg)
    with pytest.raises(ValueError):q.support(np.r_[ids,ids[0]],h)


def test_short_calibration_support_falls_back_to_identity():
    cfg,h,ids,raw,y=calibration_fixture()
    record=q.fit_offset(raw[:20],y[:20],ids[:20],h,role='calibration_fit',cfg=cfg)
    assert record['status']=='IDENTITY_FALLBACK' and record['delta']==[0.,0.,0.]
    selected=q.select_bank(raw,y,record,'2t',role='calibration_selection')
    assert selected['selected_bank']=='raw_sorted'


def test_bank_selection_ties_raw_and_never_outer_errors():
    cfg,h,ids,raw,y=calibration_fixture()
    record=q.fit_offset(raw,y,ids,h,role='calibration_fit',cfg=cfg)
    selected=q.select_bank(raw,y,record,'2t',role='calibration_selection')
    actual=q.apply_bank(raw,selected)
    assert actual.shape==raw.shape and np.all(np.diff(actual,axis=-1)>=0)
    with pytest.raises(ValueError,match='calibration_selection'):q.select_bank(raw,y,record,'2t',role='outer_evaluation')
    selected['outer_used']=True
    with pytest.raises(ValueError):q.apply_bank(raw,selected)


def test_seven_target_assembly_does_not_change_frozen_rain():
    a=np.zeros((2,60,6,18,3),np.float32)
    a[:,:,5]=[-5.,-3.,-1.]
    rain=np.broadcast_to(np.array([0.,.1,10.],np.float32),(2,60,18,3)).copy()
    before=rain.tobytes();out=q.assemble_quantiles(a,rain)
    assert out.shape==(2,60,7,18,3) and out[:,:,4].tobytes()==before
    np.testing.assert_array_equal(out[:,:,6],a[:,:,5])
    assert rain.tobytes()==before
    bad=a.copy();bad[0,0,4,0,0]=-1
    with pytest.raises(ValueError,match='support'):q.assemble_quantiles(bad,rain)
    with pytest.raises(ValueError,match='Float32'):q.assemble_quantiles(a.astype(float),rain)


def test_features_do_not_look_at_future_or_target_labels():
    states=np.arange(120*7*18,dtype=float).reshape(120,7,18);hours=np.arange(120,dtype=np.int64)*6
    oi=np.array([30,40],dtype=np.int64);lead=np.array([1,60],dtype=np.int64);grid=np.array([0,17],dtype=np.int64)
    before=q.e.features(states,hours,oi,lead,grid,28)
    states[41:]=999999999
    np.testing.assert_array_equal(before,q.e.features(states,hours,oi,lead,grid,28))
    broken=hours.copy();broken[20]+=1
    with pytest.raises(ValueError,match='gap'):q.e.features(states,broken,oi,lead,grid,28)


@pytest.mark.parametrize('stage',['fit','predict','calibrate'])
def test_scientific_functions_fail_before_local_data_access(tmp_path,stage,monkeypatch):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    missing=tmp_path/'not_created'
    with pytest.raises(RuntimeError,match='Kaggle-only'):
        if stage=='fit':q.fit(missing,missing)
        elif stage=='predict':q.predict_role(missing,missing,'outer_evaluation')
        else:q.calibrate(missing,missing)
    assert not missing.exists()


def test_resume_preserves_uncommitted_and_refuses_committed(tmp_path):
    part=tmp_path/'models/2020/2t/q0.1';part.mkdir(parents=True);(part/'failed_trial.json').write_text('fixture')
    q.preserve_uncommitted(part,tmp_path)
    assert not part.exists() and len(list((tmp_path/'failed_uncommitted').rglob('failed_trial.json')))==1
    part.mkdir(parents=True);(part/'receipt.json').write_text('{}')
    with pytest.raises(ValueError,match='committed'):q.preserve_uncommitted(part,tmp_path)


def test_prefix_climatology_uses_unique_fit_labels_not_tune(tmp_path):
    (tmp_path/'inputs').mkdir()
    fit=pd.DataFrame({'origin_index':[28,29],'origin_hour':[168,174]})
    tune=pd.DataFrame({'origin_index':[151],'origin_hour':[906]})
    indices=np.arange(29,90,dtype=np.int64)
    pd.DataFrame({'state_index':indices}).to_parquet(tmp_path/'inputs/p0_prefix_2020.parquet')
    class Data:
        root=tmp_path;hours=np.arange(220,dtype=np.int64)*6
        flat=np.broadcast_to(np.arange(220,dtype=float)[:,None,None],(220,7,18)).copy()
        def part(self,fold,role):return fit if role=='base_fit' else tune
    data=Data();prefix=q.PrefixQuantiles(data,2020)
    values,count,reason=prefix.values('2t',1,0,0)
    assert count==61 and reason=='prefix_grid'
    np.testing.assert_array_equal(values,np.quantile(indices,q.ALPHAS,method='inverted_cdf'))
    data.flat[151:]=9999999
    np.testing.assert_array_equal(q.PrefixQuantiles(data,2020).values('2t',1,0,0)[0],values)
    pd.DataFrame({'state_index':np.r_[indices,151]}).to_parquet(tmp_path/'inputs/p0_prefix_2020.parquet')
    with pytest.raises(ValueError,match='chronology'):q.PrefixQuantiles(data,2020)

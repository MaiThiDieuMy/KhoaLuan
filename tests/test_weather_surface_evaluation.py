"""Tiny software verification fixtures only. No real forecast evaluation here."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from training.weather_ai_surface import evaluation as v,experiment as e,model as m


def test_metric_sign_units_and_empty():
    s=v.continuous([1,3],[2,5])
    assert s['MAE']==1.5 and s['Bias']==1.5 and np.isclose(s['RMSE'],np.sqrt(2.5))
    assert v.continuous([],[])['MAE'] is None
    with pytest.raises(ValueError):v.continuous([0],[np.nan])
    with pytest.raises(ValueError):v.continuous([0,1],[0])


def test_rain_no_alarm_FAR_is_unavailable():
    s=v.event_rates(v.contingency([0,12,15],[0,1,1],10))
    assert s['hits']==0 and s['misses']==2 and s['FAR'] is None
    assert s['FAR_status']=='NOT_AVAILABLE' and s['POD']==0 and s['CSI']==0
    rates=v.event_rates(v.contingency([0,10,10],[10,10,0],10))
    assert rates['POD']==.5 and rates['FAR']==.5 and rates['CSI']==1/3


def test_calendar_blocks_never_bridge_gap():
    hours=np.array([0,6,12,18,24,30,600,606],dtype=np.int64)
    a=v.calendar_blocks(hours,30)
    assert np.array_equal(a,[0,0,0,0,0,0,1,1])
    with pytest.raises(ValueError):v.calendar_blocks([0,0],30)
    with pytest.raises(ValueError):v.calendar_blocks([1,7],30)


def test_bootstrap_raw_replicates_pooled_RMSE_and_seed():
    h=np.array([0,6,24,30],dtype=np.int64)
    a=np.array([[1,1,1],[3,9,3],[1,1,1],[3,9,3]],float);b=a*2;b[:,1]=a[:,1]*4
    r=v.bootstrap_moments(h,a,b,1,50,22);again=v.bootstrap_moments(h,a,b,1,50,22)
    assert np.array_equal(r['draw_counts'],again['draw_counts'])
    assert np.all(r['draw_counts'].sum(1)==2)
    assert r['model_metric'][1]==np.sqrt(5)
    assert np.allclose(r['deltas'][:,1],-np.sqrt(5))
    assert v.stable_seed(1,'key')==v.stable_seed(1,'key')!=v.stable_seed(1,'other')


def test_insufficient_blocks_preserves_point_difference():
    h=np.array([0,6],dtype=np.int64);a=np.ones((2,3));b=a*2
    r=v.bootstrap_moments(h,a,b,30,5,1)
    assert r['status']=='NOT_AVAILABLE' and r['deltas'].shape==(0,3)
    assert r['difference'][0]==-1


@pytest.mark.parametrize('stage',['evaluate','package'])
def test_real_scientific_stages_reject_local(stage,tmp_path):
    with pytest.raises(RuntimeError,match='require Kaggle'):
        getattr(v,stage)(tmp_path,tmp_path,*([] if stage=='evaluate' else [tmp_path/'a.zip']))


def test_tiny_evaluator_integration_preserves_frozen_reference_and_inputs(tmp_path,monkeypatch):
    """Full code path on a two-origin fixture, never a weather result."""
    root=tmp_path/'input';out=tmp_path/'output';(root/'frozen').mkdir(parents=True);out.mkdir()
    axis=np.arange(300,dtype=np.int64)*6;states=np.zeros((300,7,6,3),float)
    states[:,0]=290;states[:,1]=280;states[:,4]=.2;states[:,5]=100;states[:,6]=-100
    origins={'validation':np.array([30,50]),'test':np.array([180,200])}
    class FakeData:
        def __init__(self,*a):self.hours=axis;self.states=states;self.qc=np.zeros(states.shape,dtype=np.uint8);self.origins=origins
        def close(self):pass
    cfg=dict(experiment_id='engineering_fixture',dataset='SYNTHETIC_SOFTWARE_FIXTURE',candidates=m.candidates(),seeds=[1,2,3],
        matched_evaluator_ready=True,bootstrap=dict(block_days=[1],replicates=5),rain_thresholds_mm_6h=[.1,10],test_status='synthetic software fixture')
    monkeypatch.setattr(e,'require_kaggle',lambda:None);monkeypatch.setattr(e,'verify_input',lambda root:cfg);monkeypatch.setattr(e,'Data',FakeData)
    monkeypatch.setattr(v,'CHANNELS',('2t',));monkeypatch.setattr(v,'GROUPS',{'short':(0,4)})
    monkeypatch.setattr(v,'render',lambda dst,cfg:pd.DataFrame([{'status':'SOFTWARE_FIXTURE_NO_SCIENTIFIC_FIGURE'}]).to_csv(dst/'figure_index.csv',index=False))
    (root/'input_manifest.json').write_text('{}')
    records=[]
    for arm in cfg['candidates']:
        for seed in cfg['seeds']:
            name=arm['trial_id']+'_s'+str(seed);records.append(dict(model_id=name,trial_id=arm['trial_id']))
            path=out/'trials'/name;path.mkdir(parents=True)
            pd.DataFrame([dict(model=name,epoch=1,train_scaled_huber=1,validation_scaled_MAE=1)]).to_csv(path/'learning_curves.csv',index=False)
    e.write(out/'model_registry.json',dict(models=records))
    e.write(out/'selection_lock.json',dict(selected_arm='L4_own',registry_sha256=e.sha(out/'model_registry.json'),input_sha256=e.sha(root/'input_manifest.json')))
    e.write(out/'prediction_complete.json',dict(status='software_fixture'))
    for split,ids in origins.items():
        hours=axis[ids];y=states[ids[:,None]+np.arange(1,61)].reshape(2,60,7,18)
        np.save(root/'frozen'/f'reference_{split}.npy',y)
        pd.DataFrame({'origin_hour':hours}).to_parquet(root/'frozen'/f'origins_{split}.parquet',index=False)
        for name in v.BASELINES:np.save(root/'frozen'/f'{name}__{split}.npy',(y+2).astype(np.float32))
        dst=out/'predictions'/split;dst.mkdir(parents=True);np.save(dst/'origin_hours.npy',hours)
        for name in [r['model_id'] for r in records]+[a['trial_id']+'_mean' for a in cfg['candidates']]:
            path=dst/(name+'.npy');np.save(path,(y+1).astype(np.float32))
            e.write(path.with_suffix('.json'),dict(sha256=e.sha(path),selection_lock_sha256=e.sha(out/'selection_lock.json')))
    before={str(p):e.sha(p) for p in root.rglob('*') if p.is_file()}
    result=v.evaluate(root,out)
    assert result['status']=='MATCHED_EVALUATION_COMPLETE_PENDING_LOCAL_ACCEPTANCE'
    table=pd.read_csv(out/'evaluation/model_comparison.csv')
    assert set(table.N)=={2*4*18} and set(table[table.model=='B1'].MAE)=={2}
    assert np.allclose(table[table.model=='L4_own_mean'].MAE,1)
    stats=pd.read_csv(out/'evaluation/statistical_comparison.csv')
    paired=stats[(stats.model=='L4_own_mean')&(stats.baseline=='B1')&(stats.metric=='MAE')]
    assert set(paired.difference)=={-1}
    assert before=={str(p):e.sha(p) for p in root.rglob('*') if p.is_file()}
    assert list((out/'evaluation/bootstrap').glob('*.npz'))

"""Scientific-contract tests. Synthetic values are fixtures, never experiment results."""
import numpy as np
import pandas as pd
import pytest

from training.weather_ai_baseline import experiment as e
from training.weather_ai_baseline import evaluation as ev


def fixture():
    times=np.arange(200,dtype=np.int64)*6+e.pd.Timestamp('2023-01-01',tz='UTC').timestamp()//3600
    times=times.astype(np.int64)
    states=np.broadcast_to(np.arange(200)[:,None,None],(200,7,18)).astype(float).copy()
    return states,times


def test_lag_rolling_and_calendar_causality():
    s,t=fixture(); oi=np.array([30,31]); lead=np.array([1,60]); grid=np.array([0,17])
    x=e.features(s,t,oi,lead,grid,28)
    assert x.shape==(2,len(e.feature_names(28)))
    assert x[0,0]==30 and x[0,7]==29 and x[0,27*7]==3
    assert x[0,28*7]==np.arange(3,31).mean()
    s[32:]=1e12
    assert np.array_equal(x,e.features(s,t,oi,lead,grid,28))
    assert 'valid_day_sin' in e.feature_names(28)
    assert not any('future' in n or 'tigge' in n or 'mos' in n for n in e.feature_names(28))
    s[20,0,0]=np.nan
    with pytest.raises(ValueError,match='History missing'):
        e.features(s,t,oi,lead,grid,28)


def test_seasonal_persistence_never_copies_future_interval():
    s,t=fixture()
    regular=e.persistence(s,[30])
    seasonal=e.persistence(s,[30],daily=True)
    assert (regular==30).all()
    assert seasonal[0,:8,4,0].tolist()==[27,28,29,30,27,28,29,30]
    s[31:]=999
    assert np.array_equal(seasonal,e.persistence(s,[30],daily=True))


def test_climatology_is_unique_train_state_only():
    t=np.arange(int(pd.Timestamp('2023-12-01',tz='UTC').timestamp()//3600),int(pd.Timestamp('2024-02-01',tz='UTC').timestamp()//3600),6)
    s=np.ones((len(t),7,18)); s[t>=e.pd.Timestamp('2024-01-01',tz='UTC').timestamp()//3600]=999
    means,probs,groups=e.fit_climatology(s,t,min_count=2)
    assert np.all(means==1)
    assert np.all(probs[:,:,:,0]==1) and np.all(probs[:,:,:,2]==0)
    assert (groups.fit_last_hour<int(pd.Timestamp('2024-01-01',tz='UTC').timestamp()//3600)).all()
    assert set(groups.fallback)=={'month_hour_grid','hour_grid'}


def test_fixed_case_keys_have_unique_identities_and_all_leads():
    c=e.case_table(np.arange(28,1000),5000,123)
    assert not c.duplicated(['origin_index','lead_step','grid']).any()
    assert set(c.lead_step)==set(range(1,61))
    assert c.equals(e.case_table(np.arange(28,1000),5000,123))


def test_protocol_locks_selection_and_resources():
    c=e.default_config('fixture')
    assert c['train_case_budget']==180000 and c['max_rounds']==160
    assert c['bootstrap_block_days']==[30,60]
    assert len(c['trials'])==2
    assert 'no test' in c['selection']


def test_continuous_metric_sign_and_units():
    r=ev.continuous([0,1,2],[1,1,0])
    assert r['MAE']==1 and r['Bias']==pytest.approx(-1/3)
    assert r['RMSE']==pytest.approx(np.sqrt(5/3))
    with pytest.raises(ValueError,match='identical cohort'):
        ev.continuous([0,1],[0])
    with pytest.raises(ValueError,match='finite'):
        ev.continuous([0,np.nan],[0,1])


def test_rain_contingency_and_zero_denominator():
    r=ev.rain_scores([0,1,1,0],[1,1,0,0],1)
    assert (r['hits'],r['misses'],r['false_alarms'],r['correct_negatives'])==(1,1,1,1)
    assert r['POD']==.5 and r['FAR']==.5 and r['CSI']==pytest.approx(1/3) and r['ETS']==0
    r=ev.rain_scores(np.zeros(5),np.zeros(5),.1)
    assert np.isnan(r['POD']) and np.isnan(r['FAR'])
    assert r['FAR_status']=='NOT_AVAILABLE' and r['FAR_reason']=='zero denominator'
    assert r['events']==0


def test_block_bootstrap_paired_origin_grouping_and_reproducibility():
    origins=np.arange(240)*6
    a=np.ones(240); b=a*2
    r=ev.block_bootstrap(origins,a,a,b,b*b,30,200,123)
    assert len(r)==2 and r[0]['blocks']==2 and r[0]['origins']==240
    assert r[0]['difference']==-1 and r[0]['ci_low']==-1 and r[0]['ci_high']==-1
    assert r==ev.block_bootstrap(origins,a,a,b,b*b,30,200,123)
    with pytest.raises(ValueError,match='shape mismatch'):
        ev.block_bootstrap(origins,a[:-1],a,b,b*b,30,200,123)


def test_rain_paired_bootstrap_keeps_all_cases_with_origin():
    origins=np.arange(240)*6
    reference=np.ones((240,4,18)); model=reference.copy(); baseline=np.zeros_like(reference)
    rows=ev.rain_block_comparison(origins,reference,model,baseline,1,30,200,123)
    csi=next(r for r in rows if r['metric']=='CSI')
    assert csi['difference']==1 and csi['ci_low']==1 and csi['ci_high']==1
    assert csi['N']==240*4*18 and csi['events']==csi['N'] and csi['blocks']==2
    far=next(r for r in rows if r['metric']=='FAR')
    assert far['status']=='NOT_AVAILABLE'


def make_contract(tmp_path):
    p=tmp_path/'run'; p.mkdir(); (p/'predictions').mkdir()
    e.dump(p/'config.json',e.default_config('fixture'))
    e.dump(p/'protocol_lock.json',{'config_sha256':e.sha256(p/'config.json')})
    e.dump(p/'selection_lock.json',{'selection_only_validation':True,'test_scores_accessed':False})
    for split in e.SPLITS:
        pd.DataFrame({'origin_hour':[0,6]}).to_parquet(p/f'predictions/origins_{split}.parquet')
        np.save(p/f'predictions/reference_{split}.npy',np.zeros((2,60,7,18)))
        for model in e.MODELS:
            np.save(p/f'predictions/{model}__{split}.npy',np.zeros((2,60,7,18),dtype=np.float32))
    return p


def test_prediction_identity_and_run_reconciliation(tmp_path):
    p=make_contract(tmp_path)
    checks=ev.check_contract(p)
    assert len(checks)==27
    assert sum(v['values'] for v in checks)==27*2*60*7*18
    pd.DataFrame({'origin_hour':[0,0]}).to_parquet(p/'predictions/origins_test.parquet')
    with pytest.raises(ValueError,match='Duplicate origin'):
        ev.check_contract(p)


def test_selection_lock_blocks_test_tuning_or_config_mutation(tmp_path):
    p=make_contract(tmp_path)
    e.dump(p/'selection_lock.json',{'selection_only_validation':False,'test_scores_accessed':True})
    with pytest.raises(ValueError,match='selection contract'):
        ev.check_contract(p)
    e.dump(p/'config.json',{'changed_after_test':True})
    with pytest.raises(ValueError,match='config changed'):
        ev.check_contract(p)


def test_saved_artifact_checksum_detects_mutated_prediction(tmp_path):
    p=make_contract(tmp_path); (p/'sources').mkdir()
    e.dump(p/'sources/input_hashes.json',{})
    e.dump(p/'sources/production_guard_before.json',{})
    e.dump(p/'training_complete.json',{'successful':0,'failed':0})
    e.dump(p/'reproduction.json',{'status':'VERIFIED'})
    ev.seal(p)
    assert ev.verify(p,tmp_path)['status']=='VERIFIED'
    np.save(p/'predictions/B0__test.npy',np.ones((2,60,7,18),dtype=np.float32))
    with pytest.raises(ValueError,match='checksum mismatch'):
        ev.verify(p,tmp_path)


def test_lightgbm_feature_names_and_weight_roundtrip(tmp_path):
    import lightgbm as lgb
    s,t=fixture(); oi=np.arange(30,90); lead=np.full(len(oi),1); grid=oi%18
    x=e.features(s,t,oi,lead,grid,4); names=e.feature_names(4)
    data=lgb.Dataset(x,label=np.sin(oi),feature_name=names)
    model=lgb.train({'objective':'regression','num_threads':1,'verbosity':-1,'seed':123,'num_leaves':3,'min_data_in_leaf':2},data,num_boost_round=3)
    path=tmp_path/'model.txt'; model.save_model(str(path))
    restored=lgb.Booster(model_file=str(path))
    assert restored.feature_name()==names
    assert np.array_equal(model.predict(x),restored.predict(x))

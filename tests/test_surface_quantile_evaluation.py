"""Pure software fixtures; no real forecast scoring or model fitting."""
import numpy as np
import pytest
from training.weather_ai_probabilistic import surface_extension_evaluation as v


def test_quantile_scores_zero_atom_strict_weak_and_units():
    y=np.array([0.,0.,2.,2.]);q=np.array([[0.,0.,1.]]*4)
    m=v.quantile_metrics(q,y)
    assert m['strict_coverage_0.1']==0 and m['weak_coverage_0.1']==.5
    assert m['strict_coverage_0.9']==.5 and m['weak_coverage_0.9']==.5
    assert m['interval_coverage']==.5 and m['interval_width']==1
    assert m['median_Bias']==-1 and m['median_MAE']==1
    assert m['CRPS'] is None and m['CRPS_status']=='NOT_AVAILABLE'
    expected=[(.1*2)*2/4,(.5*2)*2/4,((1-.9)*1*2+.9*1*2)/4]
    np.testing.assert_allclose([m[f'pinball_{a}'] for a in [.1,.5,.9]],expected)
    scaled=v.quantile_metrics(q*1000,y*1000)
    assert scaled['mean_pinball']==pytest.approx(m['mean_pinball']*1000)
    assert scaled['interval_coverage']==m['interval_coverage']


def test_crossing_raw_bank_does_not_drop_bad_cases_or_fabricate_interval():
    q=np.array([[2.,1.,0.],[0.,1.,2.]])
    m=v.quantile_metrics(q,np.array([1.,1.]))
    assert m['N']==2 and m['crossing_cases']==1 and m['reversed_intervals']==1
    assert m['interval_coverage'] is None and m['interval_width'] is None
    assert m['mean_pinball']>0 and m['interval_status']=='NOT_AVAILABLE'


def test_skill_zero_baseline_not_zero_score():
    assert v.skill(1,2)['value']==.5
    assert v.skill(3,2)['value']==-.5
    assert v.skill(0,0)['value'] is None
    with pytest.raises(ValueError):v.skill(np.nan,1)


def test_calendar_blocks_split_gaps_and_keep_origin_together():
    hours=np.r_[np.arange(0,60*24,6),np.arange(62*24,65*24,6)].astype(np.int64)
    blocks=v.calendar_blocks(hours,30)
    assert len(np.unique(blocks))==3
    assert blocks[239]!=blocks[240]
    assert np.all(blocks[:120]==0) and np.all(blocks[120:240]==1)
    for bad in [hours[::-1],np.array([0,6,6]),np.array([0,5]),np.array([0.,6.])]:
        with pytest.raises(ValueError):v.calendar_blocks(bad,30)


def test_paired_blocks_exact_weighted_means_and_reproducibility():
    hours=np.arange(0,65*24,6,dtype=np.int64)
    a=np.c_[np.linspace(0,2,len(hours)),np.ones(len(hours))];b=np.zeros_like(a)
    first=v.paired_blocks(hours,a,b,days=30,replicates=31,seed=1)
    second=v.paired_blocks(hours,a,b,days=30,replicates=31,seed=1)
    np.testing.assert_array_equal(first['deltas'],second['deltas'])
    np.testing.assert_array_equal(first['deltas'][:,1],np.ones(31))
    for weights,actual in zip(first['draw_counts'],first['deltas']):
        w=weights[first['blocks']]
        np.testing.assert_allclose(actual,np.average(a-b,weights=w,axis=0))
    np.testing.assert_allclose(first['point'],(a-b).mean(0))


def test_not_enough_blocks_stays_unavailable():
    h=np.arange(0,24,6,dtype=np.int64);a=np.ones((4,3))
    result=v.paired_blocks(h,a,a,days=30,replicates=10,seed=1)
    assert result['status']=='NOT_AVAILABLE' and result['deltas'].shape==(0,3)


def test_target_views_preserve_axes_and_do_not_relabel_rain():
    arrays={'Q_raw_nonrain':np.zeros((2,60,6,18,3),np.float32),
        'frozen_rain':np.full((2,60,18,3),7,np.float32),
        'Daily_point':np.arange(2*60*7*18,dtype=np.float32).reshape(2,60,7,18)}
    assert np.all(v.target_array(arrays,'Q_raw',4)==7)
    assert np.all(v.target_array(arrays,'Q_raw',6)==0)
    daily=v.target_array(arrays,'Daily_degenerate',5)
    assert daily.shape==(2,60,18,3)
    for i in range(3):np.testing.assert_array_equal(daily[...,i],arrays['Daily_point'][:,:,5])


def test_all_strata_keep_sixty_leads_and_horizon_prefixes():
    from datetime import datetime,timezone
    t=int(datetime(2020,12,31,tzinfo=timezone.utc).timestamp()//3600)
    strata=v.strata(np.arange(t,t+48,6,dtype=np.int64))
    assert len([s for s in strata if s[0]=='lead'])==60
    assert {s[1] for s in strata if s[0]=='horizon_prefix'}=={'1','4','12','28','60'}
    assert len([s for s in strata if s[0]=='grid'])==18
    assert {s[1] for s in strata if s[0]=='origin_month'}=={'2020-12','2021-01'}


@pytest.mark.parametrize('name',['derive','evaluate','render'])
def test_scientific_entry_guard_before_any_local_data(tmp_path,monkeypatch,name):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError,match='Kaggle-only'):
        if name=='render':v.render(tmp_path,{})
        else:getattr(v,name)(tmp_path,tmp_path)
    assert not list(tmp_path.iterdir())


def test_two_origin_derive_evaluate_roundtrip_only_software_fixture(tmp_path,monkeypatch):
    """Tiny in-memory source oracle; no trained model or real ERA5 data read.

    Test only joins, frozen-rain identity, saved-table/CI structure and resume.
    Five bootstrap replicates reduce fixture cost; production locks2000.
    Scientific plot renderer is not exercised or claimed accepted here.
    """
    from datetime import datetime,timezone
    import pandas as pd
    from training.weather_ai_probabilistic import surface_extension as q
    from training.weather_ai_probabilistic import experiment as e
    root=tmp_path/'input';out=tmp_path/'software_fixture_only';(root/'inputs').mkdir(parents=True)
    e.write(root/'extension_manifest.json',{'fixture':True});cfg=q.protocol();cfg['outer_years']=[2020]
    e.write(root/'extension_config.json',cfg)
    base=int(datetime(2020,1,1,tzinfo=timezone.utc).timestamp()//3600)
    class Data:
        hours=base+np.arange(1000,dtype=np.int64)*6
        flat=np.broadcast_to(np.array([290.,280.,1.,-2.,1.,600.,-500.])[None,:,None],(1000,7,18)).copy()
        def __init__(self,folder):self.root=folder
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def part(self,fold,role):
            index={'base_fit':[28],'base_tune':[150],'calibration_fit':[250],'calibration_selection':[350],'outer_evaluation':[450,850]}[role]
            return pd.DataFrame({'origin_index':index,'origin_hour':self.hours[index]})
        def keys(self,fold,role,ids):
            oi=self.part(fold,role).origin_index.to_numpy()[ids//1080]
            return oi,(ids//18)%60+1,ids%18
    monkeypatch.setattr(e,'require_kaggle',lambda *a:None)
    monkeypatch.setattr(e,'deadline',lambda:None)
    monkeypatch.setattr(e,'Data',Data);monkeypatch.setattr(q,'verify_input',lambda folder:cfg)
    bound=q.binding(root,out);data=Data(root);indices=np.array([450,850]);hours=data.hours[indices]
    y=data.flat[indices[:,None]+np.arange(1,61)]
    raw=y[:,:,q.INDICES,...,None]+np.array([-1.,0.,1.],dtype=np.float32)
    native=out/'predictions/2020/outer_evaluation';native.mkdir(parents=True)
    for name,a in [('raw_nonrain',raw.astype(np.float32)),('reference_nonrain',y[:,:,q.INDICES]),('origin_hours',hours)]:e.save(native/(name+'.npy'),a)
    e.write(native/'receipt.json',dict(binding=bound,files={p.name:e.sha(p) for p in native.iterdir()}))
    pd.DataFrame({'state_index':np.arange(29,89,dtype=np.int64)}).to_parquet(root/'inputs/p0_prefix_2020.parquet')
    lock=dict(binding=bound,targets={t:dict(selected_bank='raw_sorted',selection_role='calibration_selection',outer_used=False,target=t,
        offset=dict(delta=[0.,0.,0.],fit_role='calibration_fit')) for t in q.TARGETS})
    e.write(out/'locks/2020.json',lock);e.write(out/'calibration_complete.json',dict(binding=bound,locks={'2020':e.sha(out/'locks/2020.json')}))
    frozen=root/'frozen_rain/2020';frozen.mkdir(parents=True)
    rain=np.broadcast_to(np.array([0.,1.,2.],np.float32),(2,60,18,3)).copy()
    for name,a in [('quantiles_adjusted',rain),('P0_quantiles',rain),('reference',y[:,:,4]),('origin_hour',hours)]:e.save(frozen/(name+'.npy'),a)
    before=e.sha(frozen/'quantiles_adjusted.npy')
    for t in q.TARGETS:
        for alpha in q.ALPHAS:
            folder=q.trial_folder(out,2020,t,alpha);folder.mkdir(parents=True)
            e.write(folder/'receipt.json',dict(fold=2020,target=t,alpha=alpha,L=28,status='PREFIX_FALLBACK',fallback_reason='software fixture only',best_iteration=0,tune_pinball=0.,seconds=0.))
            e.csv(folder/'learning_curve.csv',[],columns=['iteration','role','loss_name','value'])
    assert v.derive(root,out)['status']=='SEVEN_TARGET_PRODUCTS_DERIVED'
    assert v.derive(root,out)['status']=='SEVEN_TARGET_PRODUCTS_DERIVED'
    assert e.sha(frozen/'quantiles_adjusted.npy')==before
    with e.mapped(out/'derived/2020/Q_selected.npy') as a:
        assert a.shape==(2,60,7,18,3)
        np.testing.assert_array_equal(a[:,:,4],rain)
    policy=v.bootstrap_protocol();policy['replicates']=5
    monkeypatch.setattr(v,'bootstrap_protocol',lambda:policy)
    monkeypatch.setattr(v,'render',lambda dst,c:(dst/'render_fixture.txt').write_text('software fixture; no real figure renderer claim'))
    assert v.evaluate(root,out)['status']=='QUANTILE_EVALUATED'
    assert v.evaluate(root,out)['status']=='QUANTILE_EVALUATION_ALREADY_COMMITTED'
    replica=out/'replica_software_fixture';v.evaluate(root,out,destination=replica)
    assert e.sha(out/'evaluation/quantile_metrics.csv')==e.sha(replica/'quantile_metrics.csv')
    assert e.sha(out/'evaluation/statistical_comparison.csv')==e.sha(replica/'statistical_comparison.csv')
    table=pd.read_csv(out/'evaluation/quantile_metrics.csv')
    assert set(table.target)==set(e.CHANNELS) and set(table.arm)==set(v.ARMS)
    assert len(table[(table.stratum=='lead')&(table.arm=='Q_selected')])==60*7
    assert np.all(table.CRPS.isna())
    comparisons=pd.read_csv(out/'evaluation/statistical_comparison.csv')
    assert set(comparisons.block_days)=={30,60} and set(comparisons.replicates)=={5}
    assert len(list((out/'evaluation/bootstrap').glob('*.npz')))==7*4*4*2
    # Corrupting a committed raw file must not silently change the control arm.
    with (native/'raw_nonrain.npy').open('ab') as f:f.write(b'corrupt')
    with pytest.raises(ValueError,match='partition changed'):v.evaluate(root,out)

"""Bounded synthetic software tests; no ERA5 training/evaluation/rendering."""
from contextlib import ExitStack
import copy
import json
from pathlib import Path
import sys
import zipfile
import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad
from scipy.optimize import isotonic_regression

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT/'kaggle') not in sys.path:sys.path.insert(0,str(ROOT/'kaggle'))
from weather_ai.phase6b import pipeline as p
from training.weather_ai_probabilistic import experiment as e
from training.weather_ai_probabilistic import evaluation as v


@pytest.mark.parametrize('pi,mu,ratio',[(0,1,0),(0,1,10),(1,1,0),(1,1,2),(.001,1e-12,1),(.2,1e12,1e-10),(.7,1e8,20),(.9,1e-8,1e4)])
def test_crps_complete_cdf_quadrature(pi,mu,ratio):
    y=mu*ratio
    integral=mu*(quad(lambda x:(1-pi*np.exp(-x))**2,0,ratio)[0]+quad(lambda x:(pi*np.exp(-x))**2,ratio,np.inf)[0])
    actual=float(e.zie(pi,mu,y=y))
    assert actual>=0 and np.isfinite(actual)
    assert actual==pytest.approx(integral,rel=1e-8,abs=1e-12*mu)


@pytest.mark.parametrize('pi',[0,.01,.2,.9,1])
def test_distribution_normalization_quantile_inverse(pi):
    mu=2.;alpha=np.array([.1,.5,.9]);q=e.zie(pi,mu,alpha=alpha)
    assert np.all(np.diff(q)>=0)
    cdf=1-pi*np.exp(-q/mu)
    assert np.all(cdf>=alpha-1e-12)
    assert np.allclose(cdf[q>0],alpha[q>0])
    assert (1-pi)+pi==1
    assert np.all(np.diff(e.zie(pi,mu,thresholds=[.1,1,5,10]))<=0)


@pytest.mark.parametrize('pi,mu,y',[(-.1,1,0),(1.1,1,0),(.5,0,0),(.5,-1,0),(.5,np.nan,0),(.5,1,-1)])
def test_invalid_cdf_closed(pi,mu,y):
    with pytest.raises(ValueError):e.zie(pi,mu,y=y)


def test_zero_trace_events_are_distinct():
    y=np.array([0,1e-9,.099,.1,1,5,10])
    assert [e.event(y,k).sum() for k in e.EVENTS]==[6,4,3,2,1]
    assert np.sum(y==0)+np.sum((y>0)&(y<.1))+np.sum(y>=.1)==len(y)


@pytest.mark.parametrize('n',[4,5])
def test_pava_matches_weighted_isotonic(n):
    values=np.random.default_rng(21).uniform(size=(25,n))
    actual=e.pava(values)
    expected=np.array([isotonic_regression(row,increasing=False).x for row in values])
    np.testing.assert_allclose(actual,expected,atol=4e-8)
    assert np.all(np.diff(actual,axis=-1)<=0)


def test_primary_four_unmodified_by_joint_diagnostic():
    raw=np.array([[.1,.9,.8,.3,.1,2.,-.1,.2,3.]],np.float32)
    lock=dict(bank={m:[dict(type='identity') for _ in range(5)] for m in e.METHODS},positive_method='raw',threshold_method='raw')
    _,four,pi,primary,joint=e.bank_outputs(raw,lock)
    np.testing.assert_array_equal(primary,four['raw'])
    assert pi[0]<primary[0,0]
    assert np.all(np.diff(joint,axis=-1)<=0)
    np.testing.assert_array_equal(raw[:,1:5],primary)


def test_importer_float32_arithmetic_tolerance_keeps_strict_keys():
    value=np.array([.01,.5,.99],np.float32)
    assert p.derived_float32_match(value,np.nextafter(value,np.float32(1)))
    assert not p.derived_float32_match(value,value+np.float32(1e-4))
    assert not p.derived_float32_match(value,value.astype(np.float64))
    assert not p.derived_float32_match(value,value.reshape(3,1))
    assert not p.derived_float32_match(value,np.array([np.nan,.5,.99],np.float32))


def test_seed_stable_and_independent_of_python_hash():
    cfg=dict(future_seed=20261123)
    assert e.seed(cfg,2020,'gt0',4,'base_fit')==e.seed(cfg,2020,'gt0',4,'base_fit')
    assert e.seed(cfg,2020,'gt0',4,'base_fit')!=e.seed(cfg,2020,'gt0',28,'base_fit')


def test_proper_native_selection_losses():
    assert e.loss([.8,.2],[1,0],'gt0')==pytest.approx(-np.log(.8))
    assert e.loss([2],[4],'mean_positive')==pytest.approx(2+np.log(2))
    assert e.loss([1],[3],'q0.9')==pytest.approx(1.8)
    with pytest.raises(ValueError):e.loss([1],[0],'mean_positive')


def test_selection_tie_priority():
    rows=[dict(L=28,score=1.,best_iteration=1),dict(L=4,score=1+1e-13,best_iteration=8)]
    assert e.choose(rows)['L']==4


def test_empirical_complete_cdf_crps_atom():
    x=np.array([0.,0.,1.,3.]);y=np.array([0.,.1,2.,10.])
    expected=np.array([np.abs(x-z).mean()-.5*np.abs(x[:,None]-x[None,:]).mean() for z in y])
    np.testing.assert_allclose(e.Empirical.crps(x,y),expected,atol=1e-12)


def test_auc_ap_ties_and_missing_not_zero():
    result,bins=v.binary_scores([.5,.5,.5,.5],[0,1,0,1])
    assert result['ROC_AUC']==pytest.approx(.5)
    assert result['AP']==pytest.approx(.5)
    result,bins=v.binary_scores([.1,.2],[0,0])
    assert result['AP'] is None and result['ROC_AUC'] is None
    assert any(r['status']=='NOT_AVAILABLE' for r in bins)


def test_policy_full_counts_and_no_alert_far():
    ct=e.contingency([False,False],[True,False]);assert ct.tolist()==[0,1,0,1]
    scores=e.event_scores(ct);assert scores['FAR'] is None and scores['POD']==0
    prob=np.array([[.3,.2,.1,.09]])
    independent=e.decisions(prob,[.5,.5,.5,.05]);nested=e.decisions(prob,[.5,.5,.5,.05],True)
    assert independent.tolist()==[[False,False,False,True]] and nested.all()


def test_quantiles_zero_atom_strict_weak_and_crossings():
    result=v.quantile_scores(np.zeros((4,3)),np.zeros(4))
    assert result['strict_coverage']==[0,0,0] and result['weak_coverage']==[1,1,1]
    assert result['crossing_cases']==0


def test_origin_calendar_bootstrap_preserves_gaps_and_size():
    h=np.r_[np.arange(0,50*24,6),np.arange(60*24,130*24,6)].astype(np.int64)
    start,size,lo,length=v.calendar_blocks(h,30,20,12)
    assert size.sum()==length==130
    stats=np.c_[np.full(len(h),18),np.full(len(h),36),np.full(len(h),18)]
    reps=v.bootstrap_difference(h,stats,30,start,size,lo,length)
    np.testing.assert_allclose(reps,1)
    assert start.shape==(20,5) and size[-1]==10


@pytest.mark.parametrize('name',['../x','/abs','C:/x','a\\b','a/../b','CON.txt','x.','a//b'])
def test_unsafe_archive_names(tmp_path,name):
    z=tmp_path/'bad.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr(name,'data')
    if '\\' in name:
        # Windows ZipInfo normalizes separators while writing; construct hostile bytes.
        z.write_bytes(z.read_bytes().replace(name.replace('\\','/').encode(),name.encode()))
    with pytest.raises(ValueError):p.checked_archive(z)


def test_zip_collisions_symlink_and_bomb(tmp_path):
    z=tmp_path/'collision.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('a.txt','x');f.writestr('A.txt','x')
    with pytest.raises(ValueError):p.checked_archive(z)
    z=tmp_path/'link.zip'
    item=zipfile.ZipInfo('link');item.external_attr=(0o120777<<16)
    with zipfile.ZipFile(z,'w') as f:f.writestr(item,'target')
    with pytest.raises(ValueError):p.checked_archive(z)
    z=tmp_path/'bomb.zip'
    with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_DEFLATED) as f:f.writestr('data',b'0'*2*1024**2)
    with pytest.raises(ValueError):p.checked_archive(z)


def test_manifest_mutation_and_safe_extract(tmp_path):
    a=tmp_path/'source';a.mkdir();(a/'test.txt').write_text('hello')
    e.write(a/'experiment_manifest.json',dict(files=p.b.files(a)))
    p.verify_manifest(a);z=tmp_path/'payload.zip';p.archive(a,z);dest=tmp_path/'extract';p.extract(z,dest);p.verify_manifest(dest)
    (dest/'test.txt').write_text('tampered')
    with pytest.raises(ValueError):p.verify_manifest(dest)


def test_local_scientific_guard_even_when_tests_run_on_kaggle(monkeypatch,tmp_path):
    # Explicitly remove Kaggle marker; do not assume test host is local.
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError):e.require_kaggle(tmp_path)
    for fn in [e.train_trials,e.generate_raw,e.select_calibration,e.select_policy,e.finalize_predictions,v.metrics,v.bootstrap,v.render]:
        with pytest.raises(RuntimeError):fn(tmp_path,tmp_path,{})


def test_calibration_support_counts_valid_days_and_identity():
    cfg=e.read(ROOT/'kaggle/weather_ai/phase6b/config.json')
    y=np.tile([False,True],1000);prob=np.tile([.2,.8],1000);h=np.arange(len(y),dtype=np.int64)*6
    valid=np.zeros(len(y),np.int64)
    rec=e.calibrator(prob,y,h,valid,cfg,'platt')
    assert rec['status']=='FALLBACK' and rec['reason']=='insufficient_cases_or_days'
    np.testing.assert_array_equal(e.transform(prob,rec),prob)


@pytest.fixture
def synthetic_data(tmp_path):
    root=tmp_path/'synthetic_only';base=root/'inputs/canonical';base.mkdir(parents=True)
    cfg=e.read(ROOT/'kaggle/weather_ai/phase6b/config.json');cfg=copy.deepcopy(cfg)
    cfg['outer_years']=[2020];cfg['sample_fit_cases']=512;cfg['sample_tune_cases']=256
    cfg['base_support']={k:1 for k in cfg['base_support']}
    cfg['future_lightgbm'].update(max_rounds=3,min_data_in_leaf=2,num_leaves=4,max_depth=2)
    cfg['p0_min_unique_states']=2
    rng=np.random.default_rng(12);n=1250;h=400002+np.arange(n,dtype=np.int64)*6
    states=rng.normal(size=(n,7,6,3));states[:,0]+=295;states[:,1]+=290
    rain=np.array([0.,.001,.1,1.,5.,12.]);states[:,4]=rain[(np.arange(n)[:,None,None]+np.arange(18).reshape(6,3)[None])%6]
    states[:,5]=np.abs(states[:,5])*1e6
    for name,arr in [('states',states),('valid_hour',h),('qc',np.zeros_like(states,dtype=np.uint8))]:e.save(base/(name+'.npy'),arr)
    e.write(base/'schema.json',dict(channels=e.CHANNELS,units=['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h'],latitude=e.LAT[::3].tolist(),longitude=e.LON[:3].tolist(),shape=list(states.shape),timestep_hours=6))
    frames=[];registry=[]
    for i,role in enumerate(e.ROLES):
        oi=30+i*190+np.arange(32)*4;oh=h[oi]
        frames.append(pd.DataFrame(dict(fold=2020,role=role,origin_hour=oh,origin_index=oi)))
        registry.append(dict(fold=2020,role=role,origins=len(oi),first_hour=int(oh[0]),last_hour=int(oh[-1]),max_label_hour=int(oh[-1]+360),origin_sha256=e.identity(oh)))
    pd.concat(frames).to_parquet(root/'inputs/fold_origin_indices.parquet',index=False);e.csv(root/'inputs/fold_registry.csv',registry)
    oi=frames[0].origin_index.to_numpy();ix=np.unique((oi[:,None]+np.arange(1,61)).ravel());pd.DataFrame(dict(state_index=ix,valid_hour=h[ix])).to_parquet(root/'inputs/p0_prefix_2020.parquet',index=False)
    e.write(root/'dataset_upload_manifest.json',dict(phase='SYNTHETIC_UNIT_FIXTURE_NOT_WEATHER_RESULTS'))
    return root,cfg


def test_synthetic_adapter_masks_prefix_and_target_semantics(synthetic_data):
    root,cfg=synthetic_data
    with e.Data(root) as d:
        part=d.part(2020,'outer_evaluation');oi=part.origin_index.to_numpy()[:1]
        x=e.features(d.flat,d.hours,oi,np.array([60]),np.array([17]),28)
        altered=np.array(d.flat);altered[oi[0]+1:]=-1e20
        np.testing.assert_array_equal(x,e.features(altered,d.hours,oi,np.array([60]),np.array([17]),28))
        with pytest.raises(ValueError):d.samples(2020,'outer_evaluation','gt0',4,cfg)
        p0=e.Empirical(d,2020,cfg)
        assert d.hours[p0.indices].max()<d.part(2020,'base_tune').origin_hour.min()
        ids,y,_=d.samples(2020,'base_fit','mean_positive',4,cfg);assert len(ids)<=512 and np.all(y>0) and np.any(y<.1)
        ids,y,_=d.samples(2020,'base_fit','q0.1',4,cfg);assert np.any(y==0)


def test_tiny_synthetic_nine_head_reload_resume(synthetic_data,monkeypatch):
    root,cfg=synthetic_data;out=root/'unit_outputs'
    monkeypatch.setattr(e,'require_kaggle',lambda _:None)  # Fixture root only; never a real dataset.
    e.train_trials(root,out,cfg)
    receipts=list((out/'models').glob('*/*/L*/receipt.json'));assert len(receipts)==18
    before={str(f):e.sha(f) for f in receipts}
    e.train_trials(root,out,cfg)
    assert before=={str(f):e.sha(f) for f in receipts}
    with e.Data(root) as d:
        c=e.Empirical(d,2020,cfg);ids=np.array([0,1079],np.int64)
        first=e.selected_predict(d,c,out,2020,'outer_evaluation',ids);d.model_cache.clear()
        again=e.selected_predict(d,c,out,2020,'outer_evaluation',ids)
        np.testing.assert_allclose(first,again,rtol=0,atol=0)
        assert first.shape==(2,9) and np.isfinite(first).all() and np.all(first[:,5]>0)


def test_bounded_synthetic_stages_calibration_policy_and_metrics(synthetic_data,monkeypatch):
    root,cfg=synthetic_data;out=root/'bounded_unit_outputs'
    monkeypatch.setattr(e,'require_kaggle',lambda _:None)
    with e.Data(root) as d:
        n=len(d.part(2020,'outer_evaluation'))
        for model in ['B2_OOF','TCN_mean']:e.save(root/f'inputs/baselines/2020/{model}.npy',np.ones((n,60,18),np.float32))
    e.train_trials(root,out,cfg);e.generate_raw(root,out,cfg)
    e.select_calibration(root,out,cfg);e.select_policy(root,out,cfg);e.generate_raw(root,out,cfg,outer=True)
    e.finalize_predictions(root,out,cfg);e.fixtures(root,out,cfg)
    lock=e.read(out/'locks/2020/calibration.json');policy=e.read(out/'locks/2020/policy.json')
    p.validate_locks(lock,policy,cfg)
    changed=copy.deepcopy(policy);changed['cutoffs'][0]=.12345
    with pytest.raises(ValueError):p.validate_locks(lock,changed,cfg)
    # One tiny, synthetic cell only. No ERA5 full evaluation, bootstrap or rendering.
    monkeypatch.setattr(v,'strata',lambda h:[('lead_group','6_24h',np.ones(len(h),bool),slice(0,4),slice(None))])
    v.metrics(root,out,cfg)
    table=pd.read_csv(out/'metrics/probability.csv');assert {'P0','P2_selected','P5_ZIE'}.issubset(set(table.model))
    assert np.isfinite(table.Brier).all()
    v.metrics(root,out,cfg,destination=out/'unit_replayed_metrics')
    assert {f.name:e.sha(f) for f in (out/'metrics').glob('*.csv')}=={f.name:e.sha(f) for f in (out/'unit_replayed_metrics').glob('*.csv')}
    policy=pd.read_csv(out/'metrics/policies.csv')
    np.testing.assert_array_equal(policy[['hits','misses','false_alarms','correct_negatives']].sum(axis=1),policy.N)
    with np.load(out/'fixtures/2020/reload.npz',allow_pickle=False) as f:assert f['raw'].shape==(2160,9)


def test_isotonic_compact_knots_match_full_interpolation():
    cfg=e.read(ROOT/'kaggle/weather_ai/phase6b/config.json')
    rng=np.random.default_rng(4);p=rng.uniform(.01,.99,4000);y=rng.uniform(size=4000)<p
    h=np.arange(4000,dtype=np.int64)*6
    rec=e.calibrator(p,y,h,h+6,cfg,'isotonic')
    assert rec['status']=='FITTED' and rec['fit_attempted']
    order=np.argsort(p);x=p[order];expected=isotonic_regression(y[order].astype(float)).x
    probes=np.linspace(0,1,401)
    np.testing.assert_allclose(e.transform(probes,rec),np.interp(probes,x,expected),atol=1e-15)


def test_platt_separation_constant_and_positive_slope():
    cfg=e.read(ROOT/'kaggle/weather_ai/phase6b/config.json');rng=np.random.default_rng(2)
    h=np.arange(4000,dtype=np.int64)*6;p=rng.uniform(.1,.9,4000);y=rng.uniform(size=4000)<p
    rec=e.calibrator(p,y,h,h+6,cfg,'platt')
    assert rec['type']=='platt' and rec['slope']>0
    np.testing.assert_array_less(-1e-12,np.diff(e.transform(np.linspace(0,1,30),rec)))
    assert e.calibrator(np.full(4000,.5),y,h,h+6,cfg,'platt')['reason']=='constant_probability'
    assert 'separation' in e.calibrator(np.where(y,.8,.2),y,h,h+6,cfg,'platt')['reason']


def test_failed_data_constructor_releases_windows_maps(synthetic_data):
    root,cfg=synthetic_data;schema=root/'inputs/canonical/schema.json';record=e.read(schema);record['units'][4]='m';e.write(schema,record)
    with pytest.raises(ValueError):e.Data(root)
    # Windows disallows replacement of an open mapping; this fails if init leaked it.
    target=root/'inputs/canonical/states.npy';renamed=target.with_name('closed.npy');target.rename(renamed);renamed.rename(target)


def test_origin_mapping_and_mask_fail_closed(synthetic_data):
    root,cfg=synthetic_data;path=root/'inputs/fold_origin_indices.parquet';frame=pd.read_parquet(path);original=frame.copy()
    frame.loc[0,'origin_index']+=1;frame.to_parquet(path,index=False)
    with pytest.raises(ValueError,match='alignment'):e.Data(root)
    original.to_parquet(path,index=False)
    qcpath=root/'inputs/canonical/qc.npy';qc=np.load(qcpath);qc[30,0,0,0]=1;e.save(qcpath,qc)
    with pytest.raises(ValueError,match='windows'):e.Data(root)


def test_notebook_uses_real_bootstrap_api_when_prepared():
    path=ROOT/p.FOLDER/'weather_ai_phase6b.ipynb'
    if not path.exists():pytest.skip('Notebook generated at packaging; pure source checks run before prepare')
    nb=e.read(path);text='\n'.join(''.join(c['source']) for c in nb['cells'])
    assert 'bootstrap.install(' in text and 'materialize_input' not in text
    assert "worker('package')" in text and 'MAX_NEW_FITS' in text
    for c in nb['cells']:
        if c['cell_type']=='code':compile(''.join(c['source']),str(path),'exec')

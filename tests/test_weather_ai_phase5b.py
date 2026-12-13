"""Software fixtures only. Never fit a correction or plot research results locally."""
from pathlib import Path
import ast
import json
import sys
import zipfile

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase5b import pipeline as p
from training.weather_ai_correction import experiment as e
from training.weather_ai_correction import evaluation as v


def config():return json.loads((ROOT/p.FOLDER/'config.json').read_text(encoding='utf-8'))


def hours(text):return int(pd.Timestamp(text,tz='UTC').timestamp()//3600)


def role_fixture():
    frame=pd.DataFrame(dict(fold=['OOF_2020','OOF_2021','OOF_2022','OOF_2023'],role=['outer_predict']*4,
        origin_hour=[hours(f'{y}-01-16') for y in [2020,2021,2022,2023]]))
    cfg=config();cfg['origins']={'fit':2,'selection':1,'audit':1}
    return frame,cfg


def test_local_fitting_guard_is_platform_independent(monkeypatch,tmp_path):
    # On Kaggle this test still simulates a non-Kaggle context explicitly.
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError):e.require_kaggle(tmp_path)


@pytest.mark.parametrize('operation',['simple','climatology','head','generate','smoke','selection','tables','render'])
def test_scientific_entry_points_fail_before_data_access(monkeypatch,tmp_path,operation):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    class NoData:root=tmp_path
    data=NoData();cfg=config()
    calls={
        'simple':lambda:e.fit_simple(data,tmp_path,cfg,'B2_OOF'),
        'climatology':lambda:e.fit_climatology(data,tmp_path,cfg),
        'head':lambda:e.train_head(data,tmp_path,cfg,'B2_OOF','regression_l1','2t',None,None),
        'generate':lambda:e.generate(data,tmp_path,cfg,'audit',e.ARMS),
        'smoke':lambda:e.smoke(data,tmp_path,cfg),
        'selection':lambda:v.lock_selection(data,tmp_path,cfg),
        'tables':lambda:v.tables(data,tmp_path,cfg,tmp_path),
        'render':lambda:v.render(tmp_path,tmp_path,cfg,tmp_path)}
    with pytest.raises(RuntimeError):calls[operation]()


def test_roles_counts_and_purge():
    frame,cfg=role_fixture();roles=e.role_hours(frame,cfg)
    assert [len(roles[x]) for x in ['fit','selection','audit']]==[2,1,1]
    assert max(roles['fit'])+360<min(roles['selection'])


def test_label_overlap_rejected():
    frame,cfg=role_fixture();frame.loc[2,'origin_hour']=frame.loc[1,'origin_hour']+360
    with pytest.raises(ValueError):e.role_hours(frame,cfg)


def test_duplicate_origin_rejected():
    frame,cfg=role_fixture();frame.loc[2,'origin_hour']=frame.loc[0,'origin_hour']
    with pytest.raises(ValueError):e.role_hours(frame,cfg)


def test_sampling_reproducible_shared_integer_keys():
    h=np.arange(100,124,6,dtype=np.int64)
    a=e.cases(h,53,17);b=e.cases(h,53,17)
    pd.testing.assert_frame_equal(a,b)
    assert a.case_id.is_unique and not a.duplicated(['origin_hour','lead_step','grid']).any()
    assert np.all(a.inclusion_probability==53/(len(h)*1080))
    assert np.array_equal(a.origin_hour.to_numpy(),h[a.case_id.to_numpy()//1080])
    assert a.lead_step.between(1,60).all() and a.grid.between(0,17).all()
    assert all(a[x].dtype==np.dtype('int64') for x in ['case_id','origin_hour','lead_step','grid','population_rows'])


def test_sampling_full_population():
    a=e.cases(np.array([hours('2020-01-16')]),5000,1)
    assert len(a)==1080 and np.all(a.inclusion_probability==1)


def test_support_does_not_inflate_grid_or_leads():
    h=np.arange(hours('2020-01-01'),hours('2021-01-01'),6,dtype=np.int64)
    s=e.support(h);root=s[s.level=='target'].iloc[0]
    assert root.distinct_origins==1464 and root.origin_days==366
    assert len(s[s.level=='leaf'])==64
    assert root.origin_lead_pairs==1464*60


def test_sparse_support_fallback_eligibility():
    s=e.support(np.arange(0,24,6,dtype=np.int64));assert not s.eligible.any()


def test_support_duplicate_is_error():
    with pytest.raises(ValueError):e.support([0,0,6])


def test_m2_recursive_shrinkage_and_sparse_fallback():
    h=np.array([hours('2020-01-01')]);node=lambda mean,eligible=True:dict(mean=[mean]*7,days=60,origins=120,eligible=eligible)
    model=dict(M2={'target|':node(2),'lead|0':node(4),'hour|0:6':node(8),'leaf|0:1:6':node(10)},shrinkage_days=60)
    a=e.conditional_offsets(model,h)
    assert np.all(a[0,0,:,0]==7.75)
    model['M2']['leaf|0:1:6']['eligible']=False
    assert np.all(e.conditional_offsets(model,h)[0,0,:,0]==5.5)
    model['M2']={};assert np.all(e.conditional_offsets(model,h)==0)


@pytest.mark.parametrize('dtype',[np.float32,np.float64])
def test_projection_contract_and_immutability(dtype):
    a=np.zeros((2,60,7,18),dtype=dtype);a[:,:,0]=280;a[:,:,1]=282;a[:,:,4]=-1;a[:,:,5]=-2;a[:,:,6]=-3
    before=a.copy();b=e.project(a)
    assert np.array_equal(a,before) and np.all(b[:,:,1]==280)
    assert np.all(b[:,:,4:6]==0) and np.array_equal(b[:,:,6],a[:,:,6])
    assert np.array_equal(b[:,:,0],a[:,:,0]) and np.array_equal(b[:,:,2:4],a[:,:,2:4])


def test_offset_residual_sign():
    a=np.zeros((1,60,7,18));model={'M1_mean':[2]*7,'M1_median':[-1]*7}
    assert np.all(e.apply_simple(a,model,[0],'M1_mean')==2)
    assert np.all(e.apply_simple(a,model,[0],'M1_median')==-1)
    assert np.all(e.apply_simple(a,model,[0],'M0')==0)


def feature_fixture():
    h=np.arange(0,80*6,6,dtype=np.int64)
    a=np.arange(len(h)*7*18,dtype=float).reshape(len(h),7,18)
    f=pd.DataFrame(dict(origin_hour=[h[35],h[40]],lead_step=[60,1],grid=[0,17]))
    return a,h,f


def test_future_observations_do_not_change_features():
    a,h,f=feature_fixture();x=e.features(a,h,f,[4,5]);poison=a.copy();poison[41:]=np.nan
    assert np.array_equal(x,e.features(poison,h,f,[4,5]))
    assert x.shape==(2,len(e.names(28))) and np.array_equal(x[:,0],[4,5])
    assert not any('reference' in name or 'era5_value' in name or 'target_error' in name for name in e.names())


def test_future_columns_rejected():
    a,h,f=feature_fixture();f['era5_value']=123
    with pytest.raises(ValueError):e.features(a,h,f,[1,2])


def test_history_gap_rejected():
    a,h,f=feature_fixture();h[30]-=1
    with pytest.raises(ValueError):e.features(a,h,f,[1,2])


def test_daily_persistence_uses_four_past_endpoints_only(tmp_path):
    a,h,f=feature_fixture()
    class Fixture:
        flat=a
        hours=h
        def indices(self,oh):return pd.Index(h).get_indexer(oh)
    data=Fixture();oh=np.array([h[35]])
    pred=e.baseline(data,tmp_path,oh,'DailyPersistence')
    assert np.array_equal(pred[0,:4],a[[32,33,34,35]].astype(np.float32))
    assert np.array_equal(pred[0,4:8],pred[0,:4])


def test_resource_plan_counts_reference_float64_and_all_arms(tmp_path):
    for year in [2020,2021,2022,2023]:
        for base in e.BASES:
            path=tmp_path/f'inputs/base/OOF_{year}/{base}.npy';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fixture')
    cfg=config();plan=p.resource_plan(tmp_path,cfg)
    assert plan['measured_input_forecast_bytes']==8*len(b'fixture')
    assert plan['expected_prediction_and_reference_bytes']==5604*60*7*18*(26*4+8)
    assert plan['max_M3_fits']==28 and plan['max_M3_boosting_rounds']==4480


def test_resume_disk_requirement_accounts_for_existing_outputs_and_full_export():
    cfg=config();plan=dict(expected_prediction_and_reference_bytes=5*1024**3,metadata_bootstrap_CSV_reserve_bytes=1024**3)
    assert p.resource_requirement(plan,cfg,0)==15*1024**3
    assert p.resource_requirement(plan,cfg,2*1024**3)==13*1024**3
    assert p.resource_requirement(plan,cfg,20*1024**3)==9*1024**3


def test_resume_checks_resources_before_skipping_successful_old_stage(monkeypatch,tmp_path):
    cfg=tmp_path/p.FOLDER/'config.json';e.write(cfg,config())
    e.write(tmp_path/'dataset_upload_manifest.json',{'software_fixture':True})
    monkeypatch.setattr(e,'require_kaggle',lambda root:None)
    calls=[]
    def fail(*args):calls.append('current_resources');raise RuntimeError('new session has too little RAM/disk')
    monkeypatch.setattr(p,'live_resource_guard',fail)
    monkeypatch.setattr(p,'stage_done',lambda *args:calls.append('old_stage_receipt') or True)
    with pytest.raises(RuntimeError,match='new session'):p.worker(tmp_path,'software_fixture','smoke')
    assert calls==['current_resources']
    assert e.read(tmp_path/'runs/software_fixture/RUN_INCOMPLETE.json')['status']=='RESOURCE_PREFLIGHT_FAILED'
    assert not (tmp_path/'runs/software_fixture/completion.json').exists()


def test_unsigned_signaling_not_used_for_fingerprint():
    assert e.fingerprint(np.array([6,12],dtype=np.int32))==e.fingerprint(np.array([6,12],dtype=np.int64))


def test_mapped_reader_closes_on_exception(tmp_path):
    f=tmp_path/'x.npy';e.save_array(f,np.arange(10))
    with pytest.raises(RuntimeError):
        with e.mapped(f) as a:
            assert a[2]==2
            raise RuntimeError('software fixture')
    f.rename(tmp_path/'moved.npy');(tmp_path/'moved.npy').unlink()


def test_metrics_and_undefined_FAR():
    assert v.continuous([2,4],[1,2])==dict(N=2,MAE=1.5,RMSE=np.sqrt(2.5),Bias=1.5)
    m=v.rain([0,0],[12,0],10)
    assert m['hits']==0 and m['misses']==1 and m['FAR'] is None and m['POD']==0 and m['CSI']==0
    with pytest.raises(ValueError):v.continuous([np.nan],[1])


def test_pair_bootstrap_constant_and_RMSE_reconstruction():
    h=np.arange(240)*24
    # Each origin:2cases; A errors[1,3], B errors[0,0].
    s=np.tile([2,4,10,4,0,0,0],(len(h),1))
    r=v.pair_blocks(h,s,30,20,7)
    assert r.shape==(20,3) and np.allclose(r,[2,np.sqrt(5),2])
    assert np.array_equal(r,v.pair_blocks(h,s,30,20,7))


def test_calendar_gap_bootstrap_keeps_counts():
    h=np.r_[np.arange(100)*24,np.arange(150,260)*24];s=np.tile([1,2,4,2,1,1,1],(len(h),1))
    assert np.allclose(v.pair_blocks(h,s,30,20,7),[1,1,1])
    assert v.pair_blocks([0,24],np.tile([1,1,1,1,0,0,0],(2,1)),30,2,7).size==0


def test_event_block_CI_constant_and_no_alarm_unavailable():
    h=np.arange(200)*24;a=np.tile([2,1,1,6],(len(h),1));b=np.tile([1,2,2,5],(len(h),1))
    r=v.event_blocks(h,a,b,30,10,7)
    assert np.allclose(r[:,0],.5-.2) and np.allclose(r[:,1],2/3-1/3)
    z=np.tile([0,1,0,9],(len(h),1));r=v.event_blocks(h,z,b,30,10,7)
    assert np.isnan(r[:,2]).all()


def selection_record(arm,order,score,rmae,rrmse,csi,role='selection'):
    return dict(arm=arm,order=order,primary_score=score,rain_MAE=rmae,rain_RMSE=rrmse,rain_mean_CSI=csi,role=role)


def test_rain_guard_prevents_MAE_only_selection():
    # Better multi-target score cannot rescue an arm dominated on every rain goal.
    a=selection_record('a',0,.1,5,5,.1);b=selection_record('b',1,.2,3,4,.2)
    winner,eligible=v.choose_candidates([a,b]);assert winner=='b' and len(eligible)==1


def test_selection_tie_and_no_audit():
    a=selection_record('a',0,.1,1,1,.1);b=selection_record('b',1,.1,1,1,.1)
    assert v.choose_candidates([b,a])[0]=='a'
    a['role']='audit'
    with pytest.raises(ValueError):v.choose_candidates([a,b])


def test_selection_missing_stat_stops():
    a=selection_record('a',0,np.nan,1,1,.1)
    with pytest.raises(ValueError):v.choose_candidates([a])


def test_receipt_and_wrong_handoff_fail_closed(tmp_path):
    with pytest.raises(FileNotFoundError):p.evidence(tmp_path)
    e.write(tmp_path/'dataset_upload_manifest.json',dict(phase='5A.1',handoff_version=2,experiment_id='x'))
    with pytest.raises(ValueError):p.verify_input(tmp_path)


def test_stage_commit_integrity_and_idempotence(tmp_path):
    f=tmp_path/'m.txt';f.write_text('fixture')
    p.commit_stage(tmp_path,'smoke',[f]);assert p.stage_done(tmp_path,'smoke')
    f.write_text('changed')
    with pytest.raises(ValueError):p.stage_done(tmp_path,'smoke')


@pytest.mark.parametrize('name',['../x','C:/secret','a\\b','/absolute','CON','a/../b'])
def test_unsafe_paths_and_ids(name):
    with pytest.raises(ValueError):p.b.safe_name(name)


def test_cleanup_failure_never_issues_receipt(monkeypatch,tmp_path):
    archive=tmp_path/'input.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr('run_identity.json',json.dumps({'run_id':'test_run'}))
    side=tmp_path/'side.json';e.write(side,dict(bytes=archive.stat().st_size,sha256=e.sha(archive)))
    monkeypatch.setattr(p,'protected',lambda root:{'production':'fixture'})
    monkeypatch.setattr(p,'validate_result',lambda root,out:dict(status='FIXTURE'))
    real=p.tempfile.TemporaryDirectory
    class CleanupFails:
        def __init__(self,*a,**kw):self.inner=real(*a,**kw)
        def __enter__(self):return self.inner.__enter__()
        def __exit__(self,*args):self.inner.__exit__(*args);raise PermissionError('simulated Windows reader lock')
    monkeypatch.setattr(p.tempfile,'TemporaryDirectory',CleanupFails)
    with pytest.raises(PermissionError):p.import_result(tmp_path,archive,side)
    assert not list(tmp_path.rglob('import_receipt.json'))
    assert not (tmp_path/'reports/weather_ai/phase5b/test_run').exists()


def test_registered_scope_budget_and_no_future_contract():
    cfg=config();assert cfg['m3']['fit_cap']==2*2*7==28
    assert cfg['m3']['round_cap']==28*160
    assert cfg['m2']['shrinkage_days']==60 and cfg['m2']['minimum_origins']==120 and cfg['m2']['minimum_origin_days']==60
    assert len(e.ARMS)==12 and len(set(e.ARMS))==12
    assert cfg['guards']==dict(future_observed_features=False,ECMWF_future_inputs=False,MOS_inputs=False,soil_inputs=False,local_fitting=False,operational=False,CDS_resume=False)


def test_notebook_cells_parse_and_pinned_hashes():
    path=ROOT/p.FOLDER/'weather_ai_phase5b.ipynb'
    notebook=json.loads(path.read_text(encoding='utf-8'))
    codes=[''.join(c['source']) for c in notebook['cells'] if c['cell_type']=='code']
    for code in codes:ast.parse(code)
    assert e.sha(ROOT/p.FOLDER/'pipeline.py') in codes[0]
    assert e.sha(ROOT/p.FOLDER/'config.json') in codes[0]
    assert e.sha(ROOT/'kaggle/weather_ai/phase2/pipeline.py') in codes[0]
    assert "worker('project_audit')" in '\n'.join(codes)


def test_source_has_no_pickle_and_complete_roadmap():
    for name in p.CODE:
        if name.endswith('.py'):
            ast.parse((ROOT/name).read_text(encoding='utf-8'))
    assert [x[0] for x in p.roadmap()]==['0','1','2','2B','2C','3','3B','4A','4A.1','4B','4C','5A','5A.1','5A.2','5B','6','7','8']
    for name in ['training/weather_ai_correction/experiment.py','training/weather_ai_correction/evaluation.py']:
        assert 'pickle.load' not in (ROOT/name).read_text(encoding='utf-8')

"""Tiny synthetic fixtures only; no local weather fitting/OOF evaluation/render."""
import importlib.util
import ast
import json
import os
from pathlib import Path
import stat
import sys
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
for x in [ROOT,ROOT/'kaggle']:
    if str(x) not in sys.path:sys.path.insert(0,str(x))
from weather_ai.phase5a1 import pipeline as p
from training.weather_ai_oof import experiment as e
from training.weather_ai_oof import evaluation as ev


def fold_fixture():
    def h(s):return int(pd.Timestamp(s,tz='UTC').value//3_600_000_000_000)
    allhours=np.arange(h('2018-01-08'),h('2024-01-01'),6);rows=[]
    for y in range(2020,2024):
        roles={'inner_fit':allhours[allhours<h(f'{y-1}-07-01')],
               'inner_tune':allhours[(allhours>=h(f'{y-1}-07-16'))&(allhours<h(f'{y}-01-01'))],
               'outer_refit':allhours[allhours<h(f'{y}-01-01')],
               'outer_predict':allhours[(allhours>=h(f'{y}-01-16'))&(allhours<h(f'{y+1}-01-01'))]}
        for role,values in roles.items():
            rows.extend(dict(fold=f'OOF_{y}',role=role,origin_hour=int(x),origin_utc=pd.Timestamp(x*3600,unit='s',tz='UTC').isoformat()) for x in values)
    return pd.DataFrame(rows)


def test_fold_counts_and_purges():
    rows=p.fold_check(fold_fixture())
    assert sum(r['origins'] for r in rows if r['role']=='outer_predict')==5604
    assert len(rows)==16


def test_duplicate_fold_identity_rejected():
    d=fold_fixture()
    with pytest.raises(ValueError):p.fold_check(pd.concat([d,d.iloc[:1]]))


def test_training_labels_beyond_cutoff_rejected():
    d=fold_fixture();mask=(d.fold=='OOF_2020')&(d.role=='outer_refit');i=d[mask].index[-1]
    d.loc[i,'origin_hour']+=24
    with pytest.raises(ValueError):p.fold_check(d)


def test_tune_or_outer_membership_not_silently_changed():
    d=fold_fixture();i=d[(d.fold=='OOF_2021')&(d.role=='outer_predict')].index[0];d=d.drop(i)
    with pytest.raises(ValueError):p.fold_check(d)


def test_future_training_year_rejected():
    d=fold_fixture();i=d[(d.fold=='OOF_2020')&(d.role=='inner_tune')].index[-1]
    d.loc[i,'origin_hour']=473712
    with pytest.raises(ValueError):p.fold_check(d)


def test_fold_timezone_identity_rejected():
    d=fold_fixture();d.loc[0,'origin_utc']='2099-01-01T00:00:00Z'
    with pytest.raises(ValueError):p.fold_check(d)


@pytest.mark.parametrize('name',['../x','x/y','x\\y','','C:bad'])
def test_run_id_paths(name):
    with pytest.raises(ValueError):p.validate_id(name)


def test_worker_guard_rejects_without_environment_even_on_kaggle(monkeypatch):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError):p.require_kaggle()


def test_notebook_cells_compile_and_requirements_profile_has_real_newlines():
    nb=json.loads((ROOT/p.FOLDER/'weather_ai_phase5a1.ipynb').read_text(encoding='utf-8'))
    profiles=[]
    for cell in nb['cells']:
        if cell['cell_type']=='code':
            tree=ast.parse(''.join(cell['source']))
            profiles.extend(x.value for x in ast.walk(tree) if isinstance(x,ast.Constant) and isinstance(x.value,str) and x.value.startswith('torch=='))
    assert len(profiles)==2
    assert all(chr(10) in value and chr(92)+'n' not in value for value in profiles)


def test_positive_kaggle_guard_checks_root():
    # Platform-independent fake surfaces avoid the old Phase3B local-guard test bug.
    from pathlib import PurePosixPath
    class FakePath(PurePosixPath):
        def is_dir(self):return str(self) in ['/kaggle/input','/kaggle/working']
        def resolve(self):return self
    with patch.object(p,'Path',FakePath),patch.dict(os.environ,{'KAGGLE_KERNEL_RUN_TYPE':'Interactive'}):
        p.require_kaggle('/kaggle/working/workspace')
        with pytest.raises(RuntimeError):p.require_kaggle('/tmp/elsewhere')


@pytest.mark.parametrize('function,args',[
    (e.preflight,(None,None,{},'cpu')),(e.smoke,(None,None,{},None)),(e.lightgbm,(None,None,{},None)),
    (e.tcn,(None,None,{},None,'cpu')),(e.consolidate,(None,None,{})),(ev.evaluate,(None,None,{})),(ev.package,(None,None,{})),
    (ev.render,(None,None,{},None,None)),(e.fixtures,(None,None,{}))])
def test_every_scientific_entry_guarded(monkeypatch,function,args):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError):function(*args)


def test_scaler_unique_states_not_windows_and_no_future():
    origins=np.array([3,4]);ix=e.unique_history_indices(origins,4)
    assert ix.tolist()==[0,1,2,3,4]
    states=np.arange(10*7*18,dtype=float).reshape(10,7,6,3)
    a=e.scaler_values(states,ix);states[5:]=1e30
    assert a==e.scaler_values(states,ix)
    np.testing.assert_allclose(a['mean'],states[:5].mean(axis=(0,2,3)))


def test_scaler_missing_fails_and_constant_channel_scale1():
    states=np.ones((5,7,6,3));assert e.scaler_values(states,np.arange(5))['scale']==[1.]*7
    states[0,0,0,0]=np.nan
    with pytest.raises(ValueError):e.scaler_values(states,np.arange(5))


def test_lag_features_unchanged_by_future_outcomes():
    states=np.arange(120*7*18,dtype=float).reshape(120,7,18);hours=np.arange(120)*6
    x=e.lag_features(states,hours,[30],[60],[3],4)
    states[31:]=-1e20
    assert np.array_equal(x,e.lag_features(states,hours,[30],[60],[3],4))
    assert x[0,0]==states[30,0,3] and x[0,7]==states[29,0,3]
    assert x.shape[1]==len(e.feature_names(4))


def test_lag_features_gap_and_invalid_lead_fail():
    states=np.ones((80,7,18));hours=np.arange(80)*6;hours[29]-=1
    with pytest.raises(ValueError):e.lag_features(states,hours,[30],[1],[0],4)
    with pytest.raises(ValueError):e.lag_features(states,np.arange(80)*6,[30],[61],[0],4)


def test_target_labels_separate_from_inputs():
    d=e.FoldData.__new__(e.FoldData);d.states=np.arange(120*7*18,dtype=float).reshape(120,7,6,3)
    d.qc=np.zeros_like(d.states,dtype=np.uint8);d.hours=np.arange(120)*6
    x=d.x([30],28);d.states[31:]=999999
    assert np.array_equal(x,d.x([30],28)) and np.all(d.y([30])==999999)


def test_receipts_reject_future_label_or_scaler():
    r=dict(status='COMPLETE',role='refit',train_max_label_hour=100,selection_max_label_hour=100)
    e.receipt_checks(r,[100,106],dict(max_state_hour=90))
    with pytest.raises(ValueError):e.receipt_checks(dict(r,train_max_label_hour=101),[100],dict(max_state_hour=90))
    with pytest.raises(ValueError):e.receipt_checks(r,[100],dict(max_state_hour=101))
    with pytest.raises(ValueError):e.receipt_checks(dict(r,role='inner'),[100],dict(max_state_hour=90))


def test_sample_cases_reproducible_unique_and_role_contained():
    origins=np.arange(30,40);a=e.cases(origins,400,7);b=e.cases(origins,400,7)
    assert a.equals(b) and not a.case_id.duplicated().any() and a.origin_index.isin(origins).all()
    assert a.lead_step.between(1,60).all() and a.grid.between(0,17).all()


def test_explicit_parquet_prediction_identity_and_accum_intervals():
    sc={v:dict(checkpoint_hash='a'*64,scaler_hash='b'*64,train_max_label_hour=100) for v in p.CHANNELS}
    data=SimpleNamespace(hours=np.arange(120)*6,y=lambda ids:np.full((len(ids),60,7,6,3),2.))
    values=np.ones((1,60,7,18),np.float32);meta=dict(source_cohort_hash=p.fingerprint([180]),receipt=dict(heads=sc))
    frame=e.prediction_frame(data,'OOF_2020','B2_OOF',[30],values,meta,'run01')
    assert len(frame)==7560 and not frame.duplicated(['replica_model_version','origin','valid_time','target','latitude','longitude']).any()
    delta=(frame.interval_end-frame.interval_start).dt.total_seconds()/3600
    assert (delta[frame.target.isin(['tp','ssr','str'])]==6).all()
    assert (delta[~frame.target.isin(['tp','ssr','str'])]==0).all()
    assert frame.valid_mask.all() and (frame.reference==2).all() and (frame.forecast==1).all()


def test_metrics_sign_empty_and_missing_not_zero():
    m=ev.continuous([1,4],[2,2]);assert m['Bias']==.5 and m['MAE']==1.5
    assert ev.continuous([],[])['MAE'] is None
    rain=ev.rain_scores([0,0],[10,0],10)
    assert rain['FAR'] is None and rain['CSI']==0 and rain['POD']==0
    with pytest.raises(ValueError):ev.continuous([np.nan],[0])


def test_residual_target_opposite_forecast_bias():
    y=np.array([1,2]);f=np.array([3,4]);assert np.mean(y-f)==-ev.continuous(f,y)['Bias']


def test_block_bootstrap_uses_calendar_and_is_deterministic():
    hours=np.arange(365)*24;d=np.ones(365)*2
    a,b,reps=ev.block_bootstrap(hours,d,30,50,7)
    assert a==b==2 and len(reps)==50
    assert np.array_equal(reps,ev.block_bootstrap(hours,d,30,50,7)[2])
    assert ev.block_bootstrap(hours[:10],d[:10],30,50,7)[:2]==(None,None)


@pytest.mark.parametrize('name',['../x','/absolute','C:/bad','x\\bad','x/../bad','CON.txt'])
def test_archive_traversal_and_windows_names(name,tmp_path):
    z=tmp_path/'bad.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr(name,'bad')
    if '\\' in name:
        # Windows ZipInfo normalizes backslashes when writing. Forge only the
        # synthetic filename bytes to exercise a genuinely malicious ZIP entry.
        z.write_bytes(z.read_bytes().replace(name.replace('\\','/').encode(),name.encode()))
    with pytest.raises(ValueError):p.b.extract_safe(z,tmp_path/'out')


def test_zip_symlink_and_case_collision(tmp_path):
    z=tmp_path/'link.zip';info=zipfile.ZipInfo('link');info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16
    with zipfile.ZipFile(z,'w') as f:f.writestr(info,'target')
    with pytest.raises(ValueError):p.b.extract_safe(z,tmp_path/'out')
    z=tmp_path/'case.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('A','x');f.writestr('a','y')
    with pytest.raises(ValueError):p.b.extract_safe(z,tmp_path/'out2')


def test_mismatched_sidecar_rejected_before_import(tmp_path):
    z=tmp_path/'data.zip';z.write_bytes(b'not a zip');side=tmp_path/'side.json'
    side.write_text(json.dumps(dict(sha256='0'*64,bytes=z.stat().st_size)))
    with pytest.raises(ValueError):p.import_result(tmp_path,z,side,True)


def test_checkpoint_run_mismatch_rejected_before_extraction(tmp_path):
    root=tmp_path/'root';root.mkdir();(root/'dataset_upload_manifest.json').write_text('{}')
    z=tmp_path/'cp.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('checkpoint_manifest.json',json.dumps(dict(kind='PHASE5A1_CHECKPOINT_NOT_COMPLETE',run_id='other',input_manifest_sha256=p.b.sha(root/'dataset_upload_manifest.json'))))
    with pytest.raises(ValueError):p.restore(z,tmp_path/'expected',root)
    assert not (tmp_path/'expected').exists()


def test_tcn_family_causality_safe_weights_and_units(tmp_path):
    # Forward-only, tiny synthetic model fixture; no optimizer or fitting.
    torch=pytest.importorskip('torch')
    from training.weather_ai_phase3.model import ForecastTCN,contexts,save_weights,load_weights
    arch=dict(L=8,width=4,dilations=[1],kernel_size=3,dropout=0.,decoder_width=8)
    torch.manual_seed(7);m=ForecastTCN(arch,np.ones(7),np.ones(7));m.eval()
    x=torch.ones(1,8,7,6,3);past,future=contexts(np.array([600]),8)
    with torch.inference_mode():a=m(x,torch.from_numpy(past),torch.from_numpy(future))
    assert a.shape==(1,60,7,6,3) and (a[:,:,[4,5]]>=0).all()
    path=tmp_path/'m.npz';save_weights(m,path);other=ForecastTCN(arch,np.ones(7),np.ones(7));load_weights(other,path,p.b.sha(path));other.eval()
    with torch.inference_mode():b=other(x,torch.from_numpy(past),torch.from_numpy(future))
    assert torch.equal(a,b)
    # No physical clamp of signed STR or new dewpoint projection introduced.

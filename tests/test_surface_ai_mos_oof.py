"""Bounded synthetic-only tests; no weather fitting/evaluation or provider I/O."""
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from training.weather_ai_surface import ai_mos_oof as o
from pipelines.weather.surface_forecast import ForecastCube, Provenance, SHAPE
from pipelines.weather.surface_probability import Calibration
from pipelines.weather import surface_ai_mos as bridge


def cube():
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    a=np.ones(SHAPE);a[:,0]=290;a[:,1]=280;a[:,6]=-1
    return ForecastCube.create(run_id='fixture',issue_time=now,produced_at=now,available_at=None,mode='retrospective',
        values=a,provenance=Provenance(source='fixture',source_version='fixture',model_version='Surface_v3/L8_neighbor',
            input_hashes={'fixture':'a'*64},initial_state_source='ERA5_final',independent_ai=True))


def binding():
    return dict(base_model_version='Surface_v3/L8_neighbor',parameters_sha256='b'*64,OOF_cohort_sha256='c'*64,
        selection_lock_sha256='d'*64,residual_sign='reference-forecast',fit_kind='accepted_chronological_OOF')


def test_guard_is_local_even_when_test_executed_on_kaggle(tmp_path):
    with pytest.raises(RuntimeError):o.worker(tmp_path,'fixture','fit')


@pytest.mark.parametrize('gap',[0,6,360])
def test_label_overlap_rejected(gap):
    with pytest.raises(ValueError):o.check_boundary([0,6],[6+gap,12+gap])


def test_366_hour_origin_gap_passes():o.check_boundary([0,6],[372,378])


def test_window_gap_and_mask():
    hours=np.arange(0,100*6,6,dtype=np.int64);qc=np.zeros((100,7,6,3),dtype=np.uint8)
    o.check_windows(hours,qc,[30,31])
    changed=hours.copy();changed[39]+=1
    with pytest.raises(ValueError,match='gap'):o.check_windows(changed,qc,[30])
    qc[29,0,0,0]=1
    with pytest.raises(ValueError,match='QC'):o.check_windows(hours,qc,[30])
    with pytest.raises(ValueError,match='duplicate'):o.check_windows(hours,qc,[30,30])


def test_prefix_scaler_excludes_future_and_dedupes_history():
    a=np.random.default_rng(3).normal(size=(100,7,6,3))
    first,ix=o.scaler(a,[30,31]);assert np.array_equal(ix,np.arange(3,32))
    a[32:]=1e8;second,jx=o.scaler(a,[30,31]);assert first==second
    assert np.array_equal(ix,jx)
    with pytest.raises(ValueError):o.scaler(a,[10])


def test_probability_roles_purge_actual_label_tail():
    h=[]
    for year in o.YEARS:
        h.extend((pd.date_range(f'{year}-01-16',f'{year}-12-31 18:00',freq='6h',tz='UTC').asi8//3_600_000_000_000).tolist())
    h=np.asarray(h,dtype=np.int64);roles=o.downstream_roles(h)
    july=pd.Timestamp('2022-07-01',tz='UTC').value//3_600_000_000_000
    assert roles[np.flatnonzero(h==july)[0]]=='excluded_embargo'
    assert set(roles)=={'mos_fit','mos_selection','probability_fit','probability_selection','retrospective_audit','excluded_embargo'}


def test_correction_identity_and_residual_sign():
    original=cube();before=original.sha256()
    corrected=bridge.corrected_forecast(original,np.zeros(SHAPE),binding=binding(),model_version='L8_AI_MOS/identity')
    assert np.array_equal(original.values,corrected.values) and original.sha256()==before
    delta=np.zeros(SHAPE);delta[:,0]=1
    corrected=bridge.corrected_forecast(original,delta,binding=binding(),model_version='L8_AI_MOS/fixture')
    assert np.array_equal(corrected.values[:,0],original.values[:,0]+1)
    assert not original.values.flags.writeable and corrected.provenance.independent_ai


@pytest.mark.parametrize('field,value',[
    ('base_model_version','TCN_old'),('fit_kind','in_sample'),('residual_sign','forecast-reference'),
    ('OOF_cohort_sha256',None),('selection_lock_sha256','invalid')])
def test_wrong_or_in_sample_correction_rejected(field,value):
    b=binding();b[field]=value
    with pytest.raises(ValueError):bridge.corrected_forecast(cube(),np.zeros(SHAPE),binding=b,model_version='fixture')


def test_missing_base_cannot_be_zero_filled():
    base=cube();values=np.array(base.values);values[0,0,0,0]=np.nan
    base=ForecastCube.create(run_id=base.run_id,issue_time=base.issue_time,produced_at=base.produced_at,
        available_at=None,mode='retrospective',values=values,provenance=base.provenance)
    with pytest.raises(ValueError,match='Missing'):bridge.corrected_forecast(base,np.zeros(SHAPE),binding=binding(),model_version='fixture')


def test_complete_probability_interface_and_model_binding():
    base=bridge.corrected_forecast(cube(),np.zeros(SHAPE),binding=binding(),model_version='Surface_AI_MOS/fixture')
    q=np.repeat(base.values[...,None],3,axis=-1)
    records={f'quantile:{t}':Calibration('empirical','calibration_fit',base.provenance.model_version,'e'*64,'f'*64) for t in base.targets}
    records.update({name:Calibration('identity','calibration_fit',base.provenance.model_version,'e'*64,'f'*64)
        for name in ['rain_occurrence_gt0','rain_exceedance']})
    p=np.broadcast_to([.4,.3,.2,.1],(60,6,3,4))
    result=bridge.probabilistic_forecast(base,model_version='fixture_probability',quantiles=q,
        rain_occurrence=np.full((60,6,3),.5),rain_exceedance=p,calibration=records)
    assert result.summary()['complete_all_seven_target_quantiles']
    missing=bridge.probabilistic_forecast(base,model_version='unfitted')
    assert not missing.summary()['complete_all_seven_target_quantiles']
    records['rain_exceedance']=Calibration('identity','calibration_fit','old_TCN','e'*64,'f'*64)
    with pytest.raises(ValueError,match='different'):bridge.probabilistic_forecast(base,model_version='wrong',calibration=records)


def test_available_at_not_valid_time():
    h=np.arange(0,48,6,dtype=np.int64);qc=np.zeros((8,7,6,3),dtype=np.uint8)
    assert bridge.require_operational_history(h,h+1,43,qc)['operational_approval'] is False
    with pytest.raises(ValueError):bridge.require_operational_history(h,None,43,qc)
    with pytest.raises(ValueError):bridge.require_operational_history(h,h+2,43,qc)
    qc[-1]=1
    with pytest.raises(ValueError):bridge.require_operational_history(h,h+1,43,qc)


def test_notebook_supports_zip_and_extracted_and_compiles(tmp_path):
    p=tmp_path/'notebook.ipynb';o.notebook(p,'a'*64,'fixture.zip')
    nb=json.loads(p.read_text());assert len(nb['cells'])==8
    for c in nb['cells']:
        if c['cell_type']=='code':compile(''.join(c['source']),'<notebook>','exec')
    text=p.read_text();assert 'input_manifest.json' in text and 'INPUT.is_dir()' in text
    assert "worker('fit')" in text and 'MAX_NEW_EPOCHS' in text and "worker('package')" in text


def test_tiny_prefix_refit_commit_resume(tmp_path,monkeypatch):
    """One optimizer step on random fixtures; never project weather tensors."""
    import torch
    from training.weather_ai_surface.model import candidates
    torch.set_num_threads(1)
    class Tiny:
        root=tmp_path
        states=np.random.default_rng(9).normal(size=(105,7,6,3)).astype('float32')
        hours=np.arange(105,dtype=np.int64)*6
        qc=np.zeros((105,7,6,3),dtype=np.uint8)
        folds={'OOF_2020':{'outer_refit':np.array([30,31,32,33])}}
        batch=o.Data.batch
    data=Tiny();data.states[:,0:2]+=280;data.states[:,4:6]=np.abs(data.states[:,4:6])
    cfg=dict(architecture=next(a for a in candidates() if a['trial_id']=='L8_neighbor'),learning_rate=.001,
        weight_decay=.0001,max_epochs=2,patience=1,minimum_improvement=1e-5,batch_origins=2)
    monkeypatch.setattr(o,'require_kaggle',lambda root:None)
    budget=dict(left=1,deadline=__import__('time').time()+600)
    with pytest.raises(o.Pause):o.train_fit(data,tmp_path,cfg,'OOF_2020','outer_refit',1,torch.device('cpu'),budget,fixed_epochs=2)
    budget['left']=1
    rec=o.train_fit(data,tmp_path,cfg,'OOF_2020','outer_refit',1,torch.device('cpu'),budget,fixed_epochs=2)
    assert rec['best_epoch']==2 and rec['max_label_hour']==558 and budget['left']==0
    assert o.train_fit(data,tmp_path,cfg,'OOF_2020','outer_refit',1,torch.device('cpu'),budget,fixed_epochs=2)==rec
    assert pd.read_csv(tmp_path/'fits/OOF_2020_outer_refit_s1/learning_curves.csv').tune_scaled_MAE.isna().all()


def test_preflight_without_resume_writes_package_environment(tmp_path,monkeypatch):
    """Exercise the actual no-checkpoint branch past tests into environment capture."""
    import subprocess
    import torch
    import psutil
    from types import SimpleNamespace
    class Tiny:
        hours=np.arange(100,dtype=np.int64)*6
        qc=np.zeros((100,7,6,3),dtype=np.uint8)
        folds={'fixture':{'inner_fit':np.array([30])}}
        closed=False
        def close(self):self.closed=True
    data=Tiny()
    (tmp_path/'input_manifest.json').write_text(json.dumps({'files':{}}))
    (tmp_path/'config.json').write_text(json.dumps(dict(torch_version=torch.__version__.split('+')[0],threads=1,expected_origins=[1])))
    (tmp_path/'reuse_evidence.json').write_text('{}')
    (tmp_path/'folds.parquet').write_bytes(b'synthetic placeholder; FakeData owns roles')
    monkeypatch.setattr(o,'require_kaggle',lambda root:None)
    monkeypatch.setattr(o,'Data',lambda root:data)
    monkeypatch.setattr(o,'SOURCE',[])
    monkeypatch.setattr(o.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*2**30))
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=16*2**30))
    monkeypatch.setattr(subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout='fixture subprocess; no nested test run',stderr=''))
    before=torch.are_deterministic_algorithms_enabled()
    try:o.worker(tmp_path,o.ID+'_fixture','preflight',device='cpu')
    finally:torch.use_deterministic_algorithms(before)
    out=tmp_path/'runs'/(o.ID+'_fixture')
    environment=json.loads((out/'environment.json').read_text())
    assert environment['packages']['numpy']==np.__version__
    assert (out/'preflight_pass.json').is_file() and data.closed


def test_shuffled_batch_preserves_X_Y_order_and_strict_cohort_checks(tmp_path):
    import torch
    class Tiny:
        hours=np.arange(110,dtype=np.int64)*6
        states=np.arange(110*7*6*3,dtype=np.float64).reshape(110,7,6,3)
        qc=np.zeros((110,7,6,3),dtype=np.uint8)
        batch=o.Data.batch
    d=Tiny();ids=np.array([36,30,34,31])
    x,pa,fu,y=d.batch(ids,8,torch.device('cpu'))
    assert np.array_equal(x.numpy(),d.states[ids[:,None]-np.arange(7,-1,-1)].astype('float32'))
    assert np.array_equal(y.numpy(),d.states[ids[:,None]+np.arange(1,61)].astype('float32'))
    with pytest.raises(ValueError,match='unsorted'):o.check_windows(d.hours,d.qc,ids)
    with pytest.raises(ValueError,match='duplicate'):d.batch(np.array([30,30]),8,torch.device('cpu'))
    d.qc[29]=1
    with pytest.raises(ValueError,match='QC'):d.batch(ids,8,torch.device('cpu'))


def test_fixture_worker_preflight_fit_predict_seal_package(tmp_path,monkeypatch):
    """All scientific branches on small synthetic tensors, never weather data."""
    import torch
    import psutil
    import subprocess
    from types import SimpleNamespace
    from training.weather_ai_surface.model import candidates
    from training.weather_ai_surface import experiment as surface
    axes=[]
    for year in o.YEARS:
        axes.extend(pd.date_range(f'{year-1}-11-01',f'{year}-02-10',freq='6h',tz='UTC').asi8//3_600_000_000_000)
        if year==2022:axes.extend(pd.date_range('2022-07-01','2022-08-10',freq='6h',tz='UTC').asi8//3_600_000_000_000)
    hours=np.array(sorted(axes),dtype=np.int64)
    values=np.random.default_rng(17).normal(size=(len(hours),7,6,3)).astype('float32')
    values[:,0]+=290;values[:,1]+=280;values[:,4:6]=np.abs(values[:,4:6]);values[:,6]=-np.abs(values[:,6])
    folds={}
    for year in o.YEARS:
        def idx(date):
            h=pd.Timestamp(date,tz='UTC').value//3_600_000_000_000
            i=int(np.flatnonzero(hours==h)[0]);return np.arange(i,i+3,dtype=np.int64)
        outer=idx(f'{year}-01-16')[:2]
        if year==2022:outer=np.r_[outer,idx('2022-07-16')[:2]]
        folds[f'OOF_{year}']=dict(inner_fit=idx(f'{year-1}-11-15'),inner_tune=idx(f'{year-1}-12-05'),
            outer_refit=idx(f'{year-1}-12-15'),outer_predict=outer)
    class Tiny:
        batch=o.Data.batch
        def __init__(self,root):
            self.root=root;self.hours=hours;self.states=values;self.qc=np.zeros_like(values,dtype=np.uint8);self.folds=folds;self.norm=None
        def close(self):pass
    cfg=dict(torch_version=torch.__version__.split('+')[0],threads=1,expected_origins=[2,2,4,2],
        architecture=next(a for a in candidates() if a['trial_id']=='L8_neighbor'),learning_rate=.001,
        weight_decay=.0001,max_epochs=1,patience=1,minimum_improvement=1e-5,batch_origins=2,prediction_batch_origins=2,
        seeds=list(o.SEEDS),inner_seed=o.SEEDS[0],folds=list(folds))
    for name,obj in [('input_manifest.json',{'files':{}}),('config.json',cfg),('reuse_evidence.json',{})]:
        (tmp_path/name).write_text(json.dumps(obj))
    (tmp_path/'folds.parquet').write_bytes(b'fixture placeholder')
    monkeypatch.setattr(o,'require_kaggle',lambda root:None)
    monkeypatch.setattr(surface,'require_kaggle',lambda:None)
    monkeypatch.setattr(o,'Data',Tiny);monkeypatch.setattr(o,'SOURCE',[])
    monkeypatch.setattr(o.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*2**30))
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=16*2**30))
    def export(out):o.archive_tree(out,tmp_path/'fixture_results.zip')
    monkeypatch.setattr(o,'package',export)
    run=o.ID+'_fixture';before=torch.are_deterministic_algorithms_enabled()
    try:
        # Only replace the nested pytest invocation. Restore real subprocesses
        # before plotting: Linux Matplotlib uses check_output(fc-list), which
        # delegates to run and must receive bytes rather than the test stub.
        real_run=subprocess.run
        with monkeypatch.context() as nested:
            nested.setattr(subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout='fixture subprocess',stderr=''))
            o.worker(tmp_path,run,'preflight',device='cpu')
        assert subprocess.run is real_run
        assert b'--format' in subprocess.check_output([o.sys.executable,'-c',"print('--format')"])
        # Exercise fontconfig explicitly on Windows too; no fc-list there is a
        # normal OSError handled by Matplotlib, not a str/bytes TypeError.
        import matplotlib.font_manager as fonts
        fonts._get_fontconfig_fonts.cache_clear()
        fonts._get_fontconfig_fonts()
        for stage in ['fit','predict','seal','package']:o.worker(tmp_path,run,stage,device='cpu')
    finally:torch.use_deterministic_algorithms(before)
    result=tmp_path/'runs'/run
    assert o.read(result/'completion.json')['fits']==16
    assert o.read(result/'completion.json')['origins']==10
    assert not (result/'RUN_INCOMPLETE.json').exists()
    assert (tmp_path/'fixture_results.zip').is_file()
    assert len(list(result.glob('fixtures/*.npy')))==12

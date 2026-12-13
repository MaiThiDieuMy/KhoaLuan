"""Lightweight synthetic software fixtures only; never research measurements.

No local fit, full evaluator, bootstrap or scientific rendering is invoked.
"""
import ast
import json
import os
from pathlib import Path
import sys
import zipfile

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase2b import pipeline as p
from training.weather_ai_phase2b import experiment as e, evaluation as v


def config():return p.base.read(ROOT/p.FOLDER/'config.json')


@pytest.mark.parametrize('values,expected',[
    ([.9,.7,.4,.1],[.9,.7,.4,.1]),([.1,.9,.2,.8],[.5,.5,.5,.5]),
    ([0,1,0,0],[.5,.5,0,0]),([1,1,0,0],[1,1,0,0])])
def test_exceedance_projection(values,expected):
    assert np.allclose(e.project_exceedance(np.array(values)),expected)


def test_projection_batch_and_idempotence():
    fixture=np.random.default_rng(3).random((7,3,4))
    out=e.project_exceedance(fixture)
    assert out.shape==fixture.shape and np.all(np.diff(out,axis=-1)<=1e-14)
    assert np.allclose(out,e.project_exceedance(out))
    # Independent reference implementation from SciPy, no model training.
    from scipy.optimize import isotonic_regression
    for a,b in zip(fixture.reshape(-1,4),out.reshape(-1,4)):
        assert np.allclose(b,isotonic_regression(a,increasing=False).x)


@pytest.mark.parametrize('bad',[[0,1,2,3],[.1,.2,np.nan,.3],[.1,.2,.3]])
def test_probability_invalid(bad):
    with pytest.raises(ValueError):e.project_exceedance(bad)


def test_validation_roles_and_purge():
    h=pd.date_range('2024-01-16','2024-12-31 18:00',freq='6h',tz='UTC').asi8//3600000000000
    roles=e.validation_roles(h,config())
    for a,b in zip(list(roles.values()),list(roles.values())[1:]):assert h[a].max()+360<h[b].min()+6
    bad=config();bad['validation_roles']['calibration'][0]='2024-04-01'
    with pytest.raises(ValueError,match='overlap'):e.validation_roles(h,bad)


def test_calibrator_single_class_and_positive_slope():
    fallback=e.fit_calibrator(np.array([.1,.2,.3]),np.zeros(3))
    assert fallback['status']=='NOT_AVAILABLE' and fallback['slope']==1
    model=e.fit_calibrator(np.array([.1,.2,.7,.9]),np.array([0,0,1,1]))
    pred=e.calibrated(np.array([0,.1,.5,.9,1]),model)
    assert model['slope']>0 and np.all(np.diff(pred)>=0) and np.isfinite(pred).all()


def test_cutoff_only_supplied_validation_and_tie_policy():
    cutoff,rows=e.choose_cutoff(np.array([0,1]),np.array([.1,.8]),[.2,.5])
    assert cutoff==.5 and len(rows)==2 and rows[-1]['CSI']==1
    # Undefined CSI cannot silently become a perfect score.
    c,rows=e.choose_cutoff(np.zeros(3),np.zeros(3),[.2,.5])
    assert c==.5 and all(r['CSI'] is None for r in rows)


def test_targets_and_nonnegative_transforms():
    assert np.array_equal(e.target(np.array([0,.09,.1,10]),dict(kind='binary',threshold=.1)),[0,0,1,1])
    assert np.all(e.inverse_prediction(np.array([-2,0,2]),'sqrt')>=0)
    assert np.array_equal(e.inverse_prediction(np.array([-2,0,2]),'quantile'),[0,0,2])
    with pytest.raises(ValueError,match='Negative SSR'):e.target(np.array([-1.]),dict(kind='sqrt'))
    assert len(e.job_specs(config()))*len(config()['trials'])==config()['max_expected_fits']==22


def test_contingency_support_and_zero_denominators():
    r=v.event_scores(np.array([0,2,6,12]),np.array([False,True,False,True]),5)
    assert (r['hits'],r['misses'],r['false_alarms'],r['correct_negatives'])==(1,1,1,1)
    assert r['POD']==.5 and r['Precision']==.5 and r['Recall']==.5
    r=v.event_scores(np.zeros(2),np.zeros(2,dtype=bool),10)
    assert np.isnan(r['FAR']) and r['FAR_status']=='NOT_AVAILABLE'


def test_reliability_bin_endpoint_and_ece():
    rows,ece=v.reliability([0,1],[0,1],10)
    assert sum(r['N'] for r in rows)==2 and rows[-1]['N']==1 and ece==0
    assert rows[1]['status']=='NOT_AVAILABLE' and np.isnan(rows[1]['event_frequency'])
    with pytest.raises(ValueError):v.reliability([0,1],[-.1,1])


def test_ssr_negative_support_and_str_not_transformed():
    r=v.ssr_validity(np.array([0,2]),np.array([-1,1]))
    assert r['negative_count']==1 and r['negative_rate']==.5 and r['mean_negative_magnitude']==1
    r=v.ssr_validity(np.array([0,2]),np.array([0,1]))
    assert r['negative_count']==0 and np.isnan(r['mean_negative_magnitude'])
    assert r['negative_magnitude_status']=='NOT_AVAILABLE'
    assert all(j['key'].startswith(('R','S')) for j in e.job_specs(config()))


def test_local_heavy_gates(tmp_path):
    if Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'):
        pytest.skip('Guard assertion applies to local execution')
    calls=[lambda:e.train(tmp_path),lambda:v.aggregate(tmp_path,tmp_path,tmp_path),
           lambda:v.evaluate(tmp_path,tmp_path),lambda:v.render(tmp_path),lambda:v.package(tmp_path,tmp_path),
           lambda:p.worker(tmp_path,'all')]
    for call in calls:
        with pytest.raises(RuntimeError,match='Kaggle execution required'):call()
    assert not list(tmp_path.iterdir())


def test_sources_and_notebook_compile():
    for folder in (ROOT/p.FOLDER,ROOT/'training/weather_ai_phase2b'):
        for file in folder.glob('*.py'):ast.parse(file.read_text(encoding='utf-8'))
    nb=json.loads((ROOT/p.FOLDER/'weather_ai_phase2b.ipynb').read_text(encoding='utf-8'))
    assert nb['metadata']['weather_ai']['experiment_id']==p.EXPERIMENT
    for cell in nb['cells']:
        if cell['cell_type']=='code':
            code=''.join(cell['source']);ast.parse(code)
            assert cell['execution_count'] is None and not cell['outputs']
            assert 'C:\\' not in code
    source='\n'.join(''.join(c['source']) for c in nb['cells'])
    assert p.base.sha(ROOT/'kaggle/weather_ai/phase2/pipeline.py') in source
    assert 'MPLBACKEND' in (ROOT/'kaggle/weather_ai/phase2/pipeline.py').read_text()


def fixture_predictor(tmp_path,monkeypatch):
    """Fake Booster tests plumbing only, not trained weather behavior."""
    (tmp_path/'models/weights').mkdir(parents=True)
    heads={}
    for j in e.job_specs(config()):
        path=tmp_path/'models/weights'/(j['key']+'.txt');path.write_text('synthetic software fixture; never a model result')
        heads[j['key']]=dict(**j,artifact=path.relative_to(tmp_path).as_posix(),sha256=p.base.sha(path),feature_order=e.feature_names(4))
    p.base.write(tmp_path/'models/model_registry.json',dict(heads=heads,calibrators=[dict(slope=1.,intercept=0.)]*4))
    c=dict(channels=list(e.CHANNELS),units=list(e.UNITS),latitude=e.LAT.tolist(),longitude=e.LON.tolist(),
        operational_compatibility='NOT_AVAILABLE',library_versions=dict(lightgbm=e.lgb.__version__),
        adapter_sha256=p.base.sha(Path(e.__file__)),feature_source_sha256=p.base.sha(ROOT/'training/weather_ai_baseline/experiment.py'),
        input_source='ERA5_final_compatible_6h')
    p.base.write(tmp_path/'models/inference_contract.json',c)
    class FakeBooster:
        def __init__(self,model_file):self.path=Path(model_file)
        def feature_name(self):return e.feature_names(4)
        def predict(self,x,num_threads):return np.full(len(x),.2)
    monkeypatch.setattr(e.lgb,'Booster',FakeBooster)
    args=dict(channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],
        qc=np.zeros((4,7,6,3)),source=c['input_source'])
    return e.ResearchPredictor(tmp_path),args


def test_adapter_self_contained_and_contracts(tmp_path,monkeypatch):
    a,args=fixture_predictor(tmp_path,monkeypatch)
    states=np.zeros((4,7,6,3));hours=np.arange(4,dtype=np.int64)*6
    out=a.predict(states,hours,**args)
    assert out['R1_probability'].shape==(60,18,4) and out['R2'].shape==(60,18)
    assert np.all(np.diff(out['R1_probability'],axis=-1)<=0) and np.all(out['S2']>=0)
    standalone=e.ResearchPredictor(tmp_path/'models')
    assert np.array_equal(out['R2'],standalone.predict(states,hours,**args)['R2'])
    with pytest.raises(ValueError,match='Source|source'):a.predict(states,hours,**{**args,'source':'TIGGE'})
    with pytest.raises(ValueError,match='contiguous'):a.predict(states,hours+1,**args)
    with pytest.raises(ValueError,match='QC'):a.predict(states,hours,**{**args,'qc':np.ones(states.shape)})
    with pytest.raises(ValueError,match='Grid'):a.predict(states,hours,**{**args,'units':['wrong']*7})
    weight=tmp_path/'models/weights/R1_q0.txt';weight.write_text('changed')
    with pytest.raises(ValueError,match='hash'):a.predict(states,hours,**args)


def test_result_import_fails_before_execution_or_mutation(tmp_path):
    with pytest.raises((FileNotFoundError,ValueError)):p.validate_result(tmp_path)
    p.base.write(tmp_path/'experiment_manifest.json',dict(status='INCOMPLETE',experiment_id=p.EXPERIMENT))
    with pytest.raises(ValueError,match='Incomplete'):p.validate_result(tmp_path)


def test_config_no_class_reweighting_or_test_selection():
    c=config()
    assert c['class_weight'] is None and not c['oversampling'] and c['history']==4
    assert c['rain_thresholds']==[.1,1,5,10] and c['purge_hours']==360
    assert 'already viewed' in c['test_policy'] and 'no global winner' in c['selection_policy']


def test_existing_upload_cannot_be_overwritten(tmp_path):
    with pytest.raises(FileExistsError,match='new upload version'):p.prepare(tmp_path)


def test_incomplete_archive_cannot_be_imported(tmp_path):
    archive=tmp_path/'incomplete.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('experiment_manifest.json',json.dumps(dict(status='INCOMPLETE',experiment_id=p.EXPERIMENT)))
    root=tmp_path/'workspace';root.mkdir()
    with pytest.raises(ValueError,match='Incomplete'):p.import_result(archive,root=root)
    assert not (root/'reports').exists() and not (root/'artifacts').exists()

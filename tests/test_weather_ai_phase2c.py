"""Tiny synthetic software fixtures, not research data or forecast metrics.

No local weather training, full evaluation, bootstrap or scientific rendering.
"""
import ast
import os
from pathlib import Path
import sys
import json

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase2c import pipeline as p
from training.weather_ai_phase2c import experiment as e,evaluation as v


def config():return p.base.read(ROOT/p.FOLDER/'config.json')


def bank_fixture():
    c={k:dict(type='identity',status='NOT_AVAILABLE',reason='synthetic fixture') for k in
       [prefix+str(i) for prefix in ['sig_','iso_','project_sig_'] for i in range(4)]}
    c.update({f'h{g}_{i}':dict(type='reference',reference='sig_'+str(i),status='NOT_AVAILABLE') for g in range(4) for i in range(4)})
    policies={}
    for name in ['P0','P1_replay','P0_reselected']+[f'{a}_{s}' for a in ('P1','P3') for s in ('frozen','selected')]+[f'P2_{s}_{i}' for s in ('frozen','selected') for i in range(4)]:
        policies[name]=dict(probability_variant='C_selected' if 'selected' in name and name!='P0_reselected' else 'C1_frozen',
            cutoffs=[.5]*4,rule='nested_or' if name.startswith('P3') else 'threshold',nested=name!='P1_replay' and not name.startswith('P1_'))
    return dict(experiment_id=p.EXPERIMENT,thresholds=[.1,1,5,10],selected_variant='C8_project_raw',coherent_variants=e.COHERENT,
        calibrators=c,policies=policies)


def test_roles_have_disjoint_labels_and_purges():
    h=pd.date_range('2024-01-16','2024-12-31 18:00',freq='6h',tz='UTC').asi8//3600000000000
    r=e.roles(h,config())
    assert list(map(len,r.values()))==[304,308,308]
    for a,b in zip(list(r.values()),list(r.values())[1:]):assert h[a].max()+360<h[b].min()+6
    bad=config();bad['validation_roles']['policy_selection'][0]='2024-10-01'
    with pytest.raises(ValueError,match='overlap'):e.roles(h,bad)


def test_isotonic_ties_weights_endpoints_and_support():
    r=e.fit_calibration([.1,.1,.6,.9],[0,1,1,1],'isotonic',1,1)
    assert r['x']==[.1,.6,.9] and np.allclose(r['y'],[.5,1,1])
    assert np.allclose(e.transform([0,.1,1],r),[.5,.5,1])
    insufficient=e.fit_calibration([.1,.8],[0,1],'isotonic',100,100)
    assert insufficient['type']=='identity' and insufficient['status']=='NOT_AVAILABLE'
    assert np.array_equal(e.transform([.1,.8],insufficient),[.1,.8])
    with pytest.raises(ValueError):e.fit_calibration([np.nan],[1],'isotonic',1,1)


def test_sigmoid_calibration_tiny_fixture_only():
    r=e.fit_calibration([.1,.2,.7,.9],[0,0,1,1],'sigmoid',1,1)
    out=e.transform([0,.2,.7,1],r)
    assert r['type']=='sigmoid' and np.all(np.diff(out)>=0) and np.isfinite(out).all()


def test_probability_projection_and_decision_policy_are_distinct():
    probability=np.array([.5,.2,.1,.08])
    independent=dict(cutoffs=[.6,.3,.2,.05],rule='threshold')
    assert np.array_equal(e.decide(probability,independent),[False,False,False,True])
    nested={**independent,'rule':'nested_or'}
    assert e.decide(probability,nested).all()
    assert not e.decide(probability,dict(cutoffs=[.6]*4,rule='threshold')).any()
    batch=np.random.default_rng(2).random((5,4))
    assert np.all(np.diff(e.decide(batch,nested).astype(int),axis=-1)<=0)


@pytest.mark.parametrize('cost,expected',[(1,.5),(5,1/6),(10,1/11),(20,1/21)])
def test_cost_scenarios_not_expert_parameters(cost,expected):assert e.cost_cutoff(1,cost)==expected


@pytest.mark.parametrize('bad',[(0,1),(1,-2),(float('nan'),1)])
def test_invalid_costs(bad):
    with pytest.raises(ValueError):e.cost_cutoff(*bad)


def test_all_probability_variants_support_shape_and_coherence():
    bank=bank_fixture();assert e.validate_bank(bank)
    raw=np.random.default_rng(5).random((1,60,18,4));old=np.sort(raw,axis=-1)[...,::-1]
    for name in e.VARIANTS+['C_selected']:
        a=e.apply_variant(raw,old,name,bank)
        assert a.shape==raw.shape and np.isfinite(a).all() and np.all((a>=0)&(a<=1))
        if name in e.COHERENT+['C_selected']:assert np.all(np.diff(a,axis=-1)<=1e-12)
    with pytest.raises(ValueError):e.apply_variant(raw[...,:3],old[...,:3],'C0_raw',bank)
    malformed=bank_fixture();malformed['calibrators']['iso_0']=dict(type='isotonic',x=[.2,.1],y=[0,1])
    with pytest.raises(ValueError,match='knots'):e.validate_bank(malformed)


def test_bank_refuses_missing_or_invalid_policy():
    b=bank_fixture();b['policies'].pop('P0')
    with pytest.raises(ValueError,match='coverage'):e.validate_bank(b)
    b=bank_fixture();b['policies']['P0']['cutoffs']=[.8,.5,.3,.2]
    with pytest.raises(ValueError,match='nested'):e.validate_bank(b)


def test_auc_ap_hand_computed_and_tie_invariance():
    scores,curve=v.ranking([0,0,1,1],[.1,.4,.35,.8])
    assert scores['ROC_AUC']==pytest.approx(.75)
    assert scores['PR_AUC_AP']==pytest.approx(5/6)
    for y in ([0,1,0,1],[1,1,0,0]):
        s,_=v.ranking(y,[.5]*4)
        assert s['ROC_AUC']==pytest.approx(.5) and s['PR_AUC_AP']==pytest.approx(.5)
    assert curve[0]['recall']==0 and curve[-1]['recall']==1


def test_single_class_metrics_are_unavailable_not_zero():
    s,curve=v.ranking([0,0],[.2,.8])
    assert s['status']=='NOT_AVAILABLE' and np.isnan(s['ROC_AUC']) and np.isnan(s['PR_AUC_AP']) and not curve
    with pytest.raises(ValueError):v.ranking([0,1],[.2,np.nan])
    with pytest.raises(ValueError):v.ranking([0,np.nan],[.2,.5])


def test_conditional_probability_distribution_counts():
    rows=v.histogram([0,1,1],[0,.5,1],bins=2)
    assert sum(r['count'] for r in rows if r['reference_class']=='positive')==2
    assert sum(r['count'] for r in rows if r['reference_class']=='negative')==1
    empty=v.histogram([0,0],[.1,.2],bins=2)
    assert all(r['status']=='NOT_AVAILABLE' for r in empty if r['reference_class']=='positive')


def test_local_heavy_stages_fail_before_creating_outputs(tmp_path):
    if Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'):pytest.skip('Local-only guard')
    for call in [lambda:e.fit(tmp_path),lambda:v.aggregate(tmp_path,tmp_path,tmp_path),lambda:v.evaluate(tmp_path,tmp_path),
                 lambda:v.render(tmp_path),lambda:v.rerender_phase2b(tmp_path,tmp_path),lambda:v.package(tmp_path,tmp_path),
                 lambda:v.ranking_intervals([],[],[],[],30,1,1),lambda:p.worker(tmp_path,'all')]:
        with pytest.raises(RuntimeError,match='Kaggle execution required'):call()
    assert not list(tmp_path.iterdir())


def test_notebook_sources_and_roadmap():
    for folder in (ROOT/p.FOLDER,ROOT/'training/weather_ai_phase2c'):
        for file in folder.glob('*.py'):ast.parse(file.read_text(encoding='utf-8'))
    nb=p.base.read(ROOT/p.FOLDER/'weather_ai_phase2c.ipynb')
    assert nb['metadata']['weather_ai']['experiment_id']==p.EXPERIMENT
    source=''
    for c in nb['cells']:
        source+=''.join(c['source'])
        if c['cell_type']=='code':
            s=''.join(c['source']);ast.parse(s);assert 'C:\\' not in s
            assert c['execution_count'] is None and not c['outputs']
    for marker in ['0','1','2','2B','2C','3','4','5','6','7','8']:assert '| '+marker+' |' in source
    assert p.base.sha(ROOT/'kaggle/weather_ai/phase2/pipeline.py') in source
    assert 'MAX_NEW_FITS' in source and 'CHECKPOINT_PATH' in source


def test_importer_rejects_wrong_zip_checksum_before_side_effects(tmp_path):
    archive=tmp_path/'fixture.zip';archive.write_bytes(b'fixture')
    checksum=tmp_path/'checksum.json';p.base.write(checksum,dict(bytes=7,sha256='0'*64))
    with pytest.raises(ValueError,match='checksum'):p.import_result(archive,checksum,root=tmp_path)
    assert not (tmp_path/'.runtime').exists() and not (tmp_path/'reports').exists()
    with pytest.raises(FileExistsError):p.prepare(tmp_path)


def test_adapter_saved_policy_replay_and_source_pin(tmp_path):
    b=bank_fixture();(tmp_path/'models').mkdir()
    p.base.write(tmp_path/'models/policy_calibration_registry.json',b)
    p.base.write(tmp_path/'models/inference_contract.json',dict(operational_compatibility='NOT_AVAILABLE',adapter_sha256=p.base.sha(Path(e.__file__))))
    a=e.ResearchPolicyPredictor(tmp_path)
    raw=np.full((60,18,4),.2);frozen=np.full((60,18,4),.2)
    out=a.replay(raw,frozen)
    assert out['C_selected'].shape==raw.shape and set(out)==set(b['policies'])|{'C_selected'}
    assert all(v.dtype==bool for k,v in out.items() if k!='C_selected')
    assert np.array_equal(e.ResearchPolicyPredictor(tmp_path/'models').replay(raw,frozen)['P0'],out['P0'])
    with pytest.raises(ValueError):a.replay(raw*10,frozen)


def test_frozen_weight_adapter_uses_pinned_features_and_rejects_bad_history(tmp_path,monkeypatch):
    import lightgbm as lgb
    b=bank_fixture();(tmp_path/'models/weights').mkdir(parents=True)
    p.base.write(tmp_path/'models/policy_calibration_registry.json',b)
    heads={}
    for i in range(4):
        weight=tmp_path/f'models/weights/{i}.txt';weight.write_text('software fixture, not a real model')
        heads[str(i)]=dict(path=f'weights/{i}.txt',sha256=p.base.sha(weight),feature_order=e.feature_names(4))
    c=dict(operational_compatibility='NOT_AVAILABLE',adapter_sha256=p.base.sha(Path(e.__file__)),
        channels=list(e.CHANNELS),units=list(e.UNITS),latitude=e.LAT.tolist(),longitude=e.LON.tolist(),
        feature_source_sha256=p.base.sha(ROOT/'training/weather_ai_baseline/experiment.py'),library_versions=dict(lightgbm=lgb.__version__),classifier_heads=heads)
    p.base.write(tmp_path/'models/inference_contract.json',c)
    class FakeBooster:
        def __init__(self,model_file):pass
        def feature_name(self):return e.feature_names(4)
        def predict(self,x,num_threads):return np.full(len(x),.25)
    monkeypatch.setattr(lgb,'Booster',FakeBooster)
    a=e.ResearchPolicyPredictor(tmp_path);s=np.zeros((4,7,6,3));h=np.arange(4,dtype=np.int64)*6
    args=dict(channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],qc=np.zeros(s.shape),source='ERA5_final_compatible_6h')
    out=a.raw_from_history(s,h,**args)
    assert out.shape==(60,18,4) and np.all(out==.25)
    with pytest.raises(ValueError,match='time'):a.raw_from_history(s,h+1,**args)
    with pytest.raises(ValueError,match='QC'):a.raw_from_history(s,h,**{**args,'qc':np.ones(s.shape)})
    with pytest.raises(ValueError,match='source'):a.raw_from_history(s,h,**{**args,'source':'TIGGE'})
    (tmp_path/'models/weights/0.txt').write_text('tampered')
    with pytest.raises(ValueError,match='hash'):a.raw_from_history(s,h,**args)


def test_declared_scope_and_budget():
    c=config()
    assert c['purge_hours']==360 and c['rain_thresholds']==[.1,1,5,10]
    assert c['minimum_positive_events']==100 and c['minimum_negative_events']==100
    assert c['ranking_bootstrap_replicates']==200 and c['bootstrap_replicates']==1000
    assert 'already-viewed' in c['test_policy']


@pytest.mark.parametrize('mutation', ['calibrator','cutoffs','weight','feature','history','probability'])
def test_exported_frozen_artifacts_must_match_accepted_bytes(tmp_path,mutation):
    import shutil
    root=tmp_path/'root';out=tmp_path/'candidate';source=root/p.P2B
    (source/'models').mkdir(parents=True);(source/'predictions').mkdir()
    (out/'models').mkdir(parents=True)
    feature=root/'training/weather_ai_baseline/experiment.py';feature.parent.mkdir(parents=True);feature.write_text('synthetic software fixture')
    p.base.write(source/'selection_lock.json',dict(calibration=[dict(slope=1,intercept=0)]*4,decision_cutoffs=[.5]*4))
    bank=dict(frozen_calibrators=[dict(slope=1,intercept=0)]*4,policies=dict(P0=dict(cutoffs=[.5]*4)))
    heads={};contract=dict(classifier_heads={},feature_source_sha256=p.base.sha(feature))
    for i in range(4):
        f=source/f'models/q{i}.txt';f.write_text('not a real model')
        shutil.copy2(f,out/f'models/q{i}.txt')
        heads['R1_q'+str(i)]=dict(artifact=f'models/q{i}.txt',feature_order=['fixture'])
        contract['classifier_heads'][str(i)]=dict(path=f'q{i}.txt',sha256=p.base.sha(f),feature_order=['fixture'])
    p.base.write(source/'models/model_registry.json',dict(heads=heads))
    (source/'models/smoke_input.npz').write_bytes(b'synthetic history fixture')
    shutil.copy2(source/'models/smoke_input.npz',out/'models/smoke_history.npz')
    raw=np.full((1,60,18,4),.2,dtype=np.float32)
    for name in ('R1_raw_probability','R1_probability'):np.save(source/f'predictions/{name}__validation.npy',raw,allow_pickle=False)
    np.savez(out/'models/smoke_input.npz',raw_probability=raw[0],frozen_probability=raw[0])
    p.validate_frozen_contract(root,out,bank,contract)
    if mutation=='calibrator':bank['frozen_calibrators']=[]
    elif mutation=='cutoffs':bank['policies']['P0']['cutoffs']=[.1]*4
    elif mutation=='weight':(out/'models/q0.txt').write_text('changed')
    elif mutation=='feature':contract['feature_source_sha256']='0'*64
    elif mutation=='history':(out/'models/smoke_history.npz').write_bytes(b'changed')
    else:np.savez(out/'models/smoke_input.npz',raw_probability=raw[0]+.1,frozen_probability=raw[0])
    with pytest.raises(ValueError,match='[Ff]rozen'):p.validate_frozen_contract(root,out,bank,contract)

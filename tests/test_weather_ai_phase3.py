"""Tiny synthetic software fixtures only, never local weather-data experiments."""
import ast
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest
import torch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase3 import pipeline as p
from training.weather_ai_phase3 import model as m,experiment as e,evaluation as v

torch.set_num_threads(1)


def architecture(l=4):return dict(L=l,width=8,dilations=[1,2],kernel_size=3,dropout=0.,decoder_width=8)
def model(l=4):return m.ForecastTCN(architecture(l),[299,295,0,0,1,4e6,-1e6],[3,2,2,3,4,4e6,4e5])


@pytest.mark.parametrize('dilation',[1,2,4])
def test_left_padding_has_no_future_dependence(dilation):
    torch.manual_seed(7);conv=m.CausalConv(2,3,3,dilation=dilation);x=torch.randn(1,2,20);changed=x.clone();changed[:,:,10:]+=100
    assert conv(x).shape==(1,3,20)
    assert torch.equal(conv(x)[:,:,:10],conv(changed)[:,:,:10])
    norm=m.TimewiseLayerNorm(3);assert torch.equal(norm(conv(x))[:,:,:10],norm(conv(changed))[:,:,:10])


def test_residual_receptive_field_and_causal_prefix():
    torch.manual_seed(1);net=m.ResidualBlock(2,8,3,2,0.).eval();x=torch.randn(1,2,20);y=x.clone();y[:,:,12:]+=20
    assert net(x).shape==(1,8,20) and torch.equal(net(x)[:,:,:12],net(y)[:,:,:12])
    assert m.receptive_field(3,[1,2,4])==29 and m.receptive_field(3,[1,2])==13
    conv=m.CausalConv(1,1,3,dilation=2,bias=False);torch.nn.init.ones_(conv.weight)
    xx=torch.ones(1,1,10,requires_grad=True);conv(xx)[0,0,-1].backward()
    assert np.array_equal(np.flatnonzero(xx.grad.numpy().ravel()),[5,7,9])


@pytest.mark.parametrize('history',[4,8,28])
def test_physical_shapes_nonnegative_outputs_and_grid_independence(history):
    torch.manual_seed(9);net=model(history).eval();pa,fu=m.contexts(np.array([473712,473718]),history)
    x=torch.randn(2,history,7,6,3);xx=x.clone();xx[:,:,:,0,0]+=50
    with torch.inference_mode():
        a=net(x,torch.from_numpy(pa),torch.from_numpy(fu));b=net(xx,torch.from_numpy(pa),torch.from_numpy(fu))
    assert a.shape==(2,60,7,6,3) and torch.isfinite(a).all() and torch.all(a[:,:,[4,5]]>=0)
    assert torch.equal(a[:,:,:,:,1:],b[:,:,:,:,1:])
    assert not any(isinstance(layer,torch.nn.BatchNorm1d) for layer in net.modules())


def test_loss_units_weights_gradient_and_strategy():
    y=torch.zeros((1,60,7,6,3));pred=torch.ones_like(y,requires_grad=True);scale=torch.ones(7)
    a=m.loss_value(pred,y,scale,'scaled_mse',[1]*7);assert a.item()==1
    b=m.loss_value(pred,y,scale,'scaled_huber',[1]*7);assert b.item()==.5
    a.backward();assert torch.isfinite(pred.grad).all()
    pred=pred.detach().clone();pred[:,:,4]*=2
    assert m.loss_value(pred,y,scale,'scaled_mse_rain2',[1]*7)>m.loss_value(pred,y,scale,'scaled_mse',[1]*7)
    with pytest.raises(ValueError):m.loss_value(pred,y,scale,'undefined',[1]*7)


def test_calendar_context_is_deterministic_and_future_values_absent():
    hours=np.array([473712,473718]);a,b=m.contexts(hours,4)
    assert a.shape==(2,4,4) and b.shape==(2,60,18,8)
    assert np.array_equal(a[:,0],m.calendar(hours-18)) and np.array_equal(b[:,0,0,4:],m.calendar(hours+6))
    assert np.allclose(b[0,:,0,:2],[1,-1]) and np.allclose(b[0,:,17,:2],[-1,1])


def test_npz_weights_roundtrip_hash_schema_and_no_pickle(tmp_path):
    torch.manual_seed(3);a=model();path=tmp_path/'weights.npz';m.save_weights(a,path);b=model();m.load_weights(b,path,m.sha(path))
    assert all(torch.equal(a.state_dict()[k],b.state_dict()[k]) for k in a.state_dict())
    with pytest.raises(ValueError,match='checksum'):m.load_weights(b,path,'0'*64)
    np.savez(path,unexpected=np.ones(1))
    with pytest.raises(ValueError,match='key schema'):m.load_weights(b,path)
    np.savez(path,unexpected=np.array([object()]))
    with pytest.raises(ValueError):m.load_weights(b,path)


def test_npz_preprocessing_cannot_override_train_scaler(tmp_path):
    a=model();path=tmp_path/'weights.npz';m.save_weights(a,path)
    with np.load(path,allow_pickle=False) as f:arrays={k:f[k] for k in f.files}
    arrays['scale']=arrays['scale']*2;np.savez(path,**arrays)
    with pytest.raises(ValueError,match='preprocessing buffer'):m.load_weights(a,path)


def test_optimizer_npz_resume_matches_next_tiny_step(tmp_path):
    torch.manual_seed(4);a=torch.nn.Linear(2,1);opt=torch.optim.AdamW(a.parameters(),lr=.001,foreach=False)
    x=torch.ones(2,2)
    def step(net,optimizer):
        optimizer.zero_grad();net(x).square().mean().backward();optimizer.step()
    step(a,opt);e._optimizer_save(opt,tmp_path);b=torch.nn.Linear(2,1);b.load_state_dict(a.state_dict());other=torch.optim.AdamW(b.parameters(),lr=.001,foreach=False)
    e._optimizer_load(other,tmp_path);step(a,opt);step(b,other)
    assert all(torch.equal(aa,bb) for aa,bb in zip(a.parameters(),b.parameters()))


def test_canonical_batch_past_only_and_qc_rejects_gap(tmp_path):
    dataset=tmp_path/p.CANONICAL;dataset.mkdir(parents=True)
    states=np.zeros((100,7,6,3),dtype=np.float64);qc=np.zeros_like(states,dtype=np.uint8);times=np.arange(100,dtype=np.int64)*6
    for n,a in [('states',states),('valid_hour',times),('qc',qc)]:np.save(dataset/(n+'.npy'),a,allow_pickle=False)
    p.base.write(dataset/'normalization.json',{'L28_H60':dict(mean=[0]*7,scale=[1]*7)})
    d=e.CanonicalBatches(tmp_path);x,pa,fu,y=d.batch([30],4,torch.device('cpu'));del d
    states[31:]+=100;np.save(dataset/'states.npy',states,allow_pickle=False)
    d=e.CanonicalBatches(tmp_path);xx,_,_=d.batch([30],4,torch.device('cpu'),targets=False)
    assert torch.equal(x,xx) and y.shape==(1,60,7,6,3);del d
    qc[29]=1;np.save(dataset/'qc.npy',qc,allow_pickle=False)
    with pytest.raises(ValueError,match='history'):e.CanonicalBatches(tmp_path).batch([30],4,torch.device('cpu'))


def fixture_package(tmp_path):
    models=tmp_path/'models';models.mkdir();net=model();m.save_weights(net,models/'weights.npz')
    p.base.write(models/'model_registry.json',dict(models=dict(fixture=dict(architecture=architecture(),weights='weights.npz',sha256=m.sha(models/'weights.npz')))))
    p.base.write(models/'inference_contract.json',dict(model_version=m.VERSION,model_source_sha256=m.sha(m.__file__),operational_compatibility='NOT_AVAILABLE',mean=net.mean.tolist(),scale=net.scale.tolist()))
    return m.ResearchTCNPredictor(tmp_path,'fixture')


def test_saved_weight_predictor_contract_and_horizon(tmp_path):
    pred=fixture_package(tmp_path);x=np.zeros((4,7,6,3));h=np.arange(4,dtype=np.int64)*6
    args=dict(channels=m.CHANNELS,units=m.UNITS,latitude=m.LAT,longitude=m.LON,qc=np.zeros_like(x),source='ERA5_final_compatible_6h')
    a=pred.predict(x,h,**args);b=pred.predict(x,h,**args,horizon=4)
    assert a.shape==(60,7,6,3) and np.array_equal(a[:4],b)
    with pytest.raises(ValueError,match='chronology'):pred.predict(x,h+1,**args)
    with pytest.raises(ValueError,match='source'):pred.predict(x,h,**{**args,'source':'MOS'})
    with pytest.raises(ValueError,match='QC'):pred.predict(x,h,**{**args,'qc':np.ones_like(x)})
    with pytest.raises(ValueError,match='Horizon'):pred.predict(x,h,**args,horizon=2)


def test_seed_std_and_not_a_probability_forecast():
    rows=v.summarize_seeds(pd.DataFrame(dict(MAE=[1,2,3],RMSE=[2,3,4],Bias=[0,1,2])))
    assert rows[0]['mean']==2 and rows[0]['std']==1 and rows[0]['seed_count']==3
    assert 'not calibrated' in rows[0]['reason']


def test_tiny_synthetic_epoch_checkpoint_resume(tmp_path,monkeypatch):
    # Explicit synthetic unit test: 2 origins, 2 optimizer steps total. No repository weather data.
    monkeypatch.setattr(e,'require_kaggle',lambda:None)
    cfg=p.base.read(ROOT/p.FOLDER/'config.json');cfg.update(max_epochs=2,batch_origins=2,prediction_batch_origins=2,dropout=0.)
    class FakeData:
        normalization=dict(mean=[299,295,0,0,1,4e6,-1e6],scale=[3,2,2,3,4,4e6,4e5])
        def origins(self,split):return np.array([28,29])
        def batch(self,origins,history,device):
            count=len(origins);past,future=m.contexts(np.asarray(origins)*6,history)
            x=torch.tensor(self.normalization['mean'])[None,None,:,None,None].expand(count,history,7,6,3).clone()
            y=x[:,-1:,].expand(count,60,7,6,3).clone()
            return [x,torch.from_numpy(past),torch.from_numpy(future),y]
    trial=dict(trial_id='software_fixture',L=4,width=8,dilations=[1],loss='scaled_mse',family='unit')
    with pytest.raises(e.CheckpointPause):e.train_one(tmp_path,tmp_path,trial,7,FakeData(),cfg,torch.device('cpu'),[1])
    folder=tmp_path/'trials/software_fixture_s7';assert len(e._commits(folder))==1
    first=p.base.sha(folder/'epochs/e0001/weights.npz')
    result=e.train_one(tmp_path,tmp_path,trial,7,FakeData(),cfg,torch.device('cpu'),[None])
    assert result['status']=='COMPLETE' and result['epochs']==2 and len(e._commits(folder))==2
    assert p.base.sha(folder/'epochs/e0001/weights.npz')==first
    assert pd.read_csv(folder/'learning_curves.csv').epoch.tolist()==[1,2]


def test_local_heavy_stage_guards(tmp_path):
    import os
    if Path('/kaggle/input').is_dir() and os.environ.get('KAGGLE_KERNEL_RUN_TYPE'):pytest.skip('Local-only guard')
    calls=[lambda:e.train(tmp_path),lambda:e.predict(tmp_path),lambda:e.smoke_training(tmp_path,tmp_path,{},torch.device('cpu')),
        lambda:v.aggregate(tmp_path,tmp_path,tmp_path),lambda:v.render(tmp_path),lambda:v.evaluate(tmp_path,tmp_path,'cpu'),
        lambda:v.benchmark_runtime(tmp_path,tmp_path,'cpu'),lambda:v.package(tmp_path,tmp_path),lambda:p.worker(tmp_path,'all','cpu')]
    for call in calls:
        with pytest.raises(RuntimeError,match='Kaggle execution required'):call()
    assert not list(tmp_path.iterdir())


def test_import_hash_rejection_no_outputs_and_safe_paths(tmp_path):
    archive=tmp_path/'x.zip';archive.write_bytes(b'fixture');sidecar=tmp_path/'hash.json';p.base.write(sidecar,dict(bytes=7,sha256='0'*64))
    with pytest.raises(ValueError,match='checksum'):p.import_result(archive,sidecar,root=tmp_path)
    assert not (tmp_path/'reports').exists() and not (tmp_path/'.runtime').exists()
    for name in ['../weights.npz','C:/escape','a/../../b']:
        with pytest.raises(ValueError):p.base.safe_name(name)


def test_notebook_python_integrity_and_complete_scope():
    cfg=p.base.read(ROOT/p.FOLDER/'config.json');assert cfg['scientific_fits']==12 and len(cfg['trials'])==10 and len(cfg['repetition_seeds'])==3
    assert set(cfg['histories'])=={4,8,28} and cfg['horizons']==[1,4,12,28,60]
    assert len(v.FIGURE_NAMES)==18
    nb=p.base.read(ROOT/p.FOLDER/'weather_ai_phase3.ipynb');source=''
    for cell in nb['cells']:
        content=''.join(cell['source']);source+=content
        if cell['cell_type']=='code':ast.parse(content);assert not cell['outputs'] and cell['execution_count'] is None and 'C:\\' not in content
    assert p.base.sha(ROOT/'kaggle/weather_ai/phase2/pipeline.py') in source
    assert 'MAX_NEW_EPOCHS' in source and 'CHECKPOINT_PATH' in source and 'Phase 8' in source
    assert "os.environ['PIP_NO_CACHE_DIR']='1'" in source
    assert 'Free disk BEFORE runtime/input setup' in source and 'Free disk AFTER runtime/input setup' in source
    for folder in (ROOT/p.FOLDER,ROOT/'training/weather_ai_phase3'):
        for file in folder.glob('*.py'):ast.parse(file.read_text(encoding='utf-8'))


@pytest.mark.parametrize('ram_gib,disk_gib,passes',[(4,10,True),(29.9,11.782,True),(3.999,20,False),(30,9.999,False)])
def test_resource_preflight_exact_measurements_and_thresholds(tmp_path,capsys,ram_gib,disk_gib,passes):
    env=dict(ram_available=int(ram_gib*1024**3));free=int(disk_gib*1024**3)
    if passes:
        result=p.resource_preflight(tmp_path,env,free)
        assert result['ram_available_bytes']==env['ram_available'] and result['disk_free_bytes']==free
        assert not list(tmp_path.iterdir())
    else:
        with pytest.raises(RuntimeError,match='AFTER install') as exc:p.resource_preflight(tmp_path,env,free)
        failure=p.base.read(tmp_path/'phase3_preflight_failed.json')
        assert failure['resources']['ram_available_bytes']==env['ram_available']
        assert failure['resources']['disk_free_bytes']==free
        assert str(tmp_path/'phase3_preflight_failed.json') in str(exc.value)
        assert len(list(tmp_path.glob('phase3_preflight_failed_*.json')))==1
    output=capsys.readouterr().out
    assert 'RAM available' in output and 'disk free' in output


def test_resource_policy_and_storage_estimate():
    cfg=p.base.read(ROOT/p.FOLDER/'config.json')
    assert cfg['resource_preflight']['minimum_free_disk_gib']==10
    estimate=p.storage_estimate(ROOT,cfg)
    assert estimate['prediction_tensor_bytes']==4040*60*7*18*4*13
    assert 5<estimate['normal_tensor_copy_zip_estimate_gib']<6
    assert estimate['actual_peak_disk_bytes'] is None and estimate['status']=='PROPOSED'


@pytest.mark.parametrize('tamper',['none','sealed_source','artifact_config','unknown_input','scientific_function'])
def test_import_uses_local_sealed_version_and_rejects_tampering(tmp_path,monkeypatch,tamper):
    names=['training/weather_ai_phase3/model.py','training/weather_ai_phase3/experiment.py',
           'training/weather_ai_phase3/evaluation.py','kaggle/weather_ai/phase3/pipeline.py']
    monkeypatch.setattr(p,'CODE',names)
    root=tmp_path/'repo';payload=root/'.runtime/weather_ai_kaggle/phase3_upload_v1_fixture/payload'
    for name in names:
        current=root/name;current.parent.mkdir(parents=True,exist_ok=True)
        content='def calculate(): return 1\ndef package(): return 2\n' if name.endswith('evaluation.py') else '# trusted fixture\n'
        current.write_text(content,encoding='utf-8')
        target=payload/name;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(content.replace('return 2','return 3'),encoding='utf-8')
    p.base.write(payload/p.FOLDER/'config.json',dict(scientific_fits=12))
    manifest=payload/'dataset_upload_manifest.json'
    p.base.write(manifest,dict(phase='3',experiment_id=p.EXPERIMENT,files=p.base.files(payload)))
    info=p.base.archive(payload,payload.parent/'weather_ai_phase3_input.zip')
    p.base.write(payload.parent/'zip_checksum.json',info)
    out=tmp_path/'result';(out/'sources').mkdir(parents=True)
    (out/'sources/input_manifest.json').write_bytes(manifest.read_bytes())
    (out/'config.json').write_bytes((payload/p.FOLDER/'config.json').read_bytes())
    p.base.write(out/'experiment_manifest.json',dict(code_sha256={name:p.base.sha(payload/name) for name in names}))
    if tamper=='sealed_source':(payload/names[0]).write_text('# modified',encoding='utf-8')
    if tamper=='artifact_config':p.base.write(out/'config.json',dict(scientific_fits=11))
    if tamper=='unknown_input':p.base.write(out/'sources/input_manifest.json',dict(unknown=True))
    if tamper=='scientific_function':(root/names[2]).write_text('def calculate(): return 999\n',encoding='utf-8')
    if tamper=='none':
        selected,provenance=p.trusted_result_sources(out,root)
        assert selected==payload and provenance['handoff_version']==1 and not provenance['downloaded_code_executed']
    else:
        with pytest.raises(ValueError):p.trusted_result_sources(out,root)


@pytest.mark.parametrize('invalid',[False,True])
def test_prediction_mmap_closed_even_when_rejected(tmp_path,invalid):
    path=tmp_path/'pred.npy';values=np.zeros((1,60,7,18),dtype=np.float32)
    if invalid:values[0,0,4,0]=-1
    np.save(path,values,allow_pickle=False)
    if invalid:
        with pytest.raises(ValueError,match='physical support'):p.validate_prediction_file(path,1)
    else:p.validate_prediction_file(path,1)
    path.rename(tmp_path/'closed.npy')

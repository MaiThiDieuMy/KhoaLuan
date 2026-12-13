"""Controlled causal features/model software fixtures; no weather-data fit."""
import numpy as np
import pytest
import torch
from training.weather_ai_surface import model as s
from training.weather_ai_phase3 import model as old

torch.set_num_threads(1)


def arch(L=4,spatial=False):
    return dict(L=L,spatial=spatial,width=8,dilations=[1,2],kernel_size=3,dropout=0.,decoder_width=8)


def test_exact_neighbor_graph_edges_no_wrap_or_own():
    a=s.adjacency()
    assert a.shape==(18,18) and np.array_equal(a,a.T) and np.all(np.diag(a)==0)
    assert set(np.flatnonzero(a[0]))=={1,3}
    assert set(np.flatnonzero(a[2]))=={1,5} and a[2,3]==0
    assert set(np.flatnonzero(a[7]))=={4,6,8,10}


def test_neighbor_numpy_exact_and_boundary_degrees():
    x=np.arange(18).reshape(6,3)
    result=s.neighbor_mean(x)
    assert result[0,0]==2 and result[0,2]==3
    assert result[2,1]==7


@pytest.mark.parametrize('L',[4,8,28])
def test_history_is_past_only_and_gaps_rejected(L):
    axis=np.arange(80,dtype=np.int64)*6;x=np.arange(80*7*18,dtype=float).reshape(80,7,6,3);q=np.zeros_like(x,dtype=np.uint8)
    a=s.history(x,axis,q,40*6,L);features,contract=s.tabular_features(a)
    x[41:]=np.nan;q[41:]=1
    b=s.history(x,axis,q,40*6,L);new,_=s.tabular_features(b)
    assert np.array_equal(features,new) and contract['latest_information_hour']==240
    assert a.values.shape==(L,7,6,3)
    with pytest.raises(ValueError,match='gap'):s.history(np.delete(x,39,0),np.delete(axis,39),np.delete(q,39,0),240,L)


def test_control_feature_order_and_inactive_slot_labels():
    x=np.arange(4*7*18,dtype=float).reshape(4,7,6,3);a=s.history(x,np.arange(4,dtype=np.int64)*6,np.zeros_like(x),18,4)
    own,co=s.tabular_features(a,spatial=False);near,cn=s.tabular_features(a,spatial=True)
    assert own.shape==near.shape==(18,84) and co['feature_names']==cn['feature_names']
    assert own[0,0]==x[-1,0,0,0] and own[0,7]==x[-2,0,0,0]
    assert np.array_equal(own[:,:56],near[:,:56]) and np.all(own[:,56:]==0)
    assert cn['future_meteorological_features'] is False


def test_non_ERA5_or_reordered_grid_rejected():
    x=np.zeros((4,7,6,3));axis=np.arange(4,dtype=np.int64)*6
    with pytest.raises(ValueError,match='source'):s.history(x,axis,x,18,4,source='TIGGE')
    with pytest.raises(ValueError,match='grid'):s.history(x,axis,x,18,4,latitude=s.LAT[::-1])


def test_matched_parameter_counts_all_histories_and_spatial_controls():
    counts=[]
    for L in [4,8,28]:
        for spatial in [False,True]:
            net=s.SurfaceTCN(arch(L,spatial),[0]*7,[1]*7)
            counts.append(sum(p.numel() for p in net.parameters()))
    assert len(set(counts))==1


@pytest.mark.parametrize('spatial',[False,True])
def test_cross_grid_effect_only_in_registered_spatial_control(spatial):
    torch.manual_seed(3);net=s.SurfaceTCN(arch(spatial=spatial),[0]*7,[1]*7).eval()
    x=torch.ones(1,4,7,6,3);changed=x.clone();changed[:,:,:,0,1]+=5
    past,future=old.contexts(np.array([18]),4)
    with torch.inference_mode():
        a=net(x,torch.from_numpy(past),torch.from_numpy(future));b=net(changed,torch.from_numpy(past),torch.from_numpy(future))
    assert a.shape==(1,60,7,6,3) and torch.isfinite(a).all()
    assert torch.all(a[:,:,[4,5]]>=0)
    if spatial:assert not torch.equal(a[:,:,:,0,0],b[:,:,:,0,0])
    else:assert torch.equal(a[:,:,:,0,0],b[:,:,:,0,0])


def test_timewise_features_never_mix_future_history_slots():
    x=np.ones((8,7,6,3));changed=x.copy();changed[4:]+=100
    assert np.array_equal(s.neighbor_mean(x)[:4],s.neighbor_mean(changed)[:4])
    assert all(c['L'] in [4,8,28] for c in s.candidates()) and len(s.candidates())==6


@pytest.mark.parametrize('stage',['preflight','train','predict'])
def test_scientific_runner_fails_closed_locally(stage,tmp_path):
    from training.weather_ai_surface import experiment as e
    with pytest.raises(RuntimeError,match='require Kaggle'):getattr(e,stage)(tmp_path/'absent',tmp_path/'outputs')
    assert not (tmp_path/'outputs').exists()


def test_new_data_batch_never_uses_future_values_as_features():
    from training.weather_ai_surface import experiment as e
    obj=object.__new__(e.Data);obj.states=np.zeros((100,7,6,3));obj.qc=np.zeros_like(obj.states,dtype=np.uint8);obj.hours=np.arange(100,dtype=np.int64)*6
    a=obj.batch([30],4,torch.device('cpu'),targets=False)
    obj.states[31:]=999999;obj.qc[31:]=1
    b=obj.batch([30],4,torch.device('cpu'),targets=False)
    assert all(torch.equal(x,y) for x,y in zip(a,b))
    with pytest.raises(ValueError,match='Target QC'):obj.batch([30],4,torch.device('cpu'),targets=True)


def test_optimizer_npz_resume_same_next_step(tmp_path):
    from training.weather_ai_surface import experiment as e
    torch.manual_seed(3);a=torch.nn.Linear(2,1);opt=torch.optim.AdamW(a.parameters(),lr=.01,foreach=False)
    def step(net,o):
        o.zero_grad();net(torch.ones(1,2)).square().sum().backward();o.step()
    step(a,opt);e.optimizer_save(opt,tmp_path)
    b=torch.nn.Linear(2,1);b.load_state_dict(a.state_dict());other=torch.optim.AdamW(b.parameters(),lr=.01,foreach=False)
    e.optimizer_load(other,tmp_path);step(a,opt);step(b,other)
    assert all(torch.equal(x,y) for x,y in zip(a.parameters(),b.parameters()))


def test_matched_seed_initial_weights_identical_across_spatial_flags():
    torch.manual_seed(24);a=s.SurfaceTCN(arch(spatial=False),[0]*7,[1]*7)
    torch.manual_seed(24);b=s.SurfaceTCN(arch(spatial=True),[0]*7,[1]*7)
    assert all(torch.equal(x,y) for x,y in zip(a.parameters(),b.parameters()))


def test_new_encoder_causal_prefix_unchanged():
    torch.manual_seed(12);net=s.SurfaceTCN(arch(spatial=True),[0]*7,[1]*7).eval()
    x=torch.randn(2,18,20);changed=x.clone();changed[:,:,12:]+=100
    assert torch.equal(net.encoder(x)[:,:,:12],net.encoder(changed)[:,:,:12])


def test_locked_config_and_notebook_gate(tmp_path):
    from pipelines.weather import surface_implementation as impl
    cfg=impl.configuration()
    assert len(cfg['candidates'])*len(cfg['seeds'])==18
    assert cfg['lead_hours']==list(range(6,361,6)) and cfg['matched_evaluator_ready'] is False
    impl.notebook(tmp_path,'a'*64)
    nb=impl.read(tmp_path/'weather_ai_surface18.ipynb')
    for cell in nb['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'surface18_notebook','exec')

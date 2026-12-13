"""Synthetic software checks; no scientific Weather training/inference."""
from pathlib import Path

import numpy as np
import pytest
import torch
from torch.nn import functional as F

from training.weather_ai_surface import rain_sensitivity as r


@pytest.mark.parametrize('names',[['../escape.json'],['/absolute.json'],['a\\b.json'],['drive:c.json'],['same.json','SAME.json']])
def test_result_import_rejects_unsafe_or_ambiguous_zip_members(names):
    import io,zipfile
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        for name in names:z.writestr(name,'{}')
    with zipfile.ZipFile(buffer) as z:
        # The Windows writer normalizes backslashes. Exercise the raw member
        # name that an externally produced archive can actually supply.
        for item,name in zip(z.infolist(),names):item.filename=name
        with pytest.raises(ValueError):r.checked_zip_index(z)


def test_result_import_never_overwrites_prior_audit(tmp_path):
    marker=tmp_path/'keep';marker.write_text('original')
    with pytest.raises(FileExistsError):r.audit_result(tmp_path/'absent.zip',tmp_path/'no_bundle',tmp_path)
    assert marker.read_text()=='original'


def test_only_rain_tail_changes_and_gradients_remain_finite():
    z = torch.tensor([.2, -.8, 1.2, -3., 4., 2., -2.]).reshape(1, 1, 7, 1, 1).requires_grad_()
    actual = r.channel_losses(z, torch.zeros_like(z), torch.ones(7))
    baseline = F.huber_loss(z, torch.zeros_like(z), delta=1., reduction='none').flatten()
    assert torch.equal(actual[[0, 1, 2, 3, 5, 6]], baseline[[0, 1, 2, 3, 5, 6]])
    assert actual[4] == 8. and baseline[4] == 3.5
    actual.mean().backward()
    assert torch.isfinite(z.grad).all() and z.grad[0, 0, 4, 0, 0] == pytest.approx(4 / 7)


def test_half_quadratic_exactly_matches_huber_small_residual_region():
    for residual in (-1., -.2, 0., .7, 1.):
        y = torch.zeros(2, 3, 7, 2, 2); scale = torch.arange(1., 8.)
        pred = y + residual * scale[None, None, :, None, None]
        losses = r.channel_losses(pred, y, scale)
        assert torch.allclose(losses, torch.full((7,), .5 * residual ** 2))


def test_invalid_scale_shape_or_range_rejected():
    a = torch.zeros(1, 1, 7, 1, 1)
    for scales in (torch.zeros(7), torch.ones(6), torch.full((7,), float('nan'))):
        with pytest.raises(ValueError): r.channel_losses(a, a, scales)
    with pytest.raises(ValueError): r.channel_losses(a[:, :, :6], a[:, :, :6], torch.ones(7))


def test_absent_event_class_is_unknown_and_accuracy_is_not_pod():
    result = r.event_values(np.array([0, 3, 0, 97]))
    assert result['accuracy'] == .97 and result['POD'] == 0 and result['CSI'] == 0
    assert result['FAR'] is None and result['balanced_accuracy'] == .5
    result = r.event_values(np.array([0, 0, 0, 100]))
    assert result['balanced_accuracy'] is None and result['accuracy'] == 1.


def test_no_local_scientific_entrypoint_reads_or_creates_outputs(tmp_path, monkeypatch):
    def forbidden(): raise RuntimeError('Kaggle required')
    monkeypatch.setattr(r.base, 'require_kaggle', forbidden)
    for function in (r.preflight, r.train, r.evaluate):
        with pytest.raises(RuntimeError, match='Kaggle'): function(tmp_path / 'absent', tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


def test_archive_preserves_previous_snapshots_and_content(tmp_path):
    root = tmp_path / 'result'; root.mkdir(); (root / 'checkpoint.json').write_text('original')
    first = Path(r.archive(root)); second = Path(r.archive(root))
    assert first != second and first.is_file() and second.is_file()
    assert (root / 'checkpoint.json').read_text() == 'original'


def test_safe_artifact_path_rejects_escape(tmp_path):
    for name in ('../outside', '.', str(tmp_path.parent / 'absolute')):
        with pytest.raises(ValueError): r.safe(tmp_path, name)


def test_prepare_refuses_existing_directory_without_touching_it(tmp_path):
    marker = tmp_path / 'kept'; marker.write_text('keep')
    with pytest.raises(FileExistsError): r.prepare(tmp_path)
    assert marker.read_text() == 'keep'


def test_resume_reuses_committed_optimizer_and_skips_completed_synthetic_fit(tmp_path, monkeypatch):
    # Tiny fake CPU tensors only. The real Kaggle guard is tested separately.
    root=tmp_path/'input'; root.mkdir(); out=tmp_path/'output'
    (root/'rain_sensitivity_input.json').write_text('{}')
    cfg=dict(seeds=[11], architecture={'L':8},candidate_trial_id='fixture',learning_rate=.001,
             weight_decay=.0001,batch_origins=2,max_epochs=2,early_stopping_patience=5,
             minimum_validation_improvement=1e-5,session_seconds=1000)
    class Tiny(torch.nn.Module):
        def __init__(self,architecture,mean,scale):
            super().__init__(); self.architecture=architecture
            self.value=torch.nn.Parameter(torch.ones(7));self.register_buffer('scale',torch.ones(7))
        def forward(self,x,past,future):return self.value.reshape(1,1,7,1,1).expand(len(x),1,7,1,1)
    class TinyData:
        def __init__(self,_):self.norm={'mean':[0]*7,'scale':[1]*7};self.origins={'train':np.arange(2),'validation':np.arange(1)}
        def batch(self,ids,L,dev):return [torch.zeros(len(ids),1)]*3+[torch.zeros(len(ids),1,7,1,1)]
        def close(self):pass
    def gate(_,destination):Path(destination).mkdir(exist_ok=True)
    monkeypatch.setattr(r.base,'require_kaggle',lambda:None)
    monkeypatch.setattr(r,'verify',lambda _:cfg);monkeypatch.setattr(r,'preflight',gate)
    monkeypatch.setattr(r.base,'configure',lambda *_:torch.device('cpu'))
    monkeypatch.setattr(r,'SurfaceTCN',Tiny);monkeypatch.setattr(r,'Data',TinyData)
    monkeypatch.setattr(r.base,'score',lambda net,*_: (float(net.value.detach().mean()),[0.]*7))
    assert r.train(root,out,1)['status']=='PAUSED_AT_COMMITTED_EPOCH'
    commit=out/'trials/fixture_s11/epochs/e0001/commit.json';first_hash=r.sha(commit)
    assert r.train(root,out,1)['complete'] is True
    assert r.sha(commit)==first_hash
    registry_hash=r.sha(out/'model_registry.json')
    assert r.train(root,out,1)['complete'] is True
    assert r.sha(commit)==first_hash and r.sha(out/'model_registry.json')==registry_hash
    assert len(list(out.glob('trials/*/epochs/*/commit.json')))==2


def test_notebook_cells_are_valid_python():
    n=r.notebook();assert n['nbformat']==4
    code=[c for c in n['cells'] if c['cell_type']=='code']
    assert len(code)==4 and ''.join(code[0]['source'])==r.runtime_setup_cell()
    for cell in n['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'<notebook>','exec')


@pytest.mark.parametrize('installed,expected_installs', [('2.10.0+cu130',1),('2.9.1+cu126',0)])
def test_runtime_bootstrap_installs_only_when_needed_and_records_receipt(tmp_path,monkeypatch,capsys,installed,expected_installs):
    import importlib.metadata
    import pathlib,platform,subprocess,json
    actual_path=pathlib.Path;current=[installed];calls=[]
    monkeypatch.setattr(pathlib,'Path',lambda p:tmp_path if str(p)=='/kaggle/working' else actual_path(p))
    monkeypatch.setattr(platform,'system',lambda:'Linux')
    monkeypatch.setattr(importlib.metadata,'version',lambda _:current[0])
    def install(command,check):
        assert check and 'torch==2.9.1+cu126' in command and '--only-binary=:all:' in command
        assert command[-1]=='https://download.pytorch.org/whl/cu126'
        calls.append(command);current[0]='2.9.1+cu126'
    monkeypatch.setattr(subprocess,'run',install)
    exec(compile(r.runtime_setup_cell(),'<runtime-setup-fixture>','exec'),{})
    assert len(calls)==expected_installs
    if expected_installs:
        receipts=list(tmp_path.glob('rain_runtime_setup/*.json'));assert len(receipts)==1
        receipt=json.loads(receipts[0].read_text())
        assert receipt['status']=='INSTALLED_RESTART_KERNEL_REQUIRED' and not receipt['scientific_input_changed']
        assert 'Restart Kernel now' in capsys.readouterr().out


def test_runtime_bootstrap_refuses_reinstall_after_training_starts(tmp_path,monkeypatch):
    import importlib.metadata
    import pathlib,platform,subprocess
    marker=tmp_path/'rain_sensitivity_results/trials/test/epochs/e0001/commit.json'
    marker.parent.mkdir(parents=True);marker.write_text('keep')
    actual_path=pathlib.Path
    monkeypatch.setattr(pathlib,'Path',lambda p:tmp_path if str(p)=='/kaggle/working' else actual_path(p))
    monkeypatch.setattr(platform,'system',lambda:'Linux')
    monkeypatch.setattr(importlib.metadata,'version',lambda _:'2.10.0')
    def forbidden(*_,**__):raise RuntimeError('Must never call pip after training')
    monkeypatch.setattr(subprocess,'run',forbidden)
    with pytest.raises(AssertionError,match='Training already started'):
        exec(compile(r.runtime_setup_cell(),'<runtime-setup-fixture>','exec'),{})
    assert marker.read_text()=='keep'


def test_runtime_bootstrap_keeps_failed_install_receipt_without_claiming_success(tmp_path,monkeypatch,capsys):
    import importlib.metadata
    import pathlib,platform,subprocess,json
    actual_path=pathlib.Path
    monkeypatch.setattr(pathlib,'Path',lambda p:tmp_path if str(p)=='/kaggle/working' else actual_path(p))
    monkeypatch.setattr(platform,'system',lambda:'Linux')
    monkeypatch.setattr(importlib.metadata,'version',lambda _:'2.10.0')
    def failure(command,check):raise subprocess.CalledProcessError(1,command)
    monkeypatch.setattr(subprocess,'run',failure)
    with pytest.raises(subprocess.CalledProcessError):
        exec(compile(r.runtime_setup_cell(),'<runtime-setup-fixture>','exec'),{})
    receipts=list(tmp_path.glob('rain_runtime_setup/*.json'));assert len(receipts)==1
    assert json.loads(receipts[0].read_text())['status']=='INSTALL_FAILED'
    assert 'INSTALLATION COMPLETE' not in capsys.readouterr().out


def test_evaluator_exports_matched_metrics_and_missing_ci_on_tiny_synthetic_fixture(tmp_path, monkeypatch):
    import pandas as pd
    root=tmp_path/'bundle';root.mkdir();out=tmp_path/'results';out.mkdir()
    (root/'rain_sensitivity_input.json').write_text('{}');binding=r.sha(root/'rain_sensitivity_input.json')
    class Constant(torch.nn.Module):
        def __init__(self,architecture,mean,scale):
            super().__init__();self.architecture=architecture;self.value=torch.nn.Parameter(torch.ones(7))
        def forward(self,x,past,future):return self.value.reshape(1,1,7,1,1).expand(len(x),60,7,6,3)
    class Fixture:
        def __init__(self,_):
            self.origins={'validation':np.arange(4,8)};self.hours=np.arange(70)*6
            self.states=np.zeros((70,7,6,3),dtype=np.float32);self.qc=np.zeros_like(self.states,dtype=np.uint8)
            self.norm={'mean':[0]*7,'scale':[1]*7}
        def batch(self,ids,*_,**__):return [torch.zeros(len(ids),1)]*3
        def close(self):pass
    cfg=dict(architecture={'L':8},seeds=[1,2,3],prediction_batch_origins=2,rain_thresholds=[.1,1,5,10],
             baseline_records=[],bootstrap={'block_days':[30,60],'replicates':10})
    models=[]
    for seed in cfg['seeds']:
        net=Constant(cfg['architecture'],[],[]);weight=out/f'weight{seed}.npz';r.old.save_weights(net,weight)
        models.append(dict(seed=seed,weights=weight.name,weights_sha256=r.sha(weight)))
        pred=root/f'baseline{seed}.npy';np.save(pred,np.full((4,60,7,18),2.,dtype=np.float32))
        cfg['baseline_records'].append(dict(seed=seed,prediction=pred.name))
        folder=out/'trials'/f'fixture_s{seed}';folder.mkdir(parents=True)
        pd.DataFrame([dict(model=str(seed),epoch=1,validation_scaled_MAE=1.)]).to_csv(folder/'learning_curves.csv',index=False)
    r.write(out/'model_registry.json',dict(input_sha256=binding,models=models))
    monkeypatch.setattr(r.base,'require_kaggle',lambda:None)
    monkeypatch.setattr(r,'verify',lambda _:cfg);monkeypatch.setattr(r,'preflight',lambda *_:None)
    monkeypatch.setattr(r.base,'configure',lambda *_:torch.device('cpu'))
    monkeypatch.setattr(r,'SurfaceTCN',Constant);monkeypatch.setattr(r,'Data',Fixture)
    result=r.evaluate(root,out)
    assert result['primary_mean_seed_RMSE_delta']==-1 and result['primary_improved']
    assert result['decision']=='NO_AUTOMATIC_PROMOTION' and not result['test_evaluated']
    values=pd.read_csv(out/'evaluation/continuous.csv')
    assert len(values)==8*5*7 and set(values.N)=={72,288,576,1152,2304}
    ci=pd.read_csv(out/'evaluation/paired_confidence.csv')
    assert set(ci.status)=={'NOT_AVAILABLE'} and ci.ci_lower.isna().all()
    seal=r.read(out/'evaluation/experiment_manifest.json')
    for name,digest in seal['files'].items():assert r.sha(out/'evaluation'/name)==digest
    with pytest.raises(FileExistsError):r.evaluate(root,out)

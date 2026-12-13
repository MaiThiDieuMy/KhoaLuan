"""Archive/checkpoint/import engineering tests, no scientific result fabrication."""
import json
from pathlib import Path
import stat
import zipfile
import pytest
from pipelines.weather import surface_artifacts as a


def archive(path,files,manifest='experiment_manifest.json',**meta):
    import hashlib
    content={name:(value if isinstance(value,bytes) else value.encode()) for name,value in files.items()}
    doc=dict(files={name:hashlib.sha256(value).hexdigest() for name,value in content.items()},**meta)
    with zipfile.ZipFile(path,'w') as z:
        for name,value in content.items():z.writestr(name,value)
        z.writestr(manifest,json.dumps(doc))
    return doc


@pytest.mark.parametrize('name',['../bad','C:/bad','a/../bad','a\\bad','/bad','x:stream','a/CON.txt','a.','a//b','a\n.txt'])
def test_unsafe_archive_rejected_before_extraction(tmp_path,name):
    z=tmp_path/'unsafe.zip';archive(z,{name:'fixture'})
    with pytest.raises(ValueError):a.extract_verified(z,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_hash_mismatch_duplicate_symlink_bounds(tmp_path):
    z=tmp_path/'hash.zip';archive(z,{'safe.txt':'fixture'})
    with zipfile.ZipFile(z,'a') as f:f.writestr('extra.txt','extra')
    with pytest.raises(ValueError,match='extra'):a.preflight_archive(z)
    z=tmp_path/'case.zip';archive(z,{'A.txt':'1','a.txt':'2'})
    with pytest.raises(ValueError,match='collision'):a.preflight_archive(z)
    z=tmp_path/'bound.zip';archive(z,{'safe.txt':'x'*100})
    with pytest.raises(ValueError,match='bounds'):a.preflight_archive(z,max_bytes=10)
    z=tmp_path/'link.zip'
    with zipfile.ZipFile(z,'w') as f:
        info=zipfile.ZipInfo('link');info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16
        f.writestr(info,'../outside');f.writestr('experiment_manifest.json','{"files":{}}')
    with pytest.raises(ValueError,match='symlink'):a.preflight_archive(z)


def test_downloaded_python_never_executed(tmp_path):
    marker=tmp_path/'MUST_NOT_EXIST';z=tmp_path/'fixture.zip'
    archive(z,{'sources/evil.py':f"from pathlib import Path\nPath({str(marker)!r}).write_text('BAD')"})
    a.extract_verified(z,tmp_path/'extracted')
    assert not marker.exists()


def test_checkpoint_same_run_binding_and_exact_resume(tmp_path):
    root=tmp_path/'run';root.mkdir();input_=tmp_path/'input.json';input_.write_text('{}');cfg=tmp_path/'config.json';cfg.write_text('{}')
    (root/'epoch.npz').write_bytes(b'software_fixture')
    a.write(root/'preflight.json',dict(input_sha256=a.sha(input_),config_sha256=a.sha(cfg)))
    z=tmp_path/'checkpoint.zip';result=a.checkpoint(root,z,input_manifest=input_,config=cfg)
    assert result['status']=='CHECKPOINT_EXPORTED_NOT_COMPLETE'
    dest=tmp_path/'restored';a.restore_checkpoint(z,dest,input_manifest=input_,config=cfg)
    assert (dest/'epoch.npz').read_bytes()==b'software_fixture'
    assert a.restore_checkpoint(z,dest,input_manifest=input_,config=cfg)['status']=='CHECKPOINT_ALREADY_RESTORED_IDENTICAL'
    z2=tmp_path/'checkpoint2.zip';a.checkpoint(dest,z2,input_manifest=input_,config=cfg)
    assert a.preflight_archive(z2,manifest_name='checkpoint_transport.json')['status']=='SURFACE_CHECKPOINT_NOT_COMPLETION'
    (dest/'epoch.npz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='differs'):a.restore_checkpoint(z,dest,input_manifest=input_,config=cfg)
    cfg.write_text('{"different":true}')
    with pytest.raises(ValueError,match='another'):a.restore_checkpoint(z,tmp_path/'new',input_manifest=input_,config=cfg)
    assert not (tmp_path/'new').exists()


def test_sidecar_failure_prevents_import(tmp_path):
    z=tmp_path/'x.zip';archive(z,{'safe.txt':'fixture'})
    side=tmp_path/'sum.json';side.write_text(json.dumps(dict(sha256='a'*64,bytes=z.stat().st_size)))
    with pytest.raises(ValueError,match='sidecar'):a.import_result(z,side,trusted_input_dir=tmp_path,canonical=tmp_path)


def test_small_trusted_saved_weight_verifier(tmp_path):
    """Two canonical software-fixture origins; real trusted architecture/NPZ.

    These generated tensors are test inputs, not new weather data/research metrics.
    """
    import numpy as np
    import pandas as pd
    import torch
    from training.weather_ai_surface import model as m
    from training.weather_ai_phase3 import model as old
    torch.set_num_threads(1)
    canonical=tmp_path/'canonical';trusted=tmp_path/'trusted';folder=tmp_path/'result'
    canonical.mkdir();trusted.mkdir();folder.mkdir()
    x=np.ones((120,7,6,3),dtype=np.float64);x[:,0]=290;x[:,1]=280;x[:,6]=-1
    hours=np.arange(120,dtype=np.int64)*6
    for name,value in [('states',x),('valid_hour',hours),('qc',np.zeros(x.shape,dtype=np.uint8))]:np.save(canonical/(name+'.npy'),value)
    norm=dict(mean=[290,280,1,1,1,1,-1],scale=[1]*7)
    a.write(canonical/'normalization.json',{'L28_H60':norm})
    pd.DataFrame([dict(L=28,H=60,split='validation',origin_index=30),dict(L=28,H=60,split='test',origin_index=40)]).to_parquet(canonical/'windows.parquet',index=False)
    a.write(canonical/'manifest.json',dict(files={p.name:dict(sha256=a.sha(p)) for p in canonical.iterdir()}))
    arm=dict(trial_id='L4_own',L=4,spatial=False,width=8,dilations=[1],kernel_size=3,dropout=0.,decoder_width=8,loss='scaled_huber')
    cfg=dict(candidates=[arm],seeds=[7])
    a.write(trusted/'config.json',cfg);(trusted/'PROTOCOL.md').write_text('SOFTWARE FIXTURE ONLY')
    files={'config.json':a.sha(trusted/'config.json'),'PROTOCOL.md':a.sha(trusted/'PROTOCOL.md')}
    for rel in ['training/weather_ai_surface/model.py','training/weather_ai_phase3/model.py']:files[rel]=a.sha(a.ROOT/rel)
    a.write(trusted/'input_manifest.json',dict(files=files,dataset_manifest_sha256=a.sha(canonical/'manifest.json')))
    for rel in files:
        dest=folder/'sources'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        import shutil
        shutil.copyfile(trusted/rel if (trusted/rel).exists() else a.ROOT/rel,dest)
    import shutil
    shutil.copyfile(trusted/'input_manifest.json',folder/'sources/input_manifest.json')
    model=m.SurfaceTCN(arm,norm['mean'],norm['scale']).eval();(folder/'weights').mkdir();old.save_weights(model,folder/'weights/fixture.npz')
    rec=dict(model_id='L4_own_s7',trial_id='L4_own',seed=7,architecture=arm,weights='weights/fixture.npz',weights_sha256=a.sha(folder/'weights/fixture.npz'))
    a.write(folder/'model_registry.json',dict(models=[rec],**norm))
    a.write(folder/'selection_lock.json',dict(registry_sha256=a.sha(folder/'model_registry.json'),input_sha256=a.sha(trusted/'input_manifest.json'),test_used_for_selection=False))
    for split,idx in [('validation',30),('test',40)]:
        out=folder/'predictions'/split;out.mkdir(parents=True);np.save(out/'origin_hours.npy',hours[idx:idx+1])
        pa,fu=old.contexts(hours[idx:idx+1],4)
        with torch.inference_mode():pred=model(torch.tensor(x[idx-3:idx+1][None],dtype=torch.float32),torch.from_numpy(pa),torch.from_numpy(fu)).numpy().reshape(1,60,7,18)
        np.save(out/'L4_own_s7.npy',pred);np.save(out/'L4_own_mean.npy',pred)
    (folder/'evaluation').mkdir();pd.DataFrame([dict(split='validation',origins=1),dict(split='test',origins=1)]).to_csv(folder/'evaluation/cohort_bindings.csv',index=False)
    a.write(folder/'experiment_manifest.json',dict(status='KAGGLE_SURFACE_COMPLETE_PENDING_TRUSTED_IMPORT',input_bindings={n:a.sha(trusted/n) for n in ['input_manifest.json','config.json']}))
    result=a.verify_result_folder(folder,trusted_input_dir=trusted,canonical=canonical)
    assert result['fixture_values']==7560 and not result['full_metric_recomputation']
    changed=np.load(folder/'predictions/validation/L4_own_s7.npy');changed+=100;np.save(folder/'predictions/validation/L4_own_s7.npy',changed)
    with pytest.raises(ValueError,match='fixture'):a.verify_result_folder(folder,trusted_input_dir=trusted,canonical=canonical)


@pytest.mark.parametrize('extracted',[False,True])
def test_v3_notebook_accepts_zip_or_extracted_input(tmp_path,extracted):
    import hashlib
    from pipelines.weather import surface_implementation as s
    mount=tmp_path/'input';mount.mkdir()
    z=mount/'phase4b_surface18_v3_20261124_input.zip'
    archive(z,{'nested/value.txt':'input fixture'},manifest='input_manifest.json')
    with zipfile.ZipFile(z) as packed:
        expected=hashlib.sha256(packed.read('input_manifest.json')).hexdigest()
        if extracted:packed.extractall(mount/'weather')
    if extracted:z.unlink()
    s.notebook_v3(tmp_path,expected)
    nb=json.loads((tmp_path/'weather_ai_surface18.ipynb').read_text())
    source=''.join(next(c['source'] for c in nb['cells'] if c['cell_type']=='code')).split('spec=importlib.util')[0]
    source=source.replace("'/kaggle/input'",repr(mount.as_posix()))
    source=source.replace("'/kaggle/working/weather_ai_surface18_v3'",repr((tmp_path/'work').as_posix()))
    exec(compile(source,'surface_input_fixture','exec'),{})
    assert (tmp_path/'work/nested/value.txt').read_text()=='input fixture'
    # Repeated setup is safe; corrupt payload never passes the pinned manifest.
    exec(compile(source,'surface_input_fixture','exec'),{})
    if extracted:(mount/'weather/nested/value.txt').write_text('corrupted fixture')
    else:
        with zipfile.ZipFile(z) as packed:manifest=packed.read('input_manifest.json')
        with zipfile.ZipFile(z,'w') as packed:
            packed.writestr('input_manifest.json',manifest)
            packed.writestr('nested/value.txt','corrupted fixture')
    with pytest.raises(AssertionError):exec(compile(source,'surface_input_fixture','exec'),{})


def test_v3_notebook_pause_checkpoint_and_stage_boundaries(tmp_path):
    import ast
    from pipelines.weather import surface_implementation as s
    s.notebook_v3(tmp_path,'a'*64)
    nb=json.loads((tmp_path/'weather_ai_surface18.ipynb').read_text())
    source='\n'.join(''.join(c['source']) for c in nb['cells'] if c['cell_type']=='code')
    compile(source,'notebook_v3','exec')
    assert "if rc==75:" in source and "worker('checkpoint')" in source and "worker('restore'" in source
    assert source.index("worker('train')")<source.index("worker('predict')")<source.index("worker('evaluate')")<source.index("worker('package')")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='requirements' for t in node.targets):
            assert '\n' in node.value.right.value and '\\n' not in node.value.right.value

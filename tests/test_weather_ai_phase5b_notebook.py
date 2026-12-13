"""Actual bootstrap I/O with tiny synthetic files; no installs or model fitting."""
from pathlib import Path
import copy
import json
import os
import runpy
import sys
from types import SimpleNamespace
import zipfile

import pytest
import numpy as np

MARKER_BLOCK='''    run_folder=WORKSPACE/'runs'/RUN_ID
    if run_folder.is_dir() and not (run_folder/'experiment_manifest.json').exists():
        marker=run_folder/'launcher_compatibility.json'
        marker.write_text(json.dumps(dict(revision='phase5b_v2_bootstrap_fix2',input_manifest_sha256='4f594458b33c6a24eccd4b6ffbead8219e662b87622dbfb1c891b6fc9954e21a',worker_bytes_changed=False,namespace_fix='runpy init_globals NumPy np; missing fixtures import',scientific_protocol_changed=False),indent=2))
'''

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase2 import pipeline as b
from weather_ai.phase5b import notebook as n


def original():return b.read(ROOT/n.UPLOAD/'payload'/n.FOLDER/'weather_ai_phase5b.ipynb')


def test_original_error_is_detected_against_actual_bootstrap():
    with pytest.raises(AttributeError):getattr(b,'materialize_input')
    with pytest.raises(ValueError,match='materialize_input'):n.bootstrap_contract(original())


def test_fix_changes_only_two_launcher_calls_and_metadata():
    before=original();fixed=n.corrected(before);reversed_copy=copy.deepcopy(fixed)
    reversed_copy['metadata']=before['metadata']
    for cell in reversed_copy['cells']:
        if cell['cell_type']=='code':cell['source']=''.join(cell['source']).replace(MARKER_BLOCK,'').replace('bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)','bootstrap.materialize_input(INPUT_PATH,WORKSPACE,verify=False)').replace('runpy.run_module("weather_ai.phase5b.pipeline",run_name="__main__",init_globals={"np":__import__("numpy")})','runpy.run_module("weather_ai.phase5b.pipeline",run_name="__main__")').splitlines(keepends=True)
    assert before==reversed_copy
    assert n.bootstrap_contract(fixed)==['install','prepare_runtime','worker_environment']


def test_bad_keyword_is_rejected_before_publication():
    fixed=n.corrected(original())
    for cell in fixed['cells']:
        if cell['cell_type']=='code':cell['source']=''.join(cell['source']).replace('verify=False','unknown_option=False').splitlines(keepends=True)
    with pytest.raises(TypeError):n.bootstrap_contract(fixed)


def fixture_input(tmp_path,kind):
    source=tmp_path/'input';source.mkdir();(source/'fixture.txt').write_text('synthetic bootstrap fixture',encoding='utf-8')
    b.write(source/'dataset_upload_manifest.json',dict(phase='5B',handoff_version=2,files=b.files(source)))
    if kind=='folder':return source
    path=tmp_path/'input.zip'
    with zipfile.ZipFile(path,'w') as z:
        for item in source.iterdir():z.write(item,item.name)
    return path


def path_mapping(tmp_path,monkeypatch):
    # Only test paths are translated. The real install/hash/extract routines run;
    # the shipped Kaggle containment guard is unchanged.
    base=tmp_path/'kaggle_working';base.mkdir()
    def translated(value):
        s=str(value)
        if s=='/kaggle/working':return base
        if s.startswith('/kaggle/working/'):return base/s[len('/kaggle/working/'):]
        return Path(value)
    monkeypatch.setattr(b,'Path',translated)
    return base,translated


@pytest.mark.parametrize('kind',['zip','folder'])
def test_actual_install_fresh_resume_and_tamper_guard(tmp_path,monkeypatch,kind):
    source=fixture_input(tmp_path,kind);base,_=path_mapping(tmp_path,monkeypatch);workspace=base/'workspace'
    assert b.install(source,workspace,verify=False)==workspace
    assert b.install(source,workspace,verify=False)==workspace
    assert (workspace/'fixture.txt').read_text(encoding='utf-8')=='synthetic bootstrap fixture'
    (workspace/'fixture.txt').write_text('tampered',encoding='utf-8')
    with pytest.raises(ValueError,match='checksum'):b.install(source,workspace,verify=False)


@pytest.mark.parametrize('kind',['zip','folder'])
def test_corrected_environment_cell_runs_actual_install_before_worker(tmp_path,monkeypatch,kind):
    source=fixture_input(tmp_path,kind);base,translated=path_mapping(tmp_path,monkeypatch);calls=[]
    def runtime(requirements,working,allow_install=True):
        calls.append('runtime_stub_no_install');return Path(sys.executable)
    def install(*args,**kw):
        calls.append('actual_install');return b.install(*args,**kw)
    class FakeProcess:
        stdout=['software-only preflight stub\n']
        def wait(self):return 0
    def popen(*args,**kw):
        assert (base/'workspace/fixture.txt').exists()
        assert 'preflight' in args[0][-1]
        assert 'init_globals={"np":__import__("numpy")}' in args[0][-1]
        calls.append('worker_stub_no_execution');return FakeProcess()
    fixed=n.corrected(original());cell=next(''.join(c['source']) for c in fixed['cells'] if c['cell_type']=='code' and 'WORKER_PYTHON=bootstrap.prepare_runtime' in ''.join(c['source']))
    namespace=dict(Path=translated,os=SimpleNamespace(environ={}),sys=sys,json=json,time=__import__('time'),
        subprocess=SimpleNamespace(Popen=popen,PIPE=-1,STDOUT=-2),INPUT_PATH=source,WORKSPACE=base/'workspace',
        input_bytes=lambda name:b'synthetic requirements; never installed',INSTALL_DEPENDENCIES=False,
        RUN_ID='software_fixture',MAX_NEW_FITS=None,CHECKPOINT_PATH=None,
        bootstrap=SimpleNamespace(prepare_runtime=runtime,install=install,worker_environment=lambda path:{}))
    exec(compile(cell,'phase5b_environment_cell','exec'),namespace)
    assert calls==['runtime_stub_no_install','actual_install','worker_stub_no_execution']
    assert (base/'workspace/fixture.txt').read_text(encoding='utf-8')=='synthetic bootstrap fixture'


def test_original_fixture_NameError_reproduced_with_small_arrays(tmp_path,monkeypatch):
    # run_path uses trusted sealed source only; alternate __name__ avoids main.
    source=ROOT/n.UPLOAD/'payload/kaggle/weather_ai/phase5b/pipeline.py'
    module=runpy.run_path(str(source),run_name='fixture_original_software_test')
    monkeypatch.setattr(module['e'],'require_kaggle',lambda root:None)
    data=SimpleNamespace(root=tmp_path,roles={'selection':np.array([1],dtype=np.int64)})
    with pytest.raises(NameError,match='np'):module['fixtures'](data,tmp_path,{})


def test_worker_namespace_injection_saves_exact_fixture_and_closes_readers(tmp_path,monkeypatch):
    source=ROOT/n.UPLOAD/'payload/kaggle/weather_ai/phase5b/pipeline.py'
    original_sha=b.sha(source)
    module=runpy.run_path(str(source),init_globals={'np':np},run_name='fixture_fixed_software_test')
    monkeypatch.setattr(module['e'],'require_kaggle',lambda root:None)
    h=np.array([456192,456198],dtype=np.int64)
    data=SimpleNamespace(root=tmp_path,roles={'selection':h})
    files=[]
    for bi,base in enumerate(module['e'].BASES):
        for ai,arm in enumerate(module['e'].ARMS):
            target=tmp_path/f'predictions/selection/{base}__{arm}.npy';target.parent.mkdir(parents=True,exist_ok=True)
            values=np.full((2,60,7,18),bi*100+ai,dtype=np.float32)
            np.save(target,values,allow_pickle=False);files.append((target,b.sha(target)))
    module['fixtures'](data,tmp_path,{})
    for bi,base in enumerate(module['e'].BASES):
        with np.load(tmp_path/f'fixtures_{base}.npz',allow_pickle=False) as fixture:
            assert np.array_equal(fixture['origin_hour'],h[:1])
            for ai,arm in enumerate(module['e'].ARMS):
                assert fixture[arm].shape==(1,60,7,18)
                assert np.all(fixture[arm]==bi*100+ai)
    # Simulate the rerun after failed project_audit: deterministically replaces
    # only fixture ZIP, leaves all model prediction NPY bytes unchanged.
    first={base:b.sha(tmp_path/f'fixtures_{base}.npz') for base in module['e'].BASES}
    module['fixtures'](data,tmp_path,{})
    for target,checksum in files:
        assert b.sha(target)==checksum
        moved=target.with_suffix('.moved');target.rename(moved);moved.rename(target)
    for base in module['e'].BASES:
        with np.load(tmp_path/f'fixtures_{base}.npz',allow_pickle=False) as fixture:assert len(fixture.files)==13
    assert b.sha(source)==original_sha

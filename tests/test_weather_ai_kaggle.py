"""Lightweight handoff tests only. No fitting, bootstrap or scientific rendering.

Temporary synthetic values/files below are explicitly software fixtures, never
weather experiment evidence. A real Kaggle weight roundtrip remains pending.
"""
import ast
import json
from pathlib import Path
import stat
import sys
import zipfile

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'kaggle'))
from weather_ai.phase2 import pipeline as p
from weather_ai.phase2.inference import ResearchPredictor


@pytest.mark.parametrize('name',['../bad','a/../bad','/bad','C:/bad','a\\bad','a//bad','a/./bad','x:stream','NUL.txt','a/CON','a.','a '])
def test_unsafe_names(name):
    with pytest.raises(ValueError): p.safe_name(name)


def test_safe_archive_roundtrip_and_manifest_tamper(tmp_path):
    source=tmp_path/'source'; source.mkdir(); (source/'a.txt').write_text('fixture')
    info=p.files(source); p.write(source/'manifest.json',{'files':info})
    zipped=p.archive(source,tmp_path/'fixture.zip'); assert zipped['sha256']==p.sha(tmp_path/'fixture.zip')
    target=tmp_path/'target'; p.extract_safe(tmp_path/'fixture.zip',target)
    p.check_files(target,info,'manifest.json')
    (target/'a.txt').write_text('changed')
    with pytest.raises(ValueError,match='Checksum'): p.check_files(target,info,'manifest.json')


@pytest.mark.parametrize('bad',['../escape.txt','C:/escape.txt','a\\escape.txt'])
def test_zip_preflight_rejects_before_writing(tmp_path,bad):
    z=tmp_path/'bad.zip'
    with zipfile.ZipFile(z,'w') as f:
        f.writestr('safe.txt','fixture'); f.writestr(bad,'fixture')
    if '\\' in bad:
        # ZipInfo normalizes Windows separators on this OS. Mutate both ZIP
        # filename headers to represent an actual hostile downloaded archive.
        z.write_bytes(z.read_bytes().replace(b'a/escape.txt',b'a\\escape.txt'))
    target=tmp_path/'extract'
    with pytest.raises(ValueError): p.extract_safe(z,target)
    assert not target.exists()


def test_zip_symlinks_and_case_collision(tmp_path):
    for kind in ('link','collision'):
        z=tmp_path/f'{kind}.zip'
        with zipfile.ZipFile(z,'w') as f:
            if kind=='link':
                entry=zipfile.ZipInfo('link'); entry.create_system=3; entry.external_attr=(stat.S_IFLNK|0o777)<<16
                f.writestr(entry,'../outside')
            else:
                f.writestr('A.txt','one'); f.writestr('a.txt','two')
        with pytest.raises(ValueError): p.extract_safe(z,tmp_path/kind)


def test_zip_resource_limit(tmp_path,monkeypatch):
    z=tmp_path/'big.zip'
    with zipfile.ZipFile(z,'w') as f: f.writestr('fixture.txt','x'*100)
    monkeypatch.setattr(p,'MAX_BYTES',50)
    with pytest.raises(ValueError,match='resource limit'): p.extract_safe(z,tmp_path/'out')


def test_manifest_extra_missing_and_paths(tmp_path):
    (tmp_path/'a').write_text('fixture'); expected=p.files(tmp_path)
    (tmp_path/'extra').write_text('fixture')
    with pytest.raises(ValueError,match='unmanifested'): p.check_files(tmp_path,expected,'manifest.json')
    with pytest.raises(ValueError,match='Unsafe'): p.check_files(tmp_path,{'../outside':{}},'manifest.json')


def test_notebook_16_sections_compiles_without_execution():
    nb=p.read(ROOT/'kaggle/weather_ai/phase2/weather_ai_phase2.ipynb')
    assert nb['metadata']['weather_ai']['status']=='PREPARED_FOR_KAGGLE'
    markdown='\n'.join(''.join(c['source']) for c in nb['cells'] if c['cell_type']=='markdown')
    for number in range(1,17): assert f'## {number}. ' in markdown
    sources=[''.join(c['source']) for c in nb['cells'] if c['cell_type']=='code']
    for s in sources:
        ast.parse(s); assert 'C:\\' not in s
    assert 'INPUT_PATH = None' in sources[0] and '/kaggle/input' in sources[0]
    assert p.sha(ROOT/'kaggle/weather_ai/phase2/pipeline.py') in sources[0]
    assert all(c['execution_count'] is None and not c['outputs'] for c in nb['cells'] if c['cell_type']=='code')
    assert 'MAX_NEW_HEADS' in sources[0] and 'CHECKPOINT_PATH' in sources[0]


def test_modules_parse_and_wrappers_import_statically():
    for module in (ROOT/'kaggle/weather_ai/phase2').glob('*.py'): ast.parse(module.read_text(encoding='utf-8'))
    for name in ('experiment','evaluation'):
        ast.parse((ROOT/f'training/weather_ai_baseline/{name}.py').read_text(encoding='utf-8'))


def test_runtime_gate_blocks_local_heavy_entrypoints(tmp_path):
    from training.weather_ai_baseline import experiment as e, evaluation as ev
    for call in (lambda:e.train(tmp_path,'fixture'),lambda:ev.evaluate(tmp_path,tmp_path),lambda:ev.aggregate(tmp_path,tmp_path),lambda:ev.render(tmp_path),lambda:p.run(tmp_path,'fixture')):
        with pytest.raises(RuntimeError,match='Kaggle execution required'): call()
    assert not list(tmp_path.iterdir())


def test_features_are_past_only_no_local_fit():
    from training.weather_ai_baseline.experiment import features,feature_names
    times=np.arange(100,dtype=np.int64)*6
    values=np.arange(100*7*18,dtype=float).reshape(100,7,18)
    args=(np.array([30]),np.array([60]),np.array([17]),28)
    before=features(values,times,*args); values[31:]=1e20
    assert np.array_equal(before,features(values,times,*args))
    assert before.shape==(1,len(feature_names(28)))
    assert not any(any(x in name.lower() for x in ('tigge','mos','gold','era5_future')) for name in feature_names(28))


def predictor_fixture(tmp_path):
    from training.weather_ai_baseline.experiment import CHANNELS,UNITS,LAT,LON,feature_names
    (tmp_path/'models').mkdir()
    contract=dict(channels=list(CHANNELS),units=list(UNITS),latitude=LAT.tolist(),longitude=LON.tolist(),operational_compatibility='NOT_AVAILABLE',feature_source_sha256=p.sha(ROOT/'training/weather_ai_baseline/experiment.py'))
    p.write(tmp_path/'models/inference_contract.json',contract)
    model=tmp_path/'models/fixture.txt'; model.write_text('unit-test fake weight; never experiment evidence')
    registry={'heads':{f'B2_selected__{v}':dict(artifact='models/fixture.txt',sha256=p.sha(model),L=4,rolling=True,calendar=True,feature_order=feature_names(4),target_scale=2.,target_mean=1.) for v in CHANNELS}}
    p.write(tmp_path/'models/model_registry.json',registry)
    predictor=ResearchPredictor(tmp_path)
    args=dict(states=np.ones((28,7,6,3)),valid_hours=np.arange(28)*6,channels=list(CHANNELS),units=list(UNITS),latitude=LAT.tolist(),longitude=LON.tolist(),qc=np.zeros((28,7,6,3),dtype=np.uint8),source='ERA5_final_compatible_6h')
    return predictor,args


@pytest.mark.parametrize('kind',['unit','grid','channel','gap','missing','mask','source','lead','shape','hour_dtype'])
def test_inference_rejects_bad_schema_without_loading_model(tmp_path,kind):
    predictor,args=predictor_fixture(tmp_path)
    if kind=='unit': args['units'][0]='degC'
    if kind=='grid': args['latitude'].reverse()
    if kind=='channel': args['channels'].reverse()
    if kind=='gap': args['valid_hours'][2]+=6
    if kind=='missing': args['states'][0,0,0,0]=np.nan
    if kind=='mask': args['qc'][0,0,0,0]=1
    if kind=='source': args['source']='operational_unknown'
    if kind=='lead': args['leads']=[0,61]
    if kind=='shape': args['states']=args['states'][:-1]
    if kind=='hour_dtype': args['valid_hours']=args['valid_hours'].astype(float)
    with pytest.raises(ValueError): predictor.predict(**args)


def test_adapter_feature_order_inverse_units_shape_without_training(tmp_path,monkeypatch):
    import lightgbm
    from training.weather_ai_baseline.experiment import feature_names
    predictor,args=predictor_fixture(tmp_path)
    class FakeBooster:
        def __init__(self,**kwargs): pass
        def feature_name(self): return feature_names(4)
        def predict(self,x,**kwargs): return np.zeros(len(x))
    monkeypatch.setattr(lightgbm,'Booster',FakeBooster)
    values=predictor.predict(**args,leads=[1,60])
    assert values.shape==(2,7,6,3) and values.dtype==np.float32 and np.all(values==1)


def test_research_model_directory_loads_directly_without_fit(tmp_path,monkeypatch):
    import lightgbm
    from training.weather_ai_baseline.experiment import feature_names
    _,args=predictor_fixture(tmp_path)
    predictor=ResearchPredictor(tmp_path/'models')
    class FakeBooster:
        def __init__(self,**kwargs): assert Path(kwargs['model_file']).is_file()
        def feature_name(self): return feature_names(4)
        def predict(self,x,**kwargs): return np.zeros(len(x))
    monkeypatch.setattr(lightgbm,'Booster',FakeBooster)
    assert predictor.predict(**args,leads=[1]).shape==(1,7,6,3)


def test_checkpoint_manifest_and_resume_identity(tmp_path):
    out=tmp_path/'fixture'; out.mkdir(); p.write(out/'config.json',{'fixture':True})
    p.checkpoint(out,tmp_path/'checkpoint.zip')
    wrong=tmp_path/'wrong'
    with pytest.raises(ValueError,match='experiment ID'): p.restore_checkpoint(tmp_path/'checkpoint.zip',wrong)


def test_invalid_result_import_fail_closed(tmp_path):
    package=tmp_path/'package'; package.mkdir()
    p.write(package/'experiment_manifest.json',dict(experiment_id='fixture',status='KAGGLE_EXPERIMENT_RUNNING',dataset_version=p.DATASET,dataset_manifest_sha256=p.DATA_HASH))
    with pytest.raises(ValueError,match='Incomplete'): p.import_results(package,tmp_path,dry_run=False)
    assert not (tmp_path/'reports').exists() and not (tmp_path/'artifacts').exists()


def test_import_dry_run_atomic_commit_and_no_overwrite(tmp_path,monkeypatch):
    package=tmp_path/'download'; (package/'models').mkdir(parents=True)
    p.write(package/'experiment_manifest.json',{'unit_test_fixture':True})
    (package/'models/fixture.txt').write_text('fixture, not a model')
    monkeypatch.setattr(p,'validate_results',lambda *a,**k:dict(status='VERIFIED',experiment_id='fixture',smoke={'status':'VERIFIED'}))
    result=p.import_results(package,tmp_path,dry_run=True)
    assert result['status']=='DRY_RUN_VERIFIED' and not (tmp_path/'reports').exists()
    result=p.import_results(package,tmp_path)
    assert result['status']=='RESULTS_IMPORTED_AND_VERIFIED'
    assert (tmp_path/'reports/weather_ai/phase2/fixture/import_receipt.json').exists()
    assert (tmp_path/'artifacts/weather/research/weather_ai/phase2/fixture/fixture.txt').exists()
    with pytest.raises(FileExistsError): p.import_results(package,tmp_path)


def test_import_rename_failure_rolls_back(tmp_path,monkeypatch):
    package=tmp_path/'download'; (package/'models').mkdir(parents=True)
    p.write(package/'experiment_manifest.json',{'unit_test_fixture':True})
    monkeypatch.setattr(p,'validate_results',lambda *a,**k:dict(status='VERIFIED',experiment_id='fixture'))
    rename=Path.rename
    def fail_payload(self,target):
        if self.name=='payload': raise OSError('injected final rename failure')
        return rename(self,target)
    monkeypatch.setattr(Path,'rename',fail_payload)
    with pytest.raises(OSError,match='injected'): p.import_results(package,tmp_path)
    assert not (tmp_path/'reports/weather_ai/phase2/fixture').exists()
    assert not (tmp_path/'artifacts/weather/research/weather_ai/phase2/fixture').exists()


def test_real_package_integrity_if_prepared():
    payload=ROOT/'.runtime/weather_ai_kaggle/phase2_upload_v5_20261122/payload'
    if not payload.exists(): pytest.skip('Run packaging first to verify the real prepared payload')
    result=p.verify_dataset(payload)
    assert result['configuration_count']==45 and result['window_rows']==193860 and result['complete_states']==13247


def test_resume_uses_saved_trial_without_fitting(tmp_path,monkeypatch):
    from training.weather_ai_baseline import experiment as e
    monkeypatch.setattr(e,'require_kaggle',lambda:None)
    monkeypatch.setattr(e.lgb,'train',lambda *a,**k:pytest.fail('Local fit forbidden'))
    trial=tmp_path/'trials/fixture'; trial.mkdir(parents=True)
    (trial/'model.txt').write_text('software fixture, no trained model')
    contract=dict(params={'seed':1},rounds=2,patience=0,mean=0.,scale=1.,features=['fixture'])
    e.dump(trial/'config.json',contract)
    record=dict(artifact='trials/fixture/model.txt',artifact_sha256=e.sha256(trial/'model.txt'),status='SUCCESS')
    e.dump(trial/'result.json',record)
    a=np.array([1.])
    assert e.fit_head(tmp_path,'fixture',{'seed':1},a,a,a,a,0.,1.,['fixture'],2,0)==record
    with pytest.raises(ValueError,match='checkpoint mismatch'):
        e.fit_head(tmp_path,'fixture',{'seed':2},a,a,a,a,0.,1.,['fixture'],2,0)


def test_planned_slice_pause_before_any_new_fit(tmp_path,monkeypatch):
    from training.weather_ai_baseline import experiment as e
    monkeypatch.setattr(e,'require_kaggle',lambda:None)
    monkeypatch.setattr(e,'NEW_HEADS',14); monkeypatch.setattr(e,'MAX_NEW_HEADS',14)
    a=np.array([1.])
    with pytest.raises(e.CheckpointPause): e.fit_head(tmp_path,'fixture',{},a,a,a,a,0.,1.,[],2,0)
    assert not list(tmp_path.iterdir())


def test_completed_label_without_required_artifacts_is_rejected(tmp_path):
    p.write(tmp_path/'experiment_manifest.json',dict(status='KAGGLE_EXPERIMENT_COMPLETED',experiment_id='fixture',
         dataset_version=p.DATASET,dataset_manifest_sha256=p.DATA_HASH,files={},
         trusted_code_sha256=p.sha(ROOT/'training/weather_ai_baseline/experiment.py')))
    with pytest.raises(ValueError,match='Missing required'): p.validate_results(tmp_path,ROOT,smoke_test=False)


def test_wrong_dataset_pin_is_rejected_before_import(tmp_path):
    p.write(tmp_path/'experiment_manifest.json',dict(status='KAGGLE_EXPERIMENT_COMPLETED',experiment_id='fixture',
         dataset_version='unverified',dataset_manifest_sha256=p.DATA_HASH))
    with pytest.raises(ValueError,match='incompatible'): p.validate_results(tmp_path,ROOT,smoke_test=False)


@pytest.mark.parametrize('python_version,numpy_version,pandas_version',[
    ('3.10','1.26.4','2.1.4'),('3.12','1.26.4','2.1.4'),('3.13','2.2.6','2.2.3')])
def test_runtime_requirements_select_python_compatible_profile(python_version,numpy_version,pandas_version):
    from packaging.requirements import Requirement
    from packaging.markers import default_environment
    env=default_environment(); env.update(python_version=python_version,python_full_version=python_version+'.0')
    lines=(ROOT/'kaggle/weather_ai/phase2/requirements_kaggle.txt').read_text().splitlines()
    active=[r for line in lines if line.strip() and not line.startswith('#')
            for r in [Requirement(line)] if r.marker is None or r.marker.evaluate(env)]
    assert [str(r.specifier) for r in active if r.name=='numpy']==['=='+numpy_version]
    assert [str(r.specifier) for r in active if r.name=='pandas']==['=='+pandas_version]
    assert len(active)==11
    assert [str(r.specifier) for r in active if r.name=='wrapt']==['==1.17.3']


def test_dependency_install_is_guarded_on_local(tmp_path):
    with pytest.raises(RuntimeError,match='Kaggle execution required'):
        p.prepare_runtime('numpy==2.2.6',tmp_path)
    assert not list(tmp_path.iterdir())


def test_runtime_uses_isolated_venv_binary_only_and_fresh_probe(tmp_path,monkeypatch):
    import venv
    from types import SimpleNamespace
    is_dir=Path.is_dir; relative=Path.is_relative_to
    monkeypatch.setenv('KAGGLE_KERNEL_RUN_TYPE','unit-test-runtime-fixture')
    monkeypatch.setenv('PYTHONPATH','untrusted-kernel-package-path')
    monkeypatch.setenv('MPLBACKEND','module://matplotlib_inline.backend_inline')
    monkeypatch.setattr(Path,'is_dir',lambda self:True if self.as_posix().endswith('/kaggle/input') else is_dir(self))
    monkeypatch.setattr(Path,'is_relative_to',lambda self,other:True if Path(other).as_posix().endswith('/kaggle/working') else relative(self,other))
    creates=[]; calls=[]
    class FakeBuilder:
        def __init__(self,**kwargs): creates.append(kwargs)
        def create(self,path): Path(path).mkdir(exist_ok=True)
    monkeypatch.setattr(venv,'EnvBuilder',FakeBuilder)
    def fake_run(command,**kwargs):
        assert 'PYTHONPATH' not in kwargs['env']
        assert kwargs['env']['MPLBACKEND']=='Agg'
        assert kwargs['env']['MPLCONFIGDIR']==str(tmp_path.resolve()/'matplotlib')
        calls.append(command); kwargs['stdout'].write('fixture command output\n')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(p.subprocess,'run',fake_run)
    python=p.prepare_runtime('numpy==2.2.6',tmp_path)
    assert creates==[{'with_pip':False,'system_site_packages':False}]
    assert '--only-binary=:all:' in calls[0] and '--python' in calls[0] and '-r' in calls[0]
    assert calls[1][-1]=='check'
    assert calls[2][:3]==[str(python),'-I','-c']
    assert 'import numpy,pandas,pyarrow,lightgbm' in calls[2][3]
    assert 'eccodes,wrapt' in calls[2][3] and "get_backend().lower()=='agg'" in calls[2][3]
    assert p.read(tmp_path/'runtime_ready.json')['isolation']=='venv; system_site_packages=false'
    calls.clear(); p.prepare_runtime('numpy==2.2.6',tmp_path,allow_install=False)
    assert len(calls)==2  # pip check and import probe; no second installation
    with pytest.raises(ValueError,match='Runtime lock differs'):
        p.prepare_runtime('numpy==2.1.0',tmp_path)
    # Python can log a sitecustomize failure but still exit 0. It must not be
    # accepted as a clean runtime; reproduce that observed startup behavior.
    (tmp_path/'runtime_ready.json').unlink()
    def startup_warning(command,**kwargs):
        kwargs['stdout'].write('Error in sitecustomize: missing startup dependency\n' if '-I' in command else 'fixture\n')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(p.subprocess,'run',startup_warning)
    with pytest.raises(RuntimeError,match='Error in sitecustomize'):
        p.prepare_runtime('numpy==2.2.6',tmp_path)
    assert not (tmp_path/'runtime_ready.json').exists()


def test_notebook_keeps_scientific_dependencies_in_worker():
    nb=p.read(ROOT/'kaggle/weather_ai/phase2/weather_ai_phase2.ipynb')
    source='\n'.join(''.join(c['source']) for c in nb['cells'] if c['cell_type']=='code')
    tree=ast.parse(source)
    scientific={'numpy','pandas','lightgbm','matplotlib','scipy','pyarrow','eccodes'}
    for node in ast.walk(tree):
        if isinstance(node,ast.Import): assert not any(a.name.split('.')[0] in scientific for a in node.names)
        if isinstance(node,ast.ImportFrom): assert (node.module or '').split('.')[0] not in scientific
    assert 'bootstrap.prepare_runtime' in source
    assert "'-I','-u','-c'" in source and 'run_worker' in source
    assert 'env=bootstrap.worker_environment(RUNTIME)' in source


def test_worker_environment_keeps_kernel_unchanged_and_forces_agg(tmp_path):
    parent=dict(MPLBACKEND='module://matplotlib_inline.backend_inline',PYTHONPATH='kernel-packages',
                PYTHONHOME='kernel-home',KAGGLE_KERNEL_RUN_TYPE='Interactive',OMP_NUM_THREADS='64')
    original=parent.copy(); child=p.worker_environment(tmp_path,parent)
    assert parent==original
    assert child['MPLBACKEND']=='Agg' and child['OMP_NUM_THREADS']=='4'
    assert 'PYTHONPATH' not in child and 'PYTHONHOME' not in child
    assert child['KAGGLE_KERNEL_RUN_TYPE']=='Interactive'


def test_real_headless_import_probe_no_fit_no_render(tmp_path):
    import subprocess
    env=p.worker_environment(tmp_path,{**__import__('os').environ,'MPLBACKEND':'module://matplotlib_inline.backend_inline'})
    # Local dependencies span system/user sites. Test a fresh interpreter with
    # this known local dependency set; this is not a Kaggle-venv install test.
    sites=[s for s in sys.path if s and ('site-packages' in s or 'dist-packages' in s)]
    probe="import sys;sys.path.extend("+repr(sites)+");import lightgbm,matplotlib;assert matplotlib.get_backend().lower()=='agg';print(matplotlib.get_backend())"
    result=subprocess.run([sys.executable,'-I','-c',
        probe],
        env=env,capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stderr
    assert result.stdout.strip().lower()=='agg'

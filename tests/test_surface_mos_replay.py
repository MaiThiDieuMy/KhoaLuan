"""MOS replay prerequisite fixtures; no local real model deserialization/fit."""
from datetime import datetime,timezone
from pathlib import Path
import json

import numpy as np
import pandas as pd
import pytest
from training.weather_ai_surface import mos_replay as m

ORIGIN=datetime(2024,1,16,tzinfo=timezone.utc)
ROOT=Path(__file__).resolve().parents[1]
RELEASE=ROOT/'data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46'
ADAPTER=ROOT/'pipelines/weather/candidate_inference.py'


def raw_rows():
    features={k:1. for k in m.BASE_FEATURES}
    features.update(feature_2t=300.,feature_2d=290.,feature_tp=2.,feature_ssr=1000.,feature_str=-100.,feature_sp=100000.)
    return pd.DataFrame([dict(run_time_utc=ORIGIN,valid_time_utc=pd.Timestamp(ORIGIN)+pd.Timedelta(hours=lead),lead_time_hours=lead,
        latitude=lat,longitude=109.,target=target,tigge_value=features['feature_'+target],**features,
        era5_value=99999.,target_error=-99999.) for lat in [14.,14.25] for lead in [6,12] for target in m.f.TARGETS])


def test_exact_whole_issue_input_projection_and_signed_STR():
    issue=m.prepare_issue(raw_rows(),origin=ORIGIN)
    assert len(issue.input_frame)==28 and issue.diagnostics['known_predictor_states']==4
    assert list(issue.input_frame.columns)==list(m.SOURCE_COLUMNS)
    assert 'era5_value' not in issue.input_frame and 'target_error' not in issue.input_frame
    assert (issue.input_frame.loc[issue.input_frame.target=='str','tigge_value']==-100).all()
    assert issue.diagnostics['missing_predictor_states']==1076


def test_observation_changes_never_affect_inference_inputs():
    raw=raw_rows();first=m.prepare_issue(raw,origin=ORIGIN)
    raw['era5_value']=-123456.;raw['target_error']=999999.
    second=m.prepare_issue(raw,origin=ORIGIN)
    pd.testing.assert_frame_equal(first.input_frame,second.input_frame)


def test_context_inference_rows_do_not_expand_emitted_original_case_support():
    raw=raw_rows();raw=raw.drop(raw.index[raw.target=='2t'])
    issue=m.prepare_issue(raw,origin=ORIGIN)
    assert len(issue.input_frame)==28 and len(issue.original_keys)==24
    assert issue.diagnostics['reconstructed_inference_rows']==4 and not issue.diagnostics['observations_created']
    def predictor(frame):
        assert len(frame)==28 and (frame.target=='2t').sum()==4
        result=frame[[*m.KEYS,'target']].copy();result['corrected_value']=42.;return result.iloc[::-1]
    output=m.replay_issue(issue,predictor)
    assert len(output)==24 and '2t' not in set(output.target) and (output.corrected_value==42).all()


@pytest.mark.parametrize('mutation,reason',[
    ('duplicate','Duplicate'),('issue','Mixed/future'),('valid','valid_time'),('grid','exact18grid'),
    ('lead','Exact6'),('raw','unit/value'),('nonfinite','nonfinite'),('conflict','Conflicting')])
def test_malformed_native_input_fails_closed(mutation,reason):
    raw=raw_rows()
    if mutation=='duplicate':raw=pd.concat([raw,raw.iloc[:1]],ignore_index=True)
    elif mutation=='issue':raw.loc[0,'run_time_utc']=pd.Timestamp(ORIGIN)+pd.Timedelta(days=1)
    elif mutation=='valid':raw.loc[0,'valid_time_utc']=pd.Timestamp(ORIGIN)
    elif mutation=='grid':raw.loc[0,'latitude']=14.000001
    elif mutation=='lead':raw['lead_time_hours']=raw.lead_time_hours.astype(float);raw.loc[0,'lead_time_hours']=6.5
    elif mutation=='raw':raw.loc[0,'tigge_value']+=1
    elif mutation=='nonfinite':raw.loc[0,'feature_tcw']=np.nan
    else:raw.loc[0,'feature_tcw']=2
    with pytest.raises(ValueError,match=reason):m.prepare_issue(raw,origin=ORIGIN)


def test_predictor_cannot_change_context_support_or_emit_nan():
    issue=m.prepare_issue(raw_rows(),origin=ORIGIN)
    def missing(frame):
        result=frame[[*m.KEYS,'target']].copy();result['corrected_value']=1.;return result.iloc[1:]
    with pytest.raises(ValueError,match='changed replay context'):m.replay_issue(issue,missing)
    def nonfinite(frame):
        result=frame[[*m.KEYS,'target']].copy();result['corrected_value']=np.nan;return result
    with pytest.raises(ValueError,match='Nonfinite replay'):m.replay_issue(issue,nonfinite)


def test_source_columns_match_current_native_adapter_contract():
    from pipelines.weather import candidate_inference as c
    assert list(m.BASE_FEATURES)==c.BASE_FEATURES


def test_local_guard_before_any_real_model_or_file_access(monkeypatch):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError,match='only on Kaggle'):m.load_corrector('ABSENT',expected_manifest_sha256='a'*64,expected_adapter_sha256='b'*64)
    with pytest.raises(RuntimeError,match='only on Kaggle'):m.run('ABSENT','NO_OUTPUT',expected_input_sha256='c'*64)


def test_pinned_release_metadata_binding_no_model_load(monkeypatch):
    import joblib
    monkeypatch.setattr(joblib,'load',lambda *a,**k:pytest.fail('No model deserialization in metadata check'))
    result=m.release_binding(RELEASE,expected_manifest_sha256=m.sha(RELEASE/'release_manifest.json'),adapter_path=ADAPTER,expected_adapter_sha256=m.sha(ADAPTER))
    assert result['sklearn_version']=='1.6.1' and result['base_features']==41 and result['occurrence_features']==59
    assert not result['adapter_matches_packaged_source'] and result['historical_prediction_generation']=='NOT_AVAILABLE'
    with pytest.raises(ValueError,match='Pinned release'):m.release_binding(RELEASE,expected_manifest_sha256='0'*64,adapter_path=ADAPTER,expected_adapter_sha256=m.sha(ADAPTER))


def test_wrong_native_runtime_rejected_before_pickle(monkeypatch):
    import sklearn,joblib
    monkeypatch.setattr(m,'require_kaggle',lambda:None)  # Software boundary test only, never load a model.
    monkeypatch.setattr(sklearn,'__version__','UNSUPPORTED_SOFTWARE_FIXTURE')
    monkeypatch.setattr(joblib,'load',lambda *a,**k:pytest.fail('Wrong runtime must fail BEFORE deserialization'))
    with pytest.raises(RuntimeError,match='Exact release scikit-learn'):m.load_corrector(RELEASE,
        expected_manifest_sha256=m.sha(RELEASE/'release_manifest.json'),expected_adapter_sha256=m.sha(ADAPTER))


@pytest.fixture
def tiny_worker(tmp_path,monkeypatch):
    """Injected predictor, two small artificial issues; zero native model loads."""
    from training.weather_ai_surface import final_benchmark as b
    from types import SimpleNamespace
    import psutil
    root=tmp_path/'input';root.mkdir()
    rows=raw_rows();later=raw_rows();later['run_time_utc']+=pd.Timedelta(days=1);later['valid_time_utc']+=pd.Timedelta(days=1)
    pd.concat([rows,later],ignore_index=True).to_parquet(root/'gold.parquet',index=False)
    h=int(ORIGIN.timestamp()//3600)+np.array([0,24],dtype=np.int64)
    np.save(root/'origins.npy',h);np.save(root/'reference.npy',np.ones((2,60,7,18),dtype=np.float64))
    (root/'requirements.txt').write_text('scikit-learn==1.6.1\nnumpy==1.26.4; python_version < "3.13"\nnumpy==2.2.6; python_version >= "3.13"\n')
    meta=dict(origins='origins.npy',reference='reference.npy',gold=['gold.parquet'])
    doc=dict(version=m.VERSION,worker_sha256=m.sha(m.__file__),roles={'diagnostic_2024':meta,'historical_exploratory_2025_2026':meta},
        release_manifest_sha256='a'*64,adapter_sha256='b'*64,files={p.name:m.sha(p) for p in root.iterdir()})
    (root/'mos_input_manifest.json').write_text(json.dumps(doc))
    binding=dict(release_id='SOFTWARE_FIXTURE_NOT_PRODUCTION',historical_prediction_generation='NOT_AVAILABLE')
    monkeypatch.setattr(m,'require_kaggle',lambda:None)
    monkeypatch.setattr(m,'verify_input',lambda *a:(doc,binding))
    monkeypatch.setattr(b,'role_axis',lambda *a:None)
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=64*1024**3))
    actual_disk=m.shutil.disk_usage
    monkeypatch.setattr(m.shutil,'disk_usage',lambda p:SimpleNamespace(free=max(actual_disk(p).free,64*1024**3)))
    called=[]
    class FixturePredictor:
        def predict(self,frame):
            assert 'era5_value' not in frame and 'target_error' not in frame
            called.append(len(frame));result=frame[[*m.KEYS,'target']].copy();result['corrected_value']=frame.tigge_value.to_numpy()+.25;return result
    monkeypatch.setattr(m,'load_corrector',lambda *a,**k:(FixturePredictor(),binding))
    return root,tmp_path/'output',doc,called


def test_tiny_worker_records_new_generation_not_historical_provenance(tiny_worker):
    root,out,doc,called=tiny_worker
    result=m.run(root,out,expected_input_sha256=m.sha(root/'mos_input_manifest.json'))
    assert result['fixture_values']==56 and result['model_fit'] is False and len(called)==6
    for role in doc['roles']:
        receipt=json.loads((out/role/'generation_receipt.json').read_text())
        assert receipt['historical_predictions_reproduced'] is False and receipt['deployed_production_code_verified'] is False
        assert receipt['prediction_sha256']==m.sha(out/role/'prediction.npy')
        values=np.load(out/role/'prediction.npy',allow_pickle=False)
        assert np.isfinite(values).sum()==56 and values.shape==(2,60,7,18)
    assert not (out/'RUN_INCOMPLETE').exists()


def test_pause_resume_committed_slice_and_immutable_export(tiny_worker,tmp_path):
    from pipelines.weather import surface_artifacts as a
    root,out,doc,called=tiny_worker;pin=m.sha(root/'mos_input_manifest.json')
    with pytest.raises(m.ReplayPaused):m.run(root,out,expected_input_sha256=pin,max_new_origins=1)
    assert len(called)==2 and (out/'RUN_INCOMPLETE').exists()
    committed={p.name:m.sha(p) for p in (out/'commits').iterdir()}
    archive=tmp_path/'checkpoint.zip';manifest=root/'mos_input_manifest.json'
    a.checkpoint(out,archive,input_manifest=manifest,config=manifest)
    restored=tmp_path/'restored'
    a.restore_checkpoint(archive,restored,input_manifest=manifest,config=manifest)
    result=m.run(root,restored,expected_input_sha256=pin)
    assert result['fixture_values']==56 and len(called)==6
    assert all(m.sha(restored/'commits'/name)==h for name,h in committed.items())
    assert m.run(root,restored,expected_input_sha256=pin)['status']=='MOS_REPLAY_ALREADY_COMMITTED'
    assert len(called)==6
    exported=tmp_path/'results.zip';first=m.package(restored,exported,expected_input_sha256=pin)
    assert m.package(restored,exported,expected_input_sha256=pin)['sha256']==first['sha256']
    runtime=json.loads((restored/'runtime.json').read_text())
    assert runtime['recorded_worker_seconds']>=runtime['final_invocation_seconds']


@pytest.mark.parametrize('mutation',['slice','fixture','input'])
def test_resume_rejects_changed_committed_payload(tiny_worker,mutation):
    root,out,doc,called=tiny_worker;pin=m.sha(root/'mos_input_manifest.json')
    with pytest.raises(m.ReplayPaused):m.run(root,out,expected_input_sha256=pin,max_new_origins=1)
    if mutation=='slice':
        array=np.load(out/'diagnostic_2024/prediction.npy',mmap_mode='r+');array[0,0,0,0]=123;array.flush();array._mmap.close()
    elif mutation=='fixture':next(out.glob('fixture_*/expected.parquet')).write_bytes(b'changed')
    else:
        p=out/'preflight.json';r=json.loads(p.read_text());r['input_sha256']='d'*64;p.write_text(json.dumps(r))
    with pytest.raises(ValueError,match='changed|different'):m.run(root,out,expected_input_sha256=pin)
    assert len(called)==2


def test_zero_budget_and_exclusive_lease(tiny_worker):
    root,out,doc,called=tiny_worker;pin=m.sha(root/'mos_input_manifest.json')
    with m._lease(out):
        with pytest.raises(FileExistsError):m.run(root,out,expected_input_sha256=pin)
        assert (out.parent/('.'+out.name+'.mos.lock')).exists()
    with pytest.raises(m.ReplayPaused):m.run(root,out,expected_input_sha256=pin,max_new_origins=0)
    assert not called and len(list((out/'commits').iterdir()))==0


def test_naive_native_timestamps_rejected():
    raw=raw_rows();raw['run_time_utc']=raw.run_time_utc.dt.tz_localize(None)
    with pytest.raises(ValueError,match='timezone-aware'):m.prepare_issue(raw,origin=ORIGIN)


def test_runtime_package_omits_only_nonruntime_release_members(tmp_path,monkeypatch):
    import shutil,joblib
    monkeypatch.setattr(joblib,'load',lambda *a,**k:pytest.fail('Metadata checks must never deserialize'))
    release=tmp_path/'release';release.mkdir();manifest=json.loads((RELEASE/'release_manifest.json').read_text())
    shutil.copyfile(RELEASE/'release_manifest.json',release/'release_manifest.json')
    for name in set(manifest['files'])-{'smoke_training_rows.parquet','candidate_inference.py'}:shutil.copyfile(RELEASE/name,release/name)
    args=dict(expected_manifest_sha256=m.sha(RELEASE/'release_manifest.json'),adapter_path=ADAPTER,expected_adapter_sha256=m.sha(ADAPTER),runtime_payload_only=True)
    binding=m.release_binding(release,**args)
    assert binding['omitted_nonruntime_members']==['candidate_inference.py','smoke_training_rows.parquet']
    (release/'continuous_calibration.json').unlink()
    with pytest.raises(FileNotFoundError):m.release_binding(release,**args)


@pytest.mark.parametrize('mutation',[None,'label','naive','month','worker'])
def test_sealed_input_header_and_code_contract(tmp_path,monkeypatch,mutation):
    import shutil,joblib
    monkeypatch.setattr(joblib,'load',lambda *a,**k:pytest.fail('No model load in input QC'))
    root=tmp_path/'input';(root/'release').mkdir(parents=True);(root/'pipelines/weather').mkdir(parents=True)
    manifest=json.loads((RELEASE/'release_manifest.json').read_text())
    for name in ['release_manifest.json',*(set(manifest['files'])-{'smoke_training_rows.parquet','candidate_inference.py'})]:shutil.copyfile(RELEASE/name,root/'release'/name)
    shutil.copyfile(ADAPTER,root/'pipelines/weather/candidate_inference.py')
    (root/'configured_release.json').write_text(json.dumps(dict(model_version=manifest['release_id'])))
    frame=raw_rows().loc[:,list(m.SOURCE_COLUMNS)]
    if mutation=='label':frame['era5_value']=99999.
    if mutation=='naive':frame['run_time_utc']=frame.run_time_utc.dt.tz_localize(None)
    frame.to_parquet(root/'gold.parquet',index=False)
    doc=dict(version=m.VERSION,worker_sha256=m.sha(m.__file__),release_manifest_sha256=m.sha(RELEASE/'release_manifest.json'),
        adapter_sha256=m.sha(ADAPTER),roles=dict(diagnostic_2024=dict(gold=['gold.parquet'],gold_by_month={'2024-01':'gold.parquet'})),
        files={p.relative_to(root).as_posix():m.sha(p) for p in root.rglob('*') if p.is_file()})
    if mutation=='month':doc['roles']['diagnostic_2024']['gold_by_month']['2024-01']='unbound.parquet'
    if mutation=='worker':doc['worker_sha256']='e'*64
    (root/'mos_input_manifest.json').write_text(json.dumps(doc));pin=m.sha(root/'mos_input_manifest.json')
    if mutation:
        with pytest.raises(ValueError):m.verify_input(root,pin)
    else:
        checked,binding=m.verify_input(root,pin)
        assert checked['files']==doc['files'] and len(binding['checked_members'])==9


def test_generated_notebook_compiles_and_pins_input(tmp_path):
    path=tmp_path/'new.ipynb';m._prepare_notebook(path,'a'*64,'b'*64)
    doc=json.loads(path.read_text());assert doc['nbformat']==4
    for i,cell in enumerate(doc['cells']):
        if cell['cell_type']=='code':compile(''.join(cell['source']),f'cell{i}','exec')
    text=path.read_text()
    assert 'materialize_input' not in text and 'weather_ai_mos_replay_workspace_v1' in text
    assert 'a'*64 in text and 'b'*64 in text and 'MAX_NEW_ORIGINS' in text


def reseal_software_mos_fixture(out):
    """Software transport fixtures ONLY. Never used on real research artifacts."""
    path=out/'experiment_manifest.json';doc=json.loads(path.read_text())
    doc['files']={p.relative_to(out).as_posix():m.sha(p) for p in out.rglob('*') if p.is_file() and p!=path}
    path.write_text(json.dumps(doc))


@pytest.fixture
def imported_mos_fixture(tiny_worker,monkeypatch):
    """Artificial two-origin worker plus explicitly artificial runtime log."""
    import joblib
    monkeypatch.setattr(joblib,'load',lambda *a,**k:pytest.fail('Trusted MOS acceptance must not deserialize any model'))
    root,out,doc,called=tiny_worker;pin=m.sha(root/'mos_input_manifest.json')
    m.run(root,out,expected_input_sha256=pin)
    setup=out/'runtime_setup';setup.mkdir()
    (setup/'runtime_ready.json').write_text(json.dumps(dict(requirements_sha256=m.sha(root/'requirements.txt'),python_minor=[3,13],isolation='venv; system_site_packages=false')))
    probe=dict(python='3.13.0 SOFTWARE_UNIT_FIXTURE_NOT_REAL_RUNTIME',prefix='/kaggle/working/SOFTWARE_FIXTURE/venv',base_prefix='/usr',
        executable='/kaggle/working/SOFTWARE_FIXTURE/venv/bin/python',matplotlib_backend='agg',packages={'scikit-learn':'1.6.1','numpy':'2.2.6'})
    (setup/'dependency_imports.json.log').write_text('["SOFTWARE_FIXTURE"]\n'+json.dumps(probe))
    (setup/'dependency_check.log').write_text('SOFTWARE_UNIT_FIXTURE\nNo broken requirements found.\n')
    reseal_software_mos_fixture(out)
    return root,out,pin,called


def test_trusted_mos_result_checks_all_masks_and_fixture_cache_without_inference(imported_mos_fixture):
    from pipelines.weather import surface_artifacts as a
    root,out,pin,called=imported_mos_fixture
    result=a.verify_mos_replay_folder(out,trusted_input_dir=root,expected_input_sha256=pin)
    assert result['fixture_values_compared']==56 and result['prediction_values_checked']==30240
    assert result['missing_target_values']==30128 and result['model_inference'] is False and len(called)==6
    assert result['native_runtime']['independent_local_model_reload'] is False
    assert result['operational_approval'] is False and result['historical_prediction_lineage_repaired'] is False


@pytest.mark.parametrize('mutation,reason',[
    ('filled_source_gap','support'),('reference','canonical'),('runtime','package'),('worker','source/worker'),
    ('receipt','receipt'),('fixture_value','numerical identity'),('fixture_input','DataFrame'),('weights','executable'),('extra_commit','extra/missing')])
def test_semantic_mos_tampering_rejected_even_after_transport_rehash(imported_mos_fixture,mutation,reason):
    from pipelines.weather import surface_artifacts as a
    root,out,pin,called=imported_mos_fixture;role='diagnostic_2024'
    if mutation=='filled_source_gap':
        path=out/role/'prediction.npy';p=np.load(path,mmap_mode='r+');p[0,59,0,0]=1.;p.flush();p._mmap.close()
        receipt=json.loads((out/role/'generation_receipt.json').read_text());receipt['prediction_sha256']=m.sha(path);(out/role/'generation_receipt.json').write_text(json.dumps(receipt))
    elif mutation=='reference':
        p=np.load(out/role/'reference.npy',mmap_mode='r+');p[0,0,0,0]=5.;p.flush();p._mmap.close()
    elif mutation=='runtime':
        path=out/'runtime_setup/dependency_imports.json.log';text=path.read_text().replace('"2.2.6"','"1.26.4"');path.write_text(text)
    elif mutation=='worker':(out/'worker_source.py').write_text('raise RuntimeError("NEVER_EXECUTE_RESULT_CODE")')
    elif mutation=='receipt':
        path=out/role/'generation_receipt.json';r=json.loads(path.read_text());r['deployed_production_code_verified']=True;path.write_text(json.dumps(r))
    elif mutation in {'fixture_input','fixture_value'}:
        records=json.loads((out/'replay_fixture.json').read_text());record=records[0];hour=record['origin_hour']
        leaf='inputs.parquet' if mutation=='fixture_input' else 'expected.parquet';key='inputs_sha256' if mutation=='fixture_input' else 'expected_sha256'
        path=out/f'fixture_{hour}'/leaf;frame=pd.read_parquet(path);frame.loc[0,'feature_2t' if mutation=='fixture_input' else 'corrected_value']+=1;frame.to_parquet(path,index=False)
        record[key]=m.sha(path);(out/'replay_fixture.json').write_text(json.dumps(records))
        commit_path=out/'commits'/f'{role}_{hour}.json';commit=json.loads(commit_path.read_text());commit['fixture']=record;commit['fixture_files'][f'fixture_{hour}/'+leaf]=m.sha(path);commit_path.write_text(json.dumps(commit))
        for name in ['diagnostic_2024','historical_exploratory_2025_2026']:
            receipt_path=out/name/'generation_receipt.json';receipt=json.loads(receipt_path.read_text());receipt['replay_fixture_sha256']=m.sha(out/'replay_fixture.json');receipt_path.write_text(json.dumps(receipt))
    elif mutation=='weights':(out/'untrusted.joblib').write_bytes(b'NOT_REAL_MODEL_NEVER_DESERIALIZE')
    else:(out/'commits/extra.json').write_text('{}')
    reseal_software_mos_fixture(out)
    with pytest.raises((ValueError,AssertionError),match=reason):a.verify_mos_replay_folder(out,trusted_input_dir=root,expected_input_sha256=pin)
    assert len(called)==6


def test_mos_safe_zip_import_default_dry_run_official_version_cleanup(imported_mos_fixture,tmp_path,monkeypatch):
    from pipelines.weather import surface_artifacts as a
    root,out,pin,called=imported_mos_fixture
    archive=tmp_path/'result.zip';meta=m.package(out,archive,expected_input_sha256=pin)
    monkeypatch.setattr(a,'ROOT',tmp_path/'SOFTWARE_FIXTURE_REPOSITORY')
    dry=a.import_mos_replay_result(archive,archive.with_suffix('.checksum.json'),trusted_input_dir=root,expected_input_sha256=pin)
    assert dry['imported'] is False and dry['production_guard']=='PASS'
    assert dry['cleanup']=='PASS'
    assert list((a.ROOT/'.runtime/weather_ai_mos_import').iterdir())==[]
    destination=a.ROOT/'reports/weather_ai/mos_replay_runs/SOFTWARE_FIXTURE_NOT_RESEARCH_RESULT'
    result=a.import_mos_replay_result(archive,archive.with_suffix('.checksum.json'),trusted_input_dir=root,expected_input_sha256=pin,destination=destination,dry_run=False)
    assert result['imported'] and (destination/'import_receipt.json').exists()
    assert list((a.ROOT/'.runtime/weather_ai_mos_import').iterdir())==[]
    with pytest.raises(FileExistsError):a.import_mos_replay_result(archive,archive.with_suffix('.checksum.json'),trusted_input_dir=root,expected_input_sha256=pin,destination=destination,dry_run=False)
    assert len(called)==6


def test_failed_semantic_archive_import_cleans_up_and_creates_no_acceptance(imported_mos_fixture,tmp_path,monkeypatch):
    from pipelines.weather import surface_artifacts as a
    root,out,pin,called=imported_mos_fixture
    path=out/'runtime_setup/dependency_imports.json.log';path.write_text(path.read_text().replace('"1.6.1"','"1.7.2"'))
    reseal_software_mos_fixture(out);archive=tmp_path/'invalid.zip';m.package(out,archive,expected_input_sha256=pin)
    monkeypatch.setattr(a,'ROOT',tmp_path/'SOFTWARE_FIXTURE_REPOSITORY')
    with pytest.raises(ValueError,match='package'):a.import_mos_replay_result(archive,archive.with_suffix('.checksum.json'),trusted_input_dir=root,expected_input_sha256=pin)
    assert list((a.ROOT/'.runtime/weather_ai_mos_import').iterdir())==[]
    assert not (a.ROOT/'reports/weather_ai/mos_replay_runs').exists()


def test_official_import_copy_failure_never_publishes_success(imported_mos_fixture,tmp_path,monkeypatch):
    from pipelines.weather import surface_artifacts as a
    root,out,pin,called=imported_mos_fixture;archive=tmp_path/'results.zip';m.package(out,archive,expected_input_sha256=pin)
    monkeypatch.setattr(a,'ROOT',tmp_path/'SOFTWARE_FIXTURE_REPOSITORY')
    destination=a.ROOT/'reports/weather_ai/mos_replay_runs/SOFTWARE_FIXTURE'
    def interrupted(source,dest):
        dest.mkdir();(dest/'copied_one_file.txt').write_text('Software fault injection; never a scientific artifact')
        raise OSError('INJECTED_COPY_FAILURE')
    monkeypatch.setattr(a.shutil,'copytree',interrupted)
    with pytest.raises(OSError,match='INJECTED'):a.import_mos_replay_result(archive,archive.with_suffix('.checksum.json'),trusted_input_dir=root,expected_input_sha256=pin,destination=destination,dry_run=False)
    assert not destination.exists()
    pending=list(destination.parent.glob('.SOFTWARE_FIXTURE.pending_*'));assert len(pending)==1
    assert (pending[0]/'FAILED_IMPORT.json').exists() and not (pending[0]/'import_receipt.json').exists()
    assert list((a.ROOT/'.runtime/weather_ai_mos_import').iterdir())==[]


def test_accepted_new_mos_receipt_binds_to_future_native_source_plan(imported_mos_fixture,tmp_path,monkeypatch,capsys):
    """Actual importer + source-record builder; all inputs are SOFTWARE fixtures."""
    from pipelines.weather import surface_artifacts as a
    from training.weather_ai_surface import final_benchmark as b
    import copy
    root,out,pin,called=imported_mos_fixture;archive=tmp_path/'results.zip';m.package(out,archive,expected_input_sha256=pin)
    monkeypatch.setattr(a,'ROOT',tmp_path/'SOFTWARE_FIXTURE_REPOSITORY')
    destination=a.ROOT/'reports/weather_ai/mos_replay_runs/SOFTWARE_FIXTURE'
    a.import_mos_replay_result(archive,archive.with_suffix('.checksum.json'),trusted_input_dir=root,expected_input_sha256=pin,destination=destination,dry_run=False)
    record=b.mos_native_stream(a.ROOT,destination,'diagnostic_2024',expected_import_receipt_sha256=m.sha(destination/'import_receipt.json'))
    assert record['kind']=='MOS' and record['model']=='MOS_V14' and record['origins']['format']=='npy'
    plan=dict(version='final_benchmark_native_sources_v1',role='diagnostic_2024',unit_contract_sha256=b.digest(b.unit_contract()),
        canonical_origins=record['origins'],canonical_reference=record['reference'],streams=[record])
    gate=b.source_plan_preflight(a.ROOT,plan)
    assert gate['source_streams']==1 and len(gate['missing'])==19 and gate['status']=='BLOCKED_MISSING_ACCEPTED_NATIVE_SOURCES'
    output=a.ROOT/'.runtime/new_MOS_source.json'
    monkeypatch.setattr(b.sys,'argv',['benchmark','mos-native-record','--root',str(a.ROOT),'--accepted-run',str(destination),'--role','diagnostic_2024',
        '--receipt-sha256',m.sha(destination/'import_receipt.json'),'--output',str(output)])
    b.main();assert json.loads(output.read_text())==record
    with pytest.raises(FileExistsError):b.main()
    capsys.readouterr()
    # A typed MOS receipt must NEVER authorize another model family.
    wrong=copy.deepcopy(plan);wrong['streams'][0]['model']='B2_selected';wrong['streams'][0]['kind']='AI'
    with pytest.raises(ValueError,match='not accepted'):b.source_plan_preflight(a.ROOT,wrong)
    receipt=json.loads((destination/'import_receipt.json').read_text());receipt['cleanup']='UNKNOWN'
    (destination/'import_receipt.json').write_text(json.dumps(receipt));plan['streams'][0]['upstream_import_receipt']['sha256']=m.sha(destination/'import_receipt.json')
    with pytest.raises(ValueError,match='guard/claim'):b.source_plan_preflight(a.ROOT,plan)


@pytest.mark.parametrize('mutation',['rows','schema','decoded_bytes','column_decoded_bytes'])
def test_mos_parquet_header_bounds_before_read_allocation(tmp_path,monkeypatch,mutation):
    from pipelines.weather import surface_artifacts as a
    import pyarrow as pa
    import pyarrow.parquet as pq
    from types import SimpleNamespace
    path=tmp_path/'fixture.parquet';pq.write_table(pa.table({'v':[1.]}),path)
    expected=pa.schema([pa.field('v',pa.float64())]);called=[]
    actual=pq.ParquetFile(path)
    group=SimpleNamespace(total_byte_size=33*2**20 if mutation=='decoded_bytes' else 16,num_columns=1,
        column=lambda i:SimpleNamespace(total_uncompressed_size=33*2**20 if mutation=='column_decoded_bytes' else 16))
    class HeaderOnly:
        metadata=SimpleNamespace(num_rows=999999999 if mutation=='rows' else 1,num_row_groups=1,row_group=lambda i:group)
        schema_arrow=pa.schema([pa.field('v',pa.string())]) if mutation=='schema' else expected
        def read(self):pytest.fail('Invalid footer must fail BEFORE allocation/decode')
        def close(self):called.append('closed')
    actual.close();monkeypatch.setattr(pq,'ParquetFile',lambda p:HeaderOnly())
    with pytest.raises(ValueError,match='bound'):a.bounded_mos_fixture_frame(path,expected_rows=1,expected_schema=expected)
    assert called==['closed']

"""Local packaging/notebook checks, not a Kaggle scientific execution."""
import json
from pathlib import Path
import zipfile
import pytest
from pipelines.weather import surface_artifacts as a

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'kaggle/weather_ai/seven_target_probabilistic/v1'


def test_sealed_notebook_version_paths_and_pause_export():
    nb=json.loads((FOLDER/'weather_ai_seven_target.ipynb').read_text(encoding='utf-8'))
    source='\n'.join(''.join(c['source']) for c in nb['cells'] if c['cell_type']=='code')
    for cell in nb['cells']:
        if cell['cell_type']=='code':compile(''.join(cell['source']),'seven_target_notebook','exec')
    assert a.sha(FOLDER/'extension_manifest.json') in source
    assert "manifest['handoff_version']==1" in source and 'SURFACE_SEVEN_TARGET_QUANTILE' in source
    assert 'materialize_input' not in source and 'bootstrap.prepare_runtime' in source
    assert "if rc==75:" in source and "worker('checkpoint')" in source and "raise RuntimeError('PAUSED" in source
    assert "if not OUT.exists():worker('restore'" in source
    assert "worker('reproduce')" in source and "worker('package')" in source


def test_input_manifest_control_budget_and_no_secrets_or_raw_acquisition():
    cfg=json.loads((FOLDER/'extension_config.json').read_text(encoding='utf-8'))
    manifest=json.loads((FOLDER/'extension_manifest.json').read_text(encoding='utf-8'))
    assert cfg['scientific_fits']==72 and cfg['execution_ready'] is True
    assert cfg['bootstrap']['replicates']==2000 and cfg['bootstrap']['block_days']==[30,60]
    assert cfg['resources']['ram_gib']==8 and cfg['resources']['threads']==4
    names=manifest['files'];assert 'local_bindings.json' not in names
    assert all(not Path(p).name.startswith('.env') and Path(p).suffix.lower() not in {'.grib','.grib2','.nc','.pkl','.pickle'} for p in names)
    assert all('tigge' not in p.lower() and 'gold' not in p.lower() for p in names)
    assert 'inputs/canonical/states.npy' in names and 'inputs/fold_origin_indices.parquet' in names
    assert sum(p.endswith('/quantiles_adjusted.npy') for p in names)==4
    assert manifest['files']['extension_config.json']==a.sha(FOLDER/'extension_config.json')


def test_local_upload_archive_matches_exact_manifest():
    path=ROOT/'.runtime/weather_ai_surface18/seven_target_quantile_v1_20261124_input.zip'
    if not path.exists():pytest.skip('Local generated weather-data archive is not committed')
    manifest=a.preflight_archive(path,manifest_name='extension_manifest.json',max_bytes=2*2**30)
    assert manifest['phase']=='SURFACE_SEVEN_TARGET_QUANTILE'
    with zipfile.ZipFile(path) as archive:
        assert 'local_bindings.json' not in archive.namelist()
        assert archive.read('extension_manifest.json')==(FOLDER/'extension_manifest.json').read_bytes()


def test_surface_official_import_receipt_does_not_duplicate_status(tmp_path,monkeypatch):
    """Regression for the shared official-import receipt construction bug only."""
    monkeypatch.setattr(a,'ROOT',tmp_path)
    monkeypatch.setattr(a,'verify_result_folder',lambda *args,**kw:dict(status='SOFTWARE_FIXTURE_VERIFIED',fixture_values=0))
    archive=tmp_path/'fixture.zip';content=b'software fixture only'
    m=dict(files={'fixture.txt':__import__('hashlib').sha256(content).hexdigest()})
    with zipfile.ZipFile(archive,'w') as z:z.writestr('fixture.txt',content);z.writestr('experiment_manifest.json',json.dumps(m))
    pin=tmp_path/'pin.json';a.write(pin,dict(sha256=a.sha(archive),bytes=archive.stat().st_size))
    destination=tmp_path/'reports/weather_ai/surface_runs/software_fixture_only'
    result=a.import_result(archive,pin,trusted_input_dir=tmp_path,canonical=tmp_path,destination=destination,dry_run=False)
    assert result['status']=='RESULTS_IMPORTED_STRUCTURAL_AND_SMALL_FIXTURE_VERIFIED'
    assert result['imported'] and (destination/'import_receipt.json').is_file()

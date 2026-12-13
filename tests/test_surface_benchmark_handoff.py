"""Synthetic bridge/transport regression cases; no actual forecast evaluation."""
import copy
import json
from pathlib import Path
import zipfile

import numpy as np
import pytest
from training.weather_ai_surface import benchmark_handoff as h
from training.weather_ai_surface import final_benchmark as b
from test_surface_final_benchmark import native_source_fixture


def test_surface_external_authority_roundtrip(native_source_fixture,tmp_path,monkeypatch):
    from pipelines.weather import surface_artifacts as a
    root,path,plan=native_source_fixture
    stream=next(s for s in plan['streams'] if s['model']=='Surface_L4_own')
    # Explicit artificial metadata, not a real1404-origin result or approval.
    origin_hash=b.hashlib.sha256(np.load(root/'native_origins.npy').astype('<i8').tobytes()).hexdigest()
    row=dict(split='validation',origins=1404,reference_sha256=stream['reference']['sha256'],origin_hours_sha256=origin_hash)
    import pandas as pd
    pd.DataFrame([row]).to_csv(root/'cohort.csv',index=False)
    item=lambda name,**extra:dict(path=name,sha256=b.sha(root/name),**extra)
    original=json.loads((root/'manifest.json').read_text())
    surface={'files':{k:v for k,v in original['files'].items() if k!='native_reference.npy'}}
    surface['files']['cohort.csv']=b.sha(root/'cohort.csv')
    (root/'surface_manifest.json').write_text(json.dumps(surface))
    receipt=dict(status='RESULTS_IMPORTED_STRUCTURAL_AND_SMALL_FIXTURE_VERIFIED',imported=True,trusted_architecture_only=True,
        operational_approval=False,full_metric_recomputation=False,fixture_values=7560,cohorts=dict(validation=1404,test=2124),source_manifest_sha256=b.sha(root/'surface_manifest.json'))
    (root/'surface_receipt.json').write_text(json.dumps(receipt))
    stream.update(external_reference=True,native_split='validation',upstream_manifest=item('surface_manifest.json'),upstream_import_receipt=item('surface_receipt.json'),
        reference_manifest=item('manifest.json'),reference_import_receipt=item('receipt.json'),surface_cohort_bindings=item('cohort.csv',manifest_member='cohort.csv'))
    plan['canonical_authority']=dict(reference=stream['reference'],origins=stream['origins'],
        upstream_manifest=item('manifest.json'),upstream_import_receipt=item('receipt.json'))
    path.write_text(json.dumps(plan));assert b.source_plan_preflight(root,plan)['missing']==[]
    monkeypatch.setattr(b,'require_kaggle',lambda:None)  # Explicitly tiny synthetic8-origin input only.
    monkeypatch.setattr(b,'role_axis',lambda hours,role:b.origin_axis(hours))
    normalized=tmp_path/'normalized'
    b.stage_sources(root,path,normalized,expected_plan_sha256=b.sha(path))
    result=a.verify_final_normalized_folder(normalized,native_root=root,native_plan=path,expected_plan_sha256=b.sha(path))
    assert result['streams']==20 and result['origins']==2
    # Original receipt/manifest bytes were never rewritten by normalization.
    assert b.sha(root/'surface_manifest.json')==receipt['source_manifest_sha256']
    bad=copy.deepcopy(stream);bad['model']='MOS_V14';bad['kind']='MOS'
    with pytest.raises(ValueError,match='restricted'):b._native_acceptance(bad,receipt,root/'surface_manifest.json')
    pd.DataFrame([{**row,'reference_sha256':'a'*64}]).to_csv(root/'cohort.csv',index=False)
    stream['surface_cohort_bindings']['sha256']=b.sha(root/'cohort.csv')
    surface['files']['cohort.csv']=b.sha(root/'cohort.csv');(root/'surface_manifest.json').write_text(json.dumps(surface))
    receipt['source_manifest_sha256']=b.sha(root/'surface_manifest.json');(root/'surface_receipt.json').write_text(json.dumps(receipt))
    stream['upstream_manifest']=item('surface_manifest.json');stream['upstream_import_receipt']=item('surface_receipt.json')
    with pytest.raises(ValueError,match='declared reference'):b.source_plan_preflight(root,plan)


@pytest.mark.parametrize('extracted',[False,True])
def test_notebook_native_zip_and_extracted_dataset(tmp_path,extracted):
    mount=tmp_path/'input';mount.mkdir();dataset=mount/'dataset';dataset.mkdir()
    data=b'fixture input, not forecasts';(dataset/'handoff_config.json').write_bytes(data)
    manifest=dict(files={'handoff_config.json':dict(sha256=b.hashlib.sha256(data).hexdigest(),bytes=len(data))})
    (dataset/'phase7_input_manifest.json').write_text(json.dumps(manifest))
    pin=b.sha(dataset/'phase7_input_manifest.json')
    if not extracted:
        archive=mount/'fixture.zip'
        with zipfile.ZipFile(archive,'w') as z:
            for p in dataset.iterdir():z.write(p,p.name)
        # ZIP takes precedence over an extracted copy, as on real attachment UI.
    nb=tmp_path/'fixture.ipynb';h.notebook(nb,pin,'fixture.zip')
    doc=json.loads(nb.read_text());source=''.join(doc['cells'][1]['source']).split('spec=importlib.util')[0]
    source=source.replace("'/kaggle/input'",repr(mount.as_posix())).replace(f"'/kaggle/working/{h.ID}'",repr((tmp_path/'working').as_posix()))
    exec(compile(source,'phase7_loader_fixture','exec'),{})
    assert (tmp_path/'working/native/handoff_config.json').read_bytes()==data
    all_code='\n'.join(''.join(c['source']) for c in doc['cells'] if c['cell_type']=='code')
    compile(all_code,'phase7_notebook','exec')
    assert "worker('evaluate','diagnostic_2024')" in all_code and "worker('evaluate','historical_exploratory_2025_2026')" in all_code
    assert "worker('train')" not in all_code


def test_handoff_rejects_local_scientific_worker_before_files(tmp_path,monkeypatch):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError,match='only on Kaggle'):h.worker('evaluate',tmp_path/'missing',tmp_path,role=h.ROLES[0])


def test_missing_pair_support_and_horizons_are_not_zero_filled():
    origins=np.array([0,24,48],dtype=np.int64);ref=np.ones((3,60,7,18),np.float64)
    points={'A':np.ones(ref.shape,np.float32),'B':np.ones(ref.shape,np.float32)}
    points['B'][1]=np.nan
    # Pure tiny synthetic helper, not the real scientific entry point.
    result=b.evaluate_point_arrays(origins,ref,points,required_models=['A','B'],comparisons=[['A','B']],replicates=2)
    assert result['mask'][1].sum()==0 and np.isnan(points['B'][1]).all()
    horizon=[r for r in result['metrics'] if r['axis']=='horizon' and r['target']=='2t' and r['model']=='A']
    assert {r['group'] for r in horizon}=={'1','4','12','28','60'}
    assert next(r['N'] for r in horizon if r['group']=='60')==2*60*18

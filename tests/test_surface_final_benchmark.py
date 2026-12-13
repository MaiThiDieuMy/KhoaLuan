"""Small synthetic engineering fixtures, never final weather benchmark results."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest
from training.weather_ai_surface import final_benchmark as b


def bank(N=2):
    hours=np.arange(N,dtype=np.int64)*24
    y=np.ones((N,60,7,18),dtype=np.float64)
    return hours,y,dict(A=np.full(y.shape,2.,dtype=np.float32),B=np.zeros(y.shape,dtype=np.float32))


def test_exact_subset_alignment_missing_origin_preserved():
    hours,y,p=bank(3)
    got=b.align_points(hours[[0,2]],p['A'][[0,2]],y[[0,2]],hours,y)
    assert np.isnan(got[1]).all() and np.array_equal(got[[0,2]],p['A'][[0,2]])
    bad=y[[0,2]].copy();bad[0,0,0,0]=np.nextafter(1.,2.)
    with pytest.raises(ValueError,match='reference identity'):b.align_points(hours[[0,2]],p['A'][[0,2]],bad,hours,y)


@pytest.mark.parametrize('hours',[[0,0],[24,0],[0.,24.],[6,30]])
def test_daily00_axis_is_exact(hours):
    with pytest.raises(ValueError):b.origin_axis(hours)


def test_all_model_common_cohort_and_native_counts():
    h,y,p=bank();p['A'][0,0,0,0]=np.nan;p['B'][1,1,1,1]=np.nan
    common,native=b.common_support(y,p,required_models=['A','B'])
    assert common.sum()==y.size-2 and native['A'].sum()==y.size-1
    assert b.identity_hash(h,common)!=b.identity_hash(h,native['A'])
    with pytest.raises(ValueError,match='Every locked'):b.common_support(y,p,required_models=['A','B','MOS'])
    p['A'][:]=np.nan
    with pytest.raises(ValueError,match='Empty all-model'):b.common_support(y,p,required_models=['A','B'])


def test_weighted_moments_are_case_not_origin_average():
    y=np.array([[0.,0.],[0.,0.]])
    p=np.array([[2.,2.],[8.,99.]])
    mask=np.array([[True,True],[True,False]])
    a=b.origin_moments(y,p,mask);m=b.moment_metrics(a)
    assert m['N']==3 and m['MAE']==4 and m['RMSE']==np.sqrt(24) and m['Bias']==4
    assert b.moment_metrics(np.zeros((2,4)))['MAE'] is None


def test_daily_calendar_blocks_keep_30days_together_and_split_real_gap():
    h=np.arange(61,dtype=np.int64)*24
    labels=b.calendar_blocks(h,30)
    assert labels.tolist()==[0]*30+[1]*30+[2]
    assert b.calendar_blocks(np.array([0,24,72,96]),30).tolist()==[0,0,1,1]
    assert b.calendar_blocks(np.arange(8,dtype=np.int64)*6,1,cadence=6).tolist()==[0]*4+[1]*4


def test_paired_bootstrap_retains_weights_sufficient_sums_and_fixed_seed():
    h=np.arange(65,dtype=np.int64)*24
    counts=np.arange(1,66,dtype=float)
    a=np.stack([counts,counts*2,counts*4,counts*2],axis=1)
    z=np.stack([counts,counts*3,counts*9,counts*-3],axis=1)
    result=b.paired_bootstrap(h,a,z,days=30,replicates=20,seed=10)
    again=b.paired_bootstrap(h,a,z,days=30,replicates=20,seed=10)
    assert np.array_equal(result['draw_counts'],again['draw_counts'])
    assert np.allclose(result['deltas'],[-1.,-1.,5.]) and np.allclose(result['difference'],[-1.,-1.,5.])
    assert result['undefined_replicates']==0
    bad=z.copy();bad[0,0]+=1
    with pytest.raises(ValueError,match='paired case counts'):b.paired_bootstrap(h,a,bad,days=30,replicates=20,seed=10)


def test_insufficient_blocks_and_zero_case_replicates_are_unavailable():
    h=np.array([0,24],dtype=np.int64);a=np.array([[1,1,1,1],[0,0,0,0]],dtype=float)
    result=b.paired_bootstrap(h,a,a,days=30,replicates=20,seed=10)
    assert result['status']=='NOT_AVAILABLE' and np.isnan(result['low']).all()
    h=np.array([0,48],dtype=np.int64)
    result=b.paired_bootstrap(h,a,a,days=30,replicates=100,seed=10)
    assert result['undefined_replicates']>0
    assert np.isnan(result['deltas']).any()


def receipt_fixture(kind='AI'):
    record=dict(model_version='software_fixture',kind=kind,prediction_sha256='a'*64,origins_sha256='b'*64,reference_sha256='c'*64,
        unit_contract_sha256=b.digest(b.unit_contract()))
    receipt=dict(record,status='PREDICTIONS_GENERATED_AND_VERIFIED',source_snapshot_sha256='d'*64,
        available_at_contract='NOT_AVAILABLE_RETROSPECTIVE',method='ACCEPTED_NATIVE_PREDICTIONS')
    return record,receipt


def test_mos_weight_equality_cannot_replace_prediction_generation():
    record,receipt=receipt_fixture('MOS')
    receipt['weights_equal']=True
    with pytest.raises(ValueError,match='pinned-release replay'):b.generation_binding(record,receipt)
    receipt.update(method='PINNED_RELEASE_REPLAY',release_manifest_sha256='e'*64,replay_fixture_sha256='f'*64)
    record['release_manifest_sha256']='e'*64
    assert b.generation_binding(record,receipt)
    receipt['prediction_sha256']='0'*64
    with pytest.raises(ValueError,match='identity mismatch'):b.generation_binding(record,receipt)


def test_mos_cannot_use_ai_tag_to_bypass_lineage():
    record,receipt=receipt_fixture();record['model']='MOS_V14'
    with pytest.raises(ValueError,match='cannot bypass'):b.generation_binding(record,receipt)


def test_unit_interval_contract_cannot_be_merely_asserted():
    record,receipt=receipt_fixture();record['unit_contract_sha256']='0'*64;receipt['unit_contract_sha256']='0'*64
    with pytest.raises(ValueError,match='unit/grid/interval'):b.generation_binding(record,receipt)


def test_scientific_local_guard_precedes_input_access(tmp_path,monkeypatch):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError,match='only on Kaggle'):b.scientific_gate(tmp_path/'not-even-present')
    with pytest.raises(RuntimeError,match='only on Kaggle'):b.run(tmp_path/'absent',tmp_path/'out',expected_config_sha256='a'*64)
    with pytest.raises(RuntimeError,match='only on Kaggle'):b.render_tables(tmp_path/'absent')


def test_tiny_evaluator_retains_nonimprovements_na_event_and_60leads():
    h,y,p=bank();p['A'][:]=3
    result=b.evaluate_point_arrays(h,y,p,required_models=['A','B'],comparisons=[('A','B')],days=(30,),replicates=3)
    short=[r for r in result['metrics'] if r['model']=='A' and r['target']=='2t' and r['group']=='6-24h'][0]
    assert short['MAE']==2 and short['Bias']==2 and short['N']==2*4*18
    leads={r['group'] for r in result['metrics'] if r['axis']=='lead'}
    assert leads=={str(i) for i in range(6,361,6)}
    no_warning=[r for r in result['rain'] if r['model']=='B' and r['threshold_mm_6h']==10]
    assert all(r['FAR'] is None and r['FAR_status']=='NOT_AVAILABLE' for r in no_warning)
    assert all(r['difference']==1 for r in result['uncertainty'] if r['metric']=='MAE')
    assert all(r['low'] is None for r in result['uncertainty'])
    assert len(result['coverage'])==2 and len(result['raw_bootstrap'])==35


def test_preflight_missing_streams_no_model_or_data_creation(tmp_path):
    cfg=dict(version=b.VERSION,cadence_hours=24,targets=list(b.f.TARGETS),lead_hours=list(b.f.LEADS),required_models=['A','MOS'],streams=[])
    (tmp_path/'benchmark_config.json').write_text(json.dumps(cfg))
    result=b.preflight(tmp_path)
    assert result['status']=='BLOCKED_MISSING_REQUIRED_STREAMS'
    assert {r['item'] for r in result['missing']}=={'canonical_reference','canonical_origins','stream_registration'}
    assert len(list(tmp_path.iterdir()))==1 and not result['scientific_execution']


def test_preflight_complete_synthetic_header_binding_then_tamper(tmp_path):
    h,y,p=bank()
    np.save(tmp_path/'origins.npy',h);np.save(tmp_path/'reference.npy',y);np.save(tmp_path/'prediction.npy',p['A'])
    item=lambda path:dict(path=path,sha256=b.sha(tmp_path/path))
    record=dict(model='A',model_version='software_fixture',kind='AI',unit_contract_sha256=b.digest(b.unit_contract()),
        prediction=item('prediction.npy'),origins=item('origins.npy'),reference=item('reference.npy'))
    _,receipt=receipt_fixture()
    receipt.update(prediction_sha256=record['prediction']['sha256'],origins_sha256=record['origins']['sha256'],reference_sha256=record['reference']['sha256'])
    (tmp_path/'generation.json').write_text(json.dumps(receipt));record['generation_receipt']=item('generation.json')
    (tmp_path/'acceptance.json').write_text(json.dumps(dict(status='BENCHMARK_STREAM_ACCEPTED',model_version=record['model_version'],generation_receipt_sha256=record['generation_receipt']['sha256'])))
    record['acceptance_receipt']=item('acceptance.json')
    cfg=dict(version=b.VERSION,cadence_hours=24,targets=list(b.f.TARGETS),lead_hours=list(b.f.LEADS),required_models=['A'],streams=[record],
        canonical_reference=item('reference.npy'),canonical_origins=item('origins.npy'))
    (tmp_path/'benchmark_config.json').write_text(json.dumps(cfg))
    assert b.preflight(tmp_path)['status']=='READY_FOR_KAGGLE_NUMERIC_ALIGNMENT'
    (tmp_path/'prediction.npy').write_bytes(b'corrupt')
    with pytest.raises(ValueError,match='Changed pinned'):b.preflight(tmp_path)


@pytest.mark.parametrize('path',['../x','/absolute','C:/x','x\\y','x//y'])
def test_portable_safe_path(tmp_path,path):
    with pytest.raises(ValueError):b._path(tmp_path,path)


def test_frozen_final_candidate_count_controls_and_task_separation():
    cfg=b.configuration('diagnostic_2024')
    assert len(cfg['required_models'])==20 and len(cfg['comparisons'])==42
    assert {'MOS_V14','RAW_processed','RAW_deaccumulated','B2_selected__C3','TCN_ensemble__C3'}<=set(cfg['required_models'])
    assert sum(x.startswith('Surface_L') for x in cfg['required_models'])==6
    assert not cfg['execution_ready'] and cfg['streams']==[] and 'SEPARATE_PREFIX_OOF' in cfg['probability_role']


def test_resource_estimate_keeps_export_and_undefined_actual_peak():
    budget=b.resource_budget(np.arange(65,dtype=np.int64)*24,20,42)
    assert budget['required_free_disk_bytes']==2*budget['estimated_output_bytes']+2*1024**3
    assert budget['actual_peak'] is None and budget['raw_bootstrap_uncompressed_bytes']>0


def test_physical_flags_do_not_clip_or_drop_and_intensity_empty_is_na():
    h,y,p=bank();p['A'][:,:,5]=-3;p['A'][:,:,1]=4
    result=b.evaluate_point_arrays(h,y,p,required_models=['A','B'],comparisons=[],days=(30,),replicates=3)
    flags=[r for r in result['physical'] if r['model']=='A' and r['scope']=='common']
    assert [r['flagged'] for r in flags]==[0,2160,2160]
    assert result['mask'].all() and (p['A'][:,:,5]==-3).all()
    empty=[r for r in result['intensity'] if r['observed_bin']=='>=10']
    assert all(r['N']==0 and r['MAE'] is None for r in empty)


def test_native_subset_4cycles_and_grid_layout_preserves_exact_values():
    h=np.arange(8,dtype=np.int64)*6;u=h[::4]
    y=np.ones((8,60,7,6,3),dtype=np.float64);p=np.arange(y.size,dtype=np.float32).reshape(y.shape)
    hh,pp,yy=b.normalize_native(h,p,y,u,y[::4].reshape(2,60,7,18))
    assert np.array_equal(hh,u) and np.array_equal(pp,p[::4].reshape(2,60,7,18))
    assert pp.dtype==np.float32 and yy.dtype==np.float64
    bad=y.copy();bad[4,0,0,0,0]=np.nextafter(1.,2.)
    with pytest.raises(ValueError,match='reference identity'):b.normalize_native(h,p,bad,u,y[::4].reshape(2,60,7,18))


@pytest.fixture
def native_source_fixture(tmp_path):
    """Twenty fixture identities share tiny files; no real source approval/fit."""
    root=tmp_path/'native';root.mkdir()
    h=np.arange(8,dtype=np.int64)*6;y=np.ones((8,60,7,18),dtype=np.float64);p=np.full(y.shape,2.,dtype=np.float32)
    np.save(root/'native_origins.npy',h);np.save(root/'native_reference.npy',y);np.save(root/'native_prediction.npy',p)
    np.save(root/'canonical_origins.npy',h[::4]);np.save(root/'canonical_reference.npy',y[::4])
    item=lambda name,**extra:dict(path=name,sha256=b.sha(root/name),**extra)
    manifest={'files':{name:{'sha256':b.sha(root/name)} for name in ['native_origins.npy','native_reference.npy','native_prediction.npy']}}
    (root/'manifest.json').write_text(json.dumps(manifest))
    (root/'receipt.json').write_text(json.dumps(dict(status='RESULTS_IMPORTED_AND_VERIFIED',reviewer='SOFTWARE_FIXTURE_NOT_REAL_APPROVAL')))
    streams=[]
    for name in b.required_model_names():
        kind='MOS' if name=='MOS_V14' else 'RAW' if name.startswith('RAW_') else 'AI'
        record=dict(model=name,model_version=name+'_SOFTWARE_FIXTURE',kind=kind,
            prediction=item('native_prediction.npy',manifest_member='native_prediction.npy'),reference=item('native_reference.npy',manifest_member='native_reference.npy'),
            origins=item('native_origins.npy',manifest_member='native_origins.npy',format='npy'),upstream_manifest=item('manifest.json'),upstream_import_receipt=item('receipt.json'))
        if kind=='MOS':
            record['release_manifest_sha256']='f'*64
            gen=dict(status='PREDICTIONS_GENERATED_AND_VERIFIED',model_version=record['model_version'],prediction_sha256=record['prediction']['sha256'],
                reference_sha256=record['reference']['sha256'],origins_sha256=record['origins']['sha256'],unit_contract_sha256=b.digest(b.unit_contract()),
                source_snapshot_sha256='e'*64,method='PINNED_RELEASE_REPLAY',release_manifest_sha256='f'*64,replay_fixture_sha256='a'*64,available_at_contract='NOT_AVAILABLE_RETROSPECTIVE')
            (root/'mos_generation.json').write_text(json.dumps(gen));record['upstream_generation_receipt']=item('mos_generation.json')
        streams.append(record)
    plan=dict(version='final_benchmark_native_sources_v1',role='diagnostic_2024',unit_contract_sha256=b.digest(b.unit_contract()),
        canonical_reference=item('canonical_reference.npy'),canonical_origins=item('canonical_origins.npy',format='npy'),streams=streams)
    path=root/'plan.json';path.write_text(json.dumps(plan))
    return root,path,plan


def test_staging_local_guard_and_missing_mos_does_not_create_output(native_source_fixture,tmp_path,monkeypatch):
    root,path,plan=native_source_fixture;out=tmp_path/'normalized'
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError,match='only on Kaggle'):b.stage_sources(root,path,out,expected_plan_sha256=b.sha(path))
    assert not out.exists()
    missing=copy.deepcopy(plan);missing['streams']=[x for x in missing['streams'] if x['model']!='MOS_V14']
    assert b.source_plan_preflight(root,missing)['missing']==[dict(model='MOS_V14',item='accepted_native_stream')]


def test_tiny_normalization_roundtrip_receipts_and_no_mos_lineage_fabrication(native_source_fixture,tmp_path,monkeypatch):
    root,path,plan=native_source_fixture
    monkeypatch.setattr(b,'require_kaggle',lambda:None)  # Only this explicitly tiny injected software fixture.
    monkeypatch.setattr(b,'role_axis',lambda h,role:b.origin_axis(h))
    out=tmp_path/'normalized'
    assert b.source_plan_preflight(root,plan)['status']=='READY_FOR_KAGGLE_NORMALIZATION'
    result=b.stage_sources(root,path,out,expected_plan_sha256=b.sha(path))
    assert result['streams']==20 and b.preflight(out)['status']=='READY_FOR_KAGGLE_NUMERIC_ALIGNMENT'
    cfg=json.loads((out/'benchmark_config.json').read_text())
    mos=next(x for x in cfg['streams'] if x['model']=='MOS_V14')
    generation=json.loads((out/mos['generation_receipt']['path']).read_text())
    assert generation['new_model_generation'] is False and generation['upstream_generation_receipt_sha256']==b.sha(root/'mos_generation.json')
    assert generation['release_manifest_sha256']=='f'*64
    a=np.load(out/mos['prediction']['path'],allow_pickle=False)
    assert a.shape==(2,60,7,18) and (a==2).all()
    with pytest.raises(FileExistsError):b.stage_sources(root,path,out,expected_plan_sha256=b.sha(path))
    (root/'mos_generation.json').unlink()
    next_out=tmp_path/'missing_mos'
    with pytest.raises(ValueError,match='Missing required'):b.stage_sources(root,path,next_out,expected_plan_sha256=b.sha(path))
    assert not next_out.exists()


def test_upstream_manifest_must_pin_actual_member(native_source_fixture):
    root,_,plan=native_source_fixture
    bad=copy.deepcopy(plan);bad['streams'][0]['prediction']['manifest_member']='not-a-member'
    with pytest.raises(KeyError):b.source_plan_preflight(root,bad)
    bad=copy.deepcopy(plan);bad['streams'][0]['kind']='MOS'
    assert b.source_plan_preflight(root,bad)['missing'][0]['item']=='upstream_generation_receipt'


@pytest.mark.parametrize('role,start,end,N',[('diagnostic_2024','2024-01-16','2025-01-01',351),
    ('historical_exploratory_2025_2026','2025-01-16','2026-07-01',531)])
def test_role_axis_exact_frozen_days_not_count_only(role,start,end,N):
    from datetime import datetime,timezone
    first=int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp()//3600)
    last=int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp()//3600)
    h=np.arange(first,last,24,dtype=np.int64)
    assert len(b.role_axis(h,role))==N
    h[1]+=24*10000
    with pytest.raises(ValueError):b.role_axis(h,role)


def test_tiny_worker_renderer_archive_and_trusted_import_roundtrip(native_source_fixture,tmp_path,monkeypatch):
    """Two artificial origins, zero model fits; no genuine weather evaluation.

    Only geographic/time *fixture size* and host-resource checks are injected.
    Worker still uses all20 streams,42comparisons, protocol2000replicates (NA for
    the single block), real renderer and real trusted importer/transport.
    """
    from pipelines.weather import surface_artifacts as a
    import psutil
    import zipfile
    from types import SimpleNamespace
    root,path,_=native_source_fixture
    monkeypatch.setattr(b,'require_kaggle',lambda:None)
    monkeypatch.setattr(b,'role_axis',lambda h,role:b.origin_axis(h))
    monkeypatch.setattr(psutil,'virtual_memory',lambda:SimpleNamespace(available=64*1024**3))
    real_usage=b.shutil.disk_usage
    monkeypatch.setattr(b.shutil,'disk_usage',lambda path:SimpleNamespace(free=max(real_usage(path).free,64*1024**3)))
    monkeypatch.setattr(a,'ROOT',tmp_path)
    normalized=tmp_path/'normalized';b.stage_sources(root,path,normalized,expected_plan_sha256=b.sha(path))
    # Independently establish the normalized input's authority from local native
    # cache/plan before using it as authority for a later downloaded result.
    normalized_zip=tmp_path/'normalized.zip'
    with zipfile.ZipFile(normalized_zip,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in normalized.rglob('*'):
            if p.is_file():z.write(p,p.relative_to(normalized).as_posix())
    normalized_pin=tmp_path/'normalized.checksum.json';normalized_pin.write_text(json.dumps(dict(sha256=a.sha(normalized_zip),bytes=normalized_zip.stat().st_size)))
    kwargs=dict(native_root=root,native_plan=path,expected_plan_sha256=b.sha(path))
    assert not a.import_final_normalized_input(normalized_zip,normalized_pin,**kwargs)['imported']
    accepted=tmp_path/'reports/weather_ai/final_benchmark_inputs/SOFTWARE_FIXTURE'
    assert a.import_final_normalized_input(normalized_zip,normalized_pin,**kwargs,destination=accepted,dry_run=False)['streams']==20
    assert not list((tmp_path/'.runtime/weather_ai_final_input_import').glob('checked_*'))
    normalized=accepted
    out=tmp_path/'result';result=b.run(normalized,out,expected_config_sha256=b.sha(normalized/'benchmark_config.json'))
    assert result['status']=='POINT_COMPONENT_COMPLETE_PENDING_TRUSTED_REVIEW_NOT_FULL_PHASE7'
    manifest=json.loads((out/'experiment_manifest.json').read_text())
    assert len(list((out/'bootstrap').glob('*.npz')))==2940
    archive=tmp_path/'result.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in out.rglob('*'):
            if p.is_file():z.write(p,p.relative_to(out).as_posix())
    pin=tmp_path/'checksum.json';pin.write_text(json.dumps(dict(sha256=a.sha(archive),bytes=archive.stat().st_size)))
    dry=a.import_final_point_result(archive,pin,trusted_input_dir=normalized)
    assert dry['streams']==20 and dry['origins']==2 and dry['prediction_values_compared']==20*2*60*7*18
    assert not dry['imported'] and not dry['full_metric_recomputation'] and dry['figures']==3
    destination=tmp_path/'reports/weather_ai/final_point_runs/SOFTWARE_FIXTURE'
    official=a.import_final_point_result(archive,pin,trusted_input_dir=normalized,destination=destination,dry_run=False)
    assert official['imported'] and official['status'].endswith('NOT_FULL_PHASE7')
    assert not list((tmp_path/'.runtime/weather_ai_final_point_import').glob('checked_*'))
    with pytest.raises(FileExistsError):a.import_final_point_result(archive,pin,trusted_input_dir=normalized,destination=destination,dry_run=False)
    # Even a self-consistently re-hashed archive cannot run downloaded Python.
    evil=out/'unbound_program.py';evil.write_text("raise AssertionError('NEVER EXECUTE')")
    manifest['files']['unbound_program.py']=a.sha(evil)
    (out/'experiment_manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='Untrusted executable'):a.verify_final_point_folder(out,trusted_input_dir=normalized)


def test_bootstrap_npz_header_bound_before_allocation(tmp_path):
    import io,zipfile
    from pipelines.weather import surface_artifacts as a
    origins=np.array([0,24],dtype=np.int64)
    values=dict(labels=np.zeros(2,dtype=np.int64),draw_counts=np.zeros((0,1),dtype=np.int64),deltas=np.empty((0,3)),difference=np.zeros(3),
        model_moments=np.ones((2,4)),baseline_moments=np.ones((2,4)))
    path=tmp_path/'bootstrap.npz';np.savez(path,**values)
    assert a.bounded_final_bootstrap(path,origins,days=30,replicates=2000)['draw_counts'].shape==(0,1)
    with zipfile.ZipFile(path,'w') as z:
        for name,ar in values.items():
            stream=io.BytesIO()
            if name=='deltas':np.lib.format.write_array_header_1_0(stream,dict(descr='<f8',fortran_order=False,shape=(999999999999,3)))
            else:np.save(stream,ar,allow_pickle=False)
            z.writestr(name+'.npy',stream.getvalue())
    with pytest.raises(ValueError,match='header contract'):a.bounded_final_bootstrap(path,origins,days=30,replicates=2000)


@pytest.mark.parametrize('tamper',['prediction','canonical_descriptor','plan','MOS_proof'])
def test_normalized_input_verifier_uses_local_cache_not_self_consistent_hashes(native_source_fixture,tmp_path,monkeypatch,tamper):
    from pipelines.weather import surface_artifacts as a
    root,path,_=native_source_fixture
    monkeypatch.setattr(b,'require_kaggle',lambda:None)
    monkeypatch.setattr(b,'role_axis',lambda h,role:b.origin_axis(h))
    out=tmp_path/'normalized';b.stage_sources(root,path,out,expected_plan_sha256=b.sha(path))
    kwargs=dict(native_root=root,native_plan=path,expected_plan_sha256=b.sha(path))
    assert a.verify_final_normalized_folder(out,**kwargs)['prediction_values_compared']==20*2*60*7*18
    cfg=json.loads((out/'benchmark_config.json').read_text());rec=cfg['streams'][0]
    if tamper=='prediction':
        target=out/rec['prediction']['path'];values=np.load(target,allow_pickle=False);values[0,0,0,0]=999;np.save(target,values,allow_pickle=False)
        rec['prediction']['sha256']=a.sha(target)
        reason='values differ from accepted native cache'
    elif tamper=='canonical_descriptor':
        cfg['canonical_reference']['path']='streams/OTHER.npy';reason='canonical descriptor differs'
    elif tamper=='plan':
        (out/'native_source_plan.json').write_text(json.dumps({'untrusted':'replacement'}));reason='Downloaded plan cannot replace'
    else:
        mos=next(r for r in cfg['streams'] if r['kind']=='MOS');key=b.hashlib.sha256(mos['model'].encode()).hexdigest()
        proof=out/'upstream'/(key+'.upstream_generation_receipt.json');proof.write_text(json.dumps({'weights_equal':True}));reason='Copied upstream proof differs'
    (out/'benchmark_config.json').write_text(json.dumps(cfg))
    # Attacker can rehash their own payload; original local source plan/cache is
    # the independent authority and must still detect changed values/lineage.
    manifest=json.loads((out/'normalized_input_manifest.json').read_text())
    manifest['files']={p.relative_to(out).as_posix():a.sha(p) for p in out.rglob('*') if p.is_file() and p.name!='normalized_input_manifest.json'}
    (out/'normalized_input_manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match=reason):a.verify_final_normalized_folder(out,**kwargs)


def test_result_import_rejects_unaccepted_downloaded_config_before_forecasts(tmp_path):
    from pipelines.weather import surface_artifacts as a
    trusted=tmp_path/'unaccepted';trusted.mkdir();(trusted/'benchmark_config.json').write_text('{}')
    with pytest.raises(FileNotFoundError,match='normalization_import_receipt'):a.verify_final_point_folder(tmp_path/'no-result',trusted_input_dir=trusted)

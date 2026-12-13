"""Bounded transport/native reload tests. No fitting or real metric evaluation."""
from pathlib import Path
import io
import json
import zipfile
import numpy as np
import pytest
from pipelines.weather import surface_artifacts as a


def arrays():
    return dict(case_ids=np.arange(8,dtype=np.int64),origin_hours=np.arange(8,dtype=np.int64),
        lead_steps=np.ones(8,np.int64),grid=np.arange(8,dtype=np.int64),features=np.zeros((8,236),np.float32),raw=np.zeros((8,6,3),np.float32))


def test_fixture_npz_exact_members_shape_dtype(tmp_path):
    path=tmp_path/'fixture.npz';np.savez(path,**arrays())
    result=a.bounded_quantile_fixture(path,236)
    assert result['raw'].shape==(8,6,3) and result['features'].dtype==np.float32
    bad=arrays();bad['raw']=np.zeros((8,6,4),np.float32);np.savez(path,**bad)
    with pytest.raises(ValueError,match='contract'):a.bounded_quantile_fixture(path,236)
    bad=arrays();bad['raw']=np.zeros((8,6,3),np.float64);np.savez(path,**bad)
    with pytest.raises(ValueError,match='contract'):a.bounded_quantile_fixture(path,236)


def test_fixture_object_payload_rejected_before_unpickle(tmp_path):
    path=tmp_path/'object.npz';bad=arrays();bad['raw']=np.array([{'not':'executed'}],dtype=object);np.savez(path,**bad)
    with pytest.raises(ValueError,match='contract'):a.bounded_quantile_fixture(path,236)


def test_fixture_oversized_header_not_allocated(tmp_path):
    path=tmp_path/'header.npz';data=arrays()
    with zipfile.ZipFile(path,'w') as archive:
        for name,arr in data.items():
            stream=io.BytesIO()
            if name=='raw':np.lib.format.write_array_header_1_0(stream,dict(descr='<f4',fortran_order=False,shape=(999999999999,6,3)))
            else:np.save(stream,arr,allow_pickle=False)
            archive.writestr(name+'.npy',stream.getvalue())
    with pytest.raises(ValueError,match='contract'):a.bounded_quantile_fixture(path,236)


def test_fixture_duplicate_member_rejected(tmp_path):
    path=tmp_path/'duplicate.npz';np.savez(path,**arrays())
    with zipfile.ZipFile(path,'a') as archive:
        with pytest.warns(UserWarning):archive.writestr('raw.npy',b'duplicate')
    with pytest.raises(ValueError,match='members'):a.bounded_quantile_fixture(path,236)


def test_actual_accepted_native_quantile_reload_only_not_training():
    from training.weather_ai_probabilistic import experiment as e
    root=Path(__file__).resolve().parents[1]
    run=root/'reports/weather_ai/phase6b/phase6b_probabilistic_v1_20261123_run01'
    rel='models/2020/q0.9/L28/model.txt';path=run/rel
    if not path.exists():pytest.skip('Accepted native fixture is local-only; genuine new reload will run after Kaggle fit')
    manifest=json.loads((run/'experiment_manifest.json').read_text(encoding='utf-8'))
    assert a.sha(path)==manifest['files'][rel]['sha256']
    import lightgbm as lgb
    model=lgb.Booster(model_file=str(path));rounds=model.num_trees();x=np.zeros((2,236),np.float32)
    p=a.quantile_native_prediction(path,x,alpha=.9,feature_names=e.names(28),best_iteration=rounds)
    np.testing.assert_array_equal(p,a.quantile_native_prediction(path,x,alpha=.9,feature_names=e.names(28),best_iteration=rounds))
    with pytest.raises(ValueError,match='objective'):a.quantile_native_prediction(path,x,alpha=.5,feature_names=e.names(28),best_iteration=rounds)


def test_quantile_import_rejects_zip_sidecar_before_extraction(tmp_path):
    archive=tmp_path/'result.zip';archive.write_bytes(b'not an archive')
    checksum=tmp_path/'checksum.json';checksum.write_text(json.dumps(dict(sha256='0'*64,bytes=archive.stat().st_size)))
    with pytest.raises(ValueError,match='sidecar'):a.import_quantile_result(archive,checksum,trusted_input_dir=tmp_path)


def test_small_fallback_result_import_roundtrip_and_no_downloaded_code(tmp_path,monkeypatch):
    """All72 slots are synthetic PREFIX_FALLBACK fixtures, zero model fits.

    Four tiny role tables exercise the full trusted acceptance path, cleanup,
    immutable research import, and rejection of an unbound Python payload.
    They never become scientific weather results outside pytest temporary files.
    """
    import pandas as pd
    import shutil
    from training.weather_ai_probabilistic import experiment as e
    from training.weather_ai_probabilistic import surface_extension as q
    from training.weather_ai_probabilistic import surface_extension_worker as w
    monkeypatch.setattr(a,'ROOT',tmp_path)
    trusted=tmp_path/'trusted';trusted.mkdir();result=tmp_path/'result';result.mkdir()
    cfg=q.protocol();cfg['execution_ready']=True;a.write(trusted/'extension_config.json',cfg)
    values=np.array([290.,280.,1.,-2.,1.,600.,-500.]);states=np.broadcast_to(values[None,:,None,None],(1200,7,6,3)).copy()
    flat=states.reshape(1200,7,18);hours=np.arange(1200,dtype=np.int64)*6;qc=np.zeros(states.shape,np.uint8)
    source=trusted/'input';source.mkdir();paths={};source_hashes={};roles=[]
    def put(name,value):
        p=source/name;p.parent.mkdir(parents=True,exist_ok=True)
        if name.endswith('.npy'):np.save(p,value,allow_pickle=False)
        else:value.to_parquet(p,index=False)
        paths[name]=str(p);source_hashes[name]=a.sha(p)
    for name,x in [('states',states),('qc',qc),('valid_hour',hours)]:put('inputs/canonical/'+name+'.npy',x)
    indices={'base_fit':[28],'base_tune':[150],'calibration_fit':[250],'calibration_selection':[350,450],'outer_evaluation':[600,1000]}
    for fold in cfg['outer_years']:
        for role,ix in indices.items():roles.extend(dict(fold=fold,role=role,origin_hour=int(hours[i]),origin_index=i) for i in ix)
        put(f'inputs/p0_prefix_{fold}.parquet',pd.DataFrame({'state_index':np.arange(29,89,dtype=np.int64)}))
        rain=np.ones((2,60,18,3),np.float32)
        put(f'frozen_rain/{fold}/P0_quantiles.npy',rain)
        p=result/f'frozen_rain/{fold}/quantiles_adjusted.npy';p.parent.mkdir(parents=True);np.save(p,rain)
        source_hashes[f'frozen_rain/{fold}/quantiles_adjusted.npy']=a.sha(p)
    table=pd.DataFrame(roles);put('inputs/fold_origin_indices.parquet',table)
    source_hashes['training/weather_ai_probabilistic/experiment.py']=a.sha(Path(e.__file__))
    source_hashes['extension_config.json']=a.sha(trusted/'extension_config.json')
    manifest=dict(version=q.VERSION,files=source_hashes)
    a.write(trusted/'extension_manifest.json',manifest);a.write(trusted/'local_bindings.json',{'files':paths})
    (result/'sources/training/weather_ai_probabilistic').mkdir(parents=True)
    shutil.copyfile(Path(e.__file__),result/'sources/training/weather_ai_probabilistic/experiment.py')
    for name in ['extension_manifest.json','extension_config.json']:shutil.copyfile(trusted/name,result/'sources'/name)
    bound=dict(input_manifest_sha256=a.sha(trusted/'extension_manifest.json'),config_sha256=a.sha(trusted/'extension_config.json'))
    registry=[];(result/'locks').mkdir()
    for fold in cfg['outer_years']:
        for target in q.TARGETS:
            for alpha in q.ALPHAS:
                folder=q.trial_folder(result,fold,target,alpha);folder.mkdir(parents=True)
                rec=dict(binding=bound,fold=fold,target=target,alpha=alpha,L=28,status='PREFIX_FALLBACK',feature_names=e.names(28),
                    params={**cfg['lightgbm'],'alpha':alpha,'seed':e.seed(cfg,fold,target,alpha,'fit')})
                for role,key in [('base_fit','fit'),('base_tune','tune')]:
                    part=table[(table.fold==fold)&(table.role==role)];h=part.origin_hour.to_numpy(np.int64)
                    ids=q.case_sample(len(part),cfg['sample_fit_cases'] if key=='fit' else cfg['sample_tune_cases'],seed=e.seed(cfg,fold,target,alpha,role))
                    np.save(folder/(key+'_case_ids.npy'),ids);rec[key+'_origin_sha256']=e.identity(h);rec[key+'_support']=q.support(ids,h)
                rec['files']={p.name:a.sha(p) for p in folder.iterdir()}
                a.write(folder/'receipt.json',rec);registry.append(rec)
        part=table[(table.fold==fold)&(table.role=='calibration_selection')]
        ids=w.fixture_case_ids(len(part));oi=part.origin_index.to_numpy()[ids//1080];lead=(ids//18)%60+1;grid=ids%18
        f=result/f'fixtures/{fold}';f.mkdir(parents=True)
        raw=np.broadcast_to(values[list(q.INDICES)][None,:,None],(8,6,3)).astype(np.float32).copy()
        np.savez(f/'reload.npz',case_ids=ids,origin_hours=hours[oi],lead_steps=lead,grid=grid,features=e.features(flat,hours,oi,lead,grid,28),raw=raw)
        for role in [*q.DEVELOPMENT,'outer_evaluation']:
            ix=np.array(indices[role]);n=len(ix);folder=result/f'predictions/{fold}/{role}';folder.mkdir(parents=True)
            np.save(folder/'origin_hours.npy',hours[ix]);np.save(folder/'reference_nonrain.npy',flat[ix[:,None]+np.arange(1,61)][:,:,q.INDICES])
            np.save(folder/'raw_nonrain.npy',np.broadcast_to(values[list(q.INDICES)][None,None,:,None,None],(n,60,6,18,3)).astype(np.float32))
        derived=result/f'derived/{fold}';derived.mkdir(parents=True);ix=np.array(indices['outer_evaluation'])
        np.save(derived/'origin_hours.npy',hours[ix]);np.save(derived/'reference.npy',flat[ix[:,None]+np.arange(1,61)])
        np.save(derived/'Daily_point.npy',flat[ix[:,None]+(np.arange(60)%4-3)].astype(np.float32))
        for name in ['Q_sorted','Q_offset','Q_selected','P0_prefix']:np.save(derived/(name+'.npy'),np.broadcast_to(values[None,None,:,None,None],(2,60,7,18,3)).astype(np.float32))
        cal_hours=table[(table.fold==fold)&(table.role=='calibration_fit')].origin_hour.to_numpy(np.int64)
        a.write(result/f'locks/{fold}.json',dict(binding=bound,targets={t:dict(target=t,selection_role='calibration_selection',outer_used=False,selected_bank='raw_sorted',
            offset=dict(delta=[0.,0.,0.],fit_role='calibration_fit',origin_sha256=e.identity(cal_hours))) for t in q.TARGETS}))
    a.write(result/'model_registry.json',dict(models=registry))
    def export(path):
        m=dict(status='KAGGLE_SEVEN_TARGET_QUANTILE_COMPLETE_PENDING_TRUSTED_IMPORT',input_sha256=bound['input_manifest_sha256'],config_sha256=bound['config_sha256'],
            files={p.relative_to(result).as_posix():a.sha(p) for p in result.rglob('*') if p.is_file() and p.name!='experiment_manifest.json'})
        (result/'experiment_manifest.json').write_text(json.dumps(m))
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for p in result.rglob('*'):
                if p.is_file():z.write(p,p.relative_to(result).as_posix())
        pin=path.with_suffix('.checksum.json');a.write(pin,dict(sha256=a.sha(path),bytes=path.stat().st_size));return pin
    archive=tmp_path/'fixture_result.zip';pin=export(archive)
    dry=a.import_quantile_result(archive,pin,trusted_input_dir=trusted)
    assert dry['fixture_values']==576 and dry['imported'] is False and dry['full_metric_recomputation'] is False
    destination=tmp_path/'reports/weather_ai/seven_target_runs/software_fixture_only'
    official=a.import_quantile_result(archive,pin,trusted_input_dir=trusted,destination=destination,dry_run=False)
    assert official['imported'] and (destination/'import_receipt.json').is_file()
    assert not list((tmp_path/'.runtime/weather_ai_quantile_import').iterdir())
    with pytest.raises(FileExistsError):a.import_quantile_result(archive,pin,trusted_input_dir=trusted,destination=destination,dry_run=False)
    # An unbound Python file is data to reject, never code to execute.
    marker=tmp_path/'executed_marker'
    (result/'evil.py').write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("bad")')
    bad_archive=tmp_path/'evil_result.zip';bad_pin=export(bad_archive)
    with pytest.raises(ValueError,match='Unbound result Python'):a.import_quantile_result(bad_archive,bad_pin,trusted_input_dir=trusted)
    assert not marker.exists()

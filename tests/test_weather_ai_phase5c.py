"""Small software/security fixtures only; synthetic values are never research results."""
import json
from pathlib import Path
import sys
import zipfile

import numpy as np
import pandas as pd
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from training.weather_ai_transfer import experiment as e
from training.weather_ai_transfer import evaluation as v
from weather_ai.phase5c import pipeline as p


def fixture():
    h=np.arange(438288,438288+6*100,6,dtype=np.int64)
    states=np.arange(100*7*18,dtype=np.float64).reshape(100,7,18)/10
    keys=pd.DataFrame(dict(origin_hour=np.array([h[40],h[41]],dtype=np.int64),lead_step=[1,60],grid=[0,17]))
    schema=dict(channels=e.CHANNELS,units=e.UNITS,timestep_hours=6,latitude=[14.75,14.5,14.25,14.,13.75,13.5],longitude=[108.75,109.,109.25])
    return states,h,keys,schema


def test_feature_semantics_exact_frozen():
    s,h,f,sc=fixture();own=np.array([12.,17.])
    x=e.feature_matrix(s,h,f,own,sc)
    np.testing.assert_array_equal(x,e.frozen.features(s,h,f,own,28))
    assert x.dtype==np.float32 and x.shape==(2,237)
    assert len(e.feature_names())==len(set(e.feature_names()))==237
    np.testing.assert_array_equal(x[0,1:8],s[40,:,0].astype(np.float32))
    np.testing.assert_array_equal(x[:,0],own)


def test_feature_future_mutation_is_inert():
    s,h,f,sc=fixture();x=e.feature_matrix(s,h,f,[1,2],sc)
    s[42:]=np.nan
    np.testing.assert_array_equal(x,e.feature_matrix(s,h,f,[1,2],sc))


@pytest.mark.parametrize('bad',['future_reference','target_error','soil','MOS','era5_future'])
def test_reject_future_or_external_columns(bad):
    s,h,f,sc=fixture();f[bad]=0
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)


def test_reject_gap_missing_and_identity_bounds():
    s,h,f,sc=fixture();h[35]+=1
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)
    s,h,f,sc=fixture();f.loc[0,'origin_hour']=h[0]-6
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)
    s,h,f,sc=fixture();f.loc[0,'lead_step']=0
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)


def test_reject_unit_grid_nonfinite_and_float_keys():
    s,h,f,sc=fixture();sc['units']=list(e.UNITS);sc['units'][4]='m'
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)
    s,h,f,sc=fixture();sc['latitude']=sc['latitude'][::-1]
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)
    s,h,f,sc=fixture();s[40,2,0]=np.nan
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)
    s,h,f,sc=fixture();f['grid']=f.grid.astype(float)
    with pytest.raises(ValueError):e.feature_matrix(s,h,f,[1,2],sc)


def test_projection_arms_invariants_and_original_unchanged():
    a=np.ones((2,60,7,18),dtype=np.float32);a[:,:,1]=5;a[:,:,4:]=-2;old=a.copy()
    raw=a.astype(float)+.25;arms=e.corrected_arms(raw,a)
    e.check_projection(*(arms[k] for k in e.ARMS))
    np.testing.assert_array_equal(a,old)
    np.testing.assert_array_equal(arms['C1'][:,:,6],arms['C2'][:,:,6])
    np.testing.assert_array_equal(arms['C1'][:,:,0],arms['C2'][:,:,0])
    assert (arms['C1'][:,:,4:6]>=0).all() and (arms['C1'][:,:,1]<=arms['C1'][:,:,0]).all()
    arms['C1'][0,0,6,0]=0
    with pytest.raises(ValueError):e.check_projection(*(arms[k] for k in e.ARMS))


def test_seed_mean_uses_three_float64_accumulators():
    seeds=[np.array([1e8],np.float32),np.array([1.],np.float32),np.array([-1e8],np.float32)]
    np.testing.assert_array_equal(e.seed_mean(seeds),np.array([1/3],np.float32))
    with pytest.raises(ValueError):e.seed_mean(seeds[:2])


def test_identity_platform_independent():
    assert e.identity(np.array([6,12],np.int32))==e.identity(np.array([6,12],np.int64))
    for bad in [np.array([6,6]),np.array([7]),np.array([6.]),np.array([2**64-1],np.uint64)]:
        with pytest.raises(ValueError):e.identity(bad)


def test_kaggle_guard_is_explicit_local_simulation(monkeypatch,tmp_path):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError):e.require_kaggle(tmp_path)
    monkeypatch.setenv('KAGGLE_KERNEL_RUN_TYPE','Interactive')
    with pytest.raises(RuntimeError):e.require_kaggle(tmp_path)


def test_rain_undefined_not_zero():
    r=v.rain(np.zeros(4),np.array([0,0,10,12]),10)
    assert r['FAR'] is None and r['POD']==0 and r['misses']==2 and r['CSI']==0
    assert v.rain(np.zeros(4),np.zeros(4),10)['POD'] is None


def test_block_ids_deterministic_gaps_not_concatenated():
    h=np.r_[np.arange(0,24*35,6),np.arange(24*45,24*90,6)].astype(np.int64)
    ids,lo,length=v.block_draws(h,30,11,42);ids2,_,_=v.block_draws(h,30,11,42)
    np.testing.assert_array_equal(ids,ids2);assert length==90
    values=np.ones((len(h),1));actual=v.resample_sums(h,values,30,ids,lo,length)
    expected=[]
    for starts in ids:expected.append([sum(((h//24>=s)&(h//24<s+30)).sum() for s in starts)])
    np.testing.assert_array_equal(actual,expected)


def test_rmse_recomputed_from_sums_not_mean_of_rmse():
    stats=np.array([[2,4,10,2,2,2,0]],dtype=float)
    result=v.loss_delta(stats)[0]
    np.testing.assert_allclose(result,[1,np.sqrt(5)-1,1])


def test_event_bootstrap_undefined_replicates_preserved():
    h=np.arange(0,24*80,6,dtype=np.int64);starts,lo,length=v.block_draws(h,30,20,7)
    s=np.tile([0,2,0,3],(len(h),1))
    r=v.paired_replicates(h,s,s,30,starts,lo,length,event=True)
    assert r.shape==(20,4) and np.isnan(r[:,1]).all()
    np.testing.assert_array_equal(r[:,[0,2,3]],0)


@pytest.mark.parametrize('name',['../escape','/absolute','a\\b','x:y','CON.txt','a/../b','a./x'])
def test_archive_path_rejection(tmp_path,name):
    z=tmp_path/'bad.zip'
    # ZipInfo normalizes backslashes on Windows when creating a fixture; inject
    # the raw central/local filename bytes to simulate an actual hostile ZIP.
    with zipfile.ZipFile(z,'w') as f:f.writestr(name.replace('\\','/'),'bad')
    if '\\' in name:z.write_bytes(z.read_bytes().replace(name.replace('\\','/').encode(),name.encode()))
    with pytest.raises(ValueError):p.checked_archive(z)
    assert not (tmp_path/'escape').exists()


def test_archive_duplicates_allowlist_and_bounds(tmp_path):
    z=tmp_path/'bad.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('a','abc');f.writestr('A','x')
    with pytest.raises(ValueError):p.checked_archive(z)
    z=tmp_path/'good.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('a','abc')
    assert p.checked_archive(z,{'a'})==3
    with pytest.raises(ValueError):p.checked_archive(z,{'b'})
    with pytest.raises(ValueError):p.checked_archive(z,{'a'},max_bytes=2)


def test_archive_metadata_bounded_before_json_parse(tmp_path):
    z=tmp_path/'oversized_metadata.zip'
    with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_STORED) as f:
        f.writestr('experiment_manifest.json',b'x'*(16*1024**2+1))
    with pytest.raises(ValueError,match='metadata'):p.checked_archive(z)


def test_uniform_valid_masks_export_without_weakening_bomb_guard(tmp_path):
    folder=tmp_path/'out';folder.mkdir()
    # Highly compressible legitimate mask, software-only fixture.
    np.save(folder/'valid_mask.npy',np.ones(2*1024**2,dtype=bool),allow_pickle=False)
    archive=tmp_path/'result.zip';p.archive_outputs(folder,archive)
    with zipfile.ZipFile(archive) as z:assert z.getinfo('valid_mask.npy').compress_type==zipfile.ZIP_STORED
    extracted=tmp_path/'extracted';p.b.extract_safe(archive,extracted)
    assert p.b.sha(extracted/'valid_mask.npy')==p.b.sha(folder/'valid_mask.npy')


def test_import_bounds_precede_untrusted_manifest_parse(tmp_path,monkeypatch):
    monkeypatch.setattr(p,'guard',lambda root:{})
    monkeypatch.setattr(p,'verify_handoff',lambda root:None)
    z=tmp_path/'bad.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('../escape','invalid JSON not to parse')
    sidecar=tmp_path/'sidecar.json';p.b.write(sidecar,dict(bytes=z.stat().st_size,sha256=p.b.sha(z)))
    with pytest.raises(ValueError,match='Unsafe'):p.import_results(tmp_path,z,sidecar)


def test_checkpoint_binding_rejects_wrong_input_and_run(tmp_path):
    root=tmp_path/'root';root.mkdir();p.b.write(root/'dataset_upload_manifest.json',{'id':'x'})
    z=tmp_path/'checkpoint.zip'
    with zipfile.ZipFile(z,'w') as f:f.writestr('checkpoint_identity.json',json.dumps(dict(input_manifest_sha256='bad',run_id='same')))
    with pytest.raises(ValueError):p.restore(root,root/'runs/same',z)


def test_notebook_bootstrap_api_and_stage_order(tmp_path):
    code=tmp_path/'kaggle/weather_ai/phase2';code.mkdir(parents=True);(code/'pipeline.py').write_text('test bootstrap')
    p.notebook(tmp_path,dict(sha256='zip-hash'),'manifest-hash')
    nb=p.b.read(tmp_path/p.FOLDER/'weather_ai_phase5c.ipynb')
    text=''.join(''.join(c['source']) for c in nb['cells'])
    assert 'bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)' in text and 'materialize_input' not in text
    assert 'import numpy' not in text and 'init_globals' not in text
    assert [s for s in p.STAGES if "worker('"+s+"')" in text]==p.STAGES
    for c in nb['cells']:
        if c['cell_type']=='code':compile(''.join(c['source']),'<cell>','exec')


def test_no_fit_or_selection_in_transfer_sources():
    import inspect
    for module in [e,v]:
        text=inspect.getsource(module)
        assert '.fit(' not in text and 'lgb.train(' not in text and 'choose_candidates(' not in text
    assert len(e.STREAMS)==len(set(e.STREAMS))==10


def test_config_matches_fixed_scope():
    cfg=p.config(p.ROOT)
    assert cfg['streams']==e.STREAMS and cfg['roles']==dict(zip(e.ROLES,[1404,2124]))
    assert cfg['bootstrap']['replicates']==2000 and cfg['bootstrap']['days']==[30,60]
    assert not any(cfg['guards'].values())


def test_tiny_chunk_resume_preserves_m0_and_committed_outputs(tmp_path,monkeypatch):
    # Four synthetic origins per role, fake add-one corrector: software recovery
    # fixture only, never a measured atmospheric experiment or model inference.
    root=tmp_path/'root';out=root/'runs/software_fixture';out.mkdir(parents=True)
    calls=[]
    class View:
        origins={r:np.arange(0,24,6,dtype=np.int64) for r in e.ROLES}
        def __init__(self,root):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def array(self,role,base):return np.ones((4,60,7,18),np.float32)
    class Corrector:
        def __init__(self,root,base):self.base=base
        def predict(self,view,h,values,timings):calls.append((self.base,len(h)));return values.astype(float)+1
    for role in e.ROLES:
        folder=root/f'inputs/final/{role}';folder.mkdir(parents=True)
        np.save(folder/'origin_hour.npy',View.origins[role])
        for name in ['reference','DailyPersistence','Climatology']+e.BASES:
            np.save(folder/(name+'.npy'),np.ones((4,60,7,18),np.float64 if name=='reference' else np.float32))
    monkeypatch.setattr(e,'FinalTransferView',View);monkeypatch.setattr(e,'FrozenCorrector',Corrector)
    p.predict(root,out,{})
    before=p.b.files(out);assert len(calls)==4
    p.predict(root,out,{})
    assert len(calls)==4 and p.b.files(out)==before
    corrupted=out/f'predictions/{e.ROLES[0]}/{e.BASES[0]}__C1.npy';corrupted.write_bytes(b'bad')
    with pytest.raises(ValueError,match='Consolidated'):p.predict(root,out,{})

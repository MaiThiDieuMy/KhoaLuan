"""Engineering fixtures only; synthetic arrays are never research results/gold."""
import copy
from pathlib import Path
import json
import csv
import numpy as np
import pytest

from pipelines.weather import phase4b_preparation as p
from pipelines.weather import multilevel_dataset as d
from pipelines.weather import manual_era5_acquisition as m


@pytest.fixture(scope='module')
def baseline():return m.read(p.BASE/'request_manifest.json')


@pytest.mark.parametrize('cap,count',[(2,721),(3,623),(12,417)])
def test_group_exact_full_frozen_cohort(baseline,cap,count):
    selected=p.group_exact(baseline,cap)
    assert len(selected['requests'])==count
    assert p.coverage(selected)==p.coverage(baseline)
    assert m.dry_run(selected)['provider_calls']==0
    assert sum(r['uncompressed_float64_bytes'] for r in selected['requests'])==5696483752
    assert any(r['request']['year']==['2014'] for r in selected['requests'])
    assert sum(bool(r['existing_job_id']) for r in selected['requests'])==1
    assert max(r['expected_messages'] for r in selected['requests'])<120000


def test_full_month_preserves_pilot_reservation_and_cohort(baseline):
    alt=p.monthly_overfetch(baseline)
    src=p.coverage(baseline);new=p.coverage(alt)
    assert all(v<=new[k] for k,v in src.items())
    comparison=p.compare(alt,baseline,'fullmonth',True)
    assert comparison['temporal_overfetch_grid_values']>0
    assert comparison['known_existing_D0_overlap_grid_values_lower_bound']==0
    assert sum(bool(r['existing_job_id']) for r in alt['requests'])==1
    pilot=set()
    for r in baseline['requests']:
        if r['existing_job_id']:pilot.update(m.requested_hours(r['request']))
    for r in alt['requests']:
        if r['family'] in {'pressure','sp'} and not r['existing_job_id']:
            assert not pilot & m.requested_hours(r['request'])


def test_fullbox_is_ineligible_not_silent_duplicate(baseline):
    alt=p.monthly_overfetch(baseline,True)
    c=p.compare(alt,baseline,'fullbox',False)
    assert not c['eligible'] and c['known_existing_D0_overlap_grid_values_lower_bound']>0


def test_preflight_missing_is_not_DATA_READY(baseline,tmp_path):
    plan=copy.deepcopy(baseline);plan['output_root']=str(tmp_path/'not-created')
    result=d.preflight(plan)
    assert result['status']=='BLOCKED_MISSING_INPUTS' and not result['DATA_READY']
    assert len(result['missing'])==1153 and result['provider_calls']==0
    assert not (tmp_path/'not-created').exists()


def test_dry_run_new_scope_no_provider_import(baseline,tmp_path,monkeypatch):
    plan=p.group_exact(baseline);plan['scope_decision']={'status':'NOT_IN_SCOPE_FOR_PHASE4B'}
    path=tmp_path/'plan.json';path.write_text(json.dumps(plan))
    import builtins
    original=builtins.__import__
    def guarded(name,*args,**kwargs):
        if name.startswith('ecmwf'):pytest.fail('Provider imported in dry-run')
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',guarded)
    assert p.download(path)['requests']==417


def test_exact_history_and_gap_rejection():
    axis=np.arange(0,201,6,dtype=np.int64)
    assert len(d.history_indices(axis,162))==28
    with pytest.raises(ValueError,match='Missing exact'):d.history_indices(np.delete(axis,4),162)
    with pytest.raises(ValueError,match='strictly'):d.exact_indices([0,6,6],[6])


def test_hourly_complete_and_signed_interval():
    h=np.arange(19,25)
    assert d.aggregate_intervals(h,np.full(6,-2.),24)==-12
    with pytest.raises(ValueError):d.aggregate_intervals(h[:-1],np.ones(5),24)
    x=np.ones(6);x[3]=np.nan
    with pytest.raises(ValueError,match='nonfinite'):d.aggregate_intervals(h,x,24)


def test_below_ground_pressure_units_boundary():
    assert d.below_ground([85000,84999,100000],850).tolist()==[False,True,False]
    with pytest.raises(ValueError):d.below_ground([np.nan],500)


def test_normalization_unique_train_only_masks():
    a=np.array([[[[1.]]],[[[3.]]],[[[99999.]]]])
    q=np.zeros(a.shape,dtype=np.uint8)
    stats=d.fit_train_stats(a,q,[0,1,0])
    assert stats['mean']==[2.] and stats['std']==[1.] and stats['count']==[2]
    q[1]=d.BELOW_GROUND
    stats=d.fit_train_stats(a,q,[0,1])
    assert stats['mean']==[1.] and stats['count']==[1]


def test_purge_actual_label_intervals():
    valid=[dict(split=s,origin_hour=h) for s,h in [('train',0),('validation',366),('test',732)]]
    d.purge_check(valid)
    bad=copy.deepcopy(valid);bad[1]['origin_hour']=348
    with pytest.raises(ValueError,match='overlap'):d.purge_check(bad)


def test_independent_builder_real_pilot_qc():
    state=m.read(d.PILOT/'acquisition_state.json')['jobs']['pressure']
    row=dict(family='pressure',request=state['request'],short_names=['t','q','u','v','z'])
    assert d.validate_grib(d.ROOT/state['raw_path'],row)['messages']==280


def test_notebook_syntax_and_no_acquisition_or_training():
    nb=m.read(p.ROOT/'kaggle/weather_ai/phase4b/weather_ai_phase4b_qc.ipynb')
    for cell in nb['cells']:
        if cell['cell_type']=='code':
            source=''.join(cell['source']);compile(source,'phase4b_qc','exec')
            assert 'client.submit' not in source and 'train(' not in source and 'pip install' not in source
    assert 'manual_era5_acquisition' not in Path(d.__file__).read_text()


def test_builder_mocked_message_roundtrip(tmp_path,monkeypatch):
    """Small complete transformation fixture, NOT real dataset/skill evidence.

    Actual GRIB decoding independently tested on the real 280-message pilot;
    message iteration is mocked here to exercise join/aggregation/masks/windows.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq
    import eccodes as ec
    from datetime import datetime,timezone
    canon=tmp_path/'canonical';canon.mkdir()
    axis=np.arange(0,1801,6,dtype=np.int64)
    base=np.zeros((len(axis),7,6,3),dtype=np.float64)
    base[:,0]=290;base[:,1]=285;base[:,2]=1;base[:,3]=2;base[:,4]=2;base[:,5]=600;base[:,6]=-600
    np.save(canon/'states.npy',base);np.save(canon/'qc.npy',np.zeros(base.shape,dtype=np.uint8));np.save(canon/'valid_hour.npy',axis)
    schema={'latitude':[14.75,14.5,14.25,14,13.75,13.5],'longitude':[108.75,109,109.25]}
    (canon/'schema.json').write_text(json.dumps(schema))
    origins=[162,762,1362];splits=['train','validation','test'];windows=[]
    for h,s in zip(origins,splits):
        ix=int(h//6)
        windows.append(dict(sample_id=f'L28_H60_{h}',L=28,H=60,split=s,origin_index=ix,x_start_index=ix-27,
                            y_start_index=ix+1,y_end_index=ix+60,origin_hour=h,target_end_hour=h+360))
    pq.write_table(pa.Table.from_pylist(windows),canon/'windows.parquet')
    (canon/'manifest.json').write_text(json.dumps({'files':{f.name:{'sha256':m.sha(f),'bytes':f.stat().st_size} for f in canon.iterdir()}}))
    required=sorted({h-k*6 for h in origins for k in range(28)})
    req=tmp_path/'required.csv'
    with req.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['valid_hour']);w.writeheader();w.writerows({'valid_hour':h} for h in required)
    monkeypatch.setattr(d,'CANON',canon);monkeypatch.setattr(d,'REQ',req)
    # No real input download. Fixture messages and receipts are isolated in pytest tmp.
    fullgrid=sorted(m.coordinates([19,104,9,114]))
    tiles=p.old.TILES
    descriptors=[]
    vals={'2t':290,'2d':285,'10u':1,'10v':2,'tp':.001,'ssr':100,'str':-100,
          'sp':100000,'t':280,'q':.005,'u':2,'v':3,'z':50000}
    for h in required:
        for lev in [850,500]:
            for v in ['t','q','u','v','z']:descriptors.append((h,v,lev,fullgrid))
        descriptors.append((h,'sp',0,fullgrid))
        for area in tiles.values():
            grid=sorted(m.coordinates(area))
            for v in ['2t','2d','10u','10v']:descriptors.append((h,v,0,grid))
            for k in range(6):
                for v in ['tp','ssr','str']:descriptors.append((h-k,v,0,grid))
    # Each fixture source represents one tile/family so duplicate identities remain meaningful.
    source_groups={}
    for item in descriptors:
        h,v,l,grid=item
        family='pressure' if l else 'sp' if v=='sp' else 'surface_hourly' if v in ['tp','ssr','str'] else 'surface_instant'
        key=(family,tuple(grid))
        source_groups.setdefault(key,[]).append(item)
    fixtures=[];by_file={}
    for i,((family,grid),items) in enumerate(source_groups.items()):
        path=tmp_path/f'software_fixture_{i}.bin';path.write_bytes(b'engineering-only')
        tile='D1' if len(grid)==1681 else str(i)
        fixtures.append((path,dict(family=family,tile=tile),'fixture-not-a-weather-source'))
        by_file[str(path)]=iter(items)
    monkeypatch.setattr(d,'preflight',lambda plan:{'missing':[]})
    monkeypatch.setattr(d,'finalized_sources',lambda plan:fixtures)
    monkeypatch.setattr(ec,'codes_grib_new_from_file',lambda f:next(by_file[str(Path(f.name))],None))
    def get(g,k):
        h,v,l,grid=g;dt=datetime.fromtimestamp(h*3600,timezone.utc)
        return {'shortName':v,'level':l,'validityDate':int(dt.strftime('%Y%m%d')),'validityTime':int(dt.strftime('%H%M')),
                'dataDate':int(dt.strftime('%Y%m%d')),'dataTime':int(dt.strftime('%H%M')),'units':'fixture',
                'startStep':0,'endStep':1 if v in ['tp','ssr','str'] else 0,'stepType':'accum' if v in ['tp','ssr','str'] else 'instant'}[k]
    monkeypatch.setattr(ec,'codes_get',get)
    monkeypatch.setattr(ec,'codes_get_array',lambda g,k:np.array([xy[0 if k=='latitudes' else 1] for xy in g[3]]))
    monkeypatch.setattr(ec,'codes_get_values',lambda g:np.full(len(g[3]),vals[g[1]],dtype=np.float64))
    monkeypatch.setattr(ec,'codes_release',lambda g:None)
    out=tmp_path/'mock_dataset'
    result=d.build({'requests':[]},out)
    assert result['origins']==3
    a=np.load(out/'states.npy',mmap_mode='r',allow_pickle=False)
    assert a.shape==(84,17,41,41)
    assert a[0,4,0,0]==6 and a[0,6,0,0]==-600
    assert a[0,4,17,19]==2  # canonical D0 unchanged, distinct from fixture halo
    a._mmap.close()
    assert m.read(out/'normalization.json')['train_state_indices']==list(range(28))

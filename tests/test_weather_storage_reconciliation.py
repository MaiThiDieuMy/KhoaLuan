"""Pure planning, local GRIB and mocked-client tests. Never contact CDS."""
import copy
from pathlib import Path
import pytest

from pipelines.weather import manual_era5_acquisition as m
from pipelines.weather import storage_reconciliation as s


def hours(*dates):
    from datetime import datetime
    return {int(datetime.fromisoformat(x).timestamp()//3600) for x in dates}


def test_cartesian_partition_partial_days_month_boundary():
    want=hours('2020-01-31T18:00:00+00:00','2020-02-01T00:00:00+00:00',
               '2020-02-02T00:00:00+00:00','2020-02-02T06:00:00+00:00')
    parts=s.chunks(want)
    assert len(parts)==3
    got=set()
    for part in parts:
        hh=m.requested_hours(part)
        assert not got & hh
        got |= hh
    assert got==want


def test_referenced_external_archive_included_without_absence_inference(tmp_path):
    root=tmp_path/'repo';root.mkdir()
    archive=tmp_path/'existing.zip';archive.write_bytes(b'existing')
    records=[dict(path=str(archive),real_path=str(archive)),
             dict(path='missing',real_path=str(tmp_path/'unobserved.zip'))]
    found,errors=s.external_files(records,root)
    assert len(found)==1 and found[0]['bytes']==8
    assert errors[0]['status']=='STORAGE_UNVERIFIED'


def test_hourly_support_requires_all_six_intervals():
    h=next(iter(hours('2020-02-01T00:00:00+00:00')))
    assert s.hourly_support({h})==set(range(h-5,h+1))
    assert len(s.hourly_support({h,h+6}))==12
    assert min(s.hourly_support({h}))==h-5
    assert s.stamp(h-5).day==31


def test_spatial_exact_disjoint_cover_excludes_existing_D0():
    d0=m.coordinates(s.D0);d1=m.coordinates(s.D1)
    assert len(d0)==18 and len(d1)==1681 and d0<d1
    union=set()
    for area in s.TILES.values():
        pts=m.coordinates(area)
        assert not pts & (union|d0)
        union |= pts
    assert len(union)==1663 and union==d1-d0


@pytest.mark.parametrize('area',[[19,104,9,114.1],[8,104,9,114],[19,115,9,114]])
def test_grid_invalid(area):
    with pytest.raises(ValueError):m.coordinates(area)


def plan_fixture():
    state=m.read(s.ROOT/'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/acquisition_state.json')
    pilot=m.requested_hours(state['jobs']['pressure']['request'])
    required=pilot|hours('2014-01-01T06:00:00+00:00','2026-06-30T18:00:00+00:00')
    return s.make_requests(required,pilot,state['jobs']['surface_pressure'],Path('unused_manual_output')),required,pilot


def test_minimal_plan_reuses_pilot_and_existing_job():
    plan,required,pilot=plan_fixture()
    assert m.dry_run(plan)['provider_calls']==0
    got={}
    for r in plan['requests']:
        got.setdefault((r['family'],r['tile']),set()).update(m.requested_hours(r['request']))
    assert got['pressure','D1']==required-pilot
    assert got['sp','D1']==required
    for tile in s.TILES:
        assert got['surface_instant',tile]==required
        assert got['surface_hourly',tile]==s.hourly_support(required)
    resumed=[r for r in plan['requests'] if r['existing_job_id']]
    assert len(resumed)==1 and m.requested_hours(resumed[0]['request'])==pilot
    assert '2014' in {r['request']['year'][0] for r in plan['requests']}
    assert plan['execute_authorized'] is False


def test_dry_run_reject_duplicate_and_changed_fingerprint():
    plan,_,_=plan_fixture()
    bad=copy.deepcopy(plan);bad['requests'].append(bad['requests'][0])
    with pytest.raises(ValueError,match='Duplicate'):m.dry_run(bad)
    bad=copy.deepcopy(plan);bad['requests'][0]['request']['day']=['02']
    with pytest.raises(ValueError,match='fingerprint'):m.dry_run(bad)


def test_atomic_finalize_never_overwrites(tmp_path):
    part=tmp_path/'x.partial';target=tmp_path/'x.grib'
    part.write_bytes(b'new');target.write_bytes(b'original')
    with pytest.raises(FileExistsError):m.finalize(part,target)
    assert target.read_bytes()==b'original' and part.read_bytes()==b'new'


def test_atomic_finalize_success(tmp_path):
    part=tmp_path/'x.partial';target=tmp_path/'x.grib';part.write_bytes(b'new')
    m.finalize(part,target)
    assert target.read_bytes()==b'new' and not part.exists()


def test_uncertain_post_never_retried(tmp_path):
    plan,_,_=plan_fixture();row=next(r for r in plan['requests'] if not r['existing_job_id'])
    class Fake:
        calls=0
        def submit(self,*a):
            self.calls+=1
            raise TimeoutError('sensitive URL that must never be logged')
    client=Fake()
    with pytest.raises(TimeoutError):m.run_one(plan,row,tmp_path,client_factory=lambda:client)
    with pytest.raises(ValueError,match='Uncertain POST'):
        m.run_one(plan,row,tmp_path,client_factory=lambda:client)
    assert client.calls==1
    assert all('sensitive' not in p.read_text() for p in tmp_path.rglob('*.json'))


def test_resume_existing_job_no_submit(tmp_path):
    plan,_,_=plan_fixture();row=next(r for r in plan['requests'] if r['existing_job_id'])
    class Remote:
        collection_id=row['dataset'];request=row['request'];status='failed'
    class Fake:
        def get_remote(self,job):
            assert job==row['existing_job_id'];return Remote()
        def submit(self,*a):pytest.fail('Existing job must never resubmit')
    with pytest.raises(RuntimeError,match='terminal state'):
        m.run_one(plan,row,tmp_path,client_factory=Fake,sleep=lambda t:None)
    saved=list(tmp_path.rglob('*.job.json'))
    assert len(saved)==1 and m.read(saved[0])['job_id']==row['existing_job_id']


def test_request_lock_survives_stale_file_and_releases_on_close(tmp_path):
    path=tmp_path/'saved.lock';path.write_text('old stopped process')
    handle=m.request_lock(path)
    try:
        with pytest.raises(RuntimeError,match='LOCKED'):m.request_lock(path)
    finally:handle.close()
    resumed=m.request_lock(path);resumed.close()


def test_wrong_resume_binding_stops(tmp_path):
    plan,_,_=plan_fixture();row=next(r for r in plan['requests'] if r['existing_job_id'])
    class Remote:
        collection_id='wrong';request={}
    class Fake:
        def get_remote(self,job):return Remote()
    with pytest.raises(ValueError,match='mismatch'):
        m.run_one(plan,row,tmp_path,client_factory=Fake)


def test_existing_file_requires_checksum_and_numeric_qc(tmp_path,monkeypatch):
    target=tmp_path/'file.grib';receipt=target.with_suffix('.receipt.json')
    target.write_bytes(b'raw');row={'id':'test'}
    with pytest.raises(ValueError,match='lacks'):m.validate_existing(target,receipt,row)
    q={'status':'PASS_ACQUISITION_QC'}
    m.save(receipt,{'request_id':'test','sha256':m.sha(target),'bytes':3,'qc':q})
    monkeypatch.setattr(m,'numerical_qc',lambda *a:q)
    assert m.validate_existing(target,receipt,row)['bytes']==3
    target.write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum'):m.validate_existing(target,receipt,row)


def test_full_local_pilot_grib_metadata_numeric_qc():
    state=m.read(s.ROOT/'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/acquisition_state.json')
    job=state['jobs']['pressure']
    row=dict(family='pressure',request=job['request'],short_names=['t','q','u','v','z'])
    path=s.ROOT/job['raw_path']
    assert m.sha(path)==job['sha256']
    qc=m.numerical_qc(path,row)
    assert qc['messages']==280 and qc['status']=='PASS_ACQUISITION_QC'
    assert qc['below_ground_qc']=='PENDING_JOINT_DATASET_QC'


def test_truncated_pilot_fails_closed(tmp_path):
    state=m.read(s.ROOT/'data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/acquisition_state.json')
    job=state['jobs']['pressure'];target=tmp_path/'empty.grib';target.write_bytes(b'')
    with pytest.raises(ValueError,match='Missing GRIB messages'):
        m.numerical_qc(target,dict(family='pressure',request=job['request'],short_names=['t','q','u','v','z']))


def test_plan_deterministic():
    p,_,_=plan_fixture();q,_,_=plan_fixture()
    assert m.digest(p)==m.digest(q)

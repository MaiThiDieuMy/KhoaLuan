"""Maintenance orchestration fixtures; no weather training/provider calls."""
from datetime import datetime,timezone,timedelta
import json
from types import SimpleNamespace
import numpy as np
import pytest
from pipelines.weather import surface_operations as o
from pipelines.weather import surface_source_comparison as ref


def test_daily_requests_cover_native_times_without_duplicate_or_overfetch():
    rows=o.daily_rows('2026-11-21')+o.daily_rows('2026-11-22')
    assert len(rows)==6
    assert ref.acquisition.dry_run({'requests':rows})['status']=='PASS'
    axis=o.day_hours('2026-11-21')+o.day_hours('2026-11-22')
    got={t:set() for t in ref.d.f.TARGETS}
    for r in rows:
        for t in r['short_names']:
            times=ref.acquisition.requested_hours(r['request'])
            assert not got[t]&times;got[t]|=times
    for t in got:
        assert got[t]==(set(axis) if t in ref.d.f.TARGETS[:4] else {h-i for h in axis for i in range(6)})


def test_os_lease_releases_and_atomic_status(tmp_path):
    with o.lease(tmp_path):
        with pytest.raises(RuntimeError,match='ANOTHER'): 
            with o.lease(tmp_path):pass
    with o.lease(tmp_path):pass
    o.save(tmp_path/'status.json',dict(status='PASS'))
    assert o.read(tmp_path/'status.json')['status']=='PASS'
    assert not list(tmp_path.glob('*.tmp'))


def test_current_ifs_only_probes_no_model_or_grib_redownload(tmp_path,monkeypatch):
    from pipelines.weather import surface_current as c
    from pipelines.weather import surface_initial_state as d
    clock=datetime(2026,11,28,1,tzinfo=timezone.utc)
    monkeypatch.setattr(o,'STATE',tmp_path);monkeypatch.setattr(o,'now',lambda:clock)
    monkeypatch.setattr(o,'disk_guard',lambda p:None)
    monkeypatch.setattr(d.Delivery,'index',lambda self,i,s:[])
    monkeypatch.setattr(d,'index_field',lambda *a:None)
    monkeypatch.setattr(c.IssuedForecasts,'latest',lambda self,**kw:(SimpleNamespace(point=SimpleNamespace(issue_time=clock.replace(hour=0),run_id='fixture')),{}))
    monkeypatch.setattr(c,'refresh',lambda **kw:pytest.fail('Same origin must not download/infer'))
    assert o.ifs_update()['status']=='CURRENT_NO_REDOWNLOAD'


def test_era5_pending_uses_stable_single_request_no_old_jobs(tmp_path,monkeypatch):
    state=tmp_path/'ops';lake=tmp_path/'lake'
    monkeypatch.setattr(o,'STATE',state);monkeypatch.setattr(o,'disk_guard',lambda p:None)
    document=dict(id=ref.DATASET,extent=dict(temporal=dict(interval=[['1940-01-01T00:00:00+00:00','2026-11-22T00:00:00+00:00']])))
    monkeypatch.setattr(ref,'catalogue',lambda:(document,dict(test_fixture=True)))
    seen=[]
    def download(row,archive,factory):
        seen.append(row);return dict(status='WAITING_PROVIDER_JOB')
    monkeypatch.setattr(o,'_download_row',download)
    for _ in range(2):assert o.era5_update(lake=lake)['status']=='WAITING_PROVIDER_JOB'
    assert seen[0]['id']==seen[1]['id']
    assert seen[0]['family']=='surface_instant' and 'sp' not in seen[0]['short_names']
    assert len(list((state/'catalogue').glob('*.json')))==2


def test_era5_canonical_publishes_new_four_states_keeps_signed_and_maturity(tmp_path,monkeypatch):
    x=np.ones((8,7,6,3));x[:,0]=300;x[:,1]=290;x[:,6]=-20
    monkeypatch.setattr(ref,'read_reference',lambda paths,h:(x,'0005'))
    rows=o.daily_rows('2026-11-21')+o.daily_rows('2026-11-22');archive=tmp_path/'raw';archive.mkdir()
    for r in rows:
        p=archive/r['output'];p.write_bytes(b'synthetic GRIB fixture placeholder')
        o.save(p.with_suffix('.receipt.json'),dict(retrieved_at_utc='2026-11-28T01:00:00+00:00'))
    result=o._publish_window('2026-11-22',rows,archive,tmp_path/'lake')
    folder=tmp_path/'lake/states/2026-11-22/0005'
    assert result['preliminary'] and result['values']==504
    assert o.verify_state(folder)['expver']=='0005'
    with np.load(folder/'states.npz') as z:assert np.all(z['values'][:,6]==-20)
    assert o._publish_window('2026-11-22',rows,archive,tmp_path/'lake')==result
    (folder/'states.npz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):o.verify_state(folder)


def test_tick_era5_failure_does_not_stop_ifs_and_no_daily_duplicate(tmp_path,monkeypatch):
    clock=datetime(2026,11,28,1,tzinfo=timezone.utc)
    monkeypatch.setattr(o,'STATE',tmp_path);monkeypatch.setattr(o,'now',lambda:clock)
    o.save(tmp_path/'era5_status.json',dict(status='PASS',started_at=clock.isoformat(),result=dict(status='ERA5_ARCHIVE_CURRENT')))
    o.save(tmp_path/'era5-final_status.json',dict(status='PASS',started_at=clock.isoformat(),result=dict(status='NO_MATURE_PRELIMINARY_DAYS_FOR_FINAL_RECONCILIATION')))
    calls=[]
    monkeypatch.setattr(o.subprocess,'run',lambda args,**kw:(calls.append(args) or SimpleNamespace(returncode=0)))
    assert o.tick()['jobs']==[dict(job='ifs',exit_code=0)]
    assert calls[0][-1]=='ifs-update'


def test_label_packet_retains_missing_not_zero(tmp_path,monkeypatch):
    from pipelines.weather import surface_current as c
    from test_surface_current import fixture_store
    store=tmp_path/'store';fixture_store(store)
    monkeypatch.setattr(c,'STORE',store);monkeypatch.setattr(o,'STATE',tmp_path/'ops');monkeypatch.setattr(o,'LAKE',tmp_path/'empty')
    result=o.label_issued()
    assert result['issues'][0]['missing_values']==7560
    packet=next((tmp_path/'ops/labels').glob('*/*/labels.npz'))
    with np.load(packet) as z:
        assert np.isnan(z['reference']).all() and not z['reference_finite'].any()


def test_maintenance_error_never_logs_provider_secret(tmp_path,monkeypatch):
    monkeypatch.setattr(o,'STATE',tmp_path)
    def fail():raise ValueError('secret token + signed URL')
    monkeypatch.setattr(o,'era5_update',fail)
    r=o.execute('era5')
    assert r['status']=='FAILED' and 'secret' not in json.dumps(r)


def test_ifs_probes_full_history_and_rolls_back_origin_when_recent_window_missing(tmp_path,monkeypatch):
    from pipelines.weather import surface_current as c
    from pipelines.weather import surface_initial_state as d
    clock=datetime(2026,11,28,12,tzinfo=timezone.utc);refreshed=[]
    monkeypatch.setattr(o,'STATE',tmp_path);monkeypatch.setattr(o,'now',lambda:clock)
    monkeypatch.setattr(o,'disk_guard',lambda p:None)
    monkeypatch.setattr(d.Delivery,'index',lambda self,issue,step:[])
    def field(rows,target,issue,step):
        if target=='2t' and issue==clock-timedelta(hours=42):raise ValueError('Expected exactly one indexed field: 2t')
    monkeypatch.setattr(d,'index_field',field)
    def latest(self,**kw):
        if not refreshed:raise FileNotFoundError('no issued packet')
        return SimpleNamespace(point=SimpleNamespace(issue_time=datetime.fromisoformat(refreshed[0]))),{}
    monkeypatch.setattr(c.IssuedForecasts,'latest',latest)
    monkeypatch.setattr(c,'refresh',lambda origin:(refreshed.append(origin) or dict(status='fixture_forward')))
    result=o.ifs_update()
    assert result['issue_time']==(clock-timedelta(hours=48)).isoformat()
    assert len(refreshed)==1


def test_ifs_provider_delay_keeps_older_valid_packet_without_model_work(tmp_path,monkeypatch):
    from pipelines.weather import surface_current as c
    from pipelines.weather import surface_initial_state as d
    clock=datetime(2026,11,28,12,tzinfo=timezone.utc)
    monkeypatch.setattr(o,'STATE',tmp_path);monkeypatch.setattr(o,'now',lambda:clock)
    monkeypatch.setattr(o,'disk_guard',lambda p:None)
    point=SimpleNamespace(issue_time=clock-timedelta(hours=72),run_id='saved_fixture')
    monkeypatch.setattr(c.IssuedForecasts,'latest',lambda self,**kw:(SimpleNamespace(point=point),{}))
    def timeout(*a):raise TimeoutError('provider unavailable')
    monkeypatch.setattr(d.Delivery,'index',timeout)
    monkeypatch.setattr(c,'refresh',lambda **kw:pytest.fail('A saved usable packet must not be recomputed'))
    result=o.ifs_update()
    assert result['status']=='SAVED_FORECAST_STILL_COVERS_FUTURE'
    assert result['issue_time']==point.issue_time.isoformat()
    assert result['valid_until']==(clock+timedelta(hours=288)).isoformat()


def test_watcher_waits_across_polls_then_downloads_without_deadline(tmp_path,monkeypatch):
    monkeypatch.setattr(o,'STATE',tmp_path)
    clock=[datetime(2026,11,28,1,tzinfo=timezone.utc)]
    monkeypatch.setattr(o,'now',lambda:clock[0])
    calls=[];delays=[]
    def update():
        calls.append('same-saved-job')
        return dict(status='WAITING_PROVIDER_JOB' if len(calls)<3 else 'ERA5_DAILY_STATES_ARCHIVED',request_id='fixed')
    def sleep(seconds):
        delays.append(seconds);clock[0]+=timedelta(seconds=seconds)
    monkeypatch.setattr(o,'era5_update',update)
    monkeypatch.setattr(o,'era5_finalize',lambda:dict(status='NO_MATURE_PRELIMINARY_DAYS_FOR_FINAL_RECONCILIATION'))
    monkeypatch.setattr(o,'ifs_update',lambda:pytest.fail('Watcher must not touch forecast inference'))
    o.era5_watch(sleep=sleep,max_cycles=4)
    assert len(calls)==3 and delays==[60,60,60]
    result=o.read(tmp_path/'era5_status.json')
    assert result['work_state']=='COMPLETED'
    assert o.read(tmp_path/'era5_watcher.json')['overall_wait_deadline'] is None
    # A fresh watcher process resumes the persisted cadence rather than starting new work.
    o.era5_watch(sleep=sleep,max_cycles=1)
    assert len(calls)==3


def test_watcher_error_is_visible_and_retries_later_without_spinning(tmp_path,monkeypatch):
    monkeypatch.setattr(o,'STATE',tmp_path)
    clock=[datetime(2026,11,28,1,tzinfo=timezone.utc)]
    monkeypatch.setattr(o,'now',lambda:clock[0])
    calls=[]
    def fail():calls.append(1);raise RuntimeError('PROVIDER_REQUIRES_ATTENTION')
    monkeypatch.setattr(o,'era5_update',fail)
    monkeypatch.setattr(o,'era5_finalize',lambda:dict(status='NO_MATURE_PRELIMINARY_DAYS_FOR_FINAL_RECONCILIATION'))
    def sleep(seconds):clock[0]+=timedelta(seconds=seconds)
    o.era5_watch(sleep=sleep,max_cycles=3)
    assert len(calls)==1
    assert o.read(tmp_path/'era5_status.json')['status']=='FAILED'


@pytest.mark.parametrize('outcome',['nonzero','timeout','success'])
def test_tick_propagates_failed_child_or_timeout_instead_of_reporting_success(tmp_path,monkeypatch,outcome):
    from types import SimpleNamespace
    monkeypatch.setattr(o,'STATE',tmp_path)
    def child(*args,**kwargs):
        if outcome=='timeout':raise o.subprocess.TimeoutExpired('fixture',600)
        return SimpleNamespace(returncode=1 if outcome=='nonzero' else 0)
    monkeypatch.setattr(o.subprocess,'run',child)
    result=o.tick()
    assert result['status']==('TICK_COMPLETED' if outcome=='success' else 'FAILED')

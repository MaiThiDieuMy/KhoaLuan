"""Coordinator safeguards with isolated fake providers, never CDS job submissions."""
from datetime import datetime, timezone

import pytest

from pipelines.weather import surface_collection as c


NOW = datetime(2026,11,28,14,tzinfo=timezone.utc)
ORIGIN = '2026-11-28T06:00:00+00:00'


def fixture(monkeypatch,tmp_path):
    calls={'probe':0,'collect':0,'fetch':0}
    def probe(now,output):
        calls['probe']+=1
        return datetime.fromisoformat(ORIGIN)
    def collect(output,origin,raw):
        calls['collect']+=1
        return dict(origin_time=origin,finite_values=1008,downloaded_bytes=123)
    def candidate(folder):return dict(origin_time=ORIGIN,payload_sha256='fixture'),{}
    def prepare(folder,output):output.mkdir(parents=True)
    def fetch(plan):
        calls['fetch']+=1
        return dict(status='WAITING_PROVIDER_REFERENCE')
    monkeypatch.setattr(c,'latest_origin',probe)
    monkeypatch.setattr(c.delivery,'collect',collect)
    monkeypatch.setattr(c.reference,'load_candidate',candidate)
    monkeypatch.setattr(c.reference,'prepare',prepare)
    monkeypatch.setattr(c.reference,'fetch',fetch)
    monkeypatch.setattr(c,'snapshot',lambda output,result:None)
    monkeypatch.setattr(c,'experiment_enabled',lambda:True)
    monkeypatch.setattr(c,'forecast_candidate',lambda folder:dict(status='EXPERIMENTAL_FORECAST_STORED',output_directory='fake-forecast'))
    monkeypatch.setattr(c,'advance_forecast',lambda folder:dict(status='WAITING_PROVIDER_REFERENCE'))
    return calls


def test_daily_collection_then_reference_retry_without_download(monkeypatch,tmp_path):
    calls=fixture(monkeypatch,tmp_path)
    first=c.tick(tmp_path,None,now=NOW)
    second=c.tick(tmp_path,None,now=NOW.replace(hour=15))
    assert first['collection']['status']=='COLLECTED'
    assert second['collection']['status']=='ALREADY_COLLECTED_THIS_DAILY_SLOT'
    assert calls==dict(probe=1,collect=1,fetch=2)
    assert second['unique_origins']==1 and second['paired_windows']==0


def test_vietnam_daily_boundary_and_same_origin_no_redownload(monkeypatch,tmp_path):
    assert c.collection_slot(NOW.replace(hour=13,minute=29))=='2026-11-27'
    assert c.collection_slot(NOW.replace(hour=13,minute=30))=='2026-11-28'
    calls=fixture(monkeypatch,tmp_path)
    c.tick(tmp_path,None,now=NOW)
    result=c.tick(tmp_path,None,now=NOW.replace(day=29))
    assert result['collection']['status']=='ORIGIN_ALREADY_SAVED_NO_GRIB_REDOWNLOAD'
    assert calls['collect']==1 and calls['probe']==2


def test_reference_failure_does_not_prevent_collection(monkeypatch,tmp_path):
    calls=fixture(monkeypatch,tmp_path)
    def failure(plan):raise TimeoutError('sensitive, do not serialize')
    monkeypatch.setattr(c.reference,'fetch',failure)
    result=c.tick(tmp_path,None,now=NOW)
    assert calls['collect']==1
    assert result['errors'][0]['stage']=='REFERENCE'
    assert result['status']=='COMPLETED_WITH_RETRYABLE_ERRORS'
    assert 'sensitive' not in (tmp_path/'state.json').read_text()


def test_collection_failure_does_not_prevent_saved_reference(monkeypatch,tmp_path):
    fixture(monkeypatch,tmp_path)
    state=dict(schema=1,candidates={ORIGIN:dict(candidate_run='saved',plan='plan',compared=False)},last_collection_slot=None)
    c.save(tmp_path/'state.json',state)
    def failure(*args):raise ConnectionError('do not serialize')
    monkeypatch.setattr(c,'latest_origin',failure)
    result=c.tick(tmp_path,None,now=NOW)
    assert result['errors'][0]['stage']=='IFS_COLLECTION'
    assert len(result['references'])==1
    assert c.status(tmp_path)['last_collection_slot'] is None


def test_pending_remote_job_stops_tick_without_resubmit_loop(monkeypatch,tmp_path):
    calls=fixture(monkeypatch,tmp_path)
    def fetch(plan):
        calls['fetch']+=1
        return dict(status='WAITING_PROVIDER_JOB',job_id='same-job')
    monkeypatch.setattr(c.reference,'fetch',fetch)
    c.tick(tmp_path,None,now=NOW)
    assert calls['fetch']==1


def test_six_completed_requests_then_compare_next_tick(monkeypatch,tmp_path):
    calls=fixture(monkeypatch,tmp_path)
    def fetch(plan):
        calls['fetch']+=1
        if calls['fetch']<=6:return dict(qc=dict(status='PASS_ACQUISITION_QC'))
        return dict(status='REFERENCES_DOWNLOADED_RUN_COMPARE')
    monkeypatch.setattr(c.reference,'fetch',fetch)
    monkeypatch.setattr(c.reference,'compare',lambda p,o:dict(status='EXPERIMENTAL_PAIRED_INPUT_COMPARISON'))
    c.tick(tmp_path,None,now=NOW)
    assert calls['fetch']==6
    result=c.tick(tmp_path,None,now=NOW.replace(hour=15))
    assert result['paired_windows']==1 and calls['fetch']==7
    c.tick(tmp_path,None,now=NOW.replace(hour=16))
    assert calls['fetch']==7


def test_operating_system_lease_prevents_overlap_and_releases(tmp_path):
    lock=tmp_path/'lock'
    with c.lease(lock):
        with pytest.raises(c.CollectionBusy):
            with c.lease(lock):pytest.fail('Overlapping collection must stop')
    with c.lease(lock):pass


def test_naive_clock_rejected_before_collection(tmp_path):
    with pytest.raises(ValueError):c.tick(tmp_path,None,now=NOW.replace(tzinfo=None))


def test_forecast_failure_keeps_collection_and_input_reference_running(monkeypatch,tmp_path):
    calls=fixture(monkeypatch,tmp_path)
    def failure(folder):raise RuntimeError('private details')
    monkeypatch.setattr(c,'forecast_candidate',failure)
    result=c.tick(tmp_path,None,now=NOW)
    assert calls['collect']==1 and calls['fetch']==1
    assert result['errors'][0]['stage']=='EXPERIMENTAL_FORECAST'
    assert 'private details' not in (tmp_path/'state.json').read_text()


def test_archived_forecast_does_not_repeat_inference_on_hourly_tick(monkeypatch,tmp_path):
    fixture(monkeypatch,tmp_path)
    calls=[]
    def forecast(folder):
        calls.append(folder)
        return dict(status='EXPERIMENTAL_FORECAST_STORED',output_directory='saved')
    monkeypatch.setattr(c,'forecast_candidate',forecast)
    first=c.tick(tmp_path,None,now=NOW)
    second=c.tick(tmp_path,None,now=NOW.replace(hour=15))
    assert len(calls)==1 and first['inference'] is True and second['inference'] is False

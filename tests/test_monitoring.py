from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import pytest
from prometheus_client import CollectorRegistry, generate_latest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from pipelines import monitoring
from app.api.routes import admin
from app.core.database import Base
from app.models import AdminOperation
from app.services.llm.gemini import GeminiClient, GeneratedAdvisoryPlan, LLMUnavailableError


@pytest.mark.parametrize('text,expected', [('0B',0),('1.5MiB',1572864),('2kB',2000),('2GB',2e9),('NaN',None),('bad',None)])
def test_docker_units_do_not_confuse_si_and_binary(text, expected):
    assert monitoring.byte_value(text) == expected


def test_docker_inventory_is_project_scoped_and_stopped_resources_remain_unknown():
    calls=[]
    def run(args):
        calls.append(args)
        if args[0]=='ps': return 'abc123\ndef456\n'
        if args[0]=='inspect':
            assert '.Config.Env' not in args[2] and '.State.Health.Status' not in args[2]
            return '\n'.join(json.dumps(row) for row in [dict(id='abc123-full',name='/api',service='backend',state='running',health='healthy',restarts=1),dict(id='def456-full',name='/worker',service='admin-worker',state='exited',health='none',restarts=0)])
        assert args[0]=='stats' and args[-1]=='abc123-full'
        return json.dumps(dict(ID='abc123',CPUPerc='150.2%',MemUsage='2MiB / 8GiB',NetIO='2kB / 3MB',BlockIO='0B / 5kB',PIDs='12'))
    result=monitoring.docker_snapshot(run=run)
    assert 'label=com.docker.compose.project=agro-weather' in calls[0]
    assert result['status']=='connected'
    one,two=result['containers']
    assert one['cpu_percent']==150.2 and one['memory_bytes']==2097152
    assert one['network_rx_bytes']==2000 and one['pids']==12
    assert two['cpu_percent'] is None and two['memory_bytes'] is None
    assert 'id' not in one


def test_docker_failure_is_unknown_not_zero_containers():
    def fail(_): raise OSError('private failure')
    result=monitoring.docker_snapshot(run=fail)
    assert result['status']=='unavailable' and result['containers']==[]
    assert 'private failure' not in str(result)


def test_worker_pulse_releases_and_records_intentional_stop(tmp_path):
    with monitoring.worker_pulse('admin-worker', tmp_path) as pulse:
        pulse.update('processing','rag_verify'); pulse.write()
        row=monitoring.read_json(tmp_path/'workers/admin-worker.json')
        assert row['phase']=='processing' and row['status']=='RUNNING'
    assert monitoring.read_json(tmp_path/'workers/admin-worker.json')['status']=='STOPPED'


def test_worker_fresh_stale_future_and_absence_are_distinct(tmp_path):
    now=datetime(2026,12,13,tzinfo=timezone.utc)
    p=tmp_path/'.runtime/weather_surface_training/worker.json'
    monitoring.atomic_json(p,dict(heartbeat_at=(now-timedelta(seconds=20)).isoformat(),status='WATCHING'))
    rows,_=monitoring.worker_snapshot(tmp_path,now)
    assert next(r for r in rows if r['worker']=='surface-training')['state']=='online'
    assert next(r for r in rows if r['worker']=='admin-worker')['state']=='unobserved'
    rows,_=monitoring.worker_snapshot(tmp_path,now+timedelta(seconds=100))
    assert next(r for r in rows if r['worker']=='surface-training')['state']=='stale'
    rows,_=monitoring.worker_snapshot(tmp_path,now-timedelta(seconds=100))
    assert next(r for r in rows if r['worker']=='surface-training')['state']=='unobserved'


def test_exported_counter_units_and_labels_are_parseable():
    snapshot=dict(checked_at=datetime.now(timezone.utc).isoformat(),host=dict(cpu_percent=24,volumes=[dict(volume='C:\\',free_bytes=2,total_bytes=4,used_percent=50)],interfaces=[dict(interface='adapter',rx_bytes=123,tx_bytes=456)]),docker=dict(status='connected',containers=[]),workers=[])
    registry=CollectorRegistry(); registry.register(monitoring.SnapshotCollector(lambda:snapshot))
    payload=generate_latest(registry).decode()
    assert 'agro_host_cpu_percent 24.0' in payload
    assert 'agro_host_network_rx_bytes_total{interface="adapter"} 123.0' in payload
    assert payload.count('# HELP agro_host_volume_free_bytes ')==1
    assert 'password' not in payload


def test_infrastructure_contract_is_sanitized_and_staleness_explicit(monkeypatch):
    now=datetime(2026,12,13,tzinfo=timezone.utc)
    raw=dict(checked_at=(now-timedelta(seconds=100)).isoformat(),host=dict(status='available',platform='Windows',password='SECRET'),docker=dict(status='connected',containers=[dict(name='api',service='backend',state='running',env='SECRET')]),workers=[dict(worker='surface-training',heartbeat_at=(now-timedelta(seconds=120)).isoformat(),state='online',secret='SECRET')],provider_url='SECRET')
    monkeypatch.setattr(admin,'_http_json',lambda *_args:raw)
    result=admin._infrastructure_monitoring(SimpleNamespace(),now)
    assert result['status']=='stale' and result['workers'][0]['state']=='stale'
    assert 'SECRET' not in str(result)
    raw['checked_at']=(now+timedelta(seconds=2)).isoformat()
    assert admin._infrastructure_monitoring(SimpleNamespace(),now)['status']=='unavailable'


def test_queue_counts_job_scope_and_completion_clock_without_executing_jobs():
    now=datetime(2026,12,13,tzinfo=timezone.utc); engine=create_engine('sqlite://'); Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        session.add_all([
            AdminOperation(operation_type='rag_verify',status='queued',created_at=now-timedelta(days=2)),
            AdminOperation(operation_type='weather_update',status='running',started_at=now-timedelta(minutes=2)),
            AdminOperation(operation_type='model_verify',status='completed',created_at=now-timedelta(days=2),started_at=now-timedelta(minutes=3),completed_at=now-timedelta(minutes=1)),
            AdminOperation(operation_type='rag_verify',status='failed',completed_at=now-timedelta(hours=2)),
            AdminOperation(operation_type='agronomy_review',status='completed',completed_at=now),
        ]);session.commit()
        result=admin._operations_monitoring(session,now-timedelta(hours=1),now)
        assert (result['queued'],result['running'],result['completed'],result['failed'])==(1,1,1,0)
        assert len(result['active'])==2 and result['recent'][0]['elapsed_seconds']==120
        assert session.query(AdminOperation).filter_by(status='queued').count()==1
    engine.dispose()


def test_queue_metrics_clear_old_labels_only_after_a_successful_read(monkeypatch):
    from app.services import metrics
    engine=create_engine('sqlite://'); Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine)
    with factory() as session:
        session.add(AdminOperation(operation_type='rag_verify',status='queued'));session.commit()
    monkeypatch.setattr(metrics,'SessionLocal',factory)
    monkeypatch.setattr(metrics,'get_settings',lambda:SimpleNamespace(metrics_refresh_seconds=5,rag_canonical_reference_enabled=True,weather_alert_job_stuck_seconds=100,weather_stale_after_hours=36,weather_scheduler_expected=False))
    monkeypatch.setattr(metrics,'_last_refresh',0)
    metrics.ADMIN_JOBS.labels(status='failed').set(99)
    metrics._refresh_db_snapshot()
    assert metrics.ADMIN_JOBS_KNOWN._value.get()==1
    assert metrics.ADMIN_JOBS.labels(status='queued')._value.get()==1
    assert metrics.ADMIN_JOBS.labels(status='failed')._value.get()==0
    def fail(): raise OSError('database down')
    monkeypatch.setattr(metrics,'SessionLocal',fail);monkeypatch.setattr(metrics,'_last_refresh',0)
    metrics._refresh_db_snapshot()
    assert metrics.ADMIN_JOBS_KNOWN._value.get()==0
    engine.dispose()


def test_one_prometheus_query_failure_does_not_discard_other_metrics(monkeypatch):
    monkeypatch.setattr(admin,'_http_json',lambda *_args,**_kwargs:{})
    monkeypatch.setattr(admin,'_prometheus_scalar',lambda *_args:2)
    monkeypatch.setattr(admin,'_prometheus_data',lambda *_args:{'result':[]})
    def query(_url,expression,*_args):
        if 'agro_host_cpu_percent' in expression:raise OSError('fixture query failure')
        return []
    monkeypatch.setattr(admin,'_prometheus_range',query)
    now=datetime(2026,12,13,tzinfo=timezone.utc)
    source,metrics,charts,_=admin._prometheus_dashboard(SimpleNamespace(metrics_enabled=True,prometheus_internal_url='unused'),'1h',now-timedelta(hours=1),now,60)
    assert source['status']=='connected' and source['query_errors']==['range:host_cpu']
    assert metrics['requests']==2 and metrics['api_memory_mib']==2 and len(charts)==15


@pytest.mark.parametrize('outcome',['responded','failed','cancelled'])
def test_provider_telemetry_preserves_response_failure_and_cancellation(monkeypatch,outcome):
    from app.services.llm import gemini
    observations=[]
    monkeypatch.setattr(gemini,'observe_provider_attempt',lambda *args:observations.append(args))
    monkeypatch.setattr(gemini,'observe_provider_error',lambda *_args:None)
    async def create(**_kwargs):
        if outcome=='failed': raise asyncio.TimeoutError()
        if outcome=='cancelled': raise asyncio.CancelledError()
        return SimpleNamespace(output_text='{"reason_ids":["one"]}')
    client=GeminiClient.__new__(GeminiClient)
    client.settings=SimpleNamespace(gemini_models=['fixture'],gemini_max_retries=0,gemini_attempt_timeout_seconds=1)
    client.client=SimpleNamespace(aio=SimpleNamespace(interactions=SimpleNamespace(create=create)))
    client.attempt_log=[]
    if outcome=='responded': assert asyncio.run(client._structured('fixture',GeneratedAdvisoryPlan)).reason_ids==['one']
    else:
        with pytest.raises(LLMUnavailableError if outcome=='failed' else asyncio.CancelledError):
            asyncio.run(client._structured('fixture',GeneratedAdvisoryPlan))
    assert len(observations)==1 and observations[0][:2]==('gemini',outcome)
    assert observations[0][2]>=0

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.api.routes import admin


def test_frontend_probe_uses_nginx_internal_port(monkeypatch) -> None:
    probes: dict[str, str] = {}
    settings = SimpleNamespace(
        metrics_enabled=True, qdrant_url="http://qdrant:6333", s3_endpoint_url="http://minio:9000",
        mlflow_internal_url="http://mlflow:5000", prometheus_internal_url="http://prometheus:9090",
        loki_internal_url="http://loki:3100",
    )

    class Session:
        def execute(self, _query):
            return None

    def probe(name, base_url, _path, **_kwargs):
        probes[name] = base_url
        return {"id": name, "status": "reachable", "detail": "ok", "checked_at": datetime.now(timezone.utc)}

    monkeypatch.setattr(admin, "_probe_service", probe)
    admin._dashboard_services(Session(), settings)
    assert probes["frontend"] == "http://frontend:8080"


def test_prometheus_reports_zero_5xx_only_when_request_series_exists(monkeypatch) -> None:
    settings = SimpleNamespace(metrics_enabled=True, prometheus_internal_url="http://prometheus:9090")
    monkeypatch.setattr(admin, "_http_json", lambda *_args, **_kwargs: {"status": "success", "data": {}})
    monkeypatch.setattr(admin, "_prometheus_data", lambda *_args, **_kwargs: {"result": []})
    monkeypatch.setattr(admin, "_prometheus_range", lambda *_args, **_kwargs: [])

    def scalar(_url: str, expression: str):
        if 'status_class="5xx"' in expression:
            assert "or vector(0)" in expression
            return 0.0
        return 5.0

    monkeypatch.setattr(admin, "_prometheus_scalar", scalar)
    now = datetime.now(timezone.utc)
    _, metrics, _, _ = admin._prometheus_dashboard(settings, "1h", now - timedelta(hours=1), now, 60)
    assert metrics["requests"] == 5.0
    assert metrics["errors_5xx"] == 0.0

    monkeypatch.setattr(admin, "_prometheus_scalar", lambda _url, expression: 0.0 if 'status_class="5xx"' in expression else None)
    _, empty_metrics, _, _ = admin._prometheus_dashboard(settings, "1h", now - timedelta(hours=1), now, 60)
    assert empty_metrics["requests"] is None
    assert empty_metrics["errors_5xx"] is None


def test_prometheus_dashboard_uses_declared_low_cardinality_metrics(monkeypatch) -> None:
    settings = SimpleNamespace(metrics_enabled=True, prometheus_internal_url="http://prometheus:9090")
    seen: list[str] = []

    monkeypatch.setattr(admin, "_http_json", lambda *_args, **_kwargs: {"status": "success", "data": {}})

    def scalar(_url: str, expression: str) -> float:
        seen.append(expression)
        if "errors_5xx" in expression:
            return 2.0
        if "p95" in expression:
            return 1.2
        return 4.0

    def range_query(_url: str, expression: str, start: datetime, end: datetime, step: int, fallback: str):
        assert start < end
        assert step > 0
        seen.append(expression)
        return [{"name": fallback, "labels": {}, "points": [{"at": start, "value": 1.0}]}]

    monkeypatch.setattr(admin, "_prometheus_scalar", scalar)
    monkeypatch.setattr(admin, "_prometheus_range", range_query)
    monkeypatch.setattr(admin, "_prometheus_data", lambda *_args, **_kwargs: {"result": []})
    prometheus, metrics, charts, alerts = admin._prometheus_dashboard(
        settings, "1h", datetime.now(timezone.utc) - timedelta(hours=1), datetime.now(timezone.utc), 60
    )

    assert prometheus["status"] == "connected"
    assert metrics["requests"] == 4.0
    assert {chart["key"] for chart in charts} == {"throughput", "http_status", "latency", "stage", "cpu", "memory", "host_cpu", "host_memory", "container_cpu", "container_memory", "rag_candidates", "provider_errors", "provider_latency", "host_network", "host_disk"}
    assert alerts == []
    joined = "\n".join(seen)
    assert "agro_http_requests_total" in joined
    assert "agro_http_request_duration_seconds_bucket" in joined
    assert "agro_chat_stage_duration_seconds" in joined
    assert 'route!~"/api/admin(/.*)?"' in joined
    assert 'process_cpu_seconds_total{job="backend"}' in joined
    assert 'process_resident_memory_bytes{job="backend"}' in joined
    assert 'agro_host_agent_heartbeat_timestamp_seconds' in joined and 'up{job="host-agent"} == 1' in joined


def test_logs_filters_trace_as_content_not_metric_label(monkeypatch) -> None:
    captured: dict[str, str] = {}
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(loki_internal_url="http://loki:3100"))

    def loki_query(_settings, query: str, _start: int, _end: int, _limit: int):
        captured["query"] = query
        return {
            "status": "success",
            "data": {"result": [{"stream": {"service": "backend", "stream": "stderr"}, "values": [["1760000000000000000", "trace_id=trace-123 error happened"]]}]},
        }

    monkeypatch.setattr(admin, "_loki_query", loki_query)
    result = admin.logs(window="1h", service="backend", level="error", trace_id="trace-123")

    assert result["status"] == "connected"
    assert result["items"][0]["service"] == "backend"
    assert '{compose_project="agro-weather",service="backend"}' in captured["query"]
    assert '|= "trace-123"' in captured["query"]
    assert "trace_id=" not in captured["query"]


def test_unavailable_monitoring_keeps_metrics_empty_instead_of_zero(monkeypatch) -> None:
    settings = SimpleNamespace(metrics_enabled=True, prometheus_internal_url="http://prometheus:9090")
    monkeypatch.setattr(admin, "_http_json", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("offline")))
    prometheus, metrics, charts, alerts = admin._prometheus_dashboard(
        settings, "15m", datetime.now(timezone.utc) - timedelta(minutes=15), datetime.now(timezone.utc), 15
    )
    assert prometheus["status"] == "unavailable"
    assert metrics == {}
    assert charts == []
    assert alerts == []


def test_unavailable_loki_returns_an_explicit_empty_state(monkeypatch) -> None:
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(loki_internal_url="http://loki:3100"))
    monkeypatch.setattr(admin, "_loki_query", lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("offline")))
    result = admin.logs(window="15m")
    assert result["status"] == "unavailable"
    assert result["items"] == []
    assert result["next_before_ns"] is None


def test_endpoint_metrics_keep_unknown_latency_and_exclude_admin(monkeypatch):
    settings = SimpleNamespace(metrics_enabled=True, prometheus_internal_url="http://prometheus:9090")
    monkeypatch.setattr(admin, "_http_json", lambda *_a, **_k: {})
    monkeypatch.setattr(admin, "_prometheus_scalar", lambda *_a: 3.0)
    monkeypatch.setattr(admin, "_prometheus_range", lambda *_a: [])
    def data(_base, _path, params):
        q = params['query']
        if 'by (method,route)' not in q and 'by (method,route,le)' not in q: return {'result': []}
        value = '3' if 'requests_total' in q and 'status_class' not in q else 'NaN'
        return {'result': [{'metric': {'method':'POST','route':'/api/chat'}, 'value':[1,value]},
                           {'metric': {'method':'GET','route':'/api/admin/dashboard'}, 'value':[1,'99']}]}
    monkeypatch.setattr(admin, '_prometheus_data', data)
    now = datetime.now(timezone.utc)
    _, metrics, _, _ = admin._prometheus_dashboard(settings, '1h', now-timedelta(hours=1), now,60)
    assert metrics['endpoints']==[{'method':'POST','route':'/api/chat','count':3.0,'errors':None,'mean_seconds':None,'p95_seconds':None}]


def test_traffic_scope_and_slow_request_histogram():
    from app.services.metrics import http_scope, HTTP_DURATION, HTTP_ACTIVE
    assert http_scope('/api/chat')=='application'
    assert http_scope('/api/admin/dashboard')=='admin'
    assert http_scope('/metrics')=='system'
    assert HTTP_ACTIVE.labels(scope='application')._value.get()>=0
    assert 120 in HTTP_DURATION._upper_bounds and 300 in HTTP_DURATION._upper_bounds


def test_surface_monitoring_retains_waiting_and_hides_provider_payload(monkeypatch):
    from pipelines.weather import surface_operations
    monkeypatch.setattr(surface_operations,'status',lambda: {
        'jobs':{'era5':{'status':'PASS','work_state':'WAITING','result':{'status':'WAITING_FOR_REFERENCE','provider_url':'SECRET'}}},
        'forecast':{'status':'UNAVAILABLE_OR_STALE'},'era5_watcher':{'status':'WATCHING','heartbeat_at':'2026-12-13T00:00:00+00:00','secret':'SECRET'},
        'era5_days':13,'era5_latest_day':'2026-12-04'})
    result=admin._surface_monitoring(SimpleNamespace(weather_ai_current_enabled=True,environment='development'))
    assert result['jobs'][0]['work_state']=='WAITING'
    assert result['forecast']['status']=='UNAVAILABLE_OR_STALE'
    assert 'SECRET' not in str(result)
    assert admin._surface_monitoring(SimpleNamespace())=={'status':'not_configured'}


def test_inflight_is_released_when_request_raises():
    import asyncio
    import pytest
    from starlette.requests import Request
    from app.main import prometheus_http_metrics
    from app.services.metrics import HTTP_ACTIVE
    active = HTTP_ACTIVE.labels(scope='application')
    before = active._value.get()
    async def fail(_request):
        raise RuntimeError('test handler failed')
    request = Request({'type':'http','method':'GET','path':'/api/test-observation','headers':[],'query_string':b''})
    with pytest.raises(RuntimeError, match='test handler failed'):
        asyncio.run(prometheus_http_metrics(request, fail))
    assert active._value.get()==before


def test_range_preserves_missing_intervals_as_null(monkeypatch):
    start=datetime(2026,12,13,tzinfo=timezone.utc)
    monkeypatch.setattr(admin,'_prometheus_data',lambda *_a,**_k:{'result':[{'metric':{},'values':[[start.timestamp(),'2'],[start.timestamp()+120,'NaN']]}]})
    result=admin._prometheus_range('unused','unused',start,start+timedelta(seconds=120),60,'test')
    assert [point['value'] for point in result[0]['points']]==[2.0,None,None]

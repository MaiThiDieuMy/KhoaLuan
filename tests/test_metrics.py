from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services.metrics import recorded_consistency
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import json


def test_verifier_success_is_never_assumed_from_exit_code_or_absence():
    clock=datetime(2026,11,29,tzinfo=timezone.utc)
    record=SimpleNamespace(status='completed',completed_at=clock,result={'exit_code':0,'last_events':[]})
    assert recorded_consistency(None,clock)==(None,None)
    assert recorded_consistency(record,clock)==(None,0)
    record.result['last_events']=[json.dumps(dict(status='consistent',documents_checked=12,vectors_checked=40,issues={}))]
    assert recorded_consistency(record,clock)==(1.,0)
    record.completed_at=clock-timedelta(hours=25)
    assert recorded_consistency(record,clock)==(None,25)


def test_explicit_inconsistency_is_distinct_from_provider_or_worker_failure():
    clock=datetime(2026,11,29,tzinfo=timezone.utc)
    record=SimpleNamespace(status='failed',completed_at=clock,result={'exit_code':1,'last_events':['Provider error']})
    assert recorded_consistency(record,clock)==(None,0)
    record.result['last_events']=[json.dumps(dict(status='inconsistent',documents_checked=12,vectors_checked=40,issues={'orphan':['fixture']}))]
    assert recorded_consistency(record,clock)==(0.,0)
    record.result['last_events']=[json.dumps(dict(status='consistent',documents_checked=12,vectors_checked=40,issues={}))]
    assert recorded_consistency(record,clock)==(None,0)  # contradictory evidence is unknown


def test_metrics_endpoint_exposes_aggregates_without_high_cardinality_ids() -> None:
    response = TestClient(app).get("/metrics")
    assert response.status_code == 200
    body = response.text
    assert "agro_http_requests_total" in body
    assert "agro_http_request_duration_seconds" in body
    assert "request_id" not in body
    assert "trace_id" not in body
    assert "document_id" not in body


def test_health_and_metrics_are_distinct_endpoints() -> None:
    client = TestClient(app)
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/metrics").headers["content-type"].startswith("text/plain")

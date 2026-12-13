from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from fastapi.testclient import TestClient

from app.main import app
from app.core import security
from app.api.routes import admin as admin_routes


def test_admin_routes_reject_missing_key(monkeypatch) -> None:
    monkeypatch.setattr("app.core.security.get_settings", lambda: SimpleNamespace(admin_api_key="server-secret"))
    response = TestClient(app).get("/api/admin/overview")
    assert response.status_code == 401
    assert TestClient(app).get('/api/admin/evaluation').status_code==401
    assert TestClient(app).get('/api/admin/weather/learning').status_code==401
    assert TestClient(app).post('/api/admin/weather/training',json={'mode':'fine_tune','confirm':True}).status_code==401


def test_admin_routes_never_accept_key_in_query_string(monkeypatch) -> None:
    monkeypatch.setattr("app.core.security.get_settings", lambda: SimpleNamespace(admin_api_key="server-secret"))
    response = TestClient(app).get("/api/admin/operations?admin_key=server-secret")
    assert response.status_code == 401


def test_valid_http_only_session_cookie_authenticates_admin(monkeypatch) -> None:
    class Row:
        username = "operator"
        expires_at = datetime.now(timezone.utc) + timedelta(hours=1)

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def scalar(self, _query):
            return Row()

    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(
        admin_api_key="internal-only", admin_username="operator",
        admin_password_hash="stored", admin_cookie_name="agro_admin_session",
    ))
    monkeypatch.setattr(security, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(security, "token_hash", lambda token: f"hashed:{token}")
    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/api/admin/overview",
        "headers": [(b"cookie", b"agro_admin_session=opaque-token")],
    })
    assert security.require_admin(request, None) == "operator"


def test_local_development_bypass_does_not_require_a_key(monkeypatch) -> None:
    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(
        environment="development", admin_local_bypass=True,
    ))
    request = Request({"type": "http", "method": "GET", "path": "/api/admin/overview", "headers": []})
    assert security.require_admin(request, None) == "local-development"


def test_local_bypass_is_disabled_outside_development(monkeypatch) -> None:
    settings = SimpleNamespace(environment="production", admin_local_bypass=True, admin_api_key=None)
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    request = Request({"type": "http", "method": "GET", "path": "/api/admin/overview", "headers": []})
    with pytest.raises(HTTPException) as error:
        security.require_admin(request, None)
    assert error.value.status_code == 503


def test_rag_status_uses_the_summary_result(monkeypatch) -> None:
    class FakeSession:
        def scalar(self, _query):
            return None

    monkeypatch.setattr(admin_routes, "_rag_summary", lambda _session: (
        {"ready": 3}, {"archive_clean": 3}, 9, {"status": "ok"},
    ))
    result = admin_routes.rag(FakeSession())
    assert result.documents_by_status == {"ready": 3}
    assert result.active_vectors == 9
    assert result.consistency == {"status": "ok"}

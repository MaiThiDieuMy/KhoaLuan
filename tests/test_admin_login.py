from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response

from app.api.routes import admin as admin_routes
from app.schemas.admin import AdminLoginRequest


class _Session:
    def commit(self) -> None: pass


def test_login_sets_http_only_same_site_cookie(monkeypatch) -> None:
    expires = datetime.now(timezone.utc)
    monkeypatch.setattr(admin_routes, "get_settings", lambda: SimpleNamespace(
        admin_username="operator", admin_password_hash="stored", admin_session_ttl_hours=12,
        admin_cookie_name="agro_admin_session", admin_cookie_secure=False,
    ))
    monkeypatch.setattr(admin_routes, "verify_password", lambda password, encoded: password == "correct" and encoded == "stored")
    monkeypatch.setattr(admin_routes, "create_admin_session", lambda session, username, ttl_hours: ("opaque-token", expires))
    response = Response()
    result = admin_routes.login(AdminLoginRequest(username="operator", password="correct"), response, _Session())
    assert result.username == "operator"
    cookie = response.headers["set-cookie"]
    assert "agro_admin_session=opaque-token" in cookie
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_login_rejects_wrong_password(monkeypatch) -> None:
    monkeypatch.setattr(admin_routes, "get_settings", lambda: SimpleNamespace(admin_username="operator", admin_password_hash="stored"))
    monkeypatch.setattr(admin_routes, "verify_password", lambda password, encoded: False)
    with pytest.raises(HTTPException) as error:
        admin_routes.login(AdminLoginRequest(username="operator", password="wrong"), Response(), _Session())
    assert error.value.status_code == 401

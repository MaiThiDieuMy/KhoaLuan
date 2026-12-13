from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routes import admin
from app.core.database import Base
from app.main import app
from app.models import AdviceTrace, Conversation, FarmUser


def test_customer_experience_scopes_traces_to_selected_account(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(metrics_enabled=False))
    with sessionmaker(bind=engine)() as session:
        one = FarmUser(full_name="One", email="one@example.test", password_hash="hash")
        two = FarmUser(full_name="Two", email="two@example.test", password_hash="hash")
        session.add_all([one, two])
        session.flush()
        first = Conversation(user_id=one.user_id)
        second = Conversation(user_id=two.user_id)
        session.add_all([first, second])
        session.flush()
        session.add_all([
            AdviceTrace(conversation_id=first.conversation_id, request_normalized={"question": "private"}, weather_context={}, prompt_version="v1", error_message="provider timeout"),
            AdviceTrace(conversation_id=second.conversation_id, request_normalized={"question": "other private"}, weather_context={}, prompt_version="v1"),
            AdviceTrace(conversation_id=first.conversation_id, request_normalized={}, weather_context={}, prompt_version="v1", created_at=datetime.now(timezone.utc) - timedelta(days=2)),
        ])
        session.commit()

        result = admin.customer_experience(user_id=one.user_id, session=session)
        assert result["chat_24h"] == {"total": 1, "failed": 1}
        assert len(result["recent_traces"]) == 1
        assert result["recent_traces"][0]["user_id"] == one.user_id
        assert result["recent_traces"][0]["user_email"] == one.email
        assert result["recent_traces"][0]["error"] == "provider timeout"
        assert "private" not in str(result)
        assert result["api_errors"]["flows"] is None
    engine.dispose()


def test_customer_experience_route_requires_admin(monkeypatch) -> None:
    monkeypatch.setattr("app.core.security.get_settings", lambda: SimpleNamespace(admin_api_key="server-secret"))
    assert TestClient(app).get("/api/admin/customer-experience").status_code == 401


def test_customer_experience_groups_global_http_errors_by_customer_flow(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(
        metrics_enabled=True, api_prefix="/api", prometheus_internal_url="http://prometheus:9090"
    ))
    captured = {}

    def prometheus(_url, _path, params):
        captured["query"] = params["query"]
        return {"result": [
            {"metric": {"route": "/api/account/login"}, "value": [0, "2"]},
            {"metric": {"route": "/api/weather/overview"}, "value": [0, "1"]},
            {"metric": {"route": "/api/locations/search"}, "value": [0, "3"]},
            {"metric": {"route": "/api/chat"}, "value": [0, "4"]},
        ]}

    monkeypatch.setattr(admin, "_prometheus_data", prometheus)
    with sessionmaker(bind=engine)() as session:
        result = admin.customer_experience(session=session)
    assert result["api_errors"]["flows"] == {"account": 2.0, "weather": 4.0, "chat": 4.0}
    assert 'status_class="5xx"' in captured["query"]
    engine.dispose()

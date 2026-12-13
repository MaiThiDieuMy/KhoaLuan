from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from app.core import security
from app.core.admin_auth import hash_password
from app.core.database import Base
from app.models import FarmUser
from app.repositories.conversations import ConversationRepository


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    value = factory()
    try:
        yield value, factory
    finally:
        value.close()
        engine.dispose()


def test_user_session_identifies_only_its_owner(monkeypatch, session) -> None:
    db, factory = session
    first = FarmUser(full_name="First Grower", email="first@example.test", password_hash=hash_password("password-one"))
    second = FarmUser(full_name="Second Grower", email="second@example.test", password_hash=hash_password("password-two"))
    db.add_all([first, second])
    db.commit()
    raw_token, _ = security.create_user_session(db, first.user_id, 24)
    monkeypatch.setattr(security, "SessionLocal", factory)
    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(user_cookie_name="agro_user_session"))
    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/api/account/me",
        "headers": [(b"cookie", f"agro_user_session={raw_token}".encode())],
    })
    assert security.require_user(request).user_id == first.user_id

    conversations = ConversationRepository(db)
    owned = conversations.get_or_create(None, "first question", user_id=first.user_id)
    assert conversations.detail(owned.conversation_id, first.user_id) is not None
    assert conversations.detail(owned.conversation_id, second.user_id) is None
    with pytest.raises(LookupError):
        conversations.get_or_create(owned.conversation_id, "other", user_id=second.user_id)


def test_user_session_rejects_missing_cookie(monkeypatch) -> None:
    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(user_cookie_name="agro_user_session"))
    request = Request({"type": "http", "method": "GET", "path": "/api/account/me", "headers": []})
    with pytest.raises(HTTPException) as error:
        security.require_user(request)
    assert error.value.status_code == 401

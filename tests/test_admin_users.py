from __future__ import annotations

from types import SimpleNamespace

from fastapi import HTTPException, Request, Response
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.routes import accounts, admin
from app.core import security
from app.core.admin_auth import hash_password
from app.core.database import Base
from app.models import AdminOperation, FarmUser, FarmUserSession
from app.schemas.accounts import UserLoginRequest
from app.schemas.admin import AdminUserStatusUpdate


def test_admin_can_find_and_suspend_customer_without_deleting_account(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        user = FarmUser(full_name="Người trồng", email="grower@example.test", password_hash=hash_password("password-one"), location_label="Vườn thử", latitude=13.78, longitude=109.21)
        session.add(user)
        session.commit()
        security.create_user_session(session, user.user_id, 24)

        page = admin.list_users(q="GROWER", limit=25, offset=0, session=session)
        assert page.total == 1
        assert page.items[0].email == user.email
        assert page.items[0].latitude == 13.78
        assert page.items[0].longitude == 109.21
        assert not hasattr(page.items[0], "password_hash")
        selected = admin.get_user(user.user_id, session)
        assert selected.location_label == "Vườn thử"
        try:
            admin.get_user("missing", session)
            assert False, "unknown account must not get a preview"
        except HTTPException as error:
            assert error.status_code == 404

        suspended = admin.update_user_status(user.user_id, AdminUserStatusUpdate(enabled=False), session, actor="admin")
        assert suspended.disabled_at is not None
        assert session.scalar(select(FarmUserSession).where(FarmUserSession.user_id == user.user_id)) is None
        assert session.get(FarmUser, user.user_id) is not None
        assert session.scalar(select(AdminOperation).where(AdminOperation.operation_type == "user_status")).actor == "admin"

        monkeypatch.setattr(accounts, "get_settings", lambda: SimpleNamespace(user_cookie_name="agro_user_session", user_cookie_secure=False, user_cookie_samesite="lax", user_session_ttl_hours=24))
        try:
            accounts.login(UserLoginRequest(email=user.email, password="password-one"), Response(), session)
            assert False, "suspended account must not sign in"
        except HTTPException as error:
            assert error.status_code == 401

        restored = admin.update_user_status(user.user_id, AdminUserStatusUpdate(enabled=True), session, actor="admin")
        assert restored.disabled_at is None
        signed_in = accounts.login(UserLoginRequest(email=user.email, password="password-one"), Response(), session)
        assert signed_in.user_id == user.user_id
    engine.dispose()


def test_explicit_admin_chat_context_wins_when_both_sessions_exist(monkeypatch) -> None:
    user = SimpleNamespace(user_id="customer")
    monkeypatch.setattr(security, "_current_user", lambda request: user)
    monkeypatch.setattr(security, "require_admin", lambda request, api_key: "admin")
    ordinary = Request({"type": "http", "method": "POST", "path": "/chat", "headers": []})
    preview = Request({"type": "http", "method": "POST", "path": "/chat", "headers": [(b"x-actor-role", b"admin")]})
    assert security.require_user_or_admin(ordinary).role == "user"
    actor = security.require_user_or_admin(preview)
    assert actor.role == "admin"
    assert actor.user is None

    def reject_admin(request, api_key):
        raise HTTPException(status_code=401, detail="Admin login required.")

    monkeypatch.setattr(security, "require_admin", reject_admin)
    try:
        security.require_user_or_admin(preview)
        assert False, "explicit admin context must not fall back to customer session"
    except HTTPException as error:
        assert error.status_code == 401

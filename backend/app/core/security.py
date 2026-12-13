from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.admin_auth import token_hash
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import AdminSession, FarmUser, FarmUserSession

admin_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)
LOCAL_ENVIRONMENTS = {"development", "dev", "local"}


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    full_name: str
    email: str
    location_label: str | None
    latitude: float | None
    longitude: float | None


@dataclass(frozen=True)
class CurrentActor:
    role: str
    user: CurrentUser | None = None
    admin_username: str | None = None


def _configured(settings: object) -> bool:
    return bool(getattr(settings, "admin_username", None) and getattr(settings, "admin_password_hash", None))


def local_admin_bypass_enabled(settings: object) -> bool:
    """Permit the internal UI without credentials only on a local dev stack."""
    environment = str(getattr(settings, "environment", "")).strip().lower()
    return environment in LOCAL_ENVIRONMENTS and bool(getattr(settings, "admin_local_bypass", False))


def create_admin_session(session: Session, username: str, ttl_hours: int) -> tuple[str, datetime]:
    raw_token = secrets.token_urlsafe(48)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
    session.add(AdminSession(token_hash=token_hash(raw_token), username=username, expires_at=expires_at))
    session.commit()
    return raw_token, expires_at


def revoke_admin_session(session: Session, raw_token: str | None) -> None:
    if raw_token:
        session.execute(delete(AdminSession).where(AdminSession.token_hash == token_hash(raw_token)))
        session.commit()


def create_user_session(session: Session, user_id: str, ttl_hours: int) -> tuple[str, datetime]:
    raw_token = secrets.token_urlsafe(48)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
    session.add(FarmUserSession(user_id=user_id, token_hash=token_hash(raw_token), expires_at=expires_at))
    session.commit()
    return raw_token, expires_at


def revoke_user_session(session: Session, raw_token: str | None) -> None:
    if raw_token:
        session.execute(delete(FarmUserSession).where(FarmUserSession.token_hash == token_hash(raw_token)))
        session.commit()


def _current_user(request: Request) -> CurrentUser | None:
    settings = get_settings()
    raw_token = request.cookies.get(getattr(settings, "user_cookie_name", "agro_user_session"))
    if not raw_token:
        return None
    now = datetime.now(timezone.utc)
    with SessionLocal() as session:
        row = session.scalar(select(FarmUserSession).where(FarmUserSession.token_hash == token_hash(raw_token)))
        if row is None:
            return None
        expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            session.delete(row)
            session.commit()
            return None
        user = session.get(FarmUser, row.user_id)
        if user is None or user.disabled_at is not None:
            session.delete(row)
            session.commit()
            return None
        return CurrentUser(
            user_id=user.user_id,
            full_name=user.full_name,
            email=user.email,
            location_label=user.location_label,
            latitude=user.latitude,
            longitude=user.longitude,
        )


def require_user(request: Request) -> CurrentUser:
    user = _current_user(request)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User login required.")
    return user


def require_user_or_admin(request: Request) -> CurrentActor:
    if request.headers.get("x-actor-role", "").lower() == "admin":
        return CurrentActor(role="admin", admin_username=require_admin(request, None))
    user = _current_user(request)
    if user is not None:
        return CurrentActor(role="user", user=user)
    try:
        return CurrentActor(role="admin", admin_username=require_admin(request, None))
    except HTTPException as error:
        if error.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User login required.") from error
        raise


def require_admin(request: Request, api_key: str | None = Security(admin_key_header)) -> str:
    """Accept the legacy internal API key or a valid HttpOnly browser session."""
    settings = get_settings()
    if local_admin_bypass_enabled(settings):
        return "local-development"
    configured_key = getattr(settings, "admin_api_key", None)
    if configured_key and api_key and secrets.compare_digest(api_key, configured_key):
        return "api-key"
    raw_token = request.cookies.get(getattr(settings, "admin_cookie_name", "agro_admin_session"))
    if raw_token:
        now = datetime.now(timezone.utc)
        with SessionLocal() as session:
            row = session.scalar(select(AdminSession).where(AdminSession.token_hash == token_hash(raw_token)))
            if row is not None:
                expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
                if expires_at > now:
                    return row.username
                session.delete(row)
                session.commit()
    if not configured_key and not _configured(settings):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Admin authentication is not configured on the server.")
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin login required.")

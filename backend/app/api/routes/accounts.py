from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.admin_auth import hash_password, verify_password
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import CurrentUser, create_user_session, require_user, revoke_user_session
from app.models import FarmUser
from app.schemas.accounts import (
    GardenLocationInput,
    UserLoginRequest,
    UserProfileResponse,
    UserProfileUpdate,
    UserRegistrationRequest,
)


router = APIRouter(prefix="/account", tags=["accounts"])
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(value: str) -> str:
    normalized = value.strip().casefold()
    if not _EMAIL_RE.fullmatch(normalized):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Email is not valid.")
    return normalized


def _location(user: FarmUser) -> GardenLocationInput | None:
    if user.location_label is None or user.latitude is None or user.longitude is None:
        return None
    return GardenLocationInput(label=user.location_label, latitude=user.latitude, longitude=user.longitude)


def _response(user: FarmUser, session_expires_at=None) -> UserProfileResponse:
    return UserProfileResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        email=user.email,
        location=_location(user),
        created_at=user.created_at,
        session_expires_at=session_expires_at,
    )


def _cookie(response: Response, raw_token: str, ttl_hours: int) -> None:
    settings = get_settings()
    same_site = str(settings.user_cookie_samesite).lower()
    if same_site not in {"lax", "strict", "none"}:
        same_site = "lax"
    response.set_cookie(
        key=settings.user_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.user_cookie_secure,
        samesite=same_site,
        max_age=ttl_hours * 3600,
        path="/",
    )


@router.post("/register", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegistrationRequest, response: Response, session: Session = Depends(get_db)) -> UserProfileResponse:
    settings = get_settings()
    if not settings.user_registration_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User registration is disabled.")
    email = _email(payload.email)
    if session.scalar(select(FarmUser.user_id).where(FarmUser.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This email is already registered.")
    user = FarmUser(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        location_label=payload.location.label.strip() if payload.location else None,
        latitude=payload.location.latitude if payload.location else None,
        longitude=payload.location.longitude if payload.location else None,
    )
    session.add(user)
    session.flush()
    raw_token, expires_at = create_user_session(session, user.user_id, settings.user_session_ttl_hours)
    _cookie(response, raw_token, settings.user_session_ttl_hours)
    return _response(user, expires_at)


@router.post("/login", response_model=UserProfileResponse)
def login(payload: UserLoginRequest, response: Response, session: Session = Depends(get_db)) -> UserProfileResponse:
    email = _email(payload.email)
    user = session.scalar(select(FarmUser).where(FarmUser.email == email))
    if user is None or user.disabled_at is not None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is not correct.")
    settings = get_settings()
    raw_token, expires_at = create_user_session(session, user.user_id, settings.user_session_ttl_hours)
    _cookie(response, raw_token, settings.user_session_ttl_hours)
    return _response(user, expires_at)


@router.get("/me", response_model=UserProfileResponse)
def me(current_user: CurrentUser = Depends(require_user), session: Session = Depends(get_db)) -> UserProfileResponse:
    user = session.get(FarmUser, current_user.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User session is no longer valid.")
    return _response(user)


@router.patch("/me", response_model=UserProfileResponse)
def update_profile(
    payload: UserProfileUpdate,
    current_user: CurrentUser = Depends(require_user),
    session: Session = Depends(get_db),
) -> UserProfileResponse:
    user = session.get(FarmUser, current_user.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User session is no longer valid.")
    if payload.clear_location:
        user.location_label = None
        user.latitude = None
        user.longitude = None
    elif payload.location is not None:
        user.location_label = payload.location.label.strip()
        user.latitude = payload.location.latitude
        user.longitude = payload.location.longitude
    session.commit()
    session.refresh(user)
    return _response(user)


@router.post("/logout")
def logout(request: Request, response: Response, session: Session = Depends(get_db)) -> dict[str, str]:
    settings = get_settings()
    revoke_user_session(session, request.cookies.get(settings.user_cookie_name))
    response.delete_cookie(settings.user_cookie_name, path="/")
    return {"status": "signed_out"}

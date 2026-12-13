from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentActor, require_user_or_admin
from app.core.runtime_control import (
    AdmissionRejected,
    RuntimeControlUnavailable,
    chat_admission,
)
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat import ChatService
from app.services.metrics import observe_admission


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    http_request: Request,
    session: Session = Depends(get_db),
    actor: CurrentActor = Depends(require_user_or_admin),
) -> ChatResponse:
    # The gateway should replace, rather than append, X-Forwarded-For from an
    # untrusted client. The first address then identifies the caller for the
    # distributed quota without retaining raw IPs in Redis.
    forwarded = http_request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    client_identity = forwarded or (http_request.client.host if http_request.client else "unknown")
    try:
        lease = await chat_admission.acquire(client_identity)
    except AdmissionRejected as error:
        observe_admission("chat", error.reason)
        raise HTTPException(
            status_code=429,
            detail={"code": error.reason, "message": "Chat đang bận; vui lòng thử lại sau."},
            headers={"Retry-After": str(error.retry_after_seconds)},
        ) from error
    except RuntimeControlUnavailable as error:
        observe_admission("chat", "runtime_control_unavailable")
        raise HTTPException(
            status_code=503,
            detail={"code": "runtime_control_unavailable", "message": "Chat tạm thời chưa sẵn sàng."},
            headers={"Retry-After": "5"},
        ) from error
    observe_admission("chat", "accepted")
    try:
        try:
            return await ChatService(session).respond(payload, user_id=actor.user.user_id if actor.user else None)
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
    finally:
        await chat_admission.release(lease)

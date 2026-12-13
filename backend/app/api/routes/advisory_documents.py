"""Authenticated exports of saved advisory results, never source PDF proxies."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import CurrentActor, require_user_or_admin
from app.services.agronomy.advisory_document import (
    AdvisoryDocumentUnavailable, build_advisory_html, load_saved_advisory, render_advisory_pdf,
)


router = APIRouter(prefix="/advisories", tags=["advisory-documents"])


def _saved(trace_id: str, session: Session, actor: CurrentActor):
    try:
        return load_saved_advisory(session, trace_id, actor)
    except LookupError as failure:
        raise HTTPException(status_code=404, detail=str(failure)) from failure
    except AdvisoryDocumentUnavailable as failure:
        raise HTTPException(status_code=409, detail=str(failure)) from failure


@router.get("/{trace_id}/document.pdf")
def advisory_pdf(trace_id: str, session: Session = Depends(get_db),
                 actor: CurrentActor = Depends(require_user_or_admin)) -> Response:
    saved = _saved(trace_id, session, actor)
    try:
        content = render_advisory_pdf(saved)
    except AdvisoryDocumentUnavailable as failure:
        raise HTTPException(status_code=409, detail=str(failure)) from failure
    short_id = "".join(char for char in saved.trace_id if char.isalnum())[:12]
    return Response(content=content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="phieu-tu-van-{short_id}.pdf"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/{trace_id}/document.html")
def advisory_html(trace_id: str, session: Session = Depends(get_db),
                  actor: CurrentActor = Depends(require_user_or_admin)) -> Response:
    saved = _saved(trace_id, session, actor)
    return Response(content=build_advisory_html(saved), media_type="text/html", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

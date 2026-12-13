from __future__ import annotations

import json
import math
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.core.admin_auth import verify_password
from app.core.security import create_admin_session, require_admin, revoke_admin_session
from app.models import AdviceTrace, AdminOperation, AdminSession, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, Conversation, Document, FarmUser, FarmUserSession, ForecastImportJob, ForecastRun, ForecastValue, CropProfile, CropGrowthStage, CropEnvironmentRequirement, CropCarePractice
from app.services.object_store import ObjectStore
from app.services.metrics import OPERATION_JOB_TYPES
from app.repositories.agro_rag_v2 import AgroRagV2Repository
from app.services.agronomy.editor import create_draft, fact_supports_row, publication_context, review_draft, review_records_batch
from app.services.agronomy.knowledge import PREVIEW_LABELS, classify_fact, load_knowledge
from app.services.agro_rag_v2.curated import CuratedReleaseError, _review_index, _rights_valid, build_curated_release
from app.schemas.chat import ChatRequest
from app.schemas.admin import (
    AgroPracticeDraft,
    AgroRequirementDraft,
    AgroStageDraft,
    AgroStructuredReview,
    AgroReviewBatch,
    AgroV2EvidenceReview,
    CuratedFactProjectReview,
    CuratedSourceRightsReview,
    AgroV2FactBatchReview,
    AgroV2FactCreate,
    AgroV2FactReview,
    AgroV2FactPublish,
    AgroV2SourceCreate,
    AdminOperationCreate,
    AdminLoginRequest,
    AdminOperationResponse,
    AdminOverviewResponse,
    AdminRagResponse,
    AdminWeatherResponse,
    AdminSessionResponse,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserStatusUpdate,
)


auth_router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])
MUTATING = {"weather_update", "weather_reprocess", "rag_sync", "model_register", "model_prepare", "model_promote", "model_rollback"}

# The dashboard is read-heavy by design.  Cache it briefly so an auto-refresh
# from multiple browser tabs cannot turn into a Prometheus/DB polling storm.
_DASHBOARD_CACHE_TTL_SECONDS = 8.0
_dashboard_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_dashboard_cache_lock = threading.Lock()
_DASHBOARD_WINDOWS: dict[str, tuple[timedelta, int]] = {
    "15m": (timedelta(minutes=15), 15),
    "1h": (timedelta(hours=1), 60),
    "6h": (timedelta(hours=6), 300),
    "24h": (timedelta(hours=24), 900),
}
_LOG_SERVICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")


@auth_router.post("/login", response_model=AdminSessionResponse)
def login(request: AdminLoginRequest, response: Response, session: Session = Depends(get_db)) -> AdminSessionResponse:
    settings = get_settings()
    if not settings.admin_username or not settings.admin_password_hash:
        raise HTTPException(status_code=503, detail="Admin account is not configured on the server.")
    if request.username != settings.admin_username or not verify_password(request.password, settings.admin_password_hash):
        raise HTTPException(status_code=401, detail="Invalid admin username or password.")
    raw_token, expires_at = create_admin_session(session, settings.admin_username, settings.admin_session_ttl_hours)
    same_site = str(getattr(settings, "admin_cookie_samesite", "lax")).lower()
    if same_site not in {"lax", "strict", "none"}:
        same_site = "lax"
    response.set_cookie(key=settings.admin_cookie_name, value=raw_token, httponly=True, secure=settings.admin_cookie_secure, samesite=same_site, max_age=settings.admin_session_ttl_hours * 3600, path="/")
    return AdminSessionResponse(username=settings.admin_username, expires_at=expires_at)


@auth_router.get("/me", response_model=AdminSessionResponse)
def me(username: str = Depends(require_admin), session: Session = Depends(get_db)) -> AdminSessionResponse:
    if username == "api-key":
        username = "internal-api-key"
    row = session.scalar(select(AdminSession).where(AdminSession.username == username).order_by(AdminSession.expires_at.desc()))
    return AdminSessionResponse(username=username, expires_at=row.expires_at if row else datetime.now(timezone.utc))


@auth_router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    settings = get_settings()
    with SessionLocal() as session:
        revoke_admin_session(session, request.cookies.get(settings.admin_cookie_name))
    response.delete_cookie(settings.admin_cookie_name, path="/")
    return {"status": "signed_out"}


def _admin_user(user: FarmUser) -> AdminUserResponse:
    return AdminUserResponse(
        user_id=user.user_id,
        full_name=user.full_name,
        email=user.email,
        location_label=user.location_label,
        latitude=user.latitude,
        longitude=user.longitude,
        created_at=user.created_at,
        disabled_at=user.disabled_at,
    )


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    q: str = "",
    limit: int = 50,
    offset: int = 0,
    session: Session = Depends(get_db),
) -> AdminUserListResponse:
    if len(q) > 160 or not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid user search or page size.")
    search = q.strip()
    filters = or_(FarmUser.email.ilike(f"%{search}%"), FarmUser.full_name.ilike(f"%{search}%")) if search else None
    total_query = select(func.count()).select_from(FarmUser)
    users_query = select(FarmUser).order_by(FarmUser.created_at.desc(), FarmUser.user_id.desc()).limit(limit).offset(offset)
    if filters is not None:
        total_query = total_query.where(filters)
        users_query = users_query.where(filters)
    total = int(session.scalar(total_query) or 0)
    users = session.scalars(users_query).all()
    return AdminUserListResponse(items=[_admin_user(user) for user in users], total=total, limit=limit, offset=offset)


@router.get("/users/{user_id}", response_model=AdminUserResponse)
def get_user(user_id: str, session: Session = Depends(get_db)) -> AdminUserResponse:
    user = session.get(FarmUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return _admin_user(user)


@router.patch("/users/{user_id}/status", response_model=AdminUserResponse)
def update_user_status(
    user_id: str,
    payload: AdminUserStatusUpdate,
    session: Session = Depends(get_db),
    actor: str = Depends(require_admin),
) -> AdminUserResponse:
    user = session.get(FarmUser, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if payload.enabled:
        user.disabled_at = None
    elif user.disabled_at is None:
        user.disabled_at = datetime.now(timezone.utc)
        session.execute(delete(FarmUserSession).where(FarmUserSession.user_id == user_id))
    session.add(AdminOperation(
        operation_type="user_status",
        status="completed",
        payload={"user_id": user_id, "enabled": payload.enabled},
        progress={},
        result={"email": user.email, "enabled": payload.enabled},
        actor=actor,
        completed_at=datetime.now(timezone.utc),
    ))
    session.commit()
    session.refresh(user)
    return _admin_user(user)


def _operation(item: AdminOperation) -> AdminOperationResponse:
    return AdminOperationResponse(
        operation_id=item.operation_id,
        operation_type=item.operation_type,
        status=item.status,
        payload=item.payload or {},
        progress=item.progress or {},
        result=item.result,
        error_message=item.error_message,
        actor=item.actor,
        created_at=item.created_at,
        started_at=item.started_at,
        completed_at=item.completed_at,
    )


def _recent(session: Session, limit: int = 10) -> list[AdminOperationResponse]:
    rows = session.scalars(select(AdminOperation).order_by(AdminOperation.created_at.desc()).limit(limit)).all()
    return [_operation(row) for row in rows]


def _model_state() -> dict[str, Any]:
    settings = get_settings()
    result: dict[str, Any] = {
        "configured_release": settings.weather_model_version,
        "runtime_source": "local_artifact_in_pipeline_image",
        "registry": "operator_command",
        "status": "configured",
    }
    try:
        manifest = json.loads(Path(settings.weather_model_release_path).read_text(encoding="utf-8"))
        artifact_path = manifest.get("artifact_path")
        artifact_root = Path(settings.weather_artifact_dir)
        if artifact_path:
            artifact_root = Path(str(artifact_path))
            if not artifact_root.is_absolute():
                artifact_root = Path(settings.weather_model_release_path).resolve().parent.parent / artifact_root
        candidate = str(manifest.get("release_type", "")).startswith("seven_target_candidate_")
        spec = json.loads(
            (artifact_root / ("candidate_spec.json" if candidate else "model_spec.json")).read_text(encoding="utf-8")
        )
        result.update(
            {
                "manifest_version": manifest.get("model_version"),
                "release_type": manifest.get("release_type", "legacy_additive_mos"),
                "activation_mode": manifest.get("activation_mode", "full"),
                "decision_policy": manifest.get("decision_policy"),
                "required_files": manifest.get("required_files", []),
                "targets": spec.get("targets", []),
                "features": spec.get("feature_columns", []),
                "lead_hours": [
                    spec.get("min_lead_hours", 6 if candidate else None),
                    spec.get("max_lead_hours", 360 if candidate else None),
                ],
                "sklearn_version": spec.get("sklearn_version"),
                "offline_metrics_source": (
                    "docs/weather/mos_validation/OPEN_DATA_MOS_VS_ERA5.md"
                    if candidate else "artifacts/weather/experiment_report.md"
                ),
            }
        )
    except (OSError, ValueError, json.JSONDecodeError) as error:
        result.update({"status": "error", "error": str(error)[:300]})
    return result


def _weather_summary(session: Session) -> tuple[dict[str, Any] | None, float | None, list[dict[str, Any]]]:
    now = datetime.now(timezone.utc)
    latest = session.scalar(select(ForecastRun).where(ForecastRun.status == "ready").order_by(ForecastRun.run_time.desc()).limit(1))
    latest_payload = None
    freshness = None
    if latest:
        run_time = latest.run_time.replace(tzinfo=timezone.utc) if latest.run_time.tzinfo is None else latest.run_time
        freshness = max(0.0, (now - run_time).total_seconds() / 3600)
        latest_payload = {
            "run_id": latest.run_id,
            "run_time": run_time,
            "source": latest.source,
            "model_version": latest.model_version,
            "processing_version": latest.processing_version,
            "status": latest.status,
            "completed_at": latest.completed_at,
            "value_count": int(session.scalar(select(func.count()).select_from(ForecastValue).where(ForecastValue.run_id == latest.run_id)) or 0),
            "targets": sorted(set(session.scalars(select(ForecastValue.target).where(ForecastValue.run_id == latest.run_id)).all())),
        }
    jobs = session.scalars(select(ForecastImportJob).order_by(ForecastImportJob.created_at.desc()).limit(20)).all()
    return latest_payload, freshness, [
        {
            "job_id": job.job_id,
            "status": job.status,
            "source": job.source,
            "run_time": job.run_time,
            "created_at": job.created_at,
            "started_at": job.started_at,
            "completed_at": job.completed_at,
            "error_message": job.error_message,
        }
        for job in jobs
    ]


def _distinct_object_paths(session: Session, column: Any) -> int:
    """Count object references without listing an entire S3 bucket on every poll."""
    return int(
        session.scalar(
            select(func.count(func.distinct(column))).where(column.is_not(None), column != "")
        )
        or 0
    )


def _latest_object_path(session: Session, column: Any, order_column: Any) -> str | None:
    return session.scalar(
        select(column)
        .where(column.is_not(None), column != "")
        .order_by(order_column.desc())
        .limit(1)
    )


def _object_storage_summary(session: Session, settings: Any) -> dict[str, Any]:
    """Return a bounded MinIO inventory based on persisted object references.

    The dashboard intentionally never lists the full bucket: corpus and raw
    forecast inventories can be large, while the UI polls repeatedly.  Counts
    therefore describe object keys referenced by PostgreSQL, not a claim that
    every object in MinIO was scanned or verified.
    """
    references = [
        {
            "kind": "Forecast thô / model input",
            "count": _distinct_object_paths(session, ForecastImportJob.object_path),
            "latest_path": _latest_object_path(session, ForecastImportJob.object_path, ForecastImportJob.created_at),
        },
        {
            "kind": "Tài liệu gốc",
            "count": _distinct_object_paths(session, Document.object_path),
            "latest_path": _latest_object_path(session, Document.object_path, Document.downloaded_at),
        },
        {
            "kind": "Văn bản đã làm sạch",
            "count": _distinct_object_paths(session, Document.clean_text_path),
            "latest_path": _latest_object_path(session, Document.clean_text_path, Document.downloaded_at),
        },
        {
            "kind": "Văn bản dùng để chunk",
            "count": _distinct_object_paths(session, Document.ingest_text_path),
            "latest_path": _latest_object_path(session, Document.ingest_text_path, Document.downloaded_at),
        },
    ]
    checked_at = datetime.now(timezone.utc)
    result: dict[str, Any] = {
        "status": "checking",
        "bucket": settings.s3_bucket,
        "checked_at": checked_at,
        "references": references,
        "inventory_scope": "postgres_references_only",
        "console_url": settings.minio_console_public_url,
    }
    try:
        store = ObjectStore()
        store.client.head_bucket(Bucket=store.bucket)
        hourly_prefix = str(
            getattr(settings, "hourly_weather_snapshot_prefix", "weather/hourly/open-meteo")
        ).rstrip("/")
        latest_pointer = f"{hourly_prefix}/latest.json"
        if hasattr(store, "exists") and hasattr(store, "get_bytes") and store.exists(latest_pointer):
            try:
                latest = json.loads(store.get_bytes(latest_pointer))
                references.append({
                    "kind": "Hourly forecast snapshots",
                    "count": int(latest.get("grid_count_complete") or 0),
                    "latest_path": latest.get("manifest_path"),
                })
            except (TypeError, ValueError, json.JSONDecodeError):
                references.append({
                    "kind": "Hourly forecast snapshots",
                    "count": 0,
                    "latest_path": latest_pointer,
                })
        result.update({
            "status": "reachable",
            "detail": "Đã truy cập bucket cấu hình; bảng dùng tham chiếu PostgreSQL và con trỏ hourly cố định, không quét toàn bucket.",
            "inventory_scope": "postgres_references_plus_hourly_latest_pointer",
        })
    except Exception as error:
        result.update({
            "status": "unavailable",
            "detail": f"{type(error).__name__} khi truy cập bucket cấu hình.",
        })
    return result


def _mlops_summary(session: Session, settings: Any, model: dict[str, Any] | None = None) -> dict[str, Any]:
    """Separate MLflow tracking availability from the artifact used by runtime."""
    state = model or _model_state()
    checked_at = datetime.now(timezone.utc)
    latest = session.scalar(
        select(AdminOperation)
        .where(AdminOperation.operation_type.in_(("model_verify", "model_register", "model_prepare", "model_promote", "model_rollback")))
        .order_by(AdminOperation.created_at.desc())
        .limit(1)
    )
    result: dict[str, Any] = {
        "status": "checking",
        "checked_at": checked_at,
        "configured_release": state.get("configured_release"),
        "manifest_version": state.get("manifest_version"),
        "artifact_status": state.get("status"),
        "runtime_source": state.get("runtime_source"),
        "registry_mode": state.get("registry"),
        "mlflow_url": settings.mlflow_public_url,
        "last_release_operation": _operation(latest).model_dump(mode="json") if latest else None,
    }
    probe = _probe_service("mlflow", settings.mlflow_internal_url, "/health", detail="MLflow health endpoint responded")
    result.update({"status": probe["status"], "detail": probe["detail"], "checked_at": probe["checked_at"]})
    return result


def _rag_summary(session: Session) -> tuple[dict[str, int], dict[str, int], int | None, dict[str, Any]]:
    by_status = {str(status): int(count) for status, count in session.execute(select(Document.status, func.count()).group_by(Document.status)).all()}
    by_scope = {str(scope): int(count) for scope, count in session.execute(select(Document.retrieval_scope, func.count()).group_by(Document.retrieval_scope)).all()}
    active_vectors: int | None = None
    consistency: dict[str, Any] = {"status": "not_checked", "message": "Chưa chạy verifier trong request này."}
    try:
        settings = get_settings()
        client = QdrantClient(url=settings.qdrant_url)
        active_vectors = int(
            client.count(
                collection_name=settings.qdrant_collection,
                count_filter=Filter(must=[
                    FieldCondition(key="is_active", match=MatchValue(value=True)),
                    FieldCondition(key="retrieval_scope", match=MatchValue(value="archive_clean")),
                ]),
                exact=True,
            ).count
        )
    except Exception as error:
        consistency = {"status": "unavailable", "message": "Không đọc được Qdrant để đếm vector.", "detail": type(error).__name__}
    return by_status, by_scope, active_vectors, consistency


@router.get("/overview", response_model=AdminOverviewResponse)
def overview(session: Session = Depends(get_db)) -> AdminOverviewResponse:
    latest, freshness, _ = _weather_summary(session)
    by_status, by_scope, active_vectors, consistency = _rag_summary(session)
    settings = get_settings()
    model = _model_state()
    latest_release_op = session.scalar(
        select(AdminOperation)
        .where(AdminOperation.operation_type.in_(("model_verify", "model_prepare", "model_promote", "model_rollback")))
        .order_by(AdminOperation.created_at.desc()).limit(1)
    )
    if latest_release_op:
        model["last_release_operation"] = _operation(latest_release_op).model_dump(mode="json")
    return AdminOverviewResponse(
        api={"status": "healthy", "readiness_url": "/ready"},
        weather={"status": "healthy" if latest else "no_data", "latest_run": latest, "freshness_hours": freshness},
        rag={"status": "healthy" if active_vectors is not None else "unavailable", "documents_by_status": by_status, "active_vectors": active_vectors},
        model=model,
        monitoring={
            "status": "configured" if settings.metrics_enabled else "not_configured",
            "metrics_url": "/metrics",
            "prometheus_url": settings.prometheus_public_url,
            "grafana_url": settings.grafana_public_url,
            "alertmanager_url": settings.alertmanager_public_url,
            "mlflow_url": settings.mlflow_public_url,
            "alerts_enabled": settings.monitoring_alerts_enabled,
            "rag_consistency": consistency,
        },
        recent_operations=_recent(session),
    )


@router.get("/weather", response_model=AdminWeatherResponse)
def weather(session: Session = Depends(get_db)) -> AdminWeatherResponse:
    latest, freshness, jobs = _weather_summary(session)
    return AdminWeatherResponse(latest_run=latest, freshness_hours=freshness, jobs=jobs)


@router.get('/weather/learning')
def weather_learning() -> dict[str, Any]:
    from pipelines.weather.surface_training import coverage
    return coverage()


@router.get('/weather/training/preview')
def weather_training_preview(start_day: str, end_day: str) -> dict[str, Any]:
    from pipelines.weather.surface_training import preview
    try:
        return preview(start_day, end_day)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post('/weather/training', status_code=202)
def weather_training(request: dict[str, Any], actor: str = Depends(require_admin)) -> dict[str, Any]:
    from pipelines.weather.surface_training import enqueue
    allowed = {'mode', 'confirm', 'start_day', 'end_day', 'selection_id'}
    if not {'mode', 'confirm'} <= set(request) or not set(request) <= allowed or request.get('confirm') is not True:
        raise HTTPException(status_code=422, detail='Cần mode và confirm=true để tạo tác vụ huấn luyện local.')
    selection_keys = {'start_day', 'end_day', 'selection_id'}
    if set(request) & selection_keys and not selection_keys <= set(request):
        raise HTTPException(status_code=422, detail='Cần đủ khoảng ngày và mã bộ dữ liệu đã kiểm tra.')
    if selection_keys <= set(request) and any(not isinstance(request[k], str) or not request[k] for k in selection_keys):
        raise HTTPException(status_code=422, detail='Khoảng ngày và mã bộ dữ liệu không được để trống.')
    try:
        if selection_keys <= set(request):
            return enqueue(request['mode'], actor=actor, **{k:request[k] for k in selection_keys})
        return enqueue(request['mode'], actor=actor)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/rag", response_model=AdminRagResponse)
def rag(session: Session = Depends(get_db)) -> AdminRagResponse:
    by_status, by_scope, active_vectors, consistency = _rag_summary(session)
    latest = session.scalar(select(AdminOperation).where(AdminOperation.operation_type.in_(("rag_sync", "rag_verify"))).order_by(AdminOperation.created_at.desc()).limit(1))
    return AdminRagResponse(
        documents_by_status=by_status,
        documents_by_scope=by_scope,
        active_vectors=active_vectors,
        latest_sync=_operation(latest) if latest else None,
        consistency=consistency,
    )


@router.get("/rag-v2")
def rag_v2(session: Session = Depends(get_db)) -> dict[str, Any]:
    """V2 review inventory only; it never scans or falls back to V1."""
    settings = get_settings()
    payload = AgroRagV2Repository(session).dashboard(settings.rag_v2_release_id)
    return {
        "enabled": settings.rag_v2_enabled,
        "write_enabled": settings.rag_v2_write_enabled,
        "collection": settings.rag_v2_collection,
        "storage_prefix": settings.rag_v2_storage_prefix,
        "allowed_crops": sorted(settings.rag_v2_crop_ids),
        **payload,
    }


@router.get("/rag-v2/agronomy")
def agronomic_knowledge(session: Session = Depends(get_db)) -> dict[str, Any]:
    """Readable review inventory, including provenance, rights and constraints."""
    release_id = get_settings().rag_v2_release_id
    profiles = session.scalars(select(CropProfile).order_by(CropProfile.name_vi)).all()
    stages = session.scalars(select(CropGrowthStage).where(CropGrowthStage.release_id == release_id)).all()
    requirements = session.scalars(select(CropEnvironmentRequirement).where(CropEnvironmentRequirement.release_id == release_id)).all()
    practices = session.scalars(select(CropCarePractice).where(CropCarePractice.release_id == release_id)).all()
    evidence_rows = session.scalars(select(AgroEvidence).order_by(AgroEvidence.created_at.desc())).all()
    evidence_by_id = {row.evidence_id: row for row in evidence_rows}
    versions = {row.source_version_id: row for row in session.scalars(select(AgroSourceVersion)).all()}
    sources = {row.source_id: row for row in session.scalars(select(AgroSource)).all()}
    facts = session.scalars(select(AgroFact).where(AgroFact.release_id == release_id)).all()
    normalized = load_knowledge(session, release_id, mode="preview")
    from app.services.agronomy.lifecycle import build_lifecycle_profiles
    rights_reviews = _review_index(session, "curated_source_rights", "source_id")
    review_rows = session.scalars(select(AdminOperation).where(AdminOperation.operation_type == "agronomy_review")
                                  .order_by(AdminOperation.created_at.desc(), AdminOperation.operation_id.desc())).all()
    reviews = {}
    for operation in review_rows:
        key = ((operation.payload or {}).get("kind"), (operation.payload or {}).get("record_id"))
        reviews.setdefault(key, {"reviewer": operation.actor, "timestamp": operation.completed_at,
                                 "reason": operation.payload.get("reason") or operation.payload.get("note"),
                                 "applicability": operation.payload.get("applicability"), "decision": operation.payload.get("decision")})

    def provenance(evidence_id: str | None, source_version_id: str | None = None) -> dict[str, Any]:
        evidence = evidence_by_id.get(evidence_id)
        version = versions.get(source_version_id or (evidence.source_version_id if evidence else None))
        source = sources.get(version.source_id) if version else None
        rights = rights_reviews.get(source.source_id) if source else None
        verified = bool(source and version and _rights_valid(rights, source.source_id, version))
        limits = []
        if not evidence or not version or not source:
            limits.append("Thiếu liên kết nguồn, phiên bản hoặc bằng chứng.")
        if not verified:
            limits.append("Chưa có xác nhận quyền sử dụng phù hợp với phiên bản nguồn này.")
        if evidence and evidence.review_status != "PUBLISHED":
            limits.append("Bằng chứng chưa được xuất bản cho luồng tư vấn chính thức.")
        metadata = (source.source_metadata or {}) if source else {}
        return {"source_id": source.source_id if source else None, "source_title": source.title if source else None,
                "source_url": source.canonical_url if source else None, "source_organization": source.source_org if source else None,
                "source_status": source.lifecycle_status if source else None,
                "source_version_id": version.source_version_id if version else source_version_id,
                "source_version_status": version.lifecycle_status if version else None,
                "source_hash": version.content_hash if version else None, "source_object_path": version.object_path if version else None,
                "evidence_id": evidence_id, "evidence_statement": evidence.statement if evidence else None,
                "locator": evidence.locator if evidence else None, "evidence_review_status": evidence.review_status if evidence else None,
                "source_use_policy": metadata, "license_notes": metadata.get("license_notes"),
                "rights_verified": verified, "rights_review": ({**rights.payload, "reviewer": rights.actor,
                    "timestamp": rights.completed_at} if rights else None), "review_limits": limits}

    def fact_payload(fact: AgroFact) -> dict[str, Any]:
        payload = fact.fact_payload or {}
        evidence = evidence_by_id.get(fact.evidence_id)
        return {**{column.name: getattr(fact, column.name) for column in fact.__table__.columns},
                **provenance(fact.evidence_id, fact.source_version_id), "record_kind": classify_fact(fact),
                "main_content": payload.get("impact") or payload.get("evidence_statement") or (evidence.statement if evidence else None),
                "applicability": payload.get("applicability"), "limitations": payload.get("limitations"),
                "review": reviews.get(("facts", fact.fact_id)) or payload.get("review")}

    def structured_payload(row: Any, kind: str) -> dict[str, Any]:
        related = [fact for fact in facts if fact.evidence_id == row.evidence_id]
        identifier = getattr(row, {"stages": "stage_id", "requirements": "requirement_id", "practices": "practice_id"}[kind])
        return {**{column.name: getattr(row, column.name) for column in row.__table__.columns},
                **provenance(row.evidence_id, row.source_version_id),
                "record_kind": ("HARVEST_WINDOW" if kind == "stages" and "record_kind:HARVEST_WINDOW" in (row.expected_changes or []) else "STAGE_INTERVAL" if kind == "stages" else kind.upper()),
                "fact_assertions": [{**fact_payload(fact), "supports_structured_record": fact_supports_row(fact, row)} for fact in related],
                "review": reviews.get((kind, identifier))}

    return {
        "release_id": release_id, "preview_labels": PREVIEW_LABELS, "facts": [fact_payload(fact) for fact in facts],
        "records": normalized["records"], "groups": normalized["groups"], "counts": normalized["counts"],
        "lifecycle_profiles": build_lifecycle_profiles(normalized, profiles),
        "normalized_observations": [{"fact_id": row["fact_id"], "crop_id": row["crop_id"],
            "evidence_id": row["evidence_id"], "observation": row["observation"]}
            for row in normalized["records"] if row.get("observation")],
        "evidence": [{**{column.name: getattr(row, column.name) for column in row.__table__.columns},
                      **provenance(row.evidence_id), "facts": [fact_payload(fact) for fact in facts if fact.evidence_id == row.evidence_id],
                      "review": reviews.get(("evidence", row.evidence_id)) or {"reviewer": row.reviewer, "timestamp": row.reviewed_at, "reason": row.review_notes}}
                     for row in evidence_rows],
        "crops": [{"crop_id": item.crop_id, "name_vi": item.name_vi,
                   "scientific_name": item.scientific_name, "cultivation_systems": item.cultivation_systems,
                   "varieties": item.varieties,
                   "stages": [structured_payload(row, "stages") for row in stages if row.crop_id == item.crop_id],
                   "requirements": [structured_payload(row, "requirements") for row in requirements if row.crop_id == item.crop_id],
                   "practices": [structured_payload(row, "practices") for row in practices if row.crop_id == item.crop_id]}
                  for item in profiles],
    }


@router.post("/rag-v2/agronomy/preview")
async def agronomic_preview(payload: ChatRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    from app.services.chat import ChatService

    try:
        return await ChatService(session).respond_preview(payload)
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/rag-v2/agronomy/review-batch")
def review_agronomy_batch(payload: AgroReviewBatch, session: Session = Depends(get_db),
                          actor: str = Depends(require_admin)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    try:
        result = review_records_batch(session, [item.model_dump() for item in payload.items],
            release_id=get_settings().rag_v2_release_id, actor=actor, reason=payload.reason, applicability=payload.applicability)
        session.commit()
        return result
    except LookupError as error:
        session.rollback()
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


def _curated_review_rows(session: Session) -> list[dict[str, Any]]:
    settings = get_settings()
    try:
        files = build_curated_release(session, ObjectStore(), release_id="agro_curated_v1",
                                      source_release_id=settings.rag_v2_release_id)
    except CuratedReleaseError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    dispositions = {row["fact_id"]: row["classification"] for row in
                    json.loads(files["coverage_report.json"])["fact_dispositions"]}
    references = json.loads(files["evidence_references.json"])
    for row in references:
        row["release_eligible"] = dispositions.get(row["fact_id"]) == "ELIGIBLE_FOR_RELEASE"
    return references


@router.get("/rag-v2/curated-review")
def curated_review_inventory(session: Session = Depends(get_db)) -> dict[str, Any]:
    """Human-readable review surface for the technically verified published facts."""
    references = _curated_review_rows(session)
    profiles = {row.crop_id: row for row in session.scalars(select(CropProfile)).all()}
    sources: dict[str, dict[str, Any]] = {}
    facts = []
    for ref in references:
        source = session.get(AgroSource, ref["source_id"])
        evidence = session.get(AgroEvidence, ref["evidence_id"])
        if source is None or evidence is None:
            continue
        source_item = sources.setdefault(source.source_id, {
            "source_id": source.source_id, "title": source.title, "url": source.canonical_url,
            "organization": source.source_org, "crop_id": source.crop_id,
            "license_notes": (source.source_metadata or {}).get("license_notes"),
            "rights_inspection": (source.source_metadata or {}).get("rights_inspection"),
            "rights_review": ref["source_rights_review"],
            "rights_verified": ref["source_reuse_rights_verified"],
            "fact_count": 0,
        })
        source_item["fact_count"] += 1
        payload = ref["fact_payload"] or {}
        facts.append({
            **ref, "crop_name": profiles[ref["crop_id"]].name_vi if ref["crop_id"] in profiles else ref["crop_id"],
            "statement": evidence.statement,
            "main_content": payload.get("impact") or payload.get("evidence_statement") or evidence.statement,
            "applicability": payload.get("applicability") or ref["production_system"],
            "limitations": payload.get("limitations") or "Chỉ là fact có nguồn; chưa có ngưỡng hay quyết định theo tuổi.",
            "selection_reason": "PUBLISHED; source SHA-256 và nguyên văn evidence đã đối chiếu; đúng scope rau trồng cạn.",
        })
    return {"release_id": "agro_curated_v1", "active_release_id": get_settings().agro_curated_release_id or get_settings().rag_v2_release_id,
            "sources": list(sources.values()), "facts": facts,
            "ready_fact_count": sum(row["release_eligible"] for row in facts)}


@router.post("/rag-v2/curated-review/sources/{source_id}/rights")
def review_curated_source_rights(source_id: str, payload: CuratedSourceRightsReview,
                                session: Session = Depends(get_db), actor: str = Depends(require_admin)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    source = session.get(AgroSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source was not found.")
    versions = session.scalars(select(AgroSourceVersion).where(AgroSourceVersion.source_id == source_id)).all()
    version_hashes = {row.source_version_id: row.content_hash for row in versions
                      if row.lifecycle_status not in {"REJECTED", "SUPERSEDED"}}
    if payload.decision == "RIGHTS_VERIFIED" and (not payload.proof_reference or not all((
        payload.snapshot_allowed, payload.quote_allowed, payload.embedding_allowed,
        payload.excerpt_publication_allowed,
    ))):
        raise HTTPException(status_code=422, detail="Rights verification requires a proof reference and all four explicit permissions.")
    if payload.decision == "RIGHTS_VERIFIED" and (source.lifecycle_status in {"REJECTED", "SUPERSEDED"}
            or not version_hashes or any(not re.fullmatch(r"[0-9a-fA-F]{64}", value or "") for value in version_hashes.values())):
        raise HTTPException(status_code=422, detail="Rights verification requires current source versions with immutable snapshot hashes.")
    operation = AdminOperation(operation_type="curated_source_rights", status="completed", actor=actor,
        payload={**payload.model_dump(), "source_id": source_id, "source_url": source.canonical_url,
                 "source_version_hashes": version_hashes},
        progress={}, result={"decision": payload.decision}, completed_at=datetime.now(timezone.utc))
    session.add(operation)
    session.commit()
    return {"operation_id": operation.operation_id, "decision": payload.decision,
            "reviewer": actor, "timestamp": operation.completed_at}


@router.post("/rag-v2/curated-review/facts/{fact_id}")
def review_curated_fact(fact_id: str, payload: CuratedFactProjectReview,
                        session: Session = Depends(get_db), actor: str = Depends(require_admin)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    reference = next((row for row in _curated_review_rows(session) if row["fact_id"] == fact_id), None)
    if reference is None:
        raise HTTPException(status_code=404, detail="Fact is not in the curated review batch.")
    operation = AdminOperation(operation_type="curated_fact_review", status="completed", actor=actor,
        payload={**payload.model_dump(), "fact_id": fact_id, "source_id": reference["source_id"],
                 "source_url": reference["source_url"], "source_version_id": reference["source_version_id"],
                 "source_hash": reference["source_sha256"], "evidence_id": reference["evidence_id"]},
        progress={}, result={"decision": payload.decision}, completed_at=datetime.now(timezone.utc))
    session.add(operation)
    session.commit()
    return {"operation_id": operation.operation_id, "decision": payload.decision,
            "reviewer": actor, "timestamp": operation.completed_at}


def _agronomy_draft(kind: str, payload: AgroStageDraft | AgroRequirementDraft | AgroPracticeDraft,
                     session: Session, actor: str) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    try:
        return create_draft(session, kind, payload.model_dump(), get_settings().rag_v2_release_id, actor)
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/rag-v2/agronomy/stages", status_code=status.HTTP_201_CREATED)
def create_agronomy_stage(payload: AgroStageDraft, session: Session = Depends(get_db),
                         actor: str = Depends(require_admin)) -> dict[str, Any]:
    return _agronomy_draft("stages", payload, session, actor)


@router.post("/rag-v2/agronomy/requirements", status_code=status.HTTP_201_CREATED)
def create_agronomy_requirement(payload: AgroRequirementDraft, session: Session = Depends(get_db),
                                actor: str = Depends(require_admin)) -> dict[str, Any]:
    return _agronomy_draft("requirements", payload, session, actor)


@router.post("/rag-v2/agronomy/practices", status_code=status.HTTP_201_CREATED)
def create_agronomy_practice(payload: AgroPracticeDraft, session: Session = Depends(get_db),
                             actor: str = Depends(require_admin)) -> dict[str, Any]:
    return _agronomy_draft("practices", payload, session, actor)


@router.post("/rag-v2/agronomy/{kind}/{record_id}/review")
def review_agronomy_record(kind: str, record_id: str, payload: AgroStructuredReview,
                          session: Session = Depends(get_db), actor: str = Depends(require_admin)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    try:
        return review_draft(session, kind, record_id, payload.status, payload.note,
                            get_settings().rag_v2_release_id, actor)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/rag-v2/sources", status_code=status.HTTP_201_CREATED)
def register_rag_v2_source(request: AgroV2SourceCreate, session: Session = Depends(get_db)) -> dict[str, Any]:
    """Register a discovery candidate; it is not evidence and is not indexed."""
    try:
        source = AgroRagV2Repository(session).register_candidate(
            title=request.title,
            canonical_url=request.canonical_url,
            crop_id=request.crop_id,
            production_system=request.production_system,
            source_org=request.source_org,
            source_type=request.source_type,
            source_metadata=request.source_metadata,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    session.commit()
    return {"source_id": source.source_id, "status": source.lifecycle_status, "indexed": False}


@router.post("/rag-v2/evidence/{evidence_id}/review")
def review_rag_v2_evidence(evidence_id: str, request: AgroV2EvidenceReview, actor: str = Depends(require_admin), session: Session = Depends(get_db)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    try:
        current = session.get(AgroEvidence, evidence_id)
        if current is not None and current.review_status not in {"REVIEW_REQUIRED", "APPROVED"}:
            raise ValueError("Published, rejected and superseded evidence cannot be reviewed again.")
        if current is not None and request.status == "APPROVED":
            version = session.get(AgroSourceVersion, current.source_version_id)
            source = session.get(AgroSource, version.source_id) if version else None
            if (not version or not source or version.lifecycle_status in {"REJECTED", "SUPERSEDED"}
                    or source.lifecycle_status in {"REJECTED", "SUPERSEDED"}
                    or source.crop_id != current.crop_id or source.production_system != current.production_system):
                raise ValueError("Evidence approval requires matching, non-rejected source provenance.")
        evidence = AgroRagV2Repository(session).review_evidence(
            evidence_id, status=request.status, reviewer=actor, notes=request.notes
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(error)) from error
    session.commit()
    return {"evidence_id": evidence.evidence_id, "review_status": evidence.review_status}


@router.post("/rag-v2/evidence/{evidence_id}/facts", status_code=status.HTTP_201_CREATED)
def create_rag_v2_fact(evidence_id: str, request: AgroV2FactCreate, session: Session = Depends(get_db)) -> dict[str, Any]:
    """Draft one cited AGE_SPECIFIC, STAGE_SPECIFIC or CROP_GENERAL fact."""
    settings = get_settings()
    if request.release_id != settings.rag_v2_release_id:
        raise HTTPException(status_code=409, detail="Fact release_id must match the configured V2 release.")
    try:
        fact = AgroRagV2Repository(session).create_fact(
            evidence_id,
            release_id=request.release_id,
            fact_type=request.fact_type,
            fact_payload=request.fact_payload,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    session.commit()
    return {"fact_id": fact.fact_id, "review_status": fact.review_status, "indexed": False}


@router.post("/rag-v2/facts/review-batch")
def review_rag_v2_facts_batch(request: AgroV2FactBatchReview, actor: str = Depends(require_admin), session: Session = Depends(get_db)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    try:
        facts = AgroRagV2Repository(session).review_facts_batch(
            request.fact_ids, status=request.status, reviewer=actor, notes=request.notes
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    session.commit()
    return {"fact_ids": [fact.fact_id for fact in facts], "review_status": request.status}


@router.post("/rag-v2/facts/{fact_id}/review")
def review_rag_v2_fact(fact_id: str, request: AgroV2FactReview, actor: str = Depends(require_admin), session: Session = Depends(get_db)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    try:
        fact = AgroRagV2Repository(session).review_fact(
            fact_id, status=request.status, reviewer=actor, notes=request.notes
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    session.commit()
    return {"fact_id": fact.fact_id, "review_status": fact.review_status}


@router.post("/rag-v2/facts/{fact_id}/publish")
def publish_rag_v2_fact(fact_id: str, request: AgroV2FactPublish, actor: str = Depends(require_admin), session: Session = Depends(get_db)) -> dict[str, Any]:
    if not get_settings().rag_v2_write_enabled:
        raise HTTPException(status_code=503, detail="RAG V2 writes are disabled.")
    if request.release_id != get_settings().rag_v2_release_id:
        raise HTTPException(status_code=409, detail="Fact release_id must match the configured V2 release.")
    try:
        current = session.get(AgroFact, fact_id)
        if current is None:
            raise LookupError("V2 fact was not found.")
        context = publication_context(session, current)
        fact = AgroRagV2Repository(session).publish_fact(
            fact_id, release_id=request.release_id, reviewer=actor
        )
        session.add(AdminOperation(operation_type="agronomy_review", status="completed", actor=actor,
            payload={**context, "kind": "facts", "record_id": fact_id, "decision": "PUBLISHED", "release_id": request.release_id,
                     "reason": (fact.fact_payload or {}).get("review", {}).get("notes"),
                     "applicability": (fact.fact_payload or {}).get("applicability")}, progress={}, completed_at=datetime.now(timezone.utc)))
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    session.commit()
    return {"fact_id": fact.fact_id, "review_status": fact.review_status, "published_at": fact.published_at}


def _http_json(base_url: str, path: str, params: dict[str, Any] | None = None, *, timeout: float = 1.5) -> dict[str, Any]:
    """Read an internal observability API without sending client-controlled URLs."""
    query = f"?{urllib.parse.urlencode(params)}" if params else ""
    url = f"{base_url.rstrip('/')}{path}{query}"
    with urllib.request.urlopen(url, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("monitoring response is not an object")
    return payload


def _probe_service(name: str, base_url: str, path: str, *, healthy_label: str = "reachable", detail: str | None = None) -> dict[str, Any]:
    checked_at = datetime.now(timezone.utc)
    try:
        url = f"{base_url.rstrip('/')}{path}"
        with urllib.request.urlopen(url, timeout=1.5) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"HTTP {response.status}")
        return {"id": name, "status": healthy_label, "detail": detail or "HTTP endpoint responded", "checked_at": checked_at}
    except Exception as error:
        return {"id": name, "status": "unavailable", "detail": f"{type(error).__name__} while checking service", "checked_at": checked_at}


def _prometheus_data(base_url: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
    payload = _http_json(base_url, path, params)
    if payload.get("status") != "success":
        raise RuntimeError("Prometheus query was not successful")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("Prometheus data is not an object")
    return data


def _prometheus_query(base_url: str, expression: str) -> Any:
    """Compatibility helper used by the small legacy monitoring endpoint."""
    results = _prometheus_data(base_url, "/api/v1/query", {"query": expression}).get("result", [])
    return results[0].get("value", [None, None])[1] if results and results[0].get("value") else None


def _as_finite(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _prometheus_scalar(base_url: str, expression: str) -> float | None:
    value = _prometheus_query(base_url, expression)
    return _as_finite(value)


def _metric_label(metric: dict[str, str], fallback: str) -> str:
    for key in ("stage", "status_class", "outcome", "result", "kind", "error_category", "interface", "volume", "service", "reason", "route"):
        if metric.get(key):
            return metric[key]
    return fallback


def _prometheus_range(base_url: str, expression: str, start: datetime, end: datetime, step_seconds: int, fallback_name: str) -> list[dict[str, Any]]:
    data = _prometheus_data(
        base_url,
        "/api/v1/query_range",
        {"query": expression, "start": f"{start.timestamp():.3f}", "end": f"{end.timestamp():.3f}", "step": str(step_seconds)},
    )
    series: list[dict[str, Any]] = []
    for item in data.get("result", []):
        metric = item.get("metric") if isinstance(item.get("metric"), dict) else {}
        points: list[dict[str, Any]] = []
        for raw_point in item.get("values", []):
            if not isinstance(raw_point, list) or len(raw_point) != 2:
                continue
            timestamp = _as_finite(raw_point[0])
            value = _as_finite(raw_point[1])
            if timestamp is None:
                continue
            points.append({"at": datetime.fromtimestamp(timestamp, tz=timezone.utc), "value": value})
        if points:
            observed = {round(point["at"].timestamp(), 3): point["value"] for point in points}
            first = float(f"{start.timestamp():.3f}")
            last = float(f"{end.timestamp():.3f}")
            # Preserve holes across missed scrapes instead of drawing a line through them.
            points = [{"at": datetime.fromtimestamp(first + i * step_seconds, tz=timezone.utc),
                       "value": observed.get(round(first + i * step_seconds, 3))}
                      for i in range(max(0, int((last - first) / step_seconds)) + 1)]
            series.append({"name": _metric_label(metric, fallback_name), "labels": metric, "points": points})
    return series


def _database_rag_summary(session: Session) -> tuple[dict[str, int], dict[str, int], dict[str, Any]]:
    """Return DB state only; dashboard polling never triggers a Qdrant scan."""
    by_status = {
        str(status): int(count)
        for status, count in session.execute(select(Document.status, func.count()).group_by(Document.status)).all()
    }
    by_scope = {
        str(scope): int(count)
        for scope, count in session.execute(select(Document.retrieval_scope, func.count()).group_by(Document.retrieval_scope)).all()
    }
    latest = session.scalar(
        select(AdminOperation)
        .where(AdminOperation.operation_type == "rag_verify")
        .order_by(AdminOperation.completed_at.desc(), AdminOperation.created_at.desc())
        .limit(1)
    )
    if latest is None:
        return by_status, by_scope, {"status": "not_checked", "message": "No recorded RAG consistency verification yet."}
    result = latest.result or {}
    return by_status, by_scope, {
        "status": "recorded" if latest.status == "completed" else latest.status,
        "checked_at": latest.completed_at or latest.created_at,
        "active_vectors": result.get("active_vectors"),
        "message": result.get("message"),
        "operation_id": latest.operation_id,
    }


def _job_counts(jobs: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"queued": 0, "processing": 0, "failed": 0, "completed": 0}
    for job in jobs:
        current = str(job.get("status") or "unknown")
        if current in counts:
            counts[current] += 1
    counts["active"] = counts["queued"] + counts["processing"]
    return counts


def _dashboard_services(session: Session, settings: Any) -> list[dict[str, Any]]:
    """Probe defined HTTP/readiness endpoints, never Docker/container state."""
    checked_at = datetime.now(timezone.utc)
    services: list[dict[str, Any]] = []
    # Reaching this route proves FastAPI has accepted the request; PostgreSQL
    # gets a separate probe so an available backend is not confused with an
    # available database.
    services.append({"id": "backend", "status": "reachable", "detail": "Admin dashboard request is being served by FastAPI", "checked_at": checked_at})
    try:
        session.execute(text("SELECT 1"))
        services.append({"id": "postgres", "status": "ready", "detail": "SELECT 1 readiness query succeeded", "checked_at": checked_at})
    except Exception as error:
        services.append({"id": "postgres", "status": "unavailable", "detail": f"Readiness query failed: {type(error).__name__}", "checked_at": checked_at})
    probes = [
        ("frontend", "http://frontend:8080", "/health"),
        ("qdrant", settings.qdrant_url, "/healthz"),
        ("minio", settings.s3_endpoint_url, "/minio/health/live"),
        ("mlflow", settings.mlflow_internal_url, "/health"),
        ("grafana", "http://grafana:3000", "/api/health"),
        ("alertmanager", "http://alertmanager:9093", "/-/ready"),
        ("loki", settings.loki_internal_url, "/ready"),
    ]
    if settings.metrics_enabled:
        probes.append(("prometheus", settings.prometheus_internal_url, "/-/ready"))
    else:
        services.append({"id": "prometheus", "status": "not_configured", "detail": "METRICS_ENABLED is false", "checked_at": checked_at})
    # Only HTTP probes run concurrently; the SQLAlchemy session stays on its owner thread.
    with ThreadPoolExecutor(max_workers=8) as pool:
        services.extend(pool.map(lambda args: _probe_service(*args), probes))
    # Compose profiles do not provide a heartbeat or a queue protocol.  Saying
    # "not monitored" is more honest than inferring a running worker from its
    # configuration or a stale row in the operation table.
    services.extend([
        {"id": "weather-scheduler", "status": "not_monitored", "detail": "No worker heartbeat endpoint is implemented", "checked_at": checked_at},
        {"id": "admin-worker", "status": "not_monitored", "detail": "Operation rows show work state; they do not prove the worker process is live", "checked_at": checked_at},
        {"id": "promtail", "status": "not_monitored", "detail": "Loki can confirm received logs but this project has no Promtail heartbeat endpoint", "checked_at": checked_at},
    ])
    return services


def _prometheus_dashboard(settings: Any, window: str, start: datetime, end: datetime, step_seconds: int) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Read-only operational telemetry; missing observations remain missing."""
    if not settings.metrics_enabled:
        return ({"status": "not_configured"}, {}, [], [])
    lookback = f"[{window}]"
    rate_window = "[5m]" if window in {"6h", "24h"} else "[1m]"
    app = 'route=~"/api/.*",route!~"/api/admin(/.*)?"'
    # Application traffic excludes admin polling, scrape/readiness and unknown non-API paths.
    request_metric = f'agro_http_requests_total{{{app}}}'
    duration_metric = f'agro_http_request_duration_seconds_bucket{{{app}}}'
    scalar_queries = {
        "requests": f"sum(increase({request_metric}{lookback}))",
        "all_requests": f"sum(increase(agro_http_requests_total{lookback}))",
        "errors_5xx": f'sum(increase(agro_http_requests_total{{{app},status_class="5xx"}}{lookback})) or vector(0)',
        "request_rate": f"sum(rate({request_metric}{rate_window}))",
        "p50_seconds": f"histogram_quantile(0.50, sum(rate({duration_metric}{rate_window})) by (le))",
        "p95_seconds": f"histogram_quantile(0.95, sum(rate({duration_metric}{rate_window})) by (le))",
        "api_cpu_cores": f'sum(rate(process_cpu_seconds_total{{job="backend"}}{rate_window}))',
        "api_memory_mib": 'sum(process_resident_memory_bytes{job="backend"}) / 1048576',
        "api_uptime_seconds": 'time() - max(process_start_time_seconds{job="backend"})',
        "active_requests": 'sum(agro_http_requests_in_flight{scope="application",job="backend"})',
        "chat_requests": f'sum(increase(agro_http_requests_total{{route="/api/chat",method="POST"}}{lookback}))',
        "weather_requests": f'sum(increase(agro_http_requests_total{{route=~"/api/weather.*"}}{lookback}))',
        "rag_queries": f'sum(increase(agro_rag_queries_total{lookback}))',
        "rag_empty": f'sum(increase(agro_rag_queries_total{{result="empty"}}{lookback})) or vector(0)',
        "provider_attempts": f'sum(increase(agro_provider_attempts_total{lookback}))',
        "provider_errors": f'sum(increase(agro_provider_errors_total{lookback}))',
        "provider_cancelled": f'sum(increase(agro_provider_attempts_total{{outcome="cancelled"}}{lookback}))',
        "rag_candidate_mean": f'sum(increase(agro_rag_candidate_count_sum{{kind="candidates"}}{lookback})) / sum(increase(agro_rag_candidate_count_count{{kind="candidates"}}{lookback}))',
        "rag_selected_mean": f'sum(increase(agro_rag_candidate_count_sum{{kind="selected"}}{lookback})) / sum(increase(agro_rag_candidate_count_count{{kind="selected"}}{lookback}))',
    }
    # A frozen heartbeat or failed scrape must not draw cached host values as current.
    host_fresh = '(time() - agro_host_agent_heartbeat_timestamp_seconds{job="host-agent"} < 90) and on() (up{job="host-agent"} == 1)'
    range_queries = {
        "throughput": (f"sum(rate({request_metric}{rate_window}))", "Application"),
        "background": (f'sum(rate(agro_http_requests_total{{route=~"/api/admin(/.*)?|/metrics|/ready|/health"}}{rate_window}))', "Monitoring"),
        "http_status": (f"sum(rate({request_metric}{rate_window})) by (status_class)", "HTTP"),
        "latency_p50": (scalar_queries["p50_seconds"], "p50"),
        "latency_p95": (scalar_queries["p95_seconds"], "p95"),
        "cpu": (scalar_queries["api_cpu_cores"], "API CPU"),
        "memory": ('sum(process_resident_memory_bytes{job="backend"}) / 1048576', "API RAM"),
        "stage": (f'sum(rate(agro_chat_stage_duration_seconds_sum{{stage=~"weather|hourly_weather|retrieval|llm"}}{rate_window})) by (stage) / sum(rate(agro_chat_stage_duration_seconds_count{{stage=~"weather|hourly_weather|retrieval|llm"}}{rate_window})) by (stage)', "stage"),
        "host_cpu": (f'sum(agro_host_cpu_percent) and on() ({host_fresh})', 'Windows CPU'),
        "host_memory": (f'sum(agro_host_memory_used_percent) and on() ({host_fresh})', 'Windows RAM'),
        "host_network": (f'sum(rate(agro_host_network_rx_bytes_total{rate_window})) by (interface) and on() ({host_fresh})', 'Network receive'),
        "host_network_tx": (f'sum(rate(agro_host_network_tx_bytes_total{rate_window})) by (interface) and on() ({host_fresh})', 'Network transmit'),
        "host_disk_read": (f'sum(rate(agro_host_disk_read_bytes_total{rate_window})) and on() ({host_fresh})', 'Disk read'),
        "host_disk_write": (f'sum(rate(agro_host_disk_write_bytes_total{rate_window})) and on() ({host_fresh})', 'Disk write'),
        "container_cpu": (f'sum(agro_container_cpu_percent) by (service) and on() ({host_fresh}) and on() (agro_host_docker_collection_ok == 1)', 'Container CPU'),
        "container_memory": (f'sum(agro_container_memory_bytes) by (service) / 1048576 and on() ({host_fresh}) and on() (agro_host_docker_collection_ok == 1)', 'Container RAM'),
        "rag_candidates": (f'sum(rate(agro_rag_candidate_count_sum{rate_window})) by (kind) / sum(rate(agro_rag_candidate_count_count{rate_window})) by (kind)', 'RAG candidates'),
        "provider_errors": (f'sum(rate(agro_provider_errors_total{rate_window})) by (error_category)', 'Provider errors'),
        "provider_latency": (f'histogram_quantile(0.95, sum(rate(agro_provider_attempt_duration_seconds_bucket{rate_window})) by (le))', 'Provider p95'),
    }
    endpoint_queries = {
        "count": f"sum(increase({request_metric}{lookback})) by (method,route)",
        "errors": f'sum(increase(agro_http_requests_total{{{app},status_class="5xx"}}{lookback})) by (method,route)',
        "mean_seconds": f'sum(increase(agro_http_request_duration_seconds_sum{{{app}}}{lookback})) by (method,route) / sum(increase(agro_http_request_duration_seconds_count{{{app}}}{lookback})) by (method,route)',
        "p95_seconds": f"histogram_quantile(0.95, sum(rate({duration_metric}{rate_window})) by (method,route,le))",
    }
    breakdown_queries = {
        "provider_errors": f'sum(increase(agro_provider_errors_total{lookback})) by (provider,error_category)',
        "provider_attempts": f'sum(increase(agro_provider_attempts_total{lookback})) by (outcome)',
        "rag_empty_reasons": f'sum(increase(agro_rag_empty_total{lookback})) by (reason)',
        "actions": f'sum(increase(agro_actions_total{lookback})) by (outcome)',
        "admission": f'sum(increase(agro_admission_total{lookback})) by (outcome)',
        "weather_context": f'sum(increase(agro_weather_context_total{lookback})) by (status,coverage)',
    }
    try:
        _http_json(settings.prometheus_internal_url, "/api/v1/status/buildinfo")
        query_errors = []
        tasks = [("scalar", k, v) for k, v in scalar_queries.items()] + [("range", k, v) for k, v in range_queries.items()] + [("endpoint", k, v) for k, v in endpoint_queries.items()] + [("breakdown", k, v) for k, v in breakdown_queries.items()]
        def query(task):
            kind, name, expression = task
            try:
                if kind == "scalar": return kind, name, _prometheus_scalar(settings.prometheus_internal_url, expression)
                if kind == "range": return kind, name, _prometheus_range(settings.prometheus_internal_url, expression[0], start, end, step_seconds, expression[1])
                return kind, name, _prometheus_data(settings.prometheus_internal_url, "/api/v1/query", {"query": expression}).get("result", [])
            except Exception:
                query_errors.append(kind+':'+name)
                return kind, name, None if kind=='scalar' else []
        with ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(pool.map(query, tasks))
        scalars = {name: value for kind, name, value in responses if kind == "scalar"}
        series = {name: value for kind, name, value in responses if kind == "range"}
        vectors = {name: value for kind, name, value in responses if kind == "endpoint"}
        scalars['breakdowns'] = {name: [{"labels": row.get('metric', {}), "value": _as_finite(row.get('value', [None, None])[1])} for row in value] for kind, name, value in responses if kind == 'breakdown'}
        if scalars["requests"] is None: scalars["errors_5xx"] = None
        if scalars["rag_queries"] is None: scalars["rag_empty"] = None
        endpoints = {}
        for field, vector in vectors.items():
            for item in vector:
                labels = item.get("metric", {})
                route, method = labels.get("route"), labels.get("method")
                if not isinstance(route, str) or not route.startswith('/api/') or route.startswith('/api/admin') or not method: continue
                key = method, route
                row = endpoints.setdefault(key, {"method": method, "route": route})
                row[field] = _as_finite(item.get("value", [None, None])[1])
        for row in endpoints.values():
            # An absent 5xx label means zero only if this endpoint has a measured request counter.
            if row.get("count") is not None and 'errors' not in row and 'endpoint:errors' not in query_errors: row["errors"] = 0.0
        scalars["endpoints"] = sorted(endpoints.values(), key=lambda row: row.get("count") or 0, reverse=True)[:12]
        try: firing = _prometheus_data(settings.prometheus_internal_url, "/api/v1/query", {"query": 'ALERTS{alertstate="firing"}'}).get("result", [])
        except Exception:
            query_errors.append('alerts'); firing=[]
        alerts = [{"name": item.get("metric", {}).get("alertname", "Unnamed alert"), "severity": item.get("metric", {}).get("severity", "unknown"), "labels": item.get("metric", {})} for item in firing if isinstance(item, dict)]
        return ({"status": "connected", "checked_at": datetime.now(timezone.utc), "query_errors": sorted(query_errors)}, scalars, [
            {"key": "throughput", "series": [*series["throughput"], *series["background"]]},
            {"key": "http_status", "series": series["http_status"]},
            {"key": "latency", "series": [*series["latency_p50"], *series["latency_p95"]]},
            {"key": "stage", "series": series["stage"]},
            {"key": "cpu", "series": series["cpu"]},
            {"key": "memory", "series": series["memory"]},
            *[{"key": key, "series": series[key]} for key in ('host_cpu','host_memory','container_cpu','container_memory','rag_candidates','provider_errors','provider_latency')],
            {"key": "host_network", "series": [*[{**s, 'name': s['name']+' · nhận'} for s in series['host_network']], *[{**s, 'name': s['name']+' · gửi'} for s in series['host_network_tx']]]},
            {"key": "host_disk", "series": [*series['host_disk_read'], *series['host_disk_write']]},
        ], alerts)
    except Exception as error:
        return ({"status": "unavailable", "detail": f"{type(error).__name__} while querying Prometheus", "checked_at": datetime.now(timezone.utc)}, {}, [], [])


def _surface_monitoring(settings: Any) -> dict[str, Any]:
    """Sanitized state files only: never train, download, scan Qdrant or expose provider payloads."""
    if not getattr(settings, "weather_ai_current_enabled", False) or getattr(settings, "environment", "") != "development":
        return {"status": "not_configured"}
    try:
        from pipelines.weather.surface_operations import status as surface_status
        state = surface_status()
        jobs = []
        for name, record in state.get("jobs", {}).items():
            jobs.append({"job": name, **{key: record.get(key) for key in ("status", "work_state", "started_at", "finished_at", "seconds", "reason", "error_type")}, "result_status": (record.get("result") or {}).get("status")})
        forecast = {key: state.get("forecast", {}).get(key) for key in ("status", "run_id", "issue_time", "age_hours")}
        watcher = {key: state.get("era5_watcher", {}).get(key) for key in ("status", "heartbeat_at")}
        return {"status": "available", "forecast": forecast, "jobs": jobs, "era5_days": state.get("era5_days"), "era5_latest_day": state.get("era5_latest_day"), "watcher": watcher}
    except (OSError, ValueError, KeyError, ImportError, TypeError):
        return {"status": "unavailable"}


def _infrastructure_monitoring(settings: Any, now: datetime | None = None) -> dict[str, Any]:
    """Read the loopback host agent; never access a Docker socket from the API."""
    now = now or datetime.now(timezone.utc)
    try:
        raw = _http_json(getattr(settings, 'monitoring_agent_internal_url', 'http://host.docker.internal:9810'), '/snapshot', {})
        checked = datetime.fromisoformat(raw['checked_at'])
        age = (now - checked).total_seconds()
        if age < 0: raise ValueError('Future host snapshot')
        host = raw.get('host') or {}; docker = raw.get('docker') or {}
        host_fields = ('status', 'checked_at', 'platform', 'cpu_percent', 'cpu_count', 'memory_total_bytes', 'memory_available_bytes', 'memory_used_percent', 'uptime_seconds', 'disk_read_bytes', 'disk_write_bytes')
        host_result = {key: host.get(key) for key in host_fields}
        host_result['volumes'] = [{key: row.get(key) for key in ('volume', 'total_bytes', 'free_bytes', 'used_percent')} for row in host.get('volumes', [])[:32]]
        container_fields = ('name','service','state','health','started_at','exit_code','restarts','cpu_percent','memory_bytes','memory_limit_bytes','network_rx_bytes','network_tx_bytes','block_read_bytes','block_write_bytes','pids')
        containers = [{key: row.get(key) for key in container_fields} for row in docker.get('containers', [])[:100]]
        workers = []
        for row in raw.get('workers', [])[:10]:
            worker = {key: row.get(key) for key in ('worker','heartbeat_at','phase','operation')}
            if row.get('heartbeat_at'):
                worker_age = (now - datetime.fromisoformat(row['heartbeat_at'])).total_seconds()
                worker.update(age_seconds=worker_age if worker_age >= 0 else None,
                              state='unobserved' if worker_age < 0 else 'stopped' if row.get('state') == 'stopped' else 'online' if worker_age <= 90 else 'stale')
            else: worker.update(age_seconds=None, state='unobserved')
            workers.append(worker)
        jobs = [{key: row.get(key) for key in ('job_id','status','phase','created_at','started_at')} for row in raw.get('training_jobs', [])[:100]]
        return dict(status='available' if age <= 90 else 'stale', checked_at=raw['checked_at'], age_seconds=age,
                    host=host_result, docker=dict(status=docker.get('status'), checked_at=docker.get('checked_at'), containers=containers),
                    workers=workers, training_jobs=jobs)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as error:
        return dict(status='unavailable', error_type=type(error).__name__)


def _operations_monitoring(session: Session, start: datetime, now: datetime) -> dict[str, Any]:
    """Operational queue rows, kept distinct from worker/process liveness."""
    kinds = OPERATION_JOB_TYPES
    counts = {str(state): int(count) for state, count in session.execute(select(AdminOperation.status, func.count()).where(
        AdminOperation.operation_type.in_(kinds), AdminOperation.status.in_(('queued','running'))).group_by(AdminOperation.status)).all()}
    finished = {str(state): int(count) for state, count in session.execute(select(AdminOperation.status, func.count()).where(
        AdminOperation.operation_type.in_(kinds), AdminOperation.status.in_(('completed','failed')), AdminOperation.completed_at >= start).group_by(AdminOperation.status)).all()}
    active = session.scalars(select(AdminOperation).where(AdminOperation.operation_type.in_(kinds), AdminOperation.status.in_(('queued','running'))).order_by(AdminOperation.created_at).limit(20)).all()
    recent = session.scalars(select(AdminOperation).where(AdminOperation.operation_type.in_(kinds), AdminOperation.status.in_(('completed','failed')), AdminOperation.completed_at >= start).order_by(AdminOperation.completed_at.desc()).limit(10)).all()
    def utc(value): return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value
    def serialize(row):
        started, completed = utc(row.started_at), utc(row.completed_at)
        return dict(operation_id=row.operation_id, operation_type=row.operation_type, status=row.status,
                    created_at=utc(row.created_at), started_at=started, completed_at=completed,
                    elapsed_seconds=max(0, ((completed or now)-started).total_seconds()) if started else None,
                    phase=(row.progress or {}).get('phase'))
    return dict(queued=counts.get('queued',0), running=counts.get('running',0),
                completed=finished.get('completed',0), failed=finished.get('failed',0),
                active=[serialize(row) for row in active], recent=[serialize(row) for row in recent])


def _dashboard_snapshot(session: Session, window: str) -> dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    duration, step_seconds = _DASHBOARD_WINDOWS[window]
    start = now - duration
    latest, freshness, jobs = _weather_summary(session)
    job_counts = _job_counts(jobs)
    by_status, by_scope, rag_consistency = _database_rag_summary(session)
    prometheus, metrics, charts, alerts = _prometheus_dashboard(settings, window, start, now, step_seconds)
    model = _model_state()
    services = _dashboard_services(session, settings)
    storage = _object_storage_summary(session, settings)
    mlops = _mlops_summary(session, settings, model)
    infrastructure = _infrastructure_monitoring(settings)
    if infrastructure.get('status') == 'available':
        workers = {row['worker']: row for row in infrastructure.get('workers', [])}
        containers = {row['service']: row for row in infrastructure.get('docker', {}).get('containers', [])}
        for service in services:
            name = service['id']; worker = workers.get(name); container = containers.get(name)
            if worker and worker['state'] in {'online', 'stale', 'stopped'}:
                service.update(status='reachable' if worker['state']=='online' else 'degraded', detail=f"Worker heartbeat {worker['state']}; age {worker['age_seconds']:.0f}s")
            elif name in {'admin-worker','weather-scheduler','promtail'} and container:
                service.update(status='stopped' if container['state']!='running' else 'not_monitored' if worker else 'reachable', detail=f"Container {container['state']}; heartbeat {'not observed' if worker else 'not applicable'}")
    request_count = metrics.get("requests")
    error_count = metrics.get("errors_5xx")
    error_rate = (error_count / request_count) if request_count is not None and error_count is not None and request_count > 0 else None
    return {
        "generated_at": now,
        "window": {"key": window, "start": start, "end": now, "step_seconds": step_seconds},
        "prometheus": prometheus,
        "summary": {
            "requests": request_count,
            "request_rate_per_second": metrics.get("request_rate"),
            "errors_5xx": error_count,
            "error_rate_5xx": error_rate,
            "p50_seconds": metrics.get("p50_seconds"),
            "p95_seconds": metrics.get("p95_seconds"),
            "all_requests": metrics.get("all_requests"),
            "active_requests": metrics.get("active_requests"),
            "api_cpu_cores": metrics.get("api_cpu_cores"),
            "api_memory_mib": metrics.get("api_memory_mib"),
            "api_uptime_seconds": metrics.get("api_uptime_seconds"),
            "chat_requests": metrics.get("chat_requests"),
            "weather_requests": metrics.get("weather_requests"),
            "rag_queries": metrics.get("rag_queries"),
            "rag_empty": metrics.get("rag_empty"),
            **{key: metrics.get(key) for key in ('provider_attempts','provider_errors','provider_cancelled','rag_candidate_mean','rag_selected_mean')},
            "jobs_active": job_counts["active"],
            "jobs_failed": job_counts["failed"],
        },
        "endpoints": metrics.get("endpoints", []),
        "resource_scope": "backend_process",
        "traffic_scope": "api_except_admin",
        "surface": _surface_monitoring(settings),
        "infrastructure": infrastructure,
        "operations_queue": _operations_monitoring(session, start, now),
        "breakdowns": metrics.get('breakdowns', {}),
        "charts": charts,
        "services": services,
        "weather": {"latest_run": latest, "freshness_hours": freshness, "jobs": job_counts},
        "rag": {"documents_by_status": by_status, "documents_by_scope": by_scope, "consistency": rag_consistency},
        "storage": storage,
        "mlops": mlops,
        "recent_operations": [_operation(item).model_dump(mode="json") for item in _recent(session, 8)],
        "alerts": alerts,
        "links": {
            "grafana": settings.grafana_public_url,
            "prometheus": settings.prometheus_public_url,
            "logs": settings.grafana_loki_explore_url,
            "alertmanager": settings.alertmanager_public_url,
            "minio": settings.minio_console_public_url,
            "mlflow": settings.mlflow_public_url,
        },
    }


@router.get("/dashboard")
def dashboard(window: str = "1h", refresh: bool = False, session: Session = Depends(get_db)) -> dict[str, Any]:
    if window not in _DASHBOARD_WINDOWS:
        raise HTTPException(status_code=422, detail="window must be one of: 15m, 1h, 6h, 24h")
    now = time.monotonic()
    with _dashboard_cache_lock:
        cached = _dashboard_cache.get(window)
        if not refresh and cached is not None and cached[0] > now:
            return cached[1]
    snapshot = _dashboard_snapshot(session, window)
    with _dashboard_cache_lock:
        _dashboard_cache[window] = (time.monotonic() + _DASHBOARD_CACHE_TTL_SECONDS, snapshot)
    return snapshot


@router.get('/evaluation')
def evaluation_status() -> dict[str, Any]:
    """Scheduled evidence only; protected by the existing admin router guard."""
    from pipelines.system_evaluation import evaluation_status as snapshot
    return snapshot()


def _loki_query(settings: Any, query: str, start_ns: int, end_ns: int, limit: int) -> dict[str, Any]:
    return _http_json(
        settings.loki_internal_url,
        "/loki/api/v1/query_range",
        {"query": query, "start": str(start_ns), "end": str(end_ns), "limit": str(limit), "direction": "BACKWARD"},
    )


@router.get("/logs")
def logs(
    window: str = "1h",
    service: str | None = None,
    level: str = "all",
    trace_id: str | None = None,
    before_ns: int | None = None,
) -> dict[str, Any]:
    """Read bounded logs from Loki. Trace IDs are content filters, never labels."""
    if window not in _DASHBOARD_WINDOWS:
        raise HTTPException(status_code=422, detail="window must be one of: 15m, 1h, 6h, 24h")
    if level not in {"all", "error"}:
        raise HTTPException(status_code=422, detail="level must be all or error")
    if service and not _LOG_SERVICE_RE.fullmatch(service):
        raise HTTPException(status_code=422, detail="service contains unsupported characters")
    if trace_id and (len(trace_id) > 120 or not _LOG_SERVICE_RE.fullmatch(trace_id)):
        raise HTTPException(status_code=422, detail="trace_id contains unsupported characters")
    settings = get_settings()
    now_ns = int(datetime.now(timezone.utc).timestamp() * 1_000_000_000)
    duration, _ = _DASHBOARD_WINDOWS[window]
    start_ns = now_ns - int(duration.total_seconds() * 1_000_000_000)
    end_ns = min(before_ns, now_ns) if before_ns else now_ns
    selector = '{compose_project="agro-weather"}'
    if service:
        selector = f'{{compose_project="agro-weather",service="{service}"}}'
    query = selector
    if level == "error":
        query += ' |~ "(?i)(error|exception|failed)"'
    if trace_id:
        query += f' |= "{trace_id}"'
    try:
        payload = _loki_query(settings, query, start_ns, end_ns, 100)
        if payload.get("status") != "success":
            raise RuntimeError("Loki query was not successful")
        entries: list[dict[str, Any]] = []
        for stream in payload.get("data", {}).get("result", []):
            labels = stream.get("stream") if isinstance(stream.get("stream"), dict) else {}
            for raw in stream.get("values", []):
                if not isinstance(raw, list) or len(raw) != 2:
                    continue
                timestamp_ns = int(raw[0])
                entries.append({
                    "timestamp_ns": str(timestamp_ns),
                    "at": datetime.fromtimestamp(timestamp_ns / 1_000_000_000, tz=timezone.utc),
                    "service": labels.get("service", "unknown"),
                    "stream": labels.get("stream"),
                    "message": str(raw[1])[:4000],
                })
        entries.sort(key=lambda item: int(item["timestamp_ns"]), reverse=True)
        return {
            "status": "connected",
            "checked_at": datetime.now(timezone.utc),
            "items": entries[:100],
            "next_before_ns": str(int(entries[-1]["timestamp_ns"]) - 1) if len(entries) == 100 else None,
        }
    except Exception as error:
        return {"status": "unavailable", "checked_at": datetime.now(timezone.utc), "detail": f"{type(error).__name__} while querying Loki", "items": [], "next_before_ns": None}


@router.get("/monitoring")
def monitoring(session: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    checked_at = datetime.now(timezone.utc)
    latest, freshness, jobs = _weather_summary(session)
    failed_jobs = sum(1 for item in jobs if item["status"] == "failed")
    running_jobs = sum(1 for item in jobs if item["status"] in {"queued", "processing"})
    latest_consistency = session.scalar(
        select(AdminOperation).where(AdminOperation.operation_type == "rag_verify").order_by(AdminOperation.created_at.desc()).limit(1)
    )
    metrics: dict[str, Any] = {}
    prometheus: dict[str, Any] = {"status": "not_configured" if not settings.metrics_enabled else "checking"}
    if settings.metrics_enabled:
        queries = {
            "requests_1h": "sum(increase(agro_http_requests_total[1h]))",
            "errors_1h": "sum(increase(agro_http_requests_total{status_class=~\"5xx\"}[1h]))",
            "latency_p95_seconds": "histogram_quantile(0.95, sum(rate(agro_http_request_duration_seconds_bucket[1h])) by (le))",
            "weather_stage_seconds": "sum(rate(agro_chat_stage_duration_seconds_sum{stage=\"weather\"}[1h])) / sum(rate(agro_chat_stage_duration_seconds_count{stage=\"weather\"}[1h]))",
            "retrieval_stage_seconds": "sum(rate(agro_chat_stage_duration_seconds_sum{stage=\"retrieval\"}[1h])) / sum(rate(agro_chat_stage_duration_seconds_count{stage=\"retrieval\"}[1h]))",
            "llm_stage_seconds": "sum(rate(agro_chat_stage_duration_seconds_sum{stage=\"llm\"}[1h])) / sum(rate(agro_chat_stage_duration_seconds_count{stage=\"llm\"}[1h]))",
        }
        try:
            metrics = {name: _prometheus_query(settings.prometheus_internal_url, expression) for name, expression in queries.items()}
            prometheus = {"status": "connected", "checked_at": checked_at}
        except Exception as error:
            prometheus = {"status": "unavailable", "detail": type(error).__name__, "checked_at": checked_at}
    error_rate = None
    if metrics.get("requests_1h") not in (None, "0", 0):
        error_rate = float(metrics.get("errors_1h") or 0) / float(metrics["requests_1h"])
    by_status = {str(status): int(count) for status, count in session.execute(select(Document.status, func.count()).group_by(Document.status)).all()}
    by_scope = {str(scope): int(count) for scope, count in session.execute(select(Document.retrieval_scope, func.count()).group_by(Document.retrieval_scope)).all()}
    model = _model_state()
    storage = _object_storage_summary(session, settings)
    mlops = _mlops_summary(session, settings, model)
    return {
        "status": "healthy" if prometheus.get("status") in {"connected", "not_configured"} else "degraded",
        "checked_at": checked_at,
        "backend": {"status": "healthy", "readiness": "database reachable"},
        "prometheus": prometheus,
        "metrics": {**metrics, "error_rate_1h": error_rate, "window": "last 1 hour"},
        "weather": {"latest_run": latest, "freshness_hours": freshness},
        "rag": {"documents_by_status": by_status, "documents_by_scope": by_scope, "active_vectors": (latest_consistency.result or {}).get("active_vectors") if latest_consistency else None, "consistency": "last recorded check", "last_check": _operation(latest_consistency).model_dump(mode="json") if latest_consistency else None},
        "storage": storage,
        "mlops": mlops,
        "jobs": {"failed_recent": failed_jobs, "active_recent": running_jobs},
        "links": {"prometheus": settings.prometheus_public_url, "grafana": settings.grafana_public_url, "logs": settings.grafana_loki_explore_url, "alertmanager": settings.alertmanager_public_url, "minio": settings.minio_console_public_url, "mlflow": settings.mlflow_public_url},
    }


@router.get("/operations", response_model=list[AdminOperationResponse])
def operations(session: Session = Depends(get_db)) -> list[AdminOperationResponse]:
    return _recent(session, 50)


@router.get("/traces")
def traces(
    trace_id: str | None = None,
    run_id: str | None = None,
    include_debug: bool = False,
    session: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(AdviceTrace).order_by(AdviceTrace.created_at.desc()).limit(50)
    if trace_id:
        query = query.where(AdviceTrace.trace_id == trace_id)
    if run_id:
        query = query.where(AdviceTrace.forecast_run_id == run_id)
    return [
        {
            "trace_id": row.trace_id,
            "forecast_run_id": row.forecast_run_id,
            "model_version": row.model_version,
            "llm_model": row.llm_model,
            "prompt_version": row.prompt_version,
            "document_chunk_count": len(row.document_chunk_ids or []),
            "error": row.error_message,
            "created_at": row.created_at,
            **(
                {
                    "document_chunk_ids": row.document_chunk_ids or [],
                    "request_normalized": row.request_normalized,
                    "weather_context": row.weather_context,
                    # Execution telemetry contains stage timings and retrieval
                    # IDs/scores, but never the provider credential or prompt.
                    "execution": (row.request_normalized or {}).get("execution"),
                }
                if include_debug
                else {}
            ),
        }
        for row in session.scalars(query).all()
    ]


@router.get("/customer-experience")
def customer_experience(user_id: str | None = None, session: Session = Depends(get_db)) -> dict[str, Any]:
    """Bounded, admin-only diagnostics for the customer journey.

    HTTP metrics are aggregate across accounts; conversation traces can be scoped
    to one account. Browser-only errors are outside this telemetry.
    """
    user = session.get(FarmUser, user_id) if user_id else None
    if user_id and user is None:
        raise HTTPException(status_code=404, detail="Customer account not found.")

    since = datetime.now(timezone.utc) - timedelta(hours=24)
    base = select(AdviceTrace).join(Conversation, AdviceTrace.conversation_id == Conversation.conversation_id).where(
        Conversation.user_id.is_not(None), AdviceTrace.created_at >= since
    )
    if user_id:
        base = base.where(Conversation.user_id == user_id)
    trace_count = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    failure_count = session.scalar(select(func.count()).select_from(base.where(AdviceTrace.error_message.is_not(None)).subquery())) or 0
    recent = session.execute(
        select(AdviceTrace, FarmUser.user_id, FarmUser.email)
        .join(Conversation, AdviceTrace.conversation_id == Conversation.conversation_id)
        .join(FarmUser, Conversation.user_id == FarmUser.user_id)
        .where(AdviceTrace.created_at >= since, *([FarmUser.user_id == user_id] if user_id else []))
        .order_by(AdviceTrace.created_at.desc())
        .limit(20)
    ).all()

    settings = get_settings()
    api_errors: dict[str, Any] = {"status": "not_configured", "window": "1h", "flows": None}
    if settings.metrics_enabled:
        prefix = re.escape(settings.api_prefix.rstrip("/"))
        expression = (
            'sum by (route) (increase(agro_http_requests_total{status_class="5xx",'
            f'route=~"{prefix}/(account/.*|weather.*|locations/.*|chat)"' + '}[1h]))'
        )
        try:
            results = _prometheus_data(settings.prometheus_internal_url, "/api/v1/query", {"query": expression}).get("result", [])
            flows = {"account": 0.0, "weather": 0.0, "chat": 0.0}
            for item in results:
                route = (item.get("metric") or {}).get("route", "")
                value = _as_finite((item.get("value") or [None, None])[1])
                if value is None:
                    continue
                flow = "account" if "/account/" in route else "chat" if route.endswith("/chat") else "weather"
                flows[flow] += value
            api_errors = {"status": "connected", "window": "1h", "flows": flows}
        except Exception as error:
            api_errors = {"status": "unavailable", "window": "1h", "flows": None, "detail": type(error).__name__}

    return {
        "checked_at": datetime.now(timezone.utc),
        "user": {"user_id": user.user_id, "full_name": user.full_name, "email": user.email, "disabled_at": user.disabled_at} if user else None,
        "chat_24h": {"total": trace_count, "failed": failure_count},
        "api_errors": api_errors,
        "recent_traces": [
            {"trace_id": trace.trace_id, "user_id": owner_id, "user_email": email, "created_at": trace.created_at,
             "status": "failed" if trace.error_message else "completed",
             "error": trace.error_message[:500] if trace.error_message else None}
            for trace, owner_id, email in recent
        ],
    }


@router.get("/operations/{operation_id}", response_model=AdminOperationResponse)
def operation(operation_id: str, session: Session = Depends(get_db)) -> AdminOperationResponse:
    item = session.get(AdminOperation, operation_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Admin operation not found.")
    return _operation(item)


@router.post("/operations", response_model=AdminOperationResponse, status_code=status.HTTP_202_ACCEPTED)
def create_operation(
    request: AdminOperationCreate,
    actor: str = Header(default="admin", alias="X-Admin-Actor"),
    session: Session = Depends(get_db),
) -> AdminOperationResponse:
    if request.operation_type == "rag_sync" and not get_settings().rag_v1_writes_enabled:
        raise HTTPException(
            status_code=409,
            detail="V1 RAG write freeze is active; rag_sync is unavailable until explicitly re-enabled.",
        )
    allowed_payloads: dict[str, set[str]] = {
        "weather_update": set(), "weather_reprocess": {"run_time"}, "rag_sync": set(), "rag_verify": set(),
        "model_verify": set(), "model_register": {"registered_model"}, "model_prepare": set(),
        "model_promote": {"release_version", "registered_model", "registered_version"}, "model_rollback": set(),
    }
    unknown = set(request.payload) - allowed_payloads[request.operation_type]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Tham số không được phép: {sorted(unknown)}")
    if request.operation_type == "weather_reprocess":
        raw_time = request.payload.get("run_time")
        try:
            parsed = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
        except ValueError as error:
            raise HTTPException(status_code=422, detail="weather_reprocess.run_time phải là ISO 8601 có timezone.") from error
        if parsed.tzinfo is None:
            raise HTTPException(status_code=422, detail="weather_reprocess.run_time phải có timezone.")
    if request.operation_type == "model_promote" and not str(request.payload.get("release_version") or "").strip():
        raise HTTPException(status_code=422, detail="model_promote yêu cầu release_version.")
    if request.operation_type in MUTATING and not request.confirm:
        raise HTTPException(status_code=422, detail="confirm=true is required for a state-changing operation.")
    if request.operation_type == "model_promote":
        verified = session.scalar(
            select(AdminOperation)
            .where(AdminOperation.operation_type == "model_verify", AdminOperation.status == "completed")
            .order_by(AdminOperation.completed_at.desc()).limit(1)
        )
        if verified is None or (verified.result or {}).get("exit_code") != 0:
            raise HTTPException(status_code=409, detail="Phải có lần verify model thành công trước khi promote.")
    existing = session.scalar(
        select(AdminOperation)
        .where(AdminOperation.operation_type == request.operation_type, AdminOperation.status.in_(("queued", "running")))
        .order_by(AdminOperation.created_at.desc())
    )
    if existing:
        raise HTTPException(status_code=409, detail=f"Operation already active: {existing.operation_id}")
    item = AdminOperation(
        operation_type=request.operation_type,
        payload=request.payload,
        actor=(actor or "admin")[:120],
        progress={"phase": "queued"},
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    return _operation(item)

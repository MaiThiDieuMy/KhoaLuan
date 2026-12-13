"""Low-cardinality Prometheus metrics for the running decision engine.

The module deliberately keeps request IDs, document IDs, prompts and crop
names out of labels.  Detailed correlation remains in structured chat_event
logs and AdviceTrace rows; metrics are for aggregation and alerting.
"""
from __future__ import annotations

import threading
import time
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from prometheus_client import Counter, Gauge, Histogram, generate_latest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import AdminOperation, Document, ForecastImportJob, ForecastRun, ForecastValue


HTTP_REQUESTS = Counter(
    "agro_http_requests_total", "HTTP requests", ["method", "route", "status_class"]
)
HTTP_DURATION = Histogram(
    "agro_http_request_duration_seconds", "HTTP request duration", ["method", "route"],
    buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 20, 30, 60, 120, 300),
)
HTTP_ACTIVE = Gauge("agro_http_requests_in_flight", "Requests currently being handled", ["scope"])
for _scope in ("application", "admin", "system"):
    HTTP_ACTIVE.labels(scope=_scope).set(0)


def http_scope(path: str) -> str:
    if path == "/api/admin" or path.startswith("/api/admin/"):
        return "admin"
    return "application" if path.startswith("/api/") else "system"
STAGE_DURATION = Histogram(
    "agro_chat_stage_duration_seconds", "Chat pipeline stage duration", ["stage"],
    buckets=(.01, .05, .1, .25, .5, 1, 2.5, 5, 10, 20, 30, 60, 120, 300),
)
PROVIDER_ATTEMPTS = Counter("agro_provider_attempts_total", "Provider attempts including retries", ["provider", "outcome"])
PROVIDER_DURATION = Histogram("agro_provider_attempt_duration_seconds", "Provider attempt duration", ["provider"],
                              buckets=(.1, .5, 1, 2.5, 5, 10, 20, 30, 60, 120, 300))
PROVIDER_ERRORS = Counter(
    "agro_provider_errors_total", "External provider errors", ["provider", "error_category"]
)
# Explicit process-local zero baselines for fixed categories, not missing-data
# substitution. A failed scrape still has no current observations.
for _outcome in ('responded','failed','cancelled','unknown'):
    PROVIDER_ATTEMPTS.labels(provider='gemini', outcome=_outcome).inc(0)
for _category in ('timeout','rate_limit','provider'):
    PROVIDER_ERRORS.labels(provider='gemini', error_category=_category).inc(0)
RAG_QUERIES = Counter("agro_rag_queries_total", "RAG queries", ["result"])
for _result in ('selected','empty'): RAG_QUERIES.labels(result=_result).inc(0)
RAG_CANDIDATES = Histogram(
    "agro_rag_candidate_count", "RAG candidate counts", ["kind"], buckets=(0, 1, 3, 5, 10, 20, 50, 100)
)
RAG_EMPTY = Counter("agro_rag_empty_total", "RAG empty results", ["reason"])
ACTIONS = Counter("agro_actions_total", "Generated and validated actions", ["outcome", "reason"])
ADMISSION = Counter("agro_admission_total", "Request admission decisions", ["endpoint", "outcome"])
WEATHER_CONTEXT = Counter("agro_weather_context_total", "Weather context outcomes", ["status", "coverage"])
OPERATION_JOB_TYPES = ('weather_update','weather_reprocess','rag_sync','rag_verify','model_verify','model_register','model_prepare','model_promote','model_rollback')
ADMIN_JOBS = Gauge('agro_admin_operations_by_status', 'Operational job rows; completed/failed are historical totals, not event counters', ['status'])
ADMIN_JOBS_KNOWN = Gauge('agro_admin_queue_collection_ok', 'Whether the latest database queue snapshot was read successfully')
WEATHER_JOBS = Gauge("agro_weather_job_status", "Weather jobs by status", ["status"])
WEATHER_JOB_STUCK = Gauge("agro_weather_job_stuck", "Weather jobs processing beyond configured limit")
RAG_DOCUMENTS = Gauge("agro_rag_documents", "RAG documents by status", ["scope", "status"])
RAG_PROCESSING = Gauge("agro_rag_documents_processing", "RAG documents currently processing")
WEATHER_LAST_READY = Gauge("agro_weather_last_ready_timestamp_seconds", "Latest completed forecast run")
WEATHER_FRESHNESS = Gauge("agro_weather_freshness_hours", "Age of latest completed forecast")
WEATHER_STALE_AFTER = Gauge("agro_weather_stale_after_hours", "Configured weather stale threshold")
SCHEDULER_EXPECTED = Gauge("agro_weather_scheduler_expected", "Whether an operational scheduler is expected")
WEATHER_CORRECTION_MEAN = Gauge(
    "agro_weather_latest_run_predicted_correction_mean",
    "Mean stored MOS predicted correction for the latest ready run", ["target"]
)
WEATHER_SOURCE_CONSTRAINTS = Gauge(
    "agro_weather_latest_run_source_constraint_count",
    "Source-side physical constraints applied in the latest ready run", ["target"]
)
WEATHER_OUTPUT_CONSTRAINTS = Gauge(
    "agro_weather_latest_run_output_constraint_count",
    "Post-MOS physical constraints applied in the latest ready run", ["target"]
)
WEATHER_INVALID_SOURCE = Gauge(
    "agro_weather_latest_run_invalid_nonnegative_source_count",
    "Persisted negative raw values for non-negative accumulated targets in the latest ready run", ["target"]
)
RAG_CONSISTENCY = Gauge("agro_rag_consistency_ok", "Latest recorded archive-clean SQL/Qdrant verifier result within 24h; NaN means unknown, not canonical/hybrid quality")
RAG_CONSISTENCY_KNOWN = Gauge('agro_rag_consistency_known','A recent explicit archive-clean verifier result is recorded')
RAG_CONSISTENCY_AGE = Gauge('agro_rag_consistency_age_hours','Age of the recorded archive-clean check; NaN means never checked')
RAG_LEGACY_EXPECTED = Gauge('agro_rag_legacy_verification_expected','Legacy archive-clean is the configured default RAG path')
RAG_CONSISTENCY.set(float('nan'))
EVALUATION_KNOWN = Gauge('agro_system_evaluation_known','A checksum-validated scheduled component scorecard exists')
EVALUATION_AGE = Gauge('agro_system_evaluation_age_hours','Hours since the last successful scheduled engineering scorecard; not forecast skill freshness')
EVALUATION_OK = Gauge('agro_system_evaluation_ok','Latest scheduled evaluation completed with no technical failures; NaN means unknown')
EVALUATION_CODE = Gauge('agro_system_evaluation_code_current','Measured source/config hashes match current code; NaN means not measured')
SURFACE_FRESH = Gauge('agro_surface_forecast_fresh','Issued Surface forecast is present and younger than36h')
SURFACE_JOB_OK = Gauge('agro_surface_maintenance_ok','Last IFS/ERA5 maintenance step did not fail',['job'])
SURFACE_JOB_AGE = Gauge('agro_surface_maintenance_age_hours','Hours since last IFS/ERA5 maintenance start',['job'])
SURFACE_REFERENCE_PENDING = Gauge('agro_surface_reference_pending_hours','Hours waiting for the same delayed ERA5 request')

_refresh_lock = threading.Lock()
_last_refresh = 0.0


def recorded_consistency(operation, reference_time=None):
    """Read the verifier's explicit summary, never infer success from a job exit.

    This is a historical archive-clean check only. Scraping does not call Qdrant,
    verify canonical retrieval, or establish semantic correctness.
    """
    if operation is None or operation.completed_at is None:return None,None
    checked=operation.completed_at
    if checked.tzinfo is None:checked=checked.replace(tzinfo=timezone.utc)
    age=((reference_time or datetime.now(timezone.utc))-checked).total_seconds()/3600
    if age<0 or age>24 or operation.status not in {'completed','failed'}:return None,age
    result=operation.result or {}
    for line in reversed(result.get('last_events',[])[-20:]):
        try:summary=json.loads(line)
        except (ValueError,TypeError):continue
        if not isinstance(summary,dict):continue
        state=summary.get('status');issues=summary.get('issues')
        if (state not in {'consistent','inconsistent'} or not isinstance(issues,dict)
                or type(summary.get('documents_checked')) is not int or summary['documents_checked']<=0
                or type(summary.get('vectors_checked')) is not int or summary['vectors_checked']<0):continue
        good=state=='consistent'
        if bool(issues)==good or result.get('exit_code')!=(0 if good else 1):return None,age
        return float(good),age
    return None,age


def observe_http(method: str, route: str, status_code: int, seconds: float) -> None:
    route = route if route.startswith("/") else "/unknown"
    HTTP_REQUESTS.labels(method=method, route=route, status_class=f"{status_code // 100}xx").inc()
    HTTP_DURATION.labels(method=method, route=route).observe(max(0.0, seconds))


def observe_stage(stage: str, seconds: float) -> None:
    STAGE_DURATION.labels(stage=stage).observe(max(0.0, seconds))


def observe_provider_error(provider: str, category: str) -> None:
    PROVIDER_ERRORS.labels(provider=provider, error_category=category).inc()


def observe_provider_attempt(provider: str, outcome: str, seconds: float) -> None:
    PROVIDER_ATTEMPTS.labels(provider=provider, outcome=outcome).inc()
    PROVIDER_DURATION.labels(provider=provider).observe(max(0.0, seconds))


def observe_retrieval(*, candidates: int, selected: int, empty_reason: str | None = None) -> None:
    RAG_QUERIES.labels(result="empty" if selected == 0 else "selected").inc()
    RAG_CANDIDATES.labels(kind="candidates").observe(candidates)
    RAG_CANDIDATES.labels(kind="selected").observe(selected)
    if selected == 0:
        RAG_EMPTY.labels(reason=empty_reason or "no_eligible_chunk").inc()


def observe_actions(*, generated: int, kept: int, rejected: int) -> None:
    ACTIONS.labels(outcome="generated", reason="llm").inc(generated)
    ACTIONS.labels(outcome="kept", reason="postcheck").inc(kept)
    ACTIONS.labels(outcome="rejected", reason="postcheck").inc(rejected)


def observe_admission(endpoint: str, outcome: str) -> None:
    ADMISSION.labels(endpoint=endpoint, outcome=outcome).inc()


def observe_weather(status: str, coverage: str) -> None:
    WEATHER_CONTEXT.labels(status=status, coverage=coverage).inc()


def _refresh_db_snapshot() -> None:
    """Refresh cheap cached gauges; a scrape never performs a Qdrant scan."""
    global _last_refresh
    now = time.monotonic()
    settings = get_settings()
    if now - _last_refresh < settings.metrics_refresh_seconds:
        return
    if not _refresh_lock.acquire(blocking=False):
        return
    try:
        if time.monotonic() - _last_refresh < settings.metrics_refresh_seconds:
            return
        RAG_CONSISTENCY.set(float('nan'));RAG_CONSISTENCY_KNOWN.set(0);RAG_CONSISTENCY_AGE.set(float('nan'))
        RAG_LEGACY_EXPECTED.set(not settings.rag_canonical_reference_enabled)
        ADMIN_JOBS_KNOWN.set(0)
        try:
            with SessionLocal() as session:
                counts = dict(session.execute(select(AdminOperation.status, func.count()).where(AdminOperation.operation_type.in_(OPERATION_JOB_TYPES)).group_by(AdminOperation.status)).all())
                for state in ('queued','running','completed','failed'): ADMIN_JOBS.labels(status=state).set(counts.get(state,0))
                ADMIN_JOBS_KNOWN.set(1)
                operation=session.scalar(select(AdminOperation).where(AdminOperation.operation_type=='rag_verify')
                    .order_by(AdminOperation.created_at.desc()).limit(1))
                value,age=recorded_consistency(operation)
                RAG_CONSISTENCY.set(value if value is not None else float('nan'))
                RAG_CONSISTENCY_KNOWN.set(value is not None)
                RAG_CONSISTENCY_AGE.set(age if age is not None else float('nan'))
                for status, count in session.execute(
                    select(ForecastImportJob.status, func.count()).group_by(ForecastImportJob.status)
                ).all():
                    WEATHER_JOBS.labels(status=str(status)).set(count)
                stuck_before = datetime.now(timezone.utc) - timedelta(seconds=settings.weather_alert_job_stuck_seconds)
                stuck = session.execute(
                    select(func.count()).select_from(ForecastImportJob).where(
                        ForecastImportJob.status == "processing",
                        ForecastImportJob.started_at.is_not(None),
                        ForecastImportJob.started_at < stuck_before,
                    )
                ).scalar_one()
                WEATHER_JOB_STUCK.set(stuck)
                processing_documents = 0
                for scope, status, count in session.execute(
                    select(Document.retrieval_scope, Document.status, func.count()).group_by(
                        Document.retrieval_scope, Document.status
                    )
                ).all():
                    RAG_DOCUMENTS.labels(scope=str(scope), status=str(status)).set(count)
                    if str(status) == "processing":
                        processing_documents += int(count)
                RAG_PROCESSING.set(processing_documents)
                latest = session.execute(
                    select(ForecastRun).where(ForecastRun.status == "ready").order_by(ForecastRun.run_time.desc()).limit(1)
                ).scalar_one_or_none()
                if latest is not None:
                    run_time = latest.run_time
                    if run_time.tzinfo is None:
                        run_time = run_time.replace(tzinfo=timezone.utc)
                    timestamp = run_time.timestamp()
                    WEATHER_LAST_READY.set(timestamp)
                    WEATHER_FRESHNESS.set(max(0.0, (time.time() - timestamp) / 3600.0))
                    # Keep the latest-run diagnostics low-cardinality and
                    # transparent. They are operational safety indicators,
                    # not forecast-skill metrics: ERA5/station verification
                    # remains a separate, delayed evaluation process.
                    rows = session.execute(
                        select(
                            ForecastValue.target,
                            ForecastValue.raw_value,
                            ForecastValue.corrected_value,
                            ForecastValue.quality_flags,
                        ).where(ForecastValue.run_id == latest.run_id)
                    ).all()
                    by_target: dict[str, list[tuple[float, float, dict[str, Any]]]] = {}
                    for target, raw_value, corrected_value, flags in rows:
                        by_target.setdefault(str(target), []).append((float(raw_value), float(corrected_value), flags or {}))
                    for target, values in by_target.items():
                        corrections = [
                            float(flags.get("predicted_correction", corrected - raw))
                            for raw, corrected, flags in values
                        ]
                        WEATHER_CORRECTION_MEAN.labels(target=target).set(sum(corrections) / len(corrections))
                        WEATHER_SOURCE_CONSTRAINTS.labels(target=target).set(
                            sum(bool(flags.get("source_physical_constraint_applied")) for _, _, flags in values)
                        )
                        WEATHER_OUTPUT_CONSTRAINTS.labels(target=target).set(
                            sum(bool(flags.get("physical_constraint_applied")) for _, _, flags in values)
                        )
                        WEATHER_INVALID_SOURCE.labels(target=target).set(
                            sum(raw < 0.0 for raw, _, _ in values) if target in {"tp", "ssr"} else 0
                        )
        except Exception:
            # Metrics must not make the API unavailable when the database is
            # starting or temporarily unreachable.
            pass
        WEATHER_STALE_AFTER.set(settings.weather_stale_after_hours)
        SCHEDULER_EXPECTED.set(1 if settings.weather_scheduler_expected else 0)
        _last_refresh = time.monotonic()
    finally:
        _refresh_lock.release()


def metrics_payload() -> bytes:
    _refresh_db_snapshot()
    try:
        from pipelines.system_evaluation import evaluation_status
        evaluation=evaluation_status()
        EVALUATION_KNOWN.set(evaluation.get('last_success') is not None)
        EVALUATION_CODE.set(evaluation['code_matches_measurement'] if evaluation['code_matches_measurement'] is not None else float('nan'))
        EVALUATION_AGE.set(evaluation.get('age_hours') if evaluation.get('age_hours') is not None else float('nan'))
        EVALUATION_OK.set(0 if evaluation['status'] in {'FAILED','INVALID_EVIDENCE'} else
            1 if evaluation['status']=='CURRENT' and evaluation['last_success']['failing_executions']==0 else float('nan'))
    except (OSError,ValueError,KeyError,ImportError):
        EVALUATION_KNOWN.set(0);EVALUATION_AGE.set(float('nan'));EVALUATION_OK.set(float('nan'));EVALUATION_CODE.set(float('nan'))
    settings=get_settings()
    if settings.environment=='development' and settings.weather_ai_current_enabled:
        try:
            from pipelines.weather.surface_operations import status
            state=status();SURFACE_FRESH.set(state['forecast']['status']=='FRESH')
            for job,record in state['jobs'].items():
                SURFACE_JOB_OK.labels(job=job).set(record['status']=='PASS')
                started=record.get('started_at')
                SURFACE_JOB_AGE.labels(job=job).set(max(0,(datetime.now(timezone.utc)-datetime.fromisoformat(started)).total_seconds()/3600) if started else float('inf'))
            pending=state['jobs']['era5'].get('pending_since')
            SURFACE_REFERENCE_PENDING.set(max(0,(datetime.now(timezone.utc)-datetime.fromisoformat(pending)).total_seconds()/3600) if pending else 0)
        except (OSError,ValueError,KeyError,ImportError):SURFACE_FRESH.set(0)
    return generate_latest()


def reset_for_tests() -> None:
    global _last_refresh
    _last_refresh = 0.0
